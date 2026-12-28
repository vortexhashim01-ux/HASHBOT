"""Environment & APIs page: what is configured, what is missing, and how to test it.

Everything on this page comes from ``hashbot.config.api_registry`` (the single
source of truth) and ``hashbot.core.health`` (the same checks the doctor CLI
runs), so the page and the terminal report can never drift apart.
"""

from __future__ import annotations

import html

import streamlit as st

import hashbot.ui as ui
from hashbot.config.api_registry import (
    CATEGORY_ORDER,
    entries_for_category,
    env_template,
)
from hashbot.core.health import (
    check_calendar,
    check_database,
    check_gmail,
    check_google_credentials,
    check_google_token,
    check_llm,
    check_sheets,
    check_timezone,
    check_worker,
    status_rows,
    summary_line,
    validation_errors,
)

# Administrator-only: configuration, API keys and connection tests.
ctx = ui.page(
    "Environment & APIs", ":material/extension:", page_key="environment", admin_only=True
)
settings = ctx.settings

st.title("Environment & APIs")
st.caption(
    "Application-level configuration from `.env` and the Settings page: what HASHBOT "
    "needs, what is filled, and where each value comes from. Secrets are always masked. "
    "Personal AI keys are managed on **My API Configuration**; provider usage and rate "
    "limits are on **Admin API Management**."
)

rows = status_rows(settings)
errors = validation_errors(settings)

st.info(summary_line(rows, settings))

BADGES = {
    "filled": "Filled",
    "missing_required": "Missing (required)",
    "missing_optional": "Missing (optional)",
    "default": "Using default",
}
BADGE_TONES = {
    "filled": "hb-status--ok",
    "missing_required": "hb-status--err",
    "missing_optional": "hb-status--warn",
    "default": "hb-status--accent",
}

for category in CATEGORY_ORDER:
    entries = entries_for_category(category)
    if not entries:
        continue
    with st.expander(f"{category} ({len(entries)})", expanded=category in {"LLM", "Google"}):
        blocks = []
        for info in entries:
            row = next(item for item in rows if item.info.key == info.key)
            meta = []
            if info.required_for:
                meta.append(
                    f"<div><dt>Required for</dt><dd>{html.escape(str(info.required_for))}</dd></div>"
                )
            for label, value in (
                ("Where to get it", info.get_it_from),
                ("Cost / free tier", info.cost_or_free_tier),
                ("Impact if missing", info.impact_if_missing),
            ):
                if value:
                    meta.append(
                        f"<div><dt>{label}</dt><dd>{html.escape(str(value))}</dd></div>"
                    )
            meta_html = f'<dl class="hb-reg-meta">{"".join(meta)}</dl>' if meta else ""
            blocks.append(
                '<div class="hb-reg-row">'
                '<div class="hb-reg-key">'
                f'<span class="hb-status {BADGE_TONES[row.status]}"><span class="hb-dot"></span>{BADGES[row.status]}</span>'
                f'<code class="hb-reg-var">{html.escape(info.key)}</code>'
                f'<span class="hb-reg-value"><code>{html.escape(row.display or "—")}</code>'
                f" · from {html.escape(row.source)}</span>"
                "</div>"
                '<div class="hb-reg-body">'
                f'<p class="hb-reg-purpose">{html.escape(info.purpose)}</p>'
                f"{meta_html}"
                "</div>"
                "</div>"
            )
        st.markdown('<div class="hb-reg">' + "".join(blocks) + "</div>", unsafe_allow_html=True)

if errors:
    st.error("Some values are invalid:\n\n" + "\n".join(f"- **{key}**: {msg}" for key, msg in errors.items()))

st.subheader("Test connections")
st.caption(
    "Each test is a single small request. Nothing is written and no secret is shown."
)

CHECKS = [
    (
        f"LLM ({'Gemini' if settings.llm_provider == 'gemini' else 'Claude'})",
        lambda: check_llm(settings),
    ),
    ("Database", lambda: check_database(settings)),
    ("Timezone", lambda: check_timezone(settings)),
    ("Google credentials", lambda: check_google_credentials(settings)),
    ("Google login", lambda: check_google_token(settings, ctx=ctx)),
    ("Sheets", lambda: check_sheets(settings, ctx=ctx)),
    ("Calendar", lambda: check_calendar(settings, ctx=ctx)),
    ("Gmail", lambda: check_gmail(settings, ctx=ctx)),
    ("Scheduler worker", lambda: check_worker(settings)),
]

if "env_test_results" not in st.session_state:
    st.session_state["env_test_results"] = {}

with st.container(key="hb_panel_tests"):
    columns = st.columns(3)
    for index, (label, func) in enumerate(CHECKS):
        with columns[index % 3]:
            if st.button(f"Test {label}", width="stretch", key=f"test_{label}"):
                with st.spinner(f"Testing {label}..."):
                    try:
                        result = func()
                    except Exception as exc:  # noqa: BLE001 - show a friendly reason
                        result = None
                        st.session_state["env_test_results"][label] = (False, str(exc)[:300])
                if result is not None:
                    st.session_state["env_test_results"][label] = (result.ok, result.message)

results = st.session_state["env_test_results"]
for label, (ok, message) in results.items():
    if ok:
        st.success(f"{label}: {message}")
    else:
        st.warning(f"{label}: {message}")

st.subheader("Your Google account")
st.caption(
    "Each account connects its own Google login. Tokens are encrypted in the database and "
    "never shown here or in the activity log. Existing `token.json` logins are imported for "
    "the admin on first admin sign-in."
)
ui.google_account_panel(ctx)

st.subheader("Secrets and templates")
st.warning(
    "`.env`, `credentials.json` and `token.json` are secrets. Never commit or share them. "
    "This page never displays a secret in full."
)

template = env_template()
with st.expander("Copy .env template"):
    st.code(template, language="bash")
    st.download_button(
        "Download .env template",
        data=template,
        file_name=".env.example",
        mime="text/plain",
    )

st.caption(
    "Setup guide: README.md in this folder. Terminal report: "
    "`.venv\\Scripts\\python.exe -m hashbot.doctor`."
)
