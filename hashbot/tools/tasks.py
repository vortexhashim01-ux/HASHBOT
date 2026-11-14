"""Google Sheets task tools.

Risk levels:
* list_tasks ................ READ
* add/update/complete ....... LOW  (small, easy to undo)
* delete_task ............... HIGH (always: deleting rows is hard to undo)

``delete_task`` resolves the exact rows in ``prepare`` so the approval card shows
precisely what will be deleted, and execution uses only those frozen IDs.
"""

from __future__ import annotations

from typing import Any

from hashbot.config.settings import Settings
from hashbot.core.models import ToolResult
from hashbot.core.timeutil import utc_iso
from hashbot.google.sheets import SheetsClient, format_task_table
from hashbot.tools.common import (
    is_done,
    new_task_id,
    normalize_due,
    optional_text,
    require_text,
    resolve_tasks,
    task_line,
)
from hashbot.tools.errors import ToolError
from hashbot.tools.registry import PreparedAction, ToolSpec

PRIORITIES = ("low", "medium", "high")


def _clean_priority(value: object) -> str:
    text = optional_text(value).lower() or "medium"
    if text not in PRIORITIES:
        raise ToolError("Priority must be low, medium or high.")
    return text


def _clean_status(value: object) -> str:
    text = optional_text(value).lower() or "open"
    if text in {"done", "completed", "complete"}:
        return "done"
    if text in {"open", "todo", "in progress", "in_progress"}:
        return "open"
    raise ToolError("Status must be open or done.")


def _matches_status(row: dict[str, str], wanted: str) -> bool:
    if wanted == "all":
        return True
    done = is_done(row.get("status", ""))
    return done if wanted == "done" else not done


