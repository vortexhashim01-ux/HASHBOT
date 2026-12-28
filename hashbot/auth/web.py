"""Sign-in, registration and OAuth callback handling (Streamlit-side).

Nothing here trusts the browser: the role, the session and the Google tokens
are always read from the server-side database using a token that only this
Streamlit session holds.

The sign-in screen is deliberately neutral. It never says whether an email is
the administrator, never offers an "admin" registration path, and every failed
sign-in returns the same generic message. The administrator simply signs in
with the email and password configured in ``.env``.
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

#: Keys of the sign-in form widgets (kept together so they can be reset safely).
_LOGIN_EMAIL = "hashbot_login_email"
_LOGIN_PASSWORD = "hashbot_login_password"
_LOGIN_SHOW = "hashbot_login_show_password"
_REGISTER_NAME = "hashbot_register_name"
_REGISTER_EMAIL = "hashbot_register_email"
_REGISTER_PASSWORD = "hashbot_register_password"
_REGISTER_CONFIRM = "hashbot_register_confirm"
_REGISTER_SHOW = "hashbot_register_show_password"

#: Official Google "G" mark (constant inline SVG, no network request).
_GOOGLE_G_SVG = (
    '<svg viewBox="0 0 18 18" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">'
    '<path fill="#4285F4" d="M17.64 9.2c0-.64-.06-1.25-.16-1.84H9v3.48h4.84'
    'a4.14 4.14 0 0 1-1.8 2.72v2.26h2.91c1.7-1.57 2.69-3.88 2.69-6.62Z"/>'
    '<path fill="#34A853" d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.91-2.26'
    'c-.81.54-1.84.86-3.05.86-2.34 0-4.33-1.58-5.04-3.71H.96v2.33'
    'A9 9 0 0 0 9 18Z"/>'
    '<path fill="#FBBC05" d="M3.96 10.71A5.4 5.4 0 0 1 3.68 9'
    'c0-.6.1-1.17.28-1.71V4.96H.96A9 9 0 0 0 0 9c0 1.45.35 2.82.96 4.04'
    'l3-2.33Z"/>'
    '<path fill="#EA4335" d="M9 3.58c1.32 0 2.51.45 3.44 1.35l2.58-2.58'
    'C13.46.89 11.43 0 9 0A9 9 0 0 0 .96 4.96l3 2.33C4.67 5.16 6.66 3.58 9 3.58Z"/>'
    "</svg>"
)

#: Quiet info mark for the password-help note (same stroke style as app icons).
_INFO_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
    'xmlns="http://www.w3.org/2000/svg">'
    '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 7.5h.01"/>'
    "</svg>"
)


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


def _logo_block() -> None:
    if ui.LOGO.exists():
        try:
            st.image(str(ui.LOGO), width="stretch")
            return
        except Exception:  # noqa: BLE001 - fall through to the text wordmark
            pass
    st.markdown('<div class="hb-auth-wordmark">HASHBOT</div>', unsafe_allow_html=True)


def render_login(settings: Settings, auth: AuthService) -> None:
    """Responsive sign-in / create-account card.

    The card is a single centred column (no column split), so it keeps its
    width from ultrawide desktops down to phones.
    """
    st.markdown(
        '<span class="hb-auth-marker" aria-hidden="true"></span>', unsafe_allow_html=True
    )
    with st.container(key="hb_auth_card"):
        _logo_block()
        st.markdown(
            '<div class="hb-auth-heading">Welcome back</div>'
            '<div class="hb-auth-sub">'
            "Sign in to your workspace or create an account."
            "</div>",
            unsafe_allow_html=True,
        )

        error = st.session_state.pop(ERROR_KEY, None)
        if error:
            st.error(error)

        sign_in_tab, create_tab = st.tabs(["Sign in", "Create account"])
        with sign_in_tab:
            _sign_in_form(auth)
        with create_tab:
            _create_account_form(auth)

        st.markdown(
            '<div class="hb-auth-divider"><span>or continue with</span></div>',
            unsafe_allow_html=True,
        )
        _google_login_button(settings, auth)

        st.markdown(
            '<p class="hb-auth-fineprint">'
            "Sessions end after "
            f"{int(settings.session_hours)} hours or on sign-out. "
            "Google sign-in creates a standard USER account."
            "</p>",
            unsafe_allow_html=True,
        )


def _sign_in_form(auth: AuthService) -> None:
    email = st.text_input(
        "Email",
        placeholder="you@example.com",
        key=_LOGIN_EMAIL,
        autocomplete="email",
    )
    # Read the switch value before the field is built, then place the switch
    # visually right under the password field (its state is already updated
    # when the interaction rerun starts).
    show = bool(st.session_state.get(_LOGIN_SHOW, False))
    password = st.text_input(
        "Password",
        type="default" if show else "password",
        placeholder="Your password",
        key=_LOGIN_PASSWORD,
        autocomplete="current-password",
    )
    st.toggle("Show password", key=_LOGIN_SHOW)
    submitted = st.button(
        "Sign in", key="hashbot_login_submit", type="primary", width="stretch"
    )
    st.markdown(
        '<div class="hb-auth-note">'
        f"{_INFO_SVG}"
        "<div>"
        '<span class="hb-auth-note-title">Forgot your password?</span>'
        '<p class="hb-auth-note-body">Ask the administrator to remove your account, '
        "then create it again. No reset link is sent.</p>"
        "</div></div>",
        unsafe_allow_html=True,
    )
    if not submitted:
        return
    if not (email or "").strip() or not (password or ""):
        st.error("Enter your email and password.")
        return
    try:
        with st.spinner("Signing you in..."):
            result = auth.login(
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


def _create_account_form(auth: AuthService) -> None:
    display_name = st.text_input(
        "Name (optional)",
        placeholder="How should HASHBOT address you?",
        key=_REGISTER_NAME,
        autocomplete="name",
    )
    email = st.text_input(
        "Email",
        placeholder="you@example.com",
        key=_REGISTER_EMAIL,
        autocomplete="email",
    )
    show = bool(st.session_state.get(_REGISTER_SHOW, False))
    password = st.text_input(
        "Password (at least 12 characters)",
        type="default" if show else "password",
        placeholder="Choose a strong password",
        key=_REGISTER_PASSWORD,
        autocomplete="new-password",
    )
    confirm = st.text_input(
        "Confirm password",
        type="default" if show else "password",
        placeholder="Type the same password again",
        key=_REGISTER_CONFIRM,
        autocomplete="new-password",
    )
    st.toggle("Show passwords", key=_REGISTER_SHOW)
    submitted = st.button(
        "Create account", key="hashbot_register_submit", type="primary", width="stretch"
    )
    st.caption(
        "This creates your own USER workspace with its own dashboard, chat, approvals, "
        "replies, settings and personal API keys. You can add your own AI provider key "
        "after signing in."
    )
    if not submitted:
        return
    if not (email or "").strip() or not (password or ""):
        st.error("Enter your email and a password.")
        return
    if password != confirm:
        st.error("The passwords do not match.")
        return
    try:
        with st.spinner("Creating your account..."):
            result = auth.register_user(
                email=email,
                password=password,
                display_name=display_name or "",
                ip=_client_ip(),
                user_agent=_user_agent(),
            )
    except AuthError as exc:
        st.error(exc.message)
        return
    except Exception:  # noqa: BLE001 - never leak internals on the sign-up form
        st.error("The account could not be created right now. Please try again.")
        return

    ui.sign_in(result.token)
    st.rerun()


def _google_login_button(settings: Settings, auth: AuthService) -> None:
    """Official Google button when OAuth is configured, neutral note otherwise."""
    try:
        oauth = auth.google_oauth()
        ok, _message = oauth.configured()
        if not ok:
            st.caption("Google sign-in is not available on this server.")
            return
        url = oauth.login_url(ui.base_url(settings))
    except (ToolError, GoogleOAuthError):
        st.caption("Google sign-in is not available on this server.")
        return
    except Exception:  # noqa: BLE001 - never show configuration details on the login card
        st.caption("Google sign-in is not available on this server.")
        return

    st.markdown(
        f'<a class="hb-oauth-btn hb-oauth-google" href="{html.escape(url)}" target="_self">'
        f"{_GOOGLE_G_SVG}<span>Continue with Google</span></a>",
        unsafe_allow_html=True,
    )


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
