"""Administrator dashboard (ADMIN only).

The landing page for the single configured administrator. It summarises
accounts, AI key connection status, HASHBOT's own request telemetry, system
health and recent security events. It never shows another account's key
value, key hint, chats or Google data.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.apis.monitoring import AdminApi
from hashbot.apis.providers import PROVIDER_ORDER
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page("Admin Dashboard", "🛡️", page_key="admin-dashboard", admin_only=True)
user = ctx.user
assert user is not None
api = AdminApi(ctx.db, ctx.settings, ctx.usage)


def _go(script: str) -> None:
    try:
        st.switch_page(script)
    except Exception:  # noqa: BLE001 - page not registered in a bare test
        pass


def _when(value: str | None) -> str:
    if not value:
        return "never"
    try:
        return human_dt(parse_iso(value), ctx.settings.tz)
    except Exception:  # noqa: BLE001
        return value


try:
    overview = api.overview(user)
    providers = api.provider_overview(user)
    health = api.system_health(user)
    events = api.recent_events(user, limit=12)
except PermissionError as exc:
    st.error(str(exc))
    st.stop()

st.title("🛡️ Admin Dashboard")
st.caption(
    "Platform overview for the configured administrator. Usage numbers are HASHBOT's own "
    "tracked telemetry - never provider billing or provider-side quota data."
)

row1 = st.columns(4)
row1[0].metric("Accounts", overview["accounts_total"])
row1[1].metric("Active accounts", overview["accounts_active"])
row1[2].metric("Administrators", overview["accounts_admins"])
row1[3].metric("Disabled accounts", overview["accounts_disabled"])

today = overview["today"]
row2 = st.columns(4)
row2[0].metric("Personal keys saved", overview["personal_keys_total"])
row2[1].metric("Keys connected", overview["keys_connected"])
row2[2].metric("Keys failed / untested", f"{overview['keys_failed']} / {overview['keys_untested']}")
row2[3].metric("AI requests today", today["ai_requests"])

row3 = st.columns(4)
row3[0].metric("Successful today", today["successful"])
row3[1].metric(
    "Success rate today",
    f"{today['success_rate'] * 100:.1f}%" if today["success_rate"] is not None else "—",
)
row3[2].metric("Failed today", today["failed"])
row3[3].metric("Rate-limit blocks today", today["rate_limited"])

if overview["last_error"]:
    last = overview["last_error"]
    st.error(
        "Latest AI request error: "
        f"{last['error_type'] or 'provider_error'} for {last['user_email']} on {last['provider']} "
        f"({_when(last['ts'])}): {last['error_message'] or 'no message recorded'}"
    )

st.divider()
st.subheader("Providers at a glance")
provider_cols = st.columns(len(PROVIDER_ORDER))
for column, item in zip(provider_cols, providers):
    with column:
        with st.container(border=True, key=f"hb_admin_provider_{item['provider']}"):
            st.markdown(f"**{item['name']}**{' · selected' if item['selected'] else ''}")
            st.caption(f"Model: `{item['model']}`")
            st.markdown(
                "App-level key: "
                + ("configured" if item["app_key_configured"] else "not configured")
                + f" (`{item['app_key_env']}`)"
            )
            st.markdown(
                f"Personal keys: {item['personal_key_count']} "
                f"({item['keys_connected']} connected, {item['keys_failed']} failed, "
                f"{item['keys_untested']} untested)"
            )
            p_today = item["today"]
            st.markdown(
                f"Today: {p_today['ai_requests']} request(s), {p_today['failed']} failed, "
                f"{p_today['rate_limited']} HASHBOT block(s)"
            )
            st.caption(
                f"Last request: {_when(item['last_request_at'])} · "
                f"last success: {_when(item['last_ok_at'])}"
            )
            if item["last_error"]:
                st.caption(
                    f"Last error: {item['last_error']['error_type']} - "
                    f"{(item['last_error']['error_message'] or '')[:160]}"
                )

st.divider()
left, right = st.columns([1, 1])
with left:
    st.subheader("System health")
    worker = health["worker"]
    if worker["healthy"]:
        st.success(
            f"Background worker is running (last heartbeat {_when(worker['last_beat'])})."
        )
    elif worker["status"] == "never_ran":
        st.warning("The background worker has not written a heartbeat yet.")
    else:
        st.warning(
            f"Background worker status: {worker['status'] or 'unknown'} "
            f"(last heartbeat {_when(worker['last_beat'])})."
        )
    if worker.get("detail"):
        st.caption(worker["detail"][:240])
    st.markdown(
        f"Database: {'reachable' if health['database_ok'] else 'NOT reachable'} · "
        f"Selected provider: **{health['llm_provider']}**"
    )
    st.markdown(
        f"HASHBOT limits per account: **{health['limits'].per_minute}/minute**, "
        f"**{health['limits'].per_day}/day**"
    )
    st.markdown(
        "App-level `.env` keys: "
        f"Gemini {'configured' if health['app_keys']['gemini'] else 'missing'}, "
        f"Claude {'configured' if health['app_keys']['anthropic'] else 'missing'}"
    )
with right:
    st.subheader("Manage")
    buttons = st.columns(2)
    with buttons[0]:
        if st.button("API management & monitoring", key="admin_dash_go_api", width="stretch"):
            _go("pages/11_Admin_API_Management.py")
        if st.button("Users & accounts", key="admin_dash_go_users", width="stretch"):
            _go("pages/7_Users.py")
        if st.button("Environment & APIs", key="admin_dash_go_env", width="stretch"):
            _go("pages/4_Environment_and_APIs.py")
    with buttons[1]:
        if st.button("Settings", key="admin_dash_go_settings", width="stretch"):
            _go("pages/5_Settings.py")
        if st.button("Activity log", key="admin_dash_go_audit", width="stretch"):
            _go("pages/3_Activity_Log.py")
        if st.button("My API Configuration", key="admin_dash_go_keys", width="stretch"):
            _go("pages/10_My_API_Configuration.py")

st.divider()
st.subheader("Recent security and activity events")
st.caption(
    "Newest first, across all accounts. Passwords, session tokens, API keys and Google "
    "tokens are never recorded here."
)
if not events:
    st.info("No events recorded yet.")
else:
    st.dataframe(
        [
            {
                "Time": _when(event["ts"]),
                "Account": event["user_email"],
                "Event": event["tool"],
                "Summary": event["summary"],
                "Success": "yes" if event["success"] else "no",
            }
            for event in events
        ],
        width="stretch",
        hide_index=True,
    )
