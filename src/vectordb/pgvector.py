"""PostgreSQL + pgvector store — drop-in replacement for the Qdrant client."""

from __future__ import annotations

import time
import uuid
from typing import Any

import structlog
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert

from src.db.engine import get_session_factory
from src.db.models import (
    Base,
    Build,
    ChatSession,
    DiagnosisResult,
    HistoricalIncident,
    LogChunk,
)
from src.models.schemas import LogChunk as LogChunkSchema
from src.observability.metrics import VECTOR_SEARCH_LATENCY

logger = structlog.get_logger()


class PgVectorStore:
    """Vector store backed by PostgreSQL + pgvector.

    Provides the same interface as the old QdrantStore plus additional
    methods for build metadata, diagnosis persistence, and chat sessions.
    """

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self):
        """Create all tables and enable the pgvector extension."""
        from src.db.engine import get_engine

        engine = get_engine()
        async with engine.begin() as conn:
            # Use advisory lock so concurrent workers don't race on extension creation
            await conn.execute(text("SELECT pg_advisory_xact_lock(42)"))
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.create_all)
        logger.info("pgvector_initialized")

    async def close(self):
        from src.db.engine import close_engine
        await close_engine()

    # ------------------------------------------------------------------
    # Log chunks (replaces QdrantStore.upsert_chunks / get_build_chunks)
    # ------------------------------------------------------------------

    async def upsert_chunks(
        self, chunks: list[LogChunkSchema], embeddings: list[list[float]]
    ):
        """Batch upsert log chunks with their embeddings."""
        factory = get_session_factory()
        async with factory() as session:
            async with session.begin():
                for chunk, embedding in zip(chunks, embeddings):
                    stmt = (
                        insert(LogChunk)
                        .values(
                            id=uuid.UUID(chunk.id),
                            job_name=chunk.job_name,
                            build_number=chunk.build_number,
                            stage=chunk.stage,
                            severity=chunk.severity.value,
                            line_start=chunk.line_start,
                            line_end=chunk.line_end,
                            chunk_text=chunk.chunk_text,
                            stacktrace=chunk.stacktrace or "",
                            embedding=embedding,
                        )
                        .on_conflict_do_update(
                            index_elements=["id"],
                            set_={"embedding": embedding, "chunk_text": chunk.chunk_text},
                        )
                    )
                    await session.execute(stmt)

                # Upsert build metadata row
                build_stmt = (
                    insert(Build)
                    .values(
                        job_name=chunks[0].job_name,
                        build_number=chunks[0].build_number,
                        total_chunks=len(chunks),
                    )
                    .on_conflict_do_update(
                        index_elements=["job_name", "build_number"],
                        set_={"total_chunks": len(chunks)},
                    )
                )
                await session.execute(build_stmt)

        logger.info("upserted_chunks", count=len(chunks))

    async def get_build_chunks(
        self, job_name: str, build_number: int, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Fetch all chunks for a build ordered by line number."""
        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(
                select(LogChunk)
                .where(
                    LogChunk.job_name == job_name,
                    LogChunk.build_number == build_number,
                )
                .order_by(LogChunk.line_start)
                .limit(limit)
            )
            rows = result.scalars().all()

        return [_chunk_to_dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Vector similarity search
    # ------------------------------------------------------------------

    async def search_similar(
        self,
        query_embedding: list[float],
        limit: int = 10,
        job_name: str | None = None,
        build_number: int | None = None,
        severity: str | None = None,
    ) -> list[dict[str, Any]]:
        """Cosine similarity search over log chunks with optional filters."""
        start = time.monotonic()
        factory = get_session_factory()

        async with factory() as session:
            q = select(
                LogChunk,
                (1 - LogChunk.embedding.cosine_distance(query_embedding)).label("score"),
            )
            if job_name:
                q = q.where(LogChunk.job_name == job_name)
            if build_number:
                q = q.where(LogChunk.build_number == build_number)
            if severity:
                q = q.where(LogChunk.severity == severity)
            q = q.order_by(LogChunk.embedding.cosine_distance(query_embedding)).limit(limit)

            result = await session.execute(q)
            rows = result.all()

        VECTOR_SEARCH_LATENCY.observe(time.monotonic() - start)
        return [{"score": score, **_chunk_to_dict(chunk)} for chunk, score in rows]

    async def search_historical(
        self,
        query_embedding: list[float],
        limit: int = 5,
        error_category: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search historical incidents by semantic similarity."""
        factory = get_session_factory()
        async with factory() as session:
            q = select(
                HistoricalIncident,
                (1 - HistoricalIncident.embedding.cosine_distance(query_embedding)).label("score"),
            )
            if error_category:
                q = q.where(HistoricalIncident.error_category == error_category)
            q = q.order_by(
                HistoricalIncident.embedding.cosine_distance(query_embedding)
            ).limit(limit)

            result = await session.execute(q)
            rows = result.all()

        return [
            {
                "id": str(inc.id),
                "score": score,
                "job_name": inc.job_name,
                "build_number": inc.build_number,
                "error_category": inc.error_category,
                "root_cause": inc.root_cause,
                "resolution": inc.resolution,
                "resolved_by": inc.resolved_by,
                "tags": inc.tags,
            }
            for inc, score in rows
        ]

    # ------------------------------------------------------------------
    # Historical incidents
    # ------------------------------------------------------------------

    async def store_incident(
        self, incident_id: str, embedding: list[float], payload: dict[str, Any]
    ):
        """Store a resolved incident for future learning."""
        factory = get_session_factory()
        async with factory() as session:
            async with session.begin():
                stmt = (
                    insert(HistoricalIncident)
                    .values(
                        id=uuid.UUID(incident_id),
                        job_name=payload.get("job_name", ""),
                        build_number=payload.get("build_number", 0),
                        error_category=payload.get("error_category", "unknown"),
                        root_cause=payload.get("root_cause", ""),
                        resolution=payload.get("resolution", ""),
                        resolved_by=payload.get("resolved_by", ""),
                        approved=payload.get("approved", False),
                        tags=payload.get("tags", []),
                        embedding=embedding,
                    )
                    .on_conflict_do_update(
                        index_elements=["id"],
                        set_={"root_cause": payload.get("root_cause", ""), "embedding": embedding},
                    )
                )
                await session.execute(stmt)

    # ------------------------------------------------------------------
    # Diagnosis persistence (new — not in Qdrant)
    # ------------------------------------------------------------------

    async def save_diagnosis(self, result) -> None:
        """Persist a DiagnosisResult to PostgreSQL."""
        factory = get_session_factory()
        async with factory() as session:
            async with session.begin():
                stmt = (
                    insert(DiagnosisResult)
                    .values(
                        id=uuid.UUID(result.id),
                        job_name=result.job_name,
                        build_number=result.build_number,
                        root_cause=result.root_cause,
                        explanation=result.explanation,
                        suggested_fix=result.suggested_fix,
                        confidence=result.confidence.value,
                        error_category=result.error_category,
                        relevant_log_chunks=result.relevant_log_chunks,
                        agent_reasoning=result.agent_reasoning,
                    )
                    .on_conflict_do_update(
                        index_elements=["id"],
                        set_={"root_cause": result.root_cause, "confidence": result.confidence.value},
                    )
                )
                await session.execute(stmt)

    # ------------------------------------------------------------------
    # Build metadata (new — for UI dropdown)
    # ------------------------------------------------------------------

    async def list_ingested_builds(
        self, job_name: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        """Return builds that have been collected and processed."""
        factory = get_session_factory()
        async with factory() as session:
            q = select(Build).order_by(Build.collected_at.desc()).limit(limit)
            if job_name:
                q = q.where(Build.job_name == job_name)
            result = await session.execute(q)
            rows = result.scalars().all()

        return [
            {
                "job_name": b.job_name,
                "build_number": b.build_number,
                "status": b.status,
                "branch": b.branch,
                "total_chunks": b.total_chunks,
                "collected_at": b.collected_at.isoformat() if b.collected_at else None,
            }
            for b in rows
        ]

    async def update_build_metadata(
        self, job_name: str, build_number: int, **kwargs
    ):
        """Update status/branch/etc on a build row."""
        factory = get_session_factory()
        async with factory() as session:
            async with session.begin():
                stmt = (
                    insert(Build)
                    .values(job_name=job_name, build_number=build_number, **kwargs)
                    .on_conflict_do_update(
                        index_elements=["job_name", "build_number"],
                        set_=kwargs,
                    )
                )
                await session.execute(stmt)

    # ------------------------------------------------------------------
    # Chat sessions (replaces in-memory dict in chat.py)
    # ------------------------------------------------------------------

    async def get_chat_history(self, session_id: str) -> list[dict[str, str]]:
        """Retrieve persisted chat history for a session."""
        factory = get_session_factory()
        async with factory() as session:
            result = await session.execute(
                select(ChatSession).where(ChatSession.session_id == session_id)
            )
            row = result.scalar_one_or_none()
            return row.messages if row else []

    async def save_chat_history(self, session_id: str, messages: list[dict[str, str]]):
        """Persist chat history, keeping last 20 messages."""
        factory = get_session_factory()
        async with factory() as session:
            async with session.begin():
                stmt = (
                    insert(ChatSession)
                    .values(session_id=session_id, messages=messages[-20:])
                    .on_conflict_do_update(
                        index_elements=["session_id"],
                        set_={"messages": messages[-20:]},
                    )
                )
                await session.execute(stmt)

    async def delete_chat_session(self, session_id: str):
        factory = get_session_factory()
        async with factory() as session:
            async with session.begin():
                await session.execute(
                    delete(ChatSession).where(ChatSession.session_id == session_id)
                )

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    async def get_stats(self) -> dict[str, int]:
        factory = get_session_factory()
        async with factory() as session:
            chunks = (await session.execute(text("SELECT COUNT(*) FROM log_chunks"))).scalar()
            builds = (await session.execute(text("SELECT COUNT(*) FROM builds"))).scalar()
            incidents = (await session.execute(text("SELECT COUNT(*) FROM historical_incidents"))).scalar()
        return {"log_chunks": chunks, "builds": builds, "historical_incidents": incidents}


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _chunk_to_dict(c: LogChunk) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "job_name": c.job_name,
        "build_number": c.build_number,
        "stage": c.stage,
        "severity": c.severity,
        "line_start": c.line_start,
        "line_end": c.line_end,
        "chunk_text": c.chunk_text,
        "stacktrace": c.stacktrace,
    }
