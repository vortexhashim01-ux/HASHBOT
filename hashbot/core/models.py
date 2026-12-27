"""Small, typed data structures shared by every layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Conversation:
    id: str
    title: str
    created_at: str
    updated_at: str
    summary: str | None = None
    summary_upto: str | None = None


@dataclass(frozen=True)
class StoredMessage:
    id: str
    conversation_id: str
    role: str
    content: str
    blocks: list[dict[str, Any]] | None
    created_at: str


@dataclass(frozen=True)
class AuditEntry:
    id: int
    ts: str
    conversation_id: str | None
    tool: str
    args_summary: str
    result_summary: str
    success: bool
    duration_ms: int | None
    user_id: str = ""


@dataclass(frozen=True)
class PendingAction:
    id: str
    conversation_id: str | None
    tool: str
    arguments: dict[str, Any]
    preview: str
    risk: str
    status: str
    created_at: str
    expires_at: str
    finished_at: str | None = None
    result_summary: str | None = None
    user_id: str = ""

    @property
    def is_expired(self) -> bool:
        from hashbot.core.timeutil import parse_iso, utc_now

        return parse_iso(self.expires_at) <= utc_now()


@dataclass(frozen=True)
class Note:
    id: str
    text: str
    created_at: str


@dataclass(frozen=True)
class Reminder:
    id: str
    text: str
    remind_at: str
    created_at: str
    delivered_at: str | None
    kind: str = "reminder"


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    #: Gemini 3 attaches a signed token to each function call. It must be sent
    #: back with the call or the next request is rejected. Base64 text so it
    #: survives JSON storage in SQLite; other providers leave it empty.
    thought_signature: str | None = None


@dataclass
class LLMResult:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = "end_turn"
    input_tokens: int = 0
    output_tokens: int = 0
    refusal: str | None = None

    @property
    def hit_token_limit(self) -> bool:
        return self.stop_reason == "max_tokens"

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


@dataclass
class ToolResult:
    ok: bool
    content: str
    summary: str = ""
    data: Any = None

    @classmethod
    def success(cls, content: str, *, summary: str = "", data: Any = None) -> "ToolResult":
        return cls(ok=True, content=content, summary=summary or content[:200], data=data)

    @classmethod
    def failure(cls, message: str, *, summary: str = "") -> "ToolResult":
        return cls(ok=False, content=message, summary=summary or message[:200])


@dataclass(frozen=True)
class TestResult:
    ok: bool
    message: str


@dataclass(frozen=True)
class StatusRow:
    info: Any
    value: str
    display: str
    source: str
    status: str  # filled | missing_required | missing_optional | default


@dataclass
class ParsedDraft:
    draft_id: str
    to: list[str]
    cc: list[str]
    subject: str
    body: str
    content_hash: str


@dataclass(frozen=True)
class SentEmail:
    """One email HASHBOT sent, kept so a reply can be recognised later."""

    message_id: str
    thread_id: str
    to_addr: str
    subject: str
    body: str
    sent_at: str
    source: str = "tool"


@dataclass(frozen=True)
class EmailReply:
    """An incoming reply to a HASHBOT email and what was decided about it."""

    id: str
    message_id: str
    thread_id: str
    from_addr: str
    subject: str
    body: str
    tone: str
    category: str
    decision: str  # auto_sent | held | skipped | failed
    reason: str
    reply_subject: str
    reply_body: str
    seen_at: str
    handled_at: str | None = None
    action_id: str | None = None
    reply_message_id: str | None = None


def dt_from_iso(value: str) -> datetime:
    from hashbot.core.timeutil import parse_iso

    return parse_iso(value)
