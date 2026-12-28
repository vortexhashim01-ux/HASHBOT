"""Activity Log page: every tool call, with secrets scrubbed.

The audit log stores a short argument summary and a short result summary, never
full secrets. This page is the human-readable view of that table.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.core.timeutil import human_dt, parse_iso

# Administrator-only. The log is cross-user, but never contains passwords,
# session tokens or Google OAuth tokens.
ctx = ui.page("Activity Log", ":material/history:", page_key="activity-log", admin_only=True)

st.title("Activity Log")
st.caption(
    "Every tool call and security event is recorded with an arguments summary, a result "
    "summary and whether it succeeded. Secrets are removed before anything is written."
)

emails = {user.id: user.email for user in ctx.store.list_users()}
entries = ctx.repos.audit.recent(limit=500, all_users=True)
if not entries:
    st.info("No tool calls yet. Use the chat and this page will fill up.")
    st.stop()

tools = sorted({entry.tool for entry in entries})
with st.container(key="hb_panel_filters"):
    left, right = st.columns([2, 1])
    with left:
        chosen = st.multiselect("Filter by tool", tools, default=tools)
    with right:
        only_failures = st.checkbox("Only failures", value=False)

selected = [
    entry
    for entry in entries
    if entry.tool in chosen and (entry.success or not only_failures)
]

st.caption(f"Showing {len(selected)} of {len(entries)} entries (newest first).")

if not selected:
    st.info("Nothing matches those filters.")
else:
    ui.record_list(
        [
            {
                "title": entry.tool,
                "meta": [
                    ui.mono(human_dt(parse_iso(entry.ts), ctx.settings.tz)),
                    emails.get(entry.user_id, entry.user_id or "legacy"),
                ],
                "status": ui.Html(
                    ui.status_html("yes", "ok")
                    if entry.success
                    else ui.status_html("no", "err")
                ),
                "facts": [
                    ("Arguments", entry.args_summary or "—"),
                    ("Result", entry.result_summary or "—"),
                    (
                        "Duration",
                        f"{entry.duration_ms} ms"
                        if entry.duration_ms is not None
                        else "—",
                    ),
                ],
            }
            for entry in selected
        ]
    )

with st.expander("Data controls"):
    st.caption(
        "Clearing the audit log removes the tool-call history only. Conversations, "
        "approvals, notes and reminders are kept."
    )
    confirm = st.checkbox("I want to clear the whole audit log", key="confirm_clear_audit")
    if st.button("Clear audit log", disabled=not confirm):
        ctx.repos.audit.clear(all_users=True)
        st.success("Audit log cleared.")
        st.rerun()
