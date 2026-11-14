"""Google OAuth: one flow, one token.json, the smallest useful scopes.

Scopes:
* Sheets ............ spreadsheets
* Calendar .......... calendar.events
* Gmail ............. gmail.compose (drafts + send, cannot read existing mail)
                      plus gmail.readonly only when ENABLE_GMAIL_READ=true

``invalid_grant`` means the saved login expired or was revoked (Google expires
refresh tokens after 7 days while an External app is in "Testing" status). It
is surfaced as ``ReconnectRequiredError`` so the UI can say "Reconnect Google"
instead of crashing.
"""

from __future__ import annotations

import json
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from hashbot.tools.errors import NotConfiguredError, ReconnectRequiredError, ToolError

SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
CALENDAR_SCOPES = "https://www.googleapis.com/auth/calendar.events"
GMAIL_COMPOSE_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
GMAIL_READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


class GoogleAuthError(ToolError):
    pass


def scopes_for(*, enable_gmail_read: bool) -> list[str]:
    scopes = [SHEETS_SCOPE, CALENDAR_SCOPES, GMAIL_COMPOSE_SCOPE]
    if enable_gmail_read:
        scopes.append(GMAIL_READ_SCOPE)
    return scopes


class GoogleAuth:
    def __init__(
        self,
        *,
        credentials_file: Path,
        token_file: Path,
        enable_gmail_read: bool = False,
    ) -> None:
        self.credentials_file = Path(credentials_file)
        self.token_file = Path(token_file)
        self.enable_gmail_read = enable_gmail_read

    @property
    def scopes(self) -> list[str]:
        return scopes_for(enable_gmail_read=self.enable_gmail_read)

    # ----------------------------------------------------------------- checks
    def credentials_file_ok(self) -> tuple[bool, str]:
        if not self.credentials_file.exists():
            return False, (
                f"{self.credentials_file.name} not found. Download the OAuth client JSON from "
                "Google Cloud and save it next to the app."
            )
        try:
            data = json.loads(self.credentials_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return False, f"{self.credentials_file.name} is not valid JSON: {exc}"
        if "installed" not in data and "web" not in data:
            return False, f"{self.credentials_file.name} does not look like an OAuth client file."
        return True, "Google OAuth client file exists and is valid."

    def token_status(self) -> tuple[bool, str]:
        if not self.token_file.exists():
            return False, "No saved Google login yet. Use 'Reconnect Google' to sign in."
        try:
            creds = Credentials.from_authorized_user_file(str(self.token_file), self.scopes)
        except (OSError, ValueError) as exc:
            return False, f"token.json cannot be read ({exc}). Delete it and sign in again."
        if not creds.valid and not creds.refresh_token:
            return False, "token.json has no refresh token. Delete it and sign in again."
        return True, "Saved Google login found."

    def is_connected(self) -> bool:
        ok, _ = self.token_status()
        return ok and self.credentials_file.exists()

    # ------------------------------------------------------------ credentials
    def load_credentials(self) -> Credentials:
        if not self.credentials_file.exists():
            raise NotConfiguredError(
                "Google is not set up: credentials.json is missing. Chat still works; "
                "Tasks, Calendar and Email tools are disabled."
            )
        if not self.token_file.exists():
            raise ReconnectRequiredError(
                "Google is not connected yet. Open Environment & APIs and click 'Reconnect Google'."
            )
        try:
            creds = Credentials.from_authorized_user_file(str(self.token_file), self.scopes)
        except (OSError, ValueError) as exc:
            raise ReconnectRequiredError(
                "Your saved Google login is unreadable. Delete token.json and sign in again."
            ) from exc

        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError as exc:
                raise ReconnectRequiredError(
                    "Google needs you to sign in again (the login expired or was revoked). "
                    "Open Environment & APIs and click 'Reconnect Google'."
                ) from exc
            self._save(creds)

        if not creds.valid:
            raise ReconnectRequiredError(
                "Google login is no longer valid. Click 'Reconnect Google' to sign in again."
            )

        granted = set(creds.scopes or [])
        if granted and not set(self.scopes).issubset(granted):
            raise ReconnectRequiredError(
                "HASHBOT needs extra Google permissions. Delete token.json and click "
                "'Reconnect Google' to approve the new scopes."
            )
        return creds

    def connect(self) -> None:
        """Run the interactive browser flow (local use only)."""
        ok, message = self.credentials_file_ok()
        if not ok:
            raise GoogleAuthError(message)
        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.credentials_file), self.scopes
            )
            creds = flow.run_local_server(port=0, prompt="consent")
        except Exception as exc:  # noqa: BLE001 - the browser flow fails in many ways
            raise GoogleAuthError(
                "Google sign-in did not finish. Close any pop-up blocker and try again. "
                f"Details: {exc}"
            ) from exc
        self._save(creds)

    def disconnect(self) -> None:
        if self.token_file.exists():
            self.token_file.unlink()

    def _save(self, creds: Credentials) -> None:
        try:
            self.token_file.write_text(creds.to_json(), encoding="utf-8")
        except OSError as exc:
            raise GoogleAuthError(
                f"Could not save {self.token_file.name}: {exc}. Check file permissions."
            ) from exc
