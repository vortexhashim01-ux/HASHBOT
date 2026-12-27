"""Typed configuration with the precedence Settings page > .env > built-in default.

Secrets (API keys, passwords) are read only from the environment / ``.env``.
They are never written to the SQLite ``settings`` table.
"""

from __future__ import annotations

import os
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from dotenv import dotenv_values
from pydantic_settings import BaseSettings, SettingsConfigDict

from hashbot.core.timeutil import parse_hhmm, resolve_timezone

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"

#: Only these keys may be overridden from the Settings page. Anything secret is
#: deliberately absent, so a key can never leak into the database.
OVERRIDABLE_KEYS: frozenset[str] = frozenset(
    {
        "LLM_PROVIDER",
        "GEMINI_MODEL",
        "ANTHROPIC_MODEL",
        "MAX_OUTPUT_TOKENS",
        "MAX_HISTORY_MESSAGES",
        "MAX_TOOL_ITERATIONS",
        "DAILY_MESSAGE_CAP",
        "LLM_REQUESTS_PER_MINUTE",
        "LLM_DAILY_REQUEST_LIMIT",
        "TIMEZONE",
        "WORK_START",
        "WORK_END",
        "DEFAULT_EVENT_MINUTES",
        "GOOGLE_SHEET_ID",
        "GOOGLE_SHEET_TAB",
        "GOOGLE_CALENDAR_ID",
        "ENABLE_GMAIL_READ",
        "MY_EMAIL_ADDRESS",
        "AUTO_REPLY_MODE",
        "AUTO_REPLY_DAILY_CAP",
        "AUTO_REPLY_INTERVAL_MINUTES",
        "AUTO_REPLY_LOOKBACK_DAYS",
        "DAILY_BRIEFING_ENABLED",
        "DAILY_BRIEFING_TIME",
        "TOOL_TIMEOUT_SECONDS",
        "LLM_TIMEOUT_SECONDS",
    }
)

#: Keys a normal USER may save as personal preferences. Everything else in
#: ``OVERRIDABLE_KEYS`` is application-wide integration or system configuration
#: (sheet/calendar targets, LLM provider/model and limits, scheduler, timeouts)
#: and is reserved for ADMIN.
USER_OVERRIDABLE_KEYS: frozenset[str] = frozenset(
    {
        "TIMEZONE",
        "WORK_START",
        "WORK_END",
        "DEFAULT_EVENT_MINUTES",
        "MY_EMAIL_ADDRESS",
        "ENABLE_GMAIL_READ",
        "AUTO_REPLY_MODE",
        "AUTO_REPLY_DAILY_CAP",
        "AUTO_REPLY_INTERVAL_MINUTES",
        "AUTO_REPLY_LOOKBACK_DAYS",
    }
)

#: Application-wide settings that only an ADMIN may read or save.
ADMIN_ONLY_SETTING_KEYS: frozenset[str] = OVERRIDABLE_KEYS - USER_OVERRIDABLE_KEYS


