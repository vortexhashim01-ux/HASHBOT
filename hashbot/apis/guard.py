"""HASHBOT-enforced LLM rate limits and request telemetry wrapper.

``GuardedLLMClient`` wraps a real provider client. Before each call it reads
the effective per-account limits straight from the ``settings`` table (so a
change made by the administrator, or by the web app while the worker runs, is
picked up on the very next request). Every attempt - success, provider error,
or a HASHBOT block - is written to ``api_usage`` without the API key or any
prompt text.

These limits belong to HASHBOT. They are not, and are never shown as, the
provider's own quotas or billing.
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from hashbot.apis.usage import ApiUsageStore, local_day_bounds
from hashbot.config.settings import Settings
from hashbot.core.timeutil import utc_now
from hashbot.db.schema import Database
from hashbot.llm.client import LLMClient, LLMError, StreamComplete

_HTTP_STATUS_RE = re.compile(r"\bHTTP\s+(\d{3})\b", re.IGNORECASE)


@dataclass(frozen=True)
class RateLimits:
    per_minute: int
    per_day: int


def _db_limit(db: Database, key: str) -> int | None:
    """Read one positive integer override fresh from the ``settings`` table."""
    try:
        with db.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    try:
        value = int(str(row["value"]).strip())
    except (TypeError, ValueError):
        return None
    return value if value >= 1 else None


def effective_llm_limits(db: Database, settings: Settings) -> RateLimits:
    """Current limits: Settings table override, else env/.env, else default.

    Called on every guarded request, never cached, so the worker and the web
    app agree immediately after an administrator saves a new value.
    """
    per_minute = _db_limit(db, "LLM_REQUESTS_PER_MINUTE")
    per_day = _db_limit(db, "LLM_DAILY_REQUEST_LIMIT")
    return RateLimits(
        per_minute=per_minute if per_minute is not None else settings.llm_requests_per_minute,
        per_day=per_day if per_day is not None else settings.llm_daily_request_limit,
    )


def classify_message(message: str) -> tuple[str, int | None]:
    """Best-effort error category from the friendly ``LLMError`` text.

    Provider clients already turn raw SDK errors into plain-English messages,
    so this only maps those messages to a category for the admin analytics.
    It never sees or stores the raw provider payload.
    """
    text = (message or "").lower()
    match = _HTTP_STATUS_RE.search(message or "")
    http_status = int(match.group(1)) if match else None
    if http_status is None:
        if "429" in text:
            http_status = 429
        elif "401" in text or "403" in text:
            http_status = 403

    if any(word in text for word in ("rate-limit", "rate limit", "quota", "out of credit")):
        return "provider_quota", http_status or 429
    if any(
        word in text
        for word in (
            "rejected your api key",
            "rejected your key",
            "api key",
            "not allowed to use this model",
            "authentication",
            "unauthorized",
            "permission",
        )
    ):
        return "auth", http_status or 401
    if "was not found" in text or "not found" in text:
        return "model_not_found", http_status or 404
    if "timed out" in text or "timeout" in text:
        return "timeout", http_status
    if any(word in text for word in ("could not reach", "network", "connection")):
        return "network", http_status
    if any(word in text for word in ("servers are busy", "busy right now", "unavailable")):
        return "provider_unavailable", http_status or 503
    if "could not understand the request" in text or "malformed" in text:
        return "bad_request", http_status or 400
    return "provider_error", http_status


class GuardedLLMClient:
    """An ``LLMClient`` that enforces HASHBOT limits and records every call."""

    def __init__(
        self,
        inner: LLMClient,
        *,
        provider: str,
        model: str,
        settings: Settings,
        db: Database,
        usage: ApiUsageStore | None = None,
        user_id: str = "",
        credential_source: str = "personal",
        source: str = "chat",
        enforce_limits: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.inner = inner
        self.provider = (provider or "").strip().lower()
        self.model = model or getattr(inner, "model", "") or ""
        self.settings = settings
        self.db = db
        self.usage = usage or ApiUsageStore(db)
        self.user_id = user_id or ""
        self.credential_source = credential_source or "personal"
        self.source = source or "chat"
        self.enforce_limits = enforce_limits
        self._clock = clock

    def _record(
        self,
        *,
        ok: bool,
        status: str,
        latency_ms: int = 0,
        http_status: int | None = None,
        error_type: str = "",
        error_message: str = "",
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> None:
        try:
            self.usage.record(
                user_id=self.user_id,
                provider=self.provider,
                model=self.model,
                source=self.source,
                credential_source=self.credential_source,
                ok=ok,
                status=status,
                latency_ms=latency_ms,
                http_status=http_status,
                error_type=error_type,
                error_message=error_message,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except Exception:  # noqa: BLE001 - telemetry must never break a chat reply
            pass

    def _check_limits(self) -> None:
        if not (self.enforce_limits and self.user_id):
            return
        limits = effective_llm_limits(self.db, self.settings)
        now = utc_now()
        if self.usage.count_minute(user_id=self.user_id, now=now) >= limits.per_minute:
            message = (
                f"You have reached the HASHBOT limit of {limits.per_minute} AI request(s) "
                "per minute for your account. Wait a minute and try again."
            )
            self._record(
                ok=False,
                status="rate_limited",
                error_type="hashbot_minute_limit",
                error_message=message,
            )
            raise LLMError(message, retryable=True)
        day_start, day_end = local_day_bounds(self.settings.tz)
        if (
            self.usage.count_day(user_id=self.user_id, day_start=day_start, day_end=day_end)
            >= limits.per_day
        ):
            message = (
                f"You have reached the HASHBOT daily limit of {limits.per_day} AI request(s) "
                "for your account. Try again tomorrow, or ask the administrator to raise the "
                "daily request limit."
            )
            self._record(
                ok=False,
                status="rate_limited",
                error_type="hashbot_daily_limit",
                error_message=message,
            )
            raise LLMError(message, retryable=True)

    def stream(
        self,
        *,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> Iterator:
        self._check_limits()
        started = self._clock()
        recorded = False
        input_tokens = 0
        output_tokens = 0

        def elapsed_ms() -> int:
            return max(0, int((self._clock() - started) * 1000))

        try:
            for event in self.inner.stream(system=system, messages=messages, tools=tools):
                if isinstance(event, StreamComplete):
                    input_tokens = int(event.result.input_tokens or 0)
                    output_tokens = int(event.result.output_tokens or 0)
                yield event
        except LLMError as exc:
            recorded = True
            error_type, http_status = classify_message(exc.message)
            self._record(
                ok=False,
                status="error",
                latency_ms=elapsed_ms(),
                http_status=http_status,
                error_type=error_type,
                error_message=exc.message,
            )
            raise
        except GeneratorExit:
            if not recorded:
                recorded = True
                self._record(
                    ok=False,
                    status="cancelled",
                    latency_ms=elapsed_ms(),
                    error_type="cancelled",
                    error_message="The response stream was closed before it finished.",
                )
            raise
        except Exception as exc:  # noqa: BLE001 - one safe wall for unexpected failures
            recorded = True
            message = "Something went wrong while talking to the AI provider. Try again in a moment."
            self._record(
                ok=False,
                status="error",
                latency_ms=elapsed_ms(),
                error_type="unexpected",
                error_message=f"{type(exc).__name__}: unexpected provider client error",
            )
            raise LLMError(message) from exc
        else:
            if not recorded:
                recorded = True
                self._record(
                    ok=True,
                    status="ok",
                    latency_ms=elapsed_ms(),
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )


__all__ = [
    "GuardedLLMClient",
    "RateLimits",
    "classify_message",
    "effective_llm_limits",
    "local_day_bounds",
]
