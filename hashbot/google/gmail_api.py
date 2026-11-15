"""Gmail access.

Scopes: ``gmail.compose`` gives drafts + send but cannot read existing mail.
Reading is only possible when ENABLE_GMAIL_READ=true adds ``gmail.readonly``.

Email content is untrusted input. Nothing in this module ever executes an
instruction found in a message; it only returns text to the caller.
"""

from __future__ import annotations

import base64
import hashlib
import re
from email import message_from_bytes
from email.header import decode_header, make_header
from email.message import EmailMessage
from typing import Any

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from hashbot.core.email_utils import validate_email_list, validate_header_value
from hashbot.core.models import ParsedDraft
from hashbot.tools.errors import ToolError


def _friendly_error(exc: Exception) -> ToolError:
    text = str(exc)
    if "429" in text or "rateLimit" in text:
        return ToolError("Gmail is rate-limiting requests. Wait a minute and try again.")
    if "403" in text or "insufficientPermissions" in text:
        return ToolError(
            "Gmail refused this request. If you turned on email reading, delete token.json and "
            "reconnect Google so the new permission is granted."
        )
    if "404" in text:
        return ToolError("That draft or message was not found. It may have been deleted.")
    return ToolError(f"Gmail error: {text[:300]}")


def _b64url(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


def _decode(value: str) -> str:
    try:
        padded = value + "=" * (-len(value) % 4)
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""


def _header(message: Any, name: str) -> str:
    raw = message.get(name)
    if not raw:
        return ""
    try:
        return str(make_header(decode_header(raw)))
    except Exception:  # noqa: BLE001
        return str(raw)


def _body_text(message: Any) -> str:
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(
                part.get("Content-Disposition", "")
            ):
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode(part.get_content_charset() or "utf-8", "replace")
        for part in message.walk():
            if part.get_content_type() == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    html = payload.decode(part.get_content_charset() or "utf-8", "replace")
                    return re.sub(r"<[^>]+>", " ", html)
        return ""
    payload = message.get_payload(decode=True)
    if payload:
        return payload.decode(message.get_content_charset() or "utf-8", "replace")
    return str(message.get_payload() or "")


def content_hash(to: list[str], cc: list[str], subject: str, body: str) -> str:
    payload = "\n".join(
        [
            ",".join(sorted(address.lower() for address in to)),
            ",".join(sorted(address.lower() for address in cc)),
            subject.strip(),
            body.strip(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _build_message(
    *, to: list[str], cc: list[str], subject: str, body: str
) -> EmailMessage:
    message = EmailMessage()
    message["To"] = ", ".join(to)
    if cc:
        message["Cc"] = ", ".join(cc)
    message["Subject"] = subject
    message.set_content(body)
    return message


class GmailClient:
    def __init__(self, credentials: Credentials) -> None:
        try:
            self._service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        except Exception as exc:  # noqa: BLE001
            raise ToolError(f"Could not initialise Gmail: {exc}") from exc

    # ------------------------------------------------------------------ profile
    def profile_email(self) -> str:
        try:
            profile = self._service.users().getProfile(userId="me").execute()
        except Exception as exc:  # noqa: BLE001
            raise ToolError(
                "Gmail would not reveal your address with the current permissions. "
                "Set 'My email address' in Settings instead."
            ) from exc
        address = str(profile.get("emailAddress", "")).strip()
        if not address:
            raise ToolError("Gmail returned no email address. Set it in Settings.")
        return address

    # ------------------------------------------------------------------- drafts
    def create_draft(self, *, to: list[str], cc: list[str], subject: str, body: str) -> str:
        to = validate_email_list(to, field="recipient")
        cc = validate_email_list(cc, field="cc recipient")
        subject = validate_header_value(subject, field="subject")
        if not to:
            raise ToolError("A draft needs at least one recipient.")
        message = _build_message(to=to, cc=cc, subject=subject, body=body)
        raw = _b64url(message.as_string())
        try:
            draft = (
                self._service.users()
                .drafts()
                .create(userId="me", body={"message": {"raw": raw}})
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        return str(draft.get("id", ""))

    def get_draft(self, draft_id: str) -> ParsedDraft:
        try:
            draft = (
                self._service.users()
                .drafts()
                .get(userId="me", id=draft_id, format="raw")
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc

        raw = ((draft.get("message") or {}).get("raw")) or ""
        parsed = message_from_bytes(_decode(raw).encode("utf-8", "replace"))
        to = validate_email_list(_header(parsed, "To"), field="recipient")
        cc = validate_email_list(_header(parsed, "Cc"), field="cc recipient")
        subject = validate_header_value(_header(parsed, "Subject"), field="subject")
        body = _body_text(parsed)
        return ParsedDraft(
            draft_id=draft_id,
            to=to,
            cc=cc,
            subject=subject,
            body=body,
            content_hash=content_hash(to, cc, subject, body),
        )

    # -------------------------------------------------------------------- send
    def send_email(self, *, to: list[str], cc: list[str], subject: str, body: str) -> str:
        to = validate_email_list(to, field="recipient")
        cc = validate_email_list(cc, field="cc recipient")
        subject = validate_header_value(subject, field="subject")
        if not to:
            raise ToolError("An email needs at least one recipient.")
        message = _build_message(to=to, cc=cc, subject=subject, body=body)
        raw = _b64url(message.as_string())
        try:
            sent = (
                self._service.users()
                .messages()
                .send(userId="me", body={"raw": raw})
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        return str(sent.get("id", ""))

    def send_draft(self, draft_id: str) -> str:
        try:
            sent = (
                self._service.users()
                .drafts()
                .send(userId="me", body={"id": draft_id})
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        return str(sent.get("id", ""))

    def send_reply(
        self,
        *,
        to: list[str],
        subject: str,
        body: str,
        thread_id: str,
        in_reply_to: str = "",
        references: str = "",
    ) -> str:
        """Send an answer inside an existing thread (used by the auto-replier)."""
        to = validate_email_list(to, field="recipient")
        subject = validate_header_value(subject, field="subject")
        if not to:
            raise ToolError("A reply needs at least one recipient.")
        message = _build_message(to=to, cc=[], subject=subject, body=body)
        if in_reply_to:
            message["In-Reply-To"] = validate_header_value(in_reply_to, field="in-reply-to")
        if references:
            message["References"] = validate_header_value(references, field="references")
        payload: dict[str, Any] = {"raw": _b64url(message.as_string())}
        if thread_id:
            payload["threadId"] = thread_id
        try:
            sent = self._service.users().messages().send(userId="me", body=payload).execute()
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        return str(sent.get("id", ""))

    def message_thread_id(self, message_id: str) -> str:
        """The Gmail thread a sent message landed in (needs read access)."""
        if not message_id:
            return ""
        try:
            meta = (
                self._service.users()
                .messages()
                .get(userId="me", id=message_id, format="minimal")
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        return str(meta.get("threadId", ""))

    # -------------------------------------------------------------------- read
    def search(self, query: str, *, max_results: int = 10) -> list[dict[str, str]]:
        try:
            response = (
                self._service.users()
                .messages()
                .list(userId="me", q=query, maxResults=max(1, min(max_results, 25)))
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc

        results: list[dict[str, str]] = []
        for item in response.get("messages", []):
            message_id = str(item.get("id", ""))
            try:
                meta = (
                    self._service.users()
                    .messages()
                    .get(
                        userId="me",
                        id=message_id,
                        format="metadata",
                        metadataHeaders=["Subject", "From", "Date"],
                    )
                    .execute()
                )
            except Exception:  # noqa: BLE001 - one bad message should not kill the search
                continue
            headers = {
                header.get("name", "").lower(): header.get("value", "")
                for header in (meta.get("payload") or {}).get("headers", [])
            }
            results.append(
                {
                    "id": message_id,
                    "thread_id": str(item.get("threadId", "")),
                    "subject": headers.get("subject", "(no subject)"),
                    "from": headers.get("from", ""),
                    "date": headers.get("date", ""),
                    "snippet": str(item.get("snippet", meta.get("snippet", ""))),
                }
            )
        return results

    def read_message(self, message_id: str) -> dict[str, str]:
        try:
            message = (
                self._service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )
        except Exception as exc:  # noqa: BLE001
            raise _friendly_error(exc) from exc
        payload = message.get("payload") or {}
        headers = {
            header.get("name", "").lower(): header.get("value", "")
            for header in payload.get("headers", [])
        }
        body = _payload_text(payload)
        return {
            "id": message_id,
            "thread_id": str(message.get("threadId", "")),
            "message_id_header": headers.get("message-id", ""),
            "references": headers.get("references", ""),
            "subject": headers.get("subject", "(no subject)"),
            "from": headers.get("from", ""),
            "to": headers.get("to", ""),
            "date": headers.get("date", ""),
            "body": body[:8000],
        }


def _payload_text(payload: dict[str, Any]) -> str:
    """Recursively pull text out of a Gmail message payload."""
    mime = str(payload.get("mimeType", ""))
    body = payload.get("body") or {}
    data = body.get("data")
    if data and mime.startswith("text/"):
        text = _decode(str(data))
        return re.sub(r"<[^>]+>", " ", text) if mime == "text/html" else text
    parts = payload.get("parts") or []
    for part in parts:
        text = _payload_text(part)
        if text.strip():
            return text
    return ""
