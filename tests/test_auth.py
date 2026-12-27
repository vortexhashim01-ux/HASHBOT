"""Admin credentials, sessions, Google-role rules and RBAC policy."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from hashbot.auth.crypto import decrypt_token, encrypt_token
from hashbot.auth.models import ADMIN, USER
from hashbot.auth.passwords import hash_password, verify_admin_password, verify_password
from hashbot.auth.policy import (
    ADMIN_ONLY_PAGES,
    allowed_page_keys,
    can_open,
    editable_setting_keys,
    require_page,
    require_setting_keys,
)
from hashbot.auth.service import AuthError, AuthService
from hashbot.auth.store import AuthStore
from hashbot.config.settings import ADMIN_ONLY_SETTING_KEYS, USER_OVERRIDABLE_KEYS
from hashbot.google.oauth import OAuthResult

ADMIN_EMAIL = "owner@example.com"
ADMIN_PASSWORD = "correct horse battery staple"


def google_result(email: str = "person@example.com", sub: str = "google-sub-1") -> OAuthResult:
    return OAuthResult(
        credentials=None,  # type: ignore[arg-type] - not used by the login path
        granted_scopes=["openid", "email", "profile"],
        account_email=email,
        google_sub=sub,
        display_name="Person",
        avatar_url="",
        purpose="login",
        user_id=None,
    )


def service(settings_factory) -> AuthService:
    settings = settings_factory(
        hashbot_admin_email=ADMIN_EMAIL,
        hashbot_admin_password_hash=hash_password(ADMIN_PASSWORD),
    )
    return AuthService(settings)


# --------------------------------------------------------------- passwords
def test_password_hash_round_trip() -> None:
    digest = hash_password("a long enough password")
    assert digest.startswith("$argon2")
    assert verify_password(digest, "a long enough password") is True
    assert verify_password(digest, "wrong") is False


def test_short_admin_password_is_rejected() -> None:
    with pytest.raises(ValueError):
        hash_password("short")


def test_plaintext_fallback_is_constant_time_checked() -> None:
    assert verify_admin_password(
        password_hash="", plain_password="secret-value", candidate="secret-value"
    )
    assert not verify_admin_password(
        password_hash="", plain_password="secret-value", candidate="nope"
    )


# ------------------------------------------------------------- admin login
def test_admin_login_succeeds_and_creates_admin(settings_factory) -> None:
    auth = service(settings_factory)
    result = auth.login_admin(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, ip="1.2.3.4")

    assert result.user.role == ADMIN
    assert auth.user_for_token(result.token) is not None
    assert auth.user_for_token(result.token).is_admin


def test_admin_login_rejects_wrong_password(settings_factory) -> None:
    auth = service(settings_factory)
    with pytest.raises(AuthError):
        auth.login_admin(email=ADMIN_EMAIL, password="wrong password")


def test_admin_login_rejects_wrong_email(settings_factory) -> None:
    auth = service(settings_factory)
    with pytest.raises(AuthError):
        auth.login_admin(email="someone@else.com", password=ADMIN_PASSWORD)


def test_admin_login_is_rate_limited(settings_factory) -> None:
    auth = service(settings_factory)
    for _ in range(5):
        with pytest.raises(AuthError):
            auth.login_admin(email=ADMIN_EMAIL, password="wrong", ip="9.9.9.9")
    with pytest.raises(AuthError, match="Too many"):
        auth.login_admin(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, ip="9.9.9.9")


def test_admin_login_disabled_without_configuration(settings_factory) -> None:
    auth = AuthService(settings_factory())
    assert auth.admin_configured() is False
    with pytest.raises(AuthError, match="not configured"):
        auth.login_admin(email=ADMIN_EMAIL, password=ADMIN_PASSWORD)


# ------------------------------------------------------------ google login
def test_google_login_creates_a_user_account(settings_factory) -> None:
    auth = service(settings_factory)
    result = auth.complete_google_login(result=google_result())

    assert result.user.role == USER
    assert result.user.auth_provider == "google"
    assert auth.user_for_token(result.token).role == USER


def test_google_login_never_grants_admin_for_the_admin_email(settings_factory) -> None:
    auth = service(settings_factory)
    with pytest.raises(AuthError, match="cannot sign in with Google"):
        auth.complete_google_login(result=google_result(email=ADMIN_EMAIL))


def test_google_login_cannot_promote_an_existing_admin_row(settings_factory) -> None:
    auth = service(settings_factory)
    # Create the admin row through the verified path first.
    auth.login_admin(email=ADMIN_EMAIL, password=ADMIN_PASSWORD)
    store = auth.store
    admin_user = store.get_user_by_email(ADMIN_EMAIL)
    assert admin_user is not None

    # Even a direct call with the admin email is refused before any lookup.
    with pytest.raises(AuthError):
        auth.complete_google_login(result=google_result(email=ADMIN_EMAIL))


def test_google_login_refuses_any_admin_row_not_just_the_configured_email(
    settings_factory,
) -> None:
    auth = service(settings_factory)
    # A misconfigured ADMIN row for a different address must not become a
    # Google-admin session either; the role check after lookup catches it.
    auth.store.create_user(email="rogue@example.com", display_name="Rogue", role=ADMIN)

    with pytest.raises(AuthError, match="cannot sign in with Google"):
        auth.complete_google_login(result=google_result(email="rogue@example.com"))


def test_google_login_links_a_google_sub_to_an_existing_user_row(
    settings_factory,
) -> None:
    auth = service(settings_factory)
    # A row that exists but has no Google subject (e.g. imported or renamed).
    existing = auth.store.create_user(email="person@example.com", display_name="Person")
    assert existing.google_sub is None

    result = auth.complete_google_login(
        result=google_result(email="person@example.com", sub="fresh-sub")
    )
    assert result.user.id == existing.id
    assert result.user.role == USER
    assert auth.store.get_user(existing.id).google_sub == "fresh-sub"


def test_google_login_refuses_a_disabled_account(settings_factory) -> None:
    auth = service(settings_factory)
    result = auth.complete_google_login(result=google_result())
    auth.store.set_status(result.user.id, "disabled")
    with pytest.raises(AuthError, match="disabled"):
        auth.complete_google_login(result=google_result())


# ---------------------------------------------------------------- sessions
def test_logout_revokes_the_session(settings_factory) -> None:
    auth = service(settings_factory)
    result = auth.login_admin(email=ADMIN_EMAIL, password=ADMIN_PASSWORD)
    assert auth.user_for_token(result.token) is not None
    auth.logout(result.token)
    assert auth.user_for_token(result.token) is None


def test_an_unknown_token_is_not_a_session(settings_factory) -> None:
    auth = service(settings_factory)
    assert auth.user_for_token("not-a-real-token") is None


def test_revoking_all_sessions_ends_every_token(settings_factory) -> None:
    auth = service(settings_factory)
    first = auth.login_admin(email=ADMIN_EMAIL, password=ADMIN_PASSWORD)
    second = auth.login_admin(email=ADMIN_EMAIL, password=ADMIN_PASSWORD)
    assert auth.revoke_user_sessions(first.user.id) >= 2
    assert auth.user_for_token(first.token) is None
    assert auth.user_for_token(second.token) is None


# ------------------------------------------------------------------- RBAC
def test_policy_lists_the_user_pages() -> None:
    assert allowed_page_keys(USER) == (
        "dashboard",
        "chat",
        "tasks",
        "approvals",
        "replies",
        "settings",
        "api-keys",
    )
    for page in ("admin-dashboard", "admin-api", "activity-log", "environment", "users"):
        assert can_open(USER, page) is False
        assert can_open(ADMIN, page) is True


def test_admin_gets_the_admin_pages_and_never_the_user_dashboard() -> None:
    assert len(allowed_page_keys(ADMIN)) == 11
    assert ADMIN_ONLY_PAGES <= set(allowed_page_keys(ADMIN))
    assert "admin-dashboard" in allowed_page_keys(ADMIN)
    assert "dashboard" not in allowed_page_keys(ADMIN)
    assert can_open(ADMIN, "dashboard") is False
    assert can_open(USER, "dashboard") is True


def test_require_page_rejects_user_admin_pages() -> None:
    with pytest.raises(PermissionError):
        require_page(USER, "users")
    with pytest.raises(PermissionError):
        require_page(USER, "admin-dashboard")
    with pytest.raises(PermissionError):
        require_page(USER, "admin-api")
    # The admin must not open the USER-only dashboard either.
    with pytest.raises(PermissionError):
        require_page(ADMIN, "dashboard")
    require_page(USER, "chat")
    require_page(USER, "tasks")
    require_page(USER, "api-keys")
    require_page(ADMIN, "users")
    require_page(ADMIN, "admin-api")


def test_users_cannot_edit_application_wide_settings() -> None:
    # Global integration and system keys are reserved for ADMIN.
    for key in (
        "GOOGLE_SHEET_ID",
        "GOOGLE_SHEET_TAB",
        "GOOGLE_CALENDAR_ID",
        "LLM_PROVIDER",
        "GEMINI_MODEL",
        "DAILY_BRIEFING_TIME",
        "LLM_TIMEOUT_SECONDS",
    ):
        assert key in ADMIN_ONLY_SETTING_KEYS
        assert key not in USER_OVERRIDABLE_KEYS
        with pytest.raises(PermissionError):
            require_setting_keys(USER, [key])
        require_setting_keys(ADMIN, [key])

    # Genuine personal preferences stay editable for a USER.
    for key in ("TIMEZONE", "MY_EMAIL_ADDRESS", "AUTO_REPLY_MODE"):
        require_setting_keys(USER, [key])
        assert key in editable_setting_keys(USER)
    assert editable_setting_keys(ADMIN) > editable_setting_keys(USER)


def test_require_admin_rejects_normal_users() -> None:
    class FakeUser:
        is_admin = False

    with pytest.raises(AuthError):
        AuthService.require_admin(FakeUser())  # type: ignore[arg-type]


# ------------------------------------------------------------------ crypto
def test_oauth_tokens_are_encrypted_at_rest() -> None:
    key = Fernet.generate_key().decode()
    ciphertext = encrypt_token('{"refresh_token": "sensitive"}', env_key=key)
    assert "sensitive" not in ciphertext
    assert decrypt_token(ciphertext, env_key=key) == '{"refresh_token": "sensitive"}'


def test_wrong_encryption_key_fails_closed() -> None:
    key = Fernet.generate_key().decode()
    other = Fernet.generate_key().decode()
    ciphertext = encrypt_token("secret", env_key=key)
    with pytest.raises(Exception):
        decrypt_token(ciphertext, env_key=other)


# -------------------------------------------------------------- OAuth state
def test_oauth_state_can_only_be_consumed_once(repos) -> None:
    store: AuthStore = repos.auth
    store.save_state(
        state="state-1",
        purpose="login",
        redirect_uri="http://localhost:8501/",
        code_verifier="verifier",
        nonce="nonce",
        expires_at="2999-01-01T00:00:00+00:00",
    )
    first = store.consume_state("state-1")
    assert first is not None and first["purpose"] == "login"
    assert store.consume_state("state-1") is None
