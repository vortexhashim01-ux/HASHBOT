"""User A must never be able to read or change User B's records.

Every content repository is constructed with the signed-in user's id, and every
query filters on ``user_id``. These tests build two independent accounts on one
database and check both directions for each table HASHBOT stores user content in.
"""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from hashbot.auth.crypto import decrypt_token, encrypt_token
from hashbot.auth.service import AuthService
from hashbot.core.timeutil import utc_iso
from hashbot.db.repositories import Repositories
from hashbot.db.schema import init_db
from hashbot.google.auth import SHEETS_SCOPE
from hashbot.google.oauth import UserGoogleAuth

DAY = "2026-11-16"


@pytest.fixture
def two_users(repos):
    alice = repos.auth.create_user(email="alice@example.com", display_name="Alice")
    bob = repos.auth.create_user(email="bob@example.com", display_name="Bob")
    return alice, repos.for_user(alice.id), bob, repos.for_user(bob.id)


def test_conversations_and_messages_are_isolated(two_users) -> None:
    alice, a, bob, b = two_users
    a_conv = a.conversations.create("Alice chart")
    b_conv = b.conversations.create("Bob chart")
    a.messages.add(a_conv.id, "user", "Alice secret")
    b.messages.add(b_conv.id, "user", "Bob secret")

    assert [c.id for c in a.conversations.list_all()] == [a_conv.id]
    assert [c.id for c in b.conversations.list_all()] == [b_conv.id]
    assert a.conversations.get(b_conv.id) is None
    assert b.conversations.get(a_conv.id) is None

    assert [m.content for m in a.messages.list_for(a_conv.id)] == ["Alice secret"]
    assert [m.content for m in b.messages.list_for(b_conv.id)] == ["Bob secret"]
    # Even if A knows B's conversation id, the scoped query returns nothing.
    assert a.messages.list_for(b_conv.id) == []
    assert a.messages.count(b_conv.id) == 0

    with pytest.raises(PermissionError):
        a.messages.add(b_conv.id, "user", "Injected")


def test_deleting_one_users_chat_leaves_the_other_untouched(two_users) -> None:
    _, a, _, b = two_users
    a_conv = a.conversations.create("Alice")
    b_conv = b.conversations.create("Bob")
    a.conversations.delete_all()
    assert a.conversations.get(a_conv.id) is None
    assert b.conversations.get(b_conv.id) is not None


def test_notes_are_isolated(two_users) -> None:
    _, a, _, b = two_users
    a_note = a.notes.add("Alice's private note")
    b_note = b.notes.add("Bob's private note")

    assert [note.text for note in a.notes.list_all()] == ["Alice's private note"]
    assert [note.text for note in b.notes.list_all()] == ["Bob's private note"]

    # A cannot delete B's note even with the id.
    a.notes.delete(b_note.id)
    assert [note.id for note in b.notes.list_all()] == [b_note.id]
    a.notes.delete(a_note.id)
    assert a.notes.list_all() == []


def test_reminders_are_isolated(two_users) -> None:
    _, a, _, b = two_users
    a.reminders.add("Alice reminder", "2000-01-01T00:00:00+00:00")
    b_reminder = b.reminders.add("Bob reminder", "2000-01-01T00:00:00+00:00")

    assert [r.text for r in a.reminders.due(utc_iso())] == ["Alice reminder"]
    assert [r.text for r in b.reminders.due(utc_iso())] == ["Bob reminder"]
    # A cannot mark B's reminder delivered.
    assert a.reminders.mark_delivered(b_reminder.id) is False
    assert b.reminders.mark_delivered(b_reminder.id) is True


def test_known_recipients_are_isolated(two_users) -> None:
    _, a, _, b = two_users
    a.recipients.remember("friend@example.com")
    assert a.recipients.is_known("friend@example.com") is True
    assert b.recipients.is_known("friend@example.com") is False
    assert b.recipients.all() == []


def test_daily_usage_is_counted_per_account(two_users) -> None:
    _, a, _, b = two_users
    assert a.usage.increment(DAY) == 1
    assert a.usage.increment(DAY) == 2
    assert b.usage.increment(DAY) == 1
    assert a.usage.count(DAY) == 2
    assert b.usage.count(DAY) == 1


