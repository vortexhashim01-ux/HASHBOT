"""Conversation history for the LLM.

The golden rule: a tool call and its tool result are one atomic unit. If you
trim between them, the provider API rejects the request ("unexpected
tool_use_id" or similar), so ``trim_messages`` always cuts on unit boundaries
and never leaves an orphan result at the start.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

from hashbot.core.models import StoredMessage


def blocks_of(message: dict[str, Any]) -> list[dict[str, Any]]:
    content = message.get("content")
    return content if isinstance(content, list) else []


def has_tool_use(message: dict[str, Any]) -> bool:
    return any(block.get("type") == "tool_use" for block in blocks_of(message))


def has_tool_result(message: dict[str, Any]) -> bool:
    return any(block.get("type") == "tool_result" for block in blocks_of(message))


def to_api_message(row: StoredMessage) -> dict[str, Any] | None:
    """Convert one stored row into the neutral message shape both clients use."""
    if row.blocks:
        return {"role": row.role, "content": row.blocks}
    text = (row.content or "").strip()
    if not text:
        return None
    return {"role": row.role, "content": text}


def merge_consecutive(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Providers expect alternating roles; merge accidental same-role text runs.

    Tool-result messages are never merged, because their ids must stay paired
    with the assistant's tool_use blocks.
    """
    merged: list[dict[str, Any]] = []
    for message in messages:
        if (
            merged
            and merged[-1]["role"] == message["role"]
            and not has_tool_result(message)
            and not has_tool_result(merged[-1])
            and not has_tool_use(merged[-1])
        ):
            previous = merged[-1]
            prev_text = previous["content"] if isinstance(previous["content"], str) else ""
            new_text = message["content"] if isinstance(message["content"], str) else ""
            previous["content"] = (prev_text + "\n\n" + new_text).strip()
            continue
        merged.append(dict(message))
    return merged


def _units(messages: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group each assistant tool_use message with its following tool results."""
    units: list[list[dict[str, Any]]] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        if has_tool_use(message) and index + 1 < len(messages) and has_tool_result(messages[index + 1]):
            units.append([message, messages[index + 1]])
            index += 2
        else:
            units.append([message])
            index += 1
    return units


def trim_messages(messages: Sequence[dict[str, Any]], max_messages: int) -> list[dict[str, Any]]:
    """Keep the newest ``max_messages`` messages without breaking tool pairs."""
    if max_messages <= 0:
        return []
    if len(messages) <= max_messages:
        return [dict(message) for message in messages]

    units = _units(messages)
    chosen: list[list[dict[str, Any]]] = []
    count = 0
    for unit in reversed(units):
        if chosen and count + len(unit) > max_messages:
            break
        chosen.append(unit)
        count += len(unit)
        if count >= max_messages:
            break

    flat = [dict(message) for unit in reversed(chosen) for message in unit]

    # The first message must be a plain user message: providers reject a
    # conversation that starts mid tool exchange.
    while flat:
        first = flat[0]
        if first["role"] == "assistant" or has_tool_result(first):
            flat.pop(0)
            continue
        break

    if not flat:
        # Never return a window with nothing usable in it: fall back to the
        # newest ordinary user message.
        for message in reversed(messages):
            if message.get("role") == "user" and not has_tool_result(message):
                return [dict(message)]
        return []
    return flat


def build_history(
    rows: Iterable[StoredMessage],
    *,
    max_messages: int,
) -> list[dict[str, Any]]:
    messages = [api for api in (to_api_message(row) for row in rows) if api is not None]
    messages = merge_consecutive(messages)
    return trim_messages(messages, max_messages)


def visible_text(row: StoredMessage) -> str:
    """The text a person should read in the chat transcript.

    Tool calls are deliberately left out: the chat page already shows them as a
    separate "Used: ..." caption, and repeating them inside the bubble reads
    like the assistant said "[used tool send_email]" out loud.
    """
    if row.blocks:
        parts = [
            str(block.get("text", ""))
            for block in row.blocks
            if block.get("type") == "text"
        ]
        return "\n".join(part for part in parts if part).strip()
    return (row.content or "").strip()


def text_of(row: StoredMessage) -> str:
    """Best-effort plain text of a stored message (used for summaries)."""
    if row.content:
        return row.content
    parts: list[str] = []
    for block in row.blocks or []:
        if block.get("type") == "text":
            parts.append(str(block.get("text", "")))
        elif block.get("type") == "tool_use":
            parts.append(f"[used tool {block.get('name')}]")
    return " ".join(part for part in parts if part).strip()
