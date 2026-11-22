"""Reranker provider implementations (Noop, FastEmbed ONNX CrossEncoder, HTTP API)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from backend.config import Settings

logger = logging.getLogger(__name__)


class NoopRerankProvider:
    """No-op reranker that keeps hybrid RRF ranking untouched."""

    def rerank(self, query: str, documents: list[str]) -> list[float] | None:
        """Return None to signal no reranking was applied."""
        return None


class FastEmbedRerankProvider:
    """Local ONNX cross-encoder reranker via fastembed."""

    def __init__(self, model_name: str = "Xenova/ms-marco-MiniLM-L-6-v2") -> None:
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            self._model = TextCrossEncoder(model_name=self.model_name)
        return self._model

    def rerank(self, query: str, documents: list[str]) -> list[float] | None:
        """Score each document against query using local ONNX cross-encoder."""
        if not documents:
            return []
        try:
            model = self._get_model()
            return [float(score) for score in model.rerank(query, documents)]
        except Exception as exc:
            logger.warning("FastEmbed rerank failed, falling back to RRF: %s", exc)
            return None


class HttpRerankProvider:
    """HTTP reranker supporting Cohere/Xinference/TEI-compatible endpoints with graceful fallback."""

    def __init__(
        self,
        url: str,
        model_name: str | None = None,
        timeout: float = 5.0,
    ) -> None:
        self.url = url
        self.model_name = model_name
        self.timeout = timeout

    def rerank(self, query: str, documents: list[str]) -> list[float] | None:
        """Send query/documents to external HTTP reranker; return None on error to preserve RRF."""
        if not documents:
            return []
        payload: dict[str, object] = {"query": query, "documents": documents}
        if self.model_name:
            payload["model"] = self.model_name

        try:
            resp = httpx.post(self.url, json=payload, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
            return self._parse_scores(data, len(documents))
        except Exception as exc:
            logger.warning("HTTP rerank at %s failed, falling back to RRF: %s", self.url, exc)
            return None

    @staticmethod
    def _parse_scores(data: object, doc_count: int) -> list[float] | None:
        if isinstance(data, dict):
            if "scores" in data and isinstance(data["scores"], list):
                scores = [float(x) for x in data["scores"]]
                return scores if len(scores) == doc_count else None
            results = data.get("results")
        elif isinstance(data, list):
            results = data
        else:
            return None

        if not isinstance(results, list):
            return None

        scores = [0.0] * doc_count
        seen = 0
        for item in results:
            if not isinstance(item, dict) or "index" not in item:
                continue
            idx = int(item["index"])
            if 0 <= idx < doc_count:
                score = item.get("relevance_score", item.get("score"))
                if score is not None:
                    scores[idx] = float(score)
                    seen += 1
        return scores if seen == doc_count else None


def create_rerank_provider(settings: Settings) -> NoopRerankProvider | FastEmbedRerankProvider | HttpRerankProvider:
    """Instantiate the configured rerank provider."""
    provider = settings.rerank_provider
    if provider == "fastembed":
        return FastEmbedRerankProvider(model_name=settings.rerank_model)
    if provider == "http":
        return HttpRerankProvider(url=settings.rerank_url, model_name=settings.rerank_model or None)
    return NoopRerankProvider()
