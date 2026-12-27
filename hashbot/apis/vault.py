"""Encrypted-at-rest personal AI provider keys.

Rules enforced here, server-side:

* A key belongs to exactly one ``user_id``; every query filters on it.
* Only Fernet ciphertext is stored. The full key is never returned to a page,
  a log, an audit row, a URL, or another account. The UI only sees a last-four
  hint, the connection status and the last test result message.
* A connection test is a real provider call; tests are logged as
  ``connection_test`` telemetry and never count towards rate limits.
"""

from __future__ import annotations

from dataclasses import dataclass

from hashbot.apis.probe import ProbeResult, probe_provider
from hashbot.apis.providers import PROVIDER_ORDER, PROVIDERS, get_provider
from hashbot.apis.usage import ApiUsageStore
from hashbot.auth.crypto import TokenCryptoError, decrypt_token, encrypt_token
from hashbot.auth.models import User
from hashbot.config.settings import Settings
from hashbot.core.timeutil import utc_iso
from hashbot.db.repositories import Repositories
from hashbot.db.schema import Database

MIN_KEY_LENGTH = 8
MAX_KEY_LENGTH = 512

STATUS_LABELS = {
    "none": "Not configured",
    "untested": "Saved - not tested yet",
    "connected": "Connected",
    "failed": "Connection failed",
}


