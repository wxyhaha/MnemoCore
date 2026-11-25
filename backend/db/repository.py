"""Repository layer for memories, versions, FTS5/vec0 indexes, and clients."""

from __future__ import annotations

import json
import sqlite3
import struct
from datetime import datetime, timezone
from typing import Any, Sequence

from backend.db.database import Database
from backend.models.schemas import (
    Category,
    ClientOut,
    MemoryOut,
    MemoryStatus,
    MemoryVersionOut,
    Space,
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def serialize_f32(vec: Sequence[float]) -> bytes:
    """Pack a float vector into little-endian float32 bytes for sqlite-vec."""
    return struct.pack(f"{len(vec)}f", *vec)


def _row_to_memory(row: sqlite3.Row) -> MemoryOut:
    return MemoryOut(
        id=row["id"],
        space=row["space"],
        category=row["category"],
        project=row["project"],
        content=row["content"],
        tags=json.loads(row["tags_json"] or "[]"),
        status=row["status"],
        importance=int(row["importance"]),
        pinned=bool(row["pinned"]),
        access_count=int(row["access_count"]),
        source_client=row["source_client"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _row_to_version(row: sqlite3.Row) -> MemoryVersionOut:
    keys = row.keys()
    raw_changes = row["changes_json"] if "changes_json" in keys else None
    return MemoryVersionOut(
        id=row["id"],
        memory_id=row["memory_id"],
        prev_content=row["prev_content"],
        new_content=row["new_content"],
        action=row["action"],
        reason=row["reason"],
        actor=row["actor"] if "actor" in keys else None,
        changes=json.loads(raw_changes) if raw_changes else None,
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _row_to_client(row: sqlite3.Row) -> ClientOut:
    return ClientOut(
        id=row["id"],
        name=row["name"],
        can_read_dev=bool(row["can_read_dev"]),
        can_write_dev=bool(row["can_write_dev"]),
        can_read_personal=bool(row["can_read_personal"]),
        can_write_personal=bool(row["can_write_personal"]),
        auto_approve_dev=bool(row["auto_approve_dev"]),
        auto_approve_personal=bool(row["auto_approve_personal"]),
        is_admin=bool(row["is_admin"]),
        is_active=bool(row["is_active"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


class MemoryRepository:
    """Data access operations for memories, version logs, and search indexes."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create_memory(
        self,
        *,
        memory_id: str,
        space: Space,
        category: Category,
        project: str | None,
        content: str,
        tags: list[str],
        status: MemoryStatus,
        importance: int,
        pinned: bool,
        source_client: str | None,
        version_id: str,
        version_action: str = "create",
        version_reason: str | None = None,
        fts_tokens: str | None = None,
        embedding: Sequence[float] | None = None,
    ) -> tuple[int, MemoryOut]:
        """Insert a memory, record its initial version, and optionally index it."""
        now = utc_now_iso()
        tags_json = json.dumps(tags, ensure_ascii=False)
        with self.db.session() as conn:
            cur = conn.execute(
                """
                INSERT INTO memories (
                    id, space, category, project, content, tags_json, status,
                    importance, pinned, access_count, source_client, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    memory_id,
                    space,
                    category,
                    project,
                    content,
                    tags_json,
                    status,
                    importance,
                    int(pinned),
                    source_client,
                    now,
                    now,
                ),
            )
            seq_id = int(cur.lastrowid)

            conn.execute(
                """
                INSERT INTO memory_versions (
                    id, memory_id, prev_content, new_content, action, reason, actor, changes_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (version_id, memory_id, None, content, version_action, version_reason, source_client, None, now),
            )

            if status == "active" and fts_tokens is not None and embedding is not None:
                self._upsert_index_in_conn(conn, seq_id, fts_tokens, embedding)

            row = conn.execute("SELECT * FROM memories WHERE seq_id = ?", (seq_id,)).fetchone()
            assert row is not None
            return seq_id, _row_to_memory(row)

    def get_by_id(self, memory_id: str) -> tuple[int, MemoryOut] | None:
        """Fetch a memory and its internal seq_id by public ID."""
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
            if row is None:
                return None
            return int(row["seq_id"]), _row_to_memory(row)

    def update_memory(
        self,
        *,
        memory_id: str,
        content: str,
        category: Category,
        project: str | None,
        tags: list[str],
        status: MemoryStatus,
        importance: int,
        pinned: bool,
        prev_content: str | None,
        version_id: str,
        action: str,
        reason: str | None,
        actor: str | None = None,
        changes: dict[str, dict[str, Any]] | None = None,
        fts_tokens: str | None = None,
        embedding: Sequence[float] | None = None,
    ) -> MemoryOut:
        """Update memory fields, append version entry, and sync active search index."""
        now = utc_now_iso()
        tags_json = json.dumps(tags, ensure_ascii=False)
        with self.db.session() as conn:
            row = conn.execute("SELECT seq_id FROM memories WHERE id = ?", (memory_id,)).fetchone()
            if row is None:
                raise KeyError(f"Memory {memory_id} not found")
            seq_id = int(row["seq_id"])

            conn.execute(
                """
                UPDATE memories
                SET content = ?, category = ?, project = ?, tags_json = ?,
                    status = ?, importance = ?, pinned = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    content,
                    category,
                    project,
                    tags_json,
                    status,
                    importance,
                    int(pinned),
                    now,
                    memory_id,
                ),
            )

            changes_json = json.dumps(changes, ensure_ascii=False) if changes else None
            conn.execute(
                """
                INSERT INTO memory_versions (
                    id, memory_id, prev_content, new_content, action, reason, actor, changes_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (version_id, memory_id, prev_content, content, action, reason, actor, changes_json, now),
            )

            if status == "active":
                if fts_tokens is not None and embedding is not None:
                    self._upsert_index_in_conn(conn, seq_id, fts_tokens, embedding)
            else:
                self._delete_index_in_conn(conn, seq_id)

            updated = conn.execute("SELECT * FROM memories WHERE seq_id = ?", (seq_id,)).fetchone()
            assert updated is not None
            return _row_to_memory(updated)

    def delete_memory(self, memory_id: str) -> bool:
        """Permanently delete a memory and its search indexes."""
        with self.db.session() as conn:
            row = conn.execute("SELECT seq_id FROM memories WHERE id = ?", (memory_id,)).fetchone()
            if row is None:
                return False
            seq_id = int(row["seq_id"])
            self._delete_index_in_conn(conn, seq_id)
            conn.execute("DELETE FROM memories WHERE seq_id = ?", (seq_id,))
            return True

    def list_memories(
        self,
        *,
        spaces: Sequence[Space],
        status: MemoryStatus | None = "active",
        project: str | None = None,
        category: Category | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MemoryOut]:
        """List memories filtered by permitted spaces and optional facets."""
        if not spaces:
            return []
        clauses = [f"space IN ({','.join('?' for _ in spaces)})"]
        params: list[object] = list(spaces)

        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if project is not None:
            clauses.append("project = ?")
            params.append(project)
        if category is not None:
            clauses.append("category = ?")
            params.append(category)

        where_sql = " AND ".join(clauses)
        params.extend([limit, offset])
        with self.db.session() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM memories
                WHERE {where_sql}
                ORDER BY pinned DESC, updated_at DESC
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()
            return [_row_to_memory(r) for r in rows]

    def list_versions(self, memory_id: str) -> list[MemoryVersionOut]:
        """Return version history for a memory ordered newest-first."""
        with self.db.session() as conn:
            rows = conn.execute(
                "SELECT * FROM memory_versions WHERE memory_id = ? ORDER BY created_at DESC",
                (memory_id,),
            ).fetchall()
            return [_row_to_version(r) for r in rows]

    def get_version(self, memory_id: str, version_id: str) -> MemoryVersionOut | None:
        """Fetch a single version entry for a memory."""
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT * FROM memory_versions WHERE memory_id = ? AND id = ?",
                (memory_id, version_id),
            ).fetchone()
            return _row_to_version(row) if row is not None else None

    def count_by_status(self) -> dict[str, int]:
        """Return counts grouped by memory status."""
        with self.db.session() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM memories GROUP BY status"
            ).fetchall()
            return {str(r["status"]): int(r["cnt"]) for r in rows}

    def upsert_index(self, seq_id: int, tokens: str, embedding: Sequence[float]) -> None:
        """Upsert FTS5 and sqlite-vec entries for a memory seq_id."""
        with self.db.session() as conn:
            self._upsert_index_in_conn(conn, seq_id, tokens, embedding)

    def delete_index(self, seq_id: int) -> None:
        """Delete FTS5 and sqlite-vec entries for a memory seq_id."""
        with self.db.session() as conn:
            self._delete_index_in_conn(conn, seq_id)

    @staticmethod
    def _upsert_index_in_conn(
        conn: sqlite3.Connection,
        seq_id: int,
        tokens: str,
        embedding: Sequence[float],
    ) -> None:
        conn.execute("DELETE FROM memories_fts WHERE rowid = ?", (seq_id,))
        conn.execute("INSERT INTO memories_fts (rowid, tokens) VALUES (?, ?)", (seq_id, tokens))
        conn.execute("DELETE FROM memories_vec WHERE rowid = ?", (seq_id,))
        conn.execute(
            "INSERT INTO memories_vec (rowid, embedding) VALUES (?, ?)",
            (seq_id, serialize_f32(embedding)),
        )

    @staticmethod
    def _delete_index_in_conn(conn: sqlite3.Connection, seq_id: int) -> None:
        conn.execute("DELETE FROM memories_fts WHERE rowid = ?", (seq_id,))
        conn.execute("DELETE FROM memories_vec WHERE rowid = ?", (seq_id,))

    def search_fts(self, fts_query: str, limit: int = 30) -> list[tuple[int, float]]:
        """Query FTS5 index returning (seq_id, bm25_score) ordered best-first."""
        if not fts_query:
            return []
        with self.db.session() as conn:
            rows = conn.execute(
                """
                SELECT rowid, bm25(memories_fts) AS score
                FROM memories_fts
                WHERE memories_fts MATCH ?
                ORDER BY score ASC
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()
            # SQLite bm25() returns negative scores (smaller = better match)
            return [(int(r["rowid"]), -float(r["score"])) for r in rows]

    def search_vec(self, query_vec: Sequence[float], limit: int = 30) -> list[tuple[int, float]]:
        """Query sqlite-vec cosine KNN returning (seq_id, distance) ordered closest-first."""
        blob = serialize_f32(query_vec)
        with self.db.session() as conn:
            rows = conn.execute(
                """
                SELECT rowid, distance
                FROM memories_vec
                WHERE embedding MATCH ?
                  AND k = ?
                ORDER BY distance ASC
                """,
                (blob, limit),
            ).fetchall()
            return [(int(r["rowid"]), float(r["distance"])) for r in rows]

    def get_memories_by_seq_ids(
        self,
        seq_ids: Sequence[int],
        *,
        allowed_spaces: Sequence[Space],
        status: MemoryStatus = "active",
        project: str | None = None,
        category: Category | None = None,
    ) -> dict[int, MemoryOut]:
        """Fetch active memories for candidate seq_ids obeying space ACL and optional filters."""
        if not seq_ids or not allowed_spaces:
            return {}
        seq_placeholders = ",".join("?" for _ in seq_ids)
        space_placeholders = ",".join("?" for _ in allowed_spaces)
        clauses = [
            f"seq_id IN ({seq_placeholders})",
            f"space IN ({space_placeholders})",
            "status = ?",
        ]
        params: list[object] = [*seq_ids, *allowed_spaces, status]
        if project is not None:
            clauses.append("project = ?")
            params.append(project)
        if category is not None:
            clauses.append("category = ?")
            params.append(category)

        with self.db.session() as conn:
            rows = conn.execute(
                f"SELECT * FROM memories WHERE {' AND '.join(clauses)}",
                params,
            ).fetchall()
            return {int(r["seq_id"]): _row_to_memory(r) for r in rows}

    def increment_access_count(self, memory_ids: Sequence[str]) -> None:
        """Increment retrieval access counter for returned memories."""
        if not memory_ids:
            return
        placeholders = ",".join("?" for _ in memory_ids)
        with self.db.session() as conn:
            conn.execute(
                f"UPDATE memories SET access_count = access_count + 1 WHERE id IN ({placeholders})",
                list(memory_ids),
            )


class ClientRepository:
    """Data access operations for API/MCP client tokens and space ACLs."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create_client(
        self,
        *,
        client_id: str,
        name: str,
        token_hash: str,
        can_read_dev: bool,
        can_write_dev: bool,
        can_read_personal: bool,
        can_write_personal: bool,
        auto_approve_dev: bool,
        auto_approve_personal: bool,
        is_admin: bool,
    ) -> ClientOut:
        """Create a new client record."""
        now = utc_now_iso()
        with self.db.session() as conn:
            conn.execute(
                """
                INSERT INTO clients (
                    id, name, token_hash,
                    can_read_dev, can_write_dev,
                    can_read_personal, can_write_personal,
                    auto_approve_dev, auto_approve_personal,
                    is_admin, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    client_id,
                    name,
                    token_hash,
                    int(can_read_dev),
                    int(can_write_dev),
                    int(can_read_personal),
                    int(can_write_personal),
                    int(auto_approve_dev),
                    int(auto_approve_personal),
                    int(is_admin),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
            assert row is not None
            return _row_to_client(row)

    def get_by_token_hash(self, token_hash: str) -> ClientOut | None:
        """Look up an active client by hashed bearer token."""
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT * FROM clients WHERE token_hash = ? AND is_active = 1",
                (token_hash,),
            ).fetchone()
            return _row_to_client(row) if row else None

    def get_by_name(self, name: str) -> ClientOut | None:
        """Look up a client by unique name."""
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM clients WHERE name = ?", (name,)).fetchone()
            return _row_to_client(row) if row else None

    def get_by_id(self, client_id: str) -> ClientOut | None:
        """Look up a client by ID."""
        with self.db.session() as conn:
            row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
            return _row_to_client(row) if row else None

    def list_clients(self) -> list[ClientOut]:
        """List all registered clients."""
        with self.db.session() as conn:
            rows = conn.execute("SELECT * FROM clients ORDER BY created_at ASC").fetchall()
            return [_row_to_client(r) for r in rows]

    def count_clients(self) -> int:
        """Return total number of registered clients."""
        with self.db.session() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM clients").fetchone()
            return int(row["cnt"]) if row else 0

    def update_client(self, client_id: str, **updates: bool) -> ClientOut | None:
        """Update boolean permission or status fields for a client."""
        allowed_fields = {
            "can_read_dev",
            "can_write_dev",
            "can_read_personal",
            "can_write_personal",
            "auto_approve_dev",
            "auto_approve_personal",
            "is_admin",
            "is_active",
        }
        filtered = {k: int(v) for k, v in updates.items() if k in allowed_fields and v is not None}
        if not filtered:
            return self.get_by_id(client_id)

        set_clause = ", ".join(f"{k} = ?" for k in filtered)
        params: list[object] = [*filtered.values(), client_id]
        with self.db.session() as conn:
            cur = conn.execute(f"UPDATE clients SET {set_clause} WHERE id = ?", params)
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
            return _row_to_client(row) if row else None

    def delete_client(self, client_id: str) -> bool:
        """Delete a client record."""
        with self.db.session() as conn:
            cur = conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))
            return cur.rowcount > 0