def build_task_tools(sheets: SheetsClient, settings: Settings) -> list[ToolSpec]:
    def list_tasks(arguments: dict[str, Any]) -> ToolResult:
        rows = sheets.read_tasks()
        status = optional_text(arguments.get("status")).lower() or "open"
        if status not in {"open", "done", "all"}:
            raise ToolError("status must be open, done or all.")
        priority = optional_text(arguments.get("priority")).lower()
        text = optional_text(arguments.get("text")).lower()
        due_from = normalize_due(arguments.get("due_from"), settings) if arguments.get("due_from") else ""
        due_to = normalize_due(arguments.get("due_to"), settings) if arguments.get("due_to") else ""

        filtered: list[dict[str, str]] = []
        for row in rows:
            if not _matches_status(row, status):
                continue
            if priority and row.get("priority", "").lower() != priority:
                continue
            due = row.get("due", "")
            if due_from and (not due or due < due_from):
                continue
            if due_to and (not due or due > due_to):
                continue
            if text and not (
                text in row.get("task", "").lower()
                or text in row.get("description", "").lower()
                or text in row.get("project", "").lower()
            ):
                continue
            filtered.append(row)

        filtered.sort(key=lambda row: (row.get("due") or "9999", row.get("priority", "")))
        table = format_task_table(filtered)
        return ToolResult.success(
            f"{len(filtered)} task(s) found.\n{table}",
            summary=f"list_tasks -> {len(filtered)} rows",
            data={"count": len(filtered)},
        )

    def add_task(arguments: dict[str, Any]) -> ToolResult:
        title = require_text(arguments.get("task") or arguments.get("title"), "task")
        due = normalize_due(arguments.get("due"), settings)
        now = utc_iso()
        record = {
            "id": new_task_id(),
            "task": title,
            "description": optional_text(arguments.get("description")),
            "due": due,
            "priority": _clean_priority(arguments.get("priority")),
            "status": "open",
            "project": optional_text(arguments.get("project")),
            "created": now,
            "updated": now,
            "calendar_event_id": "",
        }
        sheets.append_task(record)
        return ToolResult.success(
            f"Added task {record['id']}: {title}"
            + (f" (due {due})" if due else "")
            + f", priority {record['priority']}.",
            summary=f"add_task {record['id']}: {title}",
            data={"id": record["id"]},
        )

    def update_task(arguments: dict[str, Any]) -> ToolResult:
        task_id = require_text(arguments.get("task_id"), "task_id")
        changes: dict[str, str] = {}
        if arguments.get("task") is not None:
            changes["task"] = require_text(arguments.get("task"), "task")
        if arguments.get("description") is not None:
            changes["description"] = optional_text(arguments.get("description"))
        if arguments.get("due") is not None:
            changes["due"] = normalize_due(arguments.get("due"), settings)
        if arguments.get("priority") is not None:
            changes["priority"] = _clean_priority(arguments.get("priority"))
        if arguments.get("status") is not None:
            changes["status"] = _clean_status(arguments.get("status"))
        if arguments.get("project") is not None:
            changes["project"] = optional_text(arguments.get("project"))
        if not changes:
            raise ToolError("No changes were provided.")
        changes["updated"] = utc_iso()
        updated = sheets.update_task(task_id, changes)
        return ToolResult.success(
            f"Updated task {task_id}: {task_line(updated)}",
            summary=f"update_task {task_id}",
        )

    def complete_task(arguments: dict[str, Any]) -> ToolResult:
        rows = sheets.read_tasks(use_cache=False)
        matches = resolve_tasks(
            rows,
            task_id=arguments.get("task_id"),
            query=arguments.get("query"),
        )
        row = matches[0]
        if is_done(row.get("status", "")):
            return ToolResult.success(
                f"Task {row['id']} is already done.", summary=f"already done {row['id']}"
            )
        updated = sheets.update_task(row["id"], {"status": "done", "updated": utc_iso()})
        return ToolResult.success(
            f"Marked task {row['id']} as done: {updated.get('task', '')}",
            summary=f"complete_task {row['id']}",
        )

    def delete_task_prepare(arguments: dict[str, Any]) -> PreparedAction:
        rows = sheets.read_tasks(use_cache=False)
        ids = [str(item) for item in (arguments.get("task_ids") or []) if str(item).strip()]
        if ids:
            targets = [row for row in rows if row.get("id", "").upper() in {i.upper() for i in ids}]
            missing = [i for i in ids if i.upper() not in {row.get("id", "").upper() for row in targets}]
            if missing:
                raise ToolError(f"These task IDs do not exist: {', '.join(missing)}.")
        elif arguments.get("completed_only"):
            targets = [row for row in rows if is_done(row.get("status", ""))]
        else:
            targets = resolve_tasks(rows, query=arguments.get("query"))

        if not targets:
            raise ToolError("There are no matching tasks to delete.")

        targets.sort(key=lambda row: row.get("task", "").lower())
        listing = "\n".join(f"- {task_line(row)}" for row in targets)
        preview = (
            f"Delete {len(targets)} task(s) from the Google Sheet:\n\n{listing}\n\n"
            "This cannot be undone."
        )
        frozen = {
            "tasks": [
                {
                    "id": row["id"],
                    "task": row.get("task", ""),
                    "due": row.get("due", ""),
                    "status": row.get("status", ""),
                }
                for row in targets
            ],
            "ids": [row["id"] for row in targets],
        }
        return PreparedAction(preview=preview, arguments=frozen)

    def delete_task(arguments: dict[str, Any]) -> ToolResult:
        ids = [str(item) for item in (arguments.get("ids") or []) if str(item).strip()]
        if not ids:
            raise ToolError("No frozen task IDs were provided; ask the user again.")
        removed = sheets.delete_tasks(ids)
        names = ", ".join(f"{row['id']} ({row.get('task', '')})" for row in removed)
        return ToolResult.success(
            f"Deleted {len(removed)} task(s): {names}",
            summary=f"delete_task removed {len(removed)} rows",
            data={"deleted": [row["id"] for row in removed]},
        )

    return [
        ToolSpec(
            name="list_tasks",
            description=(
                "List tasks from the user's Google Sheet. Filter by status (open/done/all), "
                "priority, due-date range or free text. Returns IDs used by other task tools."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "enum": ["open", "done", "all"]},
                    "priority": {"type": "string", "enum": list(PRIORITIES)},
                    "due_from": {"type": "string", "description": "ISO date (inclusive)."},
                    "due_to": {"type": "string", "description": "ISO date (inclusive)."},
                    "text": {"type": "string", "description": "Substring to match."},
                },
            },
            func=list_tasks,
            risk="READ",
            service="sheets",
            read_only=True,
        ),
        ToolSpec(
            name="add_task",
            description="Add one task to the Google Sheet.",
            input_schema={
                "type": "object",
                "properties": {
                    "task": {"type": "string", "description": "Short task title."},
                    "description": {"type": "string"},
                    "due": {"type": "string", "description": "ISO date or timestamp."},
                    "priority": {"type": "string", "enum": list(PRIORITIES)},
                    "project": {"type": "string"},
                },
                "required": ["task"],
            },
            func=add_task,
            risk="LOW",
            service="sheets",
        ),
        ToolSpec(
            name="update_task",
            description="Change fields of one task, identified by its ID.",
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "task": {"type": "string"},
                    "description": {"type": "string"},
                    "due": {"type": "string"},
                    "priority": {"type": "string", "enum": list(PRIORITIES)},
                    "status": {"type": "string", "enum": ["open", "done"]},
                    "project": {"type": "string"},
                },
                "required": ["task_id"],
            },
            func=update_task,
            risk="LOW",
            service="sheets",
        ),
        ToolSpec(
            name="complete_task",
            description=(
                "Mark a task done. Give either its ID, or a short phrase that matches exactly one task."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "query": {"type": "string"},
                },
            },
            func=complete_task,
            risk="LOW",
            service="sheets",
        ),
        ToolSpec(
            name="delete_task",
            description=(
                "Delete tasks permanently. Always needs the user's approval. Use task_ids, "
                "completed_only=true to delete all completed tasks, or a query matching one task."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "task_ids": {"type": "array", "items": {"type": "string"}},
                    "query": {"type": "string"},
                    "completed_only": {"type": "boolean"},
                },
            },
            func=delete_task,
            risk="HIGH",
            service="sheets",
            prepare=delete_task_prepare,
        ),
    ]
