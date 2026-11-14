"""Google Calendar tools.

Risk levels:
* list_events / find_free_slots ..... READ
* schedule_task ..................... LOW  (free slot + new event + sheet update)
* create_event ...................... LOW without guests, HIGH with guests
* update_event / delete_event ....... HIGH

For HIGH tools, ``prepare`` fetches the current event first so the approval card
shows exactly what will change, and freezes those arguments for execution.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from hashbot.config.settings import Settings
from hashbot.core.models import ToolResult
from hashbot.core.scheduling import compute_free_slots
from hashbot.core.timeutil import human_dt, utc_iso
from hashbot.google.calendar_api import CalendarClient, CalendarEvent, describe_events
from hashbot.google.sheets import SheetsClient
from hashbot.tools.common import optional_text, parse_dt, require_text, resolve_tasks
from hashbot.tools.errors import ToolError
from hashbot.tools.registry import PreparedAction, ToolSpec

MAX_SLOT_SEARCH_DAYS = 7


def _end_from(start: datetime, end_value: object, duration_value: object, settings: Settings) -> datetime:
    if end_value:
        end = parse_dt(end_value, settings, field="end time")
    else:
        minutes = int(duration_value or settings.default_event_minutes)
        if minutes <= 0 or minutes > 24 * 60:
            raise ToolError("Duration must be between 1 and 1440 minutes.")
        end = start + timedelta(minutes=minutes)
    if end <= start:
        raise ToolError("The end time must be after the start time.")
    return end


def _working_windows(start: datetime, end: datetime, settings: Settings) -> list[tuple[datetime, datetime]]:
    """Working-hours windows per day, clipped to the requested range."""
    tz = settings.tz
    day = start.astimezone(tz).date()
    last = end.astimezone(tz).date()
    windows: list[tuple[datetime, datetime]] = []
    while day <= last and len(windows) < 31:
        low = datetime.combine(day, settings.work_start_time, tzinfo=tz)
        high = datetime.combine(day, settings.work_end_time, tzinfo=tz)
        low, high = max(low, start), min(high, end)
        if high > low:
            windows.append((low, high))
        day += timedelta(days=1)
    return windows


def _event_preview(event: CalendarEvent, tz) -> str:  # noqa: ANN001
    when = (
        f"all day {event.start.astimezone(tz).strftime('%a %d %b %Y')}"
        if event.all_day
        else f"{human_dt(event.start, tz)} to {event.end.astimezone(tz).strftime('%H:%M')}"
    )
    guests = ", ".join(event.attendees) if event.attendees else "none"
    return (
        f"Event: {event.summary}\n"
        f"When: {when}\n"
        f"Guest(s): {guests}\n"
        f"Google Calendar event ID: {event.id}"
    )


def build_calendar_tools(
    calendar: CalendarClient,
    sheets: SheetsClient | None,
    settings: Settings,
) -> list[ToolSpec]:
    def list_events(arguments: dict[str, Any]) -> ToolResult:
        start = parse_dt(arguments.get("start_iso"), settings, field="start time")
        end = parse_dt(arguments.get("end_iso"), settings, field="end time")
        if end <= start:
            raise ToolError("The end time must be after the start time.")
        events = calendar.list_events(start, end)
        return ToolResult.success(
            f"{len(events)} event(s):\n{describe_events(events, settings.tz)}",
            summary=f"list_events -> {len(events)}",
            data={"count": len(events)},
        )

    def find_free_slots(arguments: dict[str, Any]) -> ToolResult:
        start = parse_dt(arguments.get("start_iso"), settings, field="start time")
        end = parse_dt(arguments.get("end_iso"), settings, field="end time")
        if end <= start:
            raise ToolError("The end time must be after the start time.")
        duration = int(arguments.get("duration_minutes") or settings.default_event_minutes)
        if duration <= 0 or duration > 24 * 60:
            raise ToolError("Duration must be between 1 and 1440 minutes.")

        windows = _working_windows(start, end, settings)
        if not windows:
            return ToolResult.success(
                "The requested range is outside working hours "
                f"({settings.work_start}-{settings.work_end}), so there are no free slots.",
                summary="free slots: none outside working hours",
            )

        busy: list[tuple[datetime, datetime]] = []
        for window_start, window_end in windows:
            busy.extend(calendar.busy_blocks(window_start, window_end))

        slots: list[tuple[datetime, datetime]] = []
        for window_start, window_end in windows:
            slots.extend(compute_free_slots(busy, window_start, window_end, duration))

        if not slots:
            return ToolResult.success(
                f"No free {duration}-minute slot between {human_dt(start, settings.tz)} "
                f"and {human_dt(end, settings.tz)} inside working hours.",
                summary="free slots: none",
            )
        lines = [
            f"- {human_dt(slot_start, settings.tz)} to {slot_end.astimezone(settings.tz).strftime('%H:%M')}"
            f"  (start ISO: {slot_start.isoformat(timespec='minutes')})"
            for slot_start, slot_end in slots[:10]
        ]
        return ToolResult.success(
            f"{len(slots)} free slot(s) of at least {duration} minutes:\n" + "\n".join(lines),
            summary=f"free slots -> {len(slots)}",
            data={"slots": [slot[0].isoformat() for slot in slots]},
        )

    def _create(arguments: dict[str, Any]) -> ToolResult:
        summary = require_text(arguments.get("summary"), "summary")
        start = parse_dt(arguments.get("start_iso"), settings, field="start time")
        end = _end_from(start, arguments.get("end_iso"), arguments.get("duration_minutes"), settings)
        attendees = [str(item).strip() for item in (arguments.get("attendees") or []) if str(item).strip()]

        clashes = []
        for event in calendar.list_events(start, end):
            if event.start < end and start < event.end:
                clashes.append(event.summary)
        note = f" Clashes with: {', '.join(clashes)}." if clashes else " No clashes found."

        event = calendar.create_event(
            summary=summary,
            start=start,
            end=end,
            description=optional_text(arguments.get("description")),
            location=optional_text(arguments.get("location")),
            attendees=attendees,
        )
        return ToolResult.success(
            f"Created event '{event.summary}' on {human_dt(event.start, settings.tz)} "
            f"[id {event.id}].{note}",
            summary=f"create_event {event.id}: {event.summary}",
            data={"event_id": event.id},
        )

    def _create_prepare(arguments: dict[str, Any]) -> PreparedAction:
        summary = require_text(arguments.get("summary"), "summary")
        start = parse_dt(arguments.get("start_iso"), settings, field="start time")
        end = _end_from(start, arguments.get("end_iso"), arguments.get("duration_minutes"), settings)
        attendees = [str(item).strip() for item in (arguments.get("attendees") or []) if str(item).strip()]
        for address in attendees:
            from hashbot.core.email_utils import validate_email

            validate_email(address, field="guest email address")
        preview = (
            f"Create a calendar event with {len(attendees)} guest(s)\n\n"
            f"Title: {summary}\n"
            f"When: {human_dt(start, settings.tz)} to {end.astimezone(settings.tz).strftime('%H:%M')}\n"
            f"Guests: {', '.join(attendees)}\n"
            f"Location: {optional_text(arguments.get('location')) or '(none)'}\n"
            f"Description: {optional_text(arguments.get('description')) or '(none)'}\n\n"
            "Guests will be invited by email."
        )
        frozen = {
            "summary": summary,
            "start_iso": start.isoformat(),
            "end_iso": end.isoformat(),
            "description": optional_text(arguments.get("description")),
            "location": optional_text(arguments.get("location")),
            "attendees": attendees,
        }
        return PreparedAction(preview=preview, arguments=frozen)

    def update_event_prepare(arguments: dict[str, Any]) -> PreparedAction:
        event_id = require_text(arguments.get("event_id"), "event_id")
        current = calendar.get_event(event_id)
        changes: dict[str, Any] = {}
        if arguments.get("summary") is not None:
            changes["summary"] = require_text(arguments.get("summary"), "summary")
        if arguments.get("description") is not None:
            changes["description"] = optional_text(arguments.get("description"))
        if arguments.get("location") is not None:
            changes["location"] = optional_text(arguments.get("location"))
        if arguments.get("start_iso") is not None:
            changes["start_iso"] = parse_dt(arguments.get("start_iso"), settings, field="start time").isoformat()
        if arguments.get("end_iso") is not None:
            changes["end_iso"] = parse_dt(arguments.get("end_iso"), settings, field="end time").isoformat()
        if arguments.get("attendees") is not None:
            changes["attendees"] = [
                str(item).strip() for item in arguments.get("attendees") or [] if str(item).strip()
            ]
        if not changes:
            raise ToolError("No changes were provided.")
        listing = "\n".join(f"- {key}: {value}" for key, value in changes.items())
        preview = (
            "Change this calendar event:\n\n"
            f"{_event_preview(current, settings.tz)}\n\nNew values:\n{listing}\n\n"
            "Guests (if any) will be notified."
        )
        return PreparedAction(preview=preview, arguments={"event_id": event_id, **changes})

    def update_event(arguments: dict[str, Any]) -> ToolResult:
        event_id = require_text(arguments.get("event_id"), "event_id")
        changes = {key: value for key, value in arguments.items() if key != "event_id"}
        start_value = changes.pop("start_iso", None)
        end_value = changes.pop("end_iso", None)
        if start_value:
            changes["start"] = start_value
        if end_value:
            changes["end"] = end_value
        event = calendar.update_event(event_id, changes)
        return ToolResult.success(
            f"Updated event '{event.summary}' [id {event.id}] on {human_dt(event.start, settings.tz)}.",
            summary=f"update_event {event.id}",
        )

    def delete_event_prepare(arguments: dict[str, Any]) -> PreparedAction:
        event_id = require_text(arguments.get("event_id"), "event_id")
        current = calendar.get_event(event_id)
        preview = (
            "Delete this calendar event permanently:\n\n"
            f"{_event_preview(current, settings.tz)}\n\n"
            "Guests (if any) will be notified."
        )
        return PreparedAction(preview=preview, arguments={"event_id": event_id})

    def delete_event(arguments: dict[str, Any]) -> ToolResult:
        event_id = require_text(arguments.get("event_id"), "event_id")
        calendar.delete_event(event_id)
        return ToolResult.success(
            f"Deleted calendar event {event_id}.", summary=f"delete_event {event_id}"
        )

    def schedule_task(arguments: dict[str, Any]) -> ToolResult:
        if sheets is None:
            raise ToolError("Schedule needs the Google Sheet configured to store the event ID.")
        rows = sheets.read_tasks(use_cache=False)
        task = resolve_tasks(rows, task_id=arguments.get("task_id"), query=arguments.get("query"))[0]
        if task.get("calendar_event_id"):
            raise ToolError(
                f"Task {task['id']} is already scheduled as event {task['calendar_event_id']}."
            )
        duration = int(arguments.get("duration_minutes") or settings.default_event_minutes)
        if duration <= 0 or duration > 24 * 60:
            raise ToolError("Duration must be between 1 and 1440 minutes.")

        if arguments.get("start_iso"):
            start = parse_dt(arguments.get("start_iso"), settings, field="start time")
        else:
            tz = settings.tz
            search_start = datetime.now(tz).replace(second=0, microsecond=0)
            search_end = search_start + timedelta(days=MAX_SLOT_SEARCH_DAYS)
            windows = _working_windows(search_start, search_end, settings)
            busy: list[tuple[datetime, datetime]] = []
            for window_start, window_end in windows:
                busy.extend(calendar.busy_blocks(window_start, window_end))
            found: list[tuple[datetime, datetime]] = []
            for window_start, window_end in windows:
                found = compute_free_slots(busy, window_start, window_end, duration)
                if found:
                    break
            if not found:
                raise ToolError(
                    f"No free {duration}-minute slot in your working hours in the next "
                    f"{MAX_SLOT_SEARCH_DAYS} days. Try a shorter task or a specific time."
                )
            start = found[0][0]

        end = start + timedelta(minutes=duration)
        event = calendar.create_event(
            summary=task.get("task", "Task"),
            start=start,
            end=end,
            description=task.get("description", ""),
            attendees=[],
        )
        sheets.update_task(
            task["id"],
            {"calendar_event_id": event.id, "updated": utc_iso()},
        )
        return ToolResult.success(
            f"Scheduled '{task.get('task', '')}' on {human_dt(event.start, settings.tz)} "
            f"for {duration} minutes [event {event.id}]. Saved the event ID in the sheet.",
            summary=f"schedule_task {task['id']} -> {event.id}",
            data={"event_id": event.id},
        )

    return [
        ToolSpec(
            name="list_events",
            description="List calendar events in a time range.",
            input_schema={
                "type": "object",
                "properties": {
                    "start_iso": {"type": "string", "description": "ISO 8601 start."},
                    "end_iso": {"type": "string", "description": "ISO 8601 end."},
                },
                "required": ["start_iso", "end_iso"],
            },
            func=list_events,
            risk="READ",
            service="calendar",
            read_only=True,
        ),
        ToolSpec(
            name="find_free_slots",
            description=(
                "Find free blocks inside the user's working hours, skipping existing events. "
                "Use this before proposing a meeting time."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "start_iso": {"type": "string"},
                    "end_iso": {"type": "string"},
                    "duration_minutes": {"type": "integer", "minimum": 1},
                },
                "required": ["start_iso", "end_iso", "duration_minutes"],
            },
            func=find_free_slots,
            risk="READ",
            service="calendar",
            read_only=True,
        ),
        ToolSpec(
            name="create_event",
            description=(
                "Create a calendar event. Without guests this is low risk and runs immediately. "
                "With guests it needs the user's approval, because invites are sent."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "start_iso": {"type": "string"},
                    "end_iso": {"type": "string"},
                    "duration_minutes": {"type": "integer"},
                    "description": {"type": "string"},
                    "location": {"type": "string"},
                    "attendees": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["summary", "start_iso"],
            },
            func=_create,
            risk=lambda arguments: "HIGH" if arguments.get("attendees") else "LOW",
            service="calendar",
            prepare=_create_prepare,
        ),
        ToolSpec(
            name="update_event",
            description="Change a calendar event. Always needs approval.",
            input_schema={
                "type": "object",
                "properties": {
                    "event_id": {"type": "string"},
                    "summary": {"type": "string"},
                    "start_iso": {"type": "string"},
                    "end_iso": {"type": "string"},
                    "description": {"type": "string"},
                    "location": {"type": "string"},
                    "attendees": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["event_id"],
            },
            func=update_event,
            risk="HIGH",
            service="calendar",
            prepare=update_event_prepare,
        ),
        ToolSpec(
            name="delete_event",
            description="Delete a calendar event. Always needs approval.",
            input_schema={
                "type": "object",
                "properties": {"event_id": {"type": "string"}},
                "required": ["event_id"],
            },
            func=delete_event,
            risk="HIGH",
            service="calendar",
            prepare=delete_event_prepare,
        ),
        ToolSpec(
            name="schedule_task",
            description=(
                "Put a task from the sheet into the calendar: finds a free slot (or uses the time "
                "given), creates the event, and stores the event ID in the sheet."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "query": {"type": "string"},
                    "start_iso": {"type": "string"},
                    "duration_minutes": {"type": "integer"},
                },
            },
            func=schedule_task,
            risk="LOW",
            service="calendar+sheets",
        ),
    ]
