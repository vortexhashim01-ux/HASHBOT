"""Google Gemini implementation of ``LLMClient``.

Design notes:
* Chat history is stored in the app's own neutral shape (text blocks,
  ``tool_use`` blocks, ``tool_result`` blocks). This module translates that
  shape into Gemini's ``Content`` / ``Part`` format on the way out, so the
  orchestrator and the database never learn about a provider.
* Gemini matches a function response to its call by name (and id when the model
  supplied one), so tool ids are tracked while the history is converted.
* ``generate_content_stream`` yields text deltas; the single ``StreamComplete``
  at the end carries the whole result, exactly like the Claude client.
* Provider errors become ``LLMError`` with plain-English text. A raw stack trace
  is never shown in the UI.
"""

from __future__ import annotations

import base64
import json
import uuid
from collections.abc import Iterator
from typing import Any

from google import genai
from google.genai import errors, types

from hashbot.core.models import LLMResult, ToolCall
from hashbot.llm.client import LLMError, StreamComplete, TextDelta

#: Finish reasons that mean "the model refused or was blocked", not "it broke".
_REFUSAL_REASONS = {
    "SAFETY",
    "RECITATION",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "IMAGE_SAFETY",
    "IMAGE_PROHIBITED_CONTENT",
    "IMAGE_RECITATION",
    "PUP_LIMITED_DISABLED",
    "MODEL_ARMOR",
}


class GeminiLLMClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        max_output_tokens: int,
        timeout_seconds: float = 120.0,
    ) -> None:
        if not api_key:
            raise LLMError(
                "No Gemini API key found. Open .env and set GEMINI_API_KEY, "
                "then restart the app. A free key is available at "
                "aistudio.google.com/apikey."
            )
        self.model = model
        self.max_output_tokens = max_output_tokens
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
        )

    # ------------------------------------------------------------------ stream
    def stream(
        self,
        *,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> Iterator[TextDelta | StreamComplete]:
        contents = to_contents(messages)
        config = self._config(system, tools)

        text_parts: list[str] = []
        calls: list[ToolCall] = []
        finish: str | None = None
        prompt_tokens = 0
        output_tokens = 0
        block_reason: str | None = None

        try:
            stream = self._client.models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            )
            for chunk in stream:
                finish = _finish_reason(chunk) or finish
                for part in _parts(chunk):
                    text = getattr(part, "text", None)
                    if text:
                        text_parts.append(text)
                        yield TextDelta(text)
                    call = getattr(part, "function_call", None)
                    if call is not None:
                        calls.append(
                            _to_tool_call(call, getattr(part, "thought_signature", None))
                        )

                usage = getattr(chunk, "usage_metadata", None)
                if usage is not None:
                    prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
                    output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)

                feedback = getattr(chunk, "prompt_feedback", None)
                if feedback is not None and getattr(feedback, "block_reason", None):
                    block_reason = str(feedback.block_reason)
        except errors.APIError as exc:
            raise _translate_api_error(exc, self.model) from exc
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001 - a friendly wall instead of a traceback
            raise _translate_unknown_error(exc) from exc

        stop_reason = _stop_reason(finish, calls, block_reason)
        yield StreamComplete(
            LLMResult(
                text="".join(text_parts),
                tool_calls=calls,
                stop_reason=stop_reason,
                input_tokens=prompt_tokens,
                output_tokens=output_tokens,
                refusal=block_reason if stop_reason == "refusal" else None,
            )
        )

    # ------------------------------------------------------------------ config
    def _config(self, system: str, tools: list[dict] | None) -> types.GenerateContentConfig:
        kwargs: dict[str, Any] = {
            "system_instruction": system,
            "max_output_tokens": self.max_output_tokens,
        }
        if tools:
            kwargs["tools"] = to_tools(tools)
            # We run tools ourselves (the approval gate lives there), so the SDK
            # must never call a Python function on its own.
            kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(
                disable=True
            )
        return types.GenerateContentConfig(**kwargs)


# --------------------------------------------------------------------- convert
def to_contents(messages: list[dict]) -> list[types.Content]:
    """Translate the app's neutral history into Gemini ``Content`` objects."""
    id_to_name: dict[str, str] = {}
    for message in messages:
        for block in _blocks(message):
            if block.get("type") == "tool_use" and block.get("id"):
                id_to_name[str(block["id"])] = str(block.get("name", ""))

    contents: list[types.Content] = []
    for message in messages:
        role = "model" if message.get("role") == "assistant" else "user"
        parts: list[types.Part] = []
        for block in _blocks(message):
            part = _to_part(block, id_to_name)
            if part is not None:
                parts.append(part)
        if not parts:
            continue
        if contents and contents[-1].role == role:
            # Gemini expects alternating turns; joining is harmless and keeps a
            # trimmed history valid.
            contents[-1].parts = list(contents[-1].parts or []) + parts
        else:
            contents.append(types.Content(role=role, parts=parts))
    return contents


def to_tools(tools: list[dict]) -> list[types.Tool]:
    """Translate tool specs (name/description/JSON schema) into Gemini tools."""
    declarations = []
    for spec in tools:
        schema = spec.get("input_schema") or {"type": "object", "properties": {}}
        declarations.append(
            types.FunctionDeclaration(
                name=str(spec.get("name", "")),
                description=str(spec.get("description", "")),
                parameters_json_schema=schema,
            )
        )
    return [types.Tool(function_declarations=declarations)]


