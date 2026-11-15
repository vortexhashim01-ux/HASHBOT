"""Worker safety: unattended jobs may only write to the user's own address."""

from __future__ import annotations

import inspect

import hashbot.worker.jobs as jobs


def test_worker_never_runs_a_tool_itself() -> None:
    # The worker is deliberately not an agent: it cannot *execute* tools. Its one
    # write path is sending to the owner; auto-replies go through the same
    # approval-policy code as the chat and still only queue HIGH-risk cards.
    assert not hasattr(jobs, "ToolRegistry")
    source = inspect.getsource(jobs)
    assert ".run(" not in source
    assert "registry.run" not in source


def test_send_to_self_has_no_recipient_parameter() -> None:
    parameters = inspect.signature(jobs._send_to_self).parameters
    assert "to" not in parameters
    assert list(parameters)[:3] == ["settings", "subject", "body"]


def test_own_address_falls_back_to_settings(monkeypatch, settings_factory) -> None:
    settings = settings_factory(my_email_address="me@example.com")
    assert jobs.own_email_address(settings) == "me@example.com"


def test_own_address_is_none_when_google_is_unavailable(settings_factory) -> None:
    settings = settings_factory(my_email_address="", google_credentials_file="nope.json")
    assert jobs.own_email_address(settings) is None


def test_send_to_self_only_uses_the_owner_address(monkeypatch, settings_factory) -> None:
    sent: dict[str, object] = {}

    class FakeGmail:
        def __init__(self, credentials=None) -> None:
            self.credentials = credentials

        def send_email(self, *, to, cc, subject, body) -> str:
            sent["to"] = to
            sent["cc"] = cc
            sent["subject"] = subject
            sent["body"] = body
            return "message-1"

    monkeypatch.setattr("hashbot.google.gmail_api.GmailClient", FakeGmail)
    monkeypatch.setattr(
        "hashbot.google.auth.GoogleAuth.load_credentials", lambda self: object()
    )
    monkeypatch.setattr(jobs, "own_email_address", lambda settings: "owner@example.com")

    settings = settings_factory()
    assert jobs._send_to_self(settings, "Subject", "Body") is True
    assert sent["to"] == ["owner@example.com"]
    assert sent["cc"] == []


def test_reminders_are_delivered_exactly_once(repos, settings_factory) -> None:
    settings = settings_factory()
    repos.reminders.add("stretch", "2000-01-01T00:00:00+00:00")

    assert jobs.deliver_due_reminders(settings, repos) == 1
    assert jobs.deliver_due_reminders(settings, repos) == 0

    delivered = repos.reminders.list(include_delivered=True)
    assert delivered[0].delivered_at is not None


def test_briefing_degrades_gracefully_without_google(repos, settings_factory) -> None:
    settings = settings_factory()
    text = jobs.build_briefing_text(settings, repos)
    assert "HASHBOT daily briefing" in text
    assert "Calendar is not set up." in text
    assert "Tasks are not set up." in text


def test_run_tick_writes_a_heartbeat(repos, settings_factory) -> None:
    settings = settings_factory()
    jobs.run_tick(settings, repos)
    heartbeat = repos.heartbeat.get()
    assert heartbeat is not None
    assert heartbeat["status"] == "running"
