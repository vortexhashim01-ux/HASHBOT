"""Database access for identity: users, sessions, OAuth tokens and states.

This module is deliberately separate from the content repositories so that
authentication can be tested on its own and so that content queries are always
scoped by ``Repositories(user_id=...)``.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from hashbot.auth.models import GoogleConnection, SessionInfo, User
from hashbot.auth.policy import editable_setting_keys, require_setting_keys
from hashbot.core.timeutil import utc_iso
from hashbot.db.schema import Database

_SCOPED_TABLES: tuple[str, ...] = (
    "conversations",
    "messages",
    "audit_log",
    "pending_actions",
    "known_recipients",
    "reminders",
    "notes",
    "usage_daily",
    "sent_emails",
    "email_replies",
)


def _new_id() -> str:
    return uuid.uuid4().hex


def _row_to_user(row: sqlite3.Row) -> User:
    return User(
        id=row["id"],
        email=row["email"],
        display_name=row["display_name"],
        role=row["role"],
        auth_provider=row["auth_provider"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        google_sub=row["google_sub"],
        avatar_url=row["avatar_url"],
        last_login_at=row["last_login_at"],
    )


class AuthStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ users
    def get_user(self, user_id: str) -> User | None:
        if not user_id:
            return None
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _row_to_user(row) if row else None

    def get_user_by_email(self, email: str) -> User | None:
        if not email:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email.strip(),)
            ).fetchone()
        return _row_to_user(row) if row else None

    def get_user_by_google_sub(self, sub: str) -> User | None:
        if not sub:
            return None
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE google_sub = ?", (sub,)).fetchone()
        return _row_to_user(row) if row else None

    def create_user(
        self,
        *,
        email: str,
        display_name: str = "",
        role: str = "USER",
        auth_provider: str = "google",
        google_sub: str | None = None,
        avatar_url: str = "",
    ) -> User:
        now = utc_iso()
        user = User(
            id=_new_id(),
            email=email.strip().lower(),
            display_name=(display_name or "").strip()[:120],
            role=role,
            auth_provider=auth_provider,
            status="active",
            created_at=now,
            updated_at=now,
            google_sub=google_sub,
            avatar_url=avatar_url,
            last_login_at=now,
        )
        with self.db.connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO users "
                    "(id, email, display_name, role, auth_provider, status, google_sub, "
                    " avatar_url, created_at, updated_at, last_login_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        user.id,
                        user.email,
                        user.display_name,
                        user.role,
                        user.auth_provider,
                        user.status,
                        user.google_sub,
                        user.avatar_url,
                        user.created_at,
                        user.updated_at,
                        user.last_login_at,
                    ),
                )
            except sqlite3.IntegrityError:
                existing = conn.execute(
                    "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (user.email,)
                ).fetchone()
                if existing is None:
                    raise
                return _row_to_user(existing)
        return user

    def create_password_account(
        self, *, email: str, password_hash: str, display_name: str = ""
    ) -> User | None:
        """Create a USER account with an Argon2 password hash in one transaction.

        Returns ``None`` when the email already exists (case-insensitive) so the
        caller can show a neutral "account exists" message. The role is always
        USER regardless of what the caller passes - there is no role parameter.
        """
        now = utc_iso()
        user_id = _new_id()
        normalized = email.strip().lower()
        try:
            with self.db.connect() as conn:
                conn.execute(
                    "INSERT INTO users "
                    "(id, email, display_name, role, auth_provider, status, google_sub, "
                    " avatar_url, created_at, updated_at, last_login_at) "
                    "VALUES (?, ?, ?, 'USER', 'password', 'active', NULL, '', ?, ?, ?)",
                    (
                        user_id,
                        normalized,
                        (display_name or "").strip()[:120],
                        now,
                        now,
                        now,
                    ),
                )
                conn.execute(
                    "INSERT INTO user_credentials (user_id, password_hash, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (user_id, password_hash, now, now),
                )
        except sqlite3.IntegrityError:
            return None
        return User(
            id=user_id,
            email=normalized,
            display_name=(display_name or "").strip()[:120],
            role="USER",
            auth_provider="password",
            status="active",
            created_at=now,
            updated_at=now,
            google_sub=None,
            avatar_url="",
            last_login_at=now,
        )

    def get_password_hash(self, user_id: str) -> str | None:
        if not user_id:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT password_hash FROM user_credentials WHERE user_id = ?", (user_id,)
            ).fetchone()
        return row["password_hash"] if row else None

    def set_password_hash(self, user_id: str, password_hash: str) -> None:
        now = utc_iso()
        with self.db.connect() as conn:
            cursor = conn.execute(
                "UPDATE user_credentials SET password_hash = ?, updated_at = ? WHERE user_id = ?",
                (password_hash, now, user_id),
            )
            if cursor.rowcount == 0:
                conn.execute(
                    "INSERT INTO user_credentials (user_id, password_hash, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (user_id, password_hash, now, now),
                )

    def ensure_single_admin(self, email: str) -> User:
        """Make ``email`` the one and only ADMIN row, atomically.

        Called only after the configured administrator has been verified from
        ``.env``. Creates the row on first login, re-activates it if it was
        disabled, and demotes any other row that somehow carries the ADMIN role.
        """
        normalized = (email or "").strip().lower()
        now = utc_iso()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (normalized,)
            ).fetchone()
            if row is None:
                target_id = _new_id()
                conn.execute(
                    "INSERT INTO users "
                    "(id, email, display_name, role, auth_provider, status, google_sub, "
                    " avatar_url, created_at, updated_at, last_login_at) "
                    "VALUES (?, ?, 'Administrator', 'ADMIN', 'admin', 'active', NULL, '', ?, ?, NULL)",
                    (target_id, normalized, now, now),
                )
            else:
                target_id = row["id"]
                conn.execute(
                    "UPDATE users SET role = 'ADMIN', auth_provider = 'admin', "
                    "status = 'active', updated_at = ? WHERE id = ?",
                    (now, target_id),
                )
            conn.execute(
                "UPDATE users SET role = 'USER', updated_at = ? "
                "WHERE role = 'ADMIN' AND id != ?",
                (now, target_id),
            )
            fresh = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
        return _row_to_user(fresh)

    def delete_user(self, user_id: str) -> bool:
        """Permanently delete one account and every row scoped to it."""
        if not user_id:
            return False
        tables = (
            "messages",
            "conversations",
            "audit_log",
            "pending_actions",
            "known_recipients",
            "reminders",
            "notes",
            "usage_daily",
            "sent_emails",
            "email_replies",
            "user_settings",
            "user_credentials",
            "api_credentials",
            "api_usage",
            "oauth_tokens",
            "user_sessions",
            "oauth_states",
        )
        with self.db.connect() as conn:
            exists = conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone()
            if exists is None:
                return False
            for table in tables:
                try:
                    conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
                except sqlite3.OperationalError:
                    # Optional table on a very old database; ignore and continue.
                    continue
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        return True

    def touch_login(self, user_id: str) -> None:
        now = utc_iso()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
                (now, now, user_id),
            )

    def set_role(self, user_id: str, role: str) -> None:
        if role not in {"ADMIN", "USER"}:
            raise ValueError("Unknown role")
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE users SET role = ?, updated_at = ? WHERE id = ?",
                (role, utc_iso(), user_id),
            )

    def set_status(self, user_id: str, status: str) -> None:
        if status not in {"active", "disabled"}:
            raise ValueError("Unknown account status")
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE users SET status = ?, updated_at = ? WHERE id = ?",
                (status, utc_iso(), user_id),
            )

    def list_users(self) -> list[User]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY created_at, email").fetchall()
        return [_row_to_user(row) for row in rows]

    def count_users(self) -> int:
        with self.db.connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
        return int(row["n"]) if row else 0

    def list_users_with_google(self) -> list[User]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT u.* FROM users u JOIN oauth_tokens t ON t.user_id = u.id "
                "WHERE u.status = 'active' ORDER BY u.created_at"
            ).fetchall()
        return [_row_to_user(row) for row in rows]

    # --------------------------------------------------------------- sessions
    def create_session(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        ip_hash: str = "",
        user_agent: str = "",
    ) -> None:
        now = utc_iso()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO user_sessions "
                "(token_hash, user_id, created_at, expires_at, last_seen_at, ip_hash, user_agent) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (token_hash, user_id, now, expires_at, now, ip_hash[:64], user_agent[:300]),
            )

    def get_session(self, token_hash: str) -> SessionInfo | None:
        if not token_hash:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM user_sessions WHERE token_hash = ?", (token_hash,)
            ).fetchone()
        if row is None:
            return None
        return SessionInfo(
            token_hash=row["token_hash"],
            user_id=row["user_id"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
            last_seen_at=row["last_seen_at"],
            revoked_at=row["revoked_at"],
            ip_hash=row["ip_hash"],
            user_agent=row["user_agent"],
        )

    def touch_session(self, token_hash: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE user_sessions SET last_seen_at = ? WHERE token_hash = ?",
                (utc_iso(), token_hash),
            )

    def revoke_session(self, token_hash: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE user_sessions SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
                (utc_iso(), token_hash),
            )

    def revoke_user_sessions(self, user_id: str) -> int:
        with self.db.connect() as conn:
            cursor = conn.execute(
                "UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                (utc_iso(), user_id),
            )
            return cursor.rowcount

    def active_session_count(self, user_id: str) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM user_sessions "
                "WHERE user_id = ? AND revoked_at IS NULL AND expires_at > ?",
                (user_id, utc_iso()),
            ).fetchone()
        return int(row["n"]) if row else 0

    def purge_expired_sessions(self) -> int:
        with self.db.connect() as conn:
            cursor = conn.execute(
                "DELETE FROM user_sessions WHERE expires_at <= ? "
                "OR (revoked_at IS NOT NULL AND revoked_at <= ?)",
                (utc_iso(), utc_iso()),
            )
            return cursor.rowcount

    # ----------------------------------------------------------- OAuth tokens
    def save_google_token(
        self,
        user_id: str,
        *,
        token_ciphertext: str,
        scopes: list[str],
        account_email: str = "",
    ) -> None:
        now = utc_iso()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO oauth_tokens "
                "(user_id, provider, token_json, scopes, account_email, connected_at, updated_at) "
                "VALUES (?, 'google', ?, ?, ?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET token_json = excluded.token_json, "
                "scopes = excluded.scopes, account_email = excluded.account_email, "
                "updated_at = excluded.updated_at",
                (user_id, token_ciphertext, json.dumps(scopes), account_email[:320], now, now),
            )

    def get_google_token_row(self, user_id: str) -> dict[str, Any] | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM oauth_tokens WHERE user_id = ? AND provider = 'google'",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "token_json": row["token_json"],
            "scopes": json.loads(row["scopes"] or "[]"),
            "account_email": row["account_email"],
            "connected_at": row["connected_at"],
            "updated_at": row["updated_at"],
        }

    def google_connection(self, user_id: str) -> GoogleConnection:
        row = self.get_google_token_row(user_id)
        if row is None:
            return GoogleConnection(connected=False)
        return GoogleConnection(
            connected=True,
            account_email=row["account_email"],
            scopes=tuple(row["scopes"]),
            connected_at=row["connected_at"],
        )

    def update_google_token_scopes(
        self, user_id: str, *, token_ciphertext: str, scopes: list[str]
    ) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE oauth_tokens SET token_json = ?, scopes = ?, updated_at = ? "
                "WHERE user_id = ? AND provider = 'google'",
                (token_ciphertext, json.dumps(scopes), utc_iso(), user_id),
            )

    def delete_google_token(self, user_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "DELETE FROM oauth_tokens WHERE user_id = ? AND provider = 'google'", (user_id,)
            )

    # ------------------------------------------------------------ OAuth state
    def save_state(
        self,
        *,
        state: str,
        purpose: str,
        redirect_uri: str,
        code_verifier: str,
        nonce: str,
        expires_at: str,
        user_id: str | None = None,
    ) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO oauth_states "
                "(state, purpose, user_id, redirect_uri, code_verifier, nonce, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    state,
                    purpose,
                    user_id,
                    redirect_uri,
                    code_verifier,
                    nonce,
                    utc_iso(),
                    expires_at,
                ),
            )

    def consume_state(self, state: str) -> dict[str, Any] | None:
        """Atomically mark a state used and return it. A state works exactly once."""
        if not state:
            return None
        with self.db.connect() as conn:
            cursor = conn.execute(
                "UPDATE oauth_states SET used_at = ? "
                "WHERE state = ? AND used_at IS NULL AND expires_at > ?",
                (utc_iso(), state, utc_iso()),
            )
            if cursor.rowcount != 1:
                return None
            row = conn.execute("SELECT * FROM oauth_states WHERE state = ?", (state,)).fetchone()
        if row is None:
            return None
        return {key: row[key] for key in row.keys()}

    def purge_expired_states(self) -> int:
        with self.db.connect() as conn:
            cursor = conn.execute("DELETE FROM oauth_states WHERE expires_at <= ?", (utc_iso(),))
            return cursor.rowcount

    # ---------------------------------------------------------- login limits
    def record_failure(self, key: str, *, kind: str = "password") -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO login_attempts (key, ts, kind) VALUES (?, ?, ?)",
                (key, utc_iso(), kind),
            )

    def failure_count(self, key: str, *, since_iso: str) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM login_attempts WHERE key = ? AND ts >= ?",
                (key, since_iso),
            ).fetchone()
        return int(row["n"]) if row else 0

    def clear_failures(self, key: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM login_attempts WHERE key = ?", (key,))

    def purge_old_failures(self, *, before_iso: str) -> int:
        with self.db.connect() as conn:
            cursor = conn.execute("DELETE FROM login_attempts WHERE ts < ?", (before_iso,))
            return cursor.rowcount

    # --------------------------------------------------------- user settings
    def get_user_settings(self, user_id: str) -> dict[str, str]:
        """Preferences for one account, filtered to what its role may see.

        Application-wide keys are never returned to a USER, even if an old row
        still contains them.
        """
        if not user_id:
            return {}
        user = self.get_user(user_id)
        if user is None:
            return {}
        allowed = editable_setting_keys(user.role)
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT key, value FROM user_settings WHERE user_id = ?", (user_id,)
            ).fetchall()
        return {
            row["key"]: row["value"] for row in rows if row["key"] in allowed
        }

    def set_user_settings(self, user_id: str, values: dict[str, str]) -> None:
        """Save preferences, refusing application-wide keys for a USER.

        Enforced here as well as in the Settings page so no caller can persist a
        global integration value against a normal account.
        """
        user = self.get_user(user_id)
        if user is None:
            raise ValueError("Unknown user")
        require_setting_keys(user.role, values)
        now = utc_iso()
        with self.db.connect() as conn:
            for key, value in values.items():
                conn.execute(
                    "INSERT INTO user_settings (user_id, key, value, updated_at) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value, "
                    "updated_at = excluded.updated_at",
                    (user_id, key, str(value), now),
                )

    def clear_user_settings(self, user_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM user_settings WHERE user_id = ?", (user_id,))

    # ---------------------------------------------------------------- legacy
    def adopt_legacy_rows(self, user_id: str) -> None:
        """Give rows created before multi-user support to the admin account.

        Called only after a verified admin login, never for Google users, so a
        normal user can never inherit the previous owner's data.
        """
        if not user_id:
            return
        with self.db.connect() as conn:
            for table in _SCOPED_TABLES:
                try:
                    conn.execute(
                        f"UPDATE OR IGNORE {table} SET user_id = ? WHERE user_id = ''",
                        (user_id,),
                    )
                except sqlite3.Error:
                    # A table may not exist in a very old database; migration
                    # creates it on the next run.
                    continue
