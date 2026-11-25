"""Review inbox API routes for tiered personal/core memory confirmation."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Query

from backend.api.deps import get_container, require_admin
from backend.models.schemas import BatchActionOut, BatchInboxRequest, ClientOut, InboxDecision, MemoryOut, Space
from backend.runtime import AppContainer

router = APIRouter(prefix="/api/v1/inbox", tags=["inbox"])


@router.get("", response_model=list[MemoryOut])
def list_inbox(
    space: Space | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    client: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> list[MemoryOut]:
    """List pending_review memories awaiting human approval."""
    return container.memory_service.list_inbox(client, space=space, limit=limit, offset=offset)


@router.post("/batch", response_model=BatchActionOut)
def batch_inbox(
    payload: BatchInboxRequest,
    client: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> BatchActionOut:
    """Batch approve or reject multiple pending inbox items."""
    return container.memory_service.batch_inbox(client, payload)


@router.post("/{memory_id}/approve", response_model=MemoryOut)
def approve_inbox_item(
    memory_id: str,
    decision: InboxDecision | None = Body(default=None),
    client: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> MemoryOut:
    """Approve a pending memory (optionally editing content) and index it for retrieval."""
    return container.memory_service.approve_inbox_item(client, memory_id, decision)


@router.post("/{memory_id}/reject", response_model=MemoryOut)
def reject_inbox_item(
    memory_id: str,
    decision: InboxDecision | None = Body(default=None),
    client: ClientOut = Depends(require_admin),
    container: AppContainer = Depends(get_container),
) -> MemoryOut:
    """Reject a pending memory and mark it archived."""
    return container.memory_service.reject_inbox_item(client, memory_id, decision)