def test_sent_emails_are_isolated(two_users) -> None:
    _, a, _, b = two_users
    a.sent_emails.remember(
        message_id="msg-a", thread_id="thread-a", subject="Alice sent"
    )
    b.sent_emails.remember(
        message_id="msg-b", thread_id="thread-b", subject="Bob sent"
    )

    assert [e.subject for e in a.sent_emails.since("2000-01-01")] == ["Alice sent"]
    assert [e.subject for e in b.sent_emails.since("2000-01-01")] == ["Bob sent"]
    assert a.sent_emails.get_by_thread("thread-b") is None
    assert b.sent_emails.get_by_thread("thread-b") is not None


def test_email_replies_are_isolated(two_users) -> None:
    _, a, _, b = two_users
    a_reply = a.replies.add(
        message_id="in-a",
        thread_id="thread-a",
        from_addr="one@example.com",
        subject="A",
        body="Alice's reply",
        tone="neutral",
        category="other",
        decision="held",
        reason="review",
        reply_subject="Re: A",
        reply_body="Held",
    )
    b.replies.add(
        message_id="in-b",
        thread_id="thread-b",
        from_addr="two@example.com",
        subject="B",
        body="Bob's reply",
        tone="neutral",
        category="other",
        decision="held",
        reason="review",
        reply_subject="Re: B",
        reply_body="Held",
    )

    assert a.replies.get(a_reply.id) is not None
    # Knowing Bob's row id must not reveal it to Alice.
    bob_reply = b.replies.recent()[0]
    assert a.replies.get(bob_reply.id) is None
    assert [r.body for r in a.replies.recent()] == ["Alice's reply"]
    assert [r.body for r in b.replies.recent()] == ["Bob's reply"]


def test_pending_approvals_are_isolated(two_users) -> None:
    _, a, _, b = two_users
    common = {
        "tool": "send_email",
        "arguments": {"to": ["x@example.com"], "subject": "Hi"},
        "preview": "Send one email",
        "risk": "HIGH",
        "dedupe_hash": "same-hash",
        "conversation_id": None,
        "expires_at": "2999-01-01T00:00:00+00:00",
    }
    a_action, a_created = a.pending.insert(**common)
    b_action, b_created = b.pending.insert(**common)

    # An identical action is deduplicated per user, not across users.
    assert a_created is True and b_created is True
    assert a_action.id != b_action.id
    assert a.pending.get(b_action.id) is None
    assert b.pending.get(a_action.id) is None
    assert [x.id for x in a.pending.list()] == [a_action.id]
    assert [x.id for x in b.pending.list()] == [b_action.id]
    # A cannot claim or resolve B's card.
    assert a.pending.claim(b_action.id) is False
    assert a.pending.resolve(b_action.id, "rejected", "nope") is False
    assert b.pending.get(b_action.id).status == "pending"


def test_audit_log_is_per_user_but_admin_can_read_all(two_users) -> None:
    _, a, _, b = two_users
    a.audit.add(tool="search_email", args_summary="a", result_summary="A", success=True)
    b.audit.add(tool="search_email", args_summary="b", result_summary="B", success=True)

    assert [(e.args_summary, e.user_id) for e in a.audit.recent()] == [
        ("a", a.user_id)
    ]
    assert [(e.args_summary, e.user_id) for e in b.audit.recent()] == [
        ("b", b.user_id)
    ]
    assert {e.user_id for e in a.audit.recent(all_users=True)} == {
        a.user_id,
        b.user_id,
    }

    # A user clearing their own log does not erase the other user's entries.
    a.audit.clear()
    assert a.audit.recent() == []
    assert len(b.audit.recent()) == 1


def test_legacy_rows_belong_to_nobody_until_admin_adopts_them(repos, two_users) -> None:
    alice, a, bob, b = two_users
    legacy = Repositories(repos.db)  # user_id = '' (pre-multi-user row)
    legacy_conv = legacy.conversations.create("Old chat")

    assert repos.for_user(alice.id).conversations.get(legacy_conv.id) is None
    assert repos.for_user(bob.id).conversations.get(legacy_conv.id) is None

    repos.auth.adopt_legacy_rows(alice.id)
    assert repos.for_user(alice.id).conversations.get(legacy_conv.id) is not None
    assert repos.for_user(bob.id).conversations.get(legacy_conv.id) is None


