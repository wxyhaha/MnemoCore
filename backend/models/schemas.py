"""Pydantic data models for memories, versions, search, inbox, and clients."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

Space = Literal["dev", "personal"]
Category = Literal["profile", "episodic", "procedural"]
MemoryStatus = Literal["active", "pending_review", "superseded", "archived"]
VersionAction = Literal["create", "update", "merge", "supersede", "approve", "reject", "archive", "restore"]


class MemoryCreate(BaseModel):
    """Payload to create a new memory."""

    content: str = Field(..., min_length=1, max_length=20000)
    space: Space = "dev"
    category: Category = "episodic"
    project: str | None = Field(default=None, max_length=128)
    tags: list[str] = Field(default_factory=list, max_length=32)
    importance: int = Field(default=3, ge=1, le=5)
    pinned: bool = False


class MemoryUpdate(BaseModel):
    """Payload to update an existing memory."""

    content: str | None = Field(default=None, min_length=1, max_length=20000)
    category: Category | None = None
    project: str | None = Field(default=None, max_length=128)
    tags: list[str] | None = Field(default=None, max_length=32)
    importance: int | None = Field(default=None, ge=1, le=5)
    pinned: bool | None = None
    reason: str | None = Field(default=None, max_length=500)


class MemoryOut(BaseModel):
    """Serialized memory record returned to callers."""

    id: str
    space: Space
    category: Category
    project: str | None = None
    content: str
    tags: list[str] = Field(default_factory=list)
    status: MemoryStatus
    importance: int
    pinned: bool
    access_count: int
    source_client: str | None = None
    created_at: datetime
    updated_at: datetime


class MemoryVersionOut(BaseModel):
    """Audit trail record for a memory mutation."""

    id: str
    memory_id: str
    prev_content: str | None = None
    new_content: str
    action: str
    reason: str | None = None
    actor: str | None = None
    changes: dict[str, dict[str, Any]] | None = None
    created_at: datetime


class SearchRequest(BaseModel):
    """Hybrid search request."""

    query: str = Field(..., min_length=1, max_length=2000)
    spaces: list[Space] | None = None
    project: str | None = None
    category: Category | None = None
    top_k: int = Field(default=8, ge=1, le=50)


class SearchResult(BaseModel):
    """Ranked memory item returned by hybrid search."""

    memory: MemoryOut
    score: float
    bm25_rank: int | None = None
    vec_rank: int | None = None
    rerank_score: float | None = None


class InboxDecision(BaseModel):
    """Optional content edits or reason when approving/rejecting an inbox item."""

    edited_content: str | None = Field(default=None, min_length=1, max_length=20000)
    reason: str | None = Field(default=None, max_length=500)


class ClientCreate(BaseModel):
    """Payload to create a new API/MCP client with dual-space permissions."""

    name: str = Field(..., min_length=1, max_length=64)
    can_read_dev: bool = True
    can_write_dev: bool = True
    can_read_personal: bool = False
    can_write_personal: bool = False
    auto_approve_dev: bool = True
    auto_approve_personal: bool = False
    is_admin: bool = False


class ClientUpdate(BaseModel):
    """Payload to update client permissions or active status."""

    can_read_dev: bool | None = None
    can_write_dev: bool | None = None
    can_read_personal: bool | None = None
    can_write_personal: bool | None = None
    auto_approve_dev: bool | None = None
    auto_approve_personal: bool | None = None
    is_admin: bool | None = None
    is_active: bool | None = None


class ClientOut(BaseModel):
    """Client metadata and permissions (never exposes token hash)."""

    id: str
    name: str
    can_read_dev: bool
    can_write_dev: bool
    can_read_personal: bool
    can_write_personal: bool
    auto_approve_dev: bool
    auto_approve_personal: bool
    is_admin: bool
    is_active: bool
    created_at: datetime


class ClientCreatedOut(BaseModel):
    """Returned once upon client creation with the raw bearer token."""

    client: ClientOut
    token: str


class ExportOut(BaseModel):
    """Summary returned after exporting memories to Markdown."""

    export_dir: str
    files_written: int
    memories_exported: int


class HealthOut(BaseModel):
    """Health check response."""

    status: str
    db_path: str
    embedding_provider: str
    rerank_provider: str
    llm_provider: str = "noop"
    active_memories: int
    pending_review_memories: int
    pending_governance_jobs: int = 0


GovernanceAction = Literal["ADD", "UPDATE", "SUPERSEDE", "NOOP"]


class IngestRequest(BaseModel):
    """Raw conversational text submitted for extraction & conflict governance."""

    raw_text: str = Field(..., min_length=1, max_length=20000)
    space: Space = "dev"
    project: str | None = Field(default=None, max_length=128)
    async_mode: bool = False


class GovernanceProposal(BaseModel):
    """Structured extraction and conflict decision returned by the local LLM."""

    action: GovernanceAction = "ADD"
    content: str = Field(..., min_length=1, max_length=20000)
    category: Category = "episodic"
    tags: list[str] = Field(default_factory=list, max_length=16)
    importance: int = Field(default=3, ge=1, le=5)
    target_memory_id: str | None = None
    reason: str | None = None


class IngestOut(BaseModel):
    """Outcome of smart memory ingestion and conflict governance."""

    status: Literal["applied", "queued_for_review", "queued_background", "skipped"]
    action: GovernanceAction | None = None
    memory: MemoryOut | None = None
    reason: str | None = None


class ConversationMessage(BaseModel):
    """Single turn from an exported or scraped chat conversation."""

    role: Literal["user", "assistant", "system"]
    content: str = Field(..., min_length=1, max_length=20000)


class ConversationIngestRequest(BaseModel):
    """Batch conversation history submitted for memory extraction."""

    messages: list[ConversationMessage] = Field(..., min_length=1, max_length=1000)
    space: Space = "dev"
    project: str | None = Field(default=None, max_length=128)
    async_mode: bool = True
    max_chunks: int = Field(default=24, ge=1, le=200)
    allow_cloud: bool | None = None


class ConversationIngestOut(BaseModel):
    """Outcome of batch conversation history ingestion."""

    status: Literal["completed", "queued_background"]
    engine_used: Literal["local", "cloud"] | None = None
    chunks_submitted: int
    results: list[IngestOut] = Field(default_factory=list)


class BatchMemoryRequest(BaseModel):
    """Batch operation on active memories."""

    action: Literal["delete", "pin", "unpin"]
    memory_ids: list[str] = Field(..., min_length=1, max_length=200)


class BatchInboxRequest(BaseModel):
    """Batch approve or reject operation on inbox items."""

    action: Literal["approve", "reject"]
    memory_ids: list[str] = Field(..., min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=500)


class BatchActionOut(BaseModel):
    """Summary of a batch operation."""

    action: str
    processed: int
    skipped: int
