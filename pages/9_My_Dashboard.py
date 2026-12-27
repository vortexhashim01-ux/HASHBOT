"""Personal dashboard for a normal USER account.

Shows only the signed-in user's own key status, own HASHBOT-tracked request
usage, own approvals and own Google connection. There is nothing admin-related
on this page.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.apis.providers import PROVIDER_ORDER, get_provider
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page("Dashboard", "🏠", page_key="dashboard", user_only=True)
user = ctx.user
assert user is not None

st.title(f"🏠 Welcome back, {user.name}")
st.caption(
    "This is your private HASHBOT dashboard. Everything here belongs to your account only."
)

credential = ctx.credential_info()
statuses = ctx.api_keys.statuses(user.id)
limits = credential["limits"]
today_requests = ctx.usage.count_today_for(user_id=user.id, tz=ctx.settings.tz)
configured_keys = sum(1 for item in statuses.values() if item.configured)
connected_keys = sum(
    1 for item in statuses.values() if item.configured and item.status == "connected"
)
pending = ui.pending_count(ctx)

top = st.columns(4)
top[0].metric("Personal API keys", f"{configured_keys} saved")
top[1].metric("Keys connected", f"{connected_keys} of {configured_keys}" if configured_keys else "None yet")
top[2].metric("HASHBOT AI requests today", f"{today_requests} / {limits.per_day}")
top[3].metric("Actions waiting for approval", pending)

if pending:
    st.warning(f"{pending} action(s) are waiting for your approval.")
    if st.button("Review approvals", key="dashboard_open_approvals"):
        try:
            st.switch_page("pages/2_Approvals.py")
        except Exception:  # noqa: BLE001
            pass

st.divider()
left, right = st.columns([1.15, 1])

with left:
    st.subheader("Your AI key")
    if credential["configured"]:
        st.success(
            f"Ready: {credential['provider_name']} (`{credential['model']}`) via "
            f"{credential['key_source_label'].lower()}."
        )
        if credential["fallback_note"]:
            st.info(credential["fallback_note"])
        st.caption(
            f"HASHBOT limits for your account: {limits.per_minute} request(s) per minute and "
            f"{limits.per_day} request(s) per day. These are HASHBOT's own guards, not your "
            "provider's quota."
        )
    else:
        st.warning(credential["error"] or ctx.missing_llm_message())
    for name in PROVIDER_ORDER:
        info = get_provider(name)
        item = statuses[name]
        if item.configured:
            st.markdown(
                f"**{info.name}:** {item.label} · saved key ••••{item.hint}"
            )
        else:
            st.markdown(f"**{info.name}:** not configured")
    ui.api_configuration_link("Manage my API keys", key="dashboard_open_api_keys")

with right:
    st.subheader("Your Google connection")
    connection = ctx.google_connection()
    if connection.connected:
        st.success(f"Connected as {connection.account_email or 'your Google account'}.")
        st.caption(
            "Tasks, Calendar and email tools use this connection. You can change inbox "
            "access or reconnect on Settings."
        )
    else:
        st.info("No Google account connected yet. Chat works without it.")
    if st.button("Open Settings", key="dashboard_open_settings"):
        try:
            st.switch_page("pages/5_Settings.py")
        except Exception:  # noqa: BLE001
            pass

st.divider()
st.subheader("Your recent AI requests")
st.caption(
    "HASHBOT's own record of model calls made with your account. It is not provider billing, "
    "and connection tests / blocked attempts do not count towards your limits."
)
events = ctx.usage.recent(limit=12, user_id=user.id)
if not events:
    st.info("No AI requests yet. Open **Chat** and send a message.")
else:
    table = [
        {
            "Time": human_dt(parse_iso(event.ts), ctx.settings.tz),
            "Provider": event.provider,
            "Model": event.model,
            "Where": event.source,
            "Status": event.status,
            "Latency (ms)": event.latency_ms,
            "Tokens in": event.input_tokens,
            "Tokens out": event.output_tokens,
            "Error": event.error_message or "—",
        }
        for event in events
    ]
    st.dataframe(table, width="stretch", hide_index=True)

st.divider()
st.caption(
    "Privacy: your conversations, approvals, notes, Google connection and personal API keys "
    "belong to your account. The administrator can manage accounts and see HASHBOT's usage "
    "counters, but cannot read your key values or use your key."
)
