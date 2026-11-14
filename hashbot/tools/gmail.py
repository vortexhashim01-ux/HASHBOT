"""Gmail tools.

* create_draft .... LOW  (nothing leaves the account)
* send_email ...... HIGH (always approval)
* search/read ..... READ, only registered when ENABLE_GMAIL_READ=true

Sending from a draft also stores a content hash when the card is created. At
execution time the draft is fetched again; if it changed in the meantime the
send is aborted, so what the user approved is exactly what is sent.
"""

from __future__ import annotations

from typing import Any

from hashbot.core.email_utils import (
    EmailValidationError,
    validate_email_list,
    validate_header_value,
)
from hashbot.core.models import ToolResult
from hashbot.db.repositories import Repositories
from hashbot.google.gmail_api import GmailClient
from hashbot.tools.common import require_text
from hashbot.tools.errors import ToolError
from hashbot.tools.registry import PreparedAction, ToolSpec


def _as_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]
    return [str(item).strip() for item in value if str(item).strip()]  # type: ignore[union-attr]


def _validated(value: object, field: str) -> list[str]:
    try:
        return validate_email_list(_as_list(value), field=field)
    except EmailValidationError as exc:
        raise ToolError(str(exc)) from exc


def _subject(value: object) -> str:
    try:
        return validate_header_value(require_text(value, "subject"), field="subject")
    except EmailValidationError as exc:
        raise ToolError(str(exc)) from exc


def _new_recipient_flags(repos: Repositories, addresses: list[str]) -> list[str]:
    return [address for address in addresses if not repos.recipients.is_known(address)]


