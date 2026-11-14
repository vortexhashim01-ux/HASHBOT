"""Anthropic (Claude) implementation of ``LLMClient``.

Design notes:
* Streaming is used so the UI can show words as they arrive.
* The SDK's built-in retries are used (``max_retries``); we do not stack a
  second retry loop on top.
* EVERY stop reason is translated into something the orchestrator understands.
* Provider errors become ``LLMError`` with plain-English text. Stack traces are
  never shown in the UI.
"""

from __future__ import annotations

from collections.abc import Iterator

import anthropic

from hashbot.core.models import LLMResult, ToolCall
from hashbot.llm.client import LLMError, StreamComplete, TextDelta


def _for_anthropic(messages: list[dict]) -> list[dict]:
    """Drop fields that only exist for another provider (Gemini signatures)."""
    cleaned: list[dict] = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            content = [
                {key: value for key, value in block.items() if key != "thought_signature"}
                if isinstance(block, dict)
                else block
                for block in content
            ]
        cleaned.append({**message, "content": content})
    return cleaned


class AnthropicLLMClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        max_output_tokens: int,
        timeout_seconds: float = 120.0,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise LLMError(
                "No Anthropic API key found. Open .env and set ANTHROPIC_API_KEY, "
                "then restart the app."
            )
        self.model = model
        self.max_output_tokens = max_output_tokens
        self._client = anthropic.Anthropic(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=max_retries,
        )

    def stream(
        self,
        *,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> Iterator[TextDelta | StreamComplete]:
        kwargs: dict = {
            "model": self.model,
            "max_tokens": self.max_output_tokens,
            "system": system,
            "messages": _for_anthropic(messages),
        }
        if tools:
            kwargs["tools"] = tools

        try:
            with self._client.messages.stream(**kwargs) as stream:
                for text in stream.text_stream:
                    if text:
                        yield TextDelta(text)
                final = stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise LLMError(
                "Anthropic rejected your API key. Check ANTHROPIC_API_KEY in .env "
                "(a key starts with sk-ant-)."
            ) from exc
        except anthropic.PermissionDeniedError as exc:
            raise LLMError(
                "Your Anthropic key is not allowed to use this model. "
                "Try a different ANTHROPIC_MODEL or check your plan."
            ) from exc
        except anthropic.NotFoundError as exc:
            raise LLMError(
                f"The model '{self.model}' was not found. Check ANTHROPIC_MODEL in .env "
                "against the current model IDs in the Claude docs."
            ) from exc
        except anthropic.RateLimitError as exc:
            raise LLMError(
                "Anthropic is rate-limiting or you are out of credit. Wait a moment, "
                "check your billing, then try again.",
                retryable=True,
            ) from exc
        except anthropic.APITimeoutError as exc:
            raise LLMError(
                "The request to Claude timed out. Try again, or shorten the message.",
                retryable=True,
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError(
                "Could not reach Anthropic. Check your internet connection and try again.",
                retryable=True,
            ) from exc
        except anthropic.BadRequestError as exc:
            raise LLMError(
                "Claude could not understand the request. This usually means the "
                "conversation history is malformed; start a new chat and try again."
            ) from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(
                f"Anthropic returned an error (HTTP {exc.status_code}). Try again in a moment."
            ) from exc
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001 - a friendly wall instead of a traceback
            raise LLMError(
                "Something went wrong while talking to Claude. Try again in a moment."
            ) from exc

        result = self._to_result(final)
        yield StreamComplete(result)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _to_result(message: object) -> LLMResult:
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        refusal: str | None = None

        for block in getattr(message, "content", []) or []:
            block_type = getattr(block, "type", None)
            if block_type == "text":
                text_parts.append(getattr(block, "text", "") or "")
            elif block_type == "tool_use":
                raw_input = getattr(block, "input", {}) or {}
                tool_calls.append(
                    ToolCall(
                        id=getattr(block, "id", ""),
                        name=getattr(block, "name", ""),
                        arguments=raw_input if isinstance(raw_input, dict) else {},
                    )
                )

        stop_reason = getattr(message, "stop_reason", None) or "end_turn"
        if stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            refusal = getattr(details, "reason", None) if details else None

        usage = getattr(message, "usage", None)
        return LLMResult(
            text="".join(text_parts),
            tool_calls=tool_calls,
            stop_reason=str(stop_reason),
            input_tokens=int(getattr(usage, "input_tokens", 0) or 0) if usage else 0,
            output_tokens=int(getattr(usage, "output_tokens", 0) or 0) if usage else 0,
            refusal=refusal,
        )
