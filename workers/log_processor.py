"""Standalone log processing worker — chunking + embedding pipeline."""

from __future__ import annotations

import asyncio

import structlog

from src.config import settings
from src.ingestion.processor import LogProcessingPipeline
from src.models.schemas import LogMetadata
from src.queue.kafka import KafkaConsumer

logger = structlog.get_logger()


async def handle_process_event(event: dict):
    """Process a log processing event — runs chunking and embedding pipeline."""
    job_name = event.get("job_name")
    build_number = event.get("build_number")
    storage_path = event.get("storage_path", f"logs/{job_name}/{build_number}/console.log")

    if not job_name or not build_number:
        logger.warning("invalid_event", event=event)
        return

    metadata = LogMetadata(
        job_name=job_name,
        build_number=build_number,
        total_lines=0,
        total_size_bytes=0,
        storage_path=storage_path,
    )

    pipeline = LogProcessingPipeline()
    chunks = await pipeline.process(metadata)

    logger.info(
        "log_processed_via_kafka",
        job=job_name,
        build=build_number,
        chunks=len(chunks),
    )


async def main():
    logger.info("starting_log_processor_worker")

    consumer = KafkaConsumer(
        topic=f"{settings.kafka.topic_logs}-process",
        group_id=f"{settings.kafka.group_id}-processor",
    )
    await consumer.start()

    try:
        await consumer.consume(handle_process_event)
    finally:
        await consumer.stop()


if __name__ == "__main__":
    asyncio.run(main())
