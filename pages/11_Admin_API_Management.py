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

import html

import streamlit as st

import hashbot.ui as ui
from hashbot.apis.monitoring import AdminApi
from hashbot.apis.providers import PROVIDER_ORDER, get_provider
from hashbot.config.settings import invalidate_settings
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page(
    "Admin API Management", ":material/monitoring:", page_key="admin-api", admin_only=True
)
user = ctx.user
assert user is not None
api = AdminApi(ctx.db, ctx.settings, ctx.usage)

STATUS_LABELS = {
    "ok": "ok",
    "error": "error",
    "rate_limited": "rate limited",
    "cancelled": "cancelled",
}
KEY_STATUS_LABELS = {
    "none": "not configured",
    "untested": "untested",
    "connected": "connected",
    "failed": "failed",
}
KEY_STATUS_TONES = {
    "none": "muted",
    "untested": "warn",
    "connected": "ok",
    "failed": "err",
}
STATUS_TONES = {
    "ok": "ok",
    "error": "err",
    "rate_limited": "warn",
    "cancelled": "muted",
}


def _when(value: str | None) -> str:
    if not value:
        return "never"
    try:
        return human_dt(parse_iso(value), ctx.settings.tz)
    except Exception:  # noqa: BLE001
        return value


def _provider_name(value: str | None) -> str:
    try:
        return get_provider(value or "").name
    except Exception:  # noqa: BLE001 - unknown/legacy provider key
        return value or "—"


try:
    base_overview = api.overview(user)
    providers = api.provider_overview(user)
    quota_rows = api.provider_quota_info(user)
    health = api.system_health(user)
except PermissionError as exc:
    st.error(str(exc))
    st.stop()

