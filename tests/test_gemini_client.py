"""Gemini translation layer, tested without a network call.

The important invariants: history in the app's neutral shape becomes valid
Gemini ``Content`` objects, every tool result is matched to its call by name,
and every finish reason maps to something the orchestrator understands.
"""

from __future__ import annotations

from types import SimpleNamespace

from hashbot.llm.gemini_client import (
    _stop_reason,
    _to_tool_call,
    _translate_api_error,
    to_contents,
    to_tools,
)

TOOLS = [
    {
        "name": "list_tasks",
        "description": "List tasks.",
        "input_schema": {
            "type": "object",
            "properties": {"status": {"type": "string"}},
            "required": ["status"],
        },
    }
]


def test_tool_schema_is_passed_through_as_json_schema() -> None:
    tools = to_tools(TOOLS)
    assert len(tools) == 1
    declaration = tools[0].function_declarations[0]
    assert declaration.name == "list_tasks"
    assert declaration.parameters_json_schema == TOOLS[0]["input_schema"]


def test_plain_text_history_keeps_roles() -> None:
    contents = to_contents(
        [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi there"},
        ]
    )
    assert [c.role for c in contents] == ["user", "model"]
    assert contents[0].parts[0].text == "hello"
    assert contents[1].parts[0].text == "hi there"


def test_tool_use_becomes_a_function_call() -> None:
    contents = to_contents(
        [
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "checking"},
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "list_tasks",
                        "input": {"status": "open"},
                    },
                ],
            }
        ]
    )
    parts = contents[0].parts
    assert contents[0].role == "model"
    assert parts[0].text == "checking"
    assert parts[1].function_call.name == "list_tasks"
    assert parts[1].function_call.id == "t1"
    assert parts[1].function_call.args == {"status": "open"}


def test_tool_result_is_matched_to_its_call_by_id() -> None:
    contents = to_contents(
        [
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "list_tasks",
                        "input": {},
                    }
                ],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": "2 open tasks",
                        "is_error": False,
                    }
                ],
            },
        ]
    )
    assert [c.role for c in contents] == ["model", "user"]
    response = contents[1].parts[0].function_response
    assert response.name == "list_tasks"
    assert response.id == "t1"
    assert response.response == {"result": "2 open tasks"}


def test_failed_tool_result_is_marked_as_an_error() -> None:
    contents = to_contents(
        [
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "t1", "name": "list_tasks", "input": {}}
                ],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": "boom",
                        "is_error": True,
                    }
                ],
            },
        ]
    )
    assert contents[1].parts[0].function_response.response == {"error": "boom"}


def test_orphaned_tool_result_is_dropped() -> None:
    """A result with no matching call would make Gemini reject the request."""
    contents = to_contents(
        [
            {"role": "user", "content": "hi"},
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "ghost", "content": "x"}
                ],
            },
        ]
    )
    assert len(contents) == 1
    assert contents[0].parts[0].text == "hi"


def test_consecutive_same_role_turns_are_joined() -> None:
    contents = to_contents(
        [
            {"role": "user", "content": "one"},
            {"role": "user", "content": "two"},
            {"role": "assistant", "content": "answer"},
        ]
    )
    assert [c.role for c in contents] == ["user", "model"]
    assert [part.text for part in contents[0].parts] == ["one", "two"]


def test_empty_messages_are_skipped() -> None:
    assert to_contents([{"role": "assistant", "content": ""}]) == []


def test_tool_call_without_an_id_gets_a_synthetic_one() -> None:
    call = _to_tool_call(SimpleNamespace(id=None, name="list_tasks", args={"a": 1}))
    assert call.id.startswith("call_")
    assert call.name == "list_tasks"
    assert call.arguments == {"a": 1}


def test_tool_call_keeps_a_supplied_id() -> None:
    call = _to_tool_call(SimpleNamespace(id="abc", name="list_tasks", args={}))
    assert call.id == "abc"


def test_thought_signature_is_stored_and_replayed() -> None:
    """Gemini 3 rejects a function call echoed without its signature."""
    import base64

    signature = b"\x00\x01signed-bytes"
    call = _to_tool_call(
        SimpleNamespace(id="t1", name="list_tasks", args={}), signature
    )
    assert call.thought_signature == base64.b64encode(signature).decode("ascii")

    contents = to_contents(
        [
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "list_tasks",
                        "input": {},
                        "thought_signature": call.thought_signature,
                    }
                ],
            }
        ]
    )
    assert contents[0].parts[0].thought_signature == signature


def test_unreadable_signature_is_dropped_not_fatal() -> None:
    contents = to_contents(
        [
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "list_tasks",
                        "input": {},
                        "thought_signature": "%%not-base64%%",
                    }
                ],
            }
        ]
    )
    assert contents[0].parts[0].thought_signature is None


def test_anthropic_history_drops_gemini_signatures() -> None:
    from hashbot.llm.anthropic_client import _for_anthropic

    cleaned = _for_anthropic(
        [
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "t1", "name": "x", "input": {}, "thought_signature": "abc"}
                ],
            }
        ]
    )
    assert "thought_signature" not in cleaned[0]["content"][0]


