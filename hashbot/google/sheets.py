"""Google Sheets access with a short-lived cache.

The whole tab is read in one batch call (``get_all_values``) and cached for a
few seconds, because reading cell by cell burns through Google's quota and is
slow. Rows are always located by their short ``ID`` value, never by row number,
so sorting the sheet by hand cannot break anything.
"""

from __future__ import annotations

import time
from typing import Any

import gspread
from google.oauth2.credentials import Credentials

from hashbot.tools.errors import ToolError

HEADERS: list[str] = [
    "ID",
    "Task",
    "Description",
    "Due",
    "Priority",
    "Status",
    "Project",
    "Created",
    "Updated",
    "CalendarEventID",
]

FIELD_TO_HEADER: dict[str, str] = {
    "id": "ID",
    "task": "Task",
    "description": "Description",
    "due": "Due",
    "priority": "Priority",
    "status": "Status",
    "project": "Project",
    "created": "Created",
    "updated": "Updated",
    "calendar_event_id": "CalendarEventID",
}

CACHE_TTL_SECONDS = 5.0
_CACHE: dict[tuple[str, str], tuple[float, list[dict[str, str]]]] = {}


def _friendly_error(exc: Exception) -> ToolError:
    text = str(exc)
    if "429" in text or "Quota exceeded" in text or "rateLimit" in text:
        return ToolError("Google is rate-limiting requests. Wait a minute and try again.")
    if "404" in text:
        return ToolError(
            "That spreadsheet or tab was not found. Ask an administrator to check "
            "GOOGLE_SHEET_ID and GOOGLE_SHEET_TAB."
        )
    if "403" in text:
        return ToolError(
            "Google refused access to the sheet. Make sure the signed-in account can edit it."
        )
    return ToolError(f"Google Sheets error: {text[:300]}")


class SheetsClient:
    def __init__(self, credentials: Credentials, sheet_id: str, tab: str = "Tasks") -> None:
        if not sheet_id:
            raise ToolError(
                "GOOGLE_SHEET_ID is not set. Ask an administrator to add the spreadsheet "
                "ID to .env or the Settings page."
            )
        self.sheet_id = sheet_id
        self.tab = tab or "Tasks"
        self._gspread = gspread.authorize(credentials)
        self._worksheet_obj: gspread.Worksheet | None = None

    # ---------------------------------------------------------------- plumbing
    def _worksheet(self, *, create: bool = True) -> gspread.Worksheet:
        if self._worksheet_obj is not None:
            return self._worksheet_obj
        try:
            spreadsheet = self._gspread.open_by_key(self.sheet_id)
            try:
                worksheet = spreadsheet.worksheet(self.tab)
            except gspread.WorksheetNotFound:
                if not create:
                    raise ToolError(f"The tab '{self.tab}' does not exist in that spreadsheet.")
                worksheet = spreadsheet.add_worksheet(
                    title=self.tab, rows=1000, cols=len(HEADERS)
                )
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        self._worksheet_obj = worksheet
        return worksheet

    def _invalidate(self) -> None:
        _CACHE.pop((self.sheet_id, self.tab), None)

    def _raw_values(self) -> list[list[str]]:
        try:
            values = self._worksheet().get_all_values()
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc

        if not values:
            try:
                self._worksheet().append_row(HEADERS, value_input_option="RAW")
            except Exception as exc:  # noqa: BLE001
                raise _friendly_error(exc) from exc
            return []
        return values

    def ensure_header(self) -> list[str]:
        values = self._raw_values()
        return values[0] if values else HEADERS

    # ------------------------------------------------------------------- reads
    def read_tasks(self, *, use_cache: bool = True) -> list[dict[str, str]]:
        key = (self.sheet_id, self.tab)
        now = time.monotonic()
        if use_cache and key in _CACHE:
            cached_at, rows = _CACHE[key]
            if now - cached_at < CACHE_TTL_SECONDS:
                return [dict(row) for row in rows]

        values = self._raw_values()
        if len(values) < 2:
            _CACHE[key] = (now, [])
            return []

        header = [cell.strip() for cell in values[0]]
        canonical = {header_name.lower(): index for index, header_name in enumerate(header)}
        rows: list[dict[str, str]] = []
        for offset, raw in enumerate(values[1:], start=2):
            if not any(str(cell).strip() for cell in raw):
                continue
            record: dict[str, str] = {"_row": str(offset)}
            for field, display in FIELD_TO_HEADER.items():
                index = canonical.get(display.lower())
                record[field] = str(raw[index]).strip() if index is not None and index < len(raw) else ""
            rows.append(record)
        _CACHE[key] = (now, rows)
        return [dict(row) for row in rows]

    def find_by_id(self, task_id: str) -> dict[str, str] | None:
        wanted = (task_id or "").strip().upper()
        for row in self.read_tasks(use_cache=False):
            if row.get("id", "").upper() == wanted:
                return row
        return None

    # ------------------------------------------------------------------ writes
    def append_task(self, record: dict[str, str]) -> dict[str, str]:
        header = self.ensure_header()
        row = ["" for _ in header]
        for field, display in FIELD_TO_HEADER.items():
            if display in header:
                row[header.index(display)] = str(record.get(field, ""))
        try:
            self._worksheet().append_row(row, value_input_option="USER_ENTERED")
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        self._invalidate()
        return record

    def update_task(self, task_id: str, changes: dict[str, str]) -> dict[str, str]:
        existing = self.find_by_id(task_id)
        if existing is None:
            raise ToolError(f"No task with ID {task_id}.")
        header = self.ensure_header()
        for field, value in changes.items():
            display = FIELD_TO_HEADER.get(field)
            if display is None or display not in header:
                continue
            column = header.index(display) + 1
            try:
                self._worksheet().update_cell(int(existing["_row"]), column, str(value))
            except Exception as exc:  # noqa: BLE001
                raise _friendly_error(exc) from exc
        self._invalidate()
        updated = self.find_by_id(task_id)
        return updated or existing

    def delete_tasks(self, task_ids: list[str]) -> list[dict[str, str]]:
        """Delete the given task IDs; returns the rows that were removed."""
        wanted = {str(task_id).strip().upper() for task_id in task_ids if str(task_id).strip()}
        rows = [row for row in self.read_tasks(use_cache=False) if row.get("id", "").upper() in wanted]
        if not rows:
            raise ToolError("None of those task IDs exist (they may already be deleted).")
        # Delete from the bottom up so earlier row numbers stay valid.
        for row in sorted(rows, key=lambda item: int(item["_row"]), reverse=True):
            try:
                self._worksheet().delete_rows(int(row["_row"]))
            except Exception as exc:  # noqa: BLE001
                raise _friendly_error(exc) from exc
        self._invalidate()
        return rows


def format_task_table(rows: list[dict[str, str]]) -> str:
    """Compact text table for the LLM (and the Tasks page uses a real table)."""
    if not rows:
        return "No matching tasks."
    lines = ["ID | Task | Due | Priority | Status | Project"]
    for row in rows:
        lines.append(
            " | ".join(
                [
                    row.get("id", ""),
                    row.get("task", ""),
                    row.get("due", "") or "-",
                    row.get("priority", "") or "-",
                    row.get("status", "") or "-",
                    row.get("project", "") or "-",
                ]
            )
        )
    return "\n".join(lines)


def as_json_rows(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Strip the internal sheet-row marker before showing rows to the LLM."""
    return [{key: value for key, value in row.items() if key != "_row"} for row in rows]
