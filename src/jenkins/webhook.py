"""Jenkins webhook handler for real-time build failure detection."""

from __future__ import annotations

import hashlib
import hmac

import structlog
from fastapi import APIRouter, Header, HTTPException, Request

from src.config import settings
from src.models.schemas import BuildStatus, JenkinsWebhookPayload

logger = structlog.get_logger()

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def verify_webhook_signature(payload: bytes, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post("/jenkins")
async def jenkins_webhook(
    request: Request,
    x_jenkins_signature: str | None = Header(None),
):
    body = await request.body()

    if settings.jenkins.webhook_secret and x_jenkins_signature:
        if not verify_webhook_signature(
            body, x_jenkins_signature, settings.jenkins.webhook_secret
        ):
            raise HTTPException(status_code=403, detail="Invalid signature")

    payload = JenkinsWebhookPayload.model_validate_json(body)
    build_data = payload.build

    status = build_data.get("status") or build_data.get("phase", "")
    build_number = build_data.get("number", 0)
    job_name = payload.name

    logger.info(
        "webhook_received",
        job=job_name,
        build=build_number,
        status=status,
    )

    if status in (BuildStatus.FAILURE.value, BuildStatus.UNSTABLE.value, "FINALIZED"):
        # Import here to avoid circular dependency
        from src.ingestion.collector import enqueue_log_collection

        await enqueue_log_collection(job_name, build_number)
        return {"status": "accepted", "job": job_name, "build": build_number}

    return {"status": "ignored", "reason": f"status={status}"}
