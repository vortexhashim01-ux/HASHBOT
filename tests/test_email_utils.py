"""Email address validation and email header-injection defence."""

from __future__ import annotations

import pytest

from hashbot.core.email_utils import (
    EmailValidationError,
    looks_like_email,
    validate_email,
    validate_email_list,
    validate_header_value,
)


def test_plain_address_is_accepted() -> None:
    assert validate_email("user@example.com") == "user@example.com"
    assert looks_like_email("first.last+tag@sub.example.co.in") is True


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "not-an-email",
        "user@example",
        "user@@example.com",
        "user@.com",
        "user@example..com",
        ".user@example.com",
        "user.@example.com",
        "two words@example.com",
        "a@b.com, c@d.com",
    ],
)
def test_invalid_addresses_are_rejected(bad: str) -> None:
    with pytest.raises(EmailValidationError):
        validate_email(bad)


def test_line_breaks_are_rejected_in_addresses() -> None:
    with pytest.raises(EmailValidationError):
        validate_email("user@example.com\r\nBcc: evil@example.com")


def test_line_breaks_are_rejected_in_headers() -> None:
    with pytest.raises(EmailValidationError):
        validate_header_value("Hello\r\nBcc: evil@example.com")
    with pytest.raises(EmailValidationError):
        validate_header_value("Hello\nworld")


def test_header_length_is_capped() -> None:
    with pytest.raises(EmailValidationError):
        validate_header_value("x" * 301)


def test_lists_are_cleaned_and_deduplicated() -> None:
    result = validate_email_list(["A@example.com", "a@example.com", "b@example.com"])
    assert result == ["A@example.com", "b@example.com"]


def test_string_lists_accept_commas_and_semicolons() -> None:
    assert validate_email_list("a@example.com; b@example.com") == [
        "a@example.com",
        "b@example.com",
    ]


def test_empty_list_is_allowed() -> None:
    assert validate_email_list(None) == []
    assert validate_email_list([]) == []
