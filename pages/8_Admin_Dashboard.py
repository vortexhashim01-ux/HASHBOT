"""Administrator dashboard (ADMIN only).

The landing page for the single configured administrator. It summarises
accounts, AI key connection status, HASHBOT's own request telemetry, system
health and recent security events. It never shows another account's key
value, key hint, chats or Google data.
"""

from __future__ import annotations

import html

import streamlit as st

import hashbot.ui as ui
from hashbot.apis.monitoring import AdminApi
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page("Admin Dashboard", ":material/shield:", page_key="admin-dashboard", admin_only=True)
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

st.title("Admin Dashboard")
st.caption(
    "Platform overview for the configured administrator. Usage numbers are HASHBOT's own "
    "tracked telemetry, never provider billing or provider-side quota data."
)

ui.stat_strip(
    [
        ("Accounts", overview["accounts_total"], None),
        ("Active accounts", overview["accounts_active"], None),
        ("Administrators", overview["accounts_admins"], None),
        ("Disabled accounts", overview["accounts_disabled"], None),
    ]
)
ui.stat_strip(
    [
        ("Personal keys saved", overview["personal_keys_total"], None),
        ("Keys connected", overview["keys_connected"], None),
        ("Keys failed", overview["keys_failed"], None),
        ("Keys untested", overview["keys_untested"], None),
    ]
)

today = overview["today"]
rate = (
    f"{today['success_rate'] * 100:.1f}%" if today["success_rate"] is not None else "—"
)
ui.stat_strip(
    [
        ("AI requests today", today["ai_requests"], None),
        ("Successful", today["successful"], None),
        ("Failed", today["failed"], None),
        ("Success rate today", rate, None),
        ("HASHBOT blocks today", today["rate_limited"], "Rate-limit guards"),
    ]
)

if overview["last_error"]:
    last = overview["last_error"]
    st.error(
        "Latest AI request error: "
        f"{last['error_type'] or 'provider_error'} for {last['user_email']} on {last['provider']} "
        f"({_when(last['ts'])}): {last['error_message'] or 'no message recorded'}"
    )

# ----------------------------------------------------------------- providers
st.subheader("Providers at a glance")
provider_cards = []
for item in providers:
    p_today = item["today"]
    err = item["last_error"]
    primary_tag = '<span class="hb-tag">Primary</span>' if item["selected"] else ""
    state = (
        '<span class="hb-status hb-status--accent"><span class="hb-dot"></span>Selected</span>'
        if item["selected"]
        else '<span class="hb-status"><span class="hb-dot"></span>Not selected</span>'
    )
    key_state = "Configured" if item["app_key_configured"] else "Not configured"
    error_html = (
        '<p class="hb-pcard-error">Last error ('
        + html.escape(_when(err["ts"]))
        + "): "
        + html.escape(str(err["error_type"] or "provider_error"))
        + " — "
        + html.escape(str(err["error_message"] or "no message recorded")[:240])
        + "</p>"
        if err
        else ""
    )
    provider_cards.append(
        '<article class="hb-pcard">'
        '<div class="hb-pcard-head"><div>'
        f'<div class="hb-pcard-name">{html.escape(str(item["name"]))} {primary_tag}</div>'
        f'<span class="hb-mono hb-pcard-model">{html.escape(str(item["model"]))}</span>'
        f"</div>{state}</div>"
        '<dl class="hb-pcard-facts">'
        f"<div><dt>App-level key</dt><dd>{key_state}</dd></div>"
        "<div><dt>Personal keys</dt><dd>"
        f'{item["personal_key_count"]} saved ({item["keys_connected"]} connected, '
        f'{item["keys_failed"]} failed, {item["keys_untested"]} untested)</dd></div>'
        f'<div><dt>Requests today</dt><dd>{p_today["ai_requests"]}</dd></div>'
        f'<div><dt>Failed / blocked today</dt><dd>{p_today["failed"]} / {p_today["rate_limited"]}</dd></div>'
        f'<div><dt>Last request</dt><dd class="hb-mono">{html.escape(_when(item["last_request_at"]))}</dd></div>'
        f'<div><dt>Last success</dt><dd class="hb-mono">{html.escape(_when(item["last_ok_at"]))}</dd></div>'
        "</dl>"
        f"{error_html}"
        "</article>"
    )
