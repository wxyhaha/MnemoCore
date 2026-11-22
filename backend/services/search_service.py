"""Hybrid retrieval engine combining FTS5 BM25, sqlite-vec cosine KNN, RRF, and reranking."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone

from backend.db.repository import MemoryRepository
from backend.models.schemas import ClientOut, MemoryOut, SearchRequest, SearchResult, Space
from backend.providers.base import EmbeddingProvider, RerankProvider
from backend.services.auth import allowed_read_spaces
from backend.services.tokenizer import build_fts_query

RRF_K = 60


@dataclass
class _Candidate:
    seq_id: int
    memory: MemoryOut
    bm25_rank: int | None
    vec_rank: int | None
    vec_distance: float | None
    rrf_score: float


def _normalize_rerank_score(raw: float) -> float:
    if 0.0 <= raw <= 1.0:
        return raw
    clamped = max(-20.0, min(20.0, raw))
    return 1.0 / (1.0 + math.exp(-clamped))


class SearchService:
    """Hybrid search orchestrating ACL filtering, BM25 + Vector recall, RRF, and optional reranking."""

    def __init__(
        self,
        repo: MemoryRepository,
        embedder: EmbeddingProvider,
        reranker: RerankProvider,
    ) -> None:
        self.repo = repo
        self.embedder = embedder
        self.reranker = reranker

    def search(self, client: ClientOut, req: SearchRequest) -> list[SearchResult]:
        """Search active memories within client's authorized spaces."""
        permitted = allowed_read_spaces(client)
        if req.spaces is not None:
            for s in req.spaces:
                if s not in permitted:
                    raise PermissionError(
                        f"Client '{client.name}' is not allowed to read space '{s}'."
                    )
            target_spaces: list[Space] = req.spaces
        else:
            target_spaces = permitted

        if not target_spaces:
            return []

        fts_query = build_fts_query(req.query)
        fts_hits = self.repo.search_fts(fts_query, limit=30) if fts_query else []

        query_vec = self.embedder.embed([req.query])[0]
        vec_hits = self.repo.search_vec(query_vec, limit=30)

        bm25_ranks: dict[int, int] = {seq_id: idx + 1 for idx, (seq_id, _) in enumerate(fts_hits)}
        vec_ranks: dict[int, int] = {seq_id: idx + 1 for idx, (seq_id, _) in enumerate(vec_hits)}
        vec_distances: dict[int, float] = {seq_id: dist for seq_id, dist in vec_hits}
        candidate_ids = list({*bm25_ranks.keys(), *vec_ranks.keys()})

        if not candidate_ids:
            return []

        memories_by_seq = self.repo.get_memories_by_seq_ids(
            candidate_ids,
            allowed_spaces=target_spaces,
            status="active",
            project=req.project,
            category=req.category,
        )
        if not memories_by_seq:
            return []

        candidates: list[_Candidate] = []
        for seq_id, mem in memories_by_seq.items():
            b_rank = bm25_ranks.get(seq_id)
            v_rank = vec_ranks.get(seq_id)
            rrf = (1.0 / (RRF_K + b_rank) if b_rank else 0.0) + (
                1.0 / (RRF_K + v_rank) if v_rank else 0.0
            )
            candidates.append(
                _Candidate(
                    seq_id=seq_id,
                    memory=mem,
                    bm25_rank=b_rank,
                    vec_rank=v_rank,
                    vec_distance=vec_distances.get(seq_id),
                    rrf_score=rrf,
                )
            )

        candidates.sort(key=lambda c: c.rrf_score, reverse=True)
        top_candidates = candidates[:20]

        rerank_scores = self.reranker.rerank(
            req.query,
            [c.memory.content for c in top_candidates],
        )

        now = datetime.now(timezone.utc)
        max_possible_rrf = 2.0 / (RRF_K + 1)

        results: list[SearchResult] = []
        for idx, cand in enumerate(top_candidates):
            rrf_unit = cand.rrf_score / max_possible_rrf
            vec_sim = max(0.0, 1.0 - cand.vec_distance) if cand.vec_distance is not None else 0.0
            raw_rerank = rerank_scores[idx] if rerank_scores is not None else None
            if raw_rerank is not None:
                base_score = 0.75 * _normalize_rerank_score(raw_rerank) + 0.25 * rrf_unit
            else:
                base_score = 0.5 * rrf_unit + 0.5 * vec_sim

            mem = cand.memory
            pinned_boost = 0.08 if mem.pinned else 0.0
            importance_boost = 0.02 * (mem.importance - 3)
            updated_at = mem.updated_at
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (now - updated_at).total_seconds() / 86400.0)
            recency_boost = 0.03 if mem.pinned else 0.03 * math.exp(-age_days / 90.0)

            final_score = base_score * (1.0 + pinned_boost + importance_boost + recency_boost)
            results.append(
                SearchResult(
                    memory=mem,
                    score=round(final_score, 6),
                    bm25_rank=cand.bm25_rank,
                    vec_rank=cand.vec_rank,
                    rerank_score=round(raw_rerank, 6) if raw_rerank is not None else None,
                )
            )

        results.sort(key=lambda r: r.score, reverse=True)
        final_results = results[: req.top_k]
        self.repo.increment_access_count([r.memory.id for r in final_results])
        return final_results
