"""Provider-independent LLM interface.

The rest of the app only knows about this small protocol, so adding or swapping
a provider means writing one new class, not touching the chat logic or the
tools.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Protocol, runtime_checkable

from hashbot.core.models import LLMResult


class LLMError(Exception):
    """A friendly, user-showable failure (never a raw stack trace)."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class StreamComplete:
    result: LLMResult


LLMEvent = TextDelta | StreamComplete


@runtime_checkable
class LLMClient(Protocol):
    model: str

    def stream(
        self,
        *,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> Iterator[LLMEvent]:
        """Yield text deltas, then exactly one ``StreamComplete``."""
        ...


@dataclass(frozen=True)
class LLMConfig:
    model: str
    max_output_tokens: int


STOP_REASON_HELP = {
    "end_turn": "finished",
    "tool_use": "asked to use a tool",
    "max_tokens": "hit the output token limit",
    "stop_sequence": "finished at a stop sequence",
    "refusal": "declined the request",
    "pause_turn": "paused before finishing",
}
