"""Log collection service — downloads and stores Jenkins build logs."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import structlog

from src.config import settings
from src.jenkins.client import JenkinsClient
from src.models.schemas import LogMetadata
from src.observability.metrics import (
    LOG_COLLECTION_DURATION,
    LOG_COLLECTION_ERRORS,
    LOGS_COLLECTED_TOTAL,
)
from src.storage.minio_client import MinIOStorage

logger = structlog.get_logger()

# In-process queue for webhook-triggered collections
_collection_queue: asyncio.Queue[tuple[str, int]] = asyncio.Queue(maxsize=10000)


async def enqueue_log_collection(job_name: str, build_number: int):
    await _collection_queue.put((job_name, build_number))
    logger.info("enqueued_log_collection", job=job_name, build=build_number)


class LogCollector:
    """Streams logs from Jenkins to object storage without loading into memory."""

    def __init__(
        self,
        jenkins: JenkinsClient | None = None,
        storage: MinIOStorage | None = None,
    ):
        self.jenkins = jenkins or JenkinsClient()
        self.storage = storage or MinIOStorage()

    async def collect_build_log(
        self, job_name: str, build_number: int
    ) -> LogMetadata:
        """Stream a build log from Jenkins to MinIO and return metadata."""
        log = logger.bind(job=job_name, build=build_number)
        log.info("collecting_log")

        import time

        start = time.monotonic()
        storage_path = f"logs/{job_name}/{build_number}/console.log"
        total_bytes = 0
        total_lines = 0
        has_error = False
        has_stacktrace = False
        error_count = 0
        warning_count = 0

        try:
            # Stream directly from Jenkins to MinIO (memory-efficient for 10GB+ logs)
            chunks: list[bytes] = []
            buffer_size = 0
            flush_threshold = 10 * 1024 * 1024  # Flush every 10MB

            async for chunk in self.jenkins.stream_console_log(
                job_name, build_number
            ):
                total_bytes += len(chunk)
                text = chunk.decode("utf-8", errors="replace")
                total_lines += text.count("\n")

                if b"ERROR" in chunk or b"FATAL" in chunk:
                    error_count += text.upper().count("ERROR")
                    has_error = True
                if b"WARNING" in chunk or b"WARN" in chunk:
                    warning_count += text.upper().count("WARN")
                if b"Traceback" in chunk or b"at " in chunk:
                    has_stacktrace = True

                chunks.append(chunk)
                buffer_size += len(chunk)

                # Flush to storage periodically to keep memory bounded
                if buffer_size >= flush_threshold:
                    await self.storage.upload_bytes(
                        storage_path,
                        b"".join(chunks),
                        append=total_bytes > buffer_size,
                    )
                    chunks.clear()
                    buffer_size = 0

            # Final flush
            if chunks:
                await self.storage.upload_bytes(
                    storage_path,
                    b"".join(chunks),
                    append=total_bytes > buffer_size,
                )

            elapsed = time.monotonic() - start
            LOG_COLLECTION_DURATION.observe(elapsed)
            LOGS_COLLECTED_TOTAL.inc()

            log.info(
                "log_collected",
                size_bytes=total_bytes,
                lines=total_lines,
                elapsed=f"{elapsed:.2f}s",
            )

            return LogMetadata(
                job_name=job_name,
                build_number=build_number,
                total_lines=total_lines,
                total_size_bytes=total_bytes,
                error_count=error_count,
                warning_count=warning_count,
                has_stacktrace=has_stacktrace,
                storage_path=storage_path,
            )

        except Exception as e:
            LOG_COLLECTION_ERRORS.inc()
            log.error("log_collection_failed", error=str(e))
            raise

    async def poll_failed_builds(self, job_names: list[str]):
        """Continuously poll Jenkins for failed builds."""
        seen: set[tuple[str, int]] = set()

        while True:
            for job_name in job_names:
                try:
                    builds = await self.jenkins.get_failed_builds(job_name, limit=5)
                    for build in builds:
                        key = (build.job_name, build.build_number)
                        if key not in seen:
                            seen.add(key)
                            await enqueue_log_collection(
                                build.job_name, build.build_number
                            )
                except Exception as e:
                    logger.error(
                        "poll_error", job=job_name, error=str(e)
                    )

            await asyncio.sleep(settings.jenkins.poll_interval_seconds)

    async def process_queue(self):
        """Process enqueued log collection tasks."""
        while True:
            job_name, build_number = await _collection_queue.get()
            try:
                metadata = await self.collect_build_log(job_name, build_number)
                # Trigger downstream processing
                from src.ingestion.processor import LogProcessingPipeline

                pipeline = LogProcessingPipeline()
                await pipeline.process(metadata)
            except Exception as e:
                logger.error(
                    "queue_processing_error",
                    job=job_name,
                    build=build_number,
                    error=str(e),
                )
            finally:
                _collection_queue.task_done()
