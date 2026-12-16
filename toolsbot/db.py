"""Small SQLite store shared by the Slack bot and the MCP server."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from .config import DATA_DIR

DB_PATH = DATA_DIR / "store.db"
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, created REAL, updated REAL, status TEXT, intent TEXT,
    text TEXT, requested_by TEXT, channel TEXT, thread_ts TEXT, card_ts TEXT,
    summary TEXT, result TEXT, trace TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, task_id TEXT, kind TEXT,
    summary TEXT, details TEXT, importance REAL, embedding BLOB
);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, text TEXT, source TEXT,
    importance REAL, embedding BLOB
);
CREATE TABLE IF NOT EXISTS reflections (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, day TEXT, text TEXT, embedding BLOB
);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            yield conn
            conn.commit()
        finally:
            conn.close()


# ---- settings -------------------------------------------------------------

def get_setting(key: str, default: Any = None) -> Any:
    with connect() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value: Any) -> None:
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, json.dumps(value)))


# ---- tasks ----------------------------------------------------------------

def new_task(text: str, requested_by: str, channel: str, thread_ts: str | None) -> str:
    tid = "T" + uuid.uuid4().hex[:7].upper()
    now = time.time()
    with connect() as c:
        c.execute(
            "INSERT INTO tasks(id, created, updated, status, text, requested_by, channel, thread_ts)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (tid, now, now, "running", text, requested_by, channel, thread_ts),
        )
    return tid


def update_task(tid: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated"] = time.time()
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE tasks SET {cols} WHERE id=?", (*fields.values(), tid))


def add_trace(tid: str, line: str) -> None:
    with connect() as c:
        row = c.execute("SELECT trace FROM tasks WHERE id=?", (tid,)).fetchone()
        if not row:
            return
        trace = json.loads(row["trace"] or "[]")
        trace.append(f"{time.strftime('%H:%M:%S')} {line}")
        c.execute("UPDATE tasks SET trace=?, updated=? WHERE id=?", (json.dumps(trace[-60:]), time.time(), tid))


def get_task(tid: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    return dict(row) if row else None


def recent_tasks(limit: int = 10, status: str | None = None) -> list[dict]:
    with connect() as c:
        if status:
            rows = c.execute("SELECT * FROM tasks WHERE status=? ORDER BY created DESC LIMIT ?", (status, limit))
        else:
            rows = c.execute("SELECT * FROM tasks ORDER BY created DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows.fetchall()]