def test_stop_reason_mapping() -> None:
    assert _stop_reason("STOP", [], None) == "end_turn"
    assert _stop_reason("STOP", [_to_tool_call(SimpleNamespace(id="1", name="x", args={}))], None) == "tool_use"
    assert _stop_reason("MAX_TOKENS", [], None) == "max_tokens"
    assert _stop_reason("SAFETY", [], None) == "refusal"
    assert _stop_reason("PROHIBITED_CONTENT", [], None) == "refusal"
    assert _stop_reason(None, [], "SAFETY") == "refusal"
    assert _stop_reason(None, [], None) == "end_turn"


def test_api_errors_become_friendly_messages() -> None:
    assert "rejected your API key" in _translate_api_error(
        SimpleNamespace(status=403, message="forbidden"), "gemini-3.8-flash"
    ).message
    assert "free tier" in _translate_api_error(
        SimpleNamespace(status=429, message="quota"), "gemini-3.8-flash"
    ).message
    assert "not found" in _translate_api_error(
        SimpleNamespace(status=404, message="missing"), "gemini-9"
    ).message
    assert "malformed" in _translate_api_error(
        SimpleNamespace(status=400, message="bad"), "gemini-3.8-flash"
    ).message


def test_api_error_uses_the_numeric_code_not_the_string_status() -> None:
    """Regression: the SDK's ``status`` is text ("DEADLINE_EXCEEDED")."""
    error = SimpleNamespace(code=504, status="DEADLINE_EXCEEDED", message="deadline")
    translated = _translate_api_error(error, "gemini-3.8-flash")
    assert translated.retryable is True
    assert "busy or slow" in translated.message

    unavailable = SimpleNamespace(code=503, status="UNAVAILABLE", message="demand")
    assert _translate_api_error(unavailable, "gemini-3.8-flash").retryable is True


def test_health_check_survives_a_server_error(monkeypatch) -> None:
    """The doctor must print a friendly line, never a traceback, on 5xx."""
    from google import genai

    from hashbot.core.health import _check_gemini

    class Deadline(Exception):
        code = 504
        status = "DEADLINE_EXCEEDED"

    class _Models:
        def generate_content(self, **kwargs):
            raise Deadline()

    class _Client:
        def __init__(self, **kwargs) -> None:
            self.models = _Models()

    monkeypatch.setattr(genai, "Client", _Client)
    settings = SimpleNamespace(
        gemini_api_key="k", gemini_model="gemini-3.8-flash", llm_provider="gemini"
    )
    check = _check_gemini(settings)
    assert check.ok is False
    assert "busy" in check.message


# ------------------------------------------------------------------- streaming
def _chunk(text: str | None = None, call=None, finish: str | None = None):
    parts = []
    if text is not None:
        parts.append(SimpleNamespace(text=text, function_call=None))
    if call is not None:
        parts.append(SimpleNamespace(text=None, function_call=call))
    return SimpleNamespace(
        candidates=[
            SimpleNamespace(
                content=SimpleNamespace(parts=parts),
                finish_reason=SimpleNamespace(name=finish) if finish else None,
            )
        ],
        usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=7),
        prompt_feedback=None,
    )


class _FakeModels:
    def __init__(self, chunks):
        self.chunks = chunks
        self.kwargs = None

    def generate_content_stream(self, **kwargs):
        self.kwargs = kwargs
        return iter(self.chunks)


def test_stream_emits_text_then_one_complete_result(monkeypatch) -> None:
    from hashbot.llm.client import StreamComplete, TextDelta
    from hashbot.llm.gemini_client import GeminiLLMClient

    client = GeminiLLMClient(
        api_key="test-key", model="gemini-3.8-flash", max_output_tokens=128
    )
    call = SimpleNamespace(id="c1", name="list_tasks", args={"status": "open"})
    models = _FakeModels(
        [
            _chunk(text="Hel"),
            _chunk(text="lo"),
            _chunk(call=call, finish="STOP"),
        ]
    )
    client._client = SimpleNamespace(models=models)

    events = list(
        client.stream(
            system="be helpful",
            messages=[{"role": "user", "content": "hi"}],
            tools=TOOLS,
        )
    )

    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Hel", "lo"]
    assert isinstance(events[-1], StreamComplete)
    result = events[-1].result
    assert result.text == "Hello"
    assert result.stop_reason == "tool_use"
    assert result.tool_calls[0].name == "list_tasks"
    assert result.tool_calls[0].arguments == {"status": "open"}
    assert result.input_tokens == 12
    assert result.output_tokens == 7

    # The SDK must never auto-run a tool: the approval gate lives in our code.
    config = models.kwargs["config"]
    assert config.automatic_function_calling.disable is True
    assert config.system_instruction == "be helpful"


def test_stream_without_tools_completes_normally() -> None:
    from hashbot.llm.client import StreamComplete
    from hashbot.llm.gemini_client import GeminiLLMClient

    client = GeminiLLMClient(
        api_key="test-key", model="gemini-3.8-flash", max_output_tokens=128
    )
    models = _FakeModels([_chunk(text="done", finish="STOP")])
    client._client = SimpleNamespace(models=models)

    events = list(
        client.stream(system="s", messages=[{"role": "user", "content": "hi"}])
    )
    result = events[-1].result
    assert isinstance(events[-1], StreamComplete)
    assert result.stop_reason == "end_turn"
    assert models.kwargs["config"].tools is None
