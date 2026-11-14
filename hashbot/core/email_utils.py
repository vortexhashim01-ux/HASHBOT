"""Email address validation and header-injection defence.

An address or header value containing a newline is the classic way to smuggle
extra SMTP headers (`Bcc:` etc.) into a message, so anything with a line break
is rejected outright rather than "cleaned up".
"""

from __future__ import annotations

import re
from email.utils import parseaddr

# Deliberately stricter than the RFC: no display names, no comments, no
# quoted local parts. HASHBOT only needs ordinary addresses.
_ADDRESS_RE = re.compile(
    r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.\-]+@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,63}$"
)

_BAD_HEADER_CHARS = ("\r", "\n", "\x00")


class EmailValidationError(ValueError):
    pass


def validate_email(address: str, *, field: str = "email address") -> str:
    """Return the cleaned address or raise ``EmailValidationError``."""
    text = (address or "").strip()
    if not text:
        raise EmailValidationError(f"The {field} is empty.")
    if any(ch in text for ch in _BAD_HEADER_CHARS):
        raise EmailValidationError(f"The {field} contains a line break, which is not allowed.")
    if len(text) > 254:
        raise EmailValidationError(f"The {field} is too long.")
    if " " in text or "," in text or ";" in text:
        raise EmailValidationError(f"'{text}' is not a single valid {field}.")
    if not _ADDRESS_RE.match(text):
        raise EmailValidationError(f"'{text}' is not a valid {field}.")
    local, domain = text.rsplit("@", 1)
    if len(local) > 64 or ".." in text or local.startswith(".") or local.endswith("."):
        raise EmailValidationError(f"'{text}' is not a valid {field}.")
    if domain.endswith("."):
        raise EmailValidationError(f"'{text}' is not a valid {field}.")
    return text


def validate_email_list(addresses: list[str] | str | None, *, field: str = "email address") -> list[str]:
    if not addresses:
        return []
    if isinstance(addresses, str):
        parts = [part.strip() for part in addresses.replace(";", ",").split(",")]
    else:
        parts = [str(part).strip() for part in addresses]
    cleaned = [validate_email(part, field=field) for part in parts if part]
    # De-duplicate while keeping the original order.
    seen: set[str] = set()
    result: list[str] = []
    for address in cleaned:
        lowered = address.lower()
        if lowered not in seen:
            seen.add(lowered)
            result.append(address)
    return result


def validate_header_value(value: str, *, field: str = "subject", max_length: int = 300) -> str:
    text = (value or "").strip()
    if any(ch in text for ch in _BAD_HEADER_CHARS):
        raise EmailValidationError(f"The {field} contains a line break, which is not allowed.")
    if len(text) > max_length:
        raise EmailValidationError(f"The {field} is longer than {max_length} characters.")
    return text


def looks_like_email(value: str) -> bool:
    try:
        validate_email(value)
        return True
    except EmailValidationError:
        return False


def display_address(address: str) -> str:
    """Best-effort pretty display, never trusting the input."""
    name, addr = parseaddr(address or "")
    return f"{name} <{addr}>" if name else addr
