"""Personal API keys, guarded LLM telemetry, credential resolution and admin monitoring."""

from __future__ import annotations

import json
import sqlite3
from types import SimpleNamespace

import pytest

from hashbot.apis import probe as probe_module
from hashbot.apis import vault as vault_module
from hashbot.apis.guard import GuardedLLMClient, classify_message, effective_llm_limits
from hashbot.apis.monitoring import PROVIDER_METRIC_UNAVAILABLE, AdminApi
from hashbot.apis.probe import ProbeResult, probe_provider
from hashbot.apis.providers import PROVIDER_ORDER, PROVIDERS, get_provider
from hashbot.apis.usage import ApiUsageStore, redact_secrets
from hashbot.apis.vault import (
    MAX_KEY_LENGTH,
    ApiKeyError,
    ApiKeyService,
    normalize_key,
)
from hashbot.app_context import AppContext, ResolvedCredential
from hashbot.auth.models import ADMIN, USER
from hashbot.auth.passwords import hash_password
from hashbot.auth.service import AuthService
from hashbot.core.models import LLMResult
from hashbot.db.repositories import Repositories
from hashbot.db.schema import init_db
from hashbot.llm.client import LLMError, StreamComplete, TextDelta

ADMIN_EMAIL = "owner@example.com"
ADMIN_PASSWORD = "correct horse battery staple"
USER_PASSWORD = "a very long user password"
GEMINI_KEY = "AIzaTESTKEYAAAAAWXYZ"
CLAUDE_KEY = "sk-ant-TESTKEYBBQWER"


# ----------------------------------------------------------------- helpers
def make_user(settings, email: str = "member@example.com", password: str = USER_PASSWORD):
    return AuthService(settings).register_user(email=email, password=password, ip="10.0.0.1").user


def make_admin(settings):
    return AuthService(settings).login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, ip="10.0.0.1").user


def admin_settings(settings_factory, **extra):
    return settings_factory(
        hashbot_admin_email=ADMIN_EMAIL,
        hashbot_admin_password_hash=hash_password(ADMIN_PASSWORD),
        **extra,
    )


def rows(db_path: str, query: str, params: tuple = ()) -> list[sqlite3.Row]:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        return connection.execute(query, params).fetchall()
    finally:
        connection.close()


class FakeLLM:
    """Minimal LLMClient that records calls and returns scripted events."""

    def __init__(self, events=None, error: Exception | None = None) -> None:
        self.model = "fake-model"
        self.events = events
        self.error = error
        self.calls: list[dict] = []

    def stream(self, *, system, messages, tools=None):
        self.calls.append({"system": system, "messages": messages, "tools": tools})
        if self.error is not None:
            raise self.error
        for event in self.events or []:
            yield event


