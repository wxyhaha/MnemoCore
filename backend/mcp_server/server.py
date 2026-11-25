"""MCP stdio server exposing MnemoCore memory tools with client dual-space ACL enforcement."""

from __future__ import annotations

import argparse
import os
from typing import Any

from mcp.server.mcpserver import MCPServer

from backend.models.schemas import Category, ClientOut, MemoryCreate, SearchRequest, Space
from backend.runtime import AppContainer, build_container
from backend.services.auth import ensure_default_mcp_client, hash_token

mcp = MCPServer("MnemoCore")

_RUNTIME_CONTAINER: AppContainer | None = None
_RUNTIME_CLIENT: ClientOut | None = None


def configure_mcp_runtime(container: AppContainer, client: ClientOut) -> None:
    """Inject container and resolved client (used by tests or custom launchers)."""
    global _RUNTIME_CONTAINER, _RUNTIME_CLIENT
    _RUNTIME_CONTAINER = container
    _RUNTIME_CLIENT = client


def resolve_mcp_client(container: AppContainer, token: str | None = None) -> ClientOut:
    """Resolve MCP caller identity from MNEMOCORE_CLIENT_TOKEN or safe dev-only default."""
    raw_token = token if token is not None else os.environ.get("MNEMOCORE_CLIENT_TOKEN", "").strip()
    if raw_token:
        client = container.client_repo.get_by_token_hash(hash_token(raw_token))
        if client is None:
            raise RuntimeError("Invalid or revoked MNEMOCORE_CLIENT_TOKEN.")
        return client
    return ensure_default_mcp_client(container.client_repo)


def _get_runtime() -> tuple[AppContainer, ClientOut]:
    global _RUNTIME_CONTAINER, _RUNTIME_CLIENT
    if _RUNTIME_CONTAINER is None:
        _RUNTIME_CONTAINER = build_container()
    if _RUNTIME_CLIENT is None:
        _RUNTIME_CLIENT = resolve_mcp_client(_RUNTIME_CONTAINER)
    return _RUNTIME_CONTAINER, _RUNTIME_CLIENT


def _memory_to_dict(mem: Any) -> dict[str, Any]:
    return {
        "id": mem.id,
        "space": mem.space,
        "category": mem.category,
        "project": mem.project,
        "content": mem.content,
        "tags": mem.tags,
        "status": mem.status,
        "importance": mem.importance,
        "pinned": mem.pinned,
        "source_client": mem.source_client,
        "updated_at": mem.updated_at.isoformat(),
    }


@mcp.tool()
def search_memory(
    query: str,
    space: Space | None = None,
    project: str | None = None,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Search MnemoCore permanent memories using hybrid keyword + semantic search.

    Args:
        query: Search query in Chinese or English.
        space: Optional space filter ('dev' or 'personal'). Defaults to all spaces permitted for this client.
        project: Optional project name filter.
        top_k: Maximum number of memories to return (1-20).
    """
    container, client = _get_runtime()
    clamped_k = max(1, min(20, top_k))
    req = SearchRequest(
        query=query,
        spaces=[space] if space is not None else None,
        project=project,
        top_k=clamped_k,
    )
    results = container.search_service.search(client, req)
    return [
        {
            **_memory_to_dict(res.memory),
            "score": res.score,
            "bm25_rank": res.bm25_rank,
            "vec_rank": res.vec_rank,
            "rerank_score": res.rerank_score,
        }
        for res in results
    ]


@mcp.tool()
def save_memory(
    content: str,
    space: Space = "dev",
    category: Category = "episodic",
    project: str | None = None,
    tags: list[str] | None = None,
    importance: int = 3,
) -> dict[str, Any]:
    """Save a valuable fact, architectural decision, preference, or workflow into MnemoCore.

    Args:
        content: Concise atomic memory statement.
        space: Target space ('dev' for work/coding or 'personal' for private life).
        category: 'profile' (stable preference/identity), 'episodic' (events/decisions), or 'procedural' (how-to/workflows).
        project: Optional project identifier (e.g. 'MnemoCore').
        tags: Optional list of short tags.
        importance: Priority from 1 (low) to 5 (critical).
    """
    container, client = _get_runtime()
    clamped_importance = max(1, min(5, importance))
    payload = MemoryCreate(
        content=content,
        space=space,
        category=category,
        project=project,
        tags=tags or [],
        importance=clamped_importance,
    )
    created = container.memory_service.create_memory(client, payload)
    return _memory_to_dict(created)


@mcp.tool()
def list_recent_memories(
    space: Space | None = None,
    project: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """List recent active memories visible to this client.

    Args:
        space: Optional space filter ('dev' or 'personal').
        project: Optional project filter.
        limit: Number of memories to return (1-50).
    """
    container, client = _get_runtime()
    clamped_limit = max(1, min(50, limit))
    items = container.memory_service.list_memories(
        client,
        space=space,
        status="active",
        project=project,
        limit=clamped_limit,
        track_access=True,
    )
    return [_memory_to_dict(item) for item in items]


@mcp.tool()
def get_profile(space: Space | None = None) -> list[dict[str, Any]]:
    """Return stable profile/preference memories visible to this client.

    Args:
        space: Optional space filter ('dev' or 'personal').
    """
    container, client = _get_runtime()
    items = container.memory_service.list_memories(
        client,
        space=space,
        status="active",
        category="profile",
        limit=50,
        track_access=True,
    )
    return [_memory_to_dict(item) for item in items]


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint for MnemoCore MCP server."""
    parser = argparse.ArgumentParser(
        prog="python -m backend.mcp_server.server",
        description="Run the MnemoCore MCP Server (stdio transport).",
    )
    parser.parse_args(argv)
    _get_runtime()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
