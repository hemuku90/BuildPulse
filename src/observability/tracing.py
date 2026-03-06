"""OpenTelemetry tracing setup."""

from __future__ import annotations

import structlog
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from src.config import settings

logger = structlog.get_logger()


def setup_tracing(service_name: str = "aiops-jenkins"):
    """Initialize OpenTelemetry distributed tracing."""
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": "1.0.0",
        }
    )

    provider = TracerProvider(resource=resource)

    exporter = OTLPSpanExporter(
        endpoint=settings.observability.otel_exporter_otlp_endpoint,
        insecure=True,
    )
    processor = BatchSpanProcessor(exporter)
    provider.add_span_processor(processor)

    trace.set_tracer_provider(provider)
    logger.info("tracing_initialized", service=service_name)

    return provider


def get_tracer(name: str = "aiops") -> trace.Tracer:
    return trace.get_tracer(name)
