"""Pytest fixtures for offline MnemoCore integration and API tests."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.providers.embedding import HashEmbeddingProvider
from backend.providers.reranker import NoopRerankProvider
from backend.runtime import AppContainer


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Return isolated Settings pointing at temporary DB and export directories."""
    return Settings(
        _env_file=None,
        db_path=tmp_path / "test_mnemocore.db",
        export_dir=tmp_path / "exports",
        embedding_provider="hash",
        embedding_model="hash-64",
        embedding_dim=64,
        rerank_provider="noop",
        llm_provider="noop",
        cloud_llm_api_key="",
        admin_token="mc_test_admin_token_12345",
    )


@pytest.fixture
def api_client(test_settings: Settings) -> Iterator[TestClient]:
    """Yield a FastAPI TestClient running with offline HashEmbeddingProvider."""
    app = create_app(
        settings=test_settings,
        embedder=HashEmbeddingProvider(dim=64),
        reranker=NoopRerankProvider(),
    )
    with TestClient(app) as client:
        yield client


@pytest.fixture
def admin_headers(test_settings: Settings) -> dict[str, str]:
    """Authorization headers for the default admin client."""
    return {"Authorization": f"Bearer {test_settings.admin_token}"}


@pytest.fixture
def dev_only_headers(api_client: TestClient, admin_headers: dict[str, str]) -> dict[str, str]:
    """Create a dev-only client and return its Authorization headers."""
    resp = api_client.post(
        "/api/v1/clients",
        headers=admin_headers,
        json={
            "name": "cursor-dev",
            "can_read_dev": True,
            "can_write_dev": True,
            "can_read_personal": False,
            "can_write_personal": False,
            "auto_approve_dev": True,
            "auto_approve_personal": False,
            "is_admin": False,
        },
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def personal_trusted_headers(api_client: TestClient, admin_headers: dict[str, str]) -> dict[str, str]:
    """Create a client allowed to read and submit pending personal memories."""
    resp = api_client.post(
        "/api/v1/clients",
        headers=admin_headers,
        json={
            "name": "claude-trusted",
            "can_read_dev": True,
            "can_write_dev": True,
            "can_read_personal": True,
            "can_write_personal": True,
            "auto_approve_dev": True,
            "auto_approve_personal": False,
            "is_admin": False,
        },
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def app_container(api_client: TestClient) -> AppContainer:
    """Return the active AppContainer bound to the TestClient app state."""
    return api_client.app.state.container
