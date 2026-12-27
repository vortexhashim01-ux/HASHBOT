"""Per-user Google OAuth 2.0 (authorization-code flow with PKCE).

Two different flows share one implementation:

* **login** - ``openid email profile`` only. Proves who the person is. It can
  never grant ADMIN; that requires the separately configured admin password.
* **connect** - the Google APIs the person ticks on the Settings page. Tokens
  are stored encrypted in SQLite, keyed by the HASHBOT user id.

The browser is redirected back to the app root with ``?code=...&state=...``.
Streamlit's query parameters are read by the router, the state row is consumed
(one use only), and the tokens never appear in a URL or in the page.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2 import id_token as google_id_token
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from hashbot.auth.crypto import TokenCryptoError, decrypt_token, encrypt_token
from hashbot.auth.store import AuthStore
from hashbot.config.settings import Settings
from hashbot.core.timeutil import utc_now
from hashbot.google.auth import (
    CALENDAR_SCOPES,
    GMAIL_COMPOSE_SCOPE,
    GMAIL_READ_SCOPE,
    SHEETS_SCOPE,
)
from hashbot.tools.errors import NotConfiguredError, ReconnectRequiredError, ToolError

IDENTITY_SCOPES: tuple[str, ...] = ("openid", "email", "profile")
LOGIN_SCOPES: tuple[str, ...] = IDENTITY_SCOPES
CONNECT_SCOPES: dict[str, str] = {
    "sheets": SHEETS_SCOPE,
    "calendar": CALENDAR_SCOPES,
    "gmail": GMAIL_COMPOSE_SCOPE,
    "gmail_read": GMAIL_READ_SCOPE,
}
STATE_TTL_MINUTES = 10


class GoogleOAuthError(ToolError):
    pass


@dataclass(frozen=True)
class OAuthResult:
    credentials: Credentials
    granted_scopes: list[str]
    account_email: str
    google_sub: str
    display_name: str
    avatar_url: str
    purpose: str
    user_id: str | None


def _client_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise NotConfiguredError(
            f"{path.name} not found. Download the OAuth client JSON from Google Cloud "
            "and save it next to the app."
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GoogleOAuthError(f"{path.name} is not valid JSON: {exc}") from exc
    if "web" not in data and "installed" not in data:
        raise GoogleOAuthError(f"{path.name} does not look like an OAuth client file.")
    return data


def _client_id(config: dict[str, Any]) -> str:
    section = config.get("web") or config.get("installed") or {}
    return str(section.get("client_id") or "")


def build_redirect_uri(base_url: str) -> str:
    """The exact URI registered in Google Cloud (root of the app)."""
    base = (base_url or "http://localhost:8501").strip().rstrip("/")
    return base + "/"


class GoogleOAuth:
    def __init__(self, settings: Settings, store: AuthStore) -> None:
        self.settings = settings
        self.store = store

    @property
    def config(self) -> dict[str, Any]:
        return _client_config(self.settings.credentials_path)

    @property
    def client_id(self) -> str:
        return _client_id(self.config)

    def configured(self) -> tuple[bool, str]:
        try:
            config = self.config
        except ToolError as exc:
            return False, exc.message
        if not _client_id(config):
            return False, "credentials.json has no client_id."
        return True, "Google OAuth client is configured."

    # ------------------------------------------------------------- start flow
    def start(
        self,
        *,
        purpose: str,
        scopes: list[str] | tuple[str, ...],
        redirect_uri: str,
        user_id: str | None = None,
    ) -> str:
        if purpose not in {"login", "connect"}:
            raise ValueError("Unknown OAuth purpose")
        config = self.config
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        nonce = secrets.token_urlsafe(16)

        flow = Flow.from_client_config(
            config,
            scopes=list(dict.fromkeys(scopes)),
            redirect_uri=redirect_uri,
            state=state,
            autogenerate_code_verifier=False,
        )
        flow.code_verifier = verifier
        url, _ = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
            state=state,
            nonce=nonce,
        )

        self.store.purge_expired_states()
        self.store.save_state(
            state=state,
            purpose=purpose,
            redirect_uri=redirect_uri,
            code_verifier=verifier,
            nonce=nonce,
            expires_at=(utc_now() + timedelta(minutes=STATE_TTL_MINUTES)).isoformat(
                timespec="seconds"
            ),
            user_id=user_id,
        )
        return url

    def login_url(self, base_url: str) -> str:
        return self.start(
            purpose="login",
            scopes=LOGIN_SCOPES,
            redirect_uri=build_redirect_uri(base_url),
        )

    def connect_url(self, *, user_id: str, base_url: str, scopes: list[str]) -> str:
        return self.start(
            purpose="connect",
            scopes=list(dict.fromkeys([*IDENTITY_SCOPES, *scopes])),
            redirect_uri=build_redirect_uri(base_url),
            user_id=user_id,
        )

    # ------------------------------------------------------------ finish flow
    def complete(self, *, state: str, code: str) -> OAuthResult:
        row = self.store.consume_state(state)
        if row is None:
            raise GoogleOAuthError(
                "This Google sign-in link expired or was already used. Please try again."
            )
        if row["purpose"] == "connect" and not row["user_id"]:
            raise GoogleOAuthError("This connection link is not tied to an account.")

        config = self.config
        flow = Flow.from_client_config(
            config,
            scopes=None,  # scopes come back from Google; checking them is explicit
            redirect_uri=row["redirect_uri"],
            state=state,
            autogenerate_code_verifier=False,
        )
        flow.code_verifier = row["code_verifier"]
        try:
            flow.fetch_token(code=code)
        except Exception as exc:  # noqa: BLE001 - Google returns many error shapes
            raise GoogleOAuthError(
                "Google did not complete the sign-in. Please try again. "
                f"Details: {str(exc)[:200]}"
            ) from exc

        credentials: Credentials = flow.credentials
        token_payload = dict(getattr(flow.oauth2session, "token", {}) or {})
        raw_id_token = token_payload.get("id_token") or getattr(credentials, "id_token", None)
        if not raw_id_token:
            raise GoogleOAuthError(
                "Google did not return an identity token. Remove HASHBOT's access at "
                "myaccount.google.com/permissions and try again."
            )
        try:
            claims = google_id_token.verify_oauth2_token(
                raw_id_token, Request(), audience=self.client_id
            )
        except Exception as exc:  # noqa: BLE001
            raise GoogleOAuthError(f"Google identity could not be verified: {str(exc)[:200]}") from exc
        if row["nonce"] and claims.get("nonce") not in (None, row["nonce"]):
            raise GoogleOAuthError("Google sign-in failed the nonce check. Please try again.")
        if not claims.get("email"):
            raise GoogleOAuthError("Google did not share an email address.")
        if claims.get("email_verified") is False:
            raise GoogleOAuthError("That Google email address is not verified.")

        granted = _granted_scopes(credentials, token_payload)
        identity = _userinfo(credentials)
        return OAuthResult(
            credentials=credentials,
            granted_scopes=granted,
            account_email=str(identity.get("email") or claims.get("email") or ""),
            google_sub=str(claims.get("sub") or identity.get("sub") or ""),
            display_name=str(claims.get("name") or identity.get("name") or ""),
            avatar_url=str(claims.get("picture") or identity.get("picture") or ""),
            purpose=str(row["purpose"]),
            user_id=row["user_id"],
        )


def _granted_scopes(credentials: Credentials, token_payload: dict[str, Any]) -> list[str]:
    scopes = list(credentials.scopes or [])
    raw = token_payload.get("scope")
    if isinstance(raw, str) and raw:
        for scope in raw.split():
            if scope not in scopes:
                scopes.append(scope)
    return scopes


def _userinfo(credentials: Credentials) -> dict[str, Any]:
    try:
        response = AuthorizedSession(credentials).get(
            "https://openidconnect.googleapis.com/v1/userinfo", timeout=15
        )
        if response.ok:
            return dict(response.json())
    except requests.RequestException:
        pass
    return {}


def revoke_credentials(credentials: Credentials) -> None:
    """Best-effort revoke at Google, then the local row is deleted regardless."""
    token = getattr(credentials, "refresh_token", None) or getattr(credentials, "token", None)
    if not token:
        return
    try:
        requests.post(
            "https://oauth2.googleapis.com/revoke",
            params={"token": token},
            headers={"content-type": "application/x-www-form-urlencoded"},
            timeout=10,
        )
    except requests.RequestException:
        pass


class UserGoogleAuth:
    """A user's Google login, backed by the encrypted ``oauth_tokens`` row."""

    def __init__(self, user_id: str, store: AuthStore, settings: Settings) -> None:
        self.user_id = user_id
        self.store = store
        self.settings = settings

    # ------------------------------------------------------------------ state
    @property
    def row(self) -> dict[str, Any] | None:
        return self.store.get_google_token_row(self.user_id)

    def connection(self):  # noqa: ANN201 - GoogleConnection
        return self.store.google_connection(self.user_id)

    @property
    def granted_scopes(self) -> list[str]:
        row = self.row
        return list(row["scopes"]) if row else []

    def has_scope(self, scope: str) -> bool:
        # Fail closed: only scopes actually recorded as granted count. The one
        # legacy admin token imported from token.json carries its scope list.
        return scope in self.granted_scopes

    @property
    def account_email(self) -> str:
        row = self.row
        return str(row["account_email"]) if row else ""

    def is_connected(self) -> bool:
        return self.row is not None

    def missing_scopes(self) -> list[str]:
        return [scope for scope in self.granted_scopes if not scope]

    def has_read_access(self) -> bool:
        return self.has_scope(GMAIL_READ_SCOPE) and self.is_connected()

    def token_status(self) -> tuple[bool, str]:
        row = self.row
        if row is None:
            return False, "No Google account is connected yet."
        try:
            credentials = self._credentials_from_row(row)
        except ToolError as exc:
            return False, exc.message
        if not credentials.valid and not credentials.refresh_token:
            return False, "The saved Google login has no refresh token. Reconnect Google."
        return True, f"Google connected as {row['account_email'] or 'your account'}."

    # ------------------------------------------------------------ credentials
    def _credentials_from_row(self, row: dict[str, Any]) -> Credentials:
        try:
            payload = decrypt_token(
                row["token_json"], env_key=self.settings.token_encryption_key
            )
        except TokenCryptoError as exc:
            raise ReconnectRequiredError(str(exc)) from exc
        info = json.loads(payload)
        scopes = row["scopes"] or info.get("scopes") or []
        return Credentials.from_authorized_user_info(info, scopes=scopes)

    def load_credentials(self) -> Credentials:
        row = self.row
        if row is None:
            raise ReconnectRequiredError(
                "Google is not connected for this account yet. Open Settings and click "
                "'Connect Google'."
            )
        try:
            credentials = self._credentials_from_row(row)
        except ReconnectRequiredError:
            raise
        except (OSError, ValueError) as exc:
            raise ReconnectRequiredError(
                "The saved Google login is unreadable. Disconnect and connect Google again."
            ) from exc

        if credentials.expired and credentials.refresh_token:
            try:
                credentials.refresh(Request())
            except RefreshError as exc:
                raise ReconnectRequiredError(
                    "Google needs you to sign in again (the login expired or was revoked). "
                    "Open Settings, disconnect Google, and connect it again."
                ) from exc
            self.save_credentials(credentials)
        if not credentials.valid:
            raise ReconnectRequiredError(
                "The Google login is no longer valid. Disconnect and reconnect Google."
            )
        return credentials

    def save_credentials(self, credentials: Credentials) -> None:
        scopes = list(credentials.scopes or self.granted_scopes)
        token_json = credentials.to_json()
        ciphertext = encrypt_token(token_json, env_key=self.settings.token_encryption_key)
        self.store.update_google_token_scopes(
            self.user_id, token_ciphertext=ciphertext, scopes=scopes
        )

    def store_new(self, result: OAuthResult) -> None:
        token_json = result.credentials.to_json()
        ciphertext = encrypt_token(token_json, env_key=self.settings.token_encryption_key)
        self.store.save_google_token(
            self.user_id,
            token_ciphertext=ciphertext,
            scopes=list(result.granted_scopes),
            account_email=result.account_email,
        )

    def disconnect(self) -> None:
        row = self.row
        if row is not None:
            try:
                revoke_credentials(self._credentials_from_row(row))
            except Exception:  # noqa: BLE001 - deletion must still happen
                pass
        self.store.delete_google_token(self.user_id)


def authorization_url_for(base_url: str, params: dict[str, str] | None = None) -> str:
    """Small helper for tests and the UI: append query params safely."""
    url = build_redirect_uri(base_url)
    return url + ("?" + urlencode(params) if params else "")


__all__ = [
    "CONNECT_SCOPES",
    "GoogleOAuth",
    "GoogleOAuthError",
    "IDENTITY_SCOPES",
    "LOGIN_SCOPES",
    "OAuthResult",
    "UserGoogleAuth",
    "authorization_url_for",
    "build_redirect_uri",
    "revoke_credentials",
]
