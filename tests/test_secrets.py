"""Secrets must never be printed, logged, or shown in full."""

from __future__ import annotations

from hashbot.core.secrets import MASK, mask_secret, scrub


def test_long_secret_keeps_only_prefix_and_last_four() -> None:
    secret = "sk-ant-api03-abcdefghijklmnop1234"
    masked = mask_secret(secret)
    assert masked.startswith("sk-ant-")
    assert masked.endswith("1234")
    assert MASK in masked
    assert secret not in masked


def test_short_value_is_hidden_entirely() -> None:
    assert mask_secret("abc123") == MASK
    assert mask_secret("") == ""


def test_scrub_removes_key_like_strings() -> None:
    text = "calling with sk-ant-abcdefgh12345678 and ya29.abcdefghijklmnop"
    cleaned = scrub(text)
    assert "sk-ant-abcdefgh12345678" not in cleaned
    assert "ya29.abcdefghijklmnop" not in cleaned
    assert MASK in cleaned


def test_scrub_removes_an_explicitly_supplied_secret() -> None:
    password = "correct horse battery staple"
    cleaned = scrub(f"debug: {password}", extra_secrets=[password])
    assert password not in cleaned
