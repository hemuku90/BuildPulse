"""Standalone log collector worker — runs as a separate process."""

from __future__ import annotations

import asyncio

import structlog

from src.config import settings
from src.ingestion.collector import LogCollector
from src.queue.kafka import KafkaConsumer

logger = structlog.get_logger()


async def handle_log_event(event: dict):
    """Process a log collection event from Kafka."""
    job_name = event.get("job_name")
    build_number = event.get("build_number")
    event_type = event.get("event_type", "collect")

    if not job_name or not build_number:
        logger.warning("invalid_event", event=event)
        return

    collector = LogCollector()
    metadata = await collector.collect_build_log(job_name, build_number)
    logger.info(
        "log_collected_via_kafka",
        job=job_name,
        build=build_number,
        size=metadata.total_size_bytes,
    )


async def main():
    logger.info("starting_log_collector_worker")

    consumer = KafkaConsumer(topic=settings.kafka.topic_logs)
    await consumer.start()

    try:
        await consumer.consume(handle_log_event)
    finally:
        await consumer.stop()


if __name__ == "__main__":
    asyncio.run(main())
