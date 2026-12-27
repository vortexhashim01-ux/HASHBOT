"""The application context: one object wiring settings, database and services.

The chat must work with only an LLM key (Gemini by default, Claude optional).
Google clients are created lazily and only when they are actually configured and
the signed-in user has connected the matching Google scopes, so a missing or
expired Google login degrades to "those tools are not offered" instead of a
crash.

Multi-user: pass the verified ``User``. Every repository is then scoped to that
user id, and Google credentials come from that user's encrypted token row.
``user=None`` is the legacy/global context used by the scheduler for rows that
existed before accounts were introduced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from hashbot.apis.guard import GuardedLLMClient, effective_llm_limits
from hashbot.apis.providers import get_provider, other_provider
from hashbot.apis.usage import ApiUsageStore
from hashbot.apis.vault import ApiKeyError, ApiKeyService
from hashbot.auth.models import User
from hashbot.auth.policy import editable_setting_keys
from hashbot.auth.store import AuthStore
from hashbot.config.settings import Settings, get_settings
from hashbot.core.models import ToolResult
from hashbot.db.repositories import Repositories
from hashbot.db.schema import Database, init_db
from hashbot.google.auth import CALENDAR_SCOPES, GMAIL_COMPOSE_SCOPE, SHEETS_SCOPE, GoogleAuth
from hashbot.google.calendar_api import CalendarClient
from hashbot.google.gmail_api import GmailClient
from hashbot.google.oauth import UserGoogleAuth
from hashbot.google.sheets import SheetsClient
from hashbot.llm.anthropic_client import AnthropicLLMClient
from hashbot.llm.client import LLMClient, LLMError
from hashbot.llm.gemini_client import GeminiLLMClient
from hashbot.tools.calendar import build_calendar_tools
from hashbot.tools.errors import ToolError
from hashbot.tools.gmail import build_gmail_tools
from hashbot.tools.notes import build_note_tools, get_current_time
from hashbot.tools.registry import ToolRegistry, ToolSpec
from hashbot.tools.reminders import build_reminder_tools
from hashbot.tools.tasks import build_task_tools


@dataclass(frozen=True)
class ResolvedCredential:
    """The key HASHBOT will actually use for one request (never logged)."""

    provider: str
    model: str
    api_key: str = field(repr=False)
    source: str = "app"  # personal | app
    fallback_note: str = ""


class AppContext:
    def __init__(self, settings: Settings | None = None, user: User | None = None) -> None:
        self.user = user
        self.db: Database = init_db((settings or get_settings()).db_path)
        self.store = AuthStore(self.db)

        base = settings or get_settings()
        if user is not None:
            # Per-user preferences only override the keys this role may edit.
            # API keys, the admin password, the encryption key and the global
            # integration values (sheet, calendar, LLM, scheduler) stay with
            # the environment or the administrator.
            role_keys = editable_setting_keys(user.role)
            prefs = {
                key: value
                for key, value in self.store.get_user_settings(user.id).items()
                if key in role_keys
            }
            base = base.with_overrides(prefs)
        self.settings = base

        self.repos = Repositories(self.db, user_id=user.id if user else None)
        self.google_error: str | None = None
        self._auth: GoogleAuth | None = None
        self.user_auth: UserGoogleAuth | None = (
            UserGoogleAuth(user.id, self.store, self.settings) if user else None
        )
        self._auth_credentials: Any = None
        self._sheets: SheetsClient | None = None
        self._calendar: CalendarClient | None = None
        self._gmail: GmailClient | None = None
        self._google_ready = False
        self.usage = ApiUsageStore(self.db)
        self._api_keys: ApiKeyService | None = None

    # -------------------------------------------------------------------- LLM
    @property
    def api_keys(self) -> ApiKeyService:
        if self._api_keys is None:
            self._api_keys = ApiKeyService(self.db, self.settings, self.usage)
        return self._api_keys

    def _model_for(self, provider: str) -> str:
        return (
            self.settings.gemini_model if provider == "gemini" else self.settings.anthropic_model
        )

    def _env_key_for(self, provider: str) -> str:
        return (
            self.settings.gemini_api_key
            if provider == "gemini"
            else self.settings.anthropic_api_key
        )

    def resolve_llm_credential(self) -> ResolvedCredential | None:
        """Choose the credential for this context, following the role rules.

        * USER  - only that user's own saved keys. The key for the selected
          provider is preferred; otherwise their own key for the other
          supported provider is used (and explained in the UI). Environment
          keys and other accounts' keys are never used.
        * ADMIN - their own personal key first, else the app-level ``.env`` key.
        * user=None (legacy worker context) - the app-level ``.env`` key.
        """
        selected = self.settings.llm_provider
        if self.user is None:
            key = self._env_key_for(selected)
            if not key:
                return None
            return ResolvedCredential(selected, self._model_for(selected), key, "app")

        if self.user.is_admin:
            personal = self.api_keys.get_key(self.user.id, selected)
            if personal:
                return ResolvedCredential(
                    selected, self._model_for(selected), personal, "personal"
                )
            env_key = self._env_key_for(selected)
            if env_key:
                return ResolvedCredential(selected, self._model_for(selected), env_key, "app")
            return None

        personal = self.api_keys.get_key(self.user.id, selected)
        if personal:
            return ResolvedCredential(selected, self._model_for(selected), personal, "personal")
        alternate = other_provider(selected)
        alternate_key = self.api_keys.get_key(self.user.id, alternate)
        if alternate_key:
            selected_name = get_provider(selected).name
            alternate_name = get_provider(alternate).name
            return ResolvedCredential(
                alternate,
                self._model_for(alternate),
                alternate_key,
                "personal",
                fallback_note=(
                    f"HASHBOT is set to {selected_name}, but you have not saved a key for it. "
                    f"Using your own {alternate_name} key instead."
                ),
            )
        return None

    def has_llm_key(self) -> bool:
        try:
            return self.resolve_llm_credential() is not None
        except ApiKeyError:
            return False

    def missing_llm_message(self) -> str:
        selected = self.settings.llm_provider
        info = get_provider(selected)
        try:
            resolved = self.resolve_llm_credential()
        except ApiKeyError as exc:
            return exc.message
        if resolved is not None:
            return ""
        if self.user is not None and not self.user.is_admin:
            return (
                f"You have not saved your own {info.name} API key yet. Open My API Configuration, "
                f"paste your {info.short_name} key and click Save key, then Test Connection. "
                f"Get a key here: {info.console_url}. HASHBOT never uses another account's key."
            )
        if self.user is not None and self.user.is_admin:
            return (
                f"No AI API key is available for your admin account. Save your own {info.name} "
                f"key on My API Configuration, or set {info.key_env} in .env as the app-level "
                f"key ({info.console_url})."
            )
        return (
            f"No {info.name} API key configured. Set {info.key_env} in .env ({info.console_url})."
        )

    def credential_info(self) -> dict[str, Any]:
        selected = self.settings.llm_provider
        limits = effective_llm_limits(self.db, self.settings)
        info: dict[str, Any] = {
            "selected_provider": selected,
            "selected_provider_name": get_provider(selected).name,
            "configured": False,
            "provider": selected,
            "provider_name": get_provider(selected).name,
            "model": self._model_for(selected),
            "source": "none",
            "key_source_label": "No key",
            "fallback_note": "",
            "error": "",
            "limits": limits,
        }
        try:
            resolved = self.resolve_llm_credential()
        except ApiKeyError as exc:
            info["error"] = exc.message
            return info
        if resolved is None:
            return info
        if resolved.source == "personal":
            label = "Your own key"
        elif self.user is not None and self.user.is_admin:
            label = "App-level .env key (fallback)"
        else:
            label = "App-level .env key"
        info.update(
            {
                "configured": True,
                "provider": resolved.provider,
                "provider_name": get_provider(resolved.provider).name,
                "model": resolved.model,
                "source": resolved.source,
                "key_source_label": label,
                "fallback_note": resolved.fallback_note,
            }
        )
        return info

    def llm(self, *, source: str = "chat") -> LLMClient:
        """Build the guarded LLM client for this account.

        ``source`` labels the telemetry row (``chat``, ``reply`` ...). Limits
        and usage recording live in ``GuardedLLMClient``.
        """
        try:
            resolved = self.resolve_llm_credential()
        except ApiKeyError as exc:
            raise LLMError(exc.message) from exc
        if resolved is None:
            raise LLMError(self.missing_llm_message())
        if resolved.provider == "gemini":
            inner: LLMClient = GeminiLLMClient(
                api_key=resolved.api_key,
                model=resolved.model,
                max_output_tokens=self.settings.max_output_tokens,
                timeout_seconds=float(self.settings.llm_timeout_seconds),
            )
        else:
            inner = AnthropicLLMClient(
                api_key=resolved.api_key,
                model=resolved.model,
                max_output_tokens=self.settings.max_output_tokens,
                timeout_seconds=float(self.settings.llm_timeout_seconds),
            )
        return GuardedLLMClient(
            inner,
            provider=resolved.provider,
            model=resolved.model,
            settings=self.settings,
            db=self.db,
            usage=self.usage,
            user_id=self.user.id if self.user else "",
            credential_source=resolved.source,
            source=source,
        )

    # ----------------------------------------------------------------- Google
    def google_auth(self) -> GoogleAuth:
        """Legacy file-based auth, kept for the doctor and one-time import."""
        if self._auth is None:
            self._auth = GoogleAuth(
                credentials_file=self.settings.credentials_path,
                token_file=self.settings.token_path,
                enable_gmail_read=self.settings.gmail_read_enabled,
            )
        return self._auth

    @property
    def google_connected(self) -> bool:
        return bool(self.user_auth and self.user_auth.is_connected())

    def google_connection(self):  # noqa: ANN201 - GoogleConnection
        if self.store is None or self.user is None:
            from hashbot.auth.models import GoogleConnection

            return GoogleConnection(connected=False)
        return self.store.google_connection(self.user.id)

    def has_google_scope(self, scope: str) -> bool:
        """True only when this user actually granted that scope.

        An imported legacy token carries the scopes recorded in ``token.json``;
        if it has none, the matching tools stay off until the user reconnects.
        """
        if not self.user_auth:
            return False
        return self.user_auth.has_scope(scope)

    def _credentials(self):  # noqa: ANN202 - google Credentials, imported lazily
        if self._google_ready:
            return self._auth_credentials
        self._auth_credentials = None
        if self.user_auth is None:
            self.google_error = (
                "Sign in with your own account to use Google services."
            )
        else:
            try:
                self._auth_credentials = self.user_auth.load_credentials()
            except ToolError as exc:
                self.google_error = exc.message
                self._auth_credentials = None
        self._google_ready = True
        return self._auth_credentials

    @property
    def sheets_configured(self) -> bool:
        return (
            self.google_connected
            and bool(self.settings.google_sheet_id)
            and self.has_google_scope(SHEETS_SCOPE)
        )

    @property
    def calendar_configured(self) -> bool:
        return self.google_connected and self.has_google_scope(CALENDAR_SCOPES)

    @property
    def gmail_configured(self) -> bool:
        return self.google_connected and self.has_google_scope(GMAIL_COMPOSE_SCOPE)

    def sheets(self) -> SheetsClient | None:
        if not self.sheets_configured:
            return None
        if self._sheets is not None:
            return self._sheets
        credentials = self._credentials()
        if credentials is None:
            return None
        try:
            self._sheets = SheetsClient(
                credentials,
                sheet_id=self.settings.google_sheet_id,
                tab=self.settings.google_sheet_tab,
            )
        except ToolError as exc:
            self.google_error = exc.message
            return None
        return self._sheets

    def calendar(self) -> CalendarClient | None:
        if not self.calendar_configured:
            return None
        if self._calendar is not None:
            return self._calendar
        credentials = self._credentials()
        if credentials is None:
            return None
        try:
            self._calendar = CalendarClient(
                credentials,
                calendar_id=self.settings.google_calendar_id,
                timezone_name=str(self.settings.tz),
            )
        except ToolError as exc:
            self.google_error = exc.message
            return None
        return self._calendar

    def gmail(self) -> GmailClient | None:
        if not self.gmail_configured:
            return None
        if self._gmail is not None:
            return self._gmail
        credentials = self._credentials()
        if credentials is None:
            return None
        try:
            self._gmail = GmailClient(credentials)
        except ToolError as exc:
            self.google_error = exc.message
            return None
        return self._gmail

    @property
    def gmail_read_available(self) -> bool:
        """Inbox reading is switched on *and* this user actually granted it."""
        if not self.settings.gmail_read_enabled:
            return False
        if self.user_auth is None:
            return False
        return self.user_auth.has_read_access()

    @property
    def auto_reply_enabled(self) -> bool:
        return (
            self.settings.auto_reply_mode != "off"
            and self.settings.gmail_read_enabled
            and self.gmail_configured
            and self.gmail_read_available
        )

    # ------------------------------------------------------------------ tools
    def build_registry(self) -> ToolRegistry:
        registry = ToolRegistry()
        registry.register(
            ToolSpec(
                name="get_current_time",
                description="The current date, time, weekday and timezone.",
                input_schema={"type": "object", "properties": {}},
                func=lambda arguments: get_current_time(self.settings),
                risk="READ",
                service="local",
                read_only=True,
            )
        )
        registry.register_all(build_note_tools(self.repos))
        registry.register_all(build_reminder_tools(self.repos, self.settings))

        sheets = self.sheets()
        if sheets is not None:
            registry.register_all(build_task_tools(sheets, self.settings))

        calendar = self.calendar()
        if calendar is not None:
            registry.register_all(build_calendar_tools(calendar, sheets, self.settings))

        gmail = self.gmail()
        if gmail is not None:
            registry.register_all(
                build_gmail_tools(gmail, self.repos, read_enabled=self.gmail_read_available)
            )
        return registry

    # ---------------------------------------------------------------- services
    def service_state(self) -> dict[str, Any]:
        credential = self.credential_info()
        return {
            "llm": credential["configured"],
            "llm_provider": credential["provider"],
            "llm_model": credential["model"],
            "llm_key_source": credential["source"],
            "llm_error": credential["error"],
            "sheets": self.sheets_configured,
            "calendar": self.calendar_configured,
            "gmail": self.gmail_configured,
            "gmail_read": self.gmail_read_available,
            "google_error": self.google_error,
        }


def current_context() -> AppContext:
    return AppContext()


def ok(content: str) -> ToolResult:
    return ToolResult.success(content)