def build_gmail_tools(
    gmail: GmailClient,
    repos: Repositories,
    *,
    read_enabled: bool,
) -> list[ToolSpec]:
    def create_draft(arguments: dict[str, Any]) -> ToolResult:
        to = _validated(arguments.get("to"), "recipient")
        cc = _validated(arguments.get("cc"), "cc recipient")
        subject = _subject(arguments.get("subject"))
        body = str(arguments.get("body") or "").strip()
        if not to:
            raise ToolError("A draft needs at least one recipient.")
        if not body:
            raise ToolError("The email body is empty.")
        draft_id = gmail.create_draft(to=to, cc=cc, subject=subject, body=body)
        return ToolResult.success(
            f"Created a Gmail DRAFT (nothing was sent). Draft ID: {draft_id}. "
            f"To: {', '.join(to)}. Subject: {subject}.",
            summary=f"create_draft {draft_id}",
            data={"draft_id": draft_id},
        )

    def send_email_prepare(arguments: dict[str, Any]) -> PreparedAction:
        draft_id = str(arguments.get("draft_id") or "").strip()
        unknown: list[str] = []

        if draft_id:
            draft = gmail.get_draft(draft_id)
            if not draft.to:
                raise ToolError("That draft has no recipients. Ask the user who to send it to.")
            unknown = _new_recipient_flags(repos, draft.to + draft.cc)
            preview = (
                "Send this email (from an existing Gmail draft):\n\n"
                f"To: {', '.join(draft.to)}\n"
                f"Cc: {', '.join(draft.cc) or '(none)'}\n"
                f"Subject: {draft.subject}\n\n"
                f"{draft.body}\n\n"
                + (
                    "WARNING - first-time recipient(s): " + ", ".join(unknown) + "\n"
                    if unknown
                    else ""
                )
                + "Sending cannot be undone."
            )
            frozen = {
                "draft_id": draft_id,
                "draft_hash": draft.content_hash,
                "to": draft.to,
                "cc": draft.cc,
                "subject": draft.subject,
                "body": draft.body,
            }
            return PreparedAction(preview=preview, arguments=frozen)

        to = _validated(arguments.get("to"), "recipient")
        cc = _validated(arguments.get("cc"), "cc recipient")
        subject = _subject(arguments.get("subject"))
        body = str(arguments.get("body") or "").strip()
        if not to:
            raise ToolError("An email needs at least one recipient.")
        if not body:
            raise ToolError("The email body is empty.")
        unknown = _new_recipient_flags(repos, to + cc)
        preview = (
            "Send this email:\n\n"
            f"To: {', '.join(to)}\n"
            f"Cc: {', '.join(cc) or '(none)'}\n"
            f"Subject: {subject}\n\n"
            f"{body}\n\n"
            + ("WARNING - first-time recipient(s): " + ", ".join(unknown) + "\n" if unknown else "")
            + "Sending cannot be undone."
        )
        frozen = {"to": to, "cc": cc, "subject": subject, "body": body}
        return PreparedAction(preview=preview, arguments=frozen)

    def send_email(arguments: dict[str, Any]) -> ToolResult:
        draft_id = str(arguments.get("draft_id") or "").strip()
        if draft_id:
            stored_hash = str(arguments.get("draft_hash") or "")
            current = gmail.get_draft(draft_id)
            if stored_hash and current.content_hash != stored_hash:
                raise ToolError(
                    "The draft was edited after the approval card was created, so nothing was sent. "
                    "Ask the user to review the draft and request sending again."
                )
            message_id = gmail.send_draft(draft_id)
            to = current.to
        else:
            to = _validated(arguments.get("to"), "recipient")
            cc = _validated(arguments.get("cc"), "cc recipient")
            subject = _subject(arguments.get("subject"))
            body = str(arguments.get("body") or "").strip()
            message_id = gmail.send_email(to=to, cc=cc, subject=subject, body=body)

        for address in to:
            repos.recipients.remember(address)
        return ToolResult.success(
            f"Email sent to {', '.join(to)} (message {message_id}).",
            summary=f"send_email to {', '.join(to)}",
            data={"message_id": message_id},
        )

    def search_emails(arguments: dict[str, Any]) -> ToolResult:
        if not read_enabled:
            raise ToolError("Email reading is turned off (ENABLE_GMAIL_READ=false).")
        query = require_text(arguments.get("query"), "query")
        limit = int(arguments.get("max_results") or 10)
        results = gmail.search(query, max_results=limit)
        if not results:
            return ToolResult.success("No emails matched.", summary="search_emails -> 0")
        lines = [
            f"- [{item['id']}] {item['subject']} - from {item['from']} ({item['date']})\n"
            f"  {item['snippet'][:160]}"
            for item in results
        ]
        return ToolResult.success(
            f"{len(results)} email(s):\n" + "\n".join(lines),
            summary=f"search_emails -> {len(results)}",
        )

    def read_email(arguments: dict[str, Any]) -> ToolResult:
        if not read_enabled:
            raise ToolError("Email reading is turned off (ENABLE_GMAIL_READ=false).")
        message_id = require_text(arguments.get("message_id"), "message_id")
        message = gmail.read_message(message_id)
        return ToolResult.success(
            f"From: {message['from']}\nTo: {message['to']}\nDate: {message['date']}\n"
            f"Subject: {message['subject']}\n\n{message['body']}",
            summary=f"read_email {message_id}",
        )

    tools = [
        ToolSpec(
            name="create_draft",
            description=(
                "Create a Gmail draft. Nothing is sent. Use this to prepare an email for review."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "to": {"type": ["string", "array"], "items": {"type": "string"}},
                    "cc": {"type": ["string", "array"], "items": {"type": "string"}},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["to", "subject", "body"],
            },
            func=create_draft,
            risk="LOW",
            service="gmail",
        ),
        ToolSpec(
            name="send_email",
            description=(
                "Send an email, or send an existing draft by draft_id. Always needs the user's "
                "approval, and never guess an address."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "draft_id": {"type": "string"},
                    "to": {"type": ["string", "array"], "items": {"type": "string"}},
                    "cc": {"type": ["string", "array"], "items": {"type": "string"}},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                },
            },
            func=send_email,
            risk="HIGH",
            service="gmail",
            prepare=send_email_prepare,
        ),
    ]

    if read_enabled:
        tools.extend(
            [
                ToolSpec(
                    name="search_emails",
                    description="Search the user's Gmail inbox (read-only).",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Gmail search syntax."},
                            "max_results": {"type": "integer", "minimum": 1, "maximum": 25},
                        },
                        "required": ["query"],
                    },
                    func=search_emails,
                    risk="READ",
                    service="gmail",
                    read_only=True,
                ),
                ToolSpec(
                    name="read_email",
                    description="Read one email by its message ID (read-only).",
                    input_schema={
                        "type": "object",
                        "properties": {"message_id": {"type": "string"}},
                        "required": ["message_id"],
                    },
                    func=read_email,
                    risk="READ",
                    service="gmail",
                    read_only=True,
                ),
            ]
        )
    return tools
