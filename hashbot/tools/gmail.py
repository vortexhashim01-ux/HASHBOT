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
    is_placeholder_body,
    is_placeholder_subject,
    looks_like_instruction,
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
        subject = validate_header_value(require_text(value, "subject"), field="subject")
    except EmailValidationError as exc:
        raise ToolError(str(exc)) from exc
    if is_placeholder_subject(subject):
        raise ToolError(
            f"'{subject}' is not a subject line. Write a few words that name the topic, "
            "e.g. 'Congrats on the new job', then call the tool again."
        )
    return subject


def _ready_body(value: object) -> str:
    """Return the body only if it looks like real email text, not an instruction.

    The model is told to compose the email, but it sometimes copies the request
    into "body" ("message", "send a message to Ravi"). Sending that would be
    worse than failing, so the tool refuses placeholders and gives the model one
    more turn with a specific instruction to write the real text.
    """
    body = str(value or "").strip()
    if not body:
        raise ToolError("The email body is empty.")
    plain = " ".join(body.split()).strip("\"'")
    if is_placeholder_body(plain):
        raise ToolError(
            f"'{plain}' is a placeholder, not an email. Write the message the recipient should "
            "actually read - a greeting, the purpose in a sentence or two, the detail the user "
            "mentioned, and a sign-off - then call the tool again with that text as body."
        )
    if looks_like_instruction(plain):
        raise ToolError(
            f"The body still reads like the instruction ('{plain}'), not the message. Rewrite it "
            "as the email itself, in the user's voice, and call the tool again."
        )
    return body


def _new_recipient_flags(repos: Repositories, addresses: list[str]) -> list[str]:
    return [address for address in addresses if not repos.recipients.is_known(address)]


def _thread_args(arguments: dict[str, Any]) -> dict[str, str]:
    """Reply-in-thread fields. Header values must never contain a line break."""
    values = {
        "thread_id": str(arguments.get("thread_id") or "").strip(),
        "in_reply_to": str(arguments.get("in_reply_to") or "").strip(),
        "references": str(arguments.get("references") or "").strip(),
    }
    for value in values.values():
        if not value:
            continue
        try:
            validate_header_value(value, field="thread id", max_length=4000)
        except EmailValidationError as exc:
            raise ToolError(str(exc)) from exc
    return values


def _record_sent(
    gmail: GmailClient,
    repos: Repositories,
    *,
    message_id: str,
    to: list[str],
    subject: str,
    body: str,
) -> None:
    """Remember the thread so an incoming reply can be recognised later.

    Reading the thread id needs the read scope; without it this is skipped and
    the auto-replier simply has nothing to match.
    """
    try:
        thread_id = gmail.message_thread_id(message_id)
        repos.sent_emails.remember(
            message_id=message_id,
            thread_id=thread_id,
            to_addr=", ".join(to),
            subject=subject,
            body=body,
        )
    except Exception:  # noqa: BLE001 - bookkeeping must never fail a send
        pass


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
        body = _ready_body(arguments.get("body"))
        if not to:
            raise ToolError("A draft needs at least one recipient.")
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
        body = _ready_body(arguments.get("body"))
        thread = _thread_args(arguments)
        if not to:
            raise ToolError("An email needs at least one recipient.")
        unknown = _new_recipient_flags(repos, to + cc)
        heading = (
            "Send this reply (it stays in the same email thread):\n\n"
            if thread["thread_id"]
            else "Send this email:\n\n"
        )
        preview = (
            heading
            + f"To: {', '.join(to)}\n"
            f"Cc: {', '.join(cc) or '(none)'}\n"
            f"Subject: {subject}\n\n"
            f"{body}\n\n"
            + ("WARNING - first-time recipient(s): " + ", ".join(unknown) + "\n" if unknown else "")
            + "Sending cannot be undone."
        )
        frozen = {"to": to, "cc": cc, "subject": subject, "body": body}
        if thread["thread_id"]:
            frozen.update(thread)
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
            subject = current.subject
            body = current.body
        else:
            to = _validated(arguments.get("to"), "recipient")
            cc = _validated(arguments.get("cc"), "cc recipient")
            subject = _subject(arguments.get("subject"))
            body = _ready_body(arguments.get("body"))
            thread = _thread_args(arguments)
            if thread["thread_id"]:
                message_id = gmail.send_reply(
                    to=to,
                    subject=subject,
                    body=body,
                    thread_id=thread["thread_id"],
                    in_reply_to=thread["in_reply_to"],
                    references=thread["references"],
                )
            else:
                message_id = gmail.send_email(to=to, cc=cc, subject=subject, body=body)

        _record_sent(
            gmail, repos, message_id=message_id, to=to, subject=subject, body=body
        )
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
                "Create a Gmail draft (nothing is sent). You compose the email yourself: write a "
                "specific subject naming the topic and a complete, ready-to-send body in the "
                "user's voice. Never copy the user's instruction, or a bare word such as "
                "'message', into the body."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "to": {
                        "type": ["string", "array"],
                        "items": {"type": "string"},
                        "description": "Recipient address(es). Never guess one; ask the user.",
                    },
                    "cc": {
                        "type": ["string", "array"],
                        "items": {"type": "string"},
                        "description": "Optional cc address(es).",
                    },
                    "subject": {
                        "type": "string",
                        "description": (
                            "Specific subject naming the topic, e.g. 'Congrats on the new job'. "
                            "Not 'Message', 'Hello', or blank."
                        ),
                    },
                    "body": {
                        "type": "string",
                        "description": (
                            "The complete email text the recipient will read: greeting, purpose, "
                            "the concrete detail the user gave, and a sign-off. Compose this "
                            "yourself. Never the user's instruction and never a placeholder word."
                        ),
                    },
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
                "Send an email, or send an existing draft by draft_id. You compose the subject "
                "and body yourself (the finished message, never the user's instruction). Always "
                "needs the user's approval, and never guess an address."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "draft_id": {
                        "type": "string",
                        "description": "Send an existing draft instead of new content.",
                    },
                    "to": {
                        "type": ["string", "array"],
                        "items": {"type": "string"},
                        "description": "Recipient address(es). Never guess one; ask the user.",
                    },
                    "cc": {
                        "type": ["string", "array"],
                        "items": {"type": "string"},
                        "description": "Optional cc address(es).",
                    },
                    "subject": {
                        "type": "string",
                        "description": (
                            "Specific subject naming the topic. Not 'Message', 'Hello', or blank."
                        ),
                    },
                    "body": {
                        "type": "string",
                        "description": (
                            "The complete email text the recipient will read: greeting, purpose, "
                            "the concrete detail the user gave, and a sign-off. Compose this "
                            "yourself. Never the user's instruction and never a placeholder word."
                        ),
                    },
                    "thread_id": {
                        "type": "string",
                        "description": (
                            "Only when replying inside an existing Gmail thread; the reply then "
                            "stays under the original email."
                        ),
                    },
                    "in_reply_to": {
                        "type": "string",
                        "description": "Optional Message-ID of the message being replied to.",
                    },
                    "references": {
                        "type": "string",
                        "description": "Optional References header from the original message.",
                    },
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
