"""Auto-reply safety: routine replies go out, risky ones always wait for a human.

Every test here is hermetic: a fake Gmail, a fake model, a temporary database.
Nothing is sent anywhere.
"""

from __future__ import annotations

import json

import pytest

from hashbot.core.auto_reply import (
    PollResult,
    evaluate,
    parse_draft,
    process_replies,
)
from hashbot.llm.client import TextDelta
from hashbot.tools.gmail import build_gmail_tools
from hashbot.tools.registry import ToolRegistry


class FakeGmail:
    def __init__(self, *, own: str = "me@example.com", incoming: list[dict] | None = None):
        self.own = own
        self.incoming = incoming or []
        self.sent: list[dict] = []

    def search(self, query: str, *, max_results: int = 10) -> list[dict[str, str]]:
        return [
            {
                "id": item["id"],
                "thread_id": item["thread_id"],
                "subject": item.get("subject", ""),
                "from": item.get("from", ""),
                "date": item.get("date", ""),
                "snippet": "",
            }
            for item in self.incoming
        ]

    def read_message(self, message_id: str) -> dict[str, str]:
        for item in self.incoming:
            if item["id"] == message_id:
                return {
                    "id": item["id"],
                    "thread_id": item["thread_id"],
                    "message_id_header": item.get("message_id_header", "<in-1@mail>"),
                    "references": item.get("references", "<out-1@mail>"),
                    "subject": item.get("subject", ""),
                    "from": item.get("from", ""),
                    "to": self.own,
                    "date": item.get("date", ""),
                    "body": item.get("body", ""),
                }
        raise AssertionError(f"unknown message {message_id}")

    def send_reply(self, **kwargs) -> str:
        self.sent.append(kwargs)
        return "reply-1"

    def profile_email(self) -> str:
        return self.own


class FakeLLM:
    def __init__(self, payload: dict | str):
        self.payload = payload
        self.calls = 0

    def stream(self, *, system: str, messages: list[dict], tools=None):
        self.calls += 1
        text = self.payload if isinstance(self.payload, str) else json.dumps(self.payload)
        yield TextDelta(text)


