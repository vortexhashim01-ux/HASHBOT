"""Replies page: what people wrote back, what HASHBOT did, and what it held.

Safe, routine replies are answered inside the original Gmail thread. Anything
involving money, complaints, legal, a negative tone or an unknown sender is
turned into an approval card instead, so the answer still waits for your click.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.core.auto_reply import auto_sent_today
from hashbot.core.timeutil import human_dt, parse_iso
from hashbot.tools.errors import ToolError

# Replies are read from this user's own Gmail account only.
ctx = ui.page("Replies", ":material/mark_email_read:", page_key="replies")

st.title("Replies")
st.caption(
    "When someone answers an email HASHBOT sent, HASHBOT reads the reply, judges it and "
    "either answers it in the same thread or holds it for your approval."
)

if not ctx.has_llm_key():
    st.warning(
        "Replies cannot be read or answered until you have a usable AI key of your own. "
        "Open **My API Configuration**, save your key and click **Test Connection**."
    )
    ui.api_configuration_link("Open My API Configuration", key="replies_open_api_config")

mode = ctx.settings.auto_reply_mode
read_on = ctx.settings.gmail_read_enabled
read_ready = ctx.gmail_read_available
mode_text = {
    "auto": "answers routine replies by itself; holds risky ones",
    "approve": "holds every reply for your approval",
    "off": "turned off",
}.get(mode, mode)

if not read_on:
    st.warning(
        "Inbox reading is off, so replies cannot be seen. Turn on **Allow HASHBOT to read my "
        "inbox** on the Settings page, then use **Connect Google** on Settings so the read "
        "permission is granted."
    )
elif not read_ready:
    st.warning(
        "Inbox reading is switched on, but Google has not granted the permission yet. Open "
        "**Settings** and use **Reconnect Google** once. Your Gmail sending tools keep "
        "working in the meantime."
    )
elif not ctx.auto_reply_enabled:
    st.info(
        "Auto-reply needs your Google account to be connected with inbox reading. Open "
        "**Settings** and reconnect Google if you changed the read setting."
    )
else:
    st.info(f"Reply mode: **{mode}** - {mode_text}.")
    if mode == "auto":
        st.caption(
            "Held on purpose: money, complaints, legal, personal or negative replies, "
            "first-time senders, and anything past the daily cap of "
            f"{ctx.settings.auto_reply_daily_cap}."
        )

auto_today = auto_sent_today(ctx.repos, ctx.settings)
recent = ctx.repos.replies.recent(100)
can_check = ctx.auto_reply_enabled and read_ready

left, right = st.columns([2, 1])
with left:
    check = st.button(
        "Check for replies now",
        type="primary",
        width="stretch",
        disabled=not can_check,
        help="Runs the same check the background worker runs every few minutes.",
    )
with right:
    ui.stat_strip([("Answered automatically today", auto_today, None)])

if check:
    from hashbot.worker.jobs import check_replies

    with st.spinner("Reading the inbox..."):
        try:
            st.session_state["reply_check_flash"] = (
                "success",
                check_replies(ctx.settings, ctx.repos, ctx=ctx),
            )
        except ToolError as exc:
            st.session_state["reply_check_flash"] = ("error", exc.message)
        except Exception as exc:  # noqa: BLE001 - never show a raw traceback
            st.session_state["reply_check_flash"] = (
                "error",
                f"The inbox check failed: {str(exc)[:300]}",
            )
    st.rerun()

flash = st.session_state.pop("reply_check_flash", None)
if flash:
    kind, text = flash
    (st.success if kind == "success" else st.error)(text)

if not recent:
    st.info("No replies yet. This page fills in after someone answers an email HASHBOT sent.")
    st.stop()

st.subheader(f"Latest replies ({len(recent)})")

BADGES = {
    "auto_sent": "Answered automatically",
    "held": "Waiting for your approval",
    "failed": "Could not answer",
    "skipped": "Skipped",
}

for reply in recent:
    when = human_dt(parse_iso(reply.seen_at), ctx.settings.tz)
    badge = BADGES.get(reply.decision, reply.decision)
    heading = f"{badge} · {reply.from_addr} · {reply.subject or '(no subject)'} · {when}"
    with st.expander(heading):
        st.caption(
            f"Tone: {reply.tone} · Topic: {reply.category} · {reply.reason or 'no reason recorded'}"
        )
        st.markdown("**They wrote**")
        st.text(reply.body[:4000] or "(empty message)")
        if reply.reply_body:
            label = (
                "**HASHBOT answered**"
                if reply.decision == "auto_sent"
                else "**Drafted answer**"
            )
            st.markdown(label)
            st.text(reply.reply_body[:4000])
        if reply.decision == "held":
            st.warning(
                "This answer has not been sent. Approve or reject it on the Approvals page."
            )
            if reply.action_id:
                st.page_link(
                    "pages/2_Approvals.py",
                    label="Open Approvals",
                    icon=":material/verified_user:",
                )
        elif reply.decision == "auto_sent":
            st.caption("Sent inside the original thread. Nothing else to do.")
        elif reply.decision == "failed":
            if st.button(
                "Try this reply again",
                key=f"retry_reply_{reply.id}",
                help="Forgets this attempt so the next inbox check reads it again.",
            ):
                ctx.repos.replies.forget(reply.message_id)
                st.session_state["reply_check_flash"] = (
                    "success",
                    "Forgotten. The next check will read that email again.",
                )
                st.rerun()
