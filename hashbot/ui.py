"""Shared Streamlit helpers (page setup, password gate, small widgets)."""

from __future__ import annotations

import hmac

import streamlit as st

from hashbot.app_context import AppContext
from hashbot.config.settings import PROJECT_ROOT, Settings, get_settings, invalidate_settings
from hashbot.core.timeutil import human_dt

LOGO = PROJECT_ROOT / "assets" / "hashbot_logo_transparent.png"
ICON = PROJECT_ROOT / "assets" / "hashbot_icon.png"


def setup_page(title: str, icon: str | None = None) -> None:
    """Page title, the shared HASHBOT tab icon, and the corner wordmark."""
    page_icon = str(ICON) if ICON.exists() else (icon or "\U0001f916")
    st.set_page_config(page_title=f"{title} - HASHBOT", page_icon=page_icon, layout="wide")
    apply_logo()


def apply_logo() -> None:
    """Put the wordmark in the top-left corner, the way a real site does.

    Streamlit renders it at the top of the sidebar while the sidebar is open and in
    the app header once the sidebar is collapsed, so the brand never disappears.
    """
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
        st.caption("Your local assistant. Nothing leaves this machine except LLM requests.")


def context() -> AppContext:
    """Build the app context for this script run."""
    return AppContext(get_settings())


def guard_password(settings: Settings) -> bool:
    """Optional password gate (HASHBOT_ACCESS_PASSWORD)."""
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


def reload_settings() -> Settings:
    invalidate_settings()
    return get_settings()


def google_banner(ctx: AppContext) -> None:
    if ctx.google_error:
        st.warning(
            "Google needs attention: "
            + ctx.google_error
            + " Open **Environment & APIs** to reconnect. Chat still works."
        )


def llm_missing_banner(provider: str = "gemini") -> None:
    if provider == "anthropic":
        st.warning(
            "**HASHBOT needs an Anthropic API key before it can chat.**\n\n"
            "1. Copy `.env.example` to `.env` (if you have not already).\n"
            "2. Open `.env` and set `ANTHROPIC_API_KEY=sk-ant-...`.\n"
            "3. Restart the app.\n\n"
            "Get a key at platform.claude.com -> Settings -> API keys. API billing is separate "
            "from a claude.ai subscription."
        )
        return
    st.warning(
        "**HASHBOT needs a free Gemini API key before it can chat.**\n\n"
        "1. Go to **aistudio.google.com/apikey** and click **Create API key** "
        "(no card needed).\n"
        "2. Open `.env` and set `GEMINI_API_KEY=` followed by the key "
        "(it usually starts with `AIza` or `AQ.`).\n"
        "3. Click **Reload .env** in the sidebar, or restart the app.\n\n"
        "On the free tier Google may use your content to improve its products. "
        "The paid tier opts out."
    )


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
