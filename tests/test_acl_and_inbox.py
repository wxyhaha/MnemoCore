"""Tests for dual-space ACL isolation, tiered inbox review, and client lifecycle."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_dev_only_client_isolated_from_personal_space(
    api_client: TestClient,
    admin_headers: dict[str, str],
    dev_only_headers: dict[str, str],
    personal_trusted_headers: dict[str, str],
) -> None:
    # Trusted client writes a personal memory -> lands in pending_review
    p_resp = api_client.post(
        "/api/v1/memories",
        headers=personal_trusted_headers,
        json={
            "content": "我每周三晚上去游泳，对花生轻微过敏。",
            "space": "personal",
            "category": "profile",
        },
    )
    assert p_resp.status_code == 201, p_resp.text
    personal_mem = p_resp.json()
    assert personal_mem["status"] == "pending_review"

    # Admin approves it so it enters active search index
    app_resp = api_client.post(
        f"/api/v1/inbox/{personal_mem['id']}/approve",
        headers=admin_headers,
    )
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "active"

    # Dev-only client writes a dev memory -> auto-approved active
    d_resp = api_client.post(
        "/api/v1/memories",
        headers=dev_only_headers,
        json={
            "content": "在 Python 后端使用 uv 或 venv 管理依赖。",
            "space": "dev",
            "category": "procedural",
        },
    )
    assert d_resp.status_code == 201
    assert d_resp.json()["status"] == "active"

    # Dev-only client CANNOT write to personal space
    deny_write = api_client.post(
        "/api/v1/memories",
        headers=dev_only_headers,
        json={"content": "偷写一条私人记忆", "space": "personal"},
    )
    assert deny_write.status_code == 403

    # Dev-only client CANNOT search personal space explicitly
    deny_search = api_client.post(
        "/api/v1/memories/search",
        headers=dev_only_headers,
        json={"query": "游泳 花生", "spaces": ["personal"]},
    )
    assert deny_search.status_code == 403

    # Dev-only default search (spaces=None) never leaks personal memories
    default_search = api_client.post(
        "/api/v1/memories/search",
        headers=dev_only_headers,
        json={"query": "游泳 花生 过敏", "top_k": 10},
    )
    assert default_search.status_code == 200
    assert all(r["memory"]["space"] == "dev" for r in default_search.json())

    # Dev-only client CANNOT read personal memory directly by ID or list personal
    assert api_client.get(f"/api/v1/memories/{personal_mem['id']}", headers=dev_only_headers).status_code == 403
    assert api_client.get("/api/v1/memories?space=personal", headers=dev_only_headers).status_code == 403

    # Trusted client CAN search and find the approved personal memory
    trusted_search = api_client.post(
        "/api/v1/memories/search",
        headers=personal_trusted_headers,
        json={"query": "花生过敏 游泳", "spaces": ["personal"], "top_k": 5},
    )
    assert trusted_search.status_code == 200
    hits = trusted_search.json()
    assert len(hits) == 1
    assert hits[0]["memory"]["id"] == personal_mem["id"]


def test_tiered_inbox_pending_edit_and_reject_flow(
    api_client: TestClient,
    admin_headers: dict[str, str],
    personal_trusted_headers: dict[str, str],
) -> None:
    # Create two personal memories
    r1 = api_client.post(
        "/api/v1/memories",
        headers=personal_trusted_headers,
        json={"content": "原始草稿：周末想去杭州看展", "space": "personal"},
    )
    r2 = api_client.post(
        "/api/v1/memories",
        headers=personal_trusted_headers,
        json={"content": "噪音内容：随便聊聊天气", "space": "personal"},
    )
    m1_id = r1.json()["id"]
    m2_id = r2.json()["id"]

    # Before approval, neither appears in search even for admin
    pre_search = api_client.post(
        "/api/v1/memories/search",
        headers=admin_headers,
        json={"query": "杭州看展 天气", "spaces": ["personal"]},
    )
    assert pre_search.status_code == 200
    assert pre_search.json() == []

    # Non-admin cannot access inbox or approve
    assert api_client.get("/api/v1/inbox", headers=personal_trusted_headers).status_code == 403
    assert (
        api_client.post(f"/api/v1/inbox/{m1_id}/approve", headers=personal_trusted_headers).status_code
        == 403
    )

    # Admin lists inbox -> sees both
    inbox = api_client.get("/api/v1/inbox", headers=admin_headers).json()
    inbox_ids = {item["id"] for item in inbox}
    assert {m1_id, m2_id}.issubset(inbox_ids)

    # Approve m1 with edited content
    approved = api_client.post(
        f"/api/v1/inbox/{m1_id}/approve",
        headers=admin_headers,
        json={"edited_content": "计划本周末去杭州良渚博物院看展览", "reason": "refined_by_user"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "active"
    assert "良渚博物院" in approved.json()["content"]

    # Reject m2 -> archived and excluded from search
    rejected = api_client.post(
        f"/api/v1/inbox/{m2_id}/reject",
        headers=admin_headers,
        json={"reason": "trivial_chitchat"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "archived"

    # Search now returns m1 with edited content, never m2
    post_search = api_client.post(
        "/api/v1/memories/search",
        headers=admin_headers,
        json={"query": "杭州 良渚博物院 天气", "spaces": ["personal"]},
    )
    assert post_search.status_code == 200
    hit_ids = [h["memory"]["id"] for h in post_search.json()]
    assert m1_id in hit_ids
    assert m2_id not in hit_ids


def test_client_revocation_blocks_access(
    api_client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    created = api_client.post(
        "/api/v1/clients",
        headers=admin_headers,
        json={"name": "temp-agent"},
    )
    assert created.status_code == 201
    client_id = created.json()["client"]["id"]
    token = created.json()["token"]
    temp_headers = {"Authorization": f"Bearer {token}"}

    assert api_client.get("/api/v1/memories", headers=temp_headers).status_code == 200

    # Deactivate client
    patch = api_client.patch(
        f"/api/v1/clients/{client_id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert patch.status_code == 200
    assert patch.json()["is_active"] is False

    # Revoked token fails with 401
    assert api_client.get("/api/v1/memories", headers=temp_headers).status_code == 401
