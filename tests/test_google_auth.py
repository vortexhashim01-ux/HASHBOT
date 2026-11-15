"""Google login scope handling.

``Credentials.from_authorized_user_file(path, scopes)`` silently replaces the
saved scope list with the one you asked for, which once made HASHBOT believe
inbox reading was granted when it was not. These tests pin the real behaviour:
granted scopes come from token.json, never from the request.

The second rule is just as important: a missing read permission must not take
Calendar, Sheets or Gmail *sending* down with it.
"""

from __future__ import annotations

import json

import pytest

from hashbot.google.auth import (
    CALENDAR_SCOPES,
    GMAIL_COMPOSE_SCOPE,
    GMAIL_READ_SCOPE,
    SHEETS_SCOPE,
    GoogleAuth,
)
from hashbot.tools.errors import ReconnectRequiredError

BASE_SCOPES = [SHEETS_SCOPE, CALENDAR_SCOPES, GMAIL_COMPOSE_SCOPE]


def make_auth(tmp_path, *, granted: list[str], enable_read: bool) -> GoogleAuth:
    credentials = tmp_path / "credentials.json"
    credentials.write_text(json.dumps({"installed": {"client_id": "x"}}), encoding="utf-8")
    token = tmp_path / "token.json"
    token.write_text(
        json.dumps(
            {
                "token": "access-token",
                "refresh_token": "refresh-token",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": "x",
                "client_secret": "y",
                "scopes": granted,
                # A far-future expiry keeps google-auth from trying to refresh
                # (and hitting the network) during the test.
                "expiry": "2999-01-01T00:00:00.000000Z",
            }
        ),
        encoding="utf-8",
    )
    return GoogleAuth(
        credentials_file=credentials, token_file=token, enable_gmail_read=enable_read
    )


def test_missing_read_scope_is_detected_from_the_token(tmp_path):
    auth = make_auth(tmp_path, granted=BASE_SCOPES, enable_read=True)

    assert auth.missing_scopes() == [GMAIL_READ_SCOPE]
    assert auth.has_read_access() is False
    ok, message = auth.token_status()
    assert ok  # the login itself is fine; only the new permission is missing
    assert "Reconnect Google" in message


def test_reading_off_never_demands_the_extra_scope(tmp_path):
    auth = make_auth(tmp_path, granted=BASE_SCOPES, enable_read=False)

    assert auth.missing_scopes() == []
    assert auth.has_read_access() is False
    assert auth.token_status()[0] is True


def test_a_token_that_already_has_the_scope_is_accepted(tmp_path):
    auth = make_auth(tmp_path, granted=BASE_SCOPES + [GMAIL_READ_SCOPE], enable_read=True)

    assert auth.missing_scopes() == []
    assert auth.has_read_access() is True
    assert auth.token_status()[0] is True


def test_a_missing_read_scope_still_allows_calendar_and_sending(tmp_path):
    auth = make_auth(tmp_path, granted=BASE_SCOPES, enable_read=True)

    # This used to raise, which took Calendar, Sheets and Gmail down with it.
    assert auth.load_credentials() is not None


def test_a_missing_base_scope_asks_for_a_reconnect(tmp_path):
    auth = make_auth(
        tmp_path, granted=[SHEETS_SCOPE, CALENDAR_SCOPES], enable_read=True
    )

    assert auth.missing_base_scopes() == [GMAIL_COMPOSE_SCOPE]
    with pytest.raises(ReconnectRequiredError):
        auth.load_credentials()


def test_an_old_token_without_a_scope_list_is_not_treated_as_broken(tmp_path):
    auth = make_auth(tmp_path, granted=[], enable_read=True)

    # Nothing recorded means nothing can be judged; do not nag the user for a
    # reconnect that might not be needed.
    assert auth.missing_scopes() == []
    assert auth.token_status()[0] is True
    assert auth.load_credentials() is not None
