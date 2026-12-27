"""SQLite schema, multi-user migration and connection handling.

Why WAL mode: the Streamlit app and the scheduler worker are two separate
processes that share one database file. WAL lets them read and write without
blocking each other for long, and the busy timeout makes a writer wait briefly
instead of failing with "database is locked".

Multi-user rule: every row that belongs to a person stores a ``user_id``.
Legacy rows created before multi-user support use the empty string, which is
claimed by the configured admin account on first admin login (see
``hashbot.auth.store.AuthStore.adopt_legacy_rows``). Repository queries always
filter on ``user_id = ?`` and default to ``''``, so one user's rows can never be
returned to another user.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_SQL = """
-- ---------------------------------------------------------------- identity
CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT NOT NULL DEFAULT '',
    role          TEXT NOT NULL DEFAULT 'USER' CHECK (role IN ('ADMIN', 'USER')),
    auth_provider TEXT NOT NULL DEFAULT 'google'
                  CHECK (auth_provider IN ('google', 'admin', 'password')),
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    google_sub    TEXT,
    avatar_url    TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    last_login_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub)
    WHERE google_sub IS NOT NULL;

-- Argon2id password hash for accounts that register with email + password.
-- Kept in its own table so a user row never carries a hash by accident and so
-- Google-only accounts simply have no row here.
CREATE TABLE IF NOT EXISTS user_credentials (
    user_id       TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

-- Personal AI provider API keys. Ciphertext only (Fernet); the UI only ever
-- sees metadata such as the last-4 hint and the last connection test result.
CREATE TABLE IF NOT EXISTS api_credentials (
    user_id           TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider          TEXT NOT NULL CHECK (provider IN ('gemini', 'anthropic')),
    key_ciphertext    TEXT NOT NULL,
    key_hint          TEXT NOT NULL DEFAULT '',
    status            TEXT NOT NULL DEFAULT 'untested'
                      CHECK (status IN ('untested', 'connected', 'failed')),
    last_tested_at    TEXT,
    last_test_ok      INTEGER,
    last_test_message TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    PRIMARY KEY (user_id, provider)
);

-- HASHBOT-tracked LLM request telemetry. This is our own measurement of calls
-- made through HASHBOT; it is separate from (and never presented as) provider
-- billing or provider-reported quota data.
CREATE TABLE IF NOT EXISTS api_usage (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id           TEXT NOT NULL DEFAULT '',
    ts                TEXT NOT NULL,
    provider          TEXT NOT NULL,
    model             TEXT NOT NULL DEFAULT '',
    source            TEXT NOT NULL DEFAULT 'chat',
    credential_source TEXT NOT NULL DEFAULT 'personal',
    ok                INTEGER NOT NULL DEFAULT 0,
    status            TEXT NOT NULL DEFAULT 'error',
    http_status       INTEGER,
    error_type        TEXT NOT NULL DEFAULT '',
    error_message     TEXT NOT NULL DEFAULT '',
    latency_ms        INTEGER NOT NULL DEFAULT 0,
    input_tokens      INTEGER NOT NULL DEFAULT 0,
    output_tokens     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_api_usage_ts ON api_usage(ts);
CREATE INDEX IF NOT EXISTS idx_api_usage_user_ts ON api_usage(user_id, ts);

-- Server-side sessions. The browser only ever holds a random token in
-- Streamlit's server-side session state; the database stores its SHA-256 hash.
CREATE TABLE IF NOT EXISTS user_sessions (
    token_hash   TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    revoked_at   TEXT,
    ip_hash      TEXT NOT NULL DEFAULT '',
    user_agent   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON user_sessions(expires_at);

-- OAuth refresh/access tokens, Fernet-encrypted at rest. Never exposed to the
-- frontend and never written to audit logs.
CREATE TABLE IF NOT EXISTS oauth_tokens (
    user_id       TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    provider      TEXT NOT NULL DEFAULT 'google',
    token_json    TEXT NOT NULL,
    scopes        TEXT NOT NULL DEFAULT '[]',
    account_email TEXT NOT NULL DEFAULT '',
    connected_at  TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

-- Single-use OAuth state + PKCE verifier for each authorization request.
CREATE TABLE IF NOT EXISTS oauth_states (
    state         TEXT PRIMARY KEY,
    purpose       TEXT NOT NULL CHECK (purpose IN ('login', 'connect')),
    user_id       TEXT,
    redirect_uri  TEXT NOT NULL,
    code_verifier TEXT NOT NULL,
    nonce         TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    expires_at    TEXT NOT NULL,
    used_at       TEXT
);
CREATE INDEX IF NOT EXISTS idx_oauth_states_expiry ON oauth_states(expires_at);

-- Login throttling. Only failures are stored; successful logins clear the key.
CREATE TABLE IF NOT EXISTS login_attempts (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    key     TEXT NOT NULL,
    ts      TEXT NOT NULL,
    kind    TEXT NOT NULL DEFAULT 'password'
);
CREATE INDEX IF NOT EXISTS idx_login_attempts_key ON login_attempts(key, ts);

-- Per-user preference overrides (the global settings table stays admin-only).
CREATE TABLE IF NOT EXISTS user_settings (
    user_id    TEXT NOT NULL,
    key        TEXT NOT NULL,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

-- ------------------------------------------------------------- user content
CREATE TABLE IF NOT EXISTS conversations (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL DEFAULT '',
    title        TEXT NOT NULL,
    summary      TEXT,
    summary_upto TEXT,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id              TEXT PRIMARY KEY,
    user_id         TEXT NOT NULL DEFAULT '',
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
    user_id         TEXT NOT NULL DEFAULT '',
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
    user_id         TEXT NOT NULL DEFAULT '',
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
-- The per-user active-action index is created by migrate(), after user_id is
-- guaranteed to exist on older databases.

CREATE TABLE IF NOT EXISTS known_recipients (
    user_id    TEXT NOT NULL DEFAULT '',
    email      TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_used  TEXT NOT NULL,
    PRIMARY KEY (user_id, email)
);

CREATE TABLE IF NOT EXISTS reminders (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL DEFAULT '',
    text         TEXT NOT NULL,
    remind_at    TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    delivered_at TEXT,
    kind         TEXT NOT NULL DEFAULT 'reminder'
);

CREATE TABLE IF NOT EXISTS notes (
    id         TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL DEFAULT '',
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
    user_id       TEXT NOT NULL DEFAULT '',
    day           TEXT NOT NULL,
    user_messages INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);

-- Emails HASHBOT sent, so a later reply can be matched by Gmail thread.
CREATE TABLE IF NOT EXISTS sent_emails (
    message_id TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL DEFAULT '',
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
    user_id          TEXT NOT NULL DEFAULT '',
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

#: Tables that existed before multi-user support and need a user_id column.
_SCOPED_TABLES: tuple[str, ...] = (
    "conversations",
    "messages",
    "audit_log",
    "pending_actions",
    "reminders",
    "notes",
    "sent_emails",
    "email_replies",
)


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


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _primary_key_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    ordered = sorted((row for row in rows if row[5]), key=lambda row: row[5])
    return [row[1] for row in ordered]


def _add_user_id(conn: sqlite3.Connection, table: str) -> None:
    if "user_id" not in _columns(conn, table):
        # Added as NOT NULL with a default because SQLite cannot add a
        # NOT NULL column without one; '' means "legacy/global row".
        conn.execute(
            f"ALTER TABLE {table} ADD COLUMN user_id TEXT NOT NULL DEFAULT ''"
        )


def _rebuild_known_recipients(conn: sqlite3.Connection) -> None:
    """Old table keyed only on email; new one is per user."""
    if _primary_key_columns(conn, "known_recipients") == ["user_id", "email"]:
        return
    conn.executescript(
        """
        CREATE TABLE known_recipients_new (
            user_id    TEXT NOT NULL DEFAULT '',
            email      TEXT NOT NULL,
            first_seen TEXT NOT NULL,
            last_used  TEXT NOT NULL,
            PRIMARY KEY (user_id, email)
        );
        INSERT OR IGNORE INTO known_recipients_new (user_id, email, first_seen, last_used)
            SELECT '', email, first_seen, last_used FROM known_recipients;
        DROP TABLE known_recipients;
        ALTER TABLE known_recipients_new RENAME TO known_recipients;
        """
    )


def _rebuild_usage_daily(conn: sqlite3.Connection) -> None:
    if _primary_key_columns(conn, "usage_daily") == ["user_id", "day"]:
        return
    conn.executescript(
        """
        CREATE TABLE usage_daily_new (
            user_id       TEXT NOT NULL DEFAULT '',
            day           TEXT NOT NULL,
            user_messages INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, day)
        );
        INSERT OR IGNORE INTO usage_daily_new (user_id, day, user_messages)
            SELECT '', day, user_messages FROM usage_daily;
        DROP TABLE usage_daily;
        ALTER TABLE usage_daily_new RENAME TO usage_daily;
        """
    )


def _rebuild_users_for_password_auth(conn: sqlite3.Connection) -> None:
    """Add 'password' to the users.auth_provider CHECK constraint on old files.

    SQLite cannot alter a CHECK constraint in place, so the table is copied
    into a new one with the same columns and swapped in. This runs with
    foreign keys switched off by ``init_db``; child tables keep referencing
    the table name ``users``, which exists again once the swap is done.
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
    ).fetchone()
    if row is None or not row["sql"] or "'password'" in row["sql"]:
        return
    conn.executescript(
        """
        CREATE TABLE users_new (
            id            TEXT PRIMARY KEY,
            email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
            display_name  TEXT NOT NULL DEFAULT '',
            role          TEXT NOT NULL DEFAULT 'USER' CHECK (role IN ('ADMIN', 'USER')),
            auth_provider TEXT NOT NULL DEFAULT 'google'
                          CHECK (auth_provider IN ('google', 'admin', 'password')),
            status        TEXT NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active', 'disabled')),
            google_sub    TEXT,
            avatar_url    TEXT NOT NULL DEFAULT '',
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL,
            last_login_at TEXT
        );
        INSERT INTO users_new
            (id, email, display_name, role, auth_provider, status, google_sub,
             avatar_url, created_at, updated_at, last_login_at)
            SELECT id, email, display_name, role, auth_provider, status, google_sub,
                   avatar_url, created_at, updated_at, last_login_at
            FROM users;
        DROP TABLE users;
        ALTER TABLE users_new RENAME TO users;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub)
            WHERE google_sub IS NOT NULL;
        """
    )


def migrate(conn: sqlite3.Connection) -> None:
    """Bring an existing database up to the multi-user schema. Idempotent."""
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'"
    ).fetchone():
        _rebuild_users_for_password_auth(conn)

    for table in _SCOPED_TABLES:
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone():
            _add_user_id(conn, table)

    # Composite-primary-key tables have to be rebuilt to add user_id to the key.
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='known_recipients'"
    ).fetchone():
        if "user_id" not in _columns(conn, "known_recipients"):
            _rebuild_known_recipients(conn)
        elif _primary_key_columns(conn, "known_recipients") != ["user_id", "email"]:
            _rebuild_known_recipients(conn)

    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_daily'"
    ).fetchone():
        if "user_id" not in _columns(conn, "usage_daily"):
            _rebuild_usage_daily(conn)
        elif _primary_key_columns(conn, "usage_daily") != ["user_id", "day"]:
            _rebuild_usage_daily(conn)

    # Indexes that reference user_id can only be created after the column exists.
    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_conversations_user
            ON conversations(user_id, updated_at);
        CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id);
        CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_log(user_id, ts);
        CREATE INDEX IF NOT EXISTS idx_pending_user ON pending_actions(user_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_reminders_user ON reminders(user_id, remind_at);
        CREATE INDEX IF NOT EXISTS idx_notes_user ON notes(user_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_sent_emails_user ON sent_emails(user_id, sent_at);
        CREATE INDEX IF NOT EXISTS idx_email_replies_user ON email_replies(user_id, seen_at);
        """
    )

    # The old unique index did not include user_id, so two users could not queue
    # the same action at the same time. Drop and recreate it when necessary.
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_pending_active'"
    ).fetchone()
    if row is None:
        conn.executescript(
            """
            CREATE UNIQUE INDEX idx_pending_active
                ON pending_actions(user_id, dedupe_hash)
                WHERE status IN ('pending', 'executing');
            """
        )
    elif row["sql"] and "user_id" not in row["sql"]:
        conn.executescript(
            """
            DROP INDEX IF EXISTS idx_pending_active;
            CREATE UNIQUE INDEX idx_pending_active
                ON pending_actions(user_id, dedupe_hash)
                WHERE status IN ('pending', 'executing');
            """
        )


def init_db(path: str | Path) -> Database:
    """Create the database file and every table, migrating older files."""
    db = Database(path)
    db.path.parent.mkdir(parents=True, exist_ok=True)
    with db.connect() as conn:
        # Foreign keys must be off while a table is rebuilt in migrate(); the
        # pragma is a no-op inside a transaction, so set it before any writes.
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.executescript(SCHEMA_SQL)
        migrate(conn)
        conn.execute("PRAGMA foreign_keys=ON")
    return db
