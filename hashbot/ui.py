"""Shared Streamlit helpers (page setup, authentication, small widgets)."""

from __future__ import annotations

import hmac
import html

import streamlit as st

import hashbot.theme as theme
from hashbot.apis.providers import get_provider
from hashbot.app_context import AppContext
from hashbot.auth.models import ADMIN, USER, User
from hashbot.auth.policy import require_page
from hashbot.config.settings import PROJECT_ROOT, Settings, get_settings, invalidate_settings
from hashbot.core.timeutil import human_dt
from hashbot.google.oauth import CONNECT_SCOPES

LOGO = PROJECT_ROOT / "assets" / "hashbot_logo_transparent.png"
ICON = PROJECT_ROOT / "assets" / "hashbot_icon.png"

SESSION_KEY = "hashbot_auth_token"


def setup_page(title: str, icon: str | None = None) -> None:
    """Page title, the shared HASHBOT tab icon, the stylesheet, and the wordmark.

    Streamlit allows ``set_page_config`` once per script run. The router calls
    this first; page modules call it again through ``ui.page`` and only the
    theme/logo work is repeated.
    """
    if not st.session_state.get("_hb_page_configured"):
        page_icon = str(ICON) if ICON.exists() else (icon or "\U0001f916")
        st.set_page_config(
            page_title=f"{title} - HASHBOT", page_icon=page_icon, layout="wide"
        )
        st.session_state["_hb_page_configured"] = True
    theme.apply_theme()
    apply_logo()


def mark_chat_page() -> None:
    """Let the shared stylesheet narrow the column on the chat page only."""
    theme.mark_chat_page()


def welcome_block() -> None:
    """Decorative empty-chat orb (constant markup from theme.py)."""
    theme.welcome_block()


def apply_logo() -> None:
    """Put the wordmark in the top-left corner, the way a real site does."""
    if not LOGO.exists():
        return
    try:
        st.logo(
            str(LOGO),
            size="large",
            icon_image=str(ICON) if ICON.exists() else None,
        )
    except Exception:  # noqa: BLE001 - a missing logo must never break a page
        return


def sidebar_brand() -> None:
    with st.sidebar:
        with st.container(key="hb_brand"):
            st.caption("Your private assistant. Each account keeps its own data.")


def base_url(settings: Settings) -> str:
    """The public URL of the app, used as the Google OAuth redirect URI."""
    configured = settings.public_url
    if configured:
        return configured.rstrip("/")
    try:
        headers = st.context.headers
        host = headers.get("Host") or headers.get("host") or "localhost:8501"
        proto = (
            headers.get("X-Forwarded-Proto")
            or headers.get("x-forwarded-proto")
            or "http"
        )
        return f"{proto}://{host}".rstrip("/")
    except Exception:  # noqa: BLE001 - bare mode / tests
        return "http://localhost:8501"


# --------------------------------------------------------------------- auth
def auth_service():  # noqa: ANN201 - AuthService, imported lazily
    from hashbot.auth.service import AuthService

    return AuthService(get_settings())


def current_user() -> User | None:
    token = st.session_state.get(SESSION_KEY)
    return auth_service().user_for_token(token)


def sign_in(token: str) -> None:
    st.session_state[SESSION_KEY] = token


def sign_out() -> None:
    token = st.session_state.pop(SESSION_KEY, None)
    auth_service().logout(token)
    st.session_state.pop("conversation_id", None)
    st.rerun()


def page(
    title: str,
    icon: str | None = None,
    *,
    page_key: str | None = None,
    admin_only: bool = False,
    user_only: bool = False,
) -> AppContext:
    """Shared page preamble: configuration, sign-in check, RBAC, sidebar.

    The role check happens on the server for every script run. Hiding a nav item
    is only cosmetic; this function is the actual gate. ``page_key`` must match
    the key in ``hashbot.auth.policy`` so a page cannot be opened by a role that
    the router would not show it to.
    """
    setup_page(title, icon)
    user = current_user()
    if user is None:
        st.error("Your session has ended. Please sign in again.")
        st.stop()
    key = page_key or title.strip().lower().replace(" ", "-")
    try:
        require_page(user.role, key)
    except PermissionError as exc:
        st.error(str(exc))
        st.stop()
    if admin_only and user.role != ADMIN:
        st.error("Administrator access is required for this page.")
        st.stop()
    if user_only and user.role != USER:
        st.error("This page is for standard user accounts.")
        st.stop()
    if not guard_password(get_settings()):
        st.stop()
    ctx = AppContext(get_settings(), user=user)
    sidebar_brand()
    sidebar_account(ctx)
    return ctx


