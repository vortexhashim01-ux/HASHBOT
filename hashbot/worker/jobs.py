"""Scheduler worker jobs.

Unattended jobs may only use READ tools. The one write they are allowed is
sending the daily briefing or a reminder email to the user's OWN address, and
that is hard-coded here rather than offered to the LLM.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from hashbot.config.settings import Settings
from hashbot.core.timeutil import human_dt, parse_hhmm, utc_iso
from hashbot.db.repositories import Repositories
from hashbot.tools.errors import ReconnectRequiredError


def heartbeat(repos: Repositories, *, status: str = "running", detail: str = "") -> None:
    try:
        repos.heartbeat.beat(status, detail)
    except Exception:  # noqa: BLE001 - never crash the worker over a heartbeat
        pass


def own_email_address(settings: Settings) -> str | None:
    """The only address an unattended job may ever write to."""
    try:
        from hashbot.google.auth import GoogleAuth
        from hashbot.google.gmail_api import GmailClient

        auth = GoogleAuth(
            credentials_file=settings.credentials_path,
            token_file=settings.token_path,
            enable_gmail_read=settings.gmail_read_enabled,
        )
        client = GmailClient(auth.load_credentials())
        return client.profile_email()
    except Exception:  # noqa: BLE001 - fall back to Settings
        return settings.my_email_address or None


def build_briefing_text(settings: Settings, repos: Repositories) -> str:
    tz = settings.tz
    today = datetime.now(tz).date()
    lines: list[str] = [f"HASHBOT daily briefing - {today.strftime('%A, %d %B %Y')}", ""]

    events_text = "Calendar is not set up."
    if settings.calendar_configured:
        try:
            from hashbot.google.auth import GoogleAuth
            from hashbot.google.calendar_api import CalendarClient, describe_events

            auth = GoogleAuth(
                credentials_file=settings.credentials_path,
                token_file=settings.token_path,
                enable_gmail_read=settings.gmail_read_enabled,
            )
            calendar = CalendarClient(
                auth.load_credentials(),
                calendar_id=settings.google_calendar_id,
                timezone_name=str(tz),
            )
            start = datetime.combine(today, time(0, 0), tzinfo=tz)
            events = calendar.list_events(start, start + timedelta(days=1))
            events_text = describe_events(events, tz) if events else "No events today."
        except ReconnectRequiredError:
            raise
        except Exception as exc:  # noqa: BLE001
            events_text = f"Could not read the calendar: {getattr(exc, 'message', exc)}"

    tasks_text = "Tasks are not set up."
    if settings.sheets_configured:
        try:
            from hashbot.google.auth import GoogleAuth
            from hashbot.google.sheets import SheetsClient
            from hashbot.tools.common import is_done

            auth = GoogleAuth(
                credentials_file=settings.credentials_path,
                token_file=settings.token_path,
                enable_gmail_read=settings.gmail_read_enabled,
            )
            sheets = SheetsClient(
                auth.load_credentials(),
                sheet_id=settings.google_sheet_id,
                tab=settings.google_sheet_tab,
            )
            rows = [row for row in sheets.read_tasks() if not is_done(row.get("status", ""))]
            due = [row for row in rows if row.get("due") and row["due"] <= today.isoformat()]
            if due:
                tasks_text = "\n".join(
                    f"- {row.get('task', '')} (due {row['due']}, {row.get('priority') or 'medium'})"
                    for row in due[:20]
                )
            else:
                tasks_text = "Nothing due or overdue."
        except ReconnectRequiredError:
            raise
        except Exception as exc:  # noqa: BLE001
            tasks_text = f"Could not read the task sheet: {getattr(exc, 'message', exc)}"

    lines += ["TODAY'S EVENTS", events_text, "", "DUE OR OVERDUE TASKS", tasks_text]
    return "\n".join(lines)


def _send_to_self(settings: Settings, subject: str, body: str) -> bool:
    from hashbot.google.auth import GoogleAuth
    from hashbot.google.gmail_api import GmailClient

    address = own_email_address(settings)
    if not address:
        return False
    auth = GoogleAuth(
        credentials_file=settings.credentials_path,
        token_file=settings.token_path,
        enable_gmail_read=settings.gmail_read_enabled,
    )
    client = GmailClient(auth.load_credentials())
    client.send_email(to=[address], cc=[], subject=subject, body=body)
    return True


def send_daily_briefing(settings: Settings, repos: Repositories) -> str:
    """Generate and deliver the briefing at most once per day."""
    today = datetime.now(settings.tz).date().isoformat()
    if repos.reminders.exists_on("daily_briefing", today):
        return "already sent today"

    text = build_briefing_text(settings, repos)
    delivered = False
    if settings.gmail_configured:
        try:
            delivered = _send_to_self(
                settings,
                f"HASHBOT daily briefing - {today}",
                text,
            )
        except ReconnectRequiredError:
            raise
        except Exception as exc:  # noqa: BLE001
            repos.reminders.add(
                f"Daily briefing (email failed: {getattr(exc, 'message', exc)})\n\n{text}",
                utc_iso(),
                kind="daily_briefing",
            )
            return "email failed; shown in the app"

    reminder = repos.reminders.add(text, utc_iso(), kind="daily_briefing")
    if delivered:
        repos.reminders.mark_delivered(reminder.id)
        return "sent by email"
    return "shown in the app (Gmail not configured)"


def deliver_due_reminders(settings: Settings, repos: Repositories) -> int:
    """Deliver every reminder whose time has passed. Guarded so each fires once."""
    delivered = 0
    for reminder in repos.reminders.due(utc_iso(), kind="reminder"):
        if not repos.reminders.mark_delivered(reminder.id):
            continue  # another process won the race
        delivered += 1
        if settings.gmail_configured:
            try:
                _send_to_self(
                    settings,
                    f"HASHBOT reminder: {reminder.text[:60]}",
                    f"Reminder: {reminder.text}\n\nSet for {human_dt(reminder.remind_at, settings.tz)}.",
                )
            except ReconnectRequiredError:
                raise
            except Exception:  # noqa: BLE001 - the in-app list is the fallback
                pass
    return delivered


def run_tick(settings: Settings, repos: Repositories) -> None:
    """One pass of the frequent job: reminders + heartbeat."""
    try:
        deliver_due_reminders(settings, repos)
        heartbeat(repos, status="running", detail="ok")
    except ReconnectRequiredError as exc:
        heartbeat(repos, status="google_reconnect_required", detail=exc.message)
    except Exception as exc:  # noqa: BLE001
        heartbeat(repos, status="error", detail=str(exc)[:300])


def run_briefing(settings: Settings, repos: Repositories) -> None:
    try:
        result = send_daily_briefing(settings, repos)
        heartbeat(repos, status="running", detail=f"briefing: {result}")
    except ReconnectRequiredError as exc:
        heartbeat(repos, status="google_reconnect_required", detail=exc.message)
    except Exception as exc:  # noqa: BLE001
        heartbeat(repos, status="error", detail=f"briefing failed: {str(exc)[:250]}")


def check_replies(settings: Settings, repos: Repositories) -> str:
    """One inbox poll: read replies to HASHBOT emails, answer safe ones, hold risky ones."""
    from hashbot.app_context import AppContext
    from hashbot.core.auto_reply import process_replies

    if not settings.auto_reply_enabled:
        return "auto-reply is off"

    ctx = AppContext(settings)
    if not ctx.has_llm_key():
        return "no API key, so replies cannot be read"
    if not ctx.gmail_read_available:
        return (
            "The inbox-reading permission has not been granted yet. Click 'Reconnect Google' "
            "on the Environment & APIs page, then try again."
        )
    gmail = ctx.gmail()
    if gmail is None:
        return ctx.google_error or "Gmail is not available"
    result = process_replies(
        settings,
        repos,
        gmail=gmail,
        llm=ctx.llm(),
        registry=ctx.build_registry(),
    )
    return result.detail or result.summary()


def run_reply_check(settings: Settings, repos: Repositories) -> None:
    try:
        detail = check_replies(settings, repos)
        heartbeat(repos, status="running", detail=f"replies: {detail}")
    except ReconnectRequiredError as exc:
        heartbeat(repos, status="google_reconnect_required", detail=exc.message)
    except Exception as exc:  # noqa: BLE001
        heartbeat(repos, status="error", detail=f"reply check failed: {str(exc)[:250]}")


def briefing_time(settings: Settings) -> time:
    return parse_hhmm(settings.daily_briefing_time, field="DAILY_BRIEFING_TIME")
