"""Real, tiny "Test Connection" probes for the two supported AI providers.

Each probe sends ONE small request with the candidate key and reports exactly
what the provider answered. Error messages are written by us (never raw SDK
text), so a key can never be echoed back into the UI, the database or a log.

The two low-level functions ``_call_gemini`` and ``_call_anthropic`` are kept
separate so tests can stub the network while still exercising all of the
result/error mapping.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from hashbot.apis.providers import PROVIDERS, get_provider
from hashbot.config.settings import Settings


@dataclass(frozen=True)
class ProbeResult:
    provider: str
    model: str
    ok: bool
    message: str
    error_type: str = ""
    http_status: int | None = None
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


def _int_attr(exc: BaseException, name: str) -> int | None:
    value = getattr(exc, name, None)
    return value if isinstance(value, int) else None


def _gemini_failure(exc: BaseException, model: str) -> ProbeResult:
    code = _int_attr(exc, "code")
    if code is None:
        code = _int_attr(exc, "status_code")
    if code is None:
        status = getattr(exc, "status", None)
        code = status if isinstance(status, int) else None
    low = str(exc).lower()
    name = type(exc).__name__.lower()

    if code == 400 and (
        "api_key_invalid" in low or "api key not valid" in low or "invalid api key" in low
    ):
        code = 403
    if code in (401, 403):
        return ProbeResult(
            provider="gemini",
            model=model,
            ok=False,
            error_type="auth",
            http_status=code,
            message=(
                "Google rejected this API key. Check that you pasted the whole key and "
                "that it is allowed to use the Gemini API."
            ),
        )
    if code == 404:
        return ProbeResult(
            provider="gemini",
            model=model,
            ok=False,
            error_type="model_not_found",
            http_status=404,
            message=(
                f"The Gemini model '{model}' was not found for this key. Ask the "
                "administrator to check GEMINI_MODEL, or try again later."
            ),
        )
    if code == 429:
        return ProbeResult(
            provider="gemini",
            model=model,
            ok=False,
            error_type="provider_quota",
            http_status=429,
            message=(
                "Google says this key's quota is used up right now (HTTP 429). Wait a "
                "minute and try again, or check your plan in Google AI Studio."
            ),
        )
    if code == 400:
        return ProbeResult(
            provider="gemini",
            model=model,
            ok=False,
            error_type="bad_request",
            http_status=400,
            message=(
                "Google could not accept the test request (HTTP 400). Check the configured "
                "model and that the Gemini API is enabled for your project."
            ),
        )
    if code is not None and code >= 500:
        return ProbeResult(
            provider="gemini",
            model=model,
            ok=False,
            error_type="provider_unavailable",
            http_status=code,
            message="Google's servers are busy right now. Try the test again in a moment.",
        )
    if "deadline" in name or "timeout" in name:
        return ProbeResult(
            provider="gemini",
            model=model,
            ok=False,
            error_type="timeout",
            message="The test timed out before Google answered. Check your connection and try again.",
        )
    if "connect" in name or "network" in name:
        return ProbeResult(
            provider="gemini",
            model=model,
            ok=False,
            error_type="network",
            message="Could not reach Google. Check your internet connection and try again.",
        )
    return ProbeResult(
        provider="gemini",
        model=model,
        ok=False,
        error_type="provider_error",
        http_status=code,
        message=(
            "Google could not complete the test"
            + (f" (HTTP {code})" if code else "")
            + ". Check your internet connection and key, then try again."
        ),
    )


def _anthropic_failure(exc: BaseException, model: str) -> ProbeResult:
    name = type(exc).__name__
    low = name.lower()
    code = _int_attr(exc, "status_code")

    if "authentication" in low or code == 401:
        return ProbeResult(
            provider="anthropic",
            model=model,
            ok=False,
            error_type="auth",
            http_status=401,
            message=(
                "Anthropic rejected this API key. Check that you pasted the whole key "
                "(it usually starts with sk-ant-)."
            ),
        )
    if "permission" in low or code == 403:
        return ProbeResult(
            provider="anthropic",
            model=model,
            ok=False,
            error_type="auth",
            http_status=403,
            message=(
                "Anthropic refused this key for the configured model or account (HTTP 403). "
                "Check the key's workspace, permissions and plan."
            ),
        )
    if "notfound" in low or "not_found" in low or code == 404:
        return ProbeResult(
            provider="anthropic",
            model=model,
            ok=False,
            error_type="model_not_found",
            http_status=404,
            message=(
                f"The Claude model '{model}' was not found for this key. Ask the "
                "administrator to check ANTHROPIC_MODEL."
            ),
        )
    if "ratelimit" in low or "rate_limit" in low or code == 429:
        return ProbeResult(
            provider="anthropic",
            model=model,
            ok=False,
            error_type="provider_quota",
            http_status=429,
            message=(
                "Anthropic is rate-limiting this key or the account is out of credit "
                "(HTTP 429). Wait a moment and check your billing."
            ),
        )
    if "timeout" in low:
        return ProbeResult(
            provider="anthropic",
            model=model,
            ok=False,
            error_type="timeout",
            message="The test timed out before Anthropic answered. Check your connection and try again.",
        )
    if "connect" in low or "network" in low:
        return ProbeResult(
            provider="anthropic",
            model=model,
            ok=False,
            error_type="network",
            message="Could not reach Anthropic. Check your internet connection and try again.",
        )
    if "badrequest" in low or "bad_request" in low or code == 400:
        return ProbeResult(
            provider="anthropic",
            model=model,
            ok=False,
            error_type="bad_request",
            http_status=400,
            message=(
                "Anthropic could not accept the test request (HTTP 400). Ask the "
                "administrator to check ANTHROPIC_MODEL."
            ),
        )
    if code is not None and code >= 500:
        return ProbeResult(
            provider="anthropic",
            model=model,
            ok=False,
            error_type="provider_unavailable",
            http_status=code,
            message="Anthropic's servers are busy right now. Try the test again in a moment.",
        )
    return ProbeResult(
        provider="anthropic",
        model=model,
        ok=False,
        error_type="provider_error",
        http_status=code,
        message=(
            "Anthropic could not complete the test"
            + (f" (HTTP {code})" if code else "")
            + ". Check your internet connection and key, then try again."
        ),
    )


def _call_gemini(api_key: str, model: str, timeout_seconds: float) -> tuple[str, int, int]:
    """One real Gemini request. Returns (text, input_tokens, output_tokens)."""
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
    )
    response = client.models.generate_content(
        model=model,
        contents="Reply with the single word OK.",
        config=types.GenerateContentConfig(max_output_tokens=16),
    )
    usage = getattr(response, "usage_metadata", None)
    input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0) if usage else 0
    output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0) if usage else 0
    return str(getattr(response, "text", "") or ""), input_tokens, output_tokens


def _call_anthropic(api_key: str, model: str, timeout_seconds: float) -> tuple[str, int, int]:
    """One real Anthropic request. Returns (text, input_tokens, output_tokens)."""
    import anthropic

    client = anthropic.Anthropic(
        api_key=api_key, timeout=timeout_seconds, max_retries=0
    )
    message = client.messages.create(
        model=model,
        max_tokens=16,
        messages=[{"role": "user", "content": "Reply with the single word OK."}],
    )
    text_parts: list[str] = []
    for block in getattr(message, "content", []) or []:
        if getattr(block, "type", None) == "text":
            text_parts.append(str(getattr(block, "text", "") or ""))
    usage = getattr(message, "usage", None)
    input_tokens = int(getattr(usage, "input_tokens", 0) or 0) if usage else 0
    output_tokens = int(getattr(usage, "output_tokens", 0) or 0) if usage else 0
    return "".join(text_parts), input_tokens, output_tokens


def probe_provider(
    provider: str,
    api_key: str,
    settings: Settings,
    *,
    timeout_seconds: float = 20.0,
) -> ProbeResult:
    """Send one tiny request to ``provider`` with ``api_key`` and report the truth."""
    key_name = (provider or "").strip().lower()
    if key_name not in PROVIDERS:
        return ProbeResult(
            provider=key_name,
            model="",
            ok=False,
            error_type="unsupported",
            message="That AI provider is not supported by HASHBOT.",
        )
    info = get_provider(key_name)
    model = settings.gemini_model if key_name == "gemini" else settings.anthropic_model
    key = (api_key or "").strip()
    if not key:
        return ProbeResult(
            provider=key_name,
            model=model,
            ok=False,
            error_type="missing_key",
            message=f"Paste your {info.name} API key first, then test again.",
        )
    started = time.perf_counter()
    try:
        if key_name == "gemini":
            text, input_tokens, output_tokens = _call_gemini(key, model, timeout_seconds)
        else:
            text, input_tokens, output_tokens = _call_anthropic(key, model, timeout_seconds)
    except Exception as exc:  # noqa: BLE001 - mapped to a safe, friendly message
        result = _gemini_failure(exc, model) if key_name == "gemini" else _anthropic_failure(exc, model)
        return ProbeResult(
            provider=result.provider,
            model=result.model,
            ok=result.ok,
            message=result.message,
            error_type=result.error_type,
            http_status=result.http_status,
            latency_ms=max(0, int((time.perf_counter() - started) * 1000)),
        )
    latency_ms = max(0, int((time.perf_counter() - started) * 1000))
    return ProbeResult(
        provider=key_name,
        model=model,
        ok=True,
        message=f"Connected. {info.short_name} ({model}) answered successfully.",
        latency_ms=latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


__all__ = ["ProbeResult", "probe_provider"]
