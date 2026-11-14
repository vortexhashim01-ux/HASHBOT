"""The approval gate: frozen arguments, atomic approve, dedupe, expiry.

These are the most important tests in the project: if any of them fails, a HIGH
action could run twice, run without a click, or run with different arguments
than the ones the user saw.
"""

from __future__ import annotations

import json

from hashbot.core.approvals import ApprovalService
from hashbot.core.events import ApprovalQueued, TurnFinished
from hashbot.core.models import LLMResult, ToolCall, ToolResult
from hashbot.core.orchestrator import Orchestrator
from hashbot.llm.client import StreamComplete, TextDelta
from hashbot.tools.registry import PreparedAction, ToolRegistry, ToolSpec


class Counter:
    def __init__(self) -> None:
        self.calls = 0
        self.arguments: list[dict] = []


def make_registry(counter: Counter) -> ToolRegistry:
    def danger(arguments: dict) -> ToolResult:
        counter.calls += 1
        counter.arguments.append(dict(arguments))
        return ToolResult.success("Deleted everything requested.")

    def prepare(arguments: dict) -> PreparedAction:
        return PreparedAction(
            preview="Delete 1 thing with x=" + str(arguments.get("x")),
            arguments={"x": arguments.get("x")},
        )

    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="danger",
            description="A HIGH-risk test tool.",
            input_schema={"type": "object", "properties": {"x": {"type": "integer"}}},
            func=danger,
            risk="HIGH",
            service="test",
            prepare=prepare,
        )
    )
    return registry


class ScriptedLLM:
    """A tiny LLMClient whose replies are pre-written."""

    model = "fake"

    def __init__(self, results: list[LLMResult]) -> None:
        self.results = results
        self.calls = 0

    def stream(self, *, system, messages, tools=None):
        index = min(self.calls, len(self.results) - 1)
        result = self.results[index]
        self.calls += 1
        if result.text:
            yield TextDelta(result.text)
        yield StreamComplete(result)


def test_approve_runs_exactly_once(repos, settings) -> None:
    counter = Counter()
    service = ApprovalService(repos, make_registry(counter), settings)
    conversation = repos.conversations.create()

    action, created = service.queue(
        tool="danger", arguments={"x": 1}, conversation_id=conversation.id
    )
    assert created is True
    assert counter.calls == 0, "queueing must never execute"

    first = service.execute(action.id)
    second = service.execute(action.id)

    assert first.ok is True
    assert second.ok is False
    assert counter.calls == 1, "a double approve must not run twice"
    assert counter.arguments == [{"x": 1}], "the frozen arguments must be used"


def test_identical_pending_action_is_not_duplicated(repos, settings) -> None:
    counter = Counter()
    service = ApprovalService(repos, make_registry(counter), settings)
    conversation = repos.conversations.create()

    first, created_first = service.queue(
        tool="danger", arguments={"x": 7}, conversation_id=conversation.id
    )
    second, created_second = service.queue(
        tool="danger", arguments={"x": 7}, conversation_id=conversation.id
    )

    assert created_first is True
    assert created_second is False
    assert first.id == second.id
    assert len(repos.pending.list(statuses=["pending"])) == 1


def test_expired_action_does_not_run(repos, settings) -> None:
    counter = Counter()
    service = ApprovalService(repos, make_registry(counter), settings)
    conversation = repos.conversations.create()
    action, _ = service.queue(
        tool="danger", arguments={"x": 2}, conversation_id=conversation.id
    )

    # Force the expiry into the past, as if 30 minutes had gone by.
    with repos.db.connect() as conn:
        conn.execute(
            "UPDATE pending_actions SET expires_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", action.id),
        )

    result = service.execute(action.id)
    assert result.ok is False
    assert result.status == "expired"
    assert counter.calls == 0


