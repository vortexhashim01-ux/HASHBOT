"""HASHBOT entry point and role-aware router.

Run with:  streamlit run app.py

The router is the authentication boundary. It renders the sign-in page until a
server-side session is valid, then registers only the pages that role may open.
Each page repeats the check through ``hashbot.ui.page``; manually requesting an
admin URL therefore fails even if the sidebar were bypassed.

Admin navigation (the single configured administrator):
    Admin Dashboard, Chat, Tasks, Approvals, Replies, Activity Log,
    Admin API Management, My API Configuration, Environment & APIs, Settings,
    Users
User navigation (normal accounts):
    Dashboard, Chat, Tasks, Approvals, Replies, My API Configuration, Settings
"""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

import hashbot.ui as ui
from hashbot.auth.policy import allowed_page_keys, default_page_key
from hashbot.auth.service import AuthService
from hashbot.auth.web import flash_google_message, handle_oauth_callback, render_login
from hashbot.config.settings import get_settings


@dataclass(frozen=True)
class PageDef:
    key: str
    script: str
    title: str
    icon: str


#: One icon family across the whole product: Material Symbols, outlined style.
PAGES: dict[str, PageDef] = {
    "admin-dashboard": PageDef(
        "admin-dashboard",
        "pages/8_Admin_Dashboard.py",
        "Admin Dashboard",
        ":material/shield:",
    ),
    "dashboard": PageDef(
        "dashboard", "pages/9_My_Dashboard.py", "Dashboard", ":material/home:"
    ),
    "chat": PageDef("chat", "pages/0_Chat.py", "Chat", ":material/chat:"),
    "tasks": PageDef("tasks", "pages/1_Tasks.py", "Tasks", ":material/task_alt:"),
    "approvals": PageDef(
        "approvals", "pages/2_Approvals.py", "Approvals", ":material/verified_user:"
    ),
    "replies": PageDef(
        "replies", "pages/6_Replies.py", "Replies", ":material/mark_email_read:"
    ),
    "activity-log": PageDef(
        "activity-log",
        "pages/3_Activity_Log.py",
        "Activity Log",
        ":material/history:",
    ),
    "admin-api": PageDef(
        "admin-api",
        "pages/11_Admin_API_Management.py",
        "Admin API Management",
        ":material/monitoring:",
    ),
    "api-keys": PageDef(
        "api-keys",
        "pages/10_My_API_Configuration.py",
        "My API Configuration",
        ":material/key:",
    ),
    "environment": PageDef(
        "environment",
        "pages/4_Environment_and_APIs.py",
        "Environment & APIs",
        ":material/extension:",
    ),
    "settings": PageDef(
        "settings", "pages/5_Settings.py", "Settings", ":material/settings:"
    ),
    "users": PageDef("users", "pages/7_Users.py", "Users", ":material/group:"),
}

#: Order of the sidebar groups inside one role (only allowed pages are added).
_NAV_ORDER: tuple[str, ...] = (
    "admin-dashboard",
    "dashboard",
    "chat",
    "tasks",
    "approvals",
    "replies",
    "activity-log",
    "admin-api",
    "api-keys",
    "environment",
    "settings",
    "users",
)


def build_navigation(role: str) -> list[st.Page]:
    allowed = set(allowed_page_keys(role))
    default_key = default_page_key(role)
    pages: list[st.Page] = []
    for key in _NAV_ORDER:
        if key not in allowed:
            continue
        definition = PAGES[key]
        pages.append(
            st.Page(
                definition.script,
                title=definition.title,
                icon=definition.icon,
                url_path=definition.key,
                default=key == default_key,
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
