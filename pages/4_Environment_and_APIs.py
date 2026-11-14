"""Environment & APIs page: what is configured, what is missing, and how to test it.

Everything on this page comes from ``hashbot.config.api_registry`` (the single
source of truth) and ``hashbot.core.health`` (the same checks the doctor CLI
runs), so the page and the terminal report can never drift apart.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.config.api_registry import (
    CATEGORY_ORDER,
    entries_for_category,
    env_template,
)
from hashbot.config.settings import get_settings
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
from hashbot.tools.errors import ToolError

ui.setup_page("Environment & APIs", "ðŸ”‘")
settings = get_settings()
if not ui.guard_password(settings):
    st.stop()
ctx = ui.context()
ui.sidebar_brand()

st.title("ðŸ”‘ Environment & APIs")
st.caption(
    "Which settings HASHBOT needs, which are filled, and where each value comes from. "
    "Secrets are always masked."
)

rows = status_rows(settings)
errors = validation_errors(settings)

st.info(summary_line(rows, settings))

BADGES = {
    "filled": "ðŸŸ¢ Filled",
    "missing_required": "ðŸ”´ Missing, required",
    "missing_optional": "âšª Missing, optional",
    "default": "ðŸ”µ Using default",
}

for category in CATEGORY_ORDER:
    entries = entries_for_category(category)
    if not entries:
        continue
    with st.expander(f"{category} ({len(entries)})", expanded=category in {"LLM", "Google"}):
        table = []
        for info in entries:
            row = next(item for item in rows if item.info.key == info.key)
            table.append(
                {
                    "Status": BADGES[row.status],
                    "Variable": info.key,
                    "Value": row.display or "â€”",
                    "Source": row.source,
                    "Required for": info.required_for or "â€”",
                    "What it's for": info.purpose,
                    "Where to get it": info.get_it_from,
                    "Cost / free tier": info.cost_or_free_tier,
                    "Impact if missing": info.impact_if_missing,
                }
            )
        st.dataframe(table, width="stretch", hide_index=True)

if errors:
    st.error("Some values are invalid:\n\n" + "\n".join(f"- **{key}**: {msg}" for key, msg in errors.items()))

st.divider()
st.subheader("Test connections")
st.caption(
    "Each test is a single small request. Nothing is written and no secret is shown."
)

CHECKS = [
    (f"LLM ({'Gemini' if settings.llm_provider == 'gemini' else 'Claude'})", check_llm),
    ("Database", check_database),
    ("Timezone", check_timezone),
    ("Google credentials", check_google_credentials),
    ("Google login", check_google_token),
    ("Sheets", check_sheets),
    ("Calendar", check_calendar),
    ("Gmail", check_gmail),
    ("Scheduler worker", check_worker),
]

if "env_test_results" not in st.session_state:
    st.session_state["env_test_results"] = {}

columns = st.columns(3)
for index, (label, func) in enumerate(CHECKS):
    with columns[index % 3]:
        if st.button(f"Test: {label}", width="stretch", key=f"test_{label}"):
            with st.spinner(f"Testing {label}..."):
                try:
                    result = func(settings)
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

st.divider()
st.subheader("Google")
st.caption(
    "One OAuth flow and one `token.json` cover Sheets, Calendar and Gmail. "
    "If you change scopes (for example by turning on email reading), delete the token "
    "and sign in again."
)

gcol1, gcol2 = st.columns(2)
with gcol1:
    if st.button("Reconnect Google", type="primary", width="stretch"):
        if not ctx.settings.credentials_path.exists():
            st.error(
                f"{ctx.settings.credentials_path.name} is missing. Download the OAuth client "
                "JSON from Google Cloud and save it in this folder first."
            )
        else:
            try:
                with st.spinner("Opening your browser for Google sign-in..."):
                    ctx.google_auth().connect()
                st.success("Google connected. token.json saved.")
                ui.reload_settings()
                st.rerun()
            except ToolError as exc:
                st.error(exc.message)
            except Exception as exc:  # noqa: BLE001
                st.error(f"Google sign-in failed: {str(exc)[:300]}")
with gcol2:
    confirm_forget = st.checkbox(
        "I want to forget the saved Google login", key="confirm_forget_google"
    )
    if st.button("Delete token.json", disabled=not confirm_forget, width="stretch"):
        ctx.google_auth().disconnect()
        st.success("token.json deleted. Click Reconnect Google to sign in again.")
        st.rerun()

st.divider()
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
