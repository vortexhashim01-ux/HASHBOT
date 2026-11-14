"""Typed events exchanged between the orchestrator and the UI."""

from __future__ import annotations

from dataclasses import dataclass

from hashbot.core.models import PendingAction


@dataclass(frozen=True)
class AssistantDelta:
    text: str


@dataclass(frozen=True)
class ToolStatus:
    """Shown as a small status line, e.g. 'Using tool: add_task...'."""

    text: str
    tool: str


@dataclass(frozen=True)
class ApprovalQueued:
    action: PendingAction
    duplicate: bool = False


@dataclass(frozen=True)
class Notice:
    text: str


@dataclass(frozen=True)
class TurnFinished:
    reply: str
    stop_reason: str


@dataclass(frozen=True)
class TurnFailed:
    message: str


ChatEvent = AssistantDelta | ToolStatus | ApprovalQueued | Notice | TurnFinished | TurnFailed
