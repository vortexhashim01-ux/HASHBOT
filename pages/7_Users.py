"""Users page (ADMIN only).

Shows registered accounts, their role and status, whether they have connected
Google, and how many sessions are active. Admins can disable an account and
revoke its sessions. Passwords, session tokens and Google OAuth tokens are never
displayed.
"""

from __future__ import annotations

import streamlit as st

import hashbot.ui as ui
from hashbot.core.timeutil import human_dt, parse_iso

ctx = ui.page("Users", ":material/group:", page_key="users", admin_only=True)
auth = ui.auth_service()
admin = ctx.user

st.title("Users")
st.caption(
    "Accounts are created by email + password sign-up or Google sign-in, always with the "
    "USER role. ADMIN access belongs only to the single administrator configured in `.env`. "
    "Secrets, personal API keys and Google tokens are never shown here."
)

users = auth.list_users()
connected = {user.id: ctx.store.google_connection(user.id) for user in users}
sessions = {user.id: ctx.store.active_session_count(user.id) for user in users}

ui.stat_strip(
    [
        ("Accounts", len(users), None),
        ("Admins", sum(1 for user in users if user.is_admin), None),
        ("Google connected", sum(1 for item in connected.values() if item.connected), None),
        ("Disabled", sum(1 for user in users if not user.is_active), None),
    ]
)

if not users:
    st.info(
        "No accounts yet. New people sign up on the sign-in page with email + password "
        "(or Google, when configured) and receive the USER role."
    )
    st.stop()

ui.record_list(
    [
        {
            "title": user.email,
            "meta": [user.role],
            "status": ui.Html(
                ui.status_html("active", "ok")
                if user.is_active
                else ui.status_html("disabled", "err")
            ),
            "facts": [
                ("Name", user.display_name or "—"),
                ("Sign-in", user.auth_provider),
                (
                    "Google",
                    connected[user.id].account_email
                    if connected[user.id].connected
                    else "not connected",
                ),
                ("Sessions", sessions[user.id]),
                ("Created", ui.mono(human_dt(parse_iso(user.created_at), ctx.settings.tz))),
                (
                    "Last login",
                    ui.mono(
                        human_dt(parse_iso(user.last_login_at), ctx.settings.tz)
                        if user.last_login_at
                        else "never"
                    ),
                ),
            ],
        }
        for user in users
    ]
)

with st.container(key="hb_panel_manage_user"):
    st.subheader("Manage an account")
    choices = {f"{user.email} ({user.role})": user for user in users}
    label = st.selectbox("Account", list(choices), key="admin_user_choice")
    target = choices[label]

    status_col, revoke_col = st.columns(2)
    with status_col:
        if target.is_admin:
            st.caption("Admin accounts cannot be disabled here.")
        elif target.is_active:
            if st.button("Disable this account", type="secondary", width="stretch"):
                try:
                    auth.set_user_status(actor=admin, user_id=target.id, status="disabled")
                    st.success(f"{target.email} is disabled. Sessions were revoked.")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001 - AuthError carries a safe message
                    st.error(getattr(exc, "message", f"Could not disable the account: {exc}"))
        else:
            if st.button("Re-enable this account", type="primary", width="stretch"):
                try:
                    auth.set_user_status(actor=admin, user_id=target.id, status="active")
                    st.success(f"{target.email} can sign in again.")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Could not re-enable the account: {str(exc)[:200]}")

    with revoke_col:
        if st.button("Revoke all sessions", width="stretch"):
            try:
                count = auth.revoke_sessions_for(actor=admin, user_id=target.id)
                st.success(f"Revoked {count} session(s) for {target.email}.")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not revoke sessions: {str(exc)[:200]}")

with st.container(key="hb_panel_remove_user"):
    st.subheader("Remove an account")
    st.caption(
        "Removing an account permanently deletes its sign-in, sessions, personal API keys and "
        "usage records, chats, approvals, notes, reminders and Google connection. It cannot "
        "be undone, and the administrator account can never be removed."
    )
    if target.is_admin or (
        ctx.settings.admin_email and target.email.strip().lower() == ctx.settings.admin_email
    ):
        st.info("The administrator account cannot be removed from this screen.")
    else:
        confirm_remove = st.checkbox(
            f"I understand this permanently deletes {target.email} and all of its data",
            key=f"confirm_delete_user_{target.id}",
        )
        if st.button(
            "Remove this account permanently",
            disabled=not confirm_remove,
            key=f"delete_user_button_{target.id}",
        ):
            try:
                auth.delete_user(actor=admin, user_id=target.id)
                st.success(f"{target.email} and all of its data were removed.")
                st.rerun()
            except Exception as exc:  # noqa: BLE001 - AuthError carries a safe message
                st.error(getattr(exc, "message", f"Could not remove the account: {exc}"))

st.caption(
    "Privacy: the admin can see account metadata, key connection status (never key values "
    "or hints) and security events, but not another account's chats, notes, emails, Google "
    "Sheets, personal API keys or Google OAuth tokens. Those records are isolated by "
    "user_id and only the owner's session can read them."
)
