# Running the worker automatically

`START_HASHBOT.bat`, `run.bat`, `start.bat` and `start.sh` already start the
background worker together with the web app, and stop both when you press
Ctrl+C. You only need this page if you want the worker to survive closing the
launcher window or to start at login (for example on a small always-on
machine).

The worker must keep running for reminders, the daily briefing and automatic
email-reply checks (which use each account's own AI key). Pick one of the
options below.

## Windows Task Scheduler

1. Open **Task Scheduler -> Create Basic Task**.
2. Trigger: **When I log on**.
3. Action: **Start a program**.
4. Program: `E:\HASHBOT\.venv\Scripts\python.exe`
5. Arguments: `-m hashbot.worker`
6. Start in: `E:\HASHBOT`
7. Finish, then open the task's properties and tick **Run whether user is logged
   on or not** if you want it to survive sign-out (it will run hidden).

## macOS launchd

Create `~/Library/LaunchAgents/com.hashbot.worker.plist` with your paths, then:

```bash
launchctl load ~/Library/LaunchAgents/com.hashbot.worker.plist
```

Use `ProgramArguments` with `/path/to/HASHBOT/.venv/bin/python` and
`-m hashbot.worker`, and set `WorkingDirectory` to the project folder.

## Linux systemd (user service)

`~/.config/systemd/user/hashbot-worker.service`:

```ini
[Unit]
Description=HASHBOT worker

[Service]
WorkingDirectory=/path/to/HASHBOT
ExecStart=/path/to/HASHBOT/.venv/bin/python -m hashbot.worker
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now hashbot-worker
```

Cron works too, but a long-running process is cleaner. Restarting the worker is
safe: job IDs are stable and `replace_existing=True` prevents duplicates, and
reminders use a guarded "delivered" update so each fires once.

> Do not run two copies of the worker against the same database at the same
> time. If you set up an always-on service, start the web app with
> `start.bat --no-worker` (or `./start.sh --no-worker`) so the launcher does not
> start a second worker.
