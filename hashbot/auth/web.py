"""Sign-in page and OAuth callback handling (Streamlit-side).

Nothing here trusts the browser: the role, the session and the Google tokens
are always read from the server-side database using a token that only this
Streamlit session holds.
"""

from __future__ import annotations

import html

import streamlit as st

import hashbot.ui as ui
from hashbot.auth.service import AuthError, AuthService
from hashbot.config.settings import Settings
from hashbot.google.oauth import GoogleOAuthError
from hashbot.tools.errors import ToolError

ERROR_KEY = "hashbot_auth_error"


def _client_ip() -> str:
    try:
        headers = st.context.headers
        forwarded = headers.get("X-Forwarded-For") or headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    except Exception:  # noqa: BLE001 - bare mode / tests
        pass
    return "local"


def _user_agent() -> str:
    try:
        return str(st.context.headers.get("User-Agent") or "")[:300]
    except Exception:  # noqa: BLE001
        return ""


def render_login(settings: Settings, auth: AuthService) -> None:
    """The professional sign-in screen: Google for users, form for the admin."""
    st.markdown('<span class="hb-auth-marker" aria-hidden="true"></span>', unsafe_allow_html=True)
    _, middle, _ = st.columns([1, 1.25, 1])
    with middle:
        with st.container(key="hb_auth_card"):
            if ui.LOGO.exists():
                try:
                    st.image(str(ui.LOGO), width="stretch")
                except Exception:  # noqa: BLE001
                    st.title("HASHBOT")
            else:
                st.title("HASHBOT")
            st.caption(
                "A private AI assistant. Sign in with your own Google account, or use the "
                "administrator form."
            )

            error = st.session_state.pop(ERROR_KEY, None)
            if error:
                st.error(error)

            google_tab, admin_tab = st.tabs(["Continue with Google", "Admin login"])

            with google_tab:
                _google_login_button(settings, auth)
                st.caption(
                    "A new account is created automatically with the **USER** role. "
                    "Google sign-in can never grant administrator access."
                )

            with admin_tab:
                if not auth.admin_configured():
                    st.warning(
                        "Admin login is not configured yet. Set `HASHBOT_ADMIN_EMAIL` and "
                        "`HASHBOT_ADMIN_PASSWORD_HASH` in `.env` and restart HASHBOT. "
                        "See MULTIUSER_SETUP.md."
                    )
                else:
                    _admin_form(auth)

            st.divider()
            st.caption(
                "Sessions are server-side and expire after "
                f"{settings.session_hours} hours. Only the account owner can see that "
                "account's chats, tasks, email and Google connection."
            )


def _google_login_button(settings: Settings, auth: AuthService) -> None:
    try:
        oauth = auth.google_oauth()
        ok, message = oauth.configured()
        if not ok:
            st.warning(
                f"Google sign-in is not available yet: {message} Follow MULTIUSER_SETUP.md "
                "to create the OAuth client and add the redirect URI."
            )
            return
        url = oauth.login_url(ui.base_url(settings))
    except (ToolError, GoogleOAuthError) as exc:
        st.warning(f"Google sign-in is not available yet: {exc.message}")
        return
    except Exception as exc:  # noqa: BLE001
        st.warning(f"Google sign-in is not available yet: {str(exc)[:200]}")
        return

    st.markdown(
        f'<a class="hb-oauth-btn hb-oauth-google" href="{html.escape(url)}" target="_self">'
        '<span class="hb-google-g">G</span> Continue with Google</a>',
        unsafe_allow_html=True,
    )


def _admin_form(auth: AuthService) -> None:
    with st.form("hashbot_admin_login", clear_on_submit=False):
        email = st.text_input(
            "Admin email",
            placeholder="you@example.com",
            key="admin_login_email",
        )
        password = st.text_input(
            "Admin password",
            type="password",
            key="admin_login_password",
        )
        submitted = st.form_submit_button("Sign in as admin", type="primary", width="stretch")

    if not submitted:
        return
    try:
        with st.spinner("Verifying credentials..."):
            result = auth.login_admin(
                email=email,
                password=password,
                ip=_client_ip(),
                user_agent=_user_agent(),
            )
    except AuthError as exc:
        st.error(exc.message)
        return
    except Exception:  # noqa: BLE001 - never leak internals on the login form
        st.error("Sign-in could not be completed. Please try again.")
        return

    ui.sign_in(result.token)
    st.rerun()


def handle_oauth_callback(settings: Settings, auth: AuthService) -> None:
    """Finish a Google redirect before the normal router runs.

    Called once per script run by app.py. On success it stores the session (or
    the connected token) and reruns without the query string, so codes are never
    left in the address bar.
    """
    params = st.query_params
    error = params.get("error")
    if error:
        message = str(error)
        description = params.get("error_description")
        if description:
            message += f": {description}"
        _finish_callback(error=f"Google sign-in was cancelled or failed ({message}).")
        return

    code = params.get("code")
    state = params.get("state")
    if not code or not state:
        return

    try:
        result = auth.google_oauth().complete(state=str(state), code=str(code))
        if result.purpose == "login":
            logged_in = auth.complete_google_login(
                result=result, ip=_client_ip(), user_agent=_user_agent()
            )
            _finish_callback(token=logged_in.token)
        else:
            current = ui.current_user()
            if current is None:
                raise AuthError("Your HASHBOT session ended before Google finished. Sign in first.")
            auth.connect_google(user=current, result=result)
            _finish_callback(success="Google account connected.")
    except (AuthError, GoogleOAuthError, ToolError) as exc:
        _finish_callback(error=getattr(exc, "message", str(exc)))
    except Exception as exc:  # noqa: BLE001 - show a safe message, never a traceback
        _finish_callback(error=f"Google sign-in could not be completed: {str(exc)[:200]}")


def _finish_callback(
    *, token: str | None = None, error: str | None = None, success: str | None = None
) -> None:
    if token:
        ui.sign_in(token)
    if error:
        st.session_state[ERROR_KEY] = error
    if success:
        st.session_state[ERROR_KEY] = None
        st.session_state["hashbot_google_flash"] = success
    try:
        st.query_params.clear()
    except Exception:  # noqa: BLE001 - older Streamlit / bare mode
        pass
    st.rerun()


def flash_google_message() -> None:
    message = st.session_state.pop("hashbot_google_flash", None)
    if message:
        st.success(message)


__all__ = [
    "ERROR_KEY",
    "flash_google_message",
    "handle_oauth_callback",
    "render_login",
]