def sidebar_account(ctx: AppContext) -> None:
    user = ctx.user
    if user is None:
        return
    with st.sidebar:
        st.divider()
        st.caption(f"**{user.name}**")
        st.caption(user.email)
        role_label = "ADMIN" if user.is_admin else "USER"
        st.caption(f"Role: {role_label}")
        info = ctx.credential_info()
        if info["configured"]:
            st.caption(
                f"AI key: {info['provider_name']} - {info['key_source_label'].lower()}"
            )
        else:
            st.caption("AI key: not configured")
        connection = ctx.google_connection()
        if connection.connected:
            st.caption(f"Google: {connection.account_email or 'connected'}")
        else:
            st.caption("Google: not connected")
        left, right = st.columns(2)
        with left:
            if st.button("Log out", width="stretch", key="hashbot_logout"):
                sign_out()
        with right:
            if st.button("Settings", width="stretch", key="hashbot_go_settings"):
                try:
                    st.switch_page("pages/5_Settings.py")
                except Exception:  # noqa: BLE001 - page not registered in a bare test
                    pass


# ------------------------------------------------------------ Google account
SCOPE_LABELS: tuple[tuple[str, str], ...] = (
    ("sheets", "Google Sheets - read and update the task sheet"),
    ("calendar", "Google Calendar - read and create events"),
    ("gmail", "Gmail - create drafts and send email you approve"),
    ("gmail_read", "Gmail inbox reading - see and answer replies"),
)


def google_account_panel(ctx: AppContext, *, allow_disconnect: bool = True) -> None:
    """Connect/reconnect/disconnect this user's own Google account."""
    connection = ctx.google_connection()
    if connection.connected:
        st.success(f"Connected as {connection.account_email or 'your Google account'}.")
        labels = {
            CONNECT_SCOPES[key]: label
            for key, label in SCOPE_LABELS
            if CONNECT_SCOPES[key] in connection.scopes
        }
        missing = [
            label for key, label in SCOPE_LABELS if CONNECT_SCOPES[key] not in connection.scopes
        ]
        if connection.scopes:
            st.caption("Granted: " + "; ".join(labels.values() or ("Google sign-in only",)))
        if missing:
            st.caption("Not granted: " + "; ".join(missing))

    chosen = _scope_checkboxes(ctx)
    url = _connect_url(ctx, chosen)
    if url:
        st.markdown(
            f'<a class="hb-oauth-btn" href="{html.escape(url)}" target="_self">'
            f'{"Reconnect Google" if connection.connected else "Connect Google"}</a>',
            unsafe_allow_html=True,
        )
        st.caption(
            "You will be sent to Google, then back here. HASHBOT only receives the "
            "permissions you tick above."
        )
    else:
        st.warning(
            "Google OAuth is not configured. Add credentials.json (see MULTIUSER_SETUP.md)."
        )

    if connection.connected and allow_disconnect:
        confirm = st.checkbox(
            "I want to disconnect my Google account",
            key=f"confirm_disconnect_google_{ctx.user.id if ctx.user else ''}",
        )
        if st.button(
            "Disconnect Google", disabled=not confirm, key="disconnect_google_button"
        ):
            try:
                auth_service().disconnect_google(user=ctx.user)
                st.success("Google disconnected. Your HASHBOT data is unchanged.")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not disconnect Google: {str(exc)[:200]}")


def _scope_checkboxes(ctx: AppContext) -> list[str]:
    connection = ctx.google_connection()
    st.caption("Choose what HASHBOT may access. Nothing is requested until you connect.")
    chosen: list[str] = []
    cols = st.columns(2)
    for index, (key, label) in enumerate(SCOPE_LABELS):
        default = True if key in {"sheets", "calendar", "gmail"} else ctx.settings.gmail_read_enabled
        if connection.connected and connection.scopes:
            default = CONNECT_SCOPES[key] in connection.scopes
        with cols[index % 2]:
            if st.checkbox(label, value=default, key=f"scope_{key}_{ctx.user.id if ctx.user else ''}"):
                chosen.append(CONNECT_SCOPES[key])
    return chosen


def _connect_url(ctx: AppContext, scopes: list[str]) -> str | None:
    if ctx.user is None:
        return None
    try:
        oauth = auth_service().google_oauth()
        ok, _ = oauth.configured()
        if not ok:
            return None
        return oauth.connect_url(
            user_id=ctx.user.id, base_url=base_url(ctx.settings), scopes=scopes
        )
    except Exception:  # noqa: BLE001 - the panel shows the configuration warning
        return None


