"""HASHBOT entry point and role-aware router.

Run with:  streamlit run app.py

The router is the authentication boundary. It renders the sign-in page until a
server-side session is valid, then registers only the pages that role may open.
Each page repeats the check through ``hashbot.ui.page``; manually requesting an
admin URL therefore fails even if the sidebar were bypassed.

Admin navigation:  Chat, Tasks, Approvals, Activity Log, Environment & APIs,
                   Settings, Replies, Users
User navigation:   Chat, Approvals, Replies, Settings
"""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

import hashbot.ui as ui
from hashbot.auth.policy import allowed_page_keys
from hashbot.auth.service import AuthService
from hashbot.auth.web import flash_google_message, handle_oauth_callback, render_login
from hashbot.config.settings import get_settings


@dataclass(frozen=True)
class PageDef:
    key: str
    script: str
    title: str
    icon: str


PAGES: dict[str, PageDef] = {
    "chat": PageDef("chat", "pages/0_Chat.py", "Chat", "💬"),
    "tasks": PageDef("tasks", "pages/1_Tasks.py", "Tasks", "✅"),
    "approvals": PageDef("approvals", "pages/2_Approvals.py", "Approvals", "🔐"),
    "activity-log": PageDef(
        "activity-log", "pages/3_Activity_Log.py", "Activity Log", "📜"
    ),
    "environment": PageDef(
        "environment", "pages/4_Environment_and_APIs.py", "Environment & APIs", "🔑"
    ),
    "settings": PageDef("settings", "pages/5_Settings.py", "Settings", "⚙️"),
    "replies": PageDef("replies", "pages/6_Replies.py", "Replies", "📨"),
    "users": PageDef("users", "pages/7_Users.py", "Users", "👥"),
}


def build_navigation(role: str) -> list[st.Page]:
    pages: list[st.Page] = []
    for key in allowed_page_keys(role):
        definition = PAGES[key]
        pages.append(
            st.Page(
                definition.script,
                title=definition.title,
                icon=definition.icon,
                url_path=definition.key,
                default=key == "chat",
            )
        )
    return pages


settings = get_settings()
ui.setup_page("HASHBOT")

# Optional extra shared lock kept from the single-user app. Sign-in is the
# primary gate; this only applies when HASHBOT_ACCESS_PASSWORD is set.
if not ui.guard_password(settings):
    st.stop()

auth = AuthService(settings)
# A Google redirect lands here with ?code=...&state=...; finish it before
# rendering anything, then rerun without the query string.
handle_oauth_callback(settings, auth)

user = ui.current_user()
if user is None:
    render_login(settings, auth)
    st.stop()

navigation = st.navigation(build_navigation(user.role))
flash_google_message()
navigation.run()
