"""Temporary audit harness: renders the real page scripts without authentication.

This file is NOT part of HASHBOT. It exists only so the UI can be measured in a
headless browser; delete it after the audit.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

import hashbot.ui as ui
from hashbot.app_context import AppContext
from hashbot.auth.models import ADMIN, USER, User
from hashbot.auth.policy import allowed_page_keys
from hashbot.config.settings import get_settings

ROOT = Path(__file__).resolve().parent

PAGES: dict[str, tuple[str, str, str]] = {
    "chat": ("0_Chat.py", "Chat", "💬"),
    "tasks": ("1_Tasks.py", "Tasks", "✅"),
    "approvals": ("2_Approvals.py", "Approvals", "🔐"),
    "activity-log": ("3_Activity_Log.py", "Activity Log", "📜"),
    "environment": ("4_Environment_and_APIs.py", "Environment & APIs", "🔑"),
    "settings": ("5_Settings.py", "Settings", "⚙️"),
    "replies": ("6_Replies.py", "Replies", "📨"),
    "users": ("7_Users.py", "Users", "👥"),
}

params = st.query_params
role = (params.get("role") or ADMIN).upper()
if role not in {ADMIN, USER}:
    role = ADMIN

user = User(
    id="probe-user",
    email="probe@example.com",
    display_name="Probe Admin" if role == ADMIN else "Probe User",
    role=role,
    auth_provider="probe",
    status="active",
    created_at="",
    updated_at="",
)


def fake_page(title: str, icon: str | None = None, *, admin_only: bool = False):
    ui.setup_page(title, icon)
    if admin_only and not user.is_admin:
        st.error("Administrator access is required for this page.")
        st.stop()
    ctx = AppContext(get_settings(), user=user)
    ui.sidebar_brand()
    ui.sidebar_account(ctx)
    return ctx


ui.page = fake_page
ui.current_user = lambda: user

navigation = st.navigation(
    [
        st.Page(
            str(ROOT / "pages" / script),
            title=title,
            icon=icon,
            url_path=key,
            default=key == "chat",
        )
        for key, (script, title, icon) in PAGES.items()
        if key in allowed_page_keys(role)
    ]
)
navigation.run()