def draft_payload(**overrides) -> dict:
    payload = {
        "tone": "positive",
        "category": "routine",
        "auto_ok": True,
        "reason": "A simple thank-you needs no decision.",
        "subject": "Re: Congratulations",
        "body": "Thanks so much, Ravi - really glad you liked it. Best,",
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def settings(settings_factory, tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text("{}", encoding="utf-8")
    token = tmp_path / "token.json"
    token.write_text("{}", encoding="utf-8")
    return settings_factory(
        enable_gmail_read=True,
        google_credentials_file=str(credentials),
        google_token_file=str(token),
        my_email_address="me@example.com",
        auto_reply_mode="auto",
        auto_reply_daily_cap=5,
    )


@pytest.fixture
def gmail():
    return FakeGmail(
        incoming=[
            {
                "id": "in-1",
                "thread_id": "t1",
                "from": "Ravi <ravi@example.com>",
                "subject": "Re: Congratulations",
                "body": "Thanks! I am really happy about it.",
            }
        ]
    )


def seed_thread(repos, *, sender: str = "ravi@example.com", known: bool = True) -> None:
    repos.sent_emails.remember(
        message_id="out-1",
        thread_id="t1",
        to_addr=sender,
        subject="Congratulations",
        body="Hi Ravi,\n\nCongratulations on the new job.\n\nBest,",
    )
    if known:
        repos.recipients.remember(sender)


def run(settings, repos, gmail, payload) -> tuple[PollResult, FakeLLM]:
    registry = ToolRegistry()
    registry.register_all(build_gmail_tools(gmail, repos, read_enabled=False))
    llm = FakeLLM(payload)
    result = process_replies(settings, repos, gmail=gmail, llm=llm, registry=registry)
    return result, llm


def test_routine_reply_is_answered_in_the_thread(settings, repos, gmail):
    seed_thread(repos)
    result, llm = run(settings, repos, gmail, draft_payload())

    assert result.auto_sent == 1
    assert llm.calls == 1
    assert len(gmail.sent) == 1
    assert gmail.sent[0]["to"] == ["ravi@example.com"]
    assert gmail.sent[0]["thread_id"] == "t1"
    assert gmail.sent[0]["in_reply_to"] == "<in-1@mail>"

    stored = repos.replies.recent(1)[0]
    assert stored.decision == "auto_sent"
    assert stored.tone == "positive"


def test_negative_reply_is_held_for_approval(settings, repos, gmail):
    seed_thread(repos)
    result, _ = run(
        settings,
        repos,
        gmail,
        draft_payload(tone="negative", reason="The customer is upset."),
    )

    assert result.auto_sent == 0
    assert result.held == 1
    assert gmail.sent == []

    stored = repos.replies.recent(1)[0]
    assert stored.decision == "held"
    assert "negative" in stored.reason

    cards = repos.pending.list(statuses=["pending"])
    assert len(cards) == 1
    assert cards[0].tool == "send_email"
    assert cards[0].arguments["thread_id"] == "t1"
    assert cards[0].arguments["body"] == draft_payload()["body"]


def test_money_reply_is_held_even_when_the_model_says_it_is_fine(settings, repos, gmail):
    seed_thread(repos)
    # auto_ok is deliberately true here: the code must override the model.
    result, _ = run(settings, repos, gmail, draft_payload(category="money", auto_ok=True))

    assert result.held == 1
    assert gmail.sent == []
    assert "money" in repos.replies.recent(1)[0].reason


def test_complaint_reply_is_held(settings, repos, gmail):
    seed_thread(repos)
    result, _ = run(settings, repos, gmail, draft_payload(category="complaint"))
    assert result.held == 1
    assert gmail.sent == []


def test_unknown_sender_is_held(settings, repos, gmail):
    seed_thread(repos, known=False)
    result, _ = run(settings, repos, gmail, draft_payload())
    assert result.held == 1
    assert gmail.sent == []
    assert "first time" in repos.replies.recent(1)[0].reason


def test_daily_cap_holds_everything_after_it(settings_factory, repos, gmail, tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text("{}", encoding="utf-8")
    token = tmp_path / "token.json"
    token.write_text("{}", encoding="utf-8")
    settings = settings_factory(
        enable_gmail_read=True,
        google_credentials_file=str(credentials),
        google_token_file=str(token),
        my_email_address="me@example.com",
        auto_reply_mode="auto",
        auto_reply_daily_cap=1,
    )
    seed_thread(repos)
    repos.replies.add(
        message_id="already-answered",
        thread_id="t0",
        from_addr="ravi@example.com",
        subject="Re: old",
        body="old",
        tone="positive",
        category="routine",
        decision="auto_sent",
        reason="earlier",
        reply_subject="Re: old",
        reply_body="old answer",
    )

    result, _ = run(settings, repos, gmail, draft_payload())
    assert result.auto_sent == 0
    assert result.held == 1
    assert "cap" in repos.replies.recent(1)[0].reason


def test_placeholder_answer_is_never_sent(settings, repos, gmail):
    seed_thread(repos)
    result, _ = run(settings, repos, gmail, draft_payload(body="message"))
    assert result.held == 1
    assert gmail.sent == []


def test_same_reply_is_never_processed_twice(settings, repos, gmail):
    seed_thread(repos)
    first, _ = run(settings, repos, gmail, draft_payload())
    second, llm2 = run(settings, repos, gmail, draft_payload())

    assert first.auto_sent == 1
    assert second.matched == 0
    assert llm2.calls == 0
    assert len(gmail.sent) == 1


def test_replies_to_unrelated_threads_are_ignored(settings, repos, gmail):
    seed_thread(repos)
    gmail.incoming[0]["thread_id"] = "someone-elses-thread"
    result, llm = run(settings, repos, gmail, draft_payload())

    assert result.matched == 0
    assert llm.calls == 0
    assert gmail.sent == []


def test_own_messages_are_ignored(settings, repos, gmail):
    seed_thread(repos)
    gmail.incoming[0]["from"] = "Me <me@example.com>"
    result, llm = run(settings, repos, gmail, draft_payload())

    assert result.matched == 0
    assert llm.calls == 0
    assert gmail.sent == []


def test_approve_mode_holds_every_reply(settings_factory, repos, gmail, tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text("{}", encoding="utf-8")
    token = tmp_path / "token.json"
    token.write_text("{}", encoding="utf-8")
    settings = settings_factory(
        enable_gmail_read=True,
        google_credentials_file=str(credentials),
        google_token_file=str(token),
        my_email_address="me@example.com",
        auto_reply_mode="approve",
    )
    seed_thread(repos)
    result, _ = run(settings, repos, gmail, draft_payload())
    assert result.held == 1
    assert gmail.sent == []


def test_auto_reply_is_off_without_inbox_reading(settings_factory, repos, gmail):
    settings = settings_factory(auto_reply_mode="auto")
    seed_thread(repos)
    result, llm = run(settings, repos, gmail, draft_payload())

    assert result.auto_sent == 0
    assert result.detail.startswith("Auto-reply is off")
    assert llm.calls == 0


def test_a_broken_model_answer_is_recorded_but_not_sent(settings, repos, gmail):
    seed_thread(repos)
    result, _ = run(settings, repos, gmail, "not json at all")
    assert result.failed == 1
    assert gmail.sent == []
    assert repos.replies.recent(1)[0].decision == "failed"


def test_a_failed_reply_can_be_tried_again(settings, repos, gmail):
    seed_thread(repos)
    run(settings, repos, gmail, "not json at all")
    failed = repos.replies.recent(1)[0]
    assert repos.replies.forget(failed.message_id) == 1

    result, _ = run(settings, repos, gmail, draft_payload())
    assert result.auto_sent == 1


def test_evaluate_refuses_short_and_repeated_answers(settings):
    from hashbot.core.auto_reply import ReplyDraft

    short = ReplyDraft(
        tone="positive",
        category="routine",
        auto_ok=True,
        reason="fine",
        subject="Re: hi",
        body="Thanks!",
    )
    allowed, reason = evaluate(
        short,
        incoming_body="Thanks!",
        sender="ravi@example.com",
        known_sender=True,
        auto_sent_today=0,
        settings=settings,
    )
    assert not allowed
    assert "short" in reason


def test_parse_draft_forces_a_reply_subject_and_ignores_bad_values():
    from hashbot.core.models import SentEmail

    original = SentEmail(
        message_id="out-1",
        thread_id="t1",
        to_addr="ravi@example.com",
        subject="Congratulations",
        body="Hi",
        sent_at="2026-11-15T10:00:00+00:00",
    )
    draft = parse_draft(
        json.dumps(
            {
                "tone": "angry",
                "category": "nonsense",
                "auto_ok": "yes",
                "reason": "",
                "subject": "",
                "body": "Thanks for the note.",
            }
        ),
        incoming={"subject": "Re: Congratulations"},
        original=original,
    )
    assert draft.tone == "unknown"
    assert draft.category == "unknown"
    assert draft.auto_ok is False
    assert draft.subject.startswith("Re: ")