def test_user_preferences_are_isolated(repos, two_users) -> None:
    alice, a, bob, b = two_users
    repos.auth.set_user_settings(alice.id, {"TIMEZONE": "Europe/London"})
    repos.auth.set_user_settings(bob.id, {"TIMEZONE": "America/New_York"})

    assert repos.auth.get_user_settings(alice.id) == {"TIMEZONE": "Europe/London"}
    assert repos.auth.get_user_settings(bob.id) == {"TIMEZONE": "America/New_York"}

    repos.auth.clear_user_settings(alice.id)
    assert repos.auth.get_user_settings(alice.id) == {}
    assert repos.auth.get_user_settings(bob.id) == {"TIMEZONE": "America/New_York"}


def test_google_tokens_are_per_user_and_encrypted(repos, two_users) -> None:
    alice, _, bob, _ = two_users
    key = Fernet.generate_key().decode()
    a_cipher = encrypt_token('{"refresh_token": "alice-refresh"}', env_key=key)
    b_cipher = encrypt_token('{"refresh_token": "bob-refresh"}', env_key=key)

    repos.auth.save_google_token(
        alice.id, token_ciphertext=a_cipher, scopes=["scope-a"], account_email="alice@example.com"
    )
    repos.auth.save_google_token(
        bob.id, token_ciphertext=b_cipher, scopes=["scope-b"], account_email="bob@example.com"
    )

    a_row = repos.auth.get_google_token_row(alice.id)
    b_row = repos.auth.get_google_token_row(bob.id)
    assert a_row is not None and b_row is not None
    assert "alice-refresh" not in a_row["token_json"]
    assert "bob-refresh" not in b_row["token_json"]
    assert decrypt_token(a_row["token_json"], env_key=key) == '{"refresh_token": "alice-refresh"}'
    assert a_row["account_email"] == "alice@example.com"
    assert b_row["account_email"] == "bob@example.com"

    repos.auth.delete_google_token(alice.id)
    assert repos.auth.get_google_token_row(alice.id) is None
    assert repos.auth.get_google_token_row(bob.id) is not None


def test_a_token_without_scope_records_grants_no_google_tools(
    repos, settings_factory, two_users
) -> None:
    alice, _, _, _ = two_users
    settings = settings_factory(hashbot_token_encryption_key=Fernet.generate_key().decode())
    repos.auth.save_google_token(
        alice.id,
        token_ciphertext=encrypt_token("{}", env_key=settings.token_encryption_key),
        scopes=[],
        account_email="alice@example.com",
    )
    user_auth = UserGoogleAuth(alice.id, repos.auth, settings)
    assert user_auth.is_connected() is True
    assert user_auth.has_scope(SHEETS_SCOPE) is False
    assert user_auth.has_read_access() is False


def test_sessions_resolve_to_their_own_user(settings_factory, two_users) -> None:
    alice, _, bob, _ = two_users
    auth = AuthService(
        settings_factory(
            hashbot_admin_email="owner@example.com",
            hashbot_admin_password_hash="",
            hashbot_admin_password="an admin password",
        )
    )
    a_token = auth.start_session(alice)
    b_token = auth.start_session(bob)

    assert auth.user_for_token(a_token).id == alice.id
    assert auth.user_for_token(b_token).id == bob.id
    auth.logout(a_token)
    assert auth.user_for_token(a_token) is None
    assert auth.user_for_token(b_token).id == bob.id


def test_a_connect_result_cannot_be_stored_for_another_user(
    settings_factory, two_users
) -> None:
    alice, _, bob, _ = two_users
    settings = settings_factory(
        hashbot_admin_email="owner@example.com",
        hashbot_admin_password_hash="",
        hashbot_admin_password="an admin password",
    )
    auth = AuthService(settings)
    from hashbot.google.oauth import OAuthResult

    result = OAuthResult(
        credentials=None,  # type: ignore[arg-type] - rejected before storage
        granted_scopes=["openid", "email"],
        account_email="bob@example.com",
        google_sub="bob-sub",
        display_name="Bob",
        avatar_url="",
        purpose="connect",
        user_id=bob.id,
    )
    with pytest.raises(Exception, match="different account"):
        auth.connect_google(user=alice, result=result)
    assert auth.store.get_google_token_row(alice.id) is None
    assert auth.store.get_google_token_row(bob.id) is None


