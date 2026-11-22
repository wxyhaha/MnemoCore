"""Tests for Chinese + English hybrid search, FTS5 safety, and reranking."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.providers.base import RerankProvider
from backend.providers.embedding import HashEmbeddingProvider
from backend.providers.reranker import HttpRerankProvider


def test_chinese_and_english_hybrid_search(
    api_client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    memories = [
        {
            "content": "项目 MnemoCore 使用 SQLite WAL 模式和 sqlite-vec 进行本地向量检索。",
            "space": "dev",
            "category": "episodic",
            "project": "MnemoCore",
            "tags": ["sqlite", "vector"],
            "importance": 4,
        },
        {
            "content": "偏好使用 FastAPI + Pydantic v2 构建本地后端服务，代码风格偏向清晰类型注解。",
            "space": "dev",
            "category": "profile",
            "project": "MnemoCore",
            "tags": ["python", "fastapi"],
            "importance": 5,
            "pinned": True,
        },
        {
            "content": "排查 WSL2 网络延迟问题时，优先检查 NAT 端口转发配置。",
            "space": "dev",
            "category": "procedural",
            "project": "infra",
            "tags": ["wsl2", "network"],
            "importance": 3,
        },
    ]
    for item in memories:
        r = api_client.post("/api/v1/memories", headers=admin_headers, json=item)
        assert r.status_code == 201, r.text

    # Chinese query targeting SQLite vector memory
    resp = api_client.post(
        "/api/v1/memories/search",
        headers=admin_headers,
        json={"query": "本地向量检索 SQLite", "spaces": ["dev"], "top_k": 3},
    )
    assert resp.status_code == 200, resp.text
    results = resp.json()
    assert len(results) >= 2
    assert "sqlite-vec" in results[0]["memory"]["content"]
    assert results[0]["bm25_rank"] is not None
    assert results[0]["vec_rank"] is not None

    # Project + category filtering
    resp_filtered = api_client.post(
        "/api/v1/memories/search",
        headers=admin_headers,
        json={
            "query": "FastAPI 后端",
            "spaces": ["dev"],
            "project": "MnemoCore",
            "category": "profile",
            "top_k": 5,
        },
    )
    assert resp_filtered.status_code == 200
    filtered = resp_filtered.json()
    assert len(filtered) == 1
    assert filtered[0]["memory"]["category"] == "profile"
    assert filtered[0]["memory"]["pinned"] is True


def test_fts5_special_characters_never_crash(
    api_client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    r = api_client.post(
        "/api/v1/memories",
        headers=admin_headers,
        json={
            "content": "C++20 coroutine and asyncio-task: v2.1 config uses @decorator & path/to/file.",
            "space": "dev",
            "category": "procedural",
        },
    )
    assert r.status_code == 201

    for tricky_query in [
        'C++ "asyncio-task": v2.1 @decorator /foo/bar * ?',
        "--- ::: !!!",
        "OR AND NOT NEAR",
    ]:
        resp = api_client.post(
            "/api/v1/memories/search",
            headers=admin_headers,
            json={"query": tricky_query, "top_k": 5},
        )
        assert resp.status_code == 200, f"Query failed: {tricky_query} -> {resp.text}"


def test_custom_reranker_overrides_order_and_http_fallback(tmp_path: Path) -> None:
    class ReverseReranker(RerankProvider):
        def rerank(self, query: str, documents: list[str]) -> list[float] | None:
            # Prefer document mentioning "alpha" strongly over "beta"
            return [0.95 if "alpha" in doc else 0.05 for doc in documents]

    settings = Settings(
        db_path=tmp_path / "rerank.db",
        export_dir=tmp_path / "exports",
        embedding_provider="hash",
        embedding_dim=64,
        rerank_provider="noop",
        admin_token="mc_rerank_admin",
    )
    app = create_app(
        settings=settings,
        embedder=HashEmbeddingProvider(dim=64),
        reranker=ReverseReranker(),
    )
    headers = {"Authorization": "Bearer mc_rerank_admin"}
    with TestClient(app) as client:
        client.post(
            "/api/v1/memories",
            headers=headers,
            json={"content": "数据库调优 beta 指南 beta beta", "space": "dev"},
        )
        client.post(
            "/api/v1/memories",
            headers=headers,
            json={"content": "数据库调优 alpha 方案", "space": "dev"},
        )
        resp = client.post(
            "/api/v1/memories/search",
            headers=headers,
            json={"query": "数据库调优 beta", "top_k": 2},
        )
        assert resp.status_code == 200
        hits = resp.json()
        assert len(hits) == 2
        assert "alpha" in hits[0]["memory"]["content"]
        assert hits[0]["rerank_score"] == 0.95

    # Verify HttpRerankProvider gracefully falls back to None when unreachable
    unreachable = HttpRerankProvider(url="http://127.0.0.1:59999/rerank", timeout=0.2)
    assert unreachable.rerank("q", ["doc1", "doc2"]) is None
