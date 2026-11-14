"""Configuration precedence: Settings page > .env > built-in default."""

from __future__ import annotations

from hashbot.config.api_registry import BY_KEY
from hashbot.config.settings import (
    BUILTIN_DEFAULTS,
    OVERRIDABLE_KEYS,
    EnvSettings,
    Settings,
)


def _settings(env: EnvSettings, overrides=None, env_file_values=None) -> Settings:
    return Settings(env=env, overrides=overrides or {}, env_file_values=env_file_values or {})


def test_builtin_default_is_used_when_nothing_else_is_set(monkeypatch) -> None:
    monkeypatch.delenv("WORK_START", raising=False)
    settings = _settings(EnvSettings(_env_file=None))
    assert settings.value("WORK_START") == "09:00"
    assert settings.source("WORK_START") == "built-in default"
    assert BUILTIN_DEFAULTS["WORK_START"] == "09:00"


def test_env_file_value_wins_over_the_default(monkeypatch) -> None:
    monkeypatch.delenv("WORK_START", raising=False)
    settings = _settings(
        EnvSettings(_env_file=None, work_start="10:00"),
        env_file_values={"WORK_START": "10:00"},
    )
    assert settings.value("WORK_START") == "10:00"
    assert settings.source("WORK_START") == ".env"


def test_settings_page_wins_over_env_file(monkeypatch) -> None:
    monkeypatch.delenv("WORK_START", raising=False)
    settings = _settings(
        EnvSettings(_env_file=None, work_start="10:00"),
        overrides={"WORK_START": "11:00"},
        env_file_values={"WORK_START": "10:00"},
    )
    assert settings.value("WORK_START") == "11:00"
    assert settings.source("WORK_START") == "Settings page"


def test_secrets_can_never_be_overridden_from_the_database(monkeypatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = _settings(
        EnvSettings(
            _env_file=None, anthropic_api_key="from-env", gemini_api_key="gemini-env"
        ),
        overrides={
            "ANTHROPIC_API_KEY": "from-database",
            "GEMINI_API_KEY": "from-database",
            "HASHBOT_ACCESS_PASSWORD": "x",
        },
    )
    assert "ANTHROPIC_API_KEY" not in OVERRIDABLE_KEYS
    assert "GEMINI_API_KEY" not in OVERRIDABLE_KEYS
    assert "HASHBOT_ACCESS_PASSWORD" not in OVERRIDABLE_KEYS
    assert settings.anthropic_api_key == "from-env"
    assert settings.gemini_api_key == "gemini-env"
    assert settings.value("ANTHROPIC_API_KEY") == "from-env"


def test_provider_selects_the_active_key_and_model(monkeypatch) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    gemini = _settings(
        EnvSettings(_env_file=None, llm_provider="gemini", gemini_api_key="g-key")
    )
    assert gemini.llm_provider == "gemini"
    assert gemini.llm_api_key == "g-key"
    assert gemini.llm_model == "gemini-3.5-flash-lite"
    assert gemini.required_llm_key == "GEMINI_API_KEY"

    anthropic = _settings(
        EnvSettings(_env_file=None, llm_provider="anthropic", anthropic_api_key="a-key")
    )
    assert anthropic.llm_provider == "anthropic"
    assert anthropic.llm_api_key == "a-key"
    assert anthropic.llm_model == "claude-sonnet-5-5"
    assert anthropic.required_llm_key == "ANTHROPIC_API_KEY"


def test_unknown_provider_falls_back_to_gemini(monkeypatch) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    settings = _settings(EnvSettings(_env_file=None), overrides={"LLM_PROVIDER": "banana"})
    assert settings.llm_provider == "gemini"


def test_overrides_stored_in_sqlite_are_loaded(repos, settings_factory) -> None:
    repos.settings.set_many({"WORK_START": "11:30", "DAILY_MESSAGE_CAP": "5"})
    stored = repos.settings.all()
    settings = Settings(
        env=EnvSettings(_env_file=None, work_start="09:00", daily_message_cap=200),
        overrides=stored,
        env_file_values={},
    )
    assert settings.value("WORK_START") == "11:30"
    assert settings.source("WORK_START") == "Settings page"
    assert settings.daily_message_cap == 5


def test_garbage_override_falls_back_to_a_safe_integer(monkeypatch) -> None:
    monkeypatch.delenv("MAX_HISTORY_MESSAGES", raising=False)
    settings = _settings(
        EnvSettings(_env_file=None), overrides={"MAX_HISTORY_MESSAGES": "not a number"}
    )
    assert settings.max_history_messages == 30


def test_boolean_parsing(monkeypatch) -> None:
    monkeypatch.delenv("ENABLE_GMAIL_READ", raising=False)
    for raw, expected in [("true", True), ("1", True), ("yes", True), ("false", False), ("0", False)]:
        settings = _settings(
            EnvSettings(_env_file=None), overrides={"ENABLE_GMAIL_READ": raw}
        )
        assert settings.gmail_read_enabled is expected


def test_services_are_off_without_google_files(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    settings = _settings(
        EnvSettings(
            _env_file=None,
            google_sheet_id="",
            google_credentials_file=str(tmp_path / "missing-credentials.json"),
            google_token_file=str(tmp_path / "missing-token.json"),
        )
    )
    assert settings.google_configured is False
    assert settings.sheets_configured is False
    assert settings.calendar_configured is False
    assert settings.gmail_configured is False


def test_registry_validators() -> None:
    assert BY_KEY["TIMEZONE"].validator("") is None
    assert BY_KEY["TIMEZONE"].validator("Asia/Kolkata") is None
    assert BY_KEY["TIMEZONE"].validator("Nowhere/Special") is not None
    assert BY_KEY["WORK_START"].validator("09:00") is None
    assert BY_KEY["WORK_START"].validator("9am") is not None
    assert BY_KEY["MY_EMAIL_ADDRESS"].validator("nope") is not None
    assert BY_KEY["MY_EMAIL_ADDRESS"].validator("me@example.com") is None
    assert BY_KEY["LLM_PROVIDER"].validator("gemini") is None
    assert BY_KEY["LLM_PROVIDER"].validator("anthropic") is None
    assert BY_KEY["LLM_PROVIDER"].validator("banana") is not None
