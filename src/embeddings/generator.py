"""Embedding generation using Sentence Transformers with batching."""

from __future__ import annotations

import asyncio
from functools import lru_cache

import structlog
from sentence_transformers import SentenceTransformer

from src.config import settings
from src.observability.metrics import EMBEDDING_LATENCY

logger = structlog.get_logger()


@lru_cache(maxsize=1)
def _load_model() -> SentenceTransformer:
    logger.info("loading_embedding_model", model=settings.llm.embedding_model)
    model = SentenceTransformer(settings.llm.embedding_model)
    logger.info("embedding_model_loaded")
    return model


class EmbeddingGenerator:
    """Generate embeddings with batching and async support."""

    def __init__(self):
        self._model: SentenceTransformer | None = None

    @property
    def model(self) -> SentenceTransformer:
        if self._model is None:
            self._model = _load_model()
        return self._model

    def embed(self, text: str) -> list[float]:
        return self.model.encode(text, normalize_embeddings=True).tolist()

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        embeddings = self.model.encode(
            texts,
            normalize_embeddings=True,
            batch_size=64,
            show_progress_bar=False,
        )
        return embeddings.tolist()

    async def embed_batch(
        self, texts: list[str], batch_size: int = 64
    ) -> list[list[float]]:
        """Async-friendly batch embedding — runs model in thread pool."""
        import time

        all_embeddings: list[list[float]] = []

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            start = time.monotonic()

            embeddings = await asyncio.to_thread(
                self.model.encode,
                batch,
                normalize_embeddings=True,
                batch_size=batch_size,
                show_progress_bar=False,
            )

            EMBEDDING_LATENCY.observe(time.monotonic() - start)
            all_embeddings.extend(embeddings.tolist())

        return all_embeddings

    async def embed_single(self, text: str) -> list[float]:
        return await asyncio.to_thread(self.embed, text)
