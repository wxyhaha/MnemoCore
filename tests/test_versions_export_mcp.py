"""Tests for memory version history, Markdown export, and MCP Server ACL enforcement."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend.mcp_server import server as mcp_server
from backend.runtime import AppContainer


def test_version_history_and_markdown_export(
    api_client: TestClient,
    admin_headers: dict[str, str],
    test_settings,
) -> None:
    create_resp = api_client.post(
        "/api/v1/memories",
        headers=admin_headers,
        json={
            "content": "主开发机最初使用 macOS。",
            "space": "dev",
            "category": "profile",
            "project": "env",
            "tags": ["os"],
        },
    )
    assert create_resp.status_code == 201
    mem_id = create_resp.json()["id"]

    update_resp = api_client.patch(
        f"/api/v1/memories/{mem_id}",
        headers=admin_headers,
        json={
            "content": "主开发机已切换为 Windows 11 + RTX 3050 (32GB RAM)。",
            "reason": "hardware_upgrade",
        },
    )
    assert update_resp.status_code == 200
    assert "Windows 11" in update_resp.json()["content"]

    versions_resp = api_client.get(f"/api/v1/memories/{mem_id}/versions", headers=admin_headers)
    assert versions_resp.status_code == 200
    versions = versions_resp.json()
    assert len(versions) == 2
    actions = {v["action"] for v in versions}
    assert actions == {"create", "update"}
    update_entry = next(v for v in versions if v["action"] == "update")
    assert update_entry["prev_content"] == "主开发机最初使用 macOS。"
    assert "Windows 11" in update_entry["new_content"]
    assert update_entry["reason"] == "hardware_upgrade"

    # Also verify export_markdown writes grouped .md files cleanly
    export_resp = api_client.post("/api/v1/export/markdown", headers=admin_headers)
    assert export_resp.status_code == 200
    export_data = export_resp.json()
    assert export_data["files_written"] == 1
    assert export_data["memories_exported"] == 1

    exported_md = Path(test_settings.export_dir) / "dev" / "profile.md"
    assert exported_md.exists()
    md_text = exported_md.read_text(encoding="utf-8")
    assert "space: dev" in md_text
    assert "category: profile" in md_text
    assert "Windows 11" in md_text


def test_mcp_tools_respect_client_acls(
    api_client: TestClient,
    admin_headers: dict[str, str],
    app_container: AppContainer,
) -> None:
    # Seed a personal active memory via admin API
    p_res = api_client.post(
        "/api/v1/memories",
        headers=admin_headers,
        json={
            "content": "个人目标：2027 年完成一次马拉松。",
            "space": "personal",
            "category": "profile",
        },
    )
    p_id = p_res.json()["id"]
    api_client.post(f"/api/v1/inbox/{p_id}/approve", headers=admin_headers)

    # Resolve default MCP client (dev-only) and bind it into MCP server runtime
    default_mcp_client = mcp_server.resolve_mcp_client(app_container, token="")
    assert default_mcp_client.name == "mcp-dev-default"
    assert default_mcp_client.can_read_personal is False

    mcp_server.configure_mcp_runtime(app_container, default_mcp_client)

    # MCP save_memory into dev succeeds and becomes immediately searchable
    saved = mcp_server.save_memory(
        content="使用 pytest 验证 SQLite FTS5 混合检索。",
        space="dev",
        category="procedural",
        project="MnemoCore",
        tags=["pytest", "fts5"],
        importance=4,
    )
    assert saved["space"] == "dev"
    assert saved["status"] == "active"

    hits = mcp_server.search_memory(query="pytest SQLite 混合检索", top_k=5)
    assert any(h["id"] == saved["id"] for h in hits)
    assert all(h["space"] == "dev" for h in hits)

    # MCP default client cannot read or write personal space
    try:
        mcp_server.save_memory(content="私密备忘", space="personal")
        raise AssertionError("Expected PermissionError for dev-only MCP client writing personal space")
    except PermissionError:
        pass

    profile_items = mcp_server.get_profile()
    assert all(item["space"] == "dev" for item in profile_items)

    # Now bind a trusted client token via resolve_mcp_client
    trusted = api_client.post(
        "/api/v1/clients",
        headers=admin_headers,
        json={
            "name": "mcp-trusted",
            "can_read_dev": True,
            "can_write_dev": True,
            "can_read_personal": True,
            "can_write_personal": True,
            "auto_approve_dev": True,
            "auto_approve_personal": False,
        },
    ).json()
    trusted_client = mcp_server.resolve_mcp_client(app_container, token=trusted["token"])
    mcp_server.configure_mcp_runtime(app_container, trusted_client)

    personal_profiles = mcp_server.get_profile(space="personal")
    assert len(personal_profiles) == 1
    assert "马拉松" in personal_profiles[0]["content"]

    recent = mcp_server.list_recent_memories(limit=10)
    assert len(recent) >= 2


def test_access_count_and_batch_operations(
    api_client: TestClient,
    admin_headers: dict[str, str],
    app_container: AppContainer,
) -> None:
    # Seed two dev memories
    m1 = api_client.post(
        "/api/v1/memories",
        headers=admin_headers,
        json={"content": "默认使用 pathlib 处理文件路径。", "space": "dev", "category": "profile"},
    ).json()
    m2 = api_client.post(
        "/api/v1/memories",
        headers=admin_headers,
        json={"content": "修改代码后不自动执行 git push。", "space": "dev", "category": "procedural"},
    ).json()
    assert m1["access_count"] == 0

    # MCP get_profile & list_recent_memories increment access_count
    default_mcp = mcp_server.resolve_mcp_client(app_container, token="")
    mcp_server.configure_mcp_runtime(app_container, default_mcp)
    profiles = mcp_server.get_profile(space="dev")
    assert len(profiles) == 1
    assert profiles[0]["source_client"] == "admin"

    m1_after = api_client.get(f"/api/v1/memories/{m1['id']}", headers=admin_headers).json()
    assert m1_after["access_count"] == 1

    recent = mcp_server.list_recent_memories(space="dev", limit=10)
    assert len(recent) == 2
    m2_after = api_client.get(f"/api/v1/memories/{m2['id']}", headers=admin_headers).json()
    assert m2_after["access_count"] == 1

    # Batch pin and batch delete on /api/v1/memories/batch
    pin_res = api_client.post(
        "/api/v1/memories/batch",
        headers=admin_headers,
        json={"action": "pin", "memory_ids": [m1["id"], m2["id"]]},
    )
    assert pin_res.status_code == 200
    assert pin_res.json()["processed"] == 2
    assert api_client.get(f"/api/v1/memories/{m1['id']}", headers=admin_headers).json()["pinned"] is True

    del_res = api_client.post(
        "/api/v1/memories/batch",
        headers=admin_headers,
        json={"action": "delete", "memory_ids": [m1["id"], m2["id"], "nonexistent"]},
    )
    assert del_res.status_code == 200
    assert del_res.json() == {"action": "delete", "processed": 2, "skipped": 1}

    # Batch approve on /api/v1/inbox/batch
    p1 = api_client.post(
        "/api/v1/memories",
        headers=admin_headers,
        json={"content": "私人习惯 A", "space": "personal"},
    ).json()
    p2 = api_client.post(
        "/api/v1/memories",
        headers=admin_headers,
        json={"content": "私人习惯 B", "space": "personal"},
    ).json()
    inbox_batch = api_client.post(
        "/api/v1/inbox/batch",
        headers=admin_headers,
        json={"action": "approve", "memory_ids": [p1["id"], p2["id"]]},
    )
    assert inbox_batch.status_code == 200
    assert inbox_batch.json()["processed"] == 2
    assert api_client.get("/api/v1/inbox", headers=admin_headers).json() == []


def test_version_actor_changes_and_restore(
    api_client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    created = api_client.post(
        "/api/v1/memories",
        headers=admin_headers,
        json={
            "content": "初始版本内容",
            "space": "dev",
            "category": "profile",
            "importance": 3,
            "tags": ["alpha"],
        },
    ).json()
    mem_id = created["id"]

    updated = api_client.patch(
        f"/api/v1/memories/{mem_id}",
        headers=admin_headers,
        json={
            "content": "第二次修改后的内容",
            "category": "procedural",
            "importance": 5,
            "pinned": True,
            "tags": ["alpha", "beta"],
            "reason": "refine_rule",
        },
    )
    assert updated.status_code == 200

    versions = api_client.get(f"/api/v1/memories/{mem_id}/versions", headers=admin_headers).json()
    assert len(versions) == 2
    latest = versions[0]
    initial = versions[1]
    assert initial["actor"] == "admin"
    assert latest["actor"] == "admin"
    assert latest["changes"]["category"] == {"old": "profile", "new": "procedural"}
    assert latest["changes"]["importance"] == {"old": 3, "new": 5}
    assert latest["changes"]["pinned"] == {"old": False, "new": True}
    assert latest["changes"]["tags"] == {"old": ["alpha"], "new": ["alpha", "beta"]}

    restored = api_client.post(
        f"/api/v1/memories/{mem_id}/versions/{initial['id']}/restore",
        headers=admin_headers,
    )
    assert restored.status_code == 200
    assert restored.json()["content"] == "初始版本内容"

    versions_after = api_client.get(f"/api/v1/memories/{mem_id}/versions", headers=admin_headers).json()
    assert len(versions_after) == 3
    assert versions_after[0]["action"] == "restore"
    assert versions_after[0]["actor"] == "admin"
    assert versions_after[0]["prev_content"] == "第二次修改后的内容"
    assert versions_after[0]["new_content"] == "初始版本内容"
