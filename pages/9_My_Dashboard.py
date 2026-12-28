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

ctx = ui.page("Dashboard", ":material/home:", page_key="dashboard", user_only=True)
user = ctx.user
assert user is not None


def _provider_name(value: str | None) -> str:
    try:
        return get_provider(value or "").name
    except Exception:  # noqa: BLE001 - unknown/legacy provider key
        return value or "—"

st.title("Dashboard")
st.caption(
    f"Welcome back, {user.name}. Everything on this page belongs to your account only."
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

ui.stat_strip(
    [
        ("Personal API keys", f"{configured_keys} saved", None),
        (
            "Keys connected",
            f"{connected_keys} of {configured_keys}" if configured_keys else "None yet",
            None,
        ),
        ("AI requests today", f"{today_requests} / {limits.per_day}", "HASHBOT daily limit"),
        ("Waiting for approval", pending, "High-risk actions"),
    ]
)

if pending:
    st.warning(f"{pending} action(s) are waiting for your approval.")
    if st.button("Review approvals", key="dashboard_open_approvals"):
        try:
            st.switch_page("pages/2_Approvals.py")
        except Exception:  # noqa: BLE001
            pass

left, right = st.columns([1.15, 1])

with left:
    st.subheader("Your AI key")
    with st.container(key="hb_panel_ai_key"):
        if credential["configured"]:
            st.markdown(
                ui.status_html(
                    f"Ready with {credential['provider_name']}", "ok"
                )
                + f' <span class="hb-mono">{credential["model"]}</span>',
                unsafe_allow_html=True,
            )
            st.caption(
                f"Using {credential['key_source_label'].lower()} for your own chat and "
                "automatic email replies."
            )
            if credential["fallback_note"]:
                st.info(credential["fallback_note"])
        else:
            st.markdown(ui.status_html("No usable AI key yet", "warn"), unsafe_allow_html=True)
            st.caption(credential["error"] or ctx.missing_llm_message())

        for name in PROVIDER_ORDER:
            info = get_provider(name)
            item = statuses[name]
            if item.configured:
                kind = {
                    "connected": "ok",
                    "failed": "err",
                    "untested": "warn",
                }.get(item.status, "muted")
                line = f"{info.name} · {item.label} · saved key ••••{item.hint}"
            else:
                kind = "muted"
                line = f"{info.name} · not configured"
            st.markdown(ui.status_html(line, kind), unsafe_allow_html=True)

        st.caption(
            f"HASHBOT limits for your account: {limits.per_minute} request(s) per minute and "
            f"{limits.per_day} request(s) per day. These are HASHBOT's own guards, not your "
            "provider's quota."
        )
        ui.api_configuration_link(
            "Manage my API keys",
            key="dashboard_open_api_keys",
            primary=not credential["configured"],
        )

with right:
    st.subheader("Your Google connection")
    with st.container(key="hb_panel_google"):
        connection = ctx.google_connection()
        if connection.connected:
            st.markdown(
                ui.status_html(
                    f"Connected as {connection.account_email or 'your Google account'}", "ok"
                ),
                unsafe_allow_html=True,
            )
            st.caption(
                "Tasks, Calendar and email tools use this connection. You can change inbox "
                "access or reconnect on Settings."
            )
        else:
            st.markdown(ui.status_html("No Google account connected", "muted"), unsafe_allow_html=True)
            st.caption("Chat works without it. Connect Google on Settings to switch on Tasks, Calendar and email tools.")
        if st.button("Open Settings", key="dashboard_open_settings"):
            try:
                st.switch_page("pages/5_Settings.py")
            except Exception:  # noqa: BLE001
                pass

st.subheader("Your recent AI requests")
st.caption(
    "HASHBOT's own record of model calls made with your account. It is not provider billing, "
    "and connection tests / blocked attempts do not count towards your limits."
)
events = ctx.usage.recent(limit=12, user_id=user.id)
if not events:
    st.info("No AI requests yet. Open **Chat** and send a message.")
else:
    event_tones = {"ok": "ok", "error": "err", "rate_limited": "warn", "cancelled": "muted"}
    ui.record_list(
        [
            {
                "title": f"{_provider_name(event.provider)} · {event.model}",
                "meta": [ui.mono(human_dt(parse_iso(event.ts), ctx.settings.tz))],
                "status": ui.Html(
                    ui.status_html(event.status, event_tones.get(event.status, "muted"))
                ),
                "facts": [
                    ("Where", event.source),
                    (
                        "Latency",
                        f"{event.latency_ms} ms" if event.latency_ms is not None else "—",
                    ),
                    ("Tokens in", event.input_tokens),
                    ("Tokens out", event.output_tokens),
                    ("Error", event.error_message or "—"),
                ],
            }
            for event in events
        ]
    )

st.caption(
    "Privacy: your conversations, approvals, notes, Google connection and personal API keys "
    "belong to your account. The administrator can manage accounts and see HASHBOT's usage "
    "counters, but cannot read your key values or use your key."
)
