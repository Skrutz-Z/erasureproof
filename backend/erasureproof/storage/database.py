"""SQLite access. The only module that knows which database engine is in use.

Everything above this layer talks to repositories and connectors, so moving to
PostgreSQL means replacing this class and the few SQLite-specific statements here.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from erasureproof.domain.models import StoreType

_STORE_TABLES = "\n".join(
    f"""CREATE TABLE IF NOT EXISTS store_{s.value} (
        record_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, body TEXT, cipher BLOB,
        key_id TEXT, state TEXT NOT NULL DEFAULT 'live', meta TEXT NOT NULL DEFAULT '{{}}');"""
    for s in StoreType
)

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY, name TEXT NOT NULL, descriptor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS facts (
    fact_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, source_id TEXT NOT NULL,
    seq INTEGER NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS records (
    record_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, source_id TEXT NOT NULL,
    store TEXT NOT NULL, kind TEXT NOT NULL, transform TEXT NOT NULL, created_at TEXT NOT NULL,
    retention_class TEXT NOT NULL, risk TEXT NOT NULL, key_id TEXT,
    deletion_status TEXT NOT NULL, verification_status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lineage (
    parent_id TEXT NOT NULL, child_id TEXT NOT NULL, PRIMARY KEY (parent_id, child_id));
CREATE INDEX IF NOT EXISTS lineage_child ON lineage(child_id);
CREATE TABLE IF NOT EXISTS ground_truth (
    record_id TEXT NOT NULL, fact_id TEXT NOT NULL, PRIMARY KEY (record_id, fact_id));
CREATE TABLE IF NOT EXISTS keys (
    key_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, purpose TEXT NOT NULL, parent_key_id TEXT,
    material BLOB, state TEXT NOT NULL, destroyed_at TEXT);
CREATE TABLE IF NOT EXISTS vector_index (
    record_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, vec BLOB NOT NULL, live INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tombstones (
    record_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, request_id TEXT NOT NULL,
    created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS suppressions (
    source_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legal_holds (
    record_id TEXT PRIMARY KEY, matter TEXT NOT NULL, reason TEXT NOT NULL,
    placed_by TEXT NOT NULL, review_on TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plan_steps (
    step_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, seq INTEGER NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS probe_runs (
    run_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, phase TEXT NOT NULL,
    created_at TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL, at TEXT NOT NULL,
    kind TEXT NOT NULL, store TEXT, record_id TEXT, message TEXT NOT NULL, duration_ms REAL);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
    finished_at TEXT, progress REAL NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
    error TEXT);
CREATE TABLE IF NOT EXISTS certificates (
    certificate_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, created_at TEXT NOT NULL,
    body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evaluations (
    evaluation_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, body TEXT NOT NULL);
{_STORE_TABLES}
"""

DEMO_TABLES = [
    "users", "facts", "records", "lineage", "ground_truth", "keys", "vector_index", "tombstones",
    "suppressions", "legal_holds", "requests", "plan_steps", "probe_runs", "events", "certificates",
    *(f"store_{s.value}" for s in StoreType),
]  # fmt: skip


class Database:
    def __init__(self, path: Path | str = ":memory:") -> None:
        self._lock = threading.RLock()
        self._depth = 0
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        # Overwrite freed pages with zeros, so deleted rows do not linger in the file.
        self._conn.execute("PRAGMA secure_delete=ON")
        self._conn.executescript(SCHEMA)

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self._lock:
            return self._conn.execute(sql, params).rowcount

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        with self._lock:
            self._conn.executemany(sql, rows)

    def all(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            row: sqlite3.Row | None = self._conn.execute(sql, params).fetchone()
            return row

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Nestable write transaction; only the outermost level commits."""
        with self._lock:
            outer = self._depth == 0
            if outer:
                self._conn.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield
            except BaseException:
                if outer:
                    self._conn.execute("ROLLBACK")
                raise
            else:
                if outer:
                    self._conn.execute("COMMIT")
            finally:
                self._depth -= 1

    def clone(self) -> Database:
        """An isolated in-memory copy, used for restore drills and benchmark trials."""
        copy = Database(":memory:")
        with self._lock:
            self._conn.backup(copy._conn)
        return copy

    def clear_demo(self) -> None:
        with self.transaction():
            for table in DEMO_TABLES:
                self._conn.execute(f"DELETE FROM {table}")

    def close(self) -> None:
        with self._lock:
            self._conn.close()
