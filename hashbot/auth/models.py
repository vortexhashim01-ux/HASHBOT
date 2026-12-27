"""Identity types shared by authentication, RBAC and the UI."""

from __future__ import annotations

from dataclasses import dataclass

ADMIN = "ADMIN"
USER = "USER"
ROLES = (ADMIN, USER)


@dataclass(frozen=True)
class User:
    id: str
    email: str
    display_name: str
    role: str
    auth_provider: str
    status: str
    created_at: str
    updated_at: str
    google_sub: str | None = None
    avatar_url: str = ""
    last_login_at: str | None = None

    @property
    def is_admin(self) -> bool:
        # Role always comes from the database row, never from the browser.
        return self.role == ADMIN

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    @property
    def name(self) -> str:
        return (self.display_name or self.email.split("@")[0] or "User").strip()

    @property
    def initials(self) -> str:
        parts = [part for part in self.name.replace(".", " ").split() if part]
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        return self.name[:2].upper()


@dataclass(frozen=True)
class SessionInfo:
    token_hash: str
    user_id: str
    created_at: str
    expires_at: str
    last_seen_at: str
    revoked_at: str | None = None
    ip_hash: str = ""
    user_agent: str = ""


@dataclass(frozen=True)
class GoogleConnection:
    """What the UI may know about a user's Google link (never the tokens)."""

    connected: bool
    account_email: str = ""
    scopes: tuple[str, ...] = ()
    connected_at: str = ""

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes
