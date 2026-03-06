"""FastAPI application — main entry point."""

import asyncio
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app
from pydantic import BaseModel

from src.api.middleware import ObservabilityMiddleware
from src.api.routes import builds, chat, diagnosis, health
from src.config import settings
from src.jenkins.webhook import router as webhook_router
from src.observability.metrics import SYSTEM_INFO

logger = structlog.get_logger()


# Auth models — defined at module level so FastAPI resolves them correctly
class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup/shutdown lifecycle."""
    logger.info("starting_aiops_api", version="1.0.0")

    # Initialize PostgreSQL + pgvector
    from src.vectordb.pgvector import PgVectorStore

    store = PgVectorStore()
    try:
        await store.initialize()
    except Exception as e:
        logger.warning("pgvector_init_failed", error=str(e))

    # Initialize MinIO bucket
    from src.storage.minio_client import MinIOStorage

    try:
        storage = MinIOStorage()
        storage.ensure_bucket()
    except Exception as e:
        logger.warning("minio_init_failed", error=str(e))

    SYSTEM_INFO.info({"version": "1.0.0", "provider": settings.llm.llm_provider})

    # Start background queue consumer for log collection
    from src.ingestion.collector import LogCollector

    collector = LogCollector()
    queue_task = asyncio.create_task(collector.process_queue())

    logger.info("aiops_api_ready")
    yield

    # Cleanup
    queue_task.cancel()
    from src.db.engine import close_engine
    await close_engine()
    logger.info("aiops_api_shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="AIOps Jenkins Diagnosis",
        description="AI-powered Jenkins build failure diagnosis system",
        version="1.0.0",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Observability
    app.add_middleware(ObservabilityMiddleware)

    # Prometheus metrics endpoint
    metrics_app = make_asgi_app()
    app.mount("/metrics", metrics_app)

    # Auth endpoint
    @app.post("/auth/token", response_model=TokenResponse, tags=["auth"])
    async def login(credentials: LoginRequest):
        from src.api.auth import authenticate_user, create_access_token

        user = authenticate_user(credentials.username, credentials.password)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        token = create_access_token(user.username, user.scopes)
        return TokenResponse(access_token=token)

    # Routes
    app.include_router(health.router)
    app.include_router(webhook_router)
    app.include_router(builds.router, prefix="/api/v1")
    app.include_router(diagnosis.router, prefix="/api/v1")
    app.include_router(chat.router, prefix="/api/v1")

    return app


app = create_app()