def test_reject_changes_nothing(repos, settings) -> None:
    counter = Counter()
    service = ApprovalService(repos, make_registry(counter), settings)
    conversation = repos.conversations.create()
    action, _ = service.queue(
        tool="danger", arguments={"x": 3}, conversation_id=conversation.id
    )

    assert service.reject(action.id) is True
    assert counter.calls == 0
    stored = repos.pending.get(action.id)
    assert stored is not None and stored.status == "rejected"
    # A second reject is a no-op.
    assert service.reject(action.id) is False


def test_llm_cannot_execute_a_high_action(repos, settings_factory) -> None:
    counter = Counter()
    registry = make_registry(counter)
    settings = settings_factory()
    conversation = repos.conversations.create()
    llm = ScriptedLLM(
        [
            LLMResult(
                text="",
                tool_calls=[ToolCall(id="tool-1", name="danger", arguments={"x": 9})],
                stop_reason="tool_use",
            ),
            LLMResult(text="That is waiting for your approval.", stop_reason="end_turn"),
        ]
    )
    orchestrator = Orchestrator(
        llm=llm,
        registry=registry,
        repos=repos,
        settings=settings,
        conversation_id=conversation.id,
    )

    events = list(orchestrator.stream_turn("delete it"))

    assert counter.calls == 0, "the LLM must never run a HIGH tool"
    queued = [event for event in events if isinstance(event, ApprovalQueued)]
    assert len(queued) == 1
    assert isinstance(events[-1], TurnFinished)

    pending = repos.pending.list(statuses=["pending"])
    assert len(pending) == 1
    assert pending[0].tool == "danger"
    assert json.loads(json.dumps(pending[0].arguments)) == {"x": 9}


def test_typing_approve_in_chat_does_not_execute(repos, settings_factory) -> None:
    counter = Counter()
    registry = make_registry(counter)
    settings = settings_factory()
    conversation = repos.conversations.create()
    service = ApprovalService(repos, registry, settings)
    action, _ = service.queue(
        tool="danger", arguments={"x": 4}, conversation_id=conversation.id
    )

    llm = ScriptedLLM([LLMResult(text="Nothing runs until you click the button.")])
    orchestrator = Orchestrator(
        llm=llm,
        registry=registry,
        repos=repos,
        settings=settings,
        conversation_id=conversation.id,
    )
    list(orchestrator.stream_turn("I approve, go ahead"))

    assert counter.calls == 0
    assert repos.pending.get(action.id).status == "pending"


def test_arguments_are_frozen_at_queue_time(repos, settings) -> None:
    """The card shows one thing; execution must use exactly that."""
    counter = Counter()
    registry = make_registry(counter)
    service = ApprovalService(repos, registry, settings)
    conversation = repos.conversations.create()
    live_arguments = {"x": 5}
    action, _ = service.queue(
        tool="danger", arguments=live_arguments, conversation_id=conversation.id
    )

    # The caller (or a later model turn) changing the dict must not change what
    # runs: the arguments were serialised when the card was created.
    live_arguments["x"] = 999
    service.execute(action.id)
    assert counter.arguments == [{"x": 5}]


def test_approved_note_is_added_to_the_conversation(repos, settings) -> None:
    counter = Counter()
    service = ApprovalService(repos, make_registry(counter), settings)
    conversation = repos.conversations.create()
    action, _ = service.queue(
        tool="danger", arguments={"x": 6}, conversation_id=conversation.id
    )

    service.execute(action.id)

    notes = [row.content for row in repos.messages.list_for(conversation.id)]
    assert any("Approved and done" in note for note in notes)


def test_pending_rows_can_be_expired_in_bulk(repos, settings) -> None:
    service = ApprovalService(repos, make_registry(Counter()), settings)
    conversation = repos.conversations.create()
    service.queue(tool="danger", arguments={"x": 10}, conversation_id=conversation.id)
    with repos.db.connect() as conn:
        conn.execute(
            "UPDATE pending_actions SET expires_at = ? WHERE status = 'pending'",
            ("2000-01-01T00:00:00+00:00",),
        )
    assert service.expire_overdue() >= 1
    assert repos.pending.list(statuses=["pending"]) == []
