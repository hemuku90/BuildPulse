"""Build management and log retrieval endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.auth import User, get_current_user
from src.jenkins.client import JenkinsClient
from src.models.schemas import JenkinsBuild

router = APIRouter(prefix="/builds", tags=["builds"])


@router.get("/ingested", summary="List all builds that have been collected and processed")
async def list_ingested_builds(
    job_name: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
):
    """List builds available in the database (for UI dropdowns etc.)."""
    from src.vectordb.pgvector import PgVectorStore

    store = PgVectorStore()
    return await store.list_ingested_builds(job_name=job_name, limit=limit)


@router.get("/{job_name}/failures", response_model=list[JenkinsBuild])
async def get_failed_builds(
    job_name: str,
    limit: int = Query(default=10, ge=1, le=100),
    user: User = Depends(get_current_user),
):
    """List recent failed builds for a job from Jenkins."""
    client = JenkinsClient()
    try:
        builds = await client.get_failed_builds(job_name, limit=limit)
        return builds
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Jenkins API error: {e}")
    finally:
        await client.close()


@router.get("/{job_name}/{build_number}", response_model=JenkinsBuild)
async def get_build_info(
    job_name: str,
    build_number: int,
    user: User = Depends(get_current_user),
):
    """Get detailed build information from Jenkins."""
    client = JenkinsClient()
    try:
        return await client.get_build_info(job_name, build_number)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Jenkins API error: {e}")
    finally:
        await client.close()


@router.post("/{job_name}/{build_number}/collect")
async def trigger_log_collection(
    job_name: str,
    build_number: int,
    user: User = Depends(get_current_user),
):
    """Manually trigger log collection for a build."""
    from src.ingestion.collector import enqueue_log_collection

    await enqueue_log_collection(job_name, build_number)
    return {"status": "queued", "job": job_name, "build": build_number}


@router.get("/{job_name}/{build_number}/chunks")
async def get_build_chunks(
    job_name: str,
    build_number: int,
    limit: int = Query(default=50, ge=1, le=500),
    user: User = Depends(get_current_user),
):
    """Get processed log chunks for a build from PostgreSQL."""
    from src.vectordb.pgvector import PgVectorStore

    store = PgVectorStore()
    chunks = await store.get_build_chunks(job_name, build_number, limit=limit)
    return {"chunks": chunks, "total": len(chunks)}
