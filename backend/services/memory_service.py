"""Memory lifecycle management, inbox approval workflow, and Markdown export."""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

from backend.db.repository import MemoryRepository
from backend.models.schemas import (
    BatchActionOut,
    BatchInboxRequest,
    BatchMemoryRequest,
    Category,
    ClientOut,
    ExportOut,
    InboxDecision,
    MemoryCreate,
    MemoryOut,
    MemoryStatus,
    MemoryUpdate,
    MemoryVersionOut,
    Space,
)
from backend.providers.base import EmbeddingProvider
from backend.services.auth import (
    allowed_read_spaces,
    can_read_space,
    can_write_space,
    should_auto_approve,
)
from backend.services.tokenizer import tokenize_for_fts


def _compose_index_text(content: str, project: str | None, tags: list[str]) -> str:
    parts = [content]
    if project:
        parts.append(project)
    if tags:
        parts.append(" ".join(tags))
    return "\n".join(parts)


def _compute_metadata_changes(
    existing: MemoryOut,
    *,
    category: Category,
    project: str | None,
    tags: list[str],
    status: MemoryStatus,
    importance: int,
    pinned: bool,
) -> dict[str, dict[str, Any]] | None:
    changes: dict[str, dict[str, Any]] = {}
    if existing.category != category:
        changes["category"] = {"old": existing.category, "new": category}
    if existing.project != project:
        changes["project"] = {"old": existing.project, "new": project}
    if existing.tags != tags:
        changes["tags"] = {"old": existing.tags, "new": tags}
    if existing.status != status:
        changes["status"] = {"old": existing.status, "new": status}
    if existing.importance != importance:
        changes["importance"] = {"old": existing.importance, "new": importance}
    if existing.pinned != pinned:
        changes["pinned"] = {"old": existing.pinned, "new": pinned}
    return changes or None


