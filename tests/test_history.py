"""History trimming must never split a tool call from its tool result.

The Claude API rejects a conversation where an assistant ``tool_use`` block has
no matching ``tool_result`` (and vice versa), so these tests pin the invariant.
"""

from __future__ import annotations

from hashbot.core.history import (
    build_history,
    has_tool_result,
    has_tool_use,
    merge_consecutive,
    trim_messages,
)
from hashbot.core.models import StoredMessage


def _row(message_id: str, role: str, content: str = "", blocks=None) -> StoredMessage:
    return StoredMessage(
        id=message_id,
        conversation_id="c1",
        role=role,
        content=content,
        blocks=blocks,
        created_at="2026-11-14T10:00:00+00:00",
    )


def _messages() -> list[dict]:
    return [
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "t1", "name": "list_tasks", "input": {}}
            ],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "[]"}],
        },
        {"role": "assistant", "content": "done"},
        {"role": "user", "content": "next"},
    ]


def test_trim_keeps_tool_pairs_together() -> None:
    trimmed = trim_messages(_messages(), 10)

    assert len(trimmed) == 5

    # Walk the result: every tool_use must be immediately followed by a user
    # message carrying the matching tool_result, and no result may be orphaned.
    for index, message in enumerate(trimmed):
        if has_tool_use(message):
            assert index + 1 < len(trimmed)
            assert has_tool_result(trimmed[index + 1])
        if has_tool_result(message):
            assert index > 0 and has_tool_use(trimmed[index - 1])


def test_trim_never_starts_with_assistant_or_tool_result() -> None:
    for limit in (1, 2, 3, 4, 5):
        trimmed = trim_messages(_messages(), limit)
        assert trimmed, f"limit {limit} produced an empty history"
        assert trimmed[0]["role"] == "user"
        assert not has_tool_result(trimmed[0])


def test_trim_small_limit_falls_back_to_newest_user_message() -> None:
    trimmed = trim_messages(_messages(), 2)
    assert trimmed == [{"role": "user", "content": "next"}]

    pair_only = [
        {"role": "user", "content": "hi"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "t1", "name": "x", "input": {}}],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}],
        },
    ]
    assert trim_messages(pair_only, 2) == [{"role": "user", "content": "hi"}]


def test_trim_zero_returns_empty() -> None:
    assert trim_messages(_messages(), 0) == []


def test_build_history_from_stored_rows_keeps_blocks() -> None:
    rows = [
        _row("m1", "user", "hello"),
        _row(
            "m2",
            "assistant",
            "",
            blocks=[
                {"type": "text", "text": "checking"},
                {"type": "tool_use", "id": "t1", "name": "get_current_time", "input": {}},
            ],
        ),
        _row(
            "m3",
            "user",
            "",
            blocks=[
                {"type": "tool_result", "tool_use_id": "t1", "content": "12:00"},
            ],
        ),
        _row("m4", "assistant", "It is noon."),
    ]

    history = build_history(rows, max_messages=10)

    assert [message["role"] for message in history] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert history[1]["content"][1]["type"] == "tool_use"
    assert history[2]["content"][0]["type"] == "tool_result"


def test_build_history_drops_empty_rows() -> None:
    rows = [_row("m1", "user", "hi"), _row("m2", "assistant", "")]
    assert build_history(rows, max_messages=10) == [{"role": "user", "content": "hi"}]


def test_merge_consecutive_joins_plain_text_only() -> None:
    merged = merge_consecutive(
        [
            {"role": "user", "content": "one"},
            {"role": "user", "content": "two"},
            {"role": "assistant", "content": "answer"},
        ]
    )
    assert merged[0]["content"] == "one\n\ntwo"
    assert merged[1]["role"] == "assistant"
