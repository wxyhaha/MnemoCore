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