def ok_events(input_tokens: int = 12, output_tokens: int = 7):
    return [
        TextDelta("hel"),
        TextDelta("lo"),
        StreamComplete(
            LLMResult(
                text="hello",
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        ),
    ]


# ----------------------------------------------------------------- catalog
def test_only_real_providers_are_listed_with_official_links() -> None:
    assert PROVIDER_ORDER == ("gemini", "anthropic")
    assert set(PROVIDERS) == {"gemini", "anthropic"}
    gemini = get_provider("gemini")
    claude = get_provider("anthropic")
    assert gemini.console_url == "https://aistudio.google.com/app/apikey"
    assert claude.console_url == "https://platform.claude.com/keys/api-keys"
    for info in (gemini, claude):
        assert info.console_url.startswith("https://")
        assert info.docs_url.startswith("https://")
        assert len(info.guide_steps) >= 8
        assert info.logo_svg.startswith("<svg") and "<script" not in info.logo_svg.lower()
        assert info.key_env.endswith("_API_KEY")
    with pytest.raises(KeyError):
        get_provider("openai")
    with pytest.raises(KeyError):
        get_provider("admin")


# ------------------------------------------------------------------ vault
def test_normalize_key_rejects_empty_whitespace_and_bad_lengths() -> None:
    assert normalize_key("  abcdefgh1234  ") == "abcdefgh1234"
    with pytest.raises(ApiKeyError, match="Paste your API key"):
        normalize_key("   ")
    with pytest.raises(ApiKeyError, match="must not contain spaces"):
        normalize_key("abc def ghi jkl")
    with pytest.raises(ApiKeyError, match="must not contain spaces"):
        normalize_key("abcdefghijkl\nmnop")
    with pytest.raises(ApiKeyError, match="too short"):
        normalize_key("short")
    with pytest.raises(ApiKeyError, match="too long"):
        normalize_key("x" * (MAX_KEY_LENGTH + 1))


def test_saved_key_is_encrypted_at_rest_and_never_stored_in_plaintext(settings_factory) -> None:
    settings = settings_factory()
    user = make_user(settings)
    db = init_db(settings.db_path)
    service = ApiKeyService(db, settings)

    status = service.save_key(user, "gemini", GEMINI_KEY)

    assert status.configured is True
    assert status.status == "untested"
    assert status.hint == "WXYZ"
    assert GEMINI_KEY not in status.masked
    assert status.masked == "••••WXYZ"
    raw = rows(
        settings.db_path,
        "SELECT * FROM api_credentials WHERE user_id = ?",
        (user.id,),
    )
    assert len(raw) == 1
    stored = raw[0]
    assert stored["provider"] == "gemini"
    assert stored["key_ciphertext"] != GEMINI_KEY
    assert GEMINI_KEY not in stored["key_ciphertext"]
    assert stored["key_hint"] == "WXYZ"
    assert not stored["key_ciphertext"].startswith("AIza")
    # It is real Fernet ciphertext and decrypts for the owner only.
    assert service.get_key(user.id, "gemini") == GEMINI_KEY
    # Audit log has no full key and no hint either (the admin views read it).
    audit = Repositories(db).audit.recent(limit=20, all_users=True)
    assert any(entry.tool == "apikey.saved" for entry in audit)
    assert not any(GEMINI_KEY in entry.result_summary for entry in audit)
    assert not any("WXYZ" in entry.result_summary for entry in audit)


def test_keys_are_isolated_per_user_and_provider(settings_factory) -> None:
    settings = settings_factory()
    alice = make_user(settings, "alice@example.com")
    bob = make_user(settings, "bob@example.com")
    db = init_db(settings.db_path)
    service = ApiKeyService(db, settings)

    service.save_key(alice, "gemini", GEMINI_KEY)
    service.save_key(alice, "anthropic", CLAUDE_KEY)

    assert service.get_key(alice.id, "gemini") == GEMINI_KEY
    assert service.get_key(alice.id, "anthropic") == CLAUDE_KEY
    # Bob sees nothing of Alice's keys and cannot decrypt them.
    assert service.get_key(bob.id, "gemini") is None
    assert service.get_key(bob.id, "anthropic") is None
    assert service.has_key(bob.id, "gemini") is False
    assert service.status(bob.id, "gemini").configured is False
    assert service.configured_providers(bob.id) == []
    assert service.configured_providers(alice.id) == ["gemini", "anthropic"]

    # Bob's own key with the same provider does not overwrite or read Alice's.
    service.save_key(bob, "gemini", "AIzaBOBKEYBBBBBBBB3333")
    assert service.get_key(alice.id, "gemini") == GEMINI_KEY
    assert service.get_key(bob.id, "gemini") == "AIzaBOBKEYBBBBBBBB3333"
    assert service.status(alice.id, "gemini").hint == "WXYZ"
    assert service.status(bob.id, "gemini").hint == "3333"

    # Removing Bob's key leaves Alice's untouched.
    assert service.remove_key(bob, "gemini") is True
    assert service.remove_key(bob, "gemini") is False
    assert service.has_key(bob.id, "gemini") is False
    assert service.get_key(alice.id, "gemini") == GEMINI_KEY


def test_key_encryption_uses_a_fresh_iv_and_rejects_a_foreign_key(settings_factory) -> None:
    settings = settings_factory()
    # Build a second valid Fernet key without touching the real key file.
    from cryptography.fernet import Fernet

    other_settings = settings_factory(
        hashbot_token_encryption_key=Fernet.generate_key().decode("ascii")
    )
    user = make_user(settings)
    db = init_db(settings.db_path)
    service = ApiKeyService(db, settings)

    service.save_key(user, "gemini", GEMINI_KEY)
    first = rows(settings.db_path, "SELECT key_ciphertext FROM api_credentials")[0][0]
    service.save_key(user, "gemini", GEMINI_KEY)
    second = rows(settings.db_path, "SELECT key_ciphertext FROM api_credentials")[0][0]
    assert first != second  # Fernet embeds a random IV/timestamp
    assert service.status(user.id, "gemini").status == "untested"

    # A different encryption key cannot decrypt it and yields a safe message.
    foreign = ApiKeyService(db, other_settings)
    with pytest.raises(ApiKeyError, match="cannot be decrypted"):
        foreign.get_key(user.id, "gemini")
    assert foreign.has_key(user.id, "gemini") is True
    assert foreign.status(user.id, "gemini").configured is True


def test_invalid_encryption_key_gives_a_clear_error_not_a_traceback(settings_factory) -> None:
    settings = settings_factory(hashbot_token_encryption_key="not-a-valid-fernet-key")
    user = make_user(settings)
    db = init_db(settings.db_path)
    service = ApiKeyService(db, settings)

    with pytest.raises(ApiKeyError, match="could not be encrypted"):
        service.save_key(user, "gemini", GEMINI_KEY)
    assert rows(settings.db_path, "SELECT * FROM api_credentials") == []


def test_saved_key_connection_test_updates_status_and_records_telemetry(
    settings_factory, monkeypatch
) -> None:
    settings = settings_factory()
    user = make_user(settings)
    db = init_db(settings.db_path)
    service = ApiKeyService(db, settings)
    service.save_key(user, "gemini", GEMINI_KEY)
    calls: list[tuple[str, str]] = []

    def fake_probe(provider, api_key, passed_settings):
        calls.append((provider, api_key))
        assert passed_settings is settings
        return ProbeResult(
            provider=provider,
            model=settings.gemini_model,
            ok=True,
            message=f"Connected. Gemini ({settings.gemini_model}) answered successfully.",
            latency_ms=42,
            input_tokens=3,
            output_tokens=1,
        )

    monkeypatch.setattr(vault_module, "probe_provider", fake_probe)
    result = service.test_saved_key(user, "gemini")

    assert result.ok is True
    assert calls == [("gemini", GEMINI_KEY)]
    status = service.status(user.id, "gemini")
    assert status.status == "connected"
    assert status.last_test_ok is True
    assert "Connected" in status.last_test_message
    assert status.last_tested_at is not None
    assert GEMINI_KEY not in status.last_test_message

    usage = ApiUsageStore(db).recent(limit=10, user_id=user.id)
    assert len(usage) == 1
    assert usage[0].source == "connection_test"
    assert usage[0].credential_source == "personal"
    assert usage[0].status == "ok"
    assert usage[0].input_tokens == 3
    # Connection tests never count towards per-account limits.
    assert ApiUsageStore(db).count_minute(user_id=user.id) == 0


def test_failed_saved_key_test_is_reported_honestly(settings_factory, monkeypatch) -> None:
    settings = settings_factory()
    user = make_user(settings)
    db = init_db(settings.db_path)
    service = ApiKeyService(db, settings)
    service.save_key(user, "anthropic", CLAUDE_KEY)

    monkeypatch.setattr(
        vault_module,
        "probe_provider",
        lambda provider, key, passed: ProbeResult(
            provider=provider,
            model=settings.anthropic_model,
            ok=False,
            message="Anthropic rejected this API key. Check that you pasted the whole key.",
            error_type="auth",
            http_status=401,
            latency_ms=15,
        ),
    )
    result = service.test_saved_key(user, "anthropic")
    assert result.ok is False
    status = service.status(user.id, "anthropic")
    assert status.status == "failed"
    assert status.last_test_ok is False
    assert "rejected" in status.last_test_message
    assert CLAUDE_KEY not in status.last_test_message
    usage = ApiUsageStore(db).recent(limit=10, user_id=user.id)
    assert usage[0].source == "connection_test"
    assert usage[0].status == "error"
    assert usage[0].error_type == "auth"
    assert CLAUDE_KEY not in usage[0].error_message


def test_testing_an_entered_key_never_saves_it(settings_factory, monkeypatch) -> None:
    settings = settings_factory()
    user = make_user(settings)
    db = init_db(settings.db_path)
    service = ApiKeyService(db, settings)
    seen: list[str] = []

    def fake_probe(provider, api_key, passed_settings):
        seen.append(api_key)
        return ProbeResult(
            provider=provider, model="gemini-x", ok=True, message="Connected.", latency_ms=5
        )

    monkeypatch.setattr(vault_module, "probe_provider", fake_probe)
    result = service.test_entered_key(user, "gemini", GEMINI_KEY)

    assert result.ok is True
    assert seen == [GEMINI_KEY]
    assert rows(settings.db_path, "SELECT * FROM api_credentials") == []
    assert service.status(user.id, "gemini").configured is False
    usage = ApiUsageStore(db).recent(limit=5, user_id=user.id)
    assert usage[0].source == "connection_test"
    assert usage[0].credential_source == "unsaved"
    # A malformed typed key is rejected before any network call.
    with pytest.raises(ApiKeyError):
        service.test_entered_key(user, "gemini", "bad key with spaces")
    assert len(seen) == 1


def test_testing_a_missing_saved_key_refuses_without_calling_the_provider(
    settings_factory, monkeypatch
) -> None:
    settings = settings_factory()
    user = make_user(settings)
    db = init_db(settings.db_path)
    service = ApiKeyService(db, settings)
    monkeypatch.setattr(
        vault_module, "probe_provider", lambda *args, **kwargs: pytest.fail("must not call")
    )
    with pytest.raises(ApiKeyError, match="No saved Google Gemini key"):
        service.test_saved_key(user, "gemini")


# ---------------------------------------------------------------- probe
class _FakeAuthError(Exception):
    status_code = 401


class _FakePermissionError(Exception):
    status_code = 403


class _FakeNotFoundError(Exception):
    status_code = 404


class _FakeRateLimitError(Exception):
    status_code = 429


class _FakeBadRequestError(Exception):
    status_code = 400


class _FakeInternalError(Exception):
    status_code = 503


class _FakeTimeoutError(Exception):
    pass


class _FakeNetworkError(Exception):
    pass


class _GeminiHttpError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def test_probe_success_reports_real_latency_and_tokens(settings_factory, monkeypatch) -> None:
    settings = settings_factory()
    monkeypatch.setattr(
        probe_module, "_call_gemini", lambda key, model, timeout: ("OK", 4, 1)
    )
    result = probe_provider("gemini", GEMINI_KEY, settings)
    assert result.ok is True
    assert result.provider == "gemini"
    assert result.model == settings.gemini_model
    assert result.input_tokens == 4 and result.output_tokens == 1
    assert "answered successfully" in result.message
    assert GEMINI_KEY not in result.message

    monkeypatch.setattr(
        probe_module, "_call_anthropic", lambda key, model, timeout: ("OK", 5, 2)
    )
    claude = probe_provider("anthropic", CLAUDE_KEY, settings)
    assert claude.ok is True
    assert claude.provider == "anthropic"
    assert claude.model == settings.anthropic_model
    assert claude.input_tokens == 5 and claude.output_tokens == 2


@pytest.mark.parametrize(
    ("exception", "error_type", "http_status", "fragment"),
    [
        (_GeminiHttpError(400, "API_KEY_INVALID: key AIzaSECRETVALUE123 was rejected"), "auth", 403, "rejected this API key"),
        (_GeminiHttpError(401, "bad key AIzaSECRETVALUE123"), "auth", 401, "rejected this API key"),
        (_GeminiHttpError(403, "bad key AIzaSECRETVALUE123"), "auth", 403, "rejected this API key"),
        (_GeminiHttpError(404, "model missing"), "model_not_found", 404, "was not found"),
        (_GeminiHttpError(429, "quota for AIzaSECRETVALUE123"), "provider_quota", 429, "quota"),
        (_GeminiHttpError(400, "bad request"), "bad_request", 400, "could not accept"),
        (_GeminiHttpError(503, "busy"), "provider_unavailable", 503, "servers are busy"),
        (_FakeTimeoutError("deadline exceeded"), "timeout", None, "timed out"),
        (_FakeNetworkError("cannot connect"), "network", None, "Could not reach"),
        (RuntimeError("weird AIzaSECRETVALUE123"), "provider_error", None, "could not complete"),
    ],
)
def test_gemini_probe_failures_are_classified_and_never_echo_the_key(
    settings_factory, monkeypatch, exception, error_type, http_status, fragment
) -> None:
    settings = settings_factory()

    def fail(key, model, timeout):
        raise exception

    monkeypatch.setattr(probe_module, "_call_gemini", fail)
    result = probe_provider("gemini", "AIzaSECRETVALUE123", settings)
    assert result.ok is False
    assert result.error_type == error_type
    assert result.http_status == http_status
    assert fragment in result.message
    assert "AIzaSECRETVALUE123" not in result.message


@pytest.mark.parametrize(
    ("exception", "error_type", "http_status", "fragment"),
    [
        (_FakeAuthError("invalid x-api-key sk-ant-SECRETVALUE"), "auth", 401, "rejected this API key"),
        (_FakePermissionError("nope"), "auth", 403, "refused this key"),
        (_FakeNotFoundError("model"), "model_not_found", 404, "was not found"),
        (_FakeRateLimitError("slow down"), "provider_quota", 429, "out of credit"),
        (_FakeTimeoutError("took too long"), "timeout", None, "timed out"),
        (_FakeNetworkError("connect failed"), "network", None, "Could not reach"),
        (_FakeBadRequestError("bad"), "bad_request", 400, "could not accept"),
        (_FakeInternalError("down"), "provider_unavailable", 503, "servers are busy"),
        (RuntimeError("odd sk-ant-SECRETVALUE"), "provider_error", None, "could not complete"),
    ],
)
def test_anthropic_probe_failures_are_classified_and_never_echo_the_key(
    settings_factory, monkeypatch, exception, error_type, http_status, fragment
) -> None:
    settings = settings_factory()

    def fail(key, model, timeout):
        raise exception

    monkeypatch.setattr(probe_module, "_call_anthropic", fail)
    result = probe_provider("anthropic", "sk-ant-SECRETVALUE", settings)
    assert result.ok is False
    assert result.error_type == error_type
    assert result.http_status == http_status
    assert fragment in result.message
    assert "sk-ant-SECRETVALUE" not in result.message


def test_probe_handles_missing_key_and_unknown_provider(settings_factory) -> None:
    settings = settings_factory()
    missing = probe_provider("gemini", "   ", settings)
    assert missing.ok is False and missing.error_type == "missing_key"
    unknown = probe_provider("openai", "whatever-key-value", settings)
    assert unknown.ok is False and unknown.error_type == "unsupported"


# ------------------------------------------------------ telemetry & guard
def test_redact_secrets_hides_key_shaped_strings() -> None:
    text = f"bad {GEMINI_KEY} and {CLAUDE_KEY} plus AQ.abcdefgh12345678"
    cleaned = redact_secrets(text)
    assert GEMINI_KEY not in cleaned
    assert CLAUDE_KEY not in cleaned
    assert "AQ.abcdefgh12345678" not in cleaned
    assert cleaned.count("[redacted]") == 3
    assert redact_secrets("normal error message") == "normal error message"


def test_usage_record_redacts_key_shaped_error_text(settings_factory) -> None:
    settings = settings_factory()
    db = init_db(settings.db_path)
    store = ApiUsageStore(db)
    store.record(
        user_id="u1",
        provider="gemini",
        model="m",
        source="chat",
        credential_source="personal",
        ok=False,
        status="error",
        error_type="auth",
        error_message=f"provider echoed {GEMINI_KEY} back",
    )
    event = store.recent(limit=1)[0]
    assert GEMINI_KEY not in event.error_message
    assert "[redacted]" in event.error_message


def test_classify_message_maps_common_errors() -> None:
    assert classify_message("Rate limit reached (HTTP 429)") == ("provider_quota", 429)
    assert classify_message("Google rejected your API key.") == ("auth", 401)
    assert classify_message("The model x was not found") == ("model_not_found", 404)
    assert classify_message("The request timed out") == ("timeout", None)
    assert classify_message("Could not reach Anthropic") == ("network", None)
    assert classify_message("Their servers are busy right now") == ("provider_unavailable", 503)
    assert classify_message("Something odd") == ("provider_error", None)


def make_guard(settings, db, inner, *, user_id="user-1", source="chat", **kwargs):
    return GuardedLLMClient(
        inner,
        provider="gemini",
        model="fake-model",
        settings=settings,
        db=db,
        user_id=user_id,
        credential_source="personal",
        source=source,
        **kwargs,
    )


def test_guard_records_success_with_tokens_latency_and_source(settings_factory) -> None:
    settings = settings_factory()
    db = init_db(settings.db_path)
    clock = iter([10.0, 10.25])
    guarded = make_guard(settings, db, FakeLLM(ok_events(12, 7)), source="reply", clock=lambda: next(clock))

    events = list(guarded.stream(system="s", messages=[{"role": "user", "content": "hi"}]))

    assert isinstance(events[-1], StreamComplete)
    recorded = ApiUsageStore(db).recent(limit=5, user_id="user-1")
    assert len(recorded) == 1
    event = recorded[0]
    assert event.ok is True
    assert event.status == "ok"
    assert event.source == "reply"
    assert event.credential_source == "personal"
    assert event.provider == "gemini"
    assert event.model == "fake-model"
    assert event.input_tokens == 12
    assert event.output_tokens == 7
    assert event.latency_ms == 250


def test_guard_records_llm_errors_and_re_raises_the_same_safe_error(settings_factory) -> None:
    settings = settings_factory()
    db = init_db(settings.db_path)
    error = LLMError("Google rejected your API key. (HTTP 401)")
    guarded = make_guard(settings, db, FakeLLM(error=error))

    with pytest.raises(LLMError) as caught:
        list(guarded.stream(system="s", messages=[]))
    assert caught.value is error

    event = ApiUsageStore(db).recent(limit=1, user_id="user-1")[0]
    assert event.ok is False
    assert event.status == "error"
    assert event.error_type == "auth"
    assert event.http_status == 401
    assert event.error_message == error.message


def test_guard_wraps_unexpected_exceptions_without_leaking_internals(settings_factory) -> None:
    settings = settings_factory()
    db = init_db(settings.db_path)
    guarded = make_guard(settings, db, FakeLLM(error=ValueError(f"boom {GEMINI_KEY}")))

    with pytest.raises(LLMError) as caught:
        list(guarded.stream(system="s", messages=[]))
    assert GEMINI_KEY not in caught.value.message
    assert "Something went wrong" in caught.value.message

    event = ApiUsageStore(db).recent(limit=1, user_id="user-1")[0]
    assert event.status == "error"
    assert event.error_type == "unexpected"
    assert GEMINI_KEY not in event.error_message
    assert "boom" not in event.error_message


def test_guard_records_cancelled_streams(settings_factory) -> None:
    settings = settings_factory()
    db = init_db(settings.db_path)
    guarded = make_guard(settings, db, FakeLLM(ok_events()))

    stream = guarded.stream(system="s", messages=[])
    assert isinstance(next(stream), TextDelta)
    stream.close()

    event = ApiUsageStore(db).recent(limit=1, user_id="user-1")[0]
    assert event.ok is False
    assert event.status == "cancelled"
    assert event.error_type == "cancelled"


def test_per_minute_limit_blocks_extra_requests_and_reads_overrides_fresh(settings_factory) -> None:
    settings = settings_factory()
    db = init_db(settings.db_path)
    Repositories(db).settings.set_many({"LLM_REQUESTS_PER_MINUTE": "1"})
    llm = FakeLLM(ok_events())
    guarded = make_guard(settings, db, llm)

    list(guarded.stream(system="s", messages=[]))
    with pytest.raises(LLMError, match="limit of 1 AI request"):
        list(guarded.stream(system="s", messages=[]))
    # The blocked attempt never reached the provider client.
    assert len(llm.calls) == 1

    usage = ApiUsageStore(db).recent(limit=10, user_id="user-1")
    assert [event.status for event in usage] == ["rate_limited", "ok"]
    blocked = usage[0]
    assert blocked.error_type == "hashbot_minute_limit"
    assert blocked.ok is False
    # Blocked attempts and connection tests are not counted as usage.
    assert ApiUsageStore(db).count_minute(user_id="user-1") == 1

    # A change saved by the admin takes effect on the very next request.
    Repositories(db).settings.set_many({"LLM_REQUESTS_PER_MINUTE": "5"})
    assert effective_llm_limits(db, settings).per_minute == 5
    list(guarded.stream(system="s", messages=[]))
    assert len(llm.calls) == 2


def test_daily_limit_blocks_and_excludes_tests_and_limited_attempts(settings_factory) -> None:
    settings = settings_factory()
    db = init_db(settings.db_path)
    Repositories(db).settings.set_many({"LLM_DAILY_REQUEST_LIMIT": "1"})
    usage = ApiUsageStore(db)
    # A connection test and a forged old rate-limit row must not consume the day.
    usage.record(
        user_id="user-1",
        provider="gemini",
        model="m",
        source="connection_test",
        credential_source="personal",
        ok=True,
        status="ok",
    )
    usage.record(
        user_id="user-1",
        provider="gemini",
        model="m",
        source="chat",
        credential_source="personal",
        ok=False,
        status="rate_limited",
    )
    # Another user's usage does not count for this user either.
    usage.record(
        user_id="other-user",
        provider="gemini",
        model="m",
        source="chat",
        credential_source="personal",
        ok=True,
        status="ok",
    )
    llm = FakeLLM(ok_events())
    guarded = make_guard(settings, db, llm)

    list(guarded.stream(system="s", messages=[]))
    with pytest.raises(LLMError, match="daily limit of 1 AI request"):
        list(guarded.stream(system="s", messages=[]))
    assert len(llm.calls) == 1
    latest = usage.recent(limit=1, user_id="user-1")[0]
    assert latest.status == "rate_limited"
    assert latest.error_type == "hashbot_daily_limit"

    Repositories(db).settings.set_many({"LLM_DAILY_REQUEST_LIMIT": "2"})
    list(guarded.stream(system="s", messages=[]))
    assert len(llm.calls) == 2


def test_limits_without_user_id_are_not_enforced(settings_factory) -> None:
    settings = settings_factory()
    db = init_db(settings.db_path)
    Repositories(db).settings.set_many({"LLM_REQUESTS_PER_MINUTE": "1"})
    guarded = make_guard(settings, db, FakeLLM(ok_events()), user_id="")
    for _ in range(3):
        list(guarded.stream(system="s", messages=[]))
    recorded = ApiUsageStore(db).recent(limit=10)
    assert len(recorded) == 3
    assert all(event.user_id == "" and event.ok for event in recorded)


# ------------------------------------------------- credential resolution
def test_user_without_own_key_cannot_use_env_or_other_users_key(settings_factory) -> None:
    settings = settings_factory(gemini_api_key="env-gemini-secret", anthropic_api_key="env-claude-secret")
    alice = make_user(settings, "alice@example.com")
    bob = make_user(settings, "bob@example.com")
    db = init_db(settings.db_path)
    ApiKeyService(db, settings).save_key(alice, "gemini", GEMINI_KEY)
    ApiKeyService(db, settings).save_key(alice, "anthropic", CLAUDE_KEY)

    ctx = AppContext(settings, user=bob)
    assert ctx.resolve_llm_credential() is None
    assert ctx.has_llm_key() is False
    message = ctx.missing_llm_message()
    assert "My API Configuration" in message
    assert "never uses another account's key" in message
    assert "env-gemini-secret" not in message
    assert GEMINI_KEY not in message
    info = ctx.credential_info()
    assert info["configured"] is False
    assert info["source"] == "none"
    with pytest.raises(LLMError) as caught:
        ctx.llm()
    assert "My API Configuration" in caught.value.message
    # No usage row was created just by resolving.
    assert ApiUsageStore(db).recent(limit=5) == []


def test_user_uses_own_key_for_selected_provider_first(settings_factory) -> None:
    settings = settings_factory(gemini_api_key="env-gemini-secret", llm_provider="gemini")
    user = make_user(settings)
    db = init_db(settings.db_path)
    ApiKeyService(db, settings).save_key(user, "gemini", GEMINI_KEY)

    ctx = AppContext(settings, user=user)
    resolved = ctx.resolve_llm_credential()
    assert resolved == ResolvedCredential(
        provider="gemini",
        model=settings.gemini_model,
        api_key=GEMINI_KEY,
        source="personal",
        fallback_note="",
    )
    assert GEMINI_KEY not in repr(resolved)
    assert "env-gemini-secret" not in repr(resolved)
    info = ctx.credential_info()
    assert info["configured"] is True
    assert info["source"] == "personal"
    assert info["provider"] == "gemini"
    assert info["fallback_note"] == ""


def test_user_falls_back_only_to_their_own_other_provider_key(settings_factory) -> None:
    settings = settings_factory(llm_provider="gemini", gemini_api_key="env-gemini-secret")
    user = make_user(settings)
    db = init_db(settings.db_path)
    ApiKeyService(db, settings).save_key(user, "anthropic", CLAUDE_KEY)

    ctx = AppContext(settings, user=user)
    resolved = ctx.resolve_llm_credential()
    assert resolved is not None
    assert resolved.provider == "anthropic"
    assert resolved.model == settings.anthropic_model
    assert resolved.api_key == CLAUDE_KEY
    assert resolved.source == "personal"
    assert "Google Gemini" in resolved.fallback_note
    assert "your own Anthropic Claude key" in resolved.fallback_note
    info = ctx.credential_info()
    assert info["configured"] is True
    assert info["provider"] == "anthropic"
    assert info["fallback_note"] == resolved.fallback_note

    guarded = ctx.llm(source="reply")
    assert isinstance(guarded, GuardedLLMClient)
    assert guarded.provider == "anthropic"
    assert guarded.credential_source == "personal"
    assert guarded.source == "reply"
    assert guarded.user_id == user.id


def test_admin_prefers_personal_key_and_falls_back_to_app_env_key(settings_factory) -> None:
    settings = admin_settings(
        settings_factory,
        llm_provider="gemini",
        gemini_api_key="env-gemini-secret",
        anthropic_api_key="env-claude-secret",
    )
    admin = make_admin(settings)
    db = init_db(settings.db_path)
    keys = ApiKeyService(db, settings)

    # Without a personal key the admin uses the app-level .env key.
    ctx = AppContext(settings, user=admin)
    resolved = ctx.resolve_llm_credential()
    assert resolved is not None
    assert resolved.provider == "gemini"
    assert resolved.api_key == "env-gemini-secret"
    assert resolved.source == "app"
    assert ctx.credential_info()["key_source_label"] == "App-level .env key (fallback)"

    # A personal key takes priority over .env.
    keys.save_key(admin, "gemini", GEMINI_KEY)
    ctx = AppContext(settings, user=admin)
    resolved = ctx.resolve_llm_credential()
    assert resolved is not None
    assert resolved.api_key == GEMINI_KEY
    assert resolved.source == "personal"

    # The admin does not silently fall back to another provider's env key.
    settings_no_env = admin_settings(
        settings_factory,
        llm_provider="gemini",
        gemini_api_key="",
        anthropic_api_key="env-claude-secret",
    )
    ctx = AppContext(settings_no_env, user=admin)
    # Personal gemini key still exists and is used.
    assert ctx.resolve_llm_credential().api_key == GEMINI_KEY
    keys.remove_key(admin, "gemini")
    ctx = AppContext(settings_no_env, user=admin)
    assert ctx.resolve_llm_credential() is None
    assert "HASHBOT_ADMIN" not in ctx.missing_llm_message()
    assert "GEMINI_API_KEY" in ctx.missing_llm_message()


def test_legacy_context_without_user_uses_the_env_key(settings_factory) -> None:
    settings = settings_factory(
        llm_provider="anthropic",
        gemini_api_key="env-gemini-secret",
        anthropic_api_key="env-claude-secret",
    )
    ctx = AppContext(settings, user=None)
    resolved = ctx.resolve_llm_credential()
    assert resolved is not None
    assert resolved.provider == "anthropic"
    assert resolved.api_key == "env-claude-secret"
    assert resolved.source == "app"


def test_corrupt_personal_key_blocks_that_user_instead_of_using_another_key(settings_factory) -> None:
    settings = settings_factory(
        llm_provider="gemini",
        gemini_api_key="env-gemini-secret",
        anthropic_api_key="env-claude-secret",
    )
    user = make_user(settings)
    db = init_db(settings.db_path)
    ApiKeyService(db, settings).save_key(user, "gemini", GEMINI_KEY)
    connection = sqlite3.connect(settings.db_path)
    try:
        connection.execute("UPDATE api_credentials SET key_ciphertext = 'not-a-token'")
        connection.commit()
    finally:
        connection.close()

    ctx = AppContext(settings, user=user)
    assert ctx.has_llm_key() is False
    info = ctx.credential_info()
    assert info["configured"] is False
    assert "cannot be decrypted" in info["error"]
    with pytest.raises(LLMError, match="cannot be decrypted"):
        ctx.llm()
    assert "env-gemini-secret" not in ctx.missing_llm_message()


# ------------------------------------------------------------- admin API
@pytest.fixture
def monitored(settings_factory):
    settings = admin_settings(
        settings_factory, gemini_api_key="env-gemini-secret", anthropic_api_key=""
    )
    admin = make_admin(settings)
    alice = make_user(settings, "alice@example.com")
    bob = make_user(settings, "bob@example.com")
    db = init_db(settings.db_path)
    keys = ApiKeyService(db, settings)
    keys.save_key(alice, "gemini", GEMINI_KEY)  # hint WXYZ-ish below
    keys.save_key(bob, "anthropic", CLAUDE_KEY)
    usage = ApiUsageStore(db)
    usage.record(
        user_id=alice.id,
        provider="gemini",
        model="m",
        source="chat",
        credential_source="personal",
        ok=True,
        status="ok",
        latency_ms=300,
        input_tokens=10,
        output_tokens=20,
    )
    usage.record(
        user_id=alice.id,
        provider="gemini",
        model="m",
        source="chat",
        credential_source="personal",
        ok=False,
        status="error",
        error_type="auth",
        http_status=401,
        error_message=f"Google rejected this API key {GEMINI_KEY}",
        latency_ms=100,
    )
    usage.record(
        user_id=bob.id,
        provider="anthropic",
        model="m",
        source="reply",
        credential_source="personal",
        ok=True,
        status="ok",
        latency_ms=500,
        input_tokens=5,
        output_tokens=8,
    )
    usage.record(
        user_id=bob.id,
        provider="anthropic",
        model="m",
        source="chat",
        credential_source="personal",
        ok=False,
        status="rate_limited",
        error_type="hashbot_minute_limit",
        error_message="You have reached the HASHBOT limit",
    )
    usage.record(
        user_id=alice.id,
        provider="gemini",
        model="m",
        source="connection_test",
        credential_source="unsaved",
        ok=False,
        status="error",
        error_type="auth",
        error_message="Google rejected this API key.",
    )
    return SimpleNamespace(
        settings=settings, db=db, admin=admin, alice=alice, bob=bob, keys=keys, usage=usage
    )


def test_admin_api_rejects_users_stale_admins_anonymous_and_forged_actors(monitored) -> None:
    api = AdminApi(monitored.db, monitored.settings)
    fake_admin = SimpleNamespace(id=monitored.admin.id, role=ADMIN, is_admin=True, email="x")
    # A forged object with the admin's id is not enough once the row is no longer ADMIN.
    calls = [
        lambda actor: api.overview(actor),
        lambda actor: api.provider_overview(actor),
        lambda actor: api.provider_quota_info(actor),
        lambda actor: api.usage_analytics(actor),
        lambda actor: api.recent_requests(actor),
        lambda actor: api.user_usage(actor),
        lambda actor: api.system_health(actor),
        lambda actor: api.recent_events(actor),
        lambda actor: api.effective_limits(actor),
    ]
    for call in calls:
        for actor in (monitored.alice, monitored.bob, None):
            with pytest.raises(PermissionError):
                call(actor)
        # Forged admin object for a real USER row is rejected against the database.
        forged = SimpleNamespace(id=monitored.alice.id, role=ADMIN, is_admin=True)
        with pytest.raises(PermissionError):
            api.overview(forged)

    # A stale admin object is rejected once the database says the account is disabled.
    connection = sqlite3.connect(monitored.settings.db_path)
    try:
        connection.execute("UPDATE users SET status = 'disabled' WHERE id = ?", (monitored.admin.id,))
        connection.commit()
    finally:
        connection.close()
    for call in calls:
        with pytest.raises(PermissionError):
            call(fake_admin)

    # Restoring the active ADMIN row makes the genuine object work again.
    connection = sqlite3.connect(monitored.settings.db_path)
    try:
        connection.execute("UPDATE users SET status = 'active', role = 'ADMIN' WHERE id = ?", (monitored.admin.id,))
        connection.commit()
    finally:
        connection.close()
    assert api.overview(monitored.admin)["accounts_admins"] == 1


def test_admin_overview_counts_accounts_keys_and_telemetry_honestly(monitored) -> None:
    api = AdminApi(monitored.db, monitored.settings)
    overview = api.overview(monitored.admin)
    assert overview["accounts_total"] == 3
    assert overview["accounts_admins"] == 1
    assert overview["accounts_active"] == 3
    assert overview["personal_keys_total"] == 2
    assert overview["personal_keys_by_provider"] == {"gemini": 1, "anthropic": 1}
    assert overview["keys_untested"] == 2
    assert overview["keys_connected"] == 0
    today = overview["today"]
    # Two successful chat/reply calls, one provider error; connection tests,
    # rate-limit blocks and the cancelled bucket are reported separately.
    assert today["ai_requests"] == 3
    assert today["successful"] == 2
    assert today["failed"] == 1
    assert today["rate_limited"] == 1
    assert today["connection_tests"] == 1
    assert today["input_tokens"] == 15
    assert today["output_tokens"] == 28
    assert today["avg_latency_ms"] == 400
    assert today["success_rate"] == pytest.approx(2 / 3, abs=0.001)
    last_error = overview["last_error"]
    assert last_error["error_type"] == "auth"
    assert last_error["user_email"] == "alice@example.com"


def test_provider_overview_and_quota_info_never_fabricate_provider_metrics(monitored) -> None:
    api = AdminApi(monitored.db, monitored.settings)
    providers = api.provider_overview(monitored.admin)
    assert [row["provider"] for row in providers] == ["gemini", "anthropic"]
    gemini, claude = providers
    assert gemini["selected"] is True and claude["selected"] is False
    assert gemini["app_key_configured"] is True
    assert claude["app_key_configured"] is False
    assert gemini["personal_key_count"] == 1
    assert claude["personal_key_count"] == 1
    assert gemini["today"]["ai_requests"] == 2
    assert gemini["today"]["successful"] == 1
    assert gemini["today"]["failed"] == 1
    assert gemini["last_error"]["error_message"].startswith("Google rejected this API key")
    assert GEMINI_KEY not in gemini["last_error"]["error_message"]
    assert claude["today"]["ai_requests"] == 1
    assert claude["today"]["rate_limited"] == 1

    quota = api.provider_quota_info(monitored.admin)
    assert len(quota) >= 4
    assert all(row.value == PROVIDER_METRIC_UNAVAILABLE == "Not available" for row in quota)
    assert any("billing" in row.metric.lower() for row in quota)
    assert any("RPM" in row.metric for row in quota)
    assert all("never guesses" in row.note for row in quota)


def test_usage_analytics_and_recent_requests_filter_and_map_accounts(monitored) -> None:
    api = AdminApi(monitored.db, monitored.settings)
    analytics = api.usage_analytics(monitored.admin, days=7)
    assert analytics["days"] == 7
    assert analytics["summary"]["ai_requests"] == 3
    assert analytics["summary"]["connection_tests"] == 1
    assert analytics["summary"]["rate_limited"] == 1
    by_provider = {row["provider"]: row for row in analytics["by_provider"]}
    assert by_provider["gemini"]["ai_requests"] == 2
    assert by_provider["anthropic"]["ai_requests"] == 1
    sources = {row["source"]: row for row in analytics["by_source"]}
    assert sources["chat"]["ai_requests"] == 2
    assert sources["chat"]["rate_limited"] == 1
    assert sources["reply"]["ai_requests"] == 1
    assert sources["connection_test"]["connection_tests"] == 1
    assert sources["connection_test"]["ai_requests"] == 0
    assert sum(row["ai_requests"] for row in analytics["by_day"]) == 3
    by_user = {row["user_email"]: row for row in analytics["by_user"]}
    # Alice: one successful chat + one failed chat (the failed connection test is separate).
    assert by_user["alice@example.com"]["ai_requests"] == 2
    assert by_user["alice@example.com"]["successful"] == 1
    assert by_user["alice@example.com"]["failed"] == 1
    assert by_user["alice@example.com"]["connection_tests"] == 1
    assert by_user["bob@example.com"]["ai_requests"] == 1
    assert by_user["bob@example.com"]["rate_limited"] == 1

    own_gemini = api.usage_analytics(monitored.admin, days=7, provider="gemini")
    assert own_gemini["provider"] == "gemini"
    assert own_gemini["summary"]["ai_requests"] == 2

    errors = api.recent_requests(monitored.admin, status="errors")
    # "errors" includes the failed connection test but not ok/rate-limit rows.
    assert {event["status"] for event in errors} == {"error"}
    assert all(event["ok"] is False for event in errors)
    assert GEMINI_KEY not in json.dumps(errors)

    ok_only = api.recent_requests(monitored.admin, status="ok", provider="anthropic")
    assert len(ok_only) == 1
    assert ok_only[0]["user_email"] == "bob@example.com"
    assert ok_only[0]["source"] == "reply"

    limited = api.recent_requests(monitored.admin, status="rate_limited")
    assert len(limited) == 1
    assert limited[0]["user_email"] == "bob@example.com"


def test_admin_views_never_contain_key_values_or_hints(monitored) -> None:
    api = AdminApi(monitored.db, monitored.settings)
    admin = monitored.admin
    payload = {
        "overview": api.overview(admin),
        "providers": api.provider_overview(admin),
        "quota": [row.__dict__ for row in api.provider_quota_info(admin)],
        "analytics": api.usage_analytics(admin, days=30),
        "requests": api.recent_requests(admin, limit=200),
        "users": api.user_usage(admin, days=30),
        "health": {
            "worker": api.system_health(admin)["worker"],
            "limits": vars(api.system_health(admin)["limits"]),
            "database_ok": api.system_health(admin)["database_ok"],
        },
        "events": api.recent_events(admin, limit=200),
    }
    dumped = json.dumps(payload, default=str)
    for key in (GEMINI_KEY, CLAUDE_KEY, "env-gemini-secret"):
        assert key not in dumped
    # Hints are the last four characters of each test key.
    assert "WXYZ" not in dumped
    assert "QWER" not in dumped


def test_user_usage_lists_accounts_and_key_status_without_hints(monitored) -> None:
    api = AdminApi(monitored.db, monitored.settings)
    rows_ = api.user_usage(monitored.admin, days=7)
    by_email = {row["user_email"]: row for row in rows_}
    assert set(by_email) >= {"owner@example.com", "alice@example.com", "bob@example.com"}
    alice = by_email["alice@example.com"]
    assert alice["role"] == USER
    assert alice["keys"]["gemini"] == {"configured": True, "status": "untested"}
    assert alice["keys"]["anthropic"] == {"configured": False, "status": "none"}
    assert alice["ai_requests"] == 2
    assert alice["successful"] == 1
    assert alice["failed"] == 1
    assert alice["connection_tests"] == 1
    bob = by_email["bob@example.com"]
    assert bob["keys"]["anthropic"] == {"configured": True, "status": "untested"}
    assert bob["rate_limited"] == 1
    assert bob["ai_requests"] == 1
    assert by_email["owner@example.com"]["role"] == ADMIN
    assert alice["last_request_at"] is not None


def test_system_health_and_effective_limits_reflect_database_overrides(monitored) -> None:
    api = AdminApi(monitored.db, monitored.settings)
    health = api.system_health(monitored.admin)
    assert health["database_ok"] is True
    assert health["worker"]["status"] == "never_ran"
    assert health["worker"]["healthy"] is False
    assert health["limits"].per_minute == monitored.settings.llm_requests_per_minute
    assert health["limits"].per_day == monitored.settings.llm_daily_request_limit
    assert health["app_keys"] == {"gemini": True, "anthropic": False}

    Repositories(monitored.db).settings.set_many(
        {"LLM_REQUESTS_PER_MINUTE": "9", "LLM_DAILY_REQUEST_LIMIT": "77"}
    )
    limits = api.effective_limits(monitored.admin)
    assert (limits.per_minute, limits.per_day) == (9, 77)
    health = api.system_health(monitored.admin)
    assert (health["limits"].per_minute, health["limits"].per_day) == (9, 77)

    # A running worker with a fresh heartbeat is reported healthy.
    Repositories(monitored.db).heartbeat.beat(status="running", detail="ok")
    health = api.system_health(monitored.admin)
    assert health["worker"]["status"] == "running"
    assert health["worker"]["healthy"] is True


def test_recent_events_include_key_actions_without_hints_or_values(monitored) -> None:
    api = AdminApi(monitored.db, monitored.settings)
    events = api.recent_events(monitored.admin, limit=50)
    tools = [event["tool"] for event in events]
    assert "apikey.saved" in tools
    dumped = json.dumps(events, default=str)
    assert GEMINI_KEY not in dumped and CLAUDE_KEY not in dumped
    assert "WXYZ" not in dumped and "QWER" not in dumped
    assert all(event["user_email"] for event in events)
