"""Dedicated embedding generation worker for horizontal scaling."""

from __future__ import annotations

import asyncio

import structlog

from src.embeddings.generator import EmbeddingGenerator
from src.queue.kafka import KafkaConsumer
from src.vectordb.pgvector import PgVectorStore

logger = structlog.get_logger()


async def handle_embedding_event(event: dict):
    """Generate embeddings for pre-chunked log data."""
    chunks_data = event.get("chunks", [])
    if not chunks_data:
        return

    embedder = EmbeddingGenerator()
    store = PgVectorStore()

    texts = [c["chunk_text"] for c in chunks_data]
    embeddings = await embedder.embed_batch(texts)

    from src.models.schemas import LogChunk

    chunks = [LogChunk(**c) for c in chunks_data]
    await store.upsert_chunks(chunks, embeddings)

    logger.info("embeddings_generated", count=len(embeddings))


async def main():
    logger.info("starting_embedding_worker")

    consumer = KafkaConsumer(
        topic="embedding-tasks",
        group_id="aiops-embedders",
    )
    await consumer.start()

    try:
        await consumer.consume(handle_embedding_event)
    finally:
        await consumer.stop()


if __name__ == "__main__":
    asyncio.run(main())
