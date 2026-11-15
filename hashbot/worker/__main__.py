"""``python -m hashbot.worker``

Runs the scheduler in its own process (never inside Streamlit, which re-runs
scripts and would duplicate jobs). APScheduler 3.x is used deliberately:
``apscheduler<4`` because 4.x is a pre-release with a different API.
"""

from __future__ import annotations

import sys

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from hashbot.config.settings import load_settings
from hashbot.db.repositories import Repositories
from hashbot.db.schema import init_db
from hashbot.worker import jobs


def main() -> int:
    settings = load_settings()
    db = init_db(settings.db_path)
    repos = Repositories(db)
    tz = settings.tz

    scheduler = BlockingScheduler(timezone=tz, daemon=False)

    def tick() -> None:
        jobs.run_tick(settings, repos)

    def briefing() -> None:
        jobs.run_briefing(settings, repos)

    def replies() -> None:
        jobs.run_reply_check(settings, repos)

    builtin = {"timezone": tz}
    scheduler.add_job(
        tick,
        trigger=IntervalTrigger(seconds=30, timezone=tz),
        id="hashbot_tick",
        name="Reminders and heartbeat",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
        **builtin,
    )

    if settings.daily_briefing_enabled:
        hour = jobs.briefing_time(settings)
        scheduler.add_job(
            briefing,
            trigger=CronTrigger(hour=hour.hour, minute=hour.minute, timezone=tz),
            id="hashbot_daily_briefing",
            name="Daily briefing",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
            **builtin,
        )

    if settings.auto_reply_enabled:
        scheduler.add_job(
            replies,
            trigger=IntervalTrigger(minutes=settings.auto_reply_interval_minutes, timezone=tz),
            id="hashbot_replies",
            name="Email replies",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=120,
            **builtin,
        )

    print("HASHBOT worker started.")
    print(f"  Timezone: {tz}")
    print(f"  Database: {settings.db_path}")
    print(f"  Briefing: {settings.daily_briefing_time if settings.daily_briefing_enabled else 'disabled'}")
    if settings.auto_reply_enabled:
        print(
            f"  Email replies: every {settings.auto_reply_interval_minutes} minute(s), "
            f"mode '{settings.auto_reply_mode}', cap {settings.auto_reply_daily_cap}/day"
        )
    else:
        print("  Email replies: disabled (needs Read Gmail + a reply mode)")
    print("  Reminders: checked every 30 seconds")
    print("Press Ctrl+C to stop.")

    jobs.heartbeat(repos, status="running", detail="worker started")
    # Run one tick immediately so reminders that came due while the worker was
    # stopped are delivered right away.
    jobs.run_tick(settings, repos)

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        jobs.heartbeat(repos, status="stopped", detail="worker stopped")
        print("\nHASHBOT worker stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