st.title("Admin API Management")
st.caption(
    "Monitor AI provider configuration, personal key connection status, HASHBOT-tracked "
    "request usage, errors and HASHBOT-enforced rate limits for every account. Provider "
    "billing and provider-side quotas are not visible to HASHBOT and are marked "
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

    ui.stat_strip(
        [
            ("Accounts", base_overview["accounts_total"], None),
            ("Active accounts", base_overview["accounts_active"], None),
            ("Administrators", base_overview["accounts_admins"], None),
            ("Disabled accounts", base_overview["accounts_disabled"], None),
        ]
    )
    ui.stat_strip(
        [
            ("Personal keys saved", base_overview["personal_keys_total"], None),
            ("Keys connected", base_overview["keys_connected"], None),
            ("Keys failed", base_overview["keys_failed"], None),
            ("Keys untested", base_overview["keys_untested"], None),
        ]
    )
    ui.stat_strip(
        [
            ("AI requests today", today["ai_requests"], None),
            ("Successful today", today["successful"], None),
            ("Failed today", today["failed"], None),
            (
                "Avg latency today",
                f"{today['avg_latency_ms']} ms" if today["successful"] else "—",
                None,
            ),
            ("Rate-limit blocks today", today["rate_limited"], "HASHBOT-enforced"),
            ("Connection tests today", today["connection_tests"], None),
        ]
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

    with st.expander("What HASHBOT can and cannot measure"):
        st.markdown(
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
    provider_data = []
    for item in providers:
        info = get_provider(item["provider"])
        t = item["today"]
        provider_data.append(
            {
                "Role": "Primary" if info.key == "gemini" else "Optional",
                "Selected": "yes" if item["selected"] else "no",
                "Model": item["model"],
                "App-level key": "Configured" if item["app_key_configured"] else "Not configured",
                "App key env": item["app_key_env"],
                "Personal keys": item["personal_key_count"],
                "Connected keys": item["keys_connected"],
                "Failed keys": item["keys_failed"],
                "Untested keys": item["keys_untested"],
                "Requests today": t["ai_requests"],
                "Successful today": t["successful"],
                "Failed today": t["failed"],
                "Blocked today": t["rate_limited"],
                "Avg latency today (ms)": t["avg_latency_ms"] if t["successful"] else "—",
                "Tokens today in / out": f"{t['input_tokens']} / {t['output_tokens']}",
                "Last request": _when(item["last_request_at"]),
                "Last success": _when(item["last_ok_at"]),
            }
        )
    if provider_data:
        metrics = list(provider_data[0].keys())
        ui.responsive_table(
            [
                ("Metric", "minmax(170px, 1.25fr)"),
                *((str(item["name"]), "minmax(0, 1fr)") for item in providers),
            ],
            [
                [
                    ui.Html(f"<strong>{html.escape(metric)}</strong>"),
                    *(data[metric] for data in provider_data),
                ]
                for metric in metrics
            ],
        )

    for item in providers:
        if item["last_error"]:
            err = item["last_error"]
            http = f" (HTTP {err['http_status']})" if err.get("http_status") else ""
            st.error(
                f"Last error for {item['name']} today ({_when(err['ts'])}, "
                f"{err['user_email']}): {err['error_type']}{http} - "
                f"{err['error_message'] or 'no message recorded'}"
            )

    st.subheader("Provider-side limits, quota and billing")
    st.caption(
        "HASHBOT is not given these values by the providers' APIs. They are listed so the "
        "gap is explicit; nothing below is estimated."
    )
    ui.responsive_table(
        [
            ("Metric", "minmax(170px, 1fr)"),
            ("Value", "minmax(120px, 0.9fr)"),
            ("Note", "minmax(0, 1.6fr)"),
        ],
        [[row.metric, row.value, row.note] for row in quota_rows],
    )

    st.subheader("Where each setting is changed")
    with st.container(key="hb_panel_admin_links"):
        link_cols = st.columns(3)
        with link_cols[0]:
            st.markdown(
                "**App-level `.env` keys and model configuration**\n\n"
                "Provider keys in `.env` need a restart. Provider/model selection and model "
                "IDs can be saved on the Settings page."
            )
            if st.button("Open Settings", key="admin_api_go_settings", width="stretch"):
                try:
                    st.switch_page("pages/5_Settings.py")
                except Exception:  # noqa: BLE001
                    pass
        with link_cols[1]:
            st.markdown(
                "**Personal keys (per account)**\n\n"
                "Every account, including the administrator, saves its own provider keys on "
                "My API Configuration. Personal keys take priority for that account."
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
        "These are HASHBOT's own per-account guards around every model call (chat and the "
        "automatic email-reply checker in the background worker). They are read fresh from "
        "the database on every request, so a saved change takes effect immediately. They "
        "are NOT the provider's quota."
    )
    effective = api.effective_limits(user)
    ui.stat_strip(
        [
            ("Effective requests per minute", effective.per_minute, "per account"),
            ("Effective requests per day", effective.per_day, "per account"),
        ]
    )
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
        "LLM_REQUESTS_PER_MINUTE="
        f"{stored.get('LLM_REQUESTS_PER_MINUTE', '(not set - using .env/default)')}, "
        "LLM_DAILY_REQUEST_LIMIT="
        f"{stored.get('LLM_DAILY_REQUEST_LIMIT', '(not set - using .env/default)')}"
    )

# ---------------------------------------------------------------- analytics
with tab_analytics:
    st.subheader("Usage analytics")
    with st.container(key="hb_panel_admin_analytics_filters"):
        filters = st.columns([1, 1, 2])
        with filters[0]:
            days = st.selectbox(
                "Period",
                [1, 7, 14, 30, 90],
                index=1,
                key="admin_api_days",
                format_func=lambda value: f"Last {value} day(s)",
            )
        with filters[1]:
            provider_choice = st.selectbox(
                "Provider", ["All", *PROVIDER_ORDER], key="admin_api_analytics_provider"
            )
        with filters[2]:
            st.caption(
                "All figures are HASHBOT-tracked request records. Token counts are what the "
                "provider returned in responses, not billing, and no cost is estimated."
            )
    analytics = api.usage_analytics(
        user, days=int(days), provider=None if provider_choice == "All" else provider_choice
    )
    summary = analytics["summary"]
    ui.stat_strip(
        [
            ("AI requests", summary["ai_requests"], None),
            ("Successful", summary["successful"], None),
            ("Failed", summary["failed"], None),
            (
                "Success rate",
                f"{summary['success_rate'] * 100:.1f}%"
                if summary["success_rate"] is not None
                else "—",
                None,
            ),
        ]
    )
    ui.stat_strip(
        [
            ("HASHBOT blocks", summary["rate_limited"], None),
            ("Connection tests", summary["connection_tests"], None),
            (
                "Avg latency",
                f"{summary['avg_latency_ms']} ms" if summary["successful"] else "—",
                "Successful requests",
            ),
            ("Tokens in / out", f"{summary['input_tokens']} / {summary['output_tokens']}", None),
        ]
    )

    st.markdown("**By provider**")
    ui.responsive_table(
        [
            ("Provider", "minmax(0, 1.3fr)"),
            ("AI requests", "minmax(0, 1fr)"),
            ("Successful", "minmax(0, 1fr)"),
            ("Failed", "minmax(0, 1fr)"),
            ("HASHBOT blocks", "minmax(0, 1fr)"),
            ("Connection tests", "minmax(0, 1fr)"),
            ("Avg latency (ms)", "minmax(0, 1fr)"),
            ("Tokens in", "minmax(0, 1fr)"),
            ("Tokens out", "minmax(0, 1fr)"),
        ],
        [
            [
                row["name"],
                row["ai_requests"],
                row["successful"],
                row["failed"],
                row["rate_limited"],
                row["connection_tests"],
                row["avg_latency_ms"] if row["successful"] else "—",
                row["input_tokens"],
                row["output_tokens"],
            ]
            for row in analytics["by_provider"]
        ],
    )

    st.markdown("**By source**")
    if analytics["by_source"]:
        ui.responsive_table(
            [
                ("Source", "minmax(0, 1.4fr)"),
                ("AI requests", "minmax(0, 1fr)"),
                ("Successful", "minmax(0, 1fr)"),
                ("Failed", "minmax(0, 1fr)"),
                ("HASHBOT blocks", "minmax(0, 1fr)"),
                ("Avg latency (ms)", "minmax(0, 1fr)"),
            ],
            [
                [
                    row["source"],
                    row["ai_requests"],
                    row["successful"],
                    row["failed"],
                    row["rate_limited"],
                    row["avg_latency_ms"] if row["successful"] else "—",
                ]
                for row in analytics["by_source"]
            ],
        )
    else:
        st.info("No requests in the selected period.")

    st.markdown("**By day (local timezone)**")
    if analytics["by_day"]:
        ui.responsive_table(
            [
                ("Day", "minmax(0, 1.1fr)"),
                ("AI requests", "minmax(0, 1fr)"),
                ("Successful", "minmax(0, 1fr)"),
                ("Failed", "minmax(0, 1fr)"),
                ("HASHBOT blocks", "minmax(0, 1fr)"),
                ("Connection tests", "minmax(0, 1fr)"),
            ],
            [
                [
                    row["day"],
                    row["ai_requests"],
                    row["successful"],
                    row["failed"],
                    row["rate_limited"],
                    row["connection_tests"],
                ]
                for row in analytics["by_day"]
            ],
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
    with st.container(key="hb_panel_admin_req_filters"):
        filters = st.columns([1, 1, 2])
        with filters[0]:
            req_provider = st.selectbox(
                "Provider", ["All", *PROVIDER_ORDER], key="admin_req_provider"
            )
        with filters[1]:
            req_status = st.selectbox(
                "Status",
                ["All", "ok", "error", "rate_limited", "cancelled", "errors"],
                key="admin_req_status",
            )
        with filters[2]:
            req_limit = st.selectbox(
                "Show", [25, 50, 100, 200], index=1, key="admin_req_limit"
            )
    status_arg = None if req_status == "All" else req_status
    requests = api.recent_requests(
        user,
        limit=int(req_limit),
        provider=None if req_provider == "All" else req_provider,
        status=status_arg,
    )
    if not requests:
        st.info("No requests match those filters.")
    else:
        ui.record_list(
            [
                {
                    "title": f"{_provider_name(event['provider'])} · {event['model']}",
                    "meta": [_when(event["ts"]), event["user_email"] or "—"],
                    "status": ui.Html(
                        ui.status_html(
                            STATUS_LABELS.get(event["status"], event["status"]),
                            STATUS_TONES.get(event["status"], "muted"),
                        )
                    ),
                    "facts": [
                        ("Source", event["source"]),
                        (
                            "Key",
                            "personal"
                            if event["credential_source"] in {"personal", "unsaved"}
                            else event["credential_source"],
                        ),
                        (
                            "HTTP",
                            event["http_status"]
                            if event["http_status"] is not None
                            else "—",
                        ),
                        (
                            "Latency",
                            f"{event['latency_ms']} ms"
                            if event["latency_ms"] is not None
                            else "—",
                        ),
                        (
                            "Tokens in / out",
                            f"{event['input_tokens']} / {event['output_tokens']}",
                        ),
                        ("Error type", event["error_type"] or "—"),
                    ],
                    "note": event["error_message"] or "",
                }
                for event in requests
            ]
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
        def _key_badge(status: str) -> ui.Html:
            return ui.Html(
                ui.status_html(
                    KEY_STATUS_LABELS.get(status, status),
                    KEY_STATUS_TONES.get(status, "muted"),
                )
            )

        ui.record_list(
            [
                {
                    "title": row["user_email"],
                    "meta": [row["role"], row["status"], f"sign-in: {row['auth_provider'] or '—'}"],
                    "facts": [
                        ("Gemini key", _key_badge(row["keys"]["gemini"]["status"])),
                        ("Claude key", _key_badge(row["keys"]["anthropic"]["status"])),
                        ("AI requests (7d)", row["ai_requests"]),
                        ("Successful", row["successful"]),
                        ("Failed", row["failed"]),
                        ("HASHBOT blocks", row["rate_limited"]),
                        ("Connection tests", row["connection_tests"]),
                        (
                            "Tokens in / out",
                            f"{row['input_tokens']} / {row['output_tokens']}",
                        ),
                        ("Last request", ui.mono(_when(row["last_request_at"]))),
                    ],
                }
                for row in user_rows
            ]
        )
    st.caption(
        "Disable, re-enable, revoke sessions or permanently remove a non-admin account on "
        "the Users page. The administrator account can never be disabled or removed."
    )
    if st.button("Open Users & accounts", key="admin_api_go_users"):
        try:
            st.switch_page("pages/7_Users.py")
        except Exception:  # noqa: BLE001
            pass

# ------------------------------------------------------------------ system
with tab_system:
    st.subheader("Automation and system health")
    worker = health["worker"]
    with st.container(key="hb_panel_admin_health"):
        cols = st.columns(3)
        with cols[0]:
            st.markdown("**Background worker**")
            if worker["healthy"]:
                worker_label, worker_kind = "Running", "ok"
            elif worker["status"] == "never_ran":
                worker_label, worker_kind = "Never ran / no heartbeat yet", "warn"
            else:
                worker_label, worker_kind = worker["status"] or "unknown", "warn"
            st.markdown(ui.status_html(worker_label, worker_kind), unsafe_allow_html=True)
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
            st.markdown(
                ui.status_html(
                    "Reachable" if health["database_ok"] else "NOT reachable",
                    "ok" if health["database_ok"] else "err",
                ),
                unsafe_allow_html=True,
            )
            st.caption(f"Checked at {_when(health['checked_at'])}")
        with cols[2]:
            st.markdown("**HASHBOT limits**")
            st.markdown(
                f"**{health['limits'].per_minute}** request(s) / minute / account\n\n"
                f"**{health['limits'].per_day}** request(s) / day / account"
            )
            st.caption(f"Selected provider: {html.escape(str(health['llm_provider']))}")

        st.caption(
            "App-level `.env` keys: Gemini "
            + ("configured" if health["app_keys"]["gemini"] else "missing")
            + ", Claude "
            + ("configured" if health["app_keys"]["anthropic"] else "missing")
            + ". Values are never displayed."
        )

    st.subheader("Recent events (all accounts)")
    st.caption(
        "Audit trail of sign-ins, key changes, admin actions and tool calls. Secrets are "
        "removed before writing."
    )
    events = api.recent_events(user, limit=40)
    if not events:
        st.info("No events recorded yet.")
    else:
        ui.responsive_table(
            [
                ("Time", "150px"),
                ("Account", "minmax(0, 1.1fr)"),
                ("Event", "110px"),
                ("Summary", "minmax(0, 1.9fr)"),
                ("Success", "72px"),
            ],
            [
                [
                    ui.mono(_when(event["ts"])),
                    event["user_email"] or "—",
                    event["tool"] or "—",
                    event["summary"] or "—",
                    ui.Html(
                        ui.status_html("yes", "ok")
                        if event["success"]
                        else ui.status_html("no", "err")
                    ),
                ]
                for event in events
            ],
        )
