"""``python -m hashbot.auth.cli`` - small admin utilities.

Commands:

    hash-password            (interactive; input is hidden)
    hash-password --value X  (avoid: the password appears in shell history)
    generate-key             (Fernet key for HASHBOT_TOKEN_ENCRYPTION_KEY)
"""

from __future__ import annotations

import argparse
import getpass
import sys

from cryptography.fernet import Fernet

from hashbot.auth.passwords import MIN_PASSWORD_LENGTH, hash_password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m hashbot.auth.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    hash_parser = sub.add_parser("hash-password", help="Create an Argon2id admin password hash")
    hash_parser.add_argument("--value", help="Password (prefer the hidden prompt instead)")

    sub.add_parser("generate-key", help="Create a Fernet key for OAuth token encryption")

    args = parser.parse_args(argv)

    if args.command == "generate-key":
        print("HASHBOT_TOKEN_ENCRYPTION_KEY=" + Fernet.generate_key().decode("ascii"))
        return 0

    password = args.value
    if password is None:
        password = getpass.getpass("Admin password: ")
        confirm = getpass.getpass("Repeat: ")
        if password != confirm:
            print("The passwords do not match.", file=sys.stderr)
            return 1
    if len(password) < MIN_PASSWORD_LENGTH:
        print(
            f"The password must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr
        )
        return 1
    print("HASHBOT_ADMIN_PASSWORD_HASH=" + hash_password(password))
    return 0


if __name__ == "__main__":
    sys.exit(main())
