"""Admin API Management & Monitoring (ADMIN only).

Everything on this page is produced by ``hashbot.apis.monitoring.AdminApi``,
which re-verifies on every call that the acting account is still the active
ADMIN in the database.

Two kinds of data are kept strictly apart:

* HASHBOT-tracked telemetry (``api_usage``): requests HASHBOT itself sent,
  successes, failures, HASHBOT-enforced rate-limit blocks, latency and the
  token counts the provider returned in its response.
* Provider-side quotas, RPM/RPD limits, billing and spend: NOT exposed to
  HASHBOT by the provider API, so they are shown as "Not available" and never
  estimated.

Personal API key values - and even their last-four hints - are never shown
here. Only whether an account has a key and its connection status.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.apis.monitoring import AdminApi
from hashbot.apis.providers import PROVIDER_ORDER
from hashbot.config.settings import invalidate_settings
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page(
    "Admin API Management", "📊", page_key="admin-api", admin_only=True
)
user = ctx.user
assert user is not None
api = AdminApi(ctx.db, ctx.settings, ctx.usage)

STATUS_BADGES = {
    "ok": "🟢 ok",
    "error": "🔴 error",
    "rate_limited": "🟡 rate limited",
    "cancelled": "⚪ cancelled",
}
KEY_STATUS_LABELS = {
    "none": "not configured",
    "untested": "untested",
    "connected": "connected",
    "failed": "failed",
}


def _when(value: str | None) -> str:
    if not value:
        return "never"
    try:
        return human_dt(parse_iso(value), ctx.settings.tz)
    except Exception:  # noqa: BLE001
        return value


try:
    base_overview = api.overview(user)
    providers = api.provider_overview(user)
    quota_rows = api.provider_quota_info(user)
    health = api.system_health(user)
except PermissionError as exc:
    st.error(str(exc))
    st.stop()

st.title("📊 Admin API Management")
st.caption(
    "Monitor AI provider configuration, personal key connection status, HASHBOT-tracked "
    "request usage, errors and HASHBOT-enforced rate limits for every account. Provider "
    "billing and provider-side quotas are not visible to HASHBOT and are clearly marked "
    "**Not available**."
)

flash = st.session_state.pop("admin_api_flash", None)
if flash:
    kind, message = flash
    (st.success if kind == "success" else st.error)(message)

(
    tab_overview,
    tab_providers,
    tab_limits,
    tab_analytics,
    tab_requests,
    tab_users,
    tab_system,
) = st.tabs(
    [
        "Overview",
        "Providers & app config",
        "Rate limits",
        "Usage analytics",
        "Requests & errors",
        "Users & accounts",
        "System & events",
    ]
)

# ----------------------------------------------------------------- overview
with tab_overview:
    today = base_overview["today"]
    cols = st.columns(4)
    cols[0].metric("Accounts", base_overview["accounts_total"])
    cols[1].metric("Admins", base_overview["accounts_admins"])
    cols[2].metric("Personal keys saved", base_overview["personal_keys_total"])
    cols[3].metric("AI requests today", today["ai_requests"])

    cols2 = st.columns(4)
    cols2[0].metric("Successful today", today["successful"])
    cols2[1].metric("Failed today", today["failed"])
    cols2[2].metric("HASHBOT rate-limit blocks today", today["rate_limited"])
    cols2[3].metric("Connection tests today", today["connection_tests"])

    cols3 = st.columns(4)
    cols3[0].metric("Keys connected", base_overview["keys_connected"])
    cols3[1].metric("Keys failed", base_overview["keys_failed"])
    cols3[2].metric("Keys untested", base_overview["keys_untested"])
    cols3[3].metric(
        "Avg latency today (ms)", today["avg_latency_ms"] if today["successful"] else "—"
    )

    st.caption(
        "Today means the current local day in "
        f"{ctx.settings.tz}. Counts exclude connection tests and blocked attempts where "
        "appropriate; see the Usage analytics tab for the full breakdown."
    )
    if base_overview["last_error"]:
        last = base_overview["last_error"]
        st.error(
            f"Latest error ({_when(last['ts'])}) for {last['user_email']} on "
            f"{last['provider']}: {last['error_type'] or 'provider_error'} - "
            f"{last['error_message'] or 'no message recorded'}"
        )
    else:
        st.success("No AI request errors recorded yet.")

    st.info(
        "**What HASHBOT can and cannot measure**\n\n"
        "- **HASHBOT-tracked:** requests sent, successes, failures, blocked attempts, "
        "latency and token counts returned in provider responses.\n"
        "- **Not available to HASHBOT:** provider-side quota usage, RPM/RPD limits, "
        "billing or spend. Check the provider's own console for those; HASHBOT never "
        "guesses or fabricates them."
    )

# ---------------------------------------------------------------- providers
with tab_providers:
    st.subheader("Provider configuration and connection status")
    st.caption(
        "App-level keys come from `.env` and are the administrator's fallback only. Each "
        "personal key belongs to one account and is encrypted; only its status is shown here."
    )
    for item in providers:
        with st.container(border=True, key=f"hb_admin_provider_detail_{item['provider']}"):
            head = st.columns([2, 1, 1])
            with head[0]:
                st.markdown(
                    f"### {item['name']}"
                    + (" · **selected**" if item["selected"] else " · not selected")
                )
                st.caption(f"Model: `{item['model']}` (`{item['model_env']}`)")
            with head[1]:
                st.markdown("**App-level key**")
                st.markdown(
                    "🟢 Configured"
                    if item["app_key_configured"]
                    else "⚪ Not configured"
                )
                st.caption(f"Set `{item['app_key_env']}` in `.env` (value never shown).")
            with head[2]:
                st.markdown("**Today (HASHBOT-tracked)**")
                t = item["today"]
                st.markdown(f"{t['ai_requests']} request(s)")
                st.caption(
                    f"{t['successful']} ok · {t['failed']} failed · "
                    f"{t['rate_limited']} blocked"
                )

            cols = st.columns(4)
            cols[0].metric("Personal keys saved", item["personal_key_count"])
            cols[1].metric("Connected", item["keys_connected"])
            cols[2].metric("Failed", item["keys_failed"])
            cols[3].metric("Untested", item["keys_untested"])
            st.caption(
                f"Last request: {_when(item['last_request_at'])} · "
                f"last success: {_when(item['last_ok_at'])} · "
                f"today avg latency: {t['avg_latency_ms'] if t['successful'] else '—'} ms · "
                f"today tokens in/out: {t['input_tokens']}/{t['output_tokens']}"
            )
            if item["last_error"]:
                err = item["last_error"]
                st.error(
                    f"Last error for {item['name']} today ({_when(err['ts'])}, "
                    f"{err['user_email']}): {err['error_type']} - "
                    f"{err['error_message'] or 'no message recorded'}"
                )

    st.divider()
    st.subheader("Provider-side limits, quota and billing")
    st.caption(
        "HASHBOT is not given these values by the providers' APIs. They are listed so the "
        "gap is explicit; nothing below is estimated."
    )
    st.dataframe(
        [
            {"Metric": row.metric, "Value": row.value, "Note": row.note}
            for row in quota_rows
        ],
        width="stretch",
        hide_index=True,
    )

    st.divider()
    st.subheader("Where each setting is changed")
    link_cols = st.columns(3)
    with link_cols[0]:
        st.markdown(
            "**App-level `.env` keys and model configuration**\n\n"
            "Provider keys in `.env` need a restart. Provider/model selection and model IDs "
            "can be saved on the Settings page."
        )
        if st.button("Open Settings", key="admin_api_go_settings", width="stretch"):
            try:
                st.switch_page("pages/5_Settings.py")
            except Exception:  # noqa: BLE001
                pass
    with link_cols[1]:
        st.markdown(
            "**Personal keys (per account)**\n\n"
            "Every account, including the administrator, saves its own provider keys on My "
            "API Configuration. Personal keys take priority for that account."
        )
        if st.button(
            "Open My API Configuration", key="admin_api_go_personal", width="stretch"
        ):
            try:
                st.switch_page("pages/10_My_API_Configuration.py")
            except Exception:  # noqa: BLE001
                pass
    with link_cols[2]:
        st.markdown(
            "**Environment report**\n\n"
            "See which `.env` values are filled, masked and valid, and run the built-in "
            "application checks."
        )
        if st.button(
            "Open Environment & APIs", key="admin_api_go_environment", width="stretch"
        ):
            try:
                st.switch_page("pages/4_Environment_and_APIs.py")
            except Exception:  # noqa: BLE001
                pass

# -------------------------------------------------------------- rate limits
with tab_limits:
    st.subheader("HASHBOT-enforced AI rate limits")
    st.caption(
        "These are HASHBOT's own per-account guards around every model call (chat, replies, "
        "briefings and other automations in both the web app and the background worker). "
        "They are read fresh from the database on every request, so a saved change takes "
        "effect immediately. They are NOT the provider's quota."
    )
    effective = api.effective_limits(user)
    current = st.columns(2)
    current[0].metric("Effective requests per minute", effective.per_minute)
    current[1].metric("Effective requests per day", effective.per_day)
    st.caption(
        "Precedence: value saved here (settings table) > `.env` "
        "(LLM_REQUESTS_PER_MINUTE / LLM_DAILY_REQUEST_LIMIT) > built-in default 20 / 200. "
        "Connection tests and blocked attempts do not count towards the limits. The "
        "existing daily message cap on the Settings page still applies separately."
    )
    with st.form("admin_rate_limit_form"):
        cols = st.columns(2)
        with cols[0]:
            per_minute = st.number_input(
                "Requests per minute per account",
                min_value=1,
                max_value=600,
                value=int(effective.per_minute),
                step=1,
            )
        with cols[1]:
            per_day = st.number_input(
                "Requests per day per account",
                min_value=1,
                max_value=100_000,
                value=int(effective.per_day),
                step=10,
            )
        submitted = st.form_submit_button("Save rate limits", type="primary")
    if submitted:
        try:
            ctx.repos.settings.set_many(
                {
                    "LLM_REQUESTS_PER_MINUTE": str(int(per_minute)),
                    "LLM_DAILY_REQUEST_LIMIT": str(int(per_day)),
                }
            )
            invalidate_settings()
        except Exception as exc:  # noqa: BLE001
            st.session_state["admin_api_flash"] = (
                "error",
                f"Could not save the limits: {str(exc)[:200]}",
            )
        else:
            st.session_state["admin_api_flash"] = (
                "success",
                f"Saved HASHBOT limits: {int(per_minute)} request(s) per minute and "
                f"{int(per_day)} request(s) per day per account.",
            )
        st.rerun()

    stored = ctx.repos.settings.all()
    st.caption(
        "Saved overrides: "
        f"LLM_REQUESTS_PER_MINUTE={stored.get('LLM_REQUESTS_PER_MINUTE', '(not set - using .env/default)')}, "
        f"LLM_DAILY_REQUEST_LIMIT={stored.get('LLM_DAILY_REQUEST_LIMIT', '(not set - using .env/default)')}"
    )

# ---------------------------------------------------------------- analytics
with tab_analytics:
    st.subheader("Usage analytics")
    filters = st.columns([1, 1, 2])
    with filters[0]:
        days = st.selectbox(
            "Period", [1, 7, 14, 30, 90], index=1, key="admin_api_days",
            format_func=lambda value: f"Last {value} day(s)",
        )
    with filters[1]:
        provider_choice = st.selectbox(
            "Provider", ["All", *PROVIDER_ORDER], key="admin_api_analytics_provider"
        )
    analytics = api.usage_analytics(
        user, days=int(days), provider=None if provider_choice == "All" else provider_choice
    )
    summary = analytics["summary"]
    with filters[2]:
        st.caption(
            "All figures are HASHBOT-tracked request records. Token counts are what the "
            "provider returned in responses, not billing, and no cost is estimated."
        )
    metrics = st.columns(4)
    metrics[0].metric("AI requests", summary["ai_requests"])
    metrics[1].metric("Successful", summary["successful"])
    metrics[2].metric("Failed", summary["failed"])
    metrics[3].metric(
        "Success rate",
        f"{summary['success_rate'] * 100:.1f}%" if summary["success_rate"] is not None else "—",
    )
    metrics2 = st.columns(4)
    metrics2[0].metric("HASHBOT blocks", summary["rate_limited"])
    metrics2[1].metric("Connection tests", summary["connection_tests"])
    metrics2[2].metric("Avg latency (ms)", summary["avg_latency_ms"] if summary["successful"] else "—")
    metrics2[3].metric("Tokens in / out", f"{summary['input_tokens']} / {summary['output_tokens']}")

    st.markdown("**By provider**")
    st.dataframe(
        [
            {
                "Provider": row["name"],
                "AI requests": row["ai_requests"],
                "Successful": row["successful"],
                "Failed": row["failed"],
                "HASHBOT blocks": row["rate_limited"],
                "Connection tests": row["connection_tests"],
                "Avg latency (ms)": row["avg_latency_ms"] if row["successful"] else "—",
                "Tokens in": row["input_tokens"],
                "Tokens out": row["output_tokens"],
            }
            for row in analytics["by_provider"]
        ],
        width="stretch",
        hide_index=True,
    )

    st.markdown("**By source**")
    if analytics["by_source"]:
        st.dataframe(
            [
                {
                    "Source": row["source"],
                    "AI requests": row["ai_requests"],
                    "Successful": row["successful"],
                    "Failed": row["failed"],
                    "HASHBOT blocks": row["rate_limited"],
                    "Avg latency (ms)": row["avg_latency_ms"] if row["successful"] else "—",
                }
                for row in analytics["by_source"]
            ],
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No requests in the selected period.")

    st.markdown("**By day (local timezone)**")
    if analytics["by_day"]:
        st.dataframe(
            [
                {
                    "Day": row["day"],
                    "AI requests": row["ai_requests"],
                    "Successful": row["successful"],
                    "Failed": row["failed"],
                    "HASHBOT blocks": row["rate_limited"],
                    "Connection tests": row["connection_tests"],
                }
                for row in analytics["by_day"]
            ],
            width="stretch",
            hide_index=True,
        )
        try:
            import pandas as pd

            frame = pd.DataFrame(
                [
                    {
                        "Day": row["day"],
                        "AI requests": row["ai_requests"],
                        "Successful": row["successful"],
                        "Failed": row["failed"],
                    }
                    for row in analytics["by_day"]
                ]
            ).set_index("Day")
            st.bar_chart(frame)
        except Exception:  # noqa: BLE001 - chart is a convenience, the table above is enough
            pass
    else:
        st.info("No daily buckets in the selected period.")

# ---------------------------------------------------------- requests/errors
with tab_requests:
    st.subheader("Recent AI requests and errors")
    st.caption(
        "One row per model call HASHBOT attempted, newest first. Error messages are "
        "HASHBOT's own safe text; key values are never stored or shown."
    )
    filters = st.columns([1, 1, 2])
    with filters[0]:
        req_provider = st.selectbox(
            "Provider", ["All", *PROVIDER_ORDER], key="admin_req_provider"
        )
    with filters[1]:
        req_status = st.selectbox(
            "Status",
            ["All", "ok", "error", "rate_limited", "cancelled", "Errors (any)"],
            key="admin_req_status",
        )
    with filters[2]:
        req_limit = st.selectbox(
            "Show", [25, 50, 100, 200], index=1, key="admin_req_limit"
        )
    status_arg = None
    if req_status == "Errors (any)":
        status_arg = "errors"
    elif req_status != "All":
        status_arg = req_status
    requests = api.recent_requests(
        user,
        limit=int(req_limit),
        provider=None if req_provider == "All" else req_provider,
        status=status_arg,
    )
    if not requests:
        st.info("No requests match those filters.")
    else:
        st.dataframe(
            [
                {
                    "Time": _when(event["ts"]),
                    "Account": event["user_email"],
                    "Provider": event["provider"],
                    "Model": event["model"],
                    "Source": event["source"],
                    "Key": "personal" if event["credential_source"] in {"personal", "unsaved"} else event["credential_source"],
                    "Status": STATUS_BADGES.get(event["status"], event["status"]),
                    "HTTP": event["http_status"] if event["http_status"] is not None else "",
                    "Error type": event["error_type"] or "",
                    "Latency (ms)": event["latency_ms"],
                    "Tokens in / out": f"{event['input_tokens']} / {event['output_tokens']}",
                    "Error message": event["error_message"] or "",
                }
                for event in requests
            ],
            width="stretch",
            hide_index=True,
        )

# ------------------------------------------------------------------- users
with tab_users:
    st.subheader("Per-account usage and key status")
    st.caption(
        "Shows whether each account has a personal key and its connection status - never "
        "the key value and never its last-four hint. Usage is HASHBOT-tracked over the last "
        "7 days (connection tests and HASHBOT blocks are listed separately from AI requests)."
    )
    user_rows = api.user_usage(user, days=7)
    if not user_rows:
        st.info("No accounts yet.")
    else:
        st.dataframe(
            [
                {
                    "Account": row["user_email"],
                    "Role": row["role"],
                    "Account status": row["status"],
                    "Sign-in": row["auth_provider"] or "—",
                    "Gemini key": KEY_STATUS_LABELS.get(
                        row["keys"]["gemini"]["status"], row["keys"]["gemini"]["status"]
                    ),
                    "Claude key": KEY_STATUS_LABELS.get(
                        row["keys"]["anthropic"]["status"],
                        row["keys"]["anthropic"]["status"],
                    ),
                    "AI requests (7d)": row["ai_requests"],
                    "Successful": row["successful"],
                    "Failed": row["failed"],
                    "HASHBOT blocks": row["rate_limited"],
                    "Connection tests": row["connection_tests"],
                    "Tokens in / out": f"{row['input_tokens']} / {row['output_tokens']}",
                    "Last request": _when(row["last_request_at"]),
                }
                for row in user_rows
            ],
            width="stretch",
            hide_index=True,
        )
    st.markdown(
        "Disable, re-enable, revoke sessions or permanently remove a non-admin account on "
        "the **Users** page. The administrator account can never be disabled or removed."
    )
    if st.button("Open Users & accounts", key="admin_api_go_users", width="stretch"):
        try:
            st.switch_page("pages/7_Users.py")
        except Exception:  # noqa: BLE001
            pass

# ------------------------------------------------------------------ system
with tab_system:
    st.subheader("Automation and system health")
    worker = health["worker"]
    cols = st.columns(3)
    with cols[0]:
        st.markdown("**Background worker**")
        if worker["healthy"]:
            st.success("Running")
        elif worker["status"] == "never_ran":
            st.warning("Never ran / no heartbeat yet")
        else:
            st.warning(worker["status"] or "unknown")
        st.caption(
            f"Last heartbeat: {_when(worker['last_beat'])}"
            + (
                f" ({worker['age_seconds']}s ago)"
                if worker["age_seconds"] is not None
                else ""
            )
        )
        if worker.get("detail"):
            st.caption(f"Detail: {worker['detail']}")
    with cols[1]:
        st.markdown("**Database**")
        if health["database_ok"]:
            st.success("Reachable")
        else:
            st.error("NOT reachable")
        st.caption(f"Checked at {_when(health['checked_at'])}")
    with cols[2]:
        st.markdown("**HASHBOT limits**")
        st.markdown(
            f"{health['limits'].per_minute} request(s) / minute / account\n\n"
            f"{health['limits'].per_day} request(s) / day / account"
        )
        st.caption(f"Selected provider: {health['llm_provider']}")

    st.caption(
        "App-level `.env` keys: Gemini "
        + ("configured" if health["app_keys"]["gemini"] else "missing")
        + ", Claude "
        + ("configured" if health["app_keys"]["anthropic"] else "missing")
        + ". Values are never displayed."
    )

    st.divider()
    st.subheader("Recent events (all accounts)")
    st.caption(
        "Audit trail of sign-ins, key changes, admin actions and tool calls. Secrets are "
        "removed before writing."
    )
    events = api.recent_events(user, limit=40)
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
