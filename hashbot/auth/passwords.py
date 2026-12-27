"""Password hashing and verification.

Admin credentials are configured through ``.env`` only. The recommended form is
an Argon2id hash::

    HASHBOT_ADMIN_PASSWORD_HASH=$argon2id$v=19$m=65536,t=3,p=4$...

Generate one with::

    python -m hashbot.auth.cli hash-password

A plaintext ``HASHBOT_ADMIN_PASSWORD`` is accepted for convenience, compared in
constant time, and never stored anywhere. Argon2 is the default because it is
memory-hard; existing bcrypt/scrypt hashes are not verified (rehash with the
command above).
"""

from __future__ import annotations

import hmac

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

#: OWASP-recommended baseline for Argon2id (19 MiB memory is the minimum, but
#: 64 MiB is comfortable on a desktop/laptop that runs a local Streamlit app).
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16)

MIN_PASSWORD_LENGTH = 12


def hash_password(password: str) -> str:
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The admin password must be at least {MIN_PASSWORD_LENGTH} characters.")
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify an Argon2 hash. Any malformed hash is a plain 'no'."""
    if not password_hash or not password:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    except Exception:  # noqa: BLE001 - never let a bad env value crash login
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except Exception:  # noqa: BLE001
        return False


def verify_admin_password(
    *, password_hash: str, plain_password: str, candidate: str
) -> bool:
    """Verify against the hash when configured, otherwise constant-time plaintext.

    The configured plaintext is never written to the database or logs. It only
    exists in process memory from ``.env``.
    """
    candidate = candidate or ""
    if password_hash.strip():
        return verify_password(password_hash.strip(), candidate)
    if plain_password:
        return hmac.compare_digest(
            plain_password.encode("utf-8"), candidate.encode("utf-8")
        )
    return False
