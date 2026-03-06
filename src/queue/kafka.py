"""Kafka producer/consumer for distributed log processing."""

from __future__ import annotations

import json
from typing import Any, Callable

import structlog
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from src.config import settings

logger = structlog.get_logger()


class KafkaProducer:
    """Async Kafka producer for publishing log collection events."""

    def __init__(self):
        self._producer: AIOKafkaProducer | None = None

    async def start(self):
        self._producer = AIOKafkaProducer(
            bootstrap_servers=settings.kafka.bootstrap_servers,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            compression_type="lz4",
            acks="all",
            max_batch_size=1024 * 1024,  # 1MB
        )
        await self._producer.start()
        logger.info("kafka_producer_started")

    async def stop(self):
        if self._producer:
            await self._producer.stop()

    async def publish_log_event(self, job_name: str, build_number: int, event_type: str):
        if not self._producer:
            raise RuntimeError("Producer not started")

        message = {
            "job_name": job_name,
            "build_number": build_number,
            "event_type": event_type,
        }
        await self._producer.send(
            settings.kafka.topic_logs,
            value=message,
            key=f"{job_name}-{build_number}".encode(),
        )

    async def publish_diagnosis(self, diagnosis: dict[str, Any]):
        if not self._producer:
            raise RuntimeError("Producer not started")

        await self._producer.send(
            settings.kafka.topic_diagnosis,
            value=diagnosis,
            key=diagnosis.get("job_name", "unknown").encode(),
        )


class KafkaConsumer:
    """Async Kafka consumer for processing log events."""

    def __init__(self, topic: str | None = None, group_id: str | None = None):
        self.topic = topic or settings.kafka.topic_logs
        self.group_id = group_id or settings.kafka.group_id
        self._consumer: AIOKafkaConsumer | None = None

    async def start(self):
        self._consumer = AIOKafkaConsumer(
            self.topic,
            bootstrap_servers=settings.kafka.bootstrap_servers,
            group_id=self.group_id,
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            auto_offset_reset="earliest",
            enable_auto_commit=True,
            auto_commit_interval_ms=5000,
            max_poll_records=100,
        )
        await self._consumer.start()
        logger.info("kafka_consumer_started", topic=self.topic, group=self.group_id)

    async def stop(self):
        if self._consumer:
            await self._consumer.stop()

    async def consume(self, handler: Callable[[dict[str, Any]], Any]):
        """Process messages with the given handler function."""
        if not self._consumer:
            raise RuntimeError("Consumer not started")

        async for msg in self._consumer:
            try:
                await handler(msg.value)
            except Exception as e:
                logger.error(
                    "message_processing_error",
                    topic=msg.topic,
                    offset=msg.offset,
                    error=str(e),
                )
