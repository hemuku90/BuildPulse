"""Log processing pipeline — orchestrates chunking, embedding, and storage."""

from __future__ import annotations

import structlog

from src.chunking.engine import LogChunkingEngine
from src.config import settings
from src.embeddings.generator import EmbeddingGenerator
from src.ingestion.stream import stream_log_lines
from src.models.schemas import LogChunk, LogMetadata
from src.observability.metrics import (
    CHUNKS_GENERATED_TOTAL,
    EMBEDDINGS_GENERATED_TOTAL,
    LOG_PROCESSING_DURATION,
)
from src.storage.minio_client import MinIOStorage
from src.vectordb.pgvector import PgVectorStore

logger = structlog.get_logger()


class LogProcessingPipeline:
    """End-to-end pipeline: stored log -> chunks -> embeddings -> vector DB."""

    def __init__(self):
        self.storage = MinIOStorage()
        self.chunker = LogChunkingEngine()
        self.embedder = EmbeddingGenerator()
        self.vector_store = PgVectorStore()

    async def process(self, metadata: LogMetadata) -> list[LogChunk]:
        """Process a stored log file through the full pipeline."""
        import time

        start = time.monotonic()
        log = logger.bind(job=metadata.job_name, build=metadata.build_number)
        log.info("processing_log", size=metadata.total_size_bytes)

        all_chunks: list[LogChunk] = []

        # Step 1: Stream log lines and chunk them
        async for line_batch in stream_log_lines(
            self.storage, metadata.storage_path
        ):
            chunks = self.chunker.chunk_lines(
                lines=line_batch,
                job_name=metadata.job_name,
                build_number=metadata.build_number,
            )
            all_chunks.extend(chunks)

        # Finalize any remaining buffer
        final_chunks = self.chunker.flush(
            metadata.job_name, metadata.build_number
        )
        all_chunks.extend(final_chunks)

        CHUNKS_GENERATED_TOTAL.inc(len(all_chunks))
        log.info("chunks_created", count=len(all_chunks))

        if not all_chunks:
            log.warning("no_chunks_generated")
            return []

        # Step 2: Generate embeddings in batches
        texts = [c.chunk_text for c in all_chunks]
        embeddings = await self.embedder.embed_batch(texts, batch_size=64)
        EMBEDDINGS_GENERATED_TOTAL.inc(len(embeddings))

        # Step 3: Store in vector DB
        await self.vector_store.upsert_chunks(all_chunks, embeddings)

        elapsed = time.monotonic() - start
        LOG_PROCESSING_DURATION.observe(elapsed)

        log.info(
            "processing_complete",
            chunks=len(all_chunks),
            elapsed=f"{elapsed:.2f}s",
        )
        return all_chunks