# ---------------------------------------------------------------- small bits
def reload_settings() -> Settings:
    invalidate_settings()
    return get_settings()


def google_banner(ctx: AppContext) -> None:
    if not ctx.google_connected:
        st.info(
            "Connect your own Google account on the **Settings** page to switch on Tasks, "
            "Calendar and Email. Chat works without it."
        )
    elif ctx.google_error:
        st.warning(
            "Google needs attention: "
            + ctx.google_error
            + " Open **Settings** to reconnect. Chat still works."
        )


def api_configuration_link(label: str = "Open My API Configuration", *, key: str = "go_api_keys_link") -> None:
    """Button that jumps to the personal API configuration page (if registered)."""
    if st.button(label, key=key, width="stretch"):
        try:
            st.switch_page("pages/10_My_API_Configuration.py")
        except Exception:  # noqa: BLE001 - page not registered in a bare test
            pass


def get_api_key_link(provider: str, *, label: str = "Get API Key ↗", key: str | None = None) -> None:
    """Official provider key page as a plain external link (constant URL)."""
    info = get_provider(provider)
    st.markdown(
        f'<a class="hb-key-get" href="{html.escape(info.console_url)}" '
        f'target="_blank" rel="noopener noreferrer">'
        f'{html.escape(label)}</a>',
        unsafe_allow_html=True,
    )


def llm_missing_banner(ctx: AppContext | None = None, provider: str | None = None) -> None:
    """Actionable message when this account has no usable AI key.

    It never falls back to another account's key: a normal USER is sent to
    their own My API Configuration page, and an ADMIN may also see the
    app-level ``.env`` option.
    """
    if ctx is None:
        selected = (provider or "gemini").strip().lower()
        info = get_provider(selected)
        st.warning(
            f"**HASHBOT needs a {info.name} API key before it can chat.**\n\n"
            f"Open **My API Configuration**, paste your own key and click **Save key**. "
            f"Get a key at {info.console_url}."
        )
        return

    selected = ctx.settings.llm_provider
    info = get_provider(selected)
    message = ctx.missing_llm_message()
    lines = [message]
    if ctx.user is not None and ctx.user.role == ADMIN:
        lines.append(
            "As the administrator you can save your own key on My API Configuration (it takes "
            f"priority), or set `{info.key_env}` in `.env` as the app-level key."
        )
    else:
        lines.append(
            f"1. Click **Get API Key** below to open the official {info.console_label} page.\n"
            "2. Create and copy your key.\n"
            "3. Open **My API Configuration**, paste it into the "
            f"{info.name} field and click **Save key**.\n"
            "4. Click **Test Connection** to confirm it works."
        )
    st.warning("**Your own API key is needed before chat and automations can run.**\n\n" + "\n\n".join(lines))
    left, right = st.columns(2)
    with left:
        api_configuration_link(key="missing_key_open_config")
    with right:
        get_api_key_link(selected, key="missing_key_get_key")


def reminder_list(ctx: AppContext, limit: int = 5) -> None:
    reminders = ctx.repos.reminders.list(include_delivered=True, limit=limit)
    if not reminders:
        return
    with st.expander(f"Reminders ({len(reminders)})", expanded=False):
        for reminder in reminders:
            when = human_dt(reminder.remind_at, ctx.settings.tz)
            delivered = "done" if reminder.delivered_at else "pending"
            st.caption(f"{when} - {delivered} - {reminder.kind.replace('_', ' ')}")
            st.write(reminder.text[:400])


def pending_count(ctx: AppContext) -> int:
    return len(ctx.repos.pending.list(statuses=["pending"], limit=100))


def guard_password(settings: Settings) -> bool:
    """Optional extra password gate (HASHBOT_ACCESS_PASSWORD).

    Kept for existing deployments; account sign-in is the primary gate now.
    """
    if not settings.access_password:
        return True
    if st.session_state.get("hashbot_unlocked"):
        return True

    st.title("HASHBOT is locked")
    st.write("Enter the access password from your .env file.")
    entered = st.text_input("Password", type="password", key="hashbot_password_input")
    if st.button("Unlock", type="primary"):
        if hmac.compare_digest(entered, settings.access_password):
            st.session_state["hashbot_unlocked"] = True
            st.rerun()
        st.error("That password does not match.")
    return False