class MemoryService:
    """Business logic for CRUD, space ACLs, tiered inbox review, and Markdown export."""

    def __init__(self, repo: MemoryRepository, embedder: EmbeddingProvider) -> None:
        self.repo = repo
        self.embedder = embedder

    def create_memory(self, client: ClientOut, payload: MemoryCreate) -> MemoryOut:
        """Create a memory enforcing write ACLs and tiered space approval."""
        if not can_write_space(client, payload.space):
            raise PermissionError(
                f"Client '{client.name}' is not allowed to write to space '{payload.space}'."
            )

        status: MemoryStatus = "active" if should_auto_approve(client, payload.space) else "pending_review"
        memory_id = str(uuid.uuid4())
        version_id = str(uuid.uuid4())

        fts_tokens: str | None = None
        embedding: list[float] | None = None
        if status == "active":
            index_text = _compose_index_text(payload.content, payload.project, payload.tags)
            fts_tokens = tokenize_for_fts(index_text)
            embedding = self.embedder.embed([index_text])[0]

        _, created = self.repo.create_memory(
            memory_id=memory_id,
            space=payload.space,
            category=payload.category,
            project=payload.project,
            content=payload.content,
            tags=payload.tags,
            status=status,
            importance=payload.importance,
            pinned=payload.pinned,
            source_client=client.name,
            version_id=version_id,
            version_action="create",
            version_reason="auto_approved" if status == "active" else "queued_for_review",
            fts_tokens=fts_tokens,
            embedding=embedding,
        )
        return created

    def get_memory(self, client: ClientOut, memory_id: str) -> MemoryOut:
        """Fetch a single memory if authorized."""
        found = self.repo.get_by_id(memory_id)
        if found is None:
            raise KeyError(f"Memory '{memory_id}' not found.")
        _, memory = found
        if not can_read_space(client, memory.space):
            raise PermissionError(
                f"Client '{client.name}' is not allowed to read space '{memory.space}'."
            )
        if memory.status != "active" and not client.is_admin:
            raise PermissionError(
                f"Memory '{memory_id}' is not active and requires admin privileges."
            )
        return memory

    def list_memories(
        self,
        client: ClientOut,
        *,
        space: Space | None = None,
        status: MemoryStatus | None = "active",
        project: str | None = None,
        category: Category | None = None,
        limit: int = 50,
        offset: int = 0,
        track_access: bool = False,
    ) -> list[MemoryOut]:
        """List memories within the client's permitted spaces."""
        if space is not None:
            if not can_read_space(client, space):
                raise PermissionError(
                    f"Client '{client.name}' is not allowed to read space '{space}'."
                )
            spaces: list[Space] = [space]
        else:
            spaces = allowed_read_spaces(client)

        if not spaces:
            return []

        if status != "active" and not client.is_admin:
            raise PermissionError("Listing non-active memories requires admin privileges.")

        items = self.repo.list_memories(
            spaces=spaces,
            status=status,
            project=project,
            category=category,
            limit=limit,
            offset=offset,
        )
        if track_access and items:
            self.repo.increment_access_count([m.id for m in items])
            items = [m.model_copy(update={"access_count": m.access_count + 1}) for m in items]
        return items

    def update_memory(self, client: ClientOut, memory_id: str, payload: MemoryUpdate) -> MemoryOut:
        """Update an existing memory, record version history, and re-index if active."""
        found = self.repo.get_by_id(memory_id)
        if found is None:
            raise KeyError(f"Memory '{memory_id}' not found.")
        _, existing = found

        if not can_write_space(client, existing.space):
            raise PermissionError(
                f"Client '{client.name}' is not allowed to modify space '{existing.space}'."
            )
        if existing.status != "active" and not client.is_admin:
            raise PermissionError("Modifying non-active memories requires admin privileges.")

        new_content = payload.content if payload.content is not None else existing.content
        new_category = payload.category if payload.category is not None else existing.category
        new_project = payload.project if payload.project is not None else existing.project
        new_tags = payload.tags if payload.tags is not None else existing.tags
        new_importance = payload.importance if payload.importance is not None else existing.importance
        new_pinned = payload.pinned if payload.pinned is not None else existing.pinned

        fts_tokens: str | None = None
        embedding: list[float] | None = None
        if existing.status == "active":
            index_text = _compose_index_text(new_content, new_project, new_tags)
            fts_tokens = tokenize_for_fts(index_text)
            embedding = self.embedder.embed([index_text])[0]

        changes = _compute_metadata_changes(
            existing,
            category=new_category,
            project=new_project,
            tags=new_tags,
            status=existing.status,
            importance=new_importance,
            pinned=new_pinned,
        )

        return self.repo.update_memory(
            memory_id=memory_id,
            content=new_content,
            category=new_category,
            project=new_project,
            tags=new_tags,
            status=existing.status,
            importance=new_importance,
            pinned=new_pinned,
            prev_content=existing.content,
            version_id=str(uuid.uuid4()),
            action="update",
            reason=payload.reason,
            actor=client.name,
            changes=changes,
            fts_tokens=fts_tokens,
            embedding=embedding,
        )

    def delete_memory(self, client: ClientOut, memory_id: str) -> None:
        """Delete a memory if authorized."""
        found = self.repo.get_by_id(memory_id)
        if found is None:
            raise KeyError(f"Memory '{memory_id}' not found.")
        _, existing = found
        if not can_write_space(client, existing.space) and not client.is_admin:
            raise PermissionError(
                f"Client '{client.name}' is not allowed to delete from space '{existing.space}'."
            )
        if not self.repo.delete_memory(memory_id):
            raise KeyError(f"Memory '{memory_id}' not found.")

    def list_versions(self, client: ClientOut, memory_id: str) -> list[MemoryVersionOut]:
        """Return version audit history for a memory."""
        found = self.repo.get_by_id(memory_id)
        if found is None:
            raise KeyError(f"Memory '{memory_id}' not found.")
        _, existing = found
        if not can_read_space(client, existing.space):
            raise PermissionError(
                f"Client '{client.name}' is not allowed to read space '{existing.space}'."
            )
        return self.repo.list_versions(memory_id)

    def restore_version(self, client: ClientOut, memory_id: str, version_id: str) -> MemoryOut:
        """Restore a memory's content to a historical version and record a restore entry."""
        found = self.repo.get_by_id(memory_id)
        if found is None:
            raise KeyError(f"Memory '{memory_id}' not found.")
        _, existing = found
        if not can_write_space(client, existing.space):
            raise PermissionError(
                f"Client '{client.name}' is not allowed to modify space '{existing.space}'."
            )
        if existing.status != "active" and not client.is_admin:
            raise PermissionError("Modifying non-active memories requires admin privileges.")

        target = self.repo.get_version(memory_id, version_id)
        if target is None:
            raise KeyError(f"Version '{version_id}' not found for memory '{memory_id}'.")

        fts_tokens: str | None = None
        embedding: list[float] | None = None
        if existing.status == "active":
            index_text = _compose_index_text(target.new_content, existing.project, existing.tags)
            fts_tokens = tokenize_for_fts(index_text)
            embedding = self.embedder.embed([index_text])[0]

        return self.repo.update_memory(
            memory_id=memory_id,
            content=target.new_content,
            category=existing.category,
            project=existing.project,
            tags=existing.tags,
            status=existing.status,
            importance=existing.importance,
            pinned=existing.pinned,
            prev_content=existing.content,
            version_id=str(uuid.uuid4()),
            action="restore",
            reason=f"恢复至 {target.created_at.strftime('%Y-%m-%d %H:%M')} 版本",
            actor=client.name,
            changes=None,
            fts_tokens=fts_tokens,
            embedding=embedding,
        )

    def list_inbox(
        self,
        client: ClientOut,
        *,
        space: Space | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MemoryOut]:
        """List pending_review memories in the inbox (admin-only)."""
        if not client.is_admin:
            raise PermissionError("Accessing the review inbox requires admin privileges.")
        spaces: list[Space] = [space] if space is not None else ["dev", "personal"]
        return self.repo.list_memories(
            spaces=spaces,
            status="pending_review",
            limit=limit,
            offset=offset,
        )

    def approve_inbox_item(
        self,
        client: ClientOut,
        memory_id: str,
        decision: InboxDecision | None = None,
    ) -> MemoryOut:
        """Approve a pending_review memory, index it, and make it searchable."""
        if not client.is_admin:
            raise PermissionError("Approving inbox items requires admin privileges.")
        found = self.repo.get_by_id(memory_id)
        if found is None:
            raise KeyError(f"Memory '{memory_id}' not found.")
        _, existing = found
        if existing.status != "pending_review":
            raise ValueError(f"Memory '{memory_id}' is in status '{existing.status}', not 'pending_review'.")

        final_content = (
            decision.edited_content
            if decision and decision.edited_content is not None
            else existing.content
        )
        index_text = _compose_index_text(final_content, existing.project, existing.tags)
        fts_tokens = tokenize_for_fts(index_text)
        embedding = self.embedder.embed([index_text])[0]

        changes = _compute_metadata_changes(
            existing,
            category=existing.category,
            project=existing.project,
            tags=existing.tags,
            status="active",
            importance=existing.importance,
            pinned=existing.pinned,
        )

        return self.repo.update_memory(
            memory_id=memory_id,
            content=final_content,
            category=existing.category,
            project=existing.project,
            tags=existing.tags,
            status="active",
            importance=existing.importance,
            pinned=existing.pinned,
            prev_content=existing.content,
            version_id=str(uuid.uuid4()),
            action="approve",
            reason=decision.reason if decision else None,
            actor=client.name,
            changes=changes,
            fts_tokens=fts_tokens,
            embedding=embedding,
        )

    def reject_inbox_item(
        self,
        client: ClientOut,
        memory_id: str,
        decision: InboxDecision | None = None,
    ) -> MemoryOut:
        """Reject a pending_review memory and mark it archived."""
        if not client.is_admin:
            raise PermissionError("Rejecting inbox items requires admin privileges.")
        found = self.repo.get_by_id(memory_id)
        if found is None:
            raise KeyError(f"Memory '{memory_id}' not found.")
        _, existing = found
        if existing.status != "pending_review":
            raise ValueError(f"Memory '{memory_id}' is in status '{existing.status}', not 'pending_review'.")

        changes = _compute_metadata_changes(
            existing,
            category=existing.category,
            project=existing.project,
            tags=existing.tags,
            status="archived",
            importance=existing.importance,
            pinned=existing.pinned,
        )

        return self.repo.update_memory(
            memory_id=memory_id,
            content=existing.content,
            category=existing.category,
            project=existing.project,
            tags=existing.tags,
            status="archived",
            importance=existing.importance,
            pinned=existing.pinned,
            prev_content=existing.content,
            version_id=str(uuid.uuid4()),
            action="reject",
            reason=decision.reason if decision else None,
            actor=client.name,
            changes=changes,
            fts_tokens=None,
            embedding=None,
        )

    def export_markdown(self, client: ClientOut, export_dir: Path) -> ExportOut:
        """Export all active memories grouped by space and category into Markdown files."""
        if not client.is_admin:
            raise PermissionError("Exporting Markdown backups requires admin privileges.")

        all_active: list[MemoryOut] = []
        offset = 0
        batch_size = 500
        while True:
            batch = self.repo.list_memories(
                spaces=["dev", "personal"],
                status="active",
                limit=batch_size,
                offset=offset,
            )
            if not batch:
                break
            all_active.extend(batch)
            if len(batch) < batch_size:
                break
            offset += batch_size

        grouped: dict[tuple[str, str], list[MemoryOut]] = defaultdict(list)
        for mem in all_active:
            grouped[(mem.space, mem.category)].append(mem)

        export_dir.mkdir(parents=True, exist_ok=True)
        files_written = 0
        for (space, category), items in sorted(grouped.items()):
            space_dir = export_dir / space
            space_dir.mkdir(parents=True, exist_ok=True)
            file_path = space_dir / f"{category}.md"

            lines = [
                "---",
                f"space: {space}",
                f"category: {category}",
                f"count: {len(items)}",
                "---",
                "",
                f"# MnemoCore Export — {space} / {category}",
                "",
            ]
            for item in items:
                meta = {
                    "id": item.id,
                    "project": item.project,
                    "tags": item.tags,
                    "importance": item.importance,
                    "pinned": item.pinned,
                    "source_client": item.source_client,
                    "created_at": item.created_at.isoformat(),
                    "updated_at": item.updated_at.isoformat(),
                }
                lines.append(f"## {item.id}")
                lines.append("")
                lines.append(f"<!-- meta: {json.dumps(meta, ensure_ascii=False)} -->")
                if item.project:
                    lines.append(f"- **Project**: `{item.project}`")
                if item.tags:
                    lines.append(f"- **Tags**: {', '.join(f'`{t}`' for t in item.tags)}")
                lines.append(
                    f"- **Importance**: {item.importance} | **Pinned**: {item.pinned} | **Updated**: {item.updated_at.isoformat()}"
                )
                lines.append("")
                lines.append(item.content)
                lines.append("")
                lines.append("---")
                lines.append("")

            file_path.write_text("\n".join(lines), encoding="utf-8")
            files_written += 1

        return ExportOut(
            export_dir=str(export_dir),
            files_written=files_written,
            memories_exported=len(all_active),
        )

    def batch_memories(self, client: ClientOut, payload: BatchMemoryRequest) -> BatchActionOut:
        """Apply delete, pin, or unpin across multiple memories obeying space ACLs."""
        processed = 0
        skipped = 0
        seen: set[str] = set()

        for memory_id in payload.memory_ids:
            if memory_id in seen:
                continue
            seen.add(memory_id)

            found = self.repo.get_by_id(memory_id)
            if found is None:
                skipped += 1
                continue
            _, existing = found

            if not can_write_space(client, existing.space) and not client.is_admin:
                raise PermissionError(
                    f"Client '{client.name}' is not allowed to modify space '{existing.space}'."
                )

            if payload.action == "delete":
                self.repo.delete_memory(memory_id)
                processed += 1
            elif payload.action in {"pin", "unpin"}:
                if existing.status != "active" and not client.is_admin:
                    skipped += 1
                    continue
                self.update_memory(
                    client,
                    memory_id,
                    MemoryUpdate(
                        pinned=(payload.action == "pin"),
                        reason=f"batch_{payload.action}",
                    ),
                )
                processed += 1

        return BatchActionOut(action=payload.action, processed=processed, skipped=skipped)

    def batch_inbox(self, client: ClientOut, payload: BatchInboxRequest) -> BatchActionOut:
        """Batch approve or reject pending_review inbox items (admin-only)."""
        if not client.is_admin:
            raise PermissionError("Batch inbox actions require admin privileges.")

        processed = 0
        skipped = 0
        seen: set[str] = set()
        decision = InboxDecision(reason=payload.reason) if payload.reason else None

        for memory_id in payload.memory_ids:
            if memory_id in seen:
                continue
            seen.add(memory_id)
            try:
                if payload.action == "approve":
                    self.approve_inbox_item(client, memory_id, decision)
                else:
                    self.reject_inbox_item(client, memory_id, decision)
                processed += 1
            except (KeyError, ValueError):
                skipped += 1

        return BatchActionOut(action=payload.action, processed=processed, skipped=skipped)
