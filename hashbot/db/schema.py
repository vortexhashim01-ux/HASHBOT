"""SQLite schema and connection handling.

Why WAL mode: the Streamlit app and the scheduler worker are two separate
processes that share one database file. WAL lets them read and write without
blocking each other for long, and the busy timeout makes a writer wait briefly
instead of failing with "database is locked".
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS conversations (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    summary     TEXT,
    summary_upto TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content         TEXT NOT NULL DEFAULT '',
    blocks          TEXT,
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id);

CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    conversation_id TEXT,
    tool            TEXT NOT NULL,
    args_summary    TEXT NOT NULL DEFAULT '',
    result_summary  TEXT NOT NULL DEFAULT '',
    success         INTEGER NOT NULL DEFAULT 0,
    duration_ms     INTEGER
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);

CREATE TABLE IF NOT EXISTS pending_actions (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT,
    tool            TEXT NOT NULL,
    arguments       TEXT NOT NULL,
    preview         TEXT NOT NULL,
    risk            TEXT NOT NULL DEFAULT 'HIGH',
    dedupe_hash     TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    created_at      TEXT NOT NULL,
    expires_at      TEXT NOT NULL,
    started_at      TEXT,
    finished_at     TEXT,
    result_summary  TEXT
);
-- Only one *active* copy of an identical action may exist at a time. Once the
-- action finishes (approved/rejected/expired) the index no longer covers it.
CREATE UNIQUE INDEX IF NOT EXISTS idx_pending_active
    ON pending_actions(dedupe_hash) WHERE status IN ('pending', 'executing');

CREATE TABLE IF NOT EXISTS known_recipients (
    email      TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL,
    last_used  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reminders (
    id           TEXT PRIMARY KEY,
    text         TEXT NOT NULL,
    remind_at    TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    delivered_at TEXT,
    kind         TEXT NOT NULL DEFAULT 'reminder'
);

CREATE TABLE IF NOT EXISTS notes (
    id         TEXT PRIMARY KEY,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS worker_heartbeat (
    id        INTEGER PRIMARY KEY CHECK (id = 1),
    last_beat TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'running',
    detail    TEXT
);

CREATE TABLE IF NOT EXISTS usage_daily (
    day           TEXT PRIMARY KEY,
    user_messages INTEGER NOT NULL DEFAULT 0
);

-- Emails HASHBOT sent, so a later reply can be matched by Gmail thread.
CREATE TABLE IF NOT EXISTS sent_emails (
    message_id TEXT PRIMARY KEY,
    thread_id  TEXT NOT NULL,
    to_addr    TEXT NOT NULL DEFAULT '',
    subject    TEXT NOT NULL DEFAULT '',
    body       TEXT NOT NULL DEFAULT '',
    sent_at    TEXT NOT NULL,
    source     TEXT NOT NULL DEFAULT 'tool'
);
CREATE INDEX IF NOT EXISTS idx_sent_emails_thread ON sent_emails(thread_id);

-- Incoming replies, with the tone/category judgement and what was done.
-- message_id is UNIQUE: one incoming message is never answered twice.
CREATE TABLE IF NOT EXISTS email_replies (
    id               TEXT PRIMARY KEY,
    message_id       TEXT NOT NULL UNIQUE,
    thread_id        TEXT NOT NULL,
    from_addr        TEXT NOT NULL,
    subject          TEXT NOT NULL DEFAULT '',
    body             TEXT NOT NULL DEFAULT '',
    tone             TEXT NOT NULL DEFAULT 'unknown',
    category         TEXT NOT NULL DEFAULT 'other',
    decision         TEXT NOT NULL DEFAULT 'held',
    reason           TEXT NOT NULL DEFAULT '',
    reply_subject    TEXT NOT NULL DEFAULT '',
    reply_body       TEXT NOT NULL DEFAULT '',
    seen_at          TEXT NOT NULL,
    handled_at       TEXT,
    action_id        TEXT,
    reply_message_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_email_replies_seen ON email_replies(seen_at);
"""


class Database:
    """Small wrapper that opens one short-lived connection per operation."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db(path: str | Path) -> Database:
    """Create the database file and every table if they do not exist yet."""
    db = Database(path)
    db.path.parent.mkdir(parents=True, exist_ok=True)
    with db.connect() as conn:
        conn.executescript(SCHEMA_SQL)
    return db
