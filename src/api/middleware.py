"""FastAPI middleware for observability and request processing."""

from __future__ import annotations

import time
import uuid

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from src.observability.metrics import API_LATENCY, API_REQUESTS_TOTAL

logger = structlog.get_logger()


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """Track request metrics and add correlation IDs."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = str(uuid.uuid4())[:8]
        start = time.monotonic()

        # Bind structured log context
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )

        try:
            response = await call_next(request)
            elapsed = time.monotonic() - start

            # Record metrics
            API_REQUESTS_TOTAL.labels(
                method=request.method,
                endpoint=request.url.path,
                status=response.status_code,
            ).inc()
            API_LATENCY.labels(
                method=request.method,
                endpoint=request.url.path,
            ).observe(elapsed)

            # Add headers
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Response-Time"] = f"{elapsed:.4f}"

            logger.info(
                "request_completed",
                status=response.status_code,
                elapsed=f"{elapsed:.4f}s",
            )
            return response

        except Exception as e:
            elapsed = time.monotonic() - start
            API_REQUESTS_TOTAL.labels(
                method=request.method,
                endpoint=request.url.path,
                status=500,
            ).inc()
            logger.error("request_failed", error=str(e), elapsed=f"{elapsed:.4f}s")
            raise

        finally:
            structlog.contextvars.unbind_contextvars(
                "request_id", "method", "path"
            )
