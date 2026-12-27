"""Registration, unified password login, single-admin rules and account removal."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

import pytest

from hashbot.auth.models import ADMIN, USER
from hashbot.auth.passwords import hash_password
from hashbot.auth.service import (
    DUPLICATE_ACCOUNT_ERROR,
    GENERIC_LOGIN_ERROR,
    GOOGLE_USE_PASSWORD_ERROR,
    AuthError,
    AuthService,
)
from hashbot.core.timeutil import utc_iso, utc_now
from hashbot.google.oauth import OAuthResult

ADMIN_EMAIL = "owner@example.com"
ADMIN_PASSWORD = "correct horse battery staple"
USER_PASSWORD = "a very long user password"


def admin_service(settings_factory, **extra) -> AuthService:
    settings = settings_factory(
        hashbot_admin_email=ADMIN_EMAIL,
        hashbot_admin_password_hash=hash_password(ADMIN_PASSWORD),
        **extra,
    )
    return AuthService(settings)


def google_result(email: str, sub: str = "google-sub-1") -> OAuthResult:
    return OAuthResult(
        credentials=None,  # type: ignore[arg-type]
        granted_scopes=["openid", "email", "profile"],
        account_email=email,
        google_sub=sub,
        display_name="Google Person",
        avatar_url="",
        purpose="login",
        user_id=None,
    )


def _count(db_path: str, table: str, where: str = "", params: tuple = ()) -> int:
    connection = sqlite3.connect(db_path)
    try:
        query = f"SELECT COUNT(*) FROM {table}"
        if where:
            query += " WHERE " + where
        return int(connection.execute(query, params).fetchone()[0])
    finally:
        connection.close()


# --------------------------------------------------------------- registration
def test_register_creates_a_user_account_with_a_hashed_password(settings_factory) -> None:
    auth = admin_service(settings_factory)
    result = auth.register_user(
        email="New.Person@Example.com",
        password=USER_PASSWORD,
        display_name="New Person",
        ip="10.0.0.5",
        user_agent="pytest",
    )

    assert result.user.role == USER
    assert result.user.auth_provider == "password"
    assert result.user.email == "new.person@example.com"
    assert result.user.display_name == "New Person"
    assert auth.user_for_token(result.token) is not None
    assert auth.user_for_token(result.token).role == USER

    stored = auth.store.get_password_hash(result.user.id)
    assert stored is not None and stored.startswith("$argon2")
    assert USER_PASSWORD not in stored
    # The plaintext password is never in the users table or the audit log.
    connection = sqlite3.connect(auth.settings.db_path)
    try:
        row = connection.execute(
            "SELECT * FROM users WHERE id = ?", (result.user.id,)
        ).fetchone()
    finally:
        connection.close()
    assert USER_PASSWORD not in " ".join(str(value) for value in row)
    from hashbot.db.repositories import Repositories
    from hashbot.db.schema import init_db

    db = init_db(auth.settings.db_path)
    events = Repositories(db).audit.recent(limit=50, all_users=True)
    assert any(entry.tool == "auth.register" for entry in events)
    assert not any(USER_PASSWORD in entry.result_summary for entry in events)


def test_register_duplicate_and_admin_email_get_the_same_generic_message(
    settings_factory,
) -> None:
    auth = admin_service(settings_factory)
    first = auth.register_user(email="person@example.com", password=USER_PASSWORD)
    before = _count(auth.settings.db_path, "users")

    with pytest.raises(AuthError) as duplicate:
        auth.register_user(email="person@example.com", password=USER_PASSWORD)
    with pytest.raises(AuthError) as admin_email:
        auth.register_user(email=ADMIN_EMAIL, password=USER_PASSWORD)
    with pytest.raises(AuthError) as admin_email_upper:
        auth.register_user(email=ADMIN_EMAIL.upper(), password=USER_PASSWORD)

    assert duplicate.value.message == DUPLICATE_ACCOUNT_ERROR
    assert admin_email.value.message == DUPLICATE_ACCOUNT_ERROR
    assert admin_email_upper.value.message == DUPLICATE_ACCOUNT_ERROR
    assert "admin" not in duplicate.value.message.lower()
    assert ADMIN_EMAIL not in duplicate.value.message
    # No new row was created and nobody gained the ADMIN role.
    assert _count(auth.settings.db_path, "users") == before
    assert _count(auth.settings.db_path, "users", "role = 'ADMIN'") == 0
    assert auth.store.get_user(first.user.id).role == USER


def test_register_validates_email_and_password(settings_factory) -> None:
    auth = admin_service(settings_factory)
    with pytest.raises(AuthError, match="valid email"):
        auth.register_user(email="not-an-email", password=USER_PASSWORD)
    with pytest.raises(AuthError, match="at least 12"):
        auth.register_user(email="a@example.com", password="short")
    with pytest.raises(AuthError, match="spaces"):
        auth.register_user(email="a@example.com", password=" " * 20)
    assert _count(auth.settings.db_path, "users") == 0


def test_registration_is_rate_limited_per_ip(settings_factory) -> None:
    from hashbot.auth import service as service_module

    auth = admin_service(settings_factory)
    limit = service_module.REGISTER_MAX_PER_WINDOW
    for index in range(limit):
        auth.register_user(
            email=f"person{index}@example.com", password=USER_PASSWORD, ip="10.9.9.9"
        )
    with pytest.raises(AuthError, match="Too many sign-up attempts"):
        auth.register_user(email="extra@example.com", password=USER_PASSWORD, ip="10.9.9.9")
    # A different IP is unaffected.
    auth.register_user(email="other@example.com", password=USER_PASSWORD, ip="10.9.9.10")


# ---------------------------------------------------------------- unified login
def test_unified_login_signs_in_user_and_configured_admin(settings_factory) -> None:
    auth = admin_service(settings_factory)
    registered = auth.register_user(email="member@example.com", password=USER_PASSWORD)

    user_login = auth.login(
        email="member@example.com", password=USER_PASSWORD, ip="10.0.0.1"
    )
    assert user_login.user.id == registered.user.id
    assert user_login.user.role == USER
    assert auth.user_for_token(user_login.token).role == USER

    admin_login = auth.login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, ip="10.0.0.2")
    assert admin_login.user.role == ADMIN
    assert admin_login.user.email == ADMIN_EMAIL
    assert auth.user_for_token(admin_login.token).is_admin
    assert _count(auth.settings.db_path, "users", "role = 'ADMIN'") == 1


def test_failed_login_messages_do_not_disclose_which_part_was_wrong(
    settings_factory,
) -> None:
    auth = admin_service(settings_factory)
    auth.register_user(email="member@example.com", password=USER_PASSWORD)

    cases = [
        # wrong password for a real user
        ("member@example.com", "wrong password value"),
        # unknown email
        ("nobody@example.com", USER_PASSWORD),
        # configured admin email with wrong password
        (ADMIN_EMAIL, "wrong password value"),
        # existing admin email before the first admin login (row not created yet)
        (ADMIN_EMAIL.upper(), "another wrong password"),
        # Google-only style row (no password hash) - create one first below
    ]
    for email, password in cases:
        with pytest.raises(AuthError) as error:
            auth.login(email=email, password=password, ip="10.1.1.1")
        assert error.value.message == GENERIC_LOGIN_ERROR
        assert "admin" not in error.value.message.lower()
        assert ADMIN_EMAIL not in error.value.message


def test_login_without_admin_configuration_never_grants_admin(settings_factory) -> None:
    auth = AuthService(settings_factory())
    auth.register_user(email="member@example.com", password=USER_PASSWORD)
    with pytest.raises(AuthError) as error:
        auth.login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, ip="10.2.2.2")
    assert error.value.message == GENERIC_LOGIN_ERROR
    assert auth.store.get_user_by_email(ADMIN_EMAIL) is None


def test_login_failures_are_rate_limited(settings_factory) -> None:
    auth = admin_service(settings_factory)
    auth.register_user(email="member@example.com", password=USER_PASSWORD)
    for _ in range(5):
        with pytest.raises(AuthError) as error:
            auth.login(email="member@example.com", password="wrong-password-x", ip="10.3.3.3")
        assert error.value.message == GENERIC_LOGIN_ERROR
    with pytest.raises(AuthError, match="Too many failed sign-in attempts"):
        auth.login(email="member@example.com", password=USER_PASSWORD, ip="10.3.3.3")


def test_a_disabled_password_account_cannot_sign_in(settings_factory) -> None:
    auth = admin_service(settings_factory)
    registered = auth.register_user(email="member@example.com", password=USER_PASSWORD)
    auth.store.set_status(registered.user.id, "disabled")

    with pytest.raises(AuthError, match="disabled"):
        auth.login(email="member@example.com", password=USER_PASSWORD, ip="10.4.4.4")
    # A wrong password still gives the generic message, not the disabled hint.
    with pytest.raises(AuthError) as error:
        auth.login(email="member@example.com", password="wrong-password-x", ip="10.4.4.4")
    assert error.value.message == GENERIC_LOGIN_ERROR


def test_rogue_admin_row_is_demoted_at_password_login(settings_factory) -> None:
    auth = admin_service(settings_factory)
    registered = auth.register_user(email="member@example.com", password=USER_PASSWORD)
    # Simulate someone editing the database by hand.
    connection = sqlite3.connect(auth.settings.db_path)
    try:
        connection.execute("UPDATE users SET role = 'ADMIN' WHERE id = ?", (registered.user.id,))
        connection.commit()
    finally:
        connection.close()
    assert auth.store.get_user(registered.user.id).role == ADMIN

    result = auth.login(email="member@example.com", password=USER_PASSWORD, ip="10.5.5.5")
    assert result.user.role == USER
    assert auth.user_for_token(result.token).role == USER
    assert auth.store.get_user(registered.user.id).role == USER


def test_admin_login_demotes_any_other_admin_row(settings_factory) -> None:
    auth = admin_service(settings_factory)
    rogue = auth.store.create_user(
        email="rogue@example.com", display_name="Rogue", role=ADMIN, auth_provider="password"
    )
    assert rogue.role == ADMIN

    result = auth.login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, ip="10.6.6.6")
    assert result.user.email == ADMIN_EMAIL
    assert result.user.role == ADMIN
    assert auth.store.get_user(rogue.id).role == USER
    assert _count(auth.settings.db_path, "users", "role = 'ADMIN'") == 1


def test_admin_account_is_reactivated_by_verified_admin_login(settings_factory) -> None:
    auth = admin_service(settings_factory)
    first = auth.login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, ip="10.7.7.7")
    auth.store.set_status(first.user.id, "disabled")

    second = auth.login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD, ip="10.7.7.7")
    assert second.user.id == first.user.id
    assert second.user.is_active
    assert second.user.role == ADMIN


def test_session_expiry_revokes_the_token(settings_factory) -> None:
    auth = admin_service(settings_factory)
    result = auth.register_user(email="member@example.com", password=USER_PASSWORD)
    past = (utc_now() - timedelta(hours=1)).isoformat(timespec="seconds")
    connection = sqlite3.connect(auth.settings.db_path)
    try:
        connection.execute("UPDATE user_sessions SET expires_at = ?", (past,))
        connection.commit()
    finally:
        connection.close()
    assert auth.user_for_token(result.token) is None


def test_registration_password_is_rehashed_only_when_needed(settings_factory) -> None:
    auth = admin_service(settings_factory)
    first = auth.register_user(email="member@example.com", password=USER_PASSWORD)
    before = auth.store.get_password_hash(first.user.id)
    second = auth.login(email="member@example.com", password=USER_PASSWORD, ip="10.8.8.8")
    after = auth.store.get_password_hash(second.user.id)
    assert before == after  # current Argon2 parameters do not trigger a rehash


# ----------------------------------------------------------------- google rules
def test_google_login_refuses_configured_admin_password_and_rogue_admin_rows(
    settings_factory,
) -> None:
    auth = admin_service(settings_factory)
    pinned = auth.register_user(email="member@example.com", password=USER_PASSWORD)

    # Configured admin email: generic refusal, no admin hint.
    with pytest.raises(AuthError) as admin_error:
        auth.complete_google_login(result=google_result(ADMIN_EMAIL))
    assert admin_error.value.message == GOOGLE_USE_PASSWORD_ERROR
    assert auth.store.get_user_by_email(ADMIN_EMAIL) is None

    # An existing email/password account cannot be auto-linked to Google.
    with pytest.raises(AuthError) as password_error:
        auth.complete_google_login(result=google_result("member@example.com", sub="sub-x"))
    assert password_error.value.message == GOOGLE_USE_PASSWORD_ERROR
    assert auth.store.get_user(pinned.user.id).google_sub is None

    # A non-configured row with ADMIN set by hand is refused, never promoted.
    auth.store.create_user(email="rogue@example.com", display_name="Rogue", role=ADMIN)
    with pytest.raises(AuthError) as rogue_error:
        auth.complete_google_login(result=google_result("rogue@example.com", sub="sub-y"))
    assert rogue_error.value.message == GOOGLE_USE_PASSWORD_ERROR
    assert auth.store.get_user_by_email("rogue@example.com").role == ADMIN  # unchanged, no session


def test_google_login_still_creates_standard_user_accounts(settings_factory) -> None:
    auth = admin_service(settings_factory)
    result = auth.complete_google_login(result=google_result("fresh@example.com", sub="sub-1"))
    assert result.user.role == USER
    assert result.user.auth_provider == "google"
    assert auth.user_for_token(result.token).role == USER


def test_new_google_login_is_not_treated_as_password_account(settings_factory) -> None:
    auth = admin_service(settings_factory)
    first = auth.complete_google_login(result=google_result("fresh@example.com", sub="sub-1"))
    again = auth.complete_google_login(result=google_result("fresh@example.com", sub="sub-1"))
    assert again.user.id == first.user.id
    assert auth.store.get_password_hash(first.user.id) is None


# ------------------------------------------------------------- account removal
def test_delete_user_removes_all_of_that_accounts_data_only(settings_factory) -> None:
    auth = admin_service(settings_factory)
    admin = auth.login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD).user
    doomed = auth.register_user(email="doomed@example.com", password=USER_PASSWORD, ip="1.1.1.1")
    kept = auth.register_user(email="kept@example.com", password=USER_PASSWORD, ip="1.1.1.1")

    from hashbot.apis.usage import ApiUsageStore
    from hashbot.apis.vault import ApiKeyService
    from hashbot.db.repositories import Repositories
    from hashbot.db.schema import init_db

    db = init_db(auth.settings.db_path)
    keys = ApiKeyService(db, auth.settings)
    keys.save_key(doomed.user, "gemini", "AIza-doomsday-key-123456")
    keys.save_key(kept.user, "gemini", "AIza-kept-key-123456789")
    usage = ApiUsageStore(db)
    usage.record(
        user_id=doomed.user.id,
        provider="gemini",
        model="m",
        source="chat",
        credential_source="personal",
        ok=True,
        status="ok",
    )
    usage.record(
        user_id=kept.user.id,
        provider="gemini",
        model="m",
        source="chat",
        credential_source="personal",
        ok=True,
        status="ok",
    )
    for user in (doomed.user, kept.user):
        auth.store.set_user_settings(user.id, {"TIMEZONE": "Asia/Kolkata"})
        repos = Repositories(db, user.id)
        repos.notes.add("private note")
        repos.reminders.add("remind me", utc_iso())

    # A non-admin cannot delete anyone.
    with pytest.raises(AuthError, match="Administrator"):
        auth.delete_user(actor=kept.user, user_id=doomed.user.id)

    assert auth.delete_user(actor=admin, user_id=doomed.user.id) is True
    assert auth.store.get_user(doomed.user.id) is None
    for table in (
        "api_credentials",
        "api_usage",
        "user_credentials",
        "user_sessions",
        "user_settings",
        "notes",
        "reminders",
    ):
        assert _count(auth.settings.db_path, table, "user_id = ?", (doomed.user.id,)) == 0, table
        if table not in {"user_credentials"}:
            assert _count(auth.settings.db_path, table, "user_id = ?", (kept.user.id,)) >= 1, table

    # The surviving account is intact.
    assert auth.store.get_user(kept.user.id) is not None
    assert keys.get_key(kept.user.id, "gemini") == "AIza-kept-key-123456789"
    audit = Repositories(db).audit.recent(limit=20, all_users=True)
    assert any(entry.tool == "admin.user_deleted" for entry in audit)


def test_admin_account_cannot_be_deleted(settings_factory) -> None:
    auth = admin_service(settings_factory)
    admin = auth.login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD).user
    with pytest.raises(AuthError, match="cannot remove your own admin account"):
        auth.delete_user(actor=admin, user_id=admin.id)
    # Even another ADMIN-role actor cannot delete the configured administrator.
    other = auth.store.create_user(
        email="second@example.com", display_name="Second", role=ADMIN, auth_provider="password"
    )
    with pytest.raises(AuthError, match="Admin accounts cannot be removed"):
        auth.delete_user(actor=other, user_id=admin.id)
    assert auth.store.get_user(admin.id) is not None


def test_successful_admin_login_keeps_legacy_rows(settings_factory) -> None:
    from hashbot.db.repositories import Repositories
    from hashbot.db.schema import init_db

    auth = admin_service(settings_factory)
    db = init_db(auth.settings.db_path)
    legacy = Repositories(db, "")
    legacy.notes.add("legacy note content")
    legacy.settings.set_many({"TIMEZONE": "Asia/Kolkata"})

    admin = auth.login(email=ADMIN_EMAIL, password=ADMIN_PASSWORD).user
    admin_repos = Repositories(db, admin.id)
    assert [note.text for note in admin_repos.notes.list_all()] == ["legacy note content"]
    assert admin_repos.settings.all().get("TIMEZONE") == "Asia/Kolkata"
