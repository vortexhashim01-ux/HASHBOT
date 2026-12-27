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

from typing import Any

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
from hashbot.llm.client import LLMClient
from hashbot.llm.gemini_client import GeminiLLMClient
from hashbot.tools.calendar import build_calendar_tools
from hashbot.tools.errors import ToolError
from hashbot.tools.gmail import build_gmail_tools
from hashbot.tools.notes import build_note_tools, get_current_time
from hashbot.tools.registry import ToolRegistry, ToolSpec
from hashbot.tools.reminders import build_reminder_tools
from hashbot.tools.tasks import build_task_tools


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

    # -------------------------------------------------------------------- LLM
    def llm(self) -> LLMClient:
        if self.settings.llm_provider == "gemini":
            return GeminiLLMClient(
                api_key=self.settings.gemini_api_key,
                model=self.settings.gemini_model,
                max_output_tokens=self.settings.max_output_tokens,
                timeout_seconds=float(self.settings.llm_timeout_seconds),
            )
        return AnthropicLLMClient(
            api_key=self.settings.anthropic_api_key,
            model=self.settings.anthropic_model,
            max_output_tokens=self.settings.max_output_tokens,
            timeout_seconds=float(self.settings.llm_timeout_seconds),
        )

    def has_llm_key(self) -> bool:
        return bool(self.settings.llm_api_key)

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
        return {
            "llm": self.has_llm_key(),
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
