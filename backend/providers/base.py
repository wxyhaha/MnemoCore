"""Provider protocols for embeddings and reranking."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Interface for text embedding providers."""

    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into L2-normalized float vectors."""
        ...


@runtime_checkable
class RerankProvider(Protocol):
    """Interface for query-document reranking providers."""

    def rerank(self, query: str, documents: list[str]) -> list[float] | None:
        """Score documents relative to query, or return None if reranking is disabled/unavailable."""
        ...