def test_disconnect_deletes_only_the_owners_token(
    settings_factory, two_users, monkeypatch
) -> None:
    alice, _, bob, _ = two_users
    settings = settings_factory(hashbot_token_encryption_key=Fernet.generate_key().decode())
    token_info = (
        '{"token": "access", "refresh_token": "refresh", "client_id": "id",'
        ' "client_secret": "secret", "token_uri": "https://oauth2.googleapis.com/token"}'
    )
    for user in (alice, bob):
        repos = Repositories(init_db(settings.db_path), user_id=user.id)
        repos.auth.save_google_token(
            user.id,
            token_ciphertext=encrypt_token(
                token_info, env_key=settings.token_encryption_key
            ),
            scopes=["scope"],
            account_email=user.email,
        )

    import hashbot.google.oauth as oauth_module

    calls: list[str] = []
    monkeypatch.setattr(
        oauth_module, "revoke_credentials", lambda credentials: calls.append("revoked")
    )
    monkeypatch.setattr(
        oauth_module.UserGoogleAuth,
        "_credentials_from_row",
        lambda self, row: object(),
    )

    auth = AuthService(settings)
    auth.disconnect_google(user=alice)
    assert auth.store.get_google_token_row(alice.id) is None
    assert auth.store.get_google_token_row(bob.id) is not None
    assert calls == ["revoked"]


def test_user_cannot_store_application_wide_settings(repos, two_users) -> None:
    alice, _, bob, _ = two_users

    # Sheet/calendar targets and system settings are administrator-only.
    with pytest.raises(PermissionError):
        repos.auth.set_user_settings(alice.id, {"GOOGLE_SHEET_ID": "attacker-sheet"})
    with pytest.raises(PermissionError):
        repos.auth.set_user_settings(
            bob.id, {"TIMEZONE": "Europe/London", "LLM_PROVIDER": "anthropic"}
        )
    assert repos.auth.get_user_settings(alice.id) == {}
    assert repos.auth.get_user_settings(bob.id) == {}

    # The same keys are allowed once the account is an administrator.
    repos.auth.set_role(alice.id, "ADMIN")
    repos.auth.set_user_settings(alice.id, {"GOOGLE_SHEET_ID": "shared-sheet"})
    assert repos.auth.get_user_settings(alice.id) == {
        "GOOGLE_SHEET_ID": "shared-sheet"
    }
    assert repos.auth.get_user_settings(bob.id) == {}


def test_stale_global_setting_rows_are_never_exposed_or_applied(
    settings_factory, two_users
) -> None:
    from hashbot.app_context import AppContext

    alice, _, _, _ = two_users
    repos = Repositories(init_db(settings_factory().db_path))
    # Simulate a row written before the rule existed (or by a direct DB edit).
    with repos.db.connect() as conn:
        conn.execute(
            "INSERT INTO user_settings (user_id, key, value, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (alice.id, "GOOGLE_SHEET_ID", "pasted-sheet", utc_iso()),
        )

    assert repos.auth.get_user_settings(alice.id) == {}
    ctx = AppContext(settings_factory(), user=alice)
    assert ctx.settings.google_sheet_id != "pasted-sheet"


def test_user_preferences_override_global_only_for_that_user(
    settings_factory, two_users
) -> None:
    from hashbot.app_context import AppContext

    alice, _, bob, _ = two_users
    repos = Repositories(init_db(settings_factory().db_path))
    repos.auth.set_user_settings(alice.id, {"TIMEZONE": "Europe/London"})
    repos.auth.set_user_settings(bob.id, {"TIMEZONE": "America/New_York"})

    settings = settings_factory()
    alice_ctx = AppContext(settings, user=alice)
    bob_ctx = AppContext(settings, user=bob)
    assert str(alice_ctx.settings.tz) == "Europe/London"
    assert str(bob_ctx.settings.tz) == "America/New_York"
    assert str(AppContext(settings).settings.tz) == "Asia/Kolkata"