st.markdown(
    '<div class="hb-provider-cards">' + "".join(provider_cards) + "</div>",
    unsafe_allow_html=True,
)

# ------------------------------------------------------------ health / manage
left, right = st.columns([1.1, 0.9])
with left:
    st.subheader("System health")
    worker = health["worker"]
    if worker["healthy"]:
        worker_label, worker_kind = "Background worker running", "ok"
    elif worker["status"] == "never_ran":
        worker_label, worker_kind = "Background worker has not written a heartbeat yet", "warn"
    else:
        worker_label, worker_kind = (
            f"Background worker status: {worker['status'] or 'unknown'}",
            "warn",
        )
    db_label, db_kind = (
        ("Database reachable", "ok") if health["database_ok"] else ("Database NOT reachable", "err")
    )
    with st.container(key="hb_panel_health"):
        st.markdown(
            ui.status_html(worker_label, worker_kind)
            + f' <span class="hb-mono">· last heartbeat {html.escape(_when(worker["last_beat"]))}</span>',
            unsafe_allow_html=True,
        )
        if worker.get("detail"):
            st.caption(worker["detail"][:240])
        st.markdown(
            ui.status_html(db_label, db_kind)
            + f' <span class="hb-mono">· checked {html.escape(_when(health["checked_at"]))}</span>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f"Selected provider: **{html.escape(str(health['llm_provider']))}** · "
            f"HASHBOT limits per account: **{health['limits'].per_minute}/minute**, "
            f"**{health['limits'].per_day}/day**"
        )
        st.caption(
            "App-level `.env` keys: Gemini "
            + ("configured" if health["app_keys"]["gemini"] else "missing")
            + ", Claude "
            + ("configured" if health["app_keys"]["anthropic"] else "missing")
            + ". Values are never displayed."
        )

with right:
    st.subheader("Manage")
    with st.container(key="hb_panel_manage"):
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

# -------------------------------------------------------------------- events
st.subheader("Recent security and activity events")
st.caption(
    "Newest first, across all accounts. Passwords, session tokens, API keys and Google "
    "tokens are never recorded here."
)
if not events:
    st.info("No events recorded yet.")
else:
    event_rows = []
    for event in events:
        success_badge = (
            '<span class="hb-status hb-status--ok"><span class="hb-dot"></span>yes</span>'
            if event["success"]
            else '<span class="hb-status hb-status--err"><span class="hb-dot"></span>no</span>'
        )
        event_rows.append(
            '<div class="hb-rtable-row" role="row">'
            f'<span class="hb-rtable-cell hb-rtable-cell--mono" role="cell" data-label="Time">{html.escape(_when(event["ts"]))}</span>'
            f'<span class="hb-rtable-cell" role="cell" data-label="Account">{html.escape(str(event["user_email"] or "—"))}</span>'
            f'<span class="hb-rtable-cell hb-rtable-cell--strong" role="cell" data-label="Event">{html.escape(str(event["tool"] or "—"))}</span>'
            f'<span class="hb-rtable-cell" role="cell" data-label="Summary">{html.escape(str(event["summary"] or "—"))}</span>'
            f'<span class="hb-rtable-cell" role="cell" data-label="Success">{success_badge}</span>'
            "</div>"
        )
    st.markdown(
        '<div class="hb-rtable" role="table" '
        'style="--hb-cols: 160px minmax(140px, 1fr) 130px minmax(0, 1.9fr) 76px;">'
        '<div class="hb-rtable-head" role="row">'
        '<span role="columnheader">Time</span>'
        '<span role="columnheader">Account</span>'
        '<span role="columnheader">Event</span>'
        '<span role="columnheader">Summary</span>'
        '<span role="columnheader">Success</span>'
        "</div>" + "".join(event_rows) + "</div>",
        unsafe_allow_html=True,
    )