def _blocks(message: dict) -> list[dict]:
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    if not content:
        return []
    return [block for block in content if isinstance(block, dict)]


def _to_part(block: dict, id_to_name: dict[str, str]) -> types.Part | None:
    kind = block.get("type")
    if kind == "text":
        text = str(block.get("text", ""))
        return types.Part.from_text(text=text) if text else None

    if kind == "tool_use":
        signature = _decode_signature(block.get("thought_signature"))
        return types.Part(
            function_call=types.FunctionCall(
                id=str(block.get("id") or ""),
                name=str(block.get("name", "")),
                args=block.get("input") or {},
            ),
            thought_signature=signature,
        )

    if kind == "tool_result":
        tool_id = str(block.get("tool_use_id") or "")
        name = id_to_name.get(tool_id, "")
        if not name:
            # An orphaned result would make Gemini reject the request; dropping
            # it is safer than inventing a tool name.
            return None
        body = block.get("content")
        if not isinstance(body, str):
            body = json.dumps(body, ensure_ascii=False, default=str)
        key = "error" if block.get("is_error") else "result"
        return types.Part(
            function_response=types.FunctionResponse(
                id=tool_id,
                name=name,
                response={key: body},
            )
        )

    return None


def _to_tool_call(call: Any, signature: bytes | str | None = None) -> ToolCall:
    arguments = getattr(call, "args", None)
    return ToolCall(
        id=str(getattr(call, "id", "") or f"call_{uuid.uuid4().hex[:12]}"),
        name=str(getattr(call, "name", "") or ""),
        arguments=arguments if isinstance(arguments, dict) else {},
        thought_signature=_encode_signature(signature),
    )


def _encode_signature(signature: bytes | str | None) -> str | None:
    """Store the signature as text so it round-trips through SQLite JSON."""
    if not signature:
        return None
    if isinstance(signature, bytes):
        return base64.b64encode(signature).decode("ascii")
    return signature


def _decode_signature(signature: str | None) -> bytes | None:
    if not signature:
        return None
    try:
        return base64.b64decode(signature, validate=True)
    except Exception:  # noqa: BLE001 - an old/odd value must not break chat
        return None


def _parts(chunk: Any) -> list[Any]:
    parts: list[Any] = []
    for candidate in getattr(chunk, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        parts.extend(getattr(content, "parts", None) or [])
    return parts


def _finish_reason(chunk: Any) -> str | None:
    for candidate in getattr(chunk, "candidates", None) or []:
        reason = getattr(candidate, "finish_reason", None)
        if reason is not None:
            return str(getattr(reason, "name", reason))
    return None


def _stop_reason(
    finish: str | None, calls: list[ToolCall], block_reason: str | None
) -> str:
    if block_reason:
        return "refusal"
    if finish is None:
        return "tool_use" if calls else "end_turn"
    if finish == "STOP":
        return "tool_use" if calls else "end_turn"
    if finish == "MAX_TOKENS":
        return "max_tokens"
    if finish in _REFUSAL_REASONS:
        return "refusal"
    if finish == "CONTINUATION":
        return "tool_use" if calls else "end_turn"
    return "tool_use" if calls else "end_turn"


# ---------------------------------------------------------------------- errors
def _translate_api_error(exc: errors.APIError, model: str) -> LLMError:
    # ``code`` is the HTTP status (int); ``status`` is a string like
    # "DEADLINE_EXCEEDED", so only ``code`` may be compared to numbers.
    code = getattr(exc, "code", None)
    if not isinstance(code, int):
        status = getattr(exc, "status", None)
        code = status if isinstance(status, int) else None
    raw = str(getattr(exc, "message", "") or exc)

    if code == 400:
        return LLMError(
            "Gemini could not understand the request. This usually means the "
            "conversation history is malformed; start a new chat and try again."
        )
    if code in (401, 403):
        return LLMError(
            "Google rejected your API key or refused access. Check GEMINI_API_KEY "
            "in .env, and make sure the key is not restricted to another API. "
            "Create a fresh free key at aistudio.google.com/apikey if needed."
        )
    if code == 404:
        return LLMError(
            f"The Gemini model '{model}' was not found. Check GEMINI_MODEL in .env "
            "against the models listed at ai.google.dev/gemini-api/docs/models."
        )
    if code == 429:
        return LLMError(
            "The Gemini free tier is rate-limiting you (quota reached). Wait a "
            "minute and try again, or lower DAILY_MESSAGE_CAP in Settings.",
            retryable=True,
        )
    if code in (500, 502, 503, 504):
        return LLMError(
            "Google's servers are busy or slow right now. Try again in a moment.",
            retryable=True,
        )
    return LLMError(
        "Gemini returned an error. Try again in a moment."
        + (f" ({raw[:160]})" if raw and "html" not in raw.lower() else "")
    )


def _translate_unknown_error(exc: Exception) -> LLMError:
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if "timeout" in name or "timeout" in text:
        return LLMError(
            "The request to Gemini timed out. Try again, or shorten the message.",
            retryable=True,
        )
    if "connect" in name or "network" in name or "connection" in text:
        return LLMError(
            "Could not reach Google. Check your internet connection and try again.",
            retryable=True,
        )
    return LLMError("Something went wrong while talking to Gemini. Try again in a moment.")
