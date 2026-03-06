"""Knowledge base manager for CI/CD troubleshooting context."""

from __future__ import annotations

import os
from pathlib import Path

import structlog

from src.embeddings.generator import EmbeddingGenerator
from src.vectordb.pgvector import PgVectorStore

logger = structlog.get_logger()

KB_DIR = Path(__file__).parent.parent.parent / "knowledge_base"


class KnowledgeBase:
    """Loads and searches the structured troubleshooting knowledge base."""

    def __init__(self):
        self.embedder = EmbeddingGenerator()
        self.vector_store = PgVectorStore()
        self._documents: dict[str, str] = {}

    def load_documents(self):
        """Load all knowledge base markdown files."""
        if not KB_DIR.exists():
            logger.warning("knowledge_base_dir_not_found", path=str(KB_DIR))
            return

        for md_file in KB_DIR.glob("*.md"):
            content = md_file.read_text(encoding="utf-8")
            self._documents[md_file.stem] = content
            logger.info("loaded_kb_document", name=md_file.stem)

    def get_document(self, name: str) -> str | None:
        return self._documents.get(name)

    def search_local(self, query: str, top_k: int = 3) -> list[tuple[str, str]]:
        """Simple keyword search across local KB documents."""
        query_lower = query.lower()
        results = []

        for name, content in self._documents.items():
            # Score by keyword overlap
            score = sum(1 for word in query_lower.split() if word in content.lower())
            if score > 0:
                results.append((score, name, content))

        results.sort(reverse=True, key=lambda x: x[0])
        return [(name, content) for _, name, content in results[:top_k]]

    async def search_semantic(
        self, query: str, top_k: int = 3
    ) -> list[dict]:
        """Semantic search through vectorized KB entries."""
        embedding = await self.embedder.embed_single(query)
        results = await self.vector_store.search_historical(
            query_embedding=embedding,
            limit=top_k,
        )
        return results
