"""Embedding provider implementations (FastEmbed ONNX, Ollama HTTP, deterministic Hash)."""

from __future__ import annotations

import hashlib
import math
import re
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from backend.config import Settings

_TOKEN_RE = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]", re.UNICODE)


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


class HashEmbeddingProvider:
    """Deterministic local feature-hashing embedder for offline tests and zero-download fallback."""

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        lowered = text.lower().strip()
        if not lowered:
            return vec

        tokens = _TOKEN_RE.findall(lowered)
        features: list[str] = list(tokens)
        # Add character bigrams for stronger phrase sensitivity across CJK and ASCII
        for i in range(len(lowered) - 1):
            bg = lowered[i : i + 2]
            if not bg.isspace():
                features.append(f"bg:{bg}")

        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            raw = int.from_bytes(digest, "little")
            idx = raw % self.dim
            sign = 1.0 if ((raw >> 63) & 1) == 0 else -1.0
            vec[idx] += sign

        return _l2_normalize(vec)

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts using deterministic hashed n-gram projections."""
        return [self._embed_one(t) for t in texts]


class FastEmbedProvider:
    """Local ONNX Runtime embedding provider powered by fastembed."""

    def __init__(self, model_name: str = "BAAI/bge-small-zh-v1.5", dim: int = 512) -> None:
        self.model_name = model_name
        self.dim = dim
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts lazily loading the local ONNX model on first call."""
        if not texts:
            return []
        model = self._get_model()
        vectors = [vec.tolist() for vec in model.embed(texts)]
        if vectors:
            self.dim = len(vectors[0])
        return vectors


class OllamaEmbeddingProvider:
    """Embedding provider calling a local Ollama /api/embed endpoint."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model_name: str = "bge-m3:latest",
        dim: int = 1024,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.dim = dim
        self.timeout = timeout

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Call Ollama /api/embed synchronously for a batch of texts."""
        if not texts:
            return []
        resp = httpx.post(
            f"{self.base_url}/api/embed",
            json={"model": self.model_name, "input": texts},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        embeddings = data.get("embeddings") or []
        if embeddings:
            self.dim = len(embeddings[0])
        return [_l2_normalize([float(x) for x in vec]) for vec in embeddings]


def create_embedding_provider(settings: Settings) -> HashEmbeddingProvider | FastEmbedProvider | OllamaEmbeddingProvider:
    """Instantiate the configured embedding provider."""
    provider = settings.embedding_provider
    if provider == "hash":
        return HashEmbeddingProvider(dim=settings.embedding_dim)
    if provider == "ollama":
        return OllamaEmbeddingProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.embedding_model,
            dim=settings.embedding_dim,
        )
    return FastEmbedProvider(
        model_name=settings.embedding_model,
        dim=settings.embedding_dim,
    )
