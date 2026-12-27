"""One typed registry describing every configuration value HASHBOT knows about.

The "Environment & APIs" page and ``python -m hashbot.doctor`` both read this
single source of truth, so the UI and the terminal report can never drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from hashbot.core.email_utils import looks_like_email
from hashbot.core.timeutil import parse_hhmm, resolve_timezone

Validator = Callable[[str], "str | None"]


def _valid_timezone(value: str) -> str | None:
    if not value.strip():
        return None  # blank means "this computer's timezone", which is valid
    try:
        resolve_timezone(value)
    except Exception:
        return "Not a valid IANA timezone name (e.g. Asia/Kolkata)."
    return None


def _valid_hhmm(value: str) -> str | None:
    try:
        parse_hhmm(value)
    except Exception as exc:  # noqa: BLE001 - the message is the point
        return str(exc)
    return None


def _positive_int(value: str) -> str | None:
    try:
        if int(value) <= 0:
            return "Must be a positive whole number."
    except (TypeError, ValueError):
        return "Must be a whole number."
    return None


def _int_range(low: int, high: int) -> Validator:
    def check(value: str) -> str | None:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return "Must be a whole number."
        if not low <= parsed <= high:
            return f"Must be between {low} and {high}."
        return None

    return check


def _valid_bool(value: str) -> str | None:
    if (value or "").strip().lower() in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
        return None
    return "Must be true or false."


def _valid_email(value: str) -> str | None:
    if not value.strip():
        return None
    return None if looks_like_email(value) else "Not a valid email address."


def _non_empty(value: str) -> str | None:
    return None if value.strip() else "This value is required."


def _valid_provider(value: str) -> str | None:
    if (value or "").strip().lower() in {"gemini", "anthropic"}:
        return None
    return "Must be 'gemini' or 'anthropic'."


def _valid_auto_reply_mode(value: str) -> str | None:
    if (value or "").strip().lower() in {"off", "approve", "auto"}:
        return None
    return "Must be 'off', 'approve' or 'auto'."


@dataclass(frozen=True)
class ApiKeyInfo:
    key: str
    label: str
    purpose: str
    required_for: str | None
    secret: bool
    category: str
    get_it_from: str
    cost_or_free_tier: str
    used_by: str
    default_value: str
    impact_if_missing: str
    required: bool = False
    validator: Validator | None = field(default=None, compare=False)


API_REGISTRY: tuple[ApiKeyInfo, ...] = (
    # ------------------------------------------------------------------ LLM
    ApiKeyInfo(
        key="LLM_PROVIDER",
        label="LLM provider",
        purpose="Which AI service answers your messages.",
        required_for=None,
        secret=False,
        category="LLM",
        get_it_from="Choose 'gemini' (free tier available) or 'anthropic' (paid).",
        cost_or_free_tier="Gemini has a free tier; Claude is pay-per-use.",
        used_by="Chat, summaries, daily briefing wording",
        default_value="gemini",
        impact_if_missing="Uses Gemini.",
        validator=_valid_provider,
    ),
    ApiKeyInfo(
        key="GEMINI_API_KEY",
        label="Google Gemini API key",
        purpose="Lets HASHBOT talk to Gemini. This is the main key now.",
        required_for="chat",
        secret=True,
        category="LLM",
        get_it_from=(
            "aistudio.google.com/apikey -> Create API key. Free tier, no card. "
            "The key usually starts with AIza or AQ."
        ),
        cost_or_free_tier=(
            "Free tier available with daily limits. Note: on the free tier Google "
            "may use your content to improve its products."
        ),
        used_by="Chat, summaries, daily briefing wording",
        default_value="",
        impact_if_missing="Chat cannot work at all. Everything else is disabled too.",
        required=True,
        validator=_non_empty,
    ),
    ApiKeyInfo(
        key="GEMINI_MODEL",
        label="Gemini model ID",
        purpose="Which Gemini model answers your messages.",
        required_for="chat",
        secret=False,
        category="LLM",
        get_it_from=(
            "ai.google.dev/gemini-api/docs/models. gemini-3.5-flash-lite is the fast, "
            "reliable free-tier default; gemini-3.8-flash is stronger but slower and "
            "can time out or return 503 on the free tier."
        ),
        cost_or_free_tier="Free tier for several Flash/Flash-Lite models.",
        used_by="Chat",
        default_value="gemini-3.5-flash-lite",
        impact_if_missing="Falls back to gemini-3.5-flash-lite.",
        validator=_non_empty,
    ),
    ApiKeyInfo(
        key="ANTHROPIC_API_KEY",
        label="Anthropic API key (optional fallback)",
        purpose="Only used when LLM_PROVIDER=anthropic.",
        required_for="chat",
        secret=True,
        category="LLM",
        get_it_from=(
            "platform.claude.com -> Settings -> API keys -> Create key. "
            "It starts with sk-ant- and is shown once; save it immediately."
        ),
        cost_or_free_tier="Pay per use (API billing is separate from a claude.ai subscription).",
        used_by="Chat, summaries, daily briefing wording",
        default_value="",
        impact_if_missing="Ignored unless LLM_PROVIDER=anthropic.",
        validator=_non_empty,
    ),
    ApiKeyInfo(
        key="ANTHROPIC_MODEL",
        label="Claude model ID (optional fallback)",
        purpose="Which Claude model answers your messages, if you switch provider.",
        required_for="chat",
        secret=False,
        category="LLM",
        get_it_from="Check the model IDs table in the Claude docs; the default is current.",
        cost_or_free_tier="Price depends on the model.",
        used_by="Chat",
        default_value="claude-sonnet-5-5",
        impact_if_missing="Falls back to claude-sonnet-5-5.",
    ),
    ApiKeyInfo(
        key="MAX_OUTPUT_TOKENS",
        label="Max output tokens",
        purpose="Caps the length (and cost) of one reply.",
        required_for=None,
        secret=False,
        category="LLM",
        get_it_from="You choose. 1500 is a good default for chat.",
        cost_or_free_tier="Lower = cheaper.",
        used_by="Chat",
        default_value="1500",
        impact_if_missing="Uses 1500; very long answers get cut off.",
        validator=_int_range(64, 100_000),
    ),
    ApiKeyInfo(
        key="MAX_HISTORY_MESSAGES",
        label="History window",
        purpose="How many past messages are sent with each request.",
        required_for=None,
        secret=False,
        category="LLM",
        get_it_from="You choose. Tool calls and their results are never split.",
        cost_or_free_tier="Lower = cheaper, less context.",
        used_by="Chat",
        default_value="30",
        impact_if_missing="Uses 30; old context is trimmed sooner.",
        validator=_int_range(4, 500),
    ),
    ApiKeyInfo(
        key="MAX_TOOL_ITERATIONS",
        label="Max tool iterations",
        purpose="Stops a tool-calling loop from running forever.",
        required_for=None,
        secret=False,
        category="LLM",
        get_it_from="You choose. 8 is a safe default.",
        cost_or_free_tier="Lower = cheaper.",
        used_by="Orchestrator",
        default_value="8",
        impact_if_missing="Uses 8 rounds per message.",
        validator=_int_range(1, 50),
    ),
    ApiKeyInfo(
        key="DAILY_MESSAGE_CAP",
        label="Daily message cap",
        purpose="Maximum messages you can send per day (runaway-cost guard).",
        required_for=None,
        secret=False,
        category="LLM",
        get_it_from="You choose.",
        cost_or_free_tier="Caps spend.",
        used_by="Chat",
        default_value="200",
        impact_if_missing="Uses 200 messages per day.",
        validator=_positive_int,
    ),
    ApiKeyInfo(
        key="LLM_REQUESTS_PER_MINUTE",
        label="LLM requests per minute",
        purpose=(
            "HASHBOT-enforced limit on AI requests per account in any rolling minute "
            "(chat, replies and other automations)."
        ),
        required_for=None,
        secret=False,
        category="LLM",
        get_it_from="You choose. 20 is a safe default.",
        cost_or_free_tier="Caps runaway usage; separate from any provider-side limit.",
        used_by="Chat, replies, scheduled jobs",
        default_value="20",
        impact_if_missing="Uses 20 requests per minute per account.",
        validator=_positive_int,
    ),
    ApiKeyInfo(
        key="LLM_DAILY_REQUEST_LIMIT",
        label="LLM daily request limit",
        purpose=(
            "HASHBOT-enforced limit on AI requests per account per local day "
            "(counted from HASHBOT's own request log)."
        ),
        required_for=None,
        secret=False,
        category="LLM",
        get_it_from="You choose. 200 is a safe default.",
        cost_or_free_tier="Caps daily usage; connection tests do not count.",
        used_by="Chat, replies, scheduled jobs",
        default_value="200",
        impact_if_missing="Uses 200 requests per day per account.",
        validator=_positive_int,
    ),
    # -------------------------------------------------------------- General
    ApiKeyInfo(
        key="TIMEZONE",
        label="Timezone",
        purpose="Makes every date and time correct for you.",
        required_for=None,
        secret=False,
        category="General",
        get_it_from="An IANA name such as Asia/Kolkata, America/New_York, Europe/London.",
        cost_or_free_tier="Free.",
        used_by="Chat, Calendar, briefings",
        default_value="",
        impact_if_missing="Blank means this computer's timezone (detected automatically).",
        validator=_valid_timezone,
    ),
    ApiKeyInfo(
        key="WORK_START",
        label="Working hours start",
        purpose="Free-slot search only uses time inside your working hours.",
        required_for=None,
        secret=False,
        category="General",
        get_it_from="You choose, 24-hour HH:MM.",
        cost_or_free_tier="Free.",
        used_by="Calendar",
        default_value="09:00",
        impact_if_missing="Uses 09:00.",
        validator=_valid_hhmm,
    ),
    ApiKeyInfo(
        key="WORK_END",
        label="Working hours end",
        purpose="Free-slot search only uses time inside your working hours.",
        required_for=None,
        secret=False,
        category="General",
        get_it_from="You choose, 24-hour HH:MM.",
        cost_or_free_tier="Free.",
        used_by="Calendar",
        default_value="18:00",
        impact_if_missing="Uses 18:00.",
        validator=_valid_hhmm,
    ),
    ApiKeyInfo(
        key="DEFAULT_EVENT_MINUTES",
        label="Default event length",
        purpose="Used when you do not say how long an event should be.",
        required_for=None,
        secret=False,
        category="General",
        get_it_from="You choose, in minutes.",
        cost_or_free_tier="Free.",
        used_by="Calendar",
        default_value="30",
        impact_if_missing="Uses 30 minutes.",
        validator=_positive_int,
    ),
    ApiKeyInfo(
        key="DB_PATH",
        label="Database file",
        purpose="Where conversations, approvals, notes and the audit log live.",
        required_for=None,
        secret=False,
        category="General",
        get_it_from="Any file path; relative paths are inside the project folder.",
        cost_or_free_tier="Free.",
        used_by="Everything",
        default_value="hashbot.db",
        impact_if_missing="Uses hashbot.db in the project folder.",
    ),
    # --------------------------------------------------------------- Google
    ApiKeyInfo(
        key="GOOGLE_CREDENTIALS_FILE",
        label="Google OAuth client file",
        purpose="Identifies your app to Google (downloaded from Google Cloud).",
        required_for="tasks",
        secret=False,
        category="Google",
        get_it_from=(
            "console.cloud.google.com -> create a project -> enable Sheets, Calendar and Gmail APIs "
            "-> OAuth consent screen -> Credentials -> Create OAuth client ID -> Desktop app -> "
            "download JSON and save it as credentials.json."
        ),
        cost_or_free_tier="Free within Google quotas.",
        used_by="Tasks, Calendar, Email",
        default_value="credentials.json",
        impact_if_missing="Tasks, Calendar and Email tools are disabled; chat still works.",
        validator=_non_empty,
    ),
    ApiKeyInfo(
        key="GOOGLE_TOKEN_FILE",
        label="Google token file",
        purpose="Remembers your Google sign-in so you do not sign in every time.",
        required_for="tasks",
        secret=False,
        category="Google",
        get_it_from="Created automatically on first sign-in. Delete it to re-authorize.",
        cost_or_free_tier="Free.",
        used_by="Tasks, Calendar, Email",
        default_value="token.json",
        impact_if_missing="You will be asked to sign in to Google again.",
        validator=_non_empty,
    ),
    ApiKeyInfo(
        key="GOOGLE_SHEET_ID",
        label="Google Sheet ID",
        purpose="The one spreadsheet that stores your tasks.",
        required_for="tasks",
        secret=False,
        category="Google",
        get_it_from=(
            "Create a Google Sheet, then copy the long ID from its URL: "
            "docs.google.com/spreadsheets/d/<THIS PART>/edit"
        ),
        cost_or_free_tier="Free.",
        used_by="Tasks",
        default_value="",
        impact_if_missing="Task tools are disabled; chat, Calendar and Email still work.",
    ),
    ApiKeyInfo(
        key="GOOGLE_SHEET_TAB",
        label="Sheet tab name",
        purpose="Which tab inside the spreadsheet holds the tasks.",
        required_for="tasks",
        secret=False,
        category="Google",
        get_it_from="The tab name at the bottom of your spreadsheet.",
        cost_or_free_tier="Free.",
        used_by="Tasks",
        default_value="Tasks",
        impact_if_missing="Uses the tab named Tasks.",
    ),
    ApiKeyInfo(
        key="GOOGLE_CALENDAR_ID",
        label="Calendar ID",
        purpose="Which calendar events are read and created in.",
        required_for="calendar",
        secret=False,
        category="Google",
        get_it_from="'primary' for your main calendar, or copy an ID from Google Calendar settings.",
        cost_or_free_tier="Free.",
        used_by="Calendar",
        default_value="primary",
        impact_if_missing="Uses your primary calendar.",
    ),
    # ---------------------------------------------------------------- Email
    ApiKeyInfo(
        key="ENABLE_GMAIL_READ",
        label="Read Gmail",
        purpose="Lets HASHBOT search and read your inbox.",
        required_for="email",
        secret=False,
        category="Email",
        get_it_from="Set true only if you accept that email text is sent to the LLM.",
        cost_or_free_tier="Free.",
        used_by="Email",
        default_value="false",
        impact_if_missing=(
            "HASHBOT cannot read your inbox, only write drafts; "
            "turning it on adds the gmail.readonly scope, so delete token.json and sign in again."
        ),
        validator=_valid_bool,
    ),
    ApiKeyInfo(
        key="MY_EMAIL_ADDRESS",
        label="My email address",
        purpose="Where briefings and reminders go, and the fallback for 'email me'.",
        required_for="email",
        secret=False,
        category="Email",
        get_it_from="Your own Gmail address.",
        cost_or_free_tier="Free.",
        used_by="Scheduler, Email",
        default_value="",
        impact_if_missing="HASHBOT tries the Gmail profile; without either, unattended email is skipped.",
        validator=_valid_email,
    ),
    ApiKeyInfo(
        key="AUTO_REPLY_MODE",
        label="Reply to email replies",
        purpose=(
            "What happens when someone replies to an email HASHBOT sent. 'auto' answers warm, "
            "routine replies by itself and holds money, complaints, legal, negative or unknown "
            "senders for your approval. 'approve' holds every reply. 'off' does nothing."
        ),
        required_for=None,
        secret=False,
        category="Email",
        get_it_from="Requires 'Read Gmail' above, so the gmail.readonly scope is granted too.",
        cost_or_free_tier="Free.",
        used_by="Worker, Replies page",
        default_value="auto",
        impact_if_missing=(
            "Uses 'auto'. Nothing happens until Read Gmail is on and the scheduler worker runs."
        ),
        validator=_valid_auto_reply_mode,
    ),
    ApiKeyInfo(
        key="AUTO_REPLY_DAILY_CAP",
        label="Auto-reply daily cap",
        purpose="Maximum replies HASHBOT may send by itself in one day.",
        required_for=None,
        secret=False,
        category="Email",
        get_it_from="You choose. 10 is a cautious default.",
        cost_or_free_tier="Free.",
        used_by="Worker",
        default_value="10",
        impact_if_missing="Uses 10 auto-sent replies per day; the rest wait for approval.",
        validator=_positive_int,
    ),
    ApiKeyInfo(
        key="AUTO_REPLY_INTERVAL_MINUTES",
        label="Inbox check interval",
        purpose="How often the worker looks for new replies.",
        required_for=None,
        secret=False,
        category="Email",
        get_it_from="You choose, in minutes.",
        cost_or_free_tier="Free.",
        used_by="Worker",
        default_value="5",
        impact_if_missing="Uses 5 minutes.",
        validator=_positive_int,
    ),
    ApiKeyInfo(
        key="AUTO_REPLY_LOOKBACK_DAYS",
        label="Reply lookback (days)",
        purpose="Only replies newer than this are considered.",
        required_for=None,
        secret=False,
        category="Email",
        get_it_from="You choose, in days.",
        cost_or_free_tier="Free.",
        used_by="Worker",
        default_value="7",
        impact_if_missing="Uses 7 days.",
        validator=_positive_int,
    ),
    # ------------------------------------------------------------ Scheduler
    ApiKeyInfo(
        key="DAILY_BRIEFING_ENABLED",
        label="Daily briefing",
        purpose="Send a morning summary of today's events and due/overdue tasks.",
        required_for="scheduler",
        secret=False,
        category="Scheduler",
        get_it_from="true or false.",
        cost_or_free_tier="Free.",
        used_by="Worker",
        default_value="true",
        impact_if_missing="Uses true.",
        validator=_valid_bool,
    ),
    ApiKeyInfo(
        key="DAILY_BRIEFING_TIME",
        label="Briefing time",
        purpose="When the daily briefing is produced.",
        required_for="scheduler",
        secret=False,
        category="Scheduler",
        get_it_from="24-hour HH:MM in your timezone.",
        cost_or_free_tier="Free.",
        used_by="Worker",
        default_value="08:30",
        impact_if_missing="Uses 08:30.",
        validator=_valid_hhmm,
    ),
    # ------------------------------------------------------------- Security
    ApiKeyInfo(
        key="HASHBOT_ACCESS_PASSWORD",
        label="Access password",
        purpose="Locks the app when it is reachable by anyone other than you.",
        required_for="security",
        secret=True,
        category="Security",
        get_it_from="You choose it. Keep the app on localhost if you can.",
        cost_or_free_tier="Free.",
        used_by="Streamlit UI",
        default_value="",
        impact_if_missing=(
            "No password gate. Fine for localhost; mandatory before exposing the app to a network."
        ),
    ),
    ApiKeyInfo(
        key="HASHBOT_ADMIN_EMAIL",
        label="Admin email",
        purpose="The one account that may use the Admin Login form.",
        required_for="admin login",
        secret=False,
        category="Security",
        get_it_from="You choose. Put the same address in HASHBOT_ADMIN_EMAIL.",
        cost_or_free_tier="Free.",
        used_by="Authentication",
        default_value="",
        impact_if_missing="Admin login is disabled; Google users can still sign in.",
        validator=_valid_email,
    ),
    ApiKeyInfo(
        key="HASHBOT_ADMIN_PASSWORD_HASH",
        label="Admin password hash",
        purpose="Argon2id hash of the admin password (recommended).",
        required_for="admin login",
        secret=True,
        category="Security",
        get_it_from="Run: python -m hashbot.auth.cli hash-password",
        cost_or_free_tier="Free.",
        used_by="Authentication",
        default_value="",
        impact_if_missing="Admin login is disabled unless HASHBOT_ADMIN_PASSWORD is set.",
    ),
    ApiKeyInfo(
        key="HASHBOT_ADMIN_PASSWORD",
        label="Admin password (plaintext fallback)",
        purpose="Convenience fallback; the hash setting is preferred.",
        required_for=None,
        secret=True,
        category="Security",
        get_it_from="You choose. Prefer HASHBOT_ADMIN_PASSWORD_HASH instead.",
        cost_or_free_tier="Free.",
        used_by="Authentication",
        default_value="",
        impact_if_missing="Uses the hash form.",
    ),
    ApiKeyInfo(
        key="HASHBOT_TOKEN_ENCRYPTION_KEY",
        label="OAuth token encryption key",
        purpose="Fernet key used to encrypt Google tokens at rest.",
        required_for=None,
        secret=True,
        category="Security",
        get_it_from="Run: python -m hashbot.auth.cli generate-key",
        cost_or_free_tier="Free.",
        used_by="Google OAuth storage",
        default_value="",
        impact_if_missing=(
            "A local .hashbot_token_key file is generated automatically."
        ),
    ),
    ApiKeyInfo(
        key="HASHBOT_PUBLIC_URL",
        label="Public app URL",
        purpose="Exact base URL used as the Google OAuth redirect URI.",
        required_for="Google sign-in",
        secret=False,
        category="Security",
        get_it_from="e.g. http://localhost:8501 or https://your-app.example.com",
        cost_or_free_tier="Free.",
        used_by="Google OAuth",
        default_value="http://localhost:8501",
        impact_if_missing="Uses the request's Host header.",
    ),
    ApiKeyInfo(
        key="HASHBOT_SESSION_HOURS",
        label="Session lifetime (hours)",
        purpose="How long a sign-in lasts before it must be repeated.",
        required_for=None,
        secret=False,
        category="Security",
        get_it_from="You choose, between 1 and 720.",
        cost_or_free_tier="Free.",
        used_by="Sessions",
        default_value="12",
        impact_if_missing="Uses 12 hours.",
        validator=_positive_int,
    ),
    # -------------------------------------------------------------- Advanced
    ApiKeyInfo(
        key="TOOL_TIMEOUT_SECONDS",
        label="Tool timeout",
        purpose="How long a single tool call may run before it is abandoned.",
        required_for=None,
        secret=False,
        category="Advanced",
        get_it_from="You choose, in seconds.",
        cost_or_free_tier="Free.",
        used_by="Orchestrator",
        default_value="45",
        impact_if_missing="Uses 45 seconds.",
        validator=_positive_int,
    ),
    ApiKeyInfo(
        key="LLM_TIMEOUT_SECONDS",
        label="LLM timeout",
        purpose="How long one model request may take before it errors.",
        required_for=None,
        secret=False,
        category="Advanced",
        get_it_from="You choose, in seconds.",
        cost_or_free_tier="Free.",
        used_by="Chat",
        default_value="120",
        impact_if_missing="Uses 120 seconds.",
        validator=_positive_int,
    ),
)

BY_KEY: dict[str, ApiKeyInfo] = {info.key: info for info in API_REGISTRY}

#: The only hard requirement to run the app at all.
REQUIRED_FOR_CHAT: tuple[str, ...] = ("ANTHROPIC_API_KEY",)

CATEGORY_ORDER: tuple[str, ...] = (
    "LLM",
    "General",
    "Google",
    "Email",
    "Scheduler",
    "Security",
    "Advanced",
)


def entries_for_category(category: str) -> list[ApiKeyInfo]:
    return [info for info in API_REGISTRY if info.category == category]


def env_template() -> str:
    """A commented .env template generated from the registry."""
    lines: list[str] = ["# Generated by HASHBOT - paste the values you need.", ""]
    for category in CATEGORY_ORDER:
        entries = entries_for_category(category)
        if not entries:
            continue
        lines.append(f"# ---- {category} ----")
        for info in entries:
            lines.append(f"# {info.purpose}")
            if info.default_value:
                lines.append(f"# Default: {info.default_value}")
            lines.append(f"{info.key}=")
        lines.append("")
    return "\n".join(lines)
