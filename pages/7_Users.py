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

ctx = ui.page("Users", "👥", admin_only=True)
auth = ui.auth_service()
admin = ctx.user

st.title("👥 Users")
st.caption(
    "Accounts are created by Google sign-in with the USER role. Admin access is granted "
    "only by the configured admin email and password. Secrets and Google tokens are never "
    "shown here."
)

users = auth.list_users()
connected = {user.id: ctx.store.google_connection(user.id) for user in users}
sessions = {user.id: ctx.store.active_session_count(user.id) for user in users}

metrics = st.columns(4)
metrics[0].metric("Accounts", len(users))
metrics[1].metric("Admins", sum(1 for user in users if user.is_admin))
metrics[2].metric("Google connected", sum(1 for item in connected.values() if item.connected))
metrics[3].metric("Disabled", sum(1 for user in users if not user.is_active))

if not users:
    st.info("No accounts yet. Sign in with Google or the admin form to create the first one.")
    st.stop()

table = [
    {
        "Email": user.email,
        "Name": user.display_name or "—",
        "Role": user.role,
        "Sign-in": user.auth_provider,
        "Status": user.status,
        "Google": connected[user.id].account_email if connected[user.id].connected else "not connected",
        "Sessions": sessions[user.id],
        "Created": human_dt(parse_iso(user.created_at), ctx.settings.tz),
        "Last login": human_dt(parse_iso(user.last_login_at), ctx.settings.tz)
        if user.last_login_at
        else "never",
    }
    for user in users
]
st.dataframe(table, width="stretch", hide_index=True)

st.divider()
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

st.divider()
st.caption(
    "Privacy: the admin can see account metadata and security events, but not another "
    "account's chats, notes, emails, Google Sheets or Google OAuth tokens. Those records "
    "are isolated by user_id and only the owner's session can read them."
)
