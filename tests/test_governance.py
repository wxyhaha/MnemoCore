"""Tests for local LLM governance, smart ingestion, and static web UI serving."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.models.schemas import GovernanceProposal, MemoryOut, Space
from backend.providers.embedding import HashEmbeddingProvider
from backend.providers.llm import NoopLLMProvider, OllamaLLMProvider
from backend.providers.reranker import NoopRerankProvider


def test_noop_llm_ingest_dev_and_personal_inbox(
    api_client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    dev_res = api_client.post(
        "/api/v1/memories/ingest",
        headers=admin_headers,
        json={
            "raw_text": "  使用 FastAPI lifespan 管理后台任务。  ",
            "space": "dev",
            "project": "MnemoCore",
        },
    )
    assert dev_res.status_code == 200, dev_res.text
    dev_data = dev_res.json()
    assert dev_data["status"] == "applied"
    assert dev_data["action"] == "ADD"
    assert dev_data["memory"]["content"] == "使用 FastAPI lifespan 管理后台任务。"
    assert dev_data["memory"]["status"] == "active"

    personal_res = api_client.post(
        "/api/v1/memories/ingest",
        headers=admin_headers,
        json={
            "raw_text": "下个月计划去做一次体检。",
            "space": "personal",
        },
    )
    assert personal_res.status_code == 200, personal_res.text
    p_data = personal_res.json()
    assert p_data["status"] == "queued_for_review"
    assert p_data["memory"]["status"] == "pending_review"


def test_ollama_llm_provider_parsing_and_fallback(monkeypatch) -> None:
    class FakeResponse:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._payload

    def fake_post_update(*args, **kwargs):
        return FakeResponse(
            {
                "message": {
                    "content": '```json\n{"action": "UPDATE", "content": "开发机已升级至 Windows 11 32GB RAM", "category": "profile", "tags": ["hardware", "windows"], "importance": 5, "target_memory_id": "mem-1", "reason": "hardware changed"}\n```'
                }
            }
        )

    monkeypatch.setattr(httpx, "post", fake_post_update)
    provider = OllamaLLMProvider(base_url="http://127.0.0.1:11434", model_name="qwen2.5:3b")
    proposal = provider.extract_and_classify("现在主力机换成了 Windows 11 32G 内存", "dev", [])
    assert proposal.action == "UPDATE"
    assert proposal.category == "profile"
    assert proposal.importance == 5
    assert proposal.target_memory_id == "mem-1"
    assert proposal.tags == ["hardware", "windows"]

    # Network failure falls back gracefully to ADD
    def fake_post_error(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(httpx, "post", fake_post_error)
    fallback = provider.extract_and_classify("  保留原文不丢失  ", "dev", [])
    assert fallback.action == "ADD"
    assert fallback.content == "保留原文不丢失"
    assert fallback.reason == "ollama_fallback"


def test_governance_update_noop_and_personal_conflict_queue(tmp_path: Path) -> None:
    class ScriptedLLM:
        def __init__(self) -> None:
            self.mode = "update"

        def extract_and_classify(
            self, raw_text: str, space: Space, candidates: list[MemoryOut]
        ) -> GovernanceProposal:
            target = candidates[0].id if candidates else None
            if self.mode == "noop":
                return GovernanceProposal(
                    action="NOOP",
                    content=raw_text,
                    reason="already_recorded",
                )
            if self.mode == "update" and target:
                return GovernanceProposal(
                    action="UPDATE",
                    content="主力开发环境为 Windows 11 + RTX 3050 4GB",
                    category="profile",
                    tags=["windows", "gpu"],
                    importance=5,
                    target_memory_id=target,
                    reason="gpu_detail_added",
                )
            return GovernanceProposal(action="ADD", content=raw_text, category="episodic")

    llm = ScriptedLLM()
    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "gov.db",
        export_dir=tmp_path / "exports",
        embedding_provider="hash",
        embedding_dim=64,
        rerank_provider="noop",
        llm_provider="ollama",
        admin_token="mc_gov_admin",
    )
    app = create_app(
        settings=settings,
        embedder=HashEmbeddingProvider(dim=64),
        reranker=NoopRerankProvider(),
        llm_provider=llm,
    )
    headers = {"Authorization": "Bearer mc_gov_admin"}

    with TestClient(app) as client:
        # Seed a dev memory first
        seed = client.post(
            "/api/v1/memories",
            headers=headers,
            json={"content": "主力开发环境为 Windows 11", "space": "dev", "category": "profile"},
        )
        assert seed.status_code == 201
        seed_id = seed.json()["id"]

        # Ingest conflicting update in dev -> auto-applied onto seed_id
        upd = client.post(
            "/api/v1/memories/ingest",
            headers=headers,
            json={"raw_text": "Windows 11 开发机带 RTX 3050 4GB 显存", "space": "dev"},
        )
        assert upd.status_code == 200
        upd_data = upd.json()
        assert upd_data["status"] == "applied"
        assert upd_data["action"] == "UPDATE"
        assert upd_data["memory"]["id"] == seed_id
        assert "RTX 3050" in upd_data["memory"]["content"]

        # Check NOOP skips creation
        llm.mode = "noop"
        noop_res = client.post(
            "/api/v1/memories/ingest",
            headers=headers,
            json={"raw_text": "今天天气不错", "space": "dev"},
        )
        assert noop_res.status_code == 200
        assert noop_res.json()["status"] == "skipped"
        assert noop_res.json()["action"] == "NOOP"

        # Seed & approve a personal memory, then trigger UPDATE -> queues in Inbox instead of mutating silently
        p_seed = client.post(
            "/api/v1/memories",
            headers=headers,
            json={"content": "平时常喝美式咖啡", "space": "personal", "category": "profile"},
        )
        p_id = p_seed.json()["id"]
        client.post(f"/api/v1/inbox/{p_id}/approve", headers=headers)

        llm.mode = "update"
        p_upd = client.post(
            "/api/v1/memories/ingest",
            headers=headers,
            json={"raw_text": "最近改喝燕麦拿铁，尽量少喝美式咖啡", "space": "personal"},
        )
        assert p_upd.status_code == 200
        p_upd_data = p_upd.json()
        assert p_upd_data["status"] == "queued_for_review"
        assert p_upd_data["memory"]["status"] == "pending_review"
        assert f"target:{p_id}" in p_upd_data["memory"]["tags"]

        # Verify async_mode queues and completes cleanly
        llm.mode = "add"
        async_res = client.post(
            "/api/v1/memories/ingest",
            headers=headers,
            json={"raw_text": "异步写入一条测试记忆", "space": "dev", "async_mode": True},
        )
        assert async_res.status_code == 200
        assert async_res.json()["status"] == "queued_background"


def test_static_web_ui_serving(tmp_path: Path) -> None:
    dist_dir = tmp_path / "web_dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><html><title>MnemoCore</title></html>", encoding="utf-8")
    (dist_dir / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")

    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "spa.db",
        web_dist_dir=dist_dir,
        embedding_provider="hash",
        embedding_dim=64,
        rerank_provider="noop",
        admin_token="mc_spa_admin",
    )
    app = create_app(
        settings=settings,
        embedder=HashEmbeddingProvider(dim=64),
        reranker=NoopRerankProvider(),
    )
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "MnemoCore" in root.text

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text

        # Unknown /api/ path still returns 404 JSON rather than SPA index.html
        missing_api = client.get("/api/v1/nonexistent")
        assert missing_api.status_code == 404

        # /clients/me verifies token cleanly
        me = client.get("/api/v1/clients/me", headers={"Authorization": "Bearer mc_spa_admin"})
        assert me.status_code == 200
        assert me.json()["name"] == "admin"
        assert me.json()["is_admin"] is True


def test_extraction_gate_and_conversation_ingest(
    api_client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    # Trivial greeting skipped immediately
    trivial = api_client.post(
        "/api/v1/memories/ingest",
        headers=admin_headers,
        json={"raw_text": "谢谢！", "space": "dev"},
    )
    assert trivial.status_code == 200
    assert trivial.json()["status"] == "skipped"
    assert trivial.json()["reason"] in {"trivial_or_too_short", "trivial_chitchat"}

    # Secret API key blocked by gate
    secret = api_client.post(
        "/api/v1/memories/ingest",
        headers=admin_headers,
        json={"raw_text": "我的测试密钥是 sk-1234567890abcdef123456", "space": "dev"},
    )
    assert secret.status_code == 200
    assert secret.json()["status"] == "skipped"
    assert secret.json()["reason"] == "sensitive_credential_blocked"

    # Injected [个人记忆参考] footer is stripped before storing
    with_footer = api_client.post(
        "/api/v1/memories/ingest",
        headers=admin_headers,
        json={
            "raw_text": "我们决定把项目构建工具统一成 Vite。\n\n[个人记忆参考]\n- [dev] 旧记忆不应被重复写入",
            "space": "dev",
        },
    )
    assert with_footer.status_code == 200
    assert with_footer.json()["status"] == "applied"
    stored_content = with_footer.json()["memory"]["content"]
    assert "[个人记忆参考]" not in stored_content
    assert "Vite" in stored_content

    # Multi-turn conversation ingestion requires a real/non-noop LLM provider
    conv_noop = api_client.post(
        "/api/v1/memories/ingest/conversation",
        headers=admin_headers,
        json={
            "space": "dev",
            "messages": [{"role": "user", "content": "后端接口统一采用 FastAPI + Pydantic v2"}],
        },
    )
    assert conv_noop.status_code == 400
    assert "llm_provider=noop" in conv_noop.json()["detail"]


def test_conversation_ingest_with_llm_provider(tmp_path: Path) -> None:
    class DistillLLM:
        def extract_and_classify(
            self, raw_text: str, space: Space, candidates: list[MemoryOut]
        ) -> GovernanceProposal:
            return GovernanceProposal(
                action="ADD",
                content="后端统一采用 FastAPI + Pydantic v2 进行接口校验。",
                category="procedural",
                tags=["fastapi", "pydantic"],
                importance=4,
                reason="distilled_from_chat",
            )

    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "conv.db",
        embedding_provider="hash",
        embedding_dim=64,
        rerank_provider="noop",
        llm_provider="ollama",
        admin_token="mc_conv_admin",
    )
    app = create_app(
        settings=settings,
        embedder=HashEmbeddingProvider(dim=64),
        reranker=NoopRerankProvider(),
        llm_provider=DistillLLM(),
    )
    headers = {"Authorization": "Bearer mc_conv_admin"}
    with TestClient(app) as client:
        conv_sync = client.post(
            "/api/v1/memories/ingest/conversation",
            headers=headers,
            json={
                "space": "dev",
                "project": "MnemoCore",
                "async_mode": False,
                "messages": [
                    {"role": "system", "content": "System prompt"},
                    {"role": "user", "content": "好的"},
                    {"role": "user", "content": "后端接口统一采用 FastAPI + Pydantic v2"},
                    {"role": "assistant", "content": "收到，已确认采用 FastAPI 与 Pydantic v2 校验。"},
                ],
            },
        )
        assert conv_sync.status_code == 200, conv_sync.text
        data = conv_sync.json()
        assert data["status"] == "completed"
        assert data["chunks_submitted"] == 1
        assert data["results"][0]["status"] == "applied"
        assert "FastAPI + Pydantic v2" in data["results"][0]["memory"]["content"]

        conv_async = client.post(
            "/api/v1/memories/ingest/conversation",
            headers=headers,
            json={
                "space": "personal",
                "async_mode": True,
                "messages": [
                    {"role": "user", "content": "我今年准备每周跑两次五公里。"},
                    {"role": "assistant", "content": "很好的锻炼计划！"},
                ],
            },
        )
        assert conv_async.status_code == 200
        assert conv_async.json()["status"] == "queued_background"
        assert conv_async.json()["chunks_submitted"] == 1


def test_cloud_llm_length_threshold_and_personal_privacy_routing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from backend.providers.llm import OpenAICompatibleCloudLLMProvider

    class FakeHttpResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self):
            return self._payload

    def fake_cloud_post(*args, **kwargs):
        return FakeHttpResponse(
            {
                "choices": [
                    {
                        "message": {
                            "content": '{"memories": [{"content": "裤长偏好约 94~96cm、直筒微宽松、无加绒", "category": "profile", "tags": ["wardrobe"], "importance": 4, "reason": "long_chat_summary"}]}'
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(httpx, "post", fake_cloud_post)

    class LocalStubLLM:
        def extract_and_classify(
            self, raw_text: str, space: Space, candidates: list[MemoryOut]
        ) -> GovernanceProposal:
            return GovernanceProposal(
                action="ADD",
                content="本地提炼结果",
                category="episodic",
                reason="local_stub",
            )

    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "cloud_route.db",
        embedding_provider="hash",
        embedding_dim=64,
        rerank_provider="noop",
        llm_provider="ollama",
        cloud_threshold_chars=100,
        allow_cloud_for_personal=False,
        admin_token="mc_cloud_admin",
    )
    cloud_provider = OpenAICompatibleCloudLLMProvider(
        base_url="https://api.deepseek.com/v1",
        api_key="sk-test-fake",
        model_name="deepseek-chat",
    )
    app = create_app(
        settings=settings,
        embedder=HashEmbeddingProvider(dim=64),
        reranker=NoopRerankProvider(),
        llm_provider=LocalStubLLM(),
        cloud_llm_provider=cloud_provider,
    )
    headers = {"Authorization": "Bearer mc_cloud_admin"}

    with TestClient(app) as client:
        # 1. Short dev conversation (<= 100 chars) stays local
        short_res = client.post(
            "/api/v1/memories/ingest/conversation",
            headers=headers,
            json={
                "space": "dev",
                "async_mode": False,
                "messages": [{"role": "user", "content": "使用 FastAPI 做接口服务。"}],
            },
        )
        assert short_res.status_code == 200
        assert short_res.json()["engine_used"] == "local"

        # 2. Long dev conversation (> 100 chars) routes to cloud
        long_text = "我们讨论了很多穿搭和项目细节。" * 10
        long_dev = client.post(
            "/api/v1/memories/ingest/conversation",
            headers=headers,
            json={
                "space": "dev",
                "async_mode": False,
                "messages": [{"role": "user", "content": long_text}],
            },
        )
        assert long_dev.status_code == 200
        assert long_dev.json()["engine_used"] == "cloud"
        assert "94~96cm" in long_dev.json()["results"][0]["memory"]["content"]

        # 3. Long personal conversation defaults to local when allow_cloud_for_personal=False
        long_personal_local = client.post(
            "/api/v1/memories/ingest/conversation",
            headers=headers,
            json={
                "space": "personal",
                "async_mode": False,
                "messages": [{"role": "user", "content": long_text}],
            },
        )
        assert long_personal_local.status_code == 200
        assert long_personal_local.json()["engine_used"] == "local"

        # 4. Long personal conversation with explicit allow_cloud=True uses cloud and still queues in Inbox
        long_personal_cloud = client.post(
            "/api/v1/memories/ingest/conversation",
            headers=headers,
            json={
                "space": "personal",
                "async_mode": False,
                "allow_cloud": True,
                "messages": [{"role": "user", "content": long_text}],
            },
        )
        assert long_personal_cloud.status_code == 200
        assert long_personal_cloud.json()["engine_used"] == "cloud"
        assert long_personal_cloud.json()["results"][0]["status"] == "queued_for_review"


def test_ollama_process_manager_auto_start_and_idle_stop(monkeypatch) -> None:
    import subprocess
    from backend.providers import llm as llm_mod

    class FakeProc:
        def __init__(self) -> None:
            self.terminated = False

        def poll(self):
            return 0 if self.terminated else None

        def terminate(self) -> None:
            self.terminated = True

        def wait(self, timeout=None) -> int:
            return 0

        def kill(self) -> None:
            self.terminated = True

    fake_proc = FakeProc()
    probe_calls = {"count": 0}

    class OkResp:
        status_code = 200

    def fake_get(url, timeout=1.5):
        probe_calls["count"] += 1
        if probe_calls["count"] == 1:
            raise httpx.ConnectError("not running yet")
        return OkResp()

    monkeypatch.setattr(llm_mod, "_find_ollama_executable", lambda: "ollama")
    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: fake_proc)

    mgr = llm_mod._OllamaProcessManager("http://127.0.0.1:11434", idle_stop_seconds=60)
    assert mgr.ensure_running() is True
    assert mgr._owned is True
    assert fake_proc.terminated is False

    mgr.stop_if_owned()
    assert fake_proc.terminated is True
    assert mgr._owned is False


def test_personal_conversation_uses_cloud_while_single_ingest_stays_local(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from backend.providers.llm import OpenAICompatibleCloudLLMProvider

    class FakeHttpResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self):
            return self._payload

    def fake_cloud_post(*args, **kwargs):
        return FakeHttpResponse(
            {
                "choices": [
                    {
                        "message": {
                            "content": '{"memories": [{"content": "周末习惯去滨江绿道跑步 5 公里。", "category": "profile", "tags": ["运动", "习惯"], "importance": 4, "reason": "cloud_personal_distilled"}]}'
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(httpx, "post", fake_cloud_post)

    class LocalSpyLLM:
        def __init__(self) -> None:
            self.calls = 0

        def extract_and_classify(
            self, raw_text: str, space: Space, candidates: list[MemoryOut]
        ) -> GovernanceProposal:
            self.calls += 1
            return GovernanceProposal(
                action="ADD",
                content=raw_text,
                category="profile",
                reason="local_single",
            )

    local_spy = LocalSpyLLM()
    settings = Settings(
        _env_file=None,
        db_path=tmp_path / "p_cloud.db",
        embedding_provider="hash",
        embedding_dim=64,
        rerank_provider="noop",
        llm_provider="ollama",
        cloud_threshold_chars=20000,
        allow_cloud_for_personal=True,
        admin_token="mc_p_cloud_admin",
    )
    cloud = OpenAICompatibleCloudLLMProvider(
        base_url="http://127.0.0.1:3065/v1",
        api_key="123456780",
        model_name="deepseek-v4.1-flash-max-Trae",
    )
    app = create_app(
        settings=settings,
        embedder=HashEmbeddingProvider(dim=64),
        reranker=NoopRerankProvider(),
        llm_provider=local_spy,
        cloud_llm_provider=cloud,
    )
    headers = {"Authorization": "Bearer mc_p_cloud_admin"}
    with TestClient(app) as client:
        # Single personal ingest stays on local LLM
        single_res = client.post(
            "/api/v1/memories/ingest",
            headers=headers,
            json={"raw_text": "我周末一般都去滨江绿道跑个五公里左右。", "space": "personal"},
        )
        assert single_res.status_code == 200
        assert local_spy.calls == 1

        # Short personal web conversation routes directly to cloud LLM
        conv_res = client.post(
            "/api/v1/memories/ingest/conversation",
            headers=headers,
            json={
                "space": "personal",
                "async_mode": False,
                "messages": [
                    {"role": "user", "content": "我周末一般都去滨江绿道跑个五公里左右。"},
                    {"role": "assistant", "content": "很好的运动习惯！"},
                ],
            },
        )
        assert conv_res.status_code == 200
        data = conv_res.json()
        assert data["engine_used"] == "cloud"
        assert data["results"][0]["status"] == "queued_for_review"
        assert data["results"][0]["memory"]["content"] == "周末习惯去滨江绿道跑步 5 公里。"
