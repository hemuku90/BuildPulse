"""Qdrant vector database integration for log chunk storage and retrieval."""

from __future__ import annotations

from typing import Any

import structlog
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.models import Distance, PointStruct, VectorParams

from src.config import settings
from src.models.schemas import LogChunk
from src.observability.metrics import VECTOR_SEARCH_LATENCY

logger = structlog.get_logger()


class QdrantStore:
    """Production Qdrant client with collection management and hybrid search."""

    def __init__(self):
        self._client: AsyncQdrantClient | None = None

    async def client(self) -> AsyncQdrantClient:
        if self._client is None:
            self._client = AsyncQdrantClient(
                host=settings.qdrant.host,
                port=settings.qdrant.port,
                api_key=settings.qdrant.api_key or None,
                timeout=30,
            )
        return self._client

    async def initialize(self):
        """Create collections if they don't exist."""
        c = await self.client()
        collections = await c.get_collections()
        existing = {col.name for col in collections.collections}

        # Main log chunks collection
        if settings.qdrant.collection_name not in existing:
            await c.create_collection(
                collection_name=settings.qdrant.collection_name,
                vectors_config=VectorParams(
                    size=settings.llm.embedding_dimension,
                    distance=Distance.COSINE,
                ),
                optimizers_config=models.OptimizersConfigDiff(
                    indexing_threshold=20000,
                ),
            )
            # Create payload indexes for filtered search
            for field in ["job_name", "build_number", "stage", "severity"]:
                await c.create_payload_index(
                    collection_name=settings.qdrant.collection_name,
                    field_name=field,
                    field_schema=models.PayloadSchemaType.KEYWORD
                    if field != "build_number"
                    else models.PayloadSchemaType.INTEGER,
                )
            logger.info("created_collection", name=settings.qdrant.collection_name)

        # Historical incidents collection
        if settings.qdrant.historical_collection not in existing:
            await c.create_collection(
                collection_name=settings.qdrant.historical_collection,
                vectors_config=VectorParams(
                    size=settings.llm.embedding_dimension,
                    distance=Distance.COSINE,
                ),
            )
            for field in ["error_category", "job_name"]:
                await c.create_payload_index(
                    collection_name=settings.qdrant.historical_collection,
                    field_name=field,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                )
            logger.info("created_collection", name=settings.qdrant.historical_collection)

    async def upsert_chunks(
        self, chunks: list[LogChunk], embeddings: list[list[float]]
    ):
        """Batch upsert log chunks with their embeddings."""
        c = await self.client()

        points = [
            PointStruct(
                id=chunk.id,
                vector=embedding,
                payload={
                    "job_name": chunk.job_name,
                    "build_number": chunk.build_number,
                    "stage": chunk.stage,
                    "severity": chunk.severity.value,
                    "line_start": chunk.line_start,
                    "line_end": chunk.line_end,
                    "chunk_text": chunk.chunk_text,
                    "stacktrace": chunk.stacktrace or "",
                    "timestamp": chunk.timestamp.isoformat(),
                },
            )
            for chunk, embedding in zip(chunks, embeddings)
        ]

        # Batch upsert in groups of 100
        batch_size = 100
        for i in range(0, len(points), batch_size):
            batch = points[i : i + batch_size]
            await c.upsert(
                collection_name=settings.qdrant.collection_name,
                points=batch,
            )

        logger.info("upserted_chunks", count=len(points))

    async def search_similar(
        self,
        query_embedding: list[float],
        limit: int = 10,
        job_name: str | None = None,
        build_number: int | None = None,
        severity: str | None = None,
    ) -> list[dict[str, Any]]:
        """Semantic search with optional metadata filters."""
        import time

        start = time.monotonic()
        c = await self.client()

        # Build filter conditions
        conditions = []
        if job_name:
            conditions.append(
                models.FieldCondition(
                    key="job_name",
                    match=models.MatchValue(value=job_name),
                )
            )
        if build_number:
            conditions.append(
                models.FieldCondition(
                    key="build_number",
                    match=models.MatchValue(value=build_number),
                )
            )
        if severity:
            conditions.append(
                models.FieldCondition(
                    key="severity",
                    match=models.MatchValue(value=severity),
                )
            )

        query_filter = models.Filter(must=conditions) if conditions else None

        results = await c.query_points(
            collection_name=settings.qdrant.collection_name,
            query=query_embedding,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )

        VECTOR_SEARCH_LATENCY.observe(time.monotonic() - start)

        return [
            {
                "id": str(r.id),
                "score": r.score,
                **r.payload,
            }
            for r in results.points
        ]

    async def search_historical(
        self,
        query_embedding: list[float],
        limit: int = 5,
        error_category: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search historical incidents for similar failures."""
        c = await self.client()

        conditions = []
        if error_category:
            conditions.append(
                models.FieldCondition(
                    key="error_category",
                    match=models.MatchValue(value=error_category),
                )
            )

        results = await c.query_points(
            collection_name=settings.qdrant.historical_collection,
            query=query_embedding,
            query_filter=models.Filter(must=conditions) if conditions else None,
            limit=limit,
            with_payload=True,
        )

        return [{"id": str(r.id), "score": r.score, **r.payload} for r in results.points]

    async def store_incident(
        self, incident_id: str, embedding: list[float], payload: dict[str, Any]
    ):
        """Store a resolved incident for future reference."""
        c = await self.client()
        await c.upsert(
            collection_name=settings.qdrant.historical_collection,
            points=[PointStruct(id=incident_id, vector=embedding, payload=payload)],
        )

    async def get_build_chunks(
        self, job_name: str, build_number: int, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Get all chunks for a specific build (scroll-based for large results)."""
        c = await self.client()

        results, _ = await c.scroll(
            collection_name=settings.qdrant.collection_name,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="job_name",
                        match=models.MatchValue(value=job_name),
                    ),
                    models.FieldCondition(
                        key="build_number",
                        match=models.MatchValue(value=build_number),
                    ),
                ]
            ),
            limit=limit,
            with_payload=True,
        )

        return [{"id": str(r.id), **r.payload} for r in results]

    async def close(self):
        if self._client:
            await self._client.close()
