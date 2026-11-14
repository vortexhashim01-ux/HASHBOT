"""Google Calendar access (calendar.events scope only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from hashbot.core.timeutil import parse_iso
from hashbot.tools.errors import ToolError


@dataclass
class CalendarEvent:
    id: str
    summary: str
    start: datetime
    end: datetime
    all_day: bool = False
    attendees: list[str] = field(default_factory=list)
    description: str = ""
    location: str = ""
    html_link: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "summary": self.summary,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "all_day": self.all_day,
            "attendees": self.attendees,
            "location": self.location,
        }


def _friendly_error(exc: Exception) -> ToolError:
    text = str(exc)
    if "429" in text or "rateLimit" in text:
        return ToolError("Google Calendar is rate-limiting requests. Wait a moment and retry.")
    if "404" in text:
        return ToolError("That event was not found. It may have been deleted already.")
    if "403" in text:
        return ToolError("Google refused access to the calendar. Reconnect Google and try again.")
    return ToolError(f"Google Calendar error: {text[:300]}")


class CalendarClient:
    def __init__(self, credentials: Credentials, calendar_id: str = "primary", timezone_name: str = "UTC") -> None:
        self.calendar_id = calendar_id or "primary"
        self.timezone_name = timezone_name or "UTC"
        try:
            self._service = build("calendar", "v3", credentials=credentials, cache_discovery=False)
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"Could not initialise Google Calendar: {exc}") from exc

    def _tz(self):  # noqa: ANN201 - ZoneInfo
        from hashbot.core.timeutil import resolve_timezone

        return resolve_timezone(self.timezone_name)

    # ------------------------------------------------------------------- reads
    def list_events(self, start: datetime, end: datetime) -> list[CalendarEvent]:
        try:
            response = (
                self._service.events()
                .list(
                    calendarId=self.calendar_id,
                    timeMin=start.isoformat(),
                    timeMax=end.isoformat(),
                    singleEvents=True,
                    orderBy="startTime",
                    maxResults=250,
                )
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        return [event for event in (self._parse(item) for item in response.get("items", [])) if event]

    def get_event(self, event_id: str) -> CalendarEvent:
        try:
            item = (
                self._service.events()
                .get(calendarId=self.calendar_id, eventId=event_id)
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        parsed = self._parse(item)
        if parsed is None:
            raise ToolError("That event has no usable start/end time.")
        return parsed

    def busy_blocks(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        return [(event.start, event.end) for event in self.list_events(start, end)]

    # ------------------------------------------------------------------ writes
    def create_event(
        self,
        *,
        summary: str,
        start: datetime,
        end: datetime,
        description: str = "",
        location: str = "",
        attendees: list[str] | None = None,
    ) -> CalendarEvent:
        body: dict[str, Any] = {
            "summary": summary,
            "start": {"dateTime": start.isoformat(), "timeZone": self.timezone_name},
            "end": {"dateTime": end.isoformat(), "timeZone": self.timezone_name},
        }
        if description:
            body["description"] = description
        if location:
            body["location"] = location
        if attendees:
            body["attendees"] = [{"email": address} for address in attendees]
        try:
            item = (
                self._service.events()
                .insert(
                    calendarId=self.calendar_id,
                    body=body,
                    sendUpdates="all" if attendees else "none",
                )
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        parsed = self._parse(item)
        if parsed is None:
            raise ToolError("The event was created but Google returned an unexpected shape.")
        return parsed

    def update_event(self, event_id: str, changes: dict[str, Any]) -> CalendarEvent:
        body: dict[str, Any] = {}
        if "summary" in changes:
            body["summary"] = changes["summary"]
        if "description" in changes:
            body["description"] = changes["description"]
        if "location" in changes:
            body["location"] = changes["location"]
        if "start" in changes:
            body["start"] = {"dateTime": changes["start"], "timeZone": self.timezone_name}
        if "end" in changes:
            body["end"] = {"dateTime": changes["end"], "timeZone": self.timezone_name}
        if "attendees" in changes:
            body["attendees"] = [{"email": address} for address in changes["attendees"]]
        if not body:
            raise ToolError("No changes were provided.")
        try:
            item = (
                self._service.events()
                .patch(calendarId=self.calendar_id, eventId=event_id, body=body, sendUpdates="all")
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        parsed = self._parse(item)
        if parsed is None:
            raise ToolError("The event was updated but Google returned an unexpected shape.")
        return parsed

    def delete_event(self, event_id: str) -> None:
        try:
            self._service.events().delete(
                calendarId=self.calendar_id, eventId=event_id, sendUpdates="all"
            ).execute()
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc

    # ----------------------------------------------------------------- helpers
    def _parse(self, item: dict[str, Any]) -> CalendarEvent | None:
        start_info = item.get("start") or {}
        end_info = item.get("end") or {}
        all_day = "date" in start_info and "dateTime" not in start_info
        try:
            if all_day:
                tz = self._tz()
                start = datetime.fromisoformat(start_info["date"]).replace(tzinfo=tz)
                end_date = datetime.fromisoformat(end_info.get("date", start_info["date"]))
                end = (end_date + timedelta(days=1)).replace(tzinfo=tz)
            else:
                start = parse_iso(start_info.get("dateTime", ""))
                end = parse_iso(end_info.get("dateTime", ""))
        except Exception:  # noqa: BLE001
            return None
        return CalendarEvent(
            id=str(item.get("id", "")),
            summary=str(item.get("summary") or "(no title)"),
            start=start,
            end=end,
            all_day=all_day,
            attendees=[
                str(person.get("email", ""))
                for person in item.get("attendees", [])
                if person.get("email")
            ],
            description=str(item.get("description") or ""),
            location=str(item.get("location") or ""),
            html_link=str(item.get("htmlLink") or ""),
        )


def describe_events(events: list[CalendarEvent], tz) -> str:  # noqa: ANN001
    if not events:
        return "No events."
    lines = []
    for event in events:
        when = event.start.astimezone(tz)
        if event.all_day:
            lines.append(f"- {event.summary} (all day, {when.strftime('%a %d %b')})")
        else:
            end = event.end.astimezone(tz)
            lines.append(
                f"- {event.summary}: {when.strftime('%a %d %b %H:%M')}-{end.strftime('%H:%M')} "
                f"[id {event.id}]"
            )
    return "\n".join(lines)
