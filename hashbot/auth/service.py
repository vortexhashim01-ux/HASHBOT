"""Authentication and authorization rules.

Everything here runs on the server. The browser never receives a role, a
password hash, a session token it can read, or a Google token; it only gets the
rendered page Streamlit produces. Every page and every admin action re-reads
the user row by id, so a disabled account or a revoked session takes effect on
the next interaction.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass
from datetime import timedelta

from hashbot.auth.crypto import TokenCryptoError, encrypt_token
from hashbot.auth.models import ADMIN, USER, User
from hashbot.auth.passwords import verify_admin_password
from hashbot.auth.store import AuthStore
from hashbot.config.settings import Settings
from hashbot.core.timeutil import parse_iso, utc_iso, utc_now
from hashbot.db.schema import Database

MAX_FAILURES = 5
FAILURE_WINDOW_MINUTES = 15
SESSION_TOUCH_MINUTES = 5


class AuthError(Exception):
    """A message safe to show on the sign-in page."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class LoginSuccess:
    user: User
    token: str


def _email_key(email: str) -> str:
    return "email:" + hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()


def _ip_key(ip: str) -> str:
    return "ip:" + hashlib.sha256((ip or "local").encode("utf-8")).hexdigest()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthService:
    def __init__(self, settings: Settings, db: Database | None = None) -> None:
        from hashbot.db.schema import init_db

        self.settings = settings
        self.db = db or init_db(settings.db_path)
        self.store = AuthStore(self.db)

    # ------------------------------------------------------------------ login
    def _throttle(self, email: str, ip: str) -> None:
        since = (utc_now() - timedelta(minutes=FAILURE_WINDOW_MINUTES)).isoformat(
            timespec="seconds"
        )
        email_failures = self.store.failure_count(_email_key(email), since_iso=since)
        ip_failures = self.store.failure_count(_ip_key(ip), since_iso=since)
        if email_failures >= MAX_FAILURES or ip_failures >= MAX_FAILURES * 4:
            raise AuthError(
                "Too many failed sign-in attempts. Wait a few minutes and try again."
            )

    def _record_failure(self, email: str, ip: str, *, kind: str) -> None:
        self.store.record_failure(_email_key(email), kind=kind)
        self.store.record_failure(_ip_key(ip), kind=kind)
        self.store.purge_old_failures(
            before_iso=(utc_now() - timedelta(days=2)).isoformat(timespec="seconds")
        )

    def _clear_failures(self, email: str, ip: str) -> None:
        self.store.clear_failures(_email_key(email))
        self.store.clear_failures(_ip_key(ip))

    # ------------------------------------------------------------ admin login
    def admin_configured(self) -> bool:
        return self.settings.admin_configured

    def login_admin(self, *, email: str, password: str, ip: str = "", user_agent: str = "") -> LoginSuccess:
        if not self.admin_configured():
            raise AuthError(
                "Admin login is not configured. Set HASHBOT_ADMIN_EMAIL and "
                "HASHBOT_ADMIN_PASSWORD_HASH in .env, then restart HASHBOT."
            )
        email = (email or "").strip().lower()
        if not email or len(email) > 320 or len(password or "") > 1024:
            raise AuthError("Enter the admin email and password.")

        self._throttle(email, ip)

        configured_email = self.settings.admin_email
        password_ok = verify_admin_password(
            password_hash=self.settings.admin_password_hash,
            plain_password=self.settings.admin_password,
            candidate=password,
        )
        # Always run the password check (even for a wrong email) and always use
        # the same message, so the form cannot be used to discover the email.
        email_ok = bool(configured_email) and secrets.compare_digest(
            email.encode("utf-8"), configured_email.encode("utf-8")
        )
        if not (email_ok and password_ok):
            self._record_failure(email, ip, kind="password")
            self._audit(None, "auth.admin_login_failed", f"Rejected sign-in for {email or '(empty)'}", False)
            raise AuthError("The email or password is incorrect.")

        self._clear_failures(email, ip)

        user = self.store.get_user_by_email(configured_email)
        if user is None:
            user = self.store.create_user(
                email=configured_email,
                display_name="Administrator",
                role=ADMIN,
                auth_provider="admin",
            )
        elif user.role != ADMIN:
            # Only a verified admin login can ever raise a role.
            self.store.set_role(user.id, ADMIN)
            user = self.store.get_user_by_email(configured_email)
            assert user is not None
        if not user.is_active:
            raise AuthError("This admin account is disabled.")

        # First verified admin login claims the pre-multi-user rows so the
        # existing chats, tasks and approvals are not lost.
        self.store.adopt_legacy_rows(user.id)
        self._import_legacy_token(user)

        self.store.touch_login(user.id)
        user = self.store.get_user(user.id) or user
        token = self.start_session(user, ip=ip, user_agent=user_agent)
        self._audit(user.id, "auth.admin_login", "Administrator signed in", True)
        return LoginSuccess(user=user, token=token)

    # ----------------------------------------------------------- google login
    def complete_google_login(
        self, *, result, ip: str = "", user_agent: str = ""  # noqa: ANN001 - OAuthResult
    ) -> LoginSuccess:
        email = (result.account_email or "").strip().lower()
        if not email:
            raise AuthError("Google did not share an email address.")
        if self.settings.admin_email and email == self.settings.admin_email:
            # Explicit rule: the configured admin email can only become ADMIN
            # through the admin password form.
            raise AuthError(
                "This email is the configured administrator. Use the Admin Login tab."
            )

        user = self.store.get_user_by_google_sub(result.google_sub) or self.store.get_user_by_email(
            email
        )
        created = user is None
        if created:
            user = self.store.create_user(
                email=email,
                display_name=result.display_name,
                role=USER,
                auth_provider="google",
                google_sub=result.google_sub,
                avatar_url=result.avatar_url,
            )
        # Defence in depth: a Google login can never inherit or create an ADMIN
        # session, even if an existing row was misconfigured or a concurrent
        # insert returned one.
        if user.role != USER:
            self._audit(None, "auth.google_role_blocked", email, False)
            raise AuthError("This account must use the administrator sign-in form.")
        if not user.is_active:
            raise AuthError("This account has been disabled. Contact the administrator.")
        if not created and result.google_sub and user.google_sub != result.google_sub:
            self.store_link_google_sub(user.id, result.google_sub, result.avatar_url)

        self.store.touch_login(user.id)
        user = self.store.get_user(user.id) or user
        token = self.start_session(user, ip=ip, user_agent=user_agent)
        self._audit(user.id, "auth.google_login", "Signed in with Google", True)
        return LoginSuccess(user=user, token=token)

    def store_link_google_sub(self, user_id: str, sub: str, avatar_url: str = "") -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE users SET google_sub = ?, avatar_url = ?, updated_at = ? WHERE id = ?",
                (sub or None, avatar_url or "", utc_iso(), user_id),
            )

    # ---------------------------------------------------------------- sessions
    def start_session(self, user: User, *, ip: str = "", user_agent: str = "") -> str:
        token = secrets.token_urlsafe(48)
        expires = (utc_now() + timedelta(hours=self.settings.session_hours)).isoformat(
            timespec="seconds"
        )
        self.store.purge_expired_sessions()
        self.store.create_session(
            user_id=user.id,
            token_hash=_hash_token(token),
            expires_at=expires,
            ip_hash=_ip_key(ip)[3:],
            user_agent=user_agent,
        )
        return token

    def user_for_token(self, token: str | None) -> User | None:
        if not token:
            return None
        info = self.store.get_session(_hash_token(token))
        if info is None or info.revoked_at:
            return None
        now = utc_now()
        try:
            if parse_iso(info.expires_at) <= now:
                self.store.revoke_session(info.token_hash)
                return None
        except Exception:  # noqa: BLE001 - malformed timestamps are treated as expired
            self.store.revoke_session(info.token_hash)
            return None

        user = self.store.get_user(info.user_id)
        if user is None or not user.is_active:
            self.store.revoke_session(info.token_hash)
            return None

        try:
            idle = (now - parse_iso(info.last_seen_at)).total_seconds()
        except Exception:  # noqa: BLE001
            idle = SESSION_TOUCH_MINUTES * 60
        if idle >= SESSION_TOUCH_MINUTES * 60:
            self.store.touch_session(info.token_hash)
        return user

    def logout(self, token: str | None) -> None:
        if not token:
            return
        token_hash = _hash_token(token)
        info = self.store.get_session(token_hash)
        self.store.revoke_session(token_hash)
        if info:
            self._audit(info.user_id, "auth.logout", "Signed out", True)

    def revoke_user_sessions(self, user_id: str) -> int:
        return self.store.revoke_user_sessions(user_id)

    # --------------------------------------------------------------- admin ops
    def list_users(self) -> list[User]:
        return self.store.list_users()

    def set_user_status(self, *, actor: User, user_id: str, status: str) -> None:
        self.require_admin(actor)
        if user_id == actor.id:
            raise AuthError("You cannot disable your own admin account.")
        target = self.store.get_user(user_id)
        if target is None:
            raise AuthError("That user no longer exists.")
        if target.role == ADMIN and status != "active":
            raise AuthError("Admin accounts cannot be disabled from this screen.")
        self.store.set_status(user_id, status)
        if status != "active":
            self.store.revoke_user_sessions(user_id)
        self._audit(actor.id, "admin.user_status", f"{target.email} -> {status}", True)

    def revoke_sessions_for(self, *, actor: User, user_id: str) -> int:
        self.require_admin(actor)
        count = self.store.revoke_user_sessions(user_id)
        self._audit(actor.id, "admin.revoke_sessions", f"Revoked {count} session(s)", True)
        return count

    @staticmethod
    def require_admin(user: User) -> None:
        if not user.is_admin:
            raise AuthError("Administrator access required.")

    @staticmethod
    def is_admin(user: User | None) -> bool:
        return bool(user and user.is_admin)

    # ---------------------------------------------------------- google links
    def google_oauth(self):  # noqa: ANN201 - GoogleOAuth
        from hashbot.google.oauth import GoogleOAuth

        return GoogleOAuth(self.settings, self.store)

    def connect_google(self, *, user: User, result) -> None:  # noqa: ANN001 - OAuthResult
        from hashbot.google.oauth import UserGoogleAuth

        if result.purpose != "connect":
            raise AuthError("That Google sign-in was not a connection request.")
        if result.user_id != user.id:
            raise AuthError("That Google connection belongs to a different account.")
        UserGoogleAuth(user.id, self.store, self.settings).store_new(result)
        self._audit(user.id, "google.connected", "Connected a Google account", True)

    def disconnect_google(self, *, user: User) -> None:
        from hashbot.google.oauth import UserGoogleAuth

        UserGoogleAuth(user.id, self.store, self.settings).disconnect()
        self._audit(user.id, "google.disconnected", "Disconnected Google", True)

    # ---------------------------------------------------------------- helpers
    def _import_legacy_token(self, user: User) -> None:
        """Move the old token.json into the admin's encrypted row, once."""
        if self.store.get_google_token_row(user.id) is not None:
            return
        path = self.settings.token_path
        if not path.exists():
            return
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not payload.get("refresh_token") and not payload.get("token"):
            return
        account = str(payload.get("account") or self.settings.my_email_address or "")
        scopes = [str(scope) for scope in (payload.get("scopes") or [])]
        try:
            ciphertext = encrypt_token(
                json.dumps(payload), env_key=self.settings.token_encryption_key
            )
        except TokenCryptoError:
            return
        self.store.save_google_token(
            user.id,
            token_ciphertext=ciphertext,
            scopes=scopes,
            account_email=account,
        )

    def _audit(self, user_id: str | None, tool: str, summary: str, success: bool) -> None:
        """Security events go to the audit log without secrets."""
        try:
            from hashbot.db.repositories import Repositories

            Repositories(self.db, user_id or "").audit.add(
                tool=tool,
                args_summary="",
                result_summary=summary[:500],
                success=success,
            )
        except Exception:  # noqa: BLE001 - auditing must never break sign-in
            pass
