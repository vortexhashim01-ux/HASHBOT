"""Orchestrator guards: the daily cap and tool-result truncation."""

from __future__ import annotations

from hashbot.core.events import TurnFailed, TurnFinished
from hashbot.core.models import LLMResult, ToolCall, ToolResult
from hashbot.core.orchestrator import MAX_TOOL_RESULT_CHARS, Orchestrator
from hashbot.llm.client import StreamComplete, TextDelta
from hashbot.tools.registry import ToolRegistry, ToolSpec


class ScriptedLLM:
    model = "fake"

    def __init__(self, results: list[LLMResult]) -> None:
        self.results = results
        self.calls = 0

    def stream(self, *, system, messages, tools=None):
        result = self.results[min(self.calls, len(self.results) - 1)]
        self.calls += 1
        if result.text:
            yield TextDelta(result.text)
        yield StreamComplete(result)


def test_daily_cap_blocks_the_llm(repos, settings_factory) -> None:
    settings = settings_factory(daily_message_cap=1)
    conversation = repos.conversations.create()
    llm = ScriptedLLM([LLMResult(text="Hello!")])
    orchestrator = Orchestrator(
        llm=llm,
        registry=ToolRegistry(),
        repos=repos,
        settings=settings,
        conversation_id=conversation.id,
    )

    list(orchestrator.stream_turn("first message"))
    assert llm.calls == 1

    events = list(orchestrator.stream_turn("second message"))
    assert llm.calls == 1, "the cap must stop the call before the provider is reached"
    failed = [event for event in events if isinstance(event, TurnFailed)]
    assert failed and "daily limit" in failed[0].message


def test_oversized_tool_results_are_truncated(repos, settings_factory) -> None:
    settings = settings_factory()
    conversation = repos.conversations.create()

    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="huge",
            description="Returns too much text.",
            input_schema={"type": "object", "properties": {}},
            func=lambda arguments: ToolResult.success("x" * 10_000),
            risk="READ",
            service="test",
            read_only=True,
        )
    )
    llm = ScriptedLLM(
        [
            LLMResult(
                text="",
                tool_calls=[ToolCall(id="t1", name="huge", arguments={})],
                stop_reason="tool_use",
            ),
            LLMResult(text="Summarised.", stop_reason="end_turn"),
        ]
    )
    orchestrator = Orchestrator(
        llm=llm,
        registry=registry,
        repos=repos,
        settings=settings,
        conversation_id=conversation.id,
    )

    events = list(orchestrator.stream_turn("give me everything"))
    assert isinstance(events[-1], TurnFinished)

    result_blocks = [
        block
        for row in repos.messages.list_for(conversation.id)
        for block in (row.blocks or [])
        if block.get("type") == "tool_result"
    ]
    assert result_blocks
    content = result_blocks[0]["content"]
    assert "[result truncated]" in content
    assert len(content) <= MAX_TOOL_RESULT_CHARS + 500


def test_multiple_tool_calls_in_one_turn_all_run(repos, settings_factory) -> None:
    settings = settings_factory()
    conversation = repos.conversations.create()
    calls: list[str] = []

    registry = ToolRegistry()
    for name in ("alpha", "beta"):
        registry.register(
            ToolSpec(
                name=name,
                description="test",
                input_schema={"type": "object", "properties": {}},
                func=lambda arguments, n=name: (
                    calls.append(n),
                    ToolResult.success(f"{n} done"),
                )[1],
                risk="READ",
                service="test",
            )
        )

    llm = ScriptedLLM(
        [
            LLMResult(
                text="",
                tool_calls=[
                    ToolCall(id="t1", name="alpha", arguments={}),
                    ToolCall(id="t2", name="beta", arguments={}),
                ],
                stop_reason="tool_use",
            ),
            LLMResult(text="Both done.", stop_reason="end_turn"),
        ]
    )
    orchestrator = Orchestrator(
        llm=llm,
        registry=registry,
        repos=repos,
        settings=settings,
        conversation_id=conversation.id,
    )

    list(orchestrator.stream_turn("run both"))
    assert calls == ["alpha", "beta"]

    tool_result_rows = [
        row
        for row in repos.messages.list_for(conversation.id)
        if row.blocks and any(b.get("type") == "tool_result" for b in row.blocks)
    ]
    assert len(tool_result_rows) == 1
    assert len(tool_result_rows[0].blocks) == 2