class EnvSettings(BaseSettings):
    """Environment/.env layer, validated by pydantic."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    max_output_tokens: int = 1500
    max_history_messages: int = 30
    max_tool_iterations: int = 8
    daily_message_cap: int = 200
    # Per-account LLM request limits enforced by HASHBOT (not provider quotas).
    llm_requests_per_minute: int = 20
    llm_daily_request_limit: int = 200

    timezone: str = ""
    work_start: str = "09:00"
    work_end: str = "18:00"
    default_event_minutes: int = 30
    db_path: str = "hashbot.db"

    google_credentials_file: str = "credentials.json"
    google_token_file: str = "token.json"
    google_sheet_id: str = ""
    google_sheet_tab: str = "Tasks"
    google_calendar_id: str = "primary"

    enable_gmail_read: bool = False
    my_email_address: str = ""

    auto_reply_mode: str = "auto"
    auto_reply_interval_minutes: int = 5
    auto_reply_daily_cap: int = 10
    auto_reply_lookback_days: int = 7

    daily_briefing_enabled: bool = True
    daily_briefing_time: str = "08:30"

    hashbot_access_password: str = ""

    # Multi-user authentication. Only read from the environment/.env, never
    # from the SQLite settings table.
    hashbot_admin_email: str = ""
    hashbot_admin_password_hash: str = ""
    hashbot_admin_password: str = ""
    hashbot_public_url: str = ""
    hashbot_token_encryption_key: str = ""
    hashbot_session_hours: int = 12

    tool_timeout_seconds: int = 45
    llm_timeout_seconds: int = 120


def _resolve_path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def _defaults() -> dict[str, str]:
    defaults: dict[str, str] = {}
    for name, field in EnvSettings.model_fields.items():
        default: Any = field.default
        defaults[name.upper()] = "" if default is None else str(default)
    # Truthiness for booleans must look like a .env value.
    for key in ("ENABLE_GMAIL_READ", "DAILY_BRIEFING_ENABLED"):
        defaults[key] = "true" if defaults[key].lower() == "true" else "false"
    return defaults


BUILTIN_DEFAULTS: dict[str, str] = _defaults()


class Settings:
    """Effective configuration plus a record of where each value came from."""

    def __init__(
        self,
        env: EnvSettings,
        overrides: dict[str, str] | None = None,
        env_file_values: dict[str, str | None] | None = None,
    ) -> None:
        self.env = env
        self.overrides = overrides or {}
        self.env_file_values = env_file_values or {}

    # ------------------------------------------------------------------ core
    def value(self, key: str) -> str:
        key = key.upper()
        if key in OVERRIDABLE_KEYS:
            override = (self.overrides.get(key) or "").strip()
            if override:
                return override
        process_value = os.environ.get(key)
        if process_value not in (None, ""):
            return process_value
        file_value = self.env_file_values.get(key)
        if file_value not in (None, ""):
            return str(file_value)
        field_name = key.lower()
        if field_name in EnvSettings.model_fields:
            fallback = getattr(self.env, field_name)
            return "" if fallback is None else str(fallback)
        return BUILTIN_DEFAULTS.get(key, "")

    def source(self, key: str) -> str:
        key = key.upper()
        if key in OVERRIDABLE_KEYS and (self.overrides.get(key) or "").strip():
            return "Settings page"
        if os.environ.get(key) not in (None, ""):
            return ".env"
        if self.env_file_values.get(key) not in (None, ""):
            return ".env"
        return "built-in default"

    def is_filled(self, key: str) -> bool:
        return bool(self.value(key).strip())

    def get_int(self, key: str, *, minimum: int = 0) -> int:
        raw = self.value(key).strip()
        try:
            parsed = int(raw)
        except (TypeError, ValueError):
            parsed = int(BUILTIN_DEFAULTS.get(key, "0") or 0)
        return max(parsed, minimum)

    def get_bool(self, key: str) -> bool:
        return self.value(key).strip().lower() in {"1", "true", "yes", "on"}

    # --------------------------------------------------------------- secrets
    @property
    def gemini_api_key(self) -> str:
        return self.env.gemini_api_key.strip()

    @property
    def anthropic_api_key(self) -> str:
        return self.env.anthropic_api_key.strip()

    @property
    def llm_api_key(self) -> str:
        """The key belonging to the provider that is actually selected."""
        return self.gemini_api_key if self.llm_provider == "gemini" else self.anthropic_api_key

    @property
    def required_llm_key(self) -> str:
        return "GEMINI_API_KEY" if self.llm_provider == "gemini" else "ANTHROPIC_API_KEY"

    @property
    def access_password(self) -> str:
        return self.env.hashbot_access_password.strip()

    # ---------------------------------------------------------- authentication
    @property
    def admin_email(self) -> str:
        return self.env.hashbot_admin_email.strip().lower()

    @property
    def admin_password_hash(self) -> str:
        return self.env.hashbot_admin_password_hash.strip()

    @property
    def admin_password(self) -> str:
        """Optional plaintext convenience value; never stored or displayed."""
        return self.env.hashbot_admin_password

    @property
    def admin_configured(self) -> bool:
        return bool(self.admin_email and (self.admin_password_hash or self.admin_password))

    @property
    def public_url(self) -> str:
        return self.env.hashbot_public_url.strip()

    @property
    def token_encryption_key(self) -> str:
        return self.env.hashbot_token_encryption_key.strip()

    @property
    def session_hours(self) -> int:
        hours = self.env.hashbot_session_hours
        return hours if 1 <= hours <= 24 * 30 else 12

    def with_overrides(self, extra: dict[str, str]) -> "Settings":
        """A copy with this user's preferences layered over the global ones."""
        if not extra:
            return self
        merged = dict(self.overrides)
        merged.update({key: str(value) for key, value in extra.items()})
        return Settings(
            env=self.env,
            overrides=merged,
            env_file_values=self.env_file_values,
        )

    # ------------------------------------------------------------ typed views
    @property
    def llm_provider(self) -> str:
        provider = self.value("LLM_PROVIDER").strip().lower()
        return provider if provider in {"gemini", "anthropic"} else "gemini"

    @property
    def llm_model(self) -> str:
        return self.gemini_model if self.llm_provider == "gemini" else self.anthropic_model

    @property
    def gemini_model(self) -> str:
        return self.value("GEMINI_MODEL").strip() or "gemini-3.5-flash-lite"

    @property
    def anthropic_model(self) -> str:
        return self.value("ANTHROPIC_MODEL").strip() or "claude-sonnet-5-5"

    @property
    def max_output_tokens(self) -> int:
        return self.get_int("MAX_OUTPUT_TOKENS", minimum=64)

    @property
    def max_history_messages(self) -> int:
        return self.get_int("MAX_HISTORY_MESSAGES", minimum=4)

    @property
    def max_tool_iterations(self) -> int:
        return self.get_int("MAX_TOOL_ITERATIONS", minimum=1)

    @property
    def daily_message_cap(self) -> int:
        return self.get_int("DAILY_MESSAGE_CAP", minimum=1)

    @property
    def llm_requests_per_minute(self) -> int:
        return self.get_int("LLM_REQUESTS_PER_MINUTE", minimum=1)

    @property
    def llm_daily_request_limit(self) -> int:
        return self.get_int("LLM_DAILY_REQUEST_LIMIT", minimum=1)

    @property
    def timezone_name(self) -> str:
        return self.value("TIMEZONE").strip()

    @property
    def tz(self) -> ZoneInfo:
        return resolve_timezone(self.timezone_name)

    @property
    def work_start(self) -> str:
        return self.value("WORK_START").strip() or "09:00"

    @property
    def work_end(self) -> str:
        return self.value("WORK_END").strip() or "18:00"

    @property
    def work_start_time(self):  # noqa: ANN201 - datetime.time
        return parse_hhmm(self.work_start, field="WORK_START")

    @property
    def work_end_time(self):  # noqa: ANN201 - datetime.time
        return parse_hhmm(self.work_end, field="WORK_END")

    @property
    def default_event_minutes(self) -> int:
        return self.get_int("DEFAULT_EVENT_MINUTES", minimum=5)

    @property
    def db_path(self) -> Path:
        raw = os.environ.get("DB_PATH") or self.env_file_values.get("DB_PATH") or self.env.db_path
        return _resolve_path(str(raw or "hashbot.db"))

    @property
    def credentials_path(self) -> Path:
        raw = self.value("GOOGLE_CREDENTIALS_FILE") or "credentials.json"
        return _resolve_path(raw)

    @property
    def token_path(self) -> Path:
        raw = self.value("GOOGLE_TOKEN_FILE") or "token.json"
        return _resolve_path(raw)

    @property
    def google_sheet_id(self) -> str:
        return self.value("GOOGLE_SHEET_ID").strip()

    @property
    def google_sheet_tab(self) -> str:
        return self.value("GOOGLE_SHEET_TAB").strip() or "Tasks"

    @property
    def google_calendar_id(self) -> str:
        return self.value("GOOGLE_CALENDAR_ID").strip() or "primary"

    @property
    def gmail_read_enabled(self) -> bool:
        return self.get_bool("ENABLE_GMAIL_READ")

    @property
    def my_email_address(self) -> str:
        return self.value("MY_EMAIL_ADDRESS").strip()

    @property
    def auto_reply_mode(self) -> str:
        """off (never), approve (always ask), auto (send routine, hold risky)."""
        mode = self.value("AUTO_REPLY_MODE").strip().lower()
        return mode if mode in {"off", "approve", "auto"} else "auto"

    @property
    def auto_reply_enabled(self) -> bool:
        """Auto-replies need inbox reading, or there is nothing to reply to."""
        return (
            self.auto_reply_mode != "off"
            and self.gmail_read_enabled
            and self.gmail_configured
        )

    @property
    def auto_reply_daily_cap(self) -> int:
        return self.get_int("AUTO_REPLY_DAILY_CAP", minimum=1)

    @property
    def auto_reply_interval_minutes(self) -> int:
        return self.get_int("AUTO_REPLY_INTERVAL_MINUTES", minimum=1)

    @property
    def auto_reply_lookback_days(self) -> int:
        return self.get_int("AUTO_REPLY_LOOKBACK_DAYS", minimum=1)

    @property
    def daily_briefing_enabled(self) -> bool:
        return self.get_bool("DAILY_BRIEFING_ENABLED")

    @property
    def daily_briefing_time(self) -> str:
        return self.value("DAILY_BRIEFING_TIME").strip() or "08:30"

    @property
    def tool_timeout_seconds(self) -> int:
        return self.get_int("TOOL_TIMEOUT_SECONDS", minimum=5)

    @property
    def llm_timeout_seconds(self) -> int:
        return self.get_int("LLM_TIMEOUT_SECONDS", minimum=10)

    # -------------------------------------------------------------- services
    @property
    def google_configured(self) -> bool:
        """True when both the OAuth client file and a saved token exist."""
        return self.credentials_path.exists() and self.token_path.exists()

    @property
    def sheets_configured(self) -> bool:
        return self.google_configured and bool(self.google_sheet_id)

    @property
    def calendar_configured(self) -> bool:
        return self.google_configured

    @property
    def gmail_configured(self) -> bool:
        return self.google_configured


def _read_overrides(db_path: Path) -> dict[str, str]:
    if not db_path.exists():
        return {}
    try:
        conn = sqlite3.connect(db_path, timeout=3.0)
        try:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    return {str(key): str(value) for key, value in rows if key in OVERRIDABLE_KEYS}


def load_settings() -> Settings:
    env = EnvSettings()
    overrides = _read_overrides(_resolve_path(env.db_path))
    return Settings(env=env, overrides=overrides, env_file_values=dotenv_values(ENV_FILE))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def invalidate_settings() -> None:
    get_settings.cache_clear()
