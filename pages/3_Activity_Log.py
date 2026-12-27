"""Activity Log page: every tool call, with secrets scrubbed.

The audit log stores a short argument summary and a short result summary, never
full secrets. This page is the human-readable view of that table.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

import hashbot.ui as ui
from hashbot.core.timeutil import human_dt, parse_iso

# Administrator-only. The log is cross-user, but never contains passwords,
# session tokens or Google OAuth tokens.
ctx = ui.page("Activity Log", "📜", page_key="activity-log", admin_only=True)

st.title("📜 Activity Log")
st.caption(
    "Every tool call and security event is recorded with its arguments summary, result "
    "summary, and whether it succeeded. Secrets are removed before anything is written."
)

emails = {user.id: user.email for user in ctx.store.list_users()}
entries = ctx.repos.audit.recent(limit=500, all_users=True)
if not entries:
    st.info("No tool calls yet. Use the chat and this page will fill up.")
    st.stop()

tools = sorted({entry.tool for entry in entries})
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

table = [
    {
        "Time": human_dt(parse_iso(entry.ts), ctx.settings.tz),
        "User": emails.get(entry.user_id, entry.user_id or "legacy"),
        "Tool": entry.tool,
        "Arguments": entry.args_summary,
        "Result": entry.result_summary,
        "Success": "yes" if entry.success else "no",
        "Duration (ms)": entry.duration_ms,
    }
    for entry in selected
]
if table:
    # A column with ints and blanks is an object dtype, which pyarrow refuses to
    # convert and Streamlit reports as a traceback. Int64 keeps it numeric.
    frame = pd.DataFrame(table)
    frame["Duration (ms)"] = frame["Duration (ms)"].astype("Int64")
    st.dataframe(frame, width="stretch", hide_index=True)
else:
    st.info("Nothing matches those filters.")

st.divider()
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
