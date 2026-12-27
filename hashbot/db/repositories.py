"""All SQL lives here, one repository per table.

Keeping the SQL in one module makes it easy to see which code can change data
and keeps the Streamlit pages free of database details.

Multi-user isolation: ``Repositories(db, user_id=...)`` scopes every content
query to that user. The default (``None``) means the legacy/global owner and is
used only by the scheduler for pre-multi-user rows and by tests. There is no
code path where a caller can pass another user's id by accident: the id comes
from the verified session, and every SELECT includes ``user_id = ?``.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any, Iterable

from hashbot.core.models import (
    AuditEntry,
    Conversation,
    EmailReply,
    Note,
    PendingAction,
    Reminder,
    SentEmail,
    StoredMessage,
)
from hashbot.core.timeutil import utc_iso
from hashbot.db.schema import Database


def _new_id() -> str:
    return uuid.uuid4().hex


def _row_to_conversation(row: sqlite3.Row) -> Conversation:
    return Conversation(
        id=row["id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        summary=row["summary"],
        summary_upto=row["summary_upto"],
    )


def _row_to_message(row: sqlite3.Row) -> StoredMessage:
    blocks = json.loads(row["blocks"]) if row["blocks"] else None
    return StoredMessage(
        id=row["id"],
        conversation_id=row["conversation_id"],
        role=row["role"],
        content=row["content"],
        blocks=blocks,
        created_at=row["created_at"],
    )


class ConversationRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def create(self, title: str = "New chat") -> Conversation:
        now = utc_iso()
        conv = Conversation(
            id=_new_id(), title=title or "New chat", created_at=now, updated_at=now
        )
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO conversations (id, user_id, title, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (conv.id, self.user_id, conv.title, now, now),
            )
        return conv

    def list_all(self) -> list[Conversation]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM conversations WHERE user_id = ? "
                "ORDER BY updated_at DESC, rowid DESC",
                (self.user_id,),
            ).fetchall()
        return [_row_to_conversation(row) for row in rows]

    def get(self, conversation_id: str) -> Conversation | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, self.user_id),
            ).fetchone()
        return _row_to_conversation(row) if row else None

    def rename(self, conversation_id: str, title: str) -> None:
        clean = (title or "").strip() or "Untitled chat"
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? "
                "WHERE id = ? AND user_id = ?",
                (clean[:120], utc_iso(), conversation_id, self.user_id),
            )

    def autotitle(self, conversation_id: str, first_message: str) -> None:
        """Give a brand-new chat a useful name from its first message."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT title FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, self.user_id),
            ).fetchone()
            if not row or row["title"] not in ("New chat", ""):
                return
            text = " ".join((first_message or "").split())
            title = (text[:57] + "...") if len(text) > 60 else (text or "New chat")
            conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? "
                "WHERE id = ? AND user_id = ?",
                (title, utc_iso(), conversation_id, self.user_id),
            )

    def touch(self, conversation_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ? AND user_id = ?",
                (utc_iso(), conversation_id, self.user_id),
            )

    def delete(self, conversation_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "DELETE FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, self.user_id),
            )

    def delete_all(self) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM conversations WHERE user_id = ?", (self.user_id,))

    def set_summary(self, conversation_id: str, summary: str, upto_message_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE conversations SET summary = ?, summary_upto = ? "
                "WHERE id = ? AND user_id = ?",
                (summary, upto_message_id, conversation_id, self.user_id),
            )

    def summary_upto(self, conversation_id: str) -> str | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT summary_upto FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, self.user_id),
            ).fetchone()
        return row["summary_upto"] if row else None


class MessageRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def add(
        self,
        conversation_id: str,
        role: str,
        content: str = "",
        blocks: list[dict[str, Any]] | None = None,
    ) -> StoredMessage:
        # A conversation from another user is never writable: the INSERT is
        # guarded by an ownership check below.
        if not self._owns(conversation_id):
            raise PermissionError("This conversation does not belong to the signed-in user.")
        message = StoredMessage(
            id=_new_id(),
            conversation_id=conversation_id,
            role=role,
            content=content or "",
            blocks=blocks,
            created_at=utc_iso(),
        )
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO messages "
                "(id, user_id, conversation_id, role, content, blocks, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    message.id,
                    self.user_id,
                    conversation_id,
                    role,
                    message.content,
                    json.dumps(blocks) if blocks else None,
                    message.created_at,
                ),
            )
        return message

    def _owns(self, conversation_id: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM conversations WHERE id = ? AND user_id = ?",
                (conversation_id, self.user_id),
            ).fetchone()
        return row is not None

    def list_for(self, conversation_id: str) -> list[StoredMessage]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? AND user_id = ? "
                "ORDER BY rowid",
                (conversation_id, self.user_id),
            ).fetchall()
        return [_row_to_message(row) for row in rows]

    def list_after(self, conversation_id: str, after_id: str | None) -> list[StoredMessage]:
        if not after_id:
            return self.list_for(conversation_id)
        with self.db.connect() as conn:
            anchor = conn.execute(
                "SELECT rowid FROM messages "
                "WHERE id = ? AND conversation_id = ? AND user_id = ?",
                (after_id, conversation_id, self.user_id),
            ).fetchone()
            if not anchor:
                return self.list_for(conversation_id)
            rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? AND user_id = ? "
                "AND rowid > ? ORDER BY rowid",
                (conversation_id, self.user_id, anchor["rowid"]),
            ).fetchall()
        return [_row_to_message(row) for row in rows]

    def count(self, conversation_id: str) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM messages WHERE conversation_id = ? AND user_id = ?",
                (conversation_id, self.user_id),
            ).fetchone()
        return int(row["n"])

    def delete_all(self) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM messages WHERE user_id = ?", (self.user_id,))


class SettingsRepo:
    """Application-wide settings saved by an admin (never per-user secrets)."""

    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db

    def all(self) -> dict[str, str]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {row["key"]: row["value"] for row in rows}

    def set_many(self, values: dict[str, str]) -> None:
        now = utc_iso()
        with self.db.connect() as conn:
            for key, value in values.items():
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (key, str(value), now),
                )

    def delete(self, key: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))

    def clear(self) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM settings")


class AuditRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def add(
        self,
        *,
        tool: str,
        args_summary: str,
        result_summary: str,
        success: bool,
        conversation_id: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO audit_log "
                "(user_id, ts, conversation_id, tool, args_summary, result_summary, success, duration_ms) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    self.user_id,
                    utc_iso(),
                    conversation_id,
                    tool,
                    args_summary[:2000],
                    result_summary[:2000],
                    1 if success else 0,
                    duration_ms,
                ),
            )

    def recent(self, limit: int = 200, *, all_users: bool = False) -> list[AuditEntry]:
        query = "SELECT * FROM audit_log"
        params: list[Any] = []
        if not all_users:
            query += " WHERE user_id = ?"
            params.append(self.user_id)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            AuditEntry(
                id=row["id"],
                ts=row["ts"],
                conversation_id=row["conversation_id"],
                tool=row["tool"],
                args_summary=row["args_summary"],
                result_summary=row["result_summary"],
                success=bool(row["success"]),
                duration_ms=row["duration_ms"],
                user_id=row["user_id"],
            )
            for row in rows
        ]

    def clear(self, *, all_users: bool = False) -> None:
        with self.db.connect() as conn:
            if all_users:
                conn.execute("DELETE FROM audit_log")
            else:
                conn.execute("DELETE FROM audit_log WHERE user_id = ?", (self.user_id,))


class PendingRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    @staticmethod
    def _row(row: sqlite3.Row) -> PendingAction:
        return PendingAction(
            id=row["id"],
            conversation_id=row["conversation_id"],
            tool=row["tool"],
            arguments=json.loads(row["arguments"]),
            preview=row["preview"],
            risk=row["risk"],
            status=row["status"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
            finished_at=row["finished_at"],
            result_summary=row["result_summary"],
            user_id=row["user_id"],
        )

    def insert(
        self,
        *,
        tool: str,
        arguments: dict[str, Any],
        preview: str,
        risk: str,
        dedupe_hash: str,
        conversation_id: str | None,
        expires_at: str,
    ) -> tuple[PendingAction, bool]:
        """Insert a pending action. Returns ``(action, created)``.

        The partial unique index means an identical *active* action can never be
        queued twice; when that happens we return the existing row instead.
        """
        action_id = _new_id()
        now = utc_iso()
        with self.db.connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO pending_actions "
                    "(id, user_id, conversation_id, tool, arguments, preview, risk, dedupe_hash, "
                    " status, created_at, expires_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
                    (
                        action_id,
                        self.user_id,
                        conversation_id,
                        tool,
                        json.dumps(arguments, default=str),
                        preview,
                        risk,
                        dedupe_hash,
                        now,
                        expires_at,
                    ),
                )
            except sqlite3.IntegrityError:
                existing = conn.execute(
                    "SELECT * FROM pending_actions WHERE user_id = ? AND dedupe_hash = ? "
                    "AND status IN ('pending', 'executing') LIMIT 1",
                    (self.user_id, dedupe_hash),
                ).fetchone()
                if existing is None:
                    raise
                return self._row(existing), False
            row = conn.execute(
                "SELECT * FROM pending_actions WHERE id = ?", (action_id,)
            ).fetchone()
        return self._row(row), True

    def get(self, action_id: str) -> PendingAction | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM pending_actions WHERE id = ? AND user_id = ?",
                (action_id, self.user_id),
            ).fetchone()
        return self._row(row) if row else None

    def list(
        self,
        *,
        statuses: Iterable[str] | None = None,
        conversation_id: str | None = None,
        limit: int = 200,
    ) -> list[PendingAction]:
        query = "SELECT * FROM pending_actions WHERE user_id = ?"
        params: list[Any] = [self.user_id]
        if statuses:
            values = list(statuses)
            query += f" AND status IN ({','.join('?' for _ in values)})"
            params.extend(values)
        if conversation_id:
            query += " AND conversation_id = ?"
            params.append(conversation_id)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row(row) for row in rows]

    def claim(self, action_id: str) -> bool:
        """Atomically move pending -> executing.

        This single guarded UPDATE is what makes a double click (or a second
        browser tab) harmless: only one caller can change the row.
        """
        with self.db.connect() as conn:
            cursor = conn.execute(
                "UPDATE pending_actions SET status = 'executing', started_at = ? "
                "WHERE id = ? AND user_id = ? AND status = 'pending'",
                (utc_iso(), action_id, self.user_id),
            )
            return cursor.rowcount == 1

    def finish(self, action_id: str, status: str, summary: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE pending_actions SET status = ?, finished_at = ?, result_summary = ? "
                "WHERE id = ? AND user_id = ?",
                (status, utc_iso(), summary[:2000], action_id, self.user_id),
            )

    def resolve(self, action_id: str, status: str, summary: str) -> bool:
        """Guarded transition used for reject/expire: only a pending row changes."""
        with self.db.connect() as conn:
            cursor = conn.execute(
                "UPDATE pending_actions SET status = ?, finished_at = ?, result_summary = ? "
                "WHERE id = ? AND user_id = ? AND status = 'pending'",
                (status, utc_iso(), summary[:2000], action_id, self.user_id),
            )
            return cursor.rowcount == 1

    def expire_due(self) -> int:
        with self.db.connect() as conn:
            cursor = conn.execute(
                "UPDATE pending_actions SET status = 'expired', finished_at = ? "
                "WHERE user_id = ? AND status = 'pending' AND expires_at <= ?",
                (utc_iso(), self.user_id, utc_iso()),
            )
            return cursor.rowcount


class RecipientRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def is_known(self, email: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM known_recipients WHERE user_id = ? AND email = ?",
                (self.user_id, email.lower()),
            ).fetchone()
        return row is not None

    def remember(self, email: str) -> None:
        now = utc_iso()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO known_recipients (user_id, email, first_seen, last_used) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, email) DO UPDATE SET last_used = excluded.last_used",
                (self.user_id, email.lower(), now, now),
            )

    def all(self) -> list[str]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT email FROM known_recipients WHERE user_id = ? ORDER BY email",
                (self.user_id,),
            ).fetchall()
        return [row["email"] for row in rows]


class NoteRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def add(self, text: str) -> Note:
        note = Note(id=_new_id(), text=text.strip(), created_at=utc_iso())
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO notes (id, user_id, text, created_at) VALUES (?, ?, ?, ?)",
                (note.id, self.user_id, note.text, note.created_at),
            )
        return note

    def list_all(self, limit: int = 100) -> list[Note]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM notes WHERE user_id = ? ORDER BY rowid DESC LIMIT ?",
                (self.user_id, limit),
            ).fetchall()
        return [
            Note(id=row["id"], text=row["text"], created_at=row["created_at"]) for row in rows
        ]

    def latest(self, limit: int = 20) -> list[Note]:
        return list(reversed(self.list_all(limit)))

    def delete(self, note_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "DELETE FROM notes WHERE id = ? AND user_id = ?", (note_id, self.user_id)
            )


class ReminderRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def add(self, text: str, remind_at: str, kind: str = "reminder") -> Reminder:
        reminder = Reminder(
            id=_new_id(),
            text=text.strip(),
            remind_at=remind_at,
            created_at=utc_iso(),
            delivered_at=None,
            kind=kind,
        )
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO reminders (id, user_id, text, remind_at, created_at, kind) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    reminder.id,
                    self.user_id,
                    reminder.text,
                    reminder.remind_at,
                    reminder.created_at,
                    kind,
                ),
            )
        return reminder

    def due(self, now_iso: str, *, kind: str | None = None) -> list[Reminder]:
        query = (
            "SELECT * FROM reminders WHERE user_id = ? AND delivered_at IS NULL "
            "AND remind_at <= ?"
        )
        params: list[Any] = [self.user_id, now_iso]
        if kind:
            query += " AND kind = ?"
            params.append(kind)
        query += " ORDER BY remind_at"
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row(row) for row in rows]

    def list(self, *, include_delivered: bool = False, limit: int = 50) -> list[Reminder]:
        query = "SELECT * FROM reminders WHERE user_id = ?"
        params: list[Any] = [self.user_id]
        if not include_delivered:
            query += " AND delivered_at IS NULL"
        query += " ORDER BY remind_at LIMIT ?"
        params.append(limit)
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row(row) for row in rows]

    def mark_delivered(self, reminder_id: str) -> bool:
        """Guarded update: a reminder can only be delivered once."""
        with self.db.connect() as conn:
            cursor = conn.execute(
                "UPDATE reminders SET delivered_at = ? "
                "WHERE id = ? AND user_id = ? AND delivered_at IS NULL",
                (utc_iso(), reminder_id, self.user_id),
            )
            return cursor.rowcount == 1

    def exists_on(self, kind: str, day_prefix: str) -> bool:
        """True when a job of this kind already ran on that local date."""
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM reminders WHERE user_id = ? AND kind = ? "
                "AND substr(remind_at, 1, 10) = ? LIMIT 1",
                (self.user_id, kind, day_prefix),
            ).fetchone()
        return row is not None

    @staticmethod
    def _row(row: sqlite3.Row) -> Reminder:
        return Reminder(
            id=row["id"],
            text=row["text"],
            remind_at=row["remind_at"],
            created_at=row["created_at"],
            delivered_at=row["delivered_at"],
            kind=row["kind"],
        )


class UsageRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def count(self, day: str) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT user_messages FROM usage_daily WHERE user_id = ? AND day = ?",
                (self.user_id, day),
            ).fetchone()
        return int(row["user_messages"]) if row else 0

    def increment(self, day: str) -> int:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO usage_daily (user_id, day, user_messages) VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, day) DO UPDATE SET user_messages = user_messages + 1",
                (self.user_id, day),
            )
            row = conn.execute(
                "SELECT user_messages FROM usage_daily WHERE user_id = ? AND day = ?",
                (self.user_id, day),
            ).fetchone()
        return int(row["user_messages"])


class HeartbeatRepo:
    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db

    def beat(self, status: str = "running", detail: str = "") -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO worker_heartbeat (id, last_beat, status, detail) VALUES (1, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET last_beat = excluded.last_beat, "
                "status = excluded.status, detail = excluded.detail",
                (utc_iso(), status, detail),
            )

    def get(self) -> dict[str, str] | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM worker_heartbeat WHERE id = 1").fetchone()
        if not row:
            return None
        return {"last_beat": row["last_beat"], "status": row["status"], "detail": row["detail"] or ""}


class SentEmailRepo:
    """Emails HASHBOT sent, so a reply can be matched by Gmail thread id."""

    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def remember(
        self,
        *,
        message_id: str,
        thread_id: str,
        to_addr: str = "",
        subject: str = "",
        body: str = "",
        source: str = "tool",
    ) -> None:
        if not message_id or not thread_id:
            return
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO sent_emails "
                "(message_id, user_id, thread_id, to_addr, subject, body, sent_at, source) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(message_id) DO NOTHING",
                (
                    message_id,
                    self.user_id,
                    thread_id,
                    to_addr[:320],
                    subject[:300],
                    body[:20000],
                    utc_iso(),
                    source,
                ),
            )

    def since(self, since_iso: str, *, limit: int = 500) -> list[SentEmail]:
        """Sent emails, newest first. Also used to build the thread allow-list."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sent_emails WHERE user_id = ? AND sent_at >= ? "
                "ORDER BY sent_at DESC LIMIT ?",
                (self.user_id, since_iso, limit),
            ).fetchall()
        return [self._row(row) for row in rows]

    def get_by_thread(self, thread_id: str) -> SentEmail | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sent_emails WHERE user_id = ? AND thread_id = ? "
                "ORDER BY sent_at DESC LIMIT 1",
                (self.user_id, thread_id),
            ).fetchone()
        return self._row(row) if row else None

    @staticmethod
    def _row(row: sqlite3.Row) -> SentEmail:
        return SentEmail(
            message_id=row["message_id"],
            thread_id=row["thread_id"],
            to_addr=row["to_addr"],
            subject=row["subject"],
            body=row["body"],
            sent_at=row["sent_at"],
            source=row["source"],
        )


class ReplyRepo:
    """Incoming email replies and the decision made about each one."""

    def __init__(self, db: Database, user_id: str = "") -> None:
        self.db = db
        self.user_id = user_id

    def exists(self, message_id: str) -> bool:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM email_replies WHERE message_id = ? AND user_id = ? LIMIT 1",
                (message_id, self.user_id),
            ).fetchone()
        return row is not None

    def add(
        self,
        *,
        message_id: str,
        thread_id: str,
        from_addr: str,
        subject: str,
        body: str,
        tone: str,
        category: str,
        decision: str,
        reason: str,
        reply_subject: str,
        reply_body: str,
        action_id: str | None = None,
        reply_message_id: str | None = None,
    ) -> EmailReply | None:
        """Store one reply. Returns None when it was already handled.

        The UNIQUE constraint on ``message_id`` is the real guard against two
        processes (worker + the page button) answering the same email twice.
        """
        reply = EmailReply(
            id=_new_id(),
            message_id=message_id,
            thread_id=thread_id,
            from_addr=from_addr,
            subject=subject,
            body=body,
            tone=tone,
            category=category,
            decision=decision,
            reason=reason,
            reply_subject=reply_subject,
            reply_body=reply_body,
            seen_at=utc_iso(),
            handled_at=utc_iso(),
            action_id=action_id,
            reply_message_id=reply_message_id,
        )
        with self.db.connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO email_replies "
                    "(id, user_id, message_id, thread_id, from_addr, subject, body, tone, category, "
                    " decision, reason, reply_subject, reply_body, seen_at, handled_at, "
                    " action_id, reply_message_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        reply.id,
                        self.user_id,
                        reply.message_id,
                        reply.thread_id,
                        reply.from_addr,
                        reply.subject,
                        reply.body,
                        reply.tone,
                        reply.category,
                        reply.decision,
                        reply.reason,
                        reply.reply_subject,
                        reply.reply_body,
                        reply.seen_at,
                        reply.handled_at,
                        reply.action_id,
                        reply.reply_message_id,
                    ),
                )
            except sqlite3.IntegrityError:
                return None
        return reply

    def recent(self, limit: int = 100) -> list[EmailReply]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM email_replies WHERE user_id = ? ORDER BY seen_at DESC LIMIT ?",
                (self.user_id, limit),
            ).fetchall()
        return [self._row(row) for row in rows]

    def count_auto_sent_since(self, since_iso: str) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM email_replies "
                "WHERE user_id = ? AND decision = 'auto_sent' AND seen_at >= ?",
                (self.user_id, since_iso),
            ).fetchone()
        return int(row["n"]) if row else 0

    def get(self, reply_id: str) -> EmailReply | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM email_replies WHERE id = ? AND user_id = ?",
                (reply_id, self.user_id),
            ).fetchone()
        return self._row(row) if row else None

    def forget(self, message_id: str) -> int:
        """Remove a row so a failed reply can be tried again on the next poll."""
        with self.db.connect() as conn:
            cursor = conn.execute(
                "DELETE FROM email_replies WHERE message_id = ? AND user_id = ?",
                (message_id, self.user_id),
            )
            return cursor.rowcount

    @staticmethod
    def _row(row: sqlite3.Row) -> EmailReply:
        return EmailReply(
            id=row["id"],
            message_id=row["message_id"],
            thread_id=row["thread_id"],
            from_addr=row["from_addr"],
            subject=row["subject"],
            body=row["body"],
            tone=row["tone"],
            category=row["category"],
            decision=row["decision"],
            reason=row["reason"],
            reply_subject=row["reply_subject"],
            reply_body=row["reply_body"],
            seen_at=row["seen_at"],
            handled_at=row["handled_at"],
            action_id=row["action_id"],
            reply_message_id=row["reply_message_id"],
        )


class Repositories:
    """Container so callers can pass one object around.

    ``user_id`` scopes every content repository. ``auth`` is deliberately
    global: it manages the accounts themselves.
    """

    def __init__(self, db: Database, user_id: str | None = None) -> None:
        from hashbot.auth.store import AuthStore

        self.db = db
        self.user_id = (user_id or "").strip()
        self.conversations = ConversationRepo(db, self.user_id)
        self.messages = MessageRepo(db, self.user_id)
        self.settings = SettingsRepo(db, self.user_id)
        self.audit = AuditRepo(db, self.user_id)
        self.pending = PendingRepo(db, self.user_id)
        self.recipients = RecipientRepo(db, self.user_id)
        self.notes = NoteRepo(db, self.user_id)
        self.reminders = ReminderRepo(db, self.user_id)
        self.usage = UsageRepo(db, self.user_id)
        self.heartbeat = HeartbeatRepo(db, self.user_id)
        self.sent_emails = SentEmailRepo(db, self.user_id)
        self.replies = ReplyRepo(db, self.user_id)
        self.auth = AuthStore(db)

    def for_user(self, user_id: str) -> "Repositories":
        return Repositories(self.db, user_id)
