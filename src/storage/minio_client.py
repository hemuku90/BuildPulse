"""MinIO/S3 object storage client for raw log persistence."""

from __future__ import annotations

import asyncio
import io
from collections.abc import AsyncIterator
from functools import lru_cache

import structlog
from minio import Minio
from minio.error import S3Error

from src.config import settings

logger = structlog.get_logger()


@lru_cache(maxsize=1)
def _get_minio_client() -> Minio:
    return Minio(
        settings.minio.endpoint,
        access_key=settings.minio.access_key,
        secret_key=settings.minio.secret_key,
        secure=settings.minio.secure,
    )


class MinIOStorage:
    """Object storage for raw Jenkins logs with streaming support."""

    def __init__(self):
        self.client = _get_minio_client()
        self.bucket = settings.minio.bucket

    def ensure_bucket(self):
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)
            logger.info("created_bucket", bucket=self.bucket)

    async def upload_bytes(
        self, path: str, data: bytes, append: bool = False
    ):
        """Upload bytes to MinIO. For append mode, downloads existing + appends."""

        def _upload():
            if append:
                try:
                    existing = self.client.get_object(self.bucket, path)
                    existing_data = existing.read()
                    existing.close()
                    data_to_write = existing_data + data
                except S3Error:
                    data_to_write = data
            else:
                data_to_write = data

            stream = io.BytesIO(data_to_write)
            self.client.put_object(
                self.bucket,
                path,
                stream,
                length=len(data_to_write),
                content_type="text/plain",
            )

        await asyncio.to_thread(_upload)

    async def upload_file(self, path: str, file_path: str):
        def _upload():
            self.client.fput_object(self.bucket, path, file_path)

        await asyncio.to_thread(_upload)

    async def download_bytes(self, path: str) -> bytes:
        def _download():
            response = self.client.get_object(self.bucket, path)
            data = response.read()
            response.close()
            return data

        return await asyncio.to_thread(_download)

    async def stream_object(
        self, path: str, chunk_size: int = 1024 * 1024
    ) -> AsyncIterator[bytes]:
        """Stream object content in chunks — memory efficient for large files."""

        def _get_object():
            return self.client.get_object(self.bucket, path)

        response = await asyncio.to_thread(_get_object)

        try:
            while True:
                chunk = await asyncio.to_thread(response.read, chunk_size)
                if not chunk:
                    break
                yield chunk
        finally:
            await asyncio.to_thread(response.close)

    async def object_exists(self, path: str) -> bool:
        def _stat():
            try:
                self.client.stat_object(self.bucket, path)
                return True
            except S3Error:
                return False

        return await asyncio.to_thread(_stat)

    async def list_objects(self, prefix: str) -> list[str]:
        def _list():
            objects = self.client.list_objects(self.bucket, prefix=prefix)
            return [obj.object_name for obj in objects]

        return await asyncio.to_thread(_list)

    async def delete_object(self, path: str):
        await asyncio.to_thread(self.client.remove_object, self.bucket, path)
