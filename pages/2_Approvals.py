"""Approvals page: every queued HIGH-risk action, with Approve and Reject.

The code-enforced rule is simple: a HIGH action only ever exists as a row in
``pending_actions`` until a human clicks Approve here. Execution uses the
arguments frozen when the card was created.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.core.approvals import ApprovalService
from hashbot.core.timeutil import human_dt, parse_iso

# Every signed-in user sees only their own approval cards (scoped repositories).
ctx = ui.page("Approvals", ":material/verified_user:", page_key="approvals")

st.title("Approvals")
st.caption(
    "High-risk actions wait here until you approve them. Only your click runs them, "
    "and the exact details are frozen when the request was made."
)

ctx.repos.pending.expire_due()

service = ApprovalService(ctx.repos, ctx.build_registry(), ctx.settings)

tabs = st.tabs(["Pending", "Approved", "Rejected", "Expired", "All"])


def _render_action(action, *, actionable: bool) -> None:
    with st.container(border=True, key=f"approval_{action.id}"):
        when = human_dt(parse_iso(action.created_at), ctx.settings.tz)
        expires = human_dt(parse_iso(action.expires_at), ctx.settings.tz)
        st.markdown(f"**{action.tool}**")
        st.text(action.preview)
        st.caption(f"Requested {when} · expires {expires} · status: {action.status}")
        if action.result_summary:
            st.caption(f"Result: {action.result_summary}")
        if actionable:
            left, right = st.columns(2)
            with left:
                if st.button(
                    "Approve",
                    key=f"approve_{action.id}",
                    type="primary",
                    width="stretch",
                ):
                    outcome = service.execute(action.id)
                    if outcome.ok:
                        st.success(outcome.message)
                    else:
                        st.error(outcome.message)
                    st.rerun()
            with right:
                if st.button(
                    "Reject",
                    key=f"reject_{action.id}",
                    type="secondary",
                    width="stretch",
                ):
                    service.reject(action.id)
                    st.info("Rejected. Nothing was changed.")
                    st.rerun()


def _list(statuses: list[str] | None, *, actionable: bool, empty: str) -> None:
    actions = ctx.repos.pending.list(statuses=statuses, limit=200)
    if not actions:
        st.info(empty)
        return
    for action in actions:
        _render_action(action, actionable=actionable)


with tabs[0]:
    _list(
        ["pending"],
        actionable=True,
        empty="Nothing is waiting for approval. High-risk requests will appear here.",
    )
with tabs[1]:
    _list(["approved"], actionable=False, empty="No approved actions yet.")
with tabs[2]:
    _list(["rejected"], actionable=False, empty="No rejected actions yet.")
with tabs[3]:
    _list(["expired"], actionable=False, empty="No expired actions yet.")
with tabs[4]:
    _list(None, actionable=False, empty="No actions have been recorded yet.")

st.divider()
st.caption(
    "Pending actions expire after 30 minutes. Approving is atomic and idempotent: "
    "a double click or a second browser tab can never run the action twice."
)
