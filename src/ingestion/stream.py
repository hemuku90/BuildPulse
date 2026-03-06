"""Memory-efficient log streaming utilities for 10GB+ files."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import IO

import structlog

from src.storage.minio_client import MinIOStorage

logger = structlog.get_logger()


async def stream_log_lines(
    storage: MinIOStorage,
    storage_path: str,
    batch_size: int = 1000,
) -> AsyncIterator[list[tuple[int, str]]]:
    """Yield batches of (line_number, line_text) from stored log.

    Never loads the entire file into memory — processes in streaming fashion.
    """
    line_number = 0
    batch: list[tuple[int, str]] = []
    remainder = ""

    async for chunk_bytes in storage.stream_object(storage_path):
        text = remainder + chunk_bytes.decode("utf-8", errors="replace")
        lines = text.split("\n")
        remainder = lines.pop()  # Last element may be incomplete

        for line in lines:
            line_number += 1
            batch.append((line_number, line))

            if len(batch) >= batch_size:
                yield batch
                batch = []

    # Handle final remainder
    if remainder:
        line_number += 1
        batch.append((line_number, remainder))

    if batch:
        yield batch


def stream_log_lines_sync(
    file_handle: IO[bytes],
    batch_size: int = 1000,
) -> list[tuple[int, str]]:
    """Synchronous line streaming for local file processing."""
    line_number = 0
    batch: list[tuple[int, str]] = []

    for raw_line in file_handle:
        line_number += 1
        line = raw_line.decode("utf-8", errors="replace").rstrip("\n")
        batch.append((line_number, line))

        if len(batch) >= batch_size:
            yield batch
            batch = []

    if batch:
        yield batch
