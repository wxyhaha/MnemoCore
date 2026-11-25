"""Memory CRUD, hybrid search, and version history API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status

from backend.api.deps import get_container, get_current_client
from backend.models.schemas import (
    BatchActionOut,
    BatchMemoryRequest,
    Category,
    ClientOut,
    ConversationIngestOut,
    ConversationIngestRequest,
    IngestOut,
    IngestRequest,
    MemoryCreate,
    MemoryOut,
    MemoryStatus,
    MemoryUpdate,
    MemoryVersionOut,
    SearchRequest,
    SearchResult,
    Space,
)
from backend.runtime import AppContainer

router = APIRouter(prefix="/api/v1/memories", tags=["memories"])


@router.post("", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
def create_memory(
    payload: MemoryCreate,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> MemoryOut:
    """Create a memory in dev or personal space according to client permissions."""
    return container.memory_service.create_memory(client, payload)


@router.post("/search", response_model=list[SearchResult])
def search_memories(
    payload: SearchRequest,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> list[SearchResult]:
    """Run hybrid BM25 + vector + RRF (+ optional rerank) search within authorized spaces."""
    return container.search_service.search(client, payload)


@router.post("/ingest", response_model=IngestOut)
async def ingest_memory(
    payload: IngestRequest,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> IngestOut:
    """Distill raw text with local governance LLM and apply/queue conflict resolution."""
    if payload.async_mode:
        return await container.governance_service.enqueue(client, payload)
    return container.governance_service.ingest_sync(client, payload)


@router.post("/ingest/conversation", response_model=ConversationIngestOut)
async def ingest_conversation(
    payload: ConversationIngestRequest,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> ConversationIngestOut:
    """Extract memories from a scraped or exported multi-turn conversation."""
    return await container.governance_service.ingest_conversation(client, payload)


@router.post("/batch", response_model=BatchActionOut)
def batch_memories(
    payload: BatchMemoryRequest,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> BatchActionOut:
    """Batch delete, pin, or unpin multiple memories."""
    return container.memory_service.batch_memories(client, payload)


@router.get("", response_model=list[MemoryOut])
def list_memories(
    space: Space | None = Query(default=None),
    memory_status: MemoryStatus | None = Query(default="active", alias="status"),
    project: str | None = Query(default=None),
    category: Category | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> list[MemoryOut]:
    """List memories within permitted spaces."""
    return container.memory_service.list_memories(
        client,
        space=space,
        status=memory_status,
        project=project,
        category=category,
        limit=limit,
        offset=offset,
    )


@router.get("/{memory_id}", response_model=MemoryOut)
def get_memory(
    memory_id: str,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> MemoryOut:
    """Fetch a single memory by ID."""
    return container.memory_service.get_memory(client, memory_id)


@router.patch("/{memory_id}", response_model=MemoryOut)
def update_memory(
    memory_id: str,
    payload: MemoryUpdate,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> MemoryOut:
    """Update a memory and append a version history entry."""
    return container.memory_service.update_memory(client, memory_id, payload)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: str,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> Response:
    """Delete a memory permanently."""
    container.memory_service.delete_memory(client, memory_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{memory_id}/versions", response_model=list[MemoryVersionOut])
def list_memory_versions(
    memory_id: str,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> list[MemoryVersionOut]:
    """List version audit history for a memory."""
    return container.memory_service.list_versions(client, memory_id)


@router.post("/{memory_id}/versions/{version_id}/restore", response_model=MemoryOut)
def restore_memory_version(
    memory_id: str,
    version_id: str,
    client: ClientOut = Depends(get_current_client),
    container: AppContainer = Depends(get_container),
) -> MemoryOut:
    """Restore a memory to the content of a specific historical version."""
    return container.memory_service.restore_version(client, memory_id, version_id)
