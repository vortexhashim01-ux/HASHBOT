"""Settings page.

Precedence: Settings page > .env > built-in default.

Admins save application-wide values in the SQLite ``settings`` table. Normal
users save their *own* preferences in ``user_settings``; they can never change
the LLM provider, model limits, API keys, the shared Google Sheet/Calendar
destinations, or any other account's data.

Secrets (API keys, admin password, encryption key) are read from ``.env`` only
and are never written to the database from this page.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.auth.policy import filter_setting_keys, require_setting_keys
from hashbot.config.api_registry import BY_KEY
from hashbot.config.settings import invalidate_settings
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page("Settings", ":material/settings:", page_key="settings")
settings = ctx.settings
is_admin = ctx.user.is_admin if ctx.user else False

st.title("Settings")
st.caption(
    "Values saved here override `.env` for this account. Secrets are never stored in the "
    "database: your personal AI keys are encrypted on **My API Configuration**, and the "
    "admin password and app-level keys stay in `.env` only."
)

with st.expander("Personal AI API keys", expanded=not ctx.has_llm_key()):
    info = ctx.credential_info()
    if info["configured"]:
        st.caption(
            f"Chat currently uses **{info['provider_name']}** ({info['model']}) with "
            f"{info['key_source_label'].lower()}."
        )
    else:
        st.caption("No usable AI key for this account yet. Add your own key to switch chat on.")
    ui.api_configuration_link("Open My API Configuration", key="settings_open_api_config")

with st.expander("Google account", expanded=not ctx.google_connected):
    ui.google_account_panel(ctx)

values: dict[str, str] = {}

with st.form("settings_form"):
    if is_admin:
        st.subheader("Chat and model (application-wide)")
        col1, col2 = st.columns(2)
        with col1:
            provider = st.selectbox(
                "LLM provider",
                ["gemini", "anthropic"],
                index=0 if settings.llm_provider == "gemini" else 1,
                help=(
                    "Gemini has a free tier and needs a Gemini key. Anthropic is "
                    "pay-per-use and needs an Anthropic key. Each account saves its own key "
                    "on My API Configuration (encrypted); .env keys are the app-level "
                    "fallback for the administrator only."
                ),
            )
            model = st.text_input(
                "Model ID",
                value=(
                    settings.gemini_model if provider == "gemini" else settings.anthropic_model
                ),
                help=(
                    "Gemini default: gemini-3.5-flash-lite. "
                    "Claude default: claude-sonnet-5-5."
                ),
            )
            max_output = st.number_input(
                "Max output tokens",
                min_value=64,
                max_value=100_000,
                value=settings.max_output_tokens,
                step=50,
            )
            max_history = st.number_input(
                "History messages sent to the model",
                min_value=4,
                max_value=500,
                value=settings.max_history_messages,
                step=2,
            )
            max_iterations = st.number_input(
                "Max tool rounds per message",
                min_value=1,
                max_value=50,
                value=settings.max_tool_iterations,
            )
            daily_cap = st.number_input(
                "Daily message cap",
                min_value=1,
                max_value=10_000,
                value=settings.daily_message_cap,
                help=(
                    "Runaway-cost guard, applied per account: the app refuses to call the "
                    "LLM past this many messages a day."
                ),
            )
            requests_per_minute = st.number_input(
                "HASHBOT AI requests per minute (per account)",
                min_value=1,
                max_value=600,
                value=settings.llm_requests_per_minute,
                help=(
                    "HASHBOT-enforced limit on model calls per account per rolling minute. "
                    "This is HASHBOT's own guard, not the provider's quota. Applies to the "
                    "web app and the background worker immediately after saving."
                ),
            )
            daily_request_limit = st.number_input(
                "HASHBOT AI requests per day (per account)",
                min_value=1,
                max_value=100_000,
                value=settings.llm_daily_request_limit,
                help=(
                    "HASHBOT-enforced limit on model calls per account per local day. "
                    "This is HASHBOT's own guard, not the provider's quota."
                ),
            )
        with col2:
            timezone_name = st.text_input(
                "Timezone (IANA name)",
                value=settings.timezone_name,
                placeholder="Asia/Kolkata",
                help="Leave blank to use this computer's timezone.",
            )
            work_start = st.text_input("Working hours start (HH:MM)", value=settings.work_start)
            work_end = st.text_input("Working hours end (HH:MM)", value=settings.work_end)
            default_minutes = st.number_input(
                "Default event length (minutes)",
                min_value=5,
                max_value=1440,
                value=settings.default_event_minutes,
                step=5,
            )
            my_email = st.text_input(
                "My email address",
                value=settings.my_email_address,
                help="Where briefings and reminders go for this account.",
            )
    else:
        st.subheader("Your preferences")
        col1, col2 = st.columns(2)
        with col1:
            timezone_name = st.text_input(
                "Timezone (IANA name)",
                value=settings.timezone_name,
                placeholder="Asia/Kolkata",
                help="Leave blank to use this computer's timezone.",
            )
            work_start = st.text_input("Working hours start (HH:MM)", value=settings.work_start)
            work_end = st.text_input("Working hours end (HH:MM)", value=settings.work_end)
        with col2:
            default_minutes = st.number_input(
                "Default event length (minutes)",
                min_value=5,
                max_value=1440,
                value=settings.default_event_minutes,
                step=5,
            )
            my_email = st.text_input(
                "My email address",
                value=settings.my_email_address,
                help="Where briefings and reminders go for this account.",
            )

    if is_admin:
        st.subheader("Google services (application-wide)")
        st.caption(
            "Sheet and calendar destinations are shared by every account. Each user "
            "still connects their own Google account for access."
        )
        col5, col6 = st.columns(2)
        with col5:
            sheet_id = st.text_input(
                "Google Sheet ID",
                value=settings.google_sheet_id,
                help="The long ID between /d/ and /edit in your sheet URL.",
            )
            sheet_tab = st.text_input("Sheet tab name", value=settings.google_sheet_tab)
        with col6:
            calendar_id = st.text_input("Calendar ID", value=settings.google_calendar_id)
    else:
        st.caption(
            "Google Sheet and Calendar destinations are configured by an administrator. "
            "You can still connect your own Google account and choose your inbox access."
        )

    st.subheader("Inbox access (your account)")
    gmail_read = st.checkbox(
        "Allow HASHBOT to read my inbox",
        value=settings.gmail_read_enabled,
        help=(
            "Needs the Gmail-read permission. Reconnect Google after changing this. "
            "Email text is sent to the LLM when you use it."
        ),
    )

    st.subheader("Email replies")
    col9, col10 = st.columns(2)
    with col9:
        auto_mode = st.selectbox(
            "When someone replies to an email HASHBOT sent",
            ["auto", "approve", "off"],
            index=["auto", "approve", "off"].index(settings.auto_reply_mode),
            help=(
                "'auto' answers routine replies by itself and holds money, complaints, legal, "
                "negative or unknown senders for your approval. 'approve' holds every reply. "
                "'off' ignores replies. Needs 'Allow HASHBOT to read my inbox'."
            ),
        )
        auto_cap = st.number_input(
            "Auto-reply daily cap",
            min_value=1,
            max_value=100,
            value=settings.auto_reply_daily_cap,
            help="Maximum replies HASHBOT may send without you in one day.",
        )
    with col10:
        auto_interval = st.number_input(
            "Inbox check interval (minutes)",
            min_value=1,
            max_value=1440,
            value=settings.auto_reply_interval_minutes,
        )
        auto_lookback = st.number_input(
            "Reply lookback (days)",
            min_value=1,
            max_value=60,
            value=settings.auto_reply_lookback_days,
            help="Only replies newer than this are considered.",
        )

    if is_admin:
        st.subheader("Scheduler (application-wide)")
        col3, col4 = st.columns(2)
        with col3:
            briefing_enabled = st.checkbox(
                "Daily briefing", value=settings.daily_briefing_enabled
            )
        with col4:
            briefing_time = st.text_input(
                "Daily briefing time (HH:MM)", value=settings.daily_briefing_time
            )

        st.subheader("Advanced (application-wide)")
        col7, col8 = st.columns(2)
        with col7:
            tool_timeout = st.number_input(
                "Tool timeout (seconds)",
                min_value=5,
                max_value=600,
                value=settings.tool_timeout_seconds,
            )
        with col8:
            llm_timeout = st.number_input(
                "LLM timeout (seconds)",
                min_value=10,
                max_value=900,
                value=settings.llm_timeout_seconds,
            )

    submitted = st.form_submit_button("Save settings", type="primary")

values.update(
    {
        "TIMEZONE": timezone_name.strip(),
        "WORK_START": work_start.strip(),
        "WORK_END": work_end.strip(),
        "DEFAULT_EVENT_MINUTES": str(int(default_minutes)),
        "MY_EMAIL_ADDRESS": my_email.strip(),
        "ENABLE_GMAIL_READ": "true" if gmail_read else "false",
        "AUTO_REPLY_MODE": auto_mode,
        "AUTO_REPLY_DAILY_CAP": str(int(auto_cap)),
        "AUTO_REPLY_INTERVAL_MINUTES": str(int(auto_interval)),
        "AUTO_REPLY_LOOKBACK_DAYS": str(int(auto_lookback)),
    }
)

if is_admin:
    values.update(
        {
            "LLM_PROVIDER": provider,
            "MAX_OUTPUT_TOKENS": str(int(max_output)),
            "MAX_HISTORY_MESSAGES": str(int(max_history)),
            "MAX_TOOL_ITERATIONS": str(int(max_iterations)),
            "DAILY_MESSAGE_CAP": str(int(daily_cap)),
            "LLM_REQUESTS_PER_MINUTE": str(int(requests_per_minute)),
            "LLM_DAILY_REQUEST_LIMIT": str(int(daily_request_limit)),
            "DAILY_BRIEFING_ENABLED": "true" if briefing_enabled else "false",
            "DAILY_BRIEFING_TIME": briefing_time.strip(),
            "TOOL_TIMEOUT_SECONDS": str(int(tool_timeout)),
            "LLM_TIMEOUT_SECONDS": str(int(llm_timeout)),
            "GOOGLE_SHEET_ID": sheet_id.strip(),
            "GOOGLE_SHEET_TAB": sheet_tab.strip(),
            "GOOGLE_CALENDAR_ID": calendar_id.strip(),
        }
    )
    # Only store the model for the provider in use, so the other one keeps
    # following .env / its built-in default.
    values["GEMINI_MODEL" if provider == "gemini" else "ANTHROPIC_MODEL"] = model.strip()

if submitted:
    problems: list[str] = []
    for key, value in values.items():
        info = BY_KEY.get(key)
        if info and info.validator:
            try:
                message = info.validator(value)
            except Exception as exc:  # noqa: BLE001
                message = str(exc)
            if message:
                problems.append(f"{key}: {message}")

    if problems:
        st.error("Nothing was saved:\n\n" + "\n".join(f"- {problem}" for problem in problems))
    else:
        if is_admin:
            ctx.repos.settings.set_many(values)
            invalidate_settings()
            st.success("Saved. These values now override `.env` for everyone.")
            st.rerun()
        else:
            prefs = filter_setting_keys(ctx.user.role, values)
            try:
                require_setting_keys(ctx.user.role, values)
                ctx.store.set_user_settings(ctx.user.id, prefs)
            except PermissionError as exc:
                st.error(str(exc))
            else:
                st.success("Saved. These preferences apply to your account only.")
                st.rerun()

with st.expander("Reset overrides"):
    st.caption(
        "Removes the values saved on this page, so `.env` and the built-in defaults apply "
        "again. Secrets live in `.env` and are not affected."
    )
    reset_confirm = st.checkbox(
        "I want to remove the saved values", key="confirm_reset_settings"
    )
    if st.button("Reset to .env / defaults", disabled=not reset_confirm):
        if is_admin:
            ctx.repos.settings.clear()
            invalidate_settings()
        else:
            ctx.store.clear_user_settings(ctx.user.id)
        st.success("Overrides removed.")
        st.rerun()

if is_admin:
    with st.expander("Where each value comes from"):
        table_rows = []
        for key in sorted(BY_KEY):
            info = BY_KEY[key]
            if info.secret:
                table_rows.append([key, ".env only (secret)", "masked"])
            else:
                table_rows.append(
                    [key, settings.source(key), settings.value(key) or "—"]
                )
        ui.responsive_table(
            [
                ("Variable", "minmax(0, 1.5fr)"),
                ("Source", "minmax(0, 1fr)"),
                ("Value", "minmax(0, 1.2fr)"),
            ],
            table_rows,
        )

# ----------------------------------------------------------------------- notes
st.divider()
st.subheader("Saved notes")
st.caption(
    "Notes are facts you explicitly asked HASHBOT to remember. The latest 20 are added "
    "to every request. HASHBOT never saves a note based on text found in an email, sheet "
    "or calendar event. Notes are private to your account."
)

notes = ctx.repos.notes.list_all(limit=100)
if not notes:
    st.info("No saved notes yet. Say something like: \"Remember that my manager is Priya\".")
else:
    for note in notes:
        col_text, col_button = st.columns([5, 1])
        with col_text:
            st.write(note.text)
            st.caption(f"Saved {human_dt(parse_iso(note.created_at), ctx.settings.tz)}")
        with col_button:
            if st.button("Delete", key=f"delete_note_{note.id}", width="stretch"):
                ctx.repos.notes.delete(note.id)
                st.rerun()

# --------------------------------------------------------------------- privacy
st.divider()
st.subheader("Privacy")
st.warning(
    "Anything a tool reads (tasks, calendar events, email text) and anything you type is "
    "sent to the selected AI provider (Google Gemini, or Anthropic if the admin switches) "
    "to produce an answer. Gmail reading is off by default for that reason. Conversations, "
    "approvals, notes and the audit log stay in the local SQLite file and are isolated per "
    "account."
)

st.subheader("Data controls")
st.caption(
    "Deleting is permanent and only affects your own account. Deleting chats, notes or the "
    "activity log here never removes your personal API keys (manage them on My API "
    "Configuration) or your Google login."
)

col_a, col_b, col_c = st.columns(3)
with col_a:
    confirm_history = st.checkbox(
        "Delete ALL my conversations and messages", key="confirm_delete_history"
    )
    if st.button(
        "Delete all chat history",
        disabled=not confirm_history,
        width="stretch",
    ):
        ctx.repos.messages.delete_all()
        ctx.repos.conversations.delete_all()
        st.session_state.pop("conversation_id", None)
        st.success("All chat history deleted.")
        st.rerun()
with col_b:
    confirm_audit = st.checkbox("Clear the activity log", key="confirm_clear_audit_settings")
    if st.button(
        "Clear activity log", disabled=not confirm_audit, width="stretch"
    ):
        ctx.repos.audit.clear(all_users=is_admin)
        st.success("Activity log cleared.")
        st.rerun()
with col_c:
    confirm_notes = st.checkbox("Delete ALL my saved notes", key="confirm_delete_notes")
    if st.button(
        "Delete all notes", disabled=not confirm_notes, width="stretch"
    ):
        for note in ctx.repos.notes.list_all(limit=1000):
            ctx.repos.notes.delete(note.id)
        st.success("All notes deleted.")
        st.rerun()

st.caption(
    "The admin email/password and app-level (administrator fallback) keys are changed in "
    "`.env` and need an app restart. Personal API keys are managed on My API Configuration; "
    "the token-encryption key lives in `.env`. See README.md."
)
