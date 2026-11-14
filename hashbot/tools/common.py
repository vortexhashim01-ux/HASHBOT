"""Shared helpers for tool implementations."""

from __future__ import annotations

import secrets
from datetime import date, datetime

from hashbot.config.settings import Settings
from hashbot.core.timeutil import TimeError, parse_iso
from hashbot.tools.errors import ToolError

# No 0/O/1/I/L so a task ID can be read aloud without confusion.
_ID_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_task_id() -> str:
    return "".join(secrets.choice(_ID_ALPHABET) for _ in range(6))


def require_text(value: object, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ToolError(f"'{field}' is required and cannot be empty.")
    return text


def optional_text(value: object) -> str:
    return str(value or "").strip()


def parse_dt(value: object, settings: Settings, *, field: str = "date/time") -> datetime:
    """Parse an ISO 8601 timestamp; naive values are read in the user's timezone."""
    text = str(value or "").strip()
    if not text:
        raise ToolError(f"A {field} is required (ISO 8601, e.g. 2026-11-15T15:00:00+05:30).")
    try:
        return parse_iso(text, tz=settings.tz)
    except TimeError as exc:
        raise ToolError(
            f"'{text}' is not a valid ISO 8601 {field}. Use e.g. 2026-11-15T15:00:00+05:30."
        ) from exc


def normalize_due(value: object, settings: Settings) -> str:
    """Turn a due date into YYYY-MM-DD (the sheet stores dates, not times)."""
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = parse_iso(text, tz=settings.tz)
    except TimeError:
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError as exc:
            raise ToolError(
                f"'{text}' is not a valid due date. Use YYYY-MM-DD or a full ISO timestamp."
            ) from exc
    return parsed.astimezone(settings.tz).date().isoformat()


def is_done(status: str) -> bool:
    return status.strip().lower() in {"done", "completed", "complete", "closed"}


def task_line(row: dict[str, str]) -> str:
    return (
        f"{row.get('id', '?')} | {row.get('task', '(no title)')} | "
        f"due {row.get('due') or '-'} | {row.get('priority') or '-'} | "
        f"{row.get('status') or '-'}"
    )


def resolve_tasks(
    rows: list[dict[str, str]],
    *,
    task_id: str | None = None,
    query: str | None = None,
) -> list[dict[str, str]]:
    """Find tasks by ID or by a text query.

    Multiple matches are an error on purpose: it is better to ask the user
    "which one?" than to guess and change the wrong row.
    """
    text = (task_id or "").strip()
    if text:
        wanted = text.upper()
        matches = [row for row in rows if row.get("id", "").upper() == wanted]
        if not matches:
            raise ToolError(f"No task with ID {text}.")
        return matches

    needle = (query or "").strip().lower()
    if not needle:
        raise ToolError("Provide a task ID or a short search phrase.")
    matches = [
        row
        for row in rows
        if needle in row.get("task", "").lower()
        or needle in row.get("description", "").lower()
        or needle in row.get("project", "").lower()
    ]
    if not matches:
        raise ToolError(f"No task matches '{query}'.")
    if len(matches) > 1:
        listing = "\n".join(f"- {task_line(row)}" for row in matches[:10])
        raise ToolError(
            f"'{query}' matches {len(matches)} tasks. Ask the user which one, or use an ID:\n{listing}"
        )
    return matches