class ApiKeyError(Exception):
    """A safe, user-showable message about a personal API key."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class CredentialStatus:
    user_id: str
    provider: str
    configured: bool
    hint: str = ""
    status: str = "none"
    last_tested_at: str | None = None
    last_test_ok: bool | None = None
    last_test_message: str = ""
    created_at: str | None = None
    updated_at: str | None = None

    @property
    def label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    @property
    def masked(self) -> str:
        return f"••••{self.hint}" if self.configured and self.hint else ""


def normalize_key(api_key: str) -> str:
    key = (api_key or "").strip()
    if not key:
        raise ApiKeyError("Paste your API key first.")
    if any(character.isspace() for character in key):
        raise ApiKeyError(
            "The key must not contain spaces or line breaks. Paste only the key itself."
        )
    if len(key) < MIN_KEY_LENGTH:
        raise ApiKeyError(
            "That key looks too short. Copy the whole key from the provider's page."
        )
    if len(key) > MAX_KEY_LENGTH:
        raise ApiKeyError("That key looks too long. Paste only the key itself.")
    return key


def _check_provider(provider: str) -> str:
    name = (provider or "").strip().lower()
    if name not in PROVIDERS:
        raise ApiKeyError("That AI provider is not supported by HASHBOT.")
    return name


class ApiKeyService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        usage: ApiUsageStore | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.usage = usage or ApiUsageStore(db)

    # ------------------------------------------------------------------ write
    def save_key(self, user: User, provider: str, api_key: str) -> CredentialStatus:
        name = _check_provider(provider)
        key = normalize_key(api_key)
        try:
            ciphertext = encrypt_token(key, env_key=self.settings.token_encryption_key)
        except TokenCryptoError as exc:
            raise ApiKeyError(
                "The key could not be encrypted. Ask the administrator to check "
                "HASHBOT_TOKEN_ENCRYPTION_KEY, then try again."
            ) from exc
        hint = key[-4:]
        now = utc_iso()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO api_credentials "
                "(user_id, provider, key_ciphertext, key_hint, status, last_tested_at, "
                " last_test_ok, last_test_message, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'untested', NULL, NULL, '', ?, ?) "
                "ON CONFLICT(user_id, provider) DO UPDATE SET "
                " key_ciphertext = excluded.key_ciphertext, key_hint = excluded.key_hint, "
                " status = 'untested', last_tested_at = NULL, last_test_ok = NULL, "
                " last_test_message = '', updated_at = excluded.updated_at",
                (user.id, name, ciphertext, hint, now, now),
            )
        # Never write the hint to the audit log: the cross-account admin views
        # show audit summaries and must not receive any part of another user's key.
        self._audit(user.id, "apikey.saved", f"{name} key saved", True)
        return self.status(user.id, name)

    def remove_key(self, user: User, provider: str) -> bool:
        name = _check_provider(provider)
        with self.db.connect() as conn:
            cursor = conn.execute(
                "DELETE FROM api_credentials WHERE user_id = ? AND provider = ?",
                (user.id, name),
            )
        removed = cursor.rowcount > 0
        if removed:
            self._audit(user.id, "apikey.removed", f"{name} key removed", True)
        return removed

    # ------------------------------------------------------------------- read
    def get_key(self, user_id: str, provider: str) -> str | None:
        """Decrypt this user's own key for ``provider`` (never anyone else's)."""
        name = _check_provider(provider)
        if not user_id:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT key_ciphertext FROM api_credentials WHERE user_id = ? AND provider = ?",
                (user_id, name),
            ).fetchone()
        if row is None:
            return None
        try:
            key = decrypt_token(row["key_ciphertext"], env_key=self.settings.token_encryption_key)
        except TokenCryptoError as exc:
            info = get_provider(name)
            raise ApiKeyError(
                f"Your saved {info.name} key cannot be decrypted (the encryption key may "
                "have changed). Remove it and save the key again."
            ) from exc
        key = (key or "").strip()
        if not key:
            raise ApiKeyError(
                f"Your saved {get_provider(name).name} key is empty. Remove it and save it again."
            )
        return key

    def has_key(self, user_id: str, provider: str) -> bool:
        name = _check_provider(provider)
        if not user_id:
            return False
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM api_credentials WHERE user_id = ? AND provider = ?",
                (user_id, name),
            ).fetchone()
        return row is not None

    def status(self, user_id: str, provider: str) -> CredentialStatus:
        name = _check_provider(provider)
        row = None
        if user_id:
            with self.db.connect() as conn:
                row = conn.execute(
                    "SELECT * FROM api_credentials WHERE user_id = ? AND provider = ?",
                    (user_id, name),
                ).fetchone()
        if row is None:
            return CredentialStatus(user_id=user_id, provider=name, configured=False)
        last_ok = row["last_test_ok"]
        return CredentialStatus(
            user_id=user_id,
            provider=name,
            configured=True,
            hint=row["key_hint"] or "",
            status=row["status"] or "untested",
            last_tested_at=row["last_tested_at"],
            last_test_ok=None if last_ok is None else bool(last_ok),
            last_test_message=row["last_test_message"] or "",
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def statuses(self, user_id: str) -> dict[str, CredentialStatus]:
        return {name: self.status(user_id, name) for name in PROVIDER_ORDER}

    def configured_providers(self, user_id: str) -> list[str]:
        return [name for name in PROVIDER_ORDER if self.has_key(user_id, name)]

    # ------------------------------------------------------------------ tests
    def test_saved_key(self, user: User, provider: str) -> ProbeResult:
        """Send one real request with the user's saved key and record the result."""
        name = _check_provider(provider)
        info = get_provider(name)
        key = self.get_key(user.id, name)
        if key is None:
            raise ApiKeyError(
                f"No saved {info.name} key yet. Paste one and click Save key first."
            )
        result = probe_provider(name, key, self.settings)
        self._record_test(user.id, result, credential_source="personal")
        now = utc_iso()
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE api_credentials SET status = ?, last_tested_at = ?, last_test_ok = ?, "
                "last_test_message = ?, updated_at = ? WHERE user_id = ? AND provider = ?",
                (
                    "connected" if result.ok else "failed",
                    now,
                    1 if result.ok else 0,
                    result.message[:300],
                    now,
                    user.id,
                    name,
                ),
            )
        self._audit(
            user.id,
            "apikey.tested",
            f"{name} connection test {'passed' if result.ok else 'failed'} "
            f"({result.error_type or 'ok'}, {result.latency_ms} ms)",
            result.ok,
        )
        return result

    def test_entered_key(self, user: User, provider: str, api_key: str) -> ProbeResult:
        """Test a key the user just typed, before saving it (nothing is stored)."""
        name = _check_provider(provider)
        key = normalize_key(api_key)
        result = probe_provider(name, key, self.settings)
        self._record_test(user.id, result, credential_source="unsaved")
        return result

    def _record_test(
        self, user_id: str, result: ProbeResult, *, credential_source: str
    ) -> None:
        try:
            self.usage.record(
                user_id=user_id,
                provider=result.provider,
                model=result.model,
                source="connection_test",
                credential_source=credential_source,
                ok=result.ok,
                status="ok" if result.ok else "error",
                latency_ms=result.latency_ms,
                http_status=result.http_status,
                error_type=result.error_type,
                error_message="" if result.ok else result.message,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            )
        except Exception:  # noqa: BLE001 - a test result must still reach the page
            pass

    # ---------------------------------------------------------------- helpers
    def _audit(self, user_id: str, tool: str, summary: str, success: bool) -> None:
        try:
            Repositories(self.db, user_id).audit.add(
                tool=tool,
                args_summary="",
                result_summary=summary[:300],
                success=success,
            )
        except Exception:  # noqa: BLE001 - auditing must never break a key action
            pass


__all__ = [
    "ApiKeyError",
    "ApiKeyService",
    "CredentialStatus",
    "MAX_KEY_LENGTH",
    "MIN_KEY_LENGTH",
    "STATUS_LABELS",
    "normalize_key",
]
