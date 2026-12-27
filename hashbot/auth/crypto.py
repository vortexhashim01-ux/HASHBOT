"""Encryption for OAuth tokens at rest.

Google refresh tokens are bearer credentials: anyone who reads one can act as
the user until it is revoked. They are therefore encrypted with Fernet
(AES-128-CBC + HMAC-SHA256) before being written to SQLite.

The key comes from ``HASHBOT_TOKEN_ENCRYPTION_KEY`` when configured. If it is
not, a key file (``.hashbot_token_key``) is generated next to the app on first
use so a local install still encrypts tokens at rest. For any deployment, set
the environment variable and keep it out of source control.
"""

from __future__ import annotations

import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from hashbot.config.settings import PROJECT_ROOT

KEY_FILE = PROJECT_ROOT / ".hashbot_token_key"


class TokenCryptoError(RuntimeError):
    pass


def _read_or_create_key_file() -> str:
    if KEY_FILE.exists():
        key = KEY_FILE.read_text(encoding="ascii").strip()
        if key:
            return key
    key = Fernet.generate_key().decode("ascii")
    KEY_FILE.write_text(key + "\n", encoding="ascii")
    try:
        os.chmod(KEY_FILE, 0o600)
    except OSError:
        # Windows ACLs don't map cleanly; the file is still outside git.
        pass
    return key


@lru_cache(maxsize=4)
def _fernet_for(key: str) -> Fernet:
    try:
        return Fernet(key.encode("ascii"))
    except Exception as exc:  # noqa: BLE001 - a malformed env value must be clear
        raise TokenCryptoError(
            "HASHBOT_TOKEN_ENCRYPTION_KEY is not a valid Fernet key. Generate one with: "
            "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        ) from exc


def fernet(env_key: str = "") -> Fernet:
    key = (env_key or "").strip()
    if not key:
        key = _read_or_create_key_file()
    return _fernet_for(key)


def encrypt_token(token_json: str, *, env_key: str = "") -> str:
    return fernet(env_key).encrypt(token_json.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str, *, env_key: str = "") -> str:
    try:
        return fernet(env_key).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise TokenCryptoError(
            "The saved Google token cannot be decrypted. The encryption key changed "
            "(HASHBOT_TOKEN_ENCRYPTION_KEY) or the token was tampered with. "
            "Ask the user to reconnect Google."
        ) from exc
