"""SQLite database initialization, WAL setup, and sqlite-vec extension loading."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import sqlite_vec


class Database:
    """Thread-safe SQLite manager with FTS5 and sqlite-vec enabled."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        """Open (or return existing) SQLite connection with WAL and sqlite-vec loaded."""
        with self._lock:
            if self._conn is not None:
                return self._conn

            if str(self.db_path) != ":memory:":
                self.db_path.parent.mkdir(parents=True, exist_ok=True)

            conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=5000;")

            conn.enable_load_extension(True)
            try:
                sqlite_vec.load(conn)
            finally:
                conn.enable_load_extension(False)

            self._conn = conn
            return conn

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        """Acquire exclusive lock over the shared SQLite connection and commit/rollback cleanly."""
        conn = self.connect()
        with self._lock:
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def init_schema(self, embedding_dim: int, embedding_model: str = "") -> None:
        """Initialize core tables, indexes, FTS5 virtual table, and vec0 vector index."""
        if embedding_dim <= 0:
            raise ValueError(f"Invalid embedding_dim: {embedding_dim}")

        with self.session() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memories (
                    seq_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT UNIQUE NOT NULL,
                    space TEXT NOT NULL CHECK(space IN ('dev', 'personal')),
                    category TEXT NOT NULL CHECK(category IN ('profile', 'episodic', 'procedural')),
                    project TEXT,
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL CHECK(status IN ('active', 'pending_review', 'superseded', 'archived')),
                    importance INTEGER NOT NULL DEFAULT 3 CHECK(importance BETWEEN 1 AND 5),
                    pinned INTEGER NOT NULL DEFAULT 0,
                    access_count INTEGER NOT NULL DEFAULT 0,
                    source_client TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_memories_space_status ON memories(space, status);
                CREATE INDEX IF NOT EXISTS idx_memories_project ON memories(project);
                CREATE INDEX IF NOT EXISTS idx_memories_updated ON memories(updated_at DESC);

                CREATE TABLE IF NOT EXISTS memory_versions (
                    id TEXT PRIMARY KEY,
                    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                    prev_content TEXT,
                    new_content TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT,
                    actor TEXT,
                    changes_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_memory_versions_mid ON memory_versions(memory_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS clients (
                    id TEXT PRIMARY KEY,
                    name TEXT UNIQUE NOT NULL,
                    token_hash TEXT UNIQUE NOT NULL,
                    can_read_dev INTEGER NOT NULL DEFAULT 1,
                    can_write_dev INTEGER NOT NULL DEFAULT 1,
                    can_read_personal INTEGER NOT NULL DEFAULT 0,
                    can_write_personal INTEGER NOT NULL DEFAULT 0,
                    auto_approve_dev INTEGER NOT NULL DEFAULT 1,
                    auto_approve_personal INTEGER NOT NULL DEFAULT 0,
                    is_admin INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                    tokens,
                    tokenize='unicode61'
                );
                """
            )

            existing_dim_row = conn.execute(
                "SELECT value FROM meta WHERE key = 'embedding_dim'"
            ).fetchone()
            if existing_dim_row is not None:
                existing_dim = int(existing_dim_row["value"])
                if existing_dim != embedding_dim:
                    raise ValueError(
                        f"Database embedding_dim={existing_dim} does not match configured embedding_dim={embedding_dim}."
                    )
            else:
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES ('embedding_dim', ?)",
                    (str(embedding_dim),),
                )
                if embedding_model:
                    conn.execute(
                        "INSERT INTO meta (key, value) VALUES ('embedding_model', ?)",
                        (embedding_model,),
                    )

            conn.execute(
                f"""
                CREATE VIRTUAL TABLE IF NOT EXISTS memories_vec USING vec0(
                    embedding float[{int(embedding_dim)}] distance_metric=cosine
                );
                """
            )

            existing_ver_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(memory_versions)").fetchall()
            }
            if "actor" not in existing_ver_cols:
                conn.execute("ALTER TABLE memory_versions ADD COLUMN actor TEXT")
            if "changes_json" not in existing_ver_cols:
                conn.execute("ALTER TABLE memory_versions ADD COLUMN changes_json TEXT")

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
