"""Tasks page: a read-only view of the Google Sheet, with filters.

Nothing on this page can change the sheet. Editing tasks happens through chat
(where the approval gate applies), which keeps one clear place where data can
change.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import streamlit as st

import hashbot.ui as ui
from hashbot.tools.common import is_done
from hashbot.tools.errors import ToolError

# Available to both roles. Each account reads the sheet through its own Google
# connection; the destination spreadsheet is chosen by the administrator.
ctx = ui.page("Tasks", ":material/task_alt:", page_key="tasks")

st.title("Tasks")
st.caption(
    "A read-only view of the task sheet through your own Google connection. Ask HASHBOT "
    "in Chat to add, change or delete tasks."
)

if not ctx.sheets_configured:
    st.info(
        "Tasks are not set up for your account yet.\n\n"
        "1. An administrator must save the Google Sheet ID on the Settings page.\n"
        "2. Connect your own Google account on **Settings** and grant the Sheets permission.\n"
        "3. Ask the administrator to share that spreadsheet with your Google account "
        "(viewer is enough for this page; editor is needed for chat changes)."
    )
    st.stop()

sheets = ctx.sheets()
if sheets is None:
    st.warning(ctx.google_error or "Google Sheets is not available right now.")
    st.stop()

with st.spinner("Reading the sheet..."):
    try:
        rows = sheets.read_tasks(use_cache=False)
    except ToolError as exc:
        st.error(exc.message)
        st.stop()

if not rows:
    st.info(
        "The `" + ctx.settings.google_sheet_tab + "` tab has no tasks yet (or your Google "
        "account cannot see the sheet). Ask HASHBOT in the chat to add one, or add a row "
        "by hand after the administrator shares the sheet with you."
    )

# --------------------------------------------------------------------- filters
with st.container(key="hb_panel_filters"):
    left, mid, right = st.columns([1, 1, 1])
    with left:
        status_choice = st.selectbox("Status", ["Open", "Done", "All"], index=0)
    with mid:
        priorities = st.multiselect(
            "Priority", ["high", "medium", "low"], default=["high", "medium", "low"]
        )
    with right:
        due_choice = st.selectbox(
            "Due date",
            ["Any", "Overdue", "Today", "Next 7 days", "Next 30 days", "No due date"],
            index=0,
        )
    search = st.text_input("Search text", placeholder="Task, description or project...")

today = datetime.now(ctx.settings.tz).date()
week_ahead = today + timedelta(days=7)
month_ahead = today + timedelta(days=30)


def _keep(row: dict[str, str]) -> bool:
    done = is_done(row.get("status", ""))
    if status_choice == "Open" and done:
        return False
    if status_choice == "Done" and not done:
        return False
    if priorities and row.get("priority", "").lower() not in priorities:
        return False

    due_text = (row.get("due") or "").strip()
    try:
        due = date.fromisoformat(due_text[:10]) if due_text else None
    except ValueError:
        due = None

    if due_choice == "Overdue":
        if due is None or due >= today:
            return False
    elif due_choice == "Today":
        if due != today:
            return False
    elif due_choice == "Next 7 days":
        if due is None or not (today <= due <= week_ahead):
            return False
    elif due_choice == "Next 30 days":
        if due is None or not (today <= due <= month_ahead):
            return False
    elif due_choice == "No due date":
        if due is not None:
            return False

    if search:
        needle = search.strip().lower()
        haystack = " ".join(
            [row.get("task", ""), row.get("description", ""), row.get("project", "")]
        ).lower()
        if needle not in haystack:
            return False
    return True


filtered = [row for row in rows if _keep(row)]
filtered.sort(key=lambda row: (row.get("due") or "9999", row.get("priority", "")))

st.caption(f"Showing {len(filtered)} of {len(rows)} task(s).")

if not filtered:
    st.info("No tasks match those filters.")
else:
    records = []
    for row in filtered:
        status_text = str(row.get("status", "") or "").strip()
        records.append(
            {
                "title": row.get("task") or "Untitled task",
                "status": ui.Html(
                    ui.status_html(
                        status_text or "no status",
                        "ok" if is_done(status_text) else "muted",
                    )
                ),
                "detail": row.get("description") or "",
                "facts": [
                    ("Due", row.get("due") or "—"),
                    ("Priority", row.get("priority") or "—"),
                    ("Project", row.get("project") or "—"),
                    ("Task ID", row.get("id") or "—"),
                    ("Calendar event", row.get("calendar_event_id") or "—"),
                ],
            }
        )
    ui.record_list(records)
