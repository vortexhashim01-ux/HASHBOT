"""Secret masking.

Nothing in this project may print a secret in full: not the Environment page,
not logs, not the activity log, not error messages. Two helpers cover that:

* ``mask_secret`` shows a short prefix and the last four characters.
* ``scrub`` removes anything that looks like a key from arbitrary text.
"""

from __future__ import annotations

import re

MASK = "\u2022\u2022\u2022\u2022"  # four bullets

_SECRET_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"ya29\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"1//[A-Za-z0-9_\-]{20,}"),
]


def mask_secret(value: str, *, keep_prefix: int = 7, keep_suffix: int = 4) -> str:
    """Return a display-safe version of a secret.

    Short values are hidden entirely because showing a prefix and suffix of a
    five-character password would reveal most of it.
    """
    text = value or ""
    if not text:
        return ""
    if len(text) <= keep_prefix + keep_suffix + 2:
        return MASK
    return f"{text[:keep_prefix]}{MASK}{text[-keep_suffix:]}"


def scrub(text: str, *, extra_secrets: list[str] | None = None) -> str:
    """Remove API-key-like strings and any explicitly supplied secret."""
    cleaned = text or ""
    for secret in extra_secrets or []:
        if secret:
            cleaned = cleaned.replace(secret, mask_secret(secret))
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub(lambda m: mask_secret(m.group(0)), cleaned)
    return cleaned
