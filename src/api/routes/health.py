"""Health check endpoints."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from src.models.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check():
    return HealthResponse(status="healthy", version="1.0.0", components={"api": "ok"})


@router.get("/ready")
async def readiness_check():
    """Kubernetes readiness probe — checks all dependencies."""
    checks = {}
    all_ok = True

    # Check PostgreSQL + pgvector
    try:
        from sqlalchemy import text

        from src.db.engine import get_session_factory

        factory = get_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error: {e}"
        all_ok = False

    return JSONResponse(
        content={"ready": all_ok, "checks": checks},
        status_code=200 if all_ok else 503,
    )
