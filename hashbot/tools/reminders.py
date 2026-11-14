"""Local reminder tools (delivery is done by the scheduler worker)."""

from __future__ import annotations

from typing import Any

from hashbot.config.settings import Settings
from hashbot.core.models import ToolResult
from hashbot.core.timeutil import human_dt
from hashbot.db.repositories import Repositories
from hashbot.tools.common import parse_dt, require_text
from hashbot.tools.errors import ToolError
from hashbot.tools.registry import ToolSpec


def build_reminder_tools(repos: Repositories, settings: Settings) -> list[ToolSpec]:
    def add_reminder(arguments: dict[str, Any]) -> ToolResult:
        text = require_text(arguments.get("text"), "text")
        remind_at = parse_dt(arguments.get("remind_at_iso"), settings, field="reminder time")
        if remind_at <= _now(settings):
            raise ToolError("That reminder time is in the past. Choose a future time.")
        reminder = repos.reminders.add(text, remind_at.isoformat(timespec="seconds"))
        return ToolResult.success(
            f"Reminder set for {human_dt(remind_at, settings.tz)}: {reminder.text}",
            summary=f"add_reminder {reminder.id[:6]}",
            data={"reminder_id": reminder.id},
        )

    def list_reminders(arguments: dict[str, Any]) -> ToolResult:
        reminders = repos.reminders.list(include_delivered=False, limit=20)
        if not reminders:
            return ToolResult.success("No upcoming reminders.", summary="0 reminders")
        lines = [
            f"- {human_dt(reminder.remind_at, settings.tz)}: {reminder.text}"
            for reminder in reminders
        ]
        return ToolResult.success("Upcoming reminders:\n" + "\n".join(lines), summary=f"{len(reminders)} reminders")

    return [
        ToolSpec(
            name="add_reminder",
            description=(
                "Set a reminder. The background worker delivers it (by email to the user's own "
                "address when Gmail is configured, otherwise in the app)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "remind_at_iso": {"type": "string", "description": "ISO 8601 with timezone."},
                },
                "required": ["text", "remind_at_iso"],
            },
            func=add_reminder,
            risk="LOW",
            service="local",
        ),
        ToolSpec(
            name="list_reminders",
            description="List upcoming reminders.",
            input_schema={"type": "object", "properties": {}},
            func=list_reminders,
            risk="READ",
            service="local",
            read_only=True,
        ),
    ]


def _now(settings: Settings):  # noqa: ANN201
    from datetime import datetime

    return datetime.now(settings.tz)
