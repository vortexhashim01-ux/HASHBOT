"""Google services package: one OAuth flow, one token, smallest scopes."""

from hashbot.google.auth import (
    CALENDAR_SCOPES,
    GMAIL_COMPOSE_SCOPE,
    GMAIL_READ_SCOPE,
    SHEETS_SCOPE,
    GoogleAuth,
    GoogleAuthError,
)

__all__ = [
    "CALENDAR_SCOPES",
    "GMAIL_COMPOSE_SCOPE",
    "GMAIL_READ_SCOPE",
    "SHEETS_SCOPE",
    "GoogleAuth",
    "GoogleAuthError",
]
