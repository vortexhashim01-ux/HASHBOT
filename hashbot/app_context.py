"""The application context: one object wiring settings, database and services.

The chat must work with only an LLM key (Gemini by default, Claude optional).
Google clients are created
lazily and only when they are actually configured, so a missing or expired
Google login degrades to "those tools are not offered" instead of a crash.
"""

from __future__ import annotations

from typing import Any

from hashbot.config.settings import Settings, get_settings
from hashbot.core.models import ToolResult
from hashbot.db.repositories import Repositories
from hashbot.db.schema import Database, init_db
from hashbot.google.auth import GoogleAuth
from hashbot.google.calendar_api import CalendarClient
from hashbot.google.gmail_api import GmailClient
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
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.db: Database = init_db(self.settings.db_path)
        self.repos = Repositories(self.db)
        self.google_error: str | None = None
        self._auth: GoogleAuth | None = None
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
        if self._auth is None:
            self._auth = GoogleAuth(
                credentials_file=self.settings.credentials_path,
                token_file=self.settings.token_path,
                enable_gmail_read=self.settings.gmail_read_enabled,
            )
        return self._auth

    def _credentials(self):  # noqa: ANN202 - google Credentials, imported lazily
        if self._google_ready:
            return self._auth_credentials
        self._auth_credentials = None
        try:
            self._auth_credentials = self.google_auth().load_credentials()
        except ToolError as exc:
            self.google_error = exc.message
            self._auth_credentials = None
        self._google_ready = True
        return self._auth_credentials

    def sheets(self) -> SheetsClient | None:
        if not self.settings.sheets_configured:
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
        if not self.settings.calendar_configured:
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
        if not self.settings.gmail_configured:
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
        """Inbox reading is switched on *and* the login actually granted it.

        This is deliberately separate from ``gmail()``: sending and drafting work
        with the compose scope alone, so a missing read permission must not
        remove the email tools.
        """
        if not self.settings.gmail_read_enabled:
            return False
        try:
            return self.google_auth().has_read_access()
        except Exception:  # noqa: BLE001 - a broken token just means "not yet"
            return False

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
            "sheets": self.settings.sheets_configured,
            "calendar": self.settings.calendar_configured,
            "gmail": self.settings.gmail_configured,
            "gmail_read": self.gmail_read_available,
            "google_error": self.google_error,
        }


def current_context() -> AppContext:
    return AppContext()


def ok(content: str) -> ToolResult:
    return ToolResult.success(content)
