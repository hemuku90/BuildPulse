"""AI diagnosis endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from src.api.auth import User, get_current_user, require_scope
from src.models.schemas import (
    DiagnoseRequest,
    DiagnosisResult,
    HistoricalIncident,
)

router = APIRouter(prefix="/diagnosis", tags=["diagnosis"])


@router.post("/analyze", response_model=DiagnosisResult)
async def analyze_build(
    request: DiagnoseRequest,
    user: User = Depends(get_current_user),
):
    """Run AI diagnosis on a failed build."""
    from src.ai.engine import DiagnosisEngine

    engine = DiagnosisEngine()

    try:
        build_info = None
        try:
            from src.jenkins.client import JenkinsClient

            client = JenkinsClient()
            build = await client.get_build_info(request.job_name, request.build_number)
            build_info = {
                "status": build.status.value,
                "branch": build.branch,
                "duration": f"{build.duration_ms / 1000:.1f}s",
            }
            await client.close()
        except Exception:
            pass

        result = await engine.diagnose(
            job_name=request.job_name,
            build_number=request.build_number,
            build_info=build_info,
        )

        # Persist diagnosis to PostgreSQL
        try:
            from src.vectordb.pgvector import PgVectorStore
            store = PgVectorStore()
            await store.save_diagnosis(result)
        except Exception:
            pass

        return result

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Diagnosis failed: {e}")


@router.post("/analyze/agents", response_model=dict)
async def analyze_with_agents(
    request: DiagnoseRequest,
    user: User = Depends(get_current_user),
):
    """Run multi-agent analysis on a failed build."""
    from src.ai.agents import SpecializedAgents
    from src.vectordb.pgvector import PgVectorStore

    store = PgVectorStore()
    chunks = await store.get_build_chunks(request.job_name, request.build_number, limit=50)

    if not chunks:
        raise HTTPException(
            status_code=404,
            detail="No log chunks found. Collect and process logs first.",
        )

    log_text = "\n\n---\n\n".join(
        f"[{c.get('stage', '')}] {c.get('chunk_text', '')[:2000]}"
        for c in chunks[:20]
    )

    agents = SpecializedAgents()
    result = await agents.run(log_text, request.job_name, request.build_number)
    return result


@router.post("/incidents", response_model=HistoricalIncident)
async def store_incident(
    incident: HistoricalIncident,
    user: User = Depends(require_scope("write")),
):
    """Store a resolved incident for future learning."""
    from src.embeddings.generator import EmbeddingGenerator
    from src.vectordb.pgvector import PgVectorStore

    embedder = EmbeddingGenerator()
    store = PgVectorStore()

    text = f"{incident.error_category}: {incident.root_cause} - {incident.resolution}"
    embedding = await embedder.embed_single(text)

    await store.store_incident(
        incident_id=incident.id,
        embedding=embedding,
        payload=incident.model_dump(mode="json"),
    )
    return incident


@router.get("/search")
async def search_similar_failures(
    query: str,
    limit: int = 5,
    user: User = Depends(get_current_user),
):
    """Search for similar historical failures."""
    from src.embeddings.generator import EmbeddingGenerator
    from src.vectordb.pgvector import PgVectorStore

    embedder = EmbeddingGenerator()
    store = PgVectorStore()

    embedding = await embedder.embed_single(query)
    results = await store.search_historical(query_embedding=embedding, limit=limit)
    return {"results": results}
