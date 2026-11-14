"""Email tools must send written content, not the user's instruction.

The bug this pins down: "send a message to Ravi" used to produce an email whose
whole body was the literal word "message". The prompt and the tool schema ask
the model to compose, and these tests cover the code-side backstop that refuses
placeholder text instead of sending it.
"""

from __future__ import annotations

import pytest

from hashbot.llm.prompts import build_system_prompt
from hashbot.tools.errors import ToolError
from hashbot.tools.gmail import build_gmail_tools


class FakeGmail:
    def __init__(self) -> None:
        self.drafts: list[dict[str, object]] = []

    def create_draft(self, *, to, cc, subject, body) -> str:
        self.drafts.append({"to": to, "cc": cc, "subject": subject, "body": body})
        return "draft-1"


@pytest.fixture
def gmail_tools(repos):
    gmail = FakeGmail()
    specs = {spec.name: spec for spec in build_gmail_tools(gmail, repos, read_enabled=False)}
    return specs, gmail


def _create(specs, **arguments):
    return specs["create_draft"].func(arguments)


@pytest.mark.parametrize(
    "body",
    [
        "message",
        "Email",
        "  message.  ",
        "send a message to Ravi",
        "write an email to Priya",
        "Draft a note for Sam",
    ],
)
def test_placeholder_bodies_are_refused(gmail_tools, body):
    specs, gmail = gmail_tools
    with pytest.raises(ToolError) as excinfo:
        _create(specs, to="ravi@example.com", subject="Quick note", body=body)
    # The error tells the model what to do next, so it can retry on the next turn.
    assert "write" in excinfo.value.message.lower()
    assert gmail.drafts == []


def test_placeholder_subjects_are_refused(gmail_tools):
    specs, gmail = gmail_tools
    body = "Hi Ravi,\n\nAre you free for a call tomorrow at 4pm?\n\nBest,\nShaik"
    with pytest.raises(ToolError) as excinfo:
        _create(specs, to="ravi@example.com", subject="Message", body=body)
    assert "subject" in excinfo.value.message.lower()
    assert gmail.drafts == []


def test_a_written_email_is_kept_verbatim(gmail_tools):
    specs, gmail = gmail_tools
    body = "Hi Ravi,\n\nCongratulations on the new job - well deserved.\n\nBest,\nShaik"
    result = _create(
        specs, to="ravi@example.com", subject="Congrats on the new job", body=body
    )
    assert result.ok
    assert gmail.drafts[0]["body"] == body
    assert gmail.drafts[0]["subject"] == "Congrats on the new job"


def test_send_email_prepare_refuses_placeholder_body(gmail_tools):
    specs, _ = gmail_tools
    with pytest.raises(ToolError):
        specs["send_email"].prepare(
            {"to": "ravi@example.com", "subject": "Quick note", "body": "message"}
        )


def test_send_email_prepare_freezes_real_content(gmail_tools):
    specs, _ = gmail_tools
    body = "Hi Ravi,\n\nI moved our call to 4pm tomorrow.\n\nBest,\nShaik"
    prepared = specs["send_email"].prepare(
        {"to": "ravi@example.com", "subject": "Call moved to 4pm", "body": body}
    )
    assert prepared.arguments["body"] == body
    assert body in prepared.preview


def test_system_prompt_tells_the_model_to_compose(settings):
    prompt = build_system_prompt(settings, tool_names=["create_draft", "send_email"])
    assert "WRITING EMAILS AND MESSAGES" in prompt
    assert "NEVER put the user's instruction into" in prompt
