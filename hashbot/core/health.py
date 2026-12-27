"""Health checks and the Environment report (shared by the UI and the doctor CLI)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from hashbot.config.api_registry import (
    API_REGISTRY,
    BY_KEY,
    ApiKeyInfo,
)
from hashbot.config.settings import BUILTIN_DEFAULTS, Settings
from hashbot.core.models import StatusRow
from hashbot.core.secrets import mask_secret
from hashbot.core.timeutil import parse_iso, resolve_timezone, utc_now


@dataclass(frozen=True)
class ServiceCheck:
    service: str
    ok: bool
    message: str
    configured: bool = True


# ---------------------------------------------------------------- status table
def status_rows(settings: Settings) -> list[StatusRow]:
    rows: list[StatusRow] = []
    for info in API_REGISTRY:
        value = settings.value(info.key)
        source = settings.source(info.key)
        filled = bool((value or "").strip())
        default_value = BUILTIN_DEFAULTS.get(info.key, "")

        if filled:
            if source == "built-in default" and default_value:
                status = "default"
            else:
                status = "filled"
            display = mask_secret(value) if info.secret else value
        elif info.key == "TIMEZONE":
            # Blank is valid: tzlocal detects this computer's zone.
            status = "default"
            display = f"(this computer: {settings.tz})"
        else:
            if info.key == settings.required_llm_key:
                status = "missing_required"
            elif info.key in {"GEMINI_API_KEY", "ANTHROPIC_API_KEY"}:
                # The other provider's key is not needed while it is not selected.
                status = "missing_optional"
            else:
                status = "missing_required" if info.required_for == "chat" else "missing_optional"
            display = ""

        rows.append(
            StatusRow(
                info=info,
                value=value,
                display=display,
                source=source,
                status=status,
            )
        )
    return rows


def summary_line(rows: list[StatusRow], settings: Settings) -> str:
    required_key = settings.required_llm_key
    required = [row for row in rows if row.info.key == required_key]
    required_filled = sum(1 for row in required if row.status == "filled")
    defaults = sum(1 for row in rows if row.status == "default")
    optional_missing = sum(1 for row in rows if row.status == "missing_optional")
    parts = [f"{required_filled} of {len(required)} required setting(s) filled"]
    if defaults:
        parts.append(f"{defaults} using defaults")
    if optional_missing:
        parts.append(f"{optional_missing} optional setting(s) not configured")
    return ", ".join(parts) + "."


def validation_errors(settings: Settings) -> dict[str, str]:
    errors: dict[str, str] = {}
    for info in API_REGISTRY:
        if info.validator is None:
            continue
        # A missing value is already reported as Missing, required/optional.
        if not settings.value(info.key).strip():
            continue
        try:
            message = info.validator(settings.value(info.key))
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
        if message:
            errors[info.key] = message
    return errors


# ------------------------------------------------------------------- checks
def check_database(settings: Settings) -> ServiceCheck:
    try:
        from hashbot.db.schema import init_db

        db = init_db(settings.db_path)
        with db.connect() as conn:
            conn.execute("CREATE TEMP TABLE IF NOT EXISTS _health (x INTEGER)")
            conn.execute("INSERT INTO _health VALUES (1)")
            conn.execute("DELETE FROM _health")
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        return ServiceCheck("Database", True, f"Writable ({mode} mode) at {db.path}.")
    except Exception as exc:  # noqa: BLE001
        return ServiceCheck("Database", False, f"Database is not writable: {exc}")


def check_timezone(settings: Settings) -> ServiceCheck:
    try:
        zone = resolve_timezone(settings.timezone_name)
        return ServiceCheck("Timezone", True, f"Valid: {zone} (now {datetime.now(zone):%H:%M}).")
    except Exception as exc:  # noqa: BLE001
        return ServiceCheck("Timezone", False, f"Invalid timezone: {exc}")


def check_llm(settings: Settings) -> ServiceCheck:
    if settings.llm_provider == "gemini":
        return _check_gemini(settings)
    return _check_anthropic(settings)


def _check_gemini(settings: Settings) -> ServiceCheck:
    if not settings.gemini_api_key:
        return ServiceCheck("LLM", False, "GEMINI_API_KEY is not set.", configured=False)
    try:
        from google import genai
        from google.genai import types

        # The first request of a session can be slow (cold start), so allow
        # more than the usual network round trip.
        client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=60_000),
        )
        client.models.generate_content(
            model=settings.gemini_model,
            contents="Reply with the single word OK.",
            config=types.GenerateContentConfig(max_output_tokens=16),
        )
        return ServiceCheck("LLM", True, f"Connected to {settings.gemini_model}.")
    except Exception as exc:  # noqa: BLE001
        # google-genai keeps the HTTP status in ``code`` (int); ``status`` is a
        # string such as "DEADLINE_EXCEEDED", so never compare it to a number.
        code = getattr(exc, "code", None)
        if not isinstance(code, int):
            status = getattr(exc, "status", None)
            code = status if isinstance(status, int) else None
        if code in (401, 403):
            return ServiceCheck("LLM", False, "Google rejected the API key or access.")
        if code == 404:
            return ServiceCheck(
                "LLM", False, f"Model '{settings.gemini_model}' was not found."
            )
        if code == 429:
            return ServiceCheck("LLM", False, "Rate-limited (free-tier quota reached).")
        if code is not None and code >= 500:
            return ServiceCheck("LLM", False, "Google's servers are busy right now.")
        name = exc.__class__.__name__
        if "Connection" in name or "Timeout" in name:
            return ServiceCheck("LLM", False, "Could not reach Google.")
        if "Deadline" in name:
            return ServiceCheck("LLM", False, "Google took too long to answer.")
        return ServiceCheck("LLM", False, f"Test failed: {str(exc)[:200]}")


def _check_anthropic(settings: Settings) -> ServiceCheck:
    if not settings.anthropic_api_key:
        return ServiceCheck("LLM", False, "ANTHROPIC_API_KEY is not set.", configured=False)
    try:
        import anthropic

        client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key, timeout=20.0, max_retries=0
        )
        client.messages.create(
            model=settings.anthropic_model,
            max_tokens=16,
            messages=[{"role": "user", "content": "Reply with the single word OK."}],
        )
        return ServiceCheck("LLM", True, f"Connected to {settings.anthropic_model}.")
    except Exception as exc:  # noqa: BLE001
        name = exc.__class__.__name__
        if "Authentication" in name:
            return ServiceCheck("LLM", False, "The API key was rejected.")
        if "NotFound" in name:
            return ServiceCheck(
                "LLM", False, f"Model '{settings.anthropic_model}' was not found."
            )
        if "RateLimit" in name:
            return ServiceCheck("LLM", False, "Rate-limited or out of credit.")
        if "Connection" in name or "Timeout" in name:
            return ServiceCheck("LLM", False, "Could not reach Anthropic.")
        return ServiceCheck("LLM", False, f"Test failed: {str(exc)[:200]}")


def _auth(settings: Settings):  # noqa: ANN202
    from hashbot.google.auth import GoogleAuth

    return GoogleAuth(
        credentials_file=settings.credentials_path,
        token_file=settings.token_path,
        enable_gmail_read=settings.gmail_read_enabled,
    )


def check_google_credentials(settings: Settings) -> ServiceCheck:
    ok, message = _auth(settings).credentials_file_ok()
    return ServiceCheck("Google credentials", ok, message, configured=ok)


def check_google_token(settings: Settings, ctx=None) -> ServiceCheck:  # noqa: ANN001
    if ctx is not None and getattr(ctx, "user_auth", None) is not None:
        ok, message = ctx.user_auth.token_status()
        return ServiceCheck("Google login", ok, message, configured=ctx.google_connected)
    ok, message = _auth(settings).token_status()
    return ServiceCheck("Google login", ok, message, configured=settings.credentials_path.exists())


def check_sheets(settings: Settings, ctx=None) -> ServiceCheck:  # noqa: ANN001
    if ctx is not None:
        if not ctx.sheets_configured:
            return ServiceCheck(
                "Sheets",
                False,
                "This account has not connected Google Sheets, or no sheet ID is set.",
                configured=False,
            )
        client = ctx.sheets()
        if client is None:
            return ServiceCheck("Sheets", False, ctx.google_error or "Sheets is unavailable.")
    else:
        if not settings.sheets_configured:
            return ServiceCheck(
                "Sheets",
                False,
                "Not set up yet (credentials or GOOGLE_SHEET_ID missing).",
                configured=False,
            )
        from hashbot.google.sheets import SheetsClient

        client = SheetsClient(
            _auth(settings).load_credentials(),
            sheet_id=settings.google_sheet_id,
            tab=settings.google_sheet_tab,
        )
    try:
        header = client.ensure_header()
        return ServiceCheck("Sheets", True, "Read the header row: " + " | ".join(header[:6]) + " ...")
    except Exception as exc:  # noqa: BLE001
        return ServiceCheck("Sheets", False, f"Could not read the sheet: {getattr(exc, 'message', exc)}")


def check_calendar(settings: Settings, ctx=None) -> ServiceCheck:  # noqa: ANN001
    if ctx is not None:
        if not ctx.calendar_configured:
            return ServiceCheck(
                "Calendar", False, "This account has not connected Google Calendar.", configured=False
            )
    elif not settings.calendar_configured:
        return ServiceCheck("Calendar", False, "Not set up yet.", configured=False)
    try:
        if ctx is not None:
            client = ctx.calendar()
            if client is None:
                return ServiceCheck(
                    "Calendar", False, ctx.google_error or "Calendar is unavailable."
                )
        else:
            from hashbot.google.calendar_api import CalendarClient

            client = CalendarClient(
                _auth(settings).load_credentials(),
                calendar_id=settings.google_calendar_id,
                timezone_name=str(settings.tz),
            )
        now = datetime.now(settings.tz)
        events = client.list_events(now, now + timedelta(days=1))
        return ServiceCheck("Calendar", True, f"Can list events ({len(events)} in the next 24h).")
    except Exception as exc:  # noqa: BLE001 - includes "Reconnect Google" (expired token)
        return ServiceCheck(
            "Calendar", False, f"Could not list events: {getattr(exc, 'message', exc)}"
        )


def check_gmail(settings: Settings, ctx=None) -> ServiceCheck:  # noqa: ANN001
    if ctx is not None:
        if not ctx.gmail_configured:
            return ServiceCheck(
                "Gmail", False, "This account has not connected Gmail.", configured=False
            )
    elif not settings.gmail_configured:
        return ServiceCheck("Gmail", False, "Not set up yet.", configured=False)
    try:
        if ctx is not None:
            client = ctx.gmail()
            if client is None:
                return ServiceCheck("Gmail", False, ctx.google_error or "Gmail is unavailable.")
        else:
            from hashbot.google.gmail_api import GmailClient

            client = GmailClient(_auth(settings).load_credentials())
        try:
            address = client.profile_email()
            return ServiceCheck("Gmail", True, f"Connected as {address}.")
        except Exception:  # noqa: BLE001 - compose-only scope may not allow getProfile
            if settings.my_email_address:
                return ServiceCheck(
                    "Gmail", True,
                    "Connected. Gmail does not share your address with this permission, so "
                    "HASHBOT will use the address in Settings.",
                )
            return ServiceCheck(
                "Gmail", True,
                "Connected. Set 'My email address' in Settings so briefings know where to go.",
            )
    except Exception as exc:  # noqa: BLE001
        return ServiceCheck("Gmail", False, f"Could not connect: {getattr(exc, 'message', exc)}")


def check_worker(settings: Settings) -> ServiceCheck:
    try:
        from hashbot.db.repositories import Repositories
        from hashbot.db.schema import init_db

        repos = Repositories(init_db(settings.db_path))
        heartbeat = repos.heartbeat.get()
        if not heartbeat:
            return ServiceCheck(
                "Worker", False, "The scheduler worker has never run.", configured=False
            )
        last = parse_iso(heartbeat["last_beat"])
        age = (utc_now() - last).total_seconds()
        if age > 300:
            return ServiceCheck(
                "Worker", False,
                f"Stale heartbeat: last seen {int(age // 60)} minutes ago. Is the worker running?",
                configured=False,
            )
        return ServiceCheck("Worker", True, f"Running (last heartbeat {int(age)}s ago).")
    except Exception as exc:  # noqa: BLE001
        return ServiceCheck("Worker", False, f"Could not read the heartbeat: {exc}", configured=False)


def run_checks(settings: Settings) -> list[ServiceCheck]:
    checks = [
        check_database(settings),
        check_timezone(settings),
        check_llm(settings),
        check_google_credentials(settings),
        check_google_token(settings),
        check_sheets(settings),
        check_calendar(settings),
        check_gmail(settings),
        check_worker(settings),
    ]
    return checks


def overall_ok(checks: list[ServiceCheck], settings: Settings) -> bool:
    """The doctor's exit rule: chat must work and configured services must pass."""
    if not settings.llm_api_key:
        return False
    for check in checks:
        if check.configured and not check.ok:
            return False
    return True


def info_for(key: str) -> ApiKeyInfo:
    return BY_KEY[key]
