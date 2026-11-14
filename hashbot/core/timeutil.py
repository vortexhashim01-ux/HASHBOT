"""Time zone and ISO 8601 helpers.

Every timestamp that crosses a boundary (database, Google API, LLM) is stored
as a timezone-aware ISO 8601 string. Parsing is deliberately strict so a typo
in a model-supplied date is reported to the user instead of silently guessed.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:  # tzlocal is optional at import time so the package works in tests
    import tzlocal
except Exception:  # pragma: no cover - dependency is pinned in requirements
    tzlocal = None  # type: ignore[assignment]


class TimeError(ValueError):
    """Raised when a date/time cannot be understood."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso() -> str:
    return utc_now().isoformat(timespec="seconds")


def parse_iso(value: str, *, tz: ZoneInfo | None = None) -> datetime:
    """Parse an ISO 8601 timestamp.

    A timestamp without an offset is interpreted in ``tz`` (default UTC) rather
    than the server's local zone, which keeps behaviour predictable.
    """
    text = (value or "").strip()
    if not text:
        raise TimeError("No date/time was provided.")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise TimeError(f"'{value}' is not a valid ISO 8601 date/time.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz or timezone.utc)
    return parsed


def resolve_timezone(name: str) -> ZoneInfo:
    """Return a ZoneInfo for an IANA name, or this computer's zone when blank."""
    text = (name or "").strip()
    if text:
        try:
            return ZoneInfo(text)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise TimeError(
                f"'{text}' is not a valid IANA timezone. Try e.g. Asia/Kolkata."
            ) from exc
    if tzlocal is not None:
        try:
            local = tzlocal.get_localzone()
            return local if isinstance(local, ZoneInfo) else ZoneInfo(str(local))
        except Exception:
            pass
    return ZoneInfo("UTC")


def parse_hhmm(value: str, *, field: str = "time") -> time:
    text = (value or "").strip()
    try:
        hours, minutes = text.split(":")
        parsed = time(int(hours), int(minutes))
    except (ValueError, AttributeError) as exc:
        raise TimeError(f"{field} must look like HH:MM (got '{value}').") from exc
    return parsed


def today_in(tz: ZoneInfo) -> date:
    return datetime.now(tz).date()


def start_of_day(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time(0, 0), tzinfo=tz)


def at_time(day: date, value: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, value, tzinfo=tz)


def to_local(value: datetime, tz: ZoneInfo) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(tz)


def human_dt(value: datetime | str, tz: ZoneInfo) -> str:
    """Readable local time, e.g. 'Fri 14 Nov 2026, 15:00'."""
    dt = parse_iso(value, tz=tz) if isinstance(value, str) else value
    return to_local(dt, tz).strftime("%a %d %b %Y, %H:%M")


def human_time(value: datetime | str, tz: ZoneInfo) -> str:
    dt = parse_iso(value, tz=tz) if isinstance(value, str) else value
    return to_local(dt, tz).strftime("%H:%M")


def day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    start = start_of_day(day, tz)
    return start, start + timedelta(days=1)


def describe_now(tz: ZoneInfo) -> str:
    now = datetime.now(tz)
    return now.strftime("%A, %d %B %Y at %H:%M (%Z)")
