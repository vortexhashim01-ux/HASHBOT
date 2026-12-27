<p align="center">
  <img src="assets/hashbot_logo_transparent.png" alt="HASHBOT" width="420">
</p>

# HASHBOT

**Clone → Setup → Run → Use.**

HASHBOT is a local-first personal AI assistant. You chat with it in your browser,
and it can also work with your real tools: tasks in a Google Sheet, your Google
Calendar, Gmail drafts and approved emails, reminders, a daily briefing and saved
notes. It runs on your own computer; nothing is sent anywhere except your chosen
AI provider (and Google, for the Google features you enable).

You do **not** need to know Flask, Streamlit internals, build tools or databases
to run it. One command starts everything:

| Windows | macOS / Linux |
|---|---|
| `start.bat` (or double-click it) | `./start.sh` |

```text
STEP 1  Download the project
STEP 2  Open the project folder
STEP 3  Configure environment (the first start asks you 3 short questions)
STEP 4  Run start.bat  /  ./start.sh
STEP 5  Open http://localhost:8501 in your browser
STEP 6  Press Ctrl+C (or run start.bat stop / ./stop.sh) to stop
```

**Contents**

1. [What is HASHBOT?](#1-what-is-hashbot)
2. [Features](#2-features)
3. [Technologies Used](#3-technologies-used)
4. [System Requirements](#4-system-requirements)
5. [Installation](#5-installation)
6. [Environment Configuration](#6-environment-configuration)
7. [How to Run HASHBOT](#7-how-to-run-hashbot)
8. [How to Access the Application](#8-how-to-access-the-application)
9. [Default Login / Admin Setup](#9-default-login--admin-setup)
10. [Common Errors and Solutions](#10-common-errors-and-solutions)
11. [Project Structure](#11-project-structure)
12. [How to Stop the Application](#12-how-to-stop-the-application)
13. [Future Improvements](#13-future-improvements)

**More documentation**

- [docs/GOOGLE_CLOUD_SETUP.md](docs/GOOGLE_CLOUD_SETUP.md) — optional Google Sheets / Calendar / Gmail setup, click by click
- [MULTIUSER_SETUP.md](MULTIUSER_SETUP.md) — accounts, roles, Google OAuth redirect URIs, security model
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — how it works, the approval gate, privacy, known limitations
- [docs/TESTING.md](docs/TESTING.md) — automated checks and the manual test checklist
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — full troubleshooting reference
- [docs/WORKER_AUTOSTART.md](docs/WORKER_AUTOSTART.md) — running the worker at login / always on
- [.env.example](.env.example) — every setting, with comments

---

## 1. What is HASHBOT?

HASHBOT is a personal assistant that lives on your computer. It chats like a
normal AI chatbot, but it can also **do things** with your permission:

* keep **tasks** in a Google Sheet,
* read and manage your **Google Calendar**,
* create **Gmail drafts** and send email **only after you click Approve**,
* reply to answers to emails it sent (routine ones automatically, risky ones held
  for approval),
* send **reminders** and a **daily briefing** from a background worker,
* remember **notes** you explicitly ask it to save.

One rule shapes the whole design: **the AI model can never run a risky action by
itself.** Sending email, deleting anything, changing calendar events, inviting
guests and bulk changes all stop at an approval card. You click; only then does
the code run the action with the exact details shown on the card.

HASHBOT is **local-first**: your chats, approvals, notes, accounts and audit log
live in a SQLite file (`hashbot.db`) on your machine, and secrets stay in your
private `.env` and Google files. It also supports multiple accounts: an
**ADMIN** (email + password, full dashboard) and **USER** accounts (Google
sign-in, Chat / Approvals / Replies / Settings only), each with its own data.

**Everything works with just one AI key** (Google Gemini, free tier available).
Google features are optional; without them, chat still works and the Google tools
are simply not offered.

---

## 2. Features

* **Chat** — streaming replies, markdown rendering, multiple conversations
  (new / rename / delete), long-chat memory with summaries, cost and daily-message
  guards.
* **Tasks** — add, list, update, complete, schedule and (with approval) delete
  tasks stored in one Google Sheet. Rows are tracked by short IDs, so sorting the
  sheet by hand is safe.
* **Calendar** — list events, find real free slots, create events, and
  update/delete events behind the approval gate. Events with guests need approval.
* **Email (Gmail)** — create drafts, and send only after you click **Approve** on a
  card showing To, Cc, Subject and the full body. First-time recipients are flagged;
  if a draft is edited in Gmail after the card appears, sending aborts safely.
* **Replies** — when inbox reading is turned on, HASHBOT checks answers to emails
  it sent. Routine/scheduling replies from known addresses can be answered
  automatically; money, complaints, legal, personal or negative replies, first-time
  senders and anything uncertain are held as approval cards. Everything it read
  and decided is visible on the **Replies** page.
* **Reminders & daily briefing** — handled by a background worker that the start
  script launches for you. It is not an agent and can only email your own address.
* **Saved notes** — facts you explicitly ask HASHBOT to remember.
* **Approval gate** — every high-risk tool call becomes a pending card with a
  preview and frozen arguments; double clicks cannot run it twice; cards expire
  after 30 minutes.
* **Multi-user accounts & roles** — ADMIN sees Chat, Tasks, Approvals, Activity
  Log, Environment & APIs, Settings, Replies and Users. USER sees Chat, Approvals,
  Replies and Settings. Data is isolated per account; Google tokens are encrypted
  in the database; admin login is rate-limited.
* **Visibility & control** — **Environment & APIs** shows every setting, its
  source and masked secrets plus connection tests; **Activity Log** records tool
  calls and security events; **Users** lets the admin disable accounts and revoke
  sessions; **Settings** lets each person set their own timezone, working hours
  and email preferences.
* **One-command startup** — `start.bat` / `start.sh` check Python, create the
  virtual environment and install dependencies **only when needed**, create and
  guide `.env` setup, start the web app **and** the worker together, wait until
  the app is ready, print the URL and stop both processes cleanly on Ctrl+C.
* **Clean stop** — `stop.bat` / `stop.sh` (or `start.bat stop`) stops a running
  instance even if its window is gone.
* **Privacy by default** — no analytics or telemetry; Gmail inbox reading is off
  by default; only the smallest Google scopes are requested.

---

## 3. Technologies Used

| Layer | Technology | What it does |
|---|---|---|
| Language | **Python 3.11+** (pinned deps tested on 3.13.14) | Runs the app, worker and launcher |
| User interface | **Streamlit 1.67.0** | Browser UI (chat, cards, pages, sign-in) |
| AI providers | **google-genai 3.3.0** (Gemini, default) · **anthropic 2.8.0** (optional Claude) | Streaming chat and tool calls |
| Google integrations | `google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2`, `gspread` | Sheets, Calendar, Gmail, Google sign-in |
| Database | **SQLite** (Python standard library, WAL mode) | Conversations, approvals, notes, accounts, audit log |
| Background worker | **APScheduler 3.11.3** (3.x line) | Reminders, daily briefing, reply checks in a separate process |
| Configuration | **pydantic-settings 2.16.3**, **python-dotenv 1.2.4** | Typed `.env` settings and validation |
| Security | **argon2-cffi 25.1.0**, **cryptography 50.0.2** (Fernet) | Admin password hashing and encrypted Google tokens |
| Time zones | **tzdata**, **tzlocal** | Reliable timezone handling on Windows and elsewhere |
| Launcher | `hashbot/launch.py` (standard library only at import) | Dependency check/install, setup wizard, process management |
| Development | **pytest 9.2.0**, **ruff 0.17.5** | Tests and linting |

All Python packages are pinned in [`requirements.txt`](requirements.txt). Exact
functionality details and security notes are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[MULTIUSER_SETUP.md](MULTIUSER_SETUP.md).

---

## 4. System Requirements

| Requirement | Notes |
|---|---|
| Operating system | Windows 10/11, macOS or Linux. Tested on Windows 11. |
| Python **3.11 or newer** | Tested on Python 3.13.14. On Windows, tick **“Add python.exe to PATH”** in the installer. |
| One AI provider key | **Gemini** (free tier available, recommended) **or** Anthropic (paid). Only one is required. |
| Internet connection | Needed for the first dependency download, AI requests, and Google features. |
| Disk space | Room for the `.venv` virtual environment (a few hundred MB) and the small local database. |
| Web browser | Any modern browser (Chrome, Edge, Firefox, Safari). |
| Optional: Google account | Needed only for Tasks, Calendar, Gmail, replies and Google sign-in. |
| Optional: Google Cloud project | Needed to create `credentials.json` (see [docs/GOOGLE_CLOUD_SETUP.md](docs/GOOGLE_CLOUD_SETUP.md)). |

You do **not** need Node.js, Docker, a separate database server or a second
terminal. Everything is installed into a local `.venv` folder on first start.

> **Note:** the very first start downloads and installs the Python packages, so it
> can take a few minutes on a slow connection. Later starts skip installation and
> begin in seconds.

---

## 5. Installation

> **You do not need to run `pip install` yourself.** The start script creates the
> environment and installs the pinned packages automatically on first run.

### STEP 1 — Download the project

Choose **one** of these:

**Option A — with Git (recommended if you have Git installed)**

```bash
git clone <repository-url> HASHBOT
```

Replace `<repository-url>` with the clone URL shown on the repository's GitHub
page (**Code → HTTPS → copy**). For example, if your page shows
`https://github.com/your-name/HASHBOT.git`, use that.

**Option B — download a ZIP (no Git needed)**

1. Open the repository page in your browser.
2. Click the green **Code** button → **Download ZIP**.
3. Extract the ZIP: on Windows right-click the file → **Extract All…**; on
   macOS double-click it.
4. Open the extracted folder (for example `HASHBOT-main`).

> Do not run the app from inside the ZIP file. Extract it first.

You should now have a folder containing `app.py`, `requirements.txt`,
`start.bat`, `start.sh` and the `hashbot` and `pages` folders.

### STEP 2 — Open the project

You can double-click `start.bat` straight from File Explorer. To use the setup
wizard, `stop` commands or see all messages, open a terminal **inside the project
folder**:

**Windows**

1. Open the project folder in File Explorer.
2. Click the address bar, type `cmd`, and press **Enter**.
   (Or: **Shift + right-click** in the folder → **Open PowerShell window here**.)
3. Check you are in the right place:

   ```bat
   dir
   ```

   You should see `app.py`, `requirements.txt`, `start.bat` and `start.sh`.

**macOS**

1. Open the project folder in Finder.
2. Right-click the folder → **Services → New Terminal at Folder**.
   (Or open **Terminal**, type `cd ` with a space, drag the folder into the
   window, and press Enter.)
3. Check you are in the right place:

   ```bash
   ls
   ```

**Linux**

Right-click the folder → **Open in Terminal**, or run `cd /path/to/HASHBOT` in a
terminal, then run `ls`.

**VS Code (any OS, optional)**

**File → Open Folder…** → select the HASHBOT folder, then **Terminal → New
Terminal**.

> **Nothing else to install manually.** Continue to STEP 3 (or skip it and let the
> first start ask you the few questions in STEP 4).

<details>
<summary>Prefer to install dependencies manually? (optional, for experienced users)</summary>

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```bash
# macOS / Linux
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The start scripts still work afterwards and simply skip installation.
</details>

---

## 6. Environment Configuration

All configuration lives in a file called **`.env`** in the project folder.
It is created for you and is **never committed to git**.

### STEP 3 — Configure environment

**The easy way (recommended): do nothing yet.**

The first time you run `start.bat` (Windows) or `./start.sh` (macOS/Linux) and
no `.env` exists, HASHBOT:

1. copies `.env.example` to `.env`,
2. asks you a few short questions (see [How to Run HASHBOT](#7-how-to-run-hashbot)):
   * which AI provider to use (`gemini` or `anthropic`),
   * your API key (hidden prompt),
   * an admin email and password (optional — press Enter to skip),
3. saves the answers to `.env`, generates an encryption key for Google tokens and
   sets `HASHBOT_PUBLIC_URL=http://localhost:8501`,
4. starts HASHBOT.

You can re-run the wizard at any time:

```bat
start.bat setup
```

```bash
./start.sh setup
```

**The manual way**

1. Copy the template:
   * Windows: `copy .env.example .env` (or duplicate the file in Explorer and
     rename it to `.env`).
   * macOS / Linux: `cp .env.example .env`.
2. Open `.env` in a plain text editor (Notepad, VS Code, …).
3. Fill in the values you need — the minimum is your AI key:

   ```ini
   LLM_PROVIDER=gemini
   GEMINI_API_KEY=paste-your-key-here
   ```

4. Save the file. On the next start HASHBOT checks `.env` and, if something
   required is missing, tells you exactly what to add or offers the wizard.

**Get an AI key**

* **Gemini (free tier):** <https://aistudio.google.com/apikey> → **Create API key**.
  No card is needed. Key usually starts with `AIza` or `AQ.`.
  Note: on the free tier Google may use your content to improve its products.
* **Anthropic / Claude (paid, optional):** <https://platform.claude.com> →
  **API keys**. Then set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY=...`.

**What the variables mean**

| Variable | Required? | Default | Purpose |
|---|---|---|---|
| `LLM_PROVIDER` | No | `gemini` | `gemini` or `anthropic` |
| `GEMINI_API_KEY` | Yes, when provider is `gemini` | — | Free key from Google AI Studio |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Gemini model ID |
| `ANTHROPIC_API_KEY` | Only for Anthropic | — | Claude API key |
| `HASHBOT_ADMIN_EMAIL` | Recommended | — | The single email allowed to use **Admin login** |
| `HASHBOT_ADMIN_PASSWORD_HASH` | Recommended | — | Argon2id hash of the admin password (the wizard creates it) |
| `HASHBOT_PUBLIC_URL` | Recommended | `http://localhost:8501` | Base URL you open HASHBOT at; Google OAuth redirect is this URL + `/` |
| `HASHBOT_TOKEN_ENCRYPTION_KEY` | Recommended | auto-generated file | Fernet key that encrypts saved Google logins |
| `HASHBOT_SESSION_HOURS` | No | `12` | How long a sign-in lasts |
| `HASHBOT_ACCESS_PASSWORD` | No | blank | Optional extra lock for the whole app (not a substitute for accounts) |
| `DB_PATH` | No | `hashbot.db` | Local SQLite database file |
| `TIMEZONE`, `WORK_START`, `WORK_END`, `DEFAULT_EVENT_MINUTES` | No | auto / `09:00` / `18:00` / `30` | Working hours and timezone |
| `MAX_OUTPUT_TOKENS`, `MAX_HISTORY_MESSAGES`, `MAX_TOOL_ITERATIONS`, `DAILY_MESSAGE_CAP` | No | safe defaults | Cost and length limits |
| `GOOGLE_CREDENTIALS_FILE` | No | `credentials.json` | Google OAuth client file (optional Google setup) |
| `GOOGLE_SHEET_ID`, `GOOGLE_SHEET_TAB` | No | blank / `Tasks` | The Google Sheet used for tasks |
| `GOOGLE_CALENDAR_ID` | No | `primary` | Calendar to use |
| `ENABLE_GMAIL_READ` | No | `false` | Turns on inbox reading (`gmail.readonly`); off by default |
| `MY_EMAIL_ADDRESS` | No | blank | Where briefings/reminders go; fallback “email me” address |
| `AUTO_REPLY_MODE`, `AUTO_REPLY_DAILY_CAP`, … | No | `auto`, `10`, … | Reply-handler behaviour |
| `DAILY_BRIEFING_ENABLED`, `DAILY_BRIEFING_TIME` | No | `true`, `08:30` | Daily briefing from the worker |

The complete commented list — every setting HASHBOT knows — is in
[`.env.example`](.env.example). Google values are explained click by click in
[docs/GOOGLE_CLOUD_SETUP.md](docs/GOOGLE_CLOUD_SETUP.md). Admin/Google sign-in
values are covered in [MULTIUSER_SETUP.md](MULTIUSER_SETUP.md).

**Good to know**

* Precedence is **Settings page → `.env` → built-in default**. Secrets are read
  only from `.env`/environment and are never stored in the database.
* After editing `.env`, click **Reload .env** in the sidebar or restart HASHBOT.
  The background worker reads `.env` when it starts, so restart HASHBOT to apply
  changes such as the briefing time or reply settings.
* **Never commit or share** `.env`, `credentials.json`, `token.json` or
  `.hashbot_token_key`. They are listed in `.gitignore`. Never put real keys or
  passwords into `.env.example`, the README or a screenshot.
* The admin email and password are **yours to choose** — HASHBOT ships with no
  default credentials. See [section 9](#9-default-login--admin-setup).

---

## 7. How to Run HASHBOT

### STEP 4 — Start HASHBOT

**Windows**

* Double-click **`start.bat`** in the project folder, **or**
* In a terminal opened in the project folder, run:

  ```bat
  start.bat
  ```

**macOS / Linux**

Make the scripts executable once, then start:

```bash
chmod +x start.sh stop.sh
./start.sh
```

(If you prefer not to change permissions: `bash start.sh`.)

On the **first run** (no `.env`, no `.venv`) the script:

1. checks that Python 3.11+ is installed and tells you how to install it if not;
2. creates a local virtual environment in `.venv`;
3. installs the pinned packages from `requirements.txt` — **only this first time**;
4. creates `.env` from `.env.example` and asks the few setup questions;
5. validates `.env` and reports any invalid value clearly;
6. checks that port `8501` is free;
7. starts the **background worker** and the **web app** together in this one
   window;
8. waits until the web app answers (usually a few seconds), prints the URL and
   opens it in your browser when a terminal is attached;
9. keeps running and shows errors / logs if something stops.

A successful start ends with a banner like this:

```text
==================================================================
  HASHBOT is running

  Open in your browser:  http://localhost:8501

  Admin login:  configured (you@example.com)
  Background worker: running (reminders, daily briefing, email replies)
  Logs: /path/to/HASHBOT/.hashbot/logs

  Press Ctrl+C in this window to stop HASHBOT (web app + worker).
==================================================================
```

(The email shown is the one you configured; the example above is a placeholder.)

**Keep this window open while you use HASHBOT.** All messages, including errors,
appear in this window. If you start `start.bat` again while it is already running,
it simply tells you the URL and exits — it does not start a second copy or
reinstall anything.

**Useful options**

| Command (Windows) | Command (macOS/Linux) | What it does |
|---|---|---|
| `start.bat` / `./start.sh` | same | Start HASHBOT (web app + worker) |
| `start.bat --port 8502` | `./start.sh --port 8502` | Use another port (then open `http://localhost:8502`) |
| `start.bat --no-browser` | `./start.sh --no-browser` | Do not open the browser automatically |
| `start.bat --no-worker` | `./start.sh --no-worker` | Start only the web app (no reminders/briefings) |
| `start.bat --setup` | `./start.sh --setup` | Run the setup wizard, then start |
| `start.bat setup` | `./start.sh setup` | Run the setup wizard only (edit key/admin/password) |
| `start.bat stop` | `./start.sh stop` or `./stop.sh` | Stop a running HASHBOT |
| `start.bat --help` | `./start.sh --help` | Show all options |

Environment variable `HASHBOT_NO_BROWSER=1` also disables opening the browser.
On Windows, `HASHBOT_NO_PAUSE=1` prevents the batch file from pausing on errors
(useful in scripts).

> If you change the port and use **Google sign-in**, also set
> `HASHBOT_PUBLIC_URL=http://localhost:8502` in `.env` (it must match exactly
> where you open the app, including the port). The launcher prints a reminder
> when it notices a mismatch.

<details>
<summary>Advanced: run the two services manually (not needed for normal use)</summary>

The launcher does this for you. If you want separate control:

```powershell
# Windows — one terminal for the web app
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501

# Windows — a second terminal for the background worker
.\.venv\Scripts\python.exe -m hashbot.worker
```

```bash
# macOS / Linux — one terminal for the web app
.venv/bin/python -m streamlit run app.py --server.port 8501

# macOS / Linux — a second terminal for the background worker
.venv/bin/python -m hashbot.worker
```

Other useful commands:

```powershell
# Windows
.\.venv\Scripts\python.exe -m hashbot.doctor    # terminal health report (same as Environment & APIs)
.\.venv\Scripts\python.exe -m pytest            # automated tests
.\.venv\Scripts\python.exe -m ruff check .      # linter
```

```bash
# macOS / Linux
.venv/bin/python -m hashbot.doctor
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
```

Do not run two copies of the worker against the same database. Streamlit must
not run the scheduler itself (it re-runs scripts and would duplicate jobs), which
is why the worker is a separate process.
</details>

---

## 8. How to Access the Application

### STEP 5 — Open HASHBOT

1. Make sure the start window still shows **“HASHBOT is running”**.
2. Open your browser and go to:

   **<http://localhost:8501>**

   (The launcher normally opens this for you and always prints it.)
3. You will see the **sign-in page** with two options:
   * **Admin login** — for the administrator account you configured
     (email + password), and
   * **Continue with Google** — for normal USER accounts (only works after the
     optional Google Cloud setup).
4. Sign in. The left sidebar then shows your account and **Role: ADMIN** or
   **Role: USER**, plus only the pages your role may open.

**Pages by role**

| Page | ADMIN | USER | What it does |
|---|:---:|:---:|---|
| **Chat** | ✅ | ✅ | Talk to HASHBOT; approval cards appear inline |
| **Tasks** | ✅ | — | Read-only view of the admin's task sheet |
| **Approvals** | ✅ | ✅ | Pending / approved / rejected / expired actions for your account |
| **Activity Log** | ✅ | — | Tool calls and security events |
| **Environment & APIs** | ✅ | — | Settings status, masked secrets, connection tests |
| **Settings** | ✅ | ✅ | Own timezone/hours/email/Google account; admin also app-wide settings |
| **Replies** | ✅ | ✅ | Replies to your sent email and what HASHBOT decided |
| **Users** | ✅ | — | Accounts, status, Google connection, disable / revoke sessions |

* If nothing is configured yet, set up the admin account first — see
  [section 9](#9-default-login--admin-setup).
* HASHBOT binds to `localhost` only, so other devices on your network cannot
  reach it by default.
* Using `--port 8502`? Then open <http://localhost:8502> instead.

---

## 9. Default Login / Admin Setup

**There is no default email, no default password and no demo login.** Nothing is
hardcoded in the project. You create the administrator yourself; until you do,
the **Admin login** tab has no valid credentials and only Google USER accounts
(if Google is configured) can sign in.

**Create the administrator (choose one way)**

1. **During the first start** — the wizard asks:
   * `Admin email (leave blank to skip):` → type your email;
   * `Choose an admin password (at least 12 characters, typing is hidden):` →
     type it, then type it again.
   The password is hashed with Argon2id and saved to your private `.env` as
   `HASHBOT_ADMIN_PASSWORD_HASH`; the plaintext password is not written anywhere.
2. **Later, any time** — run the wizard again:

   ```bat
   start.bat setup
   ```

   ```bash
   ./start.sh setup
   ```

3. **Manually from a terminal** — generate the values and paste them into `.env`:

   ```powershell
   # Windows
   .\.venv\Scripts\python.exe -m hashbot.auth.cli hash-password    # hidden prompt; prints HASHBOT_ADMIN_PASSWORD_HASH=...
   .\.venv\Scripts\python.exe -m hashbot.auth.cli generate-key     # prints HASHBOT_TOKEN_ENCRYPTION_KEY=...
   ```

   ```ini
   HASHBOT_ADMIN_EMAIL=you@example.com
   HASHBOT_ADMIN_PASSWORD_HASH=$argon2id$v=19$...   # paste the real generated line
   HASHBOT_TOKEN_ENCRYPTION_KEY=...                  # paste the generated key
   HASHBOT_PUBLIC_URL=http://localhost:8501
   ```

   (`you@example.com` is a placeholder — use your own address. Never copy a real
   key or password into a file that is committed or shared.)

**Sign in as administrator**

1. Start HASHBOT and open <http://localhost:8501>.
2. Open the **Admin login** tab.
3. Enter the email from `HASHBOT_ADMIN_EMAIL` and your password.

Wrong passwords show “The email or password is incorrect.” After 5 failures for
one email within 15 minutes, attempts are temporarily throttled.

**Forgot the admin password?**

Run `start.bat setup` / `./start.sh setup`, enter the same admin email, answer
**y** to “Change it?”, and choose a new password (or generate a new hash with
`hash-password` and replace the old hash in `.env`). Then restart HASHBOT. The
old hash stops working; your data is untouched.

**Normal users**

* People sign in with **Continue with Google** and receive the **USER** role
  (Chat, Approvals, Replies, Settings). Google sign-in can never grant ADMIN; if
  someone signs in with Google using the admin's email, they are refused and told
  to use Admin login.
* Google sign-in requires the optional Google Cloud setup — see
  [docs/GOOGLE_CLOUD_SETUP.md](docs/GOOGLE_CLOUD_SETUP.md) and
  [MULTIUSER_SETUP.md](MULTIUSER_SETUP.md).
* Every account (including the admin) connects its own Google account on
  **Settings → Google account** to use Sheets, Calendar and Gmail. Nothing is
  shared between accounts.
* Admins manage accounts on the **Users** page: view role/status/Google
  connection, disable or re-enable accounts, and revoke sessions. Passwords and
  OAuth tokens are never shown anywhere.

**Optional extra lock**

`HASHBOT_ACCESS_PASSWORD` adds a shared password gate in front of the whole app.
Leave it blank for normal local use; it is not a replacement for accounts.

---

## 10. Common Errors and Solutions

| What you see | What it means / how to fix it |
|---|---|
| `Python 3.11 or newer was not found` | Python is missing or not on PATH. Install Python 3.11+ from <https://www.python.org/downloads/> and tick **“Add python.exe to PATH”**. Close and reopen the terminal, then run `start.bat` again. On Debian/Ubuntu also install `python3-venv`. |
| Start seems stuck on `Installing Python dependencies…` | First-time package download on a slow connection. Progress lines keep appearing; wait until it finishes. Later starts skip this step. |
| `Dependency installation failed` | No internet / proxy / firewall. Check the connection and run `start.bat` again. Manual: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. |
| `HASHBOT cannot start yet` and `GEMINI_API_KEY is not set` | Get a free key at <https://aistudio.google.com/apikey>, then run `start.bat setup` (or `./start.sh setup`). |
| Setup says `needs an interactive terminal` | Run `start.bat setup` / `./start.sh setup` in a normal terminal window (not from a script or piped input). |
| `Port 8501 is already in use` | Another program has the port. Close it or choose another port: `start.bat --port 8502` / `./start.sh --port 8502`. |
| `HASHBOT is already running at http://localhost:8501` | Normal: only one copy runs at a time. Open the URL, or stop it first with `start.bat stop` / `./stop.sh`. |
| `the web app exited during startup` / `did not answer within 75 seconds` | Read the log lines printed on screen and `.hashbot/logs/app.log`. Usually a bad value in `.env` or a port conflict. |
| `WARNING: the background worker stopped` | Chat still works, but reminders/briefings/replies are paused. Check `.hashbot/logs/worker.log`, then restart HASHBOT. |
| `start.sh: Permission denied` (macOS/Linux) | Run `chmod +x start.sh stop.sh` once, then `./start.sh`. |
| `$'\r': command not found` (macOS/Linux) | `start.sh` got Windows line endings. Run `sed -i 's/\r$//' start.sh stop.sh` or re-clone; `.gitattributes` prevents this. |
| `Google rejected your API key` | Wrong/revoked key or typo/extra quotes in `.env`. Fix the value and click **Reload .env** or restart. |
| `free tier is rate-limiting you` / model busy | Free-tier quota or peak load. Wait a minute, or set `GEMINI_MODEL=gemini-3.5-flash-lite` in `.env`. |
| `The model ... was not found` | Update `GEMINI_MODEL` (or `ANTHROPIC_MODEL`) to a current model ID. |
| `invalid_grant` / “Reconnect Google” | Your Google login expired or was revoked. If the OAuth app is in **Testing**, refresh tokens expire after 7 days — switch to **In production** in Google Auth Platform → Audience, then **Disconnect Google → Connect Google** on Settings. |
| `Admin login: not configured yet` | No admin exists. Run `start.bat setup` / `./start.sh setup` or follow [section 9](#9-default-login--admin-setup). |
| `database is locked` | A stray copy of the app/worker is writing. Run `stop.bat` / `./stop.sh`, then start again. |
| Edited `.env` but nothing changed | Click **Reload .env** in the sidebar or restart HASHBOT (the worker reads `.env` at start). |

The complete troubleshooting guide — Google redirect mismatches, Sheets 403/404,
Gmail tests, worker heartbeat, approvals, logs and more — is in
[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

---

## 11. Project Structure

```text
HASHBOT/
├─ start.bat / start.sh          One-command start (Windows / macOS-Linux)
├─ stop.bat  / stop.sh           Stop a running instance from another terminal
├─ app.py                        Auth router: sign-in, OAuth callback, role-aware navigation
├─ requirements.txt              Pinned Python dependencies
├─ .env.example                  Commented template for every setting (copy to .env)
├─ .gitignore / .gitattributes   Secret exclusions / LF & CRLF line-ending rules
├─ MULTIUSER_SETUP.md            Roles, accounts, Google OAuth, security model
├─ docs/
│  ├─ GOOGLE_CLOUD_SETUP.md      Optional Google Cloud setup, click by click
│  ├─ WORKER_AUTOSTART.md        Run the worker at login / always on
│  ├─ ARCHITECTURE.md            How it works, approval gate, privacy, limitations
│  ├─ TESTING.md                 Automated checks + manual test checklist
│  └─ TROUBLESHOOTING.md         Full troubleshooting reference
├─ assets/                       HASHBOT logo and tab icon
├─ pages/                        Chat, Tasks, Approvals, Activity Log,
│                                Environment & APIs, Settings, Replies, Users
├─ hashbot/
│  ├─ launch.py                  Launcher: Python/dep checks, .env wizard, process manager
│  ├─ app_context.py             Per-user settings, DB, LLM, lazy Google clients, tools
│  ├─ doctor.py                  python -m hashbot.doctor
│  ├─ ui.py, theme.py            Page guard/RBAC, sidebar account, styling
│  ├─ auth/
│  │  ├─ service.py              Admin/Google login, sessions, throttling, admin actions
│  │  ├─ store.py                users, sessions, OAuth tokens/states, user settings
│  │  ├─ passwords.py            Argon2id hashing and constant-time fallback
│  │  ├─ crypto.py               Fernet encryption for OAuth tokens
│  │  ├─ policy.py               Allowed pages per role (single source of truth)
│  │  ├─ web.py                  Sign-in page and OAuth callback handling
│  │  └─ cli.py                  hash-password / generate-key
│  ├─ config/
│  │  ├─ settings.py             Precedence: Settings page > .env > default
│  │  └─ api_registry.py         One typed registry of every setting
│  ├─ core/
│  │  ├─ orchestrator.py         Hand-written tool loop
│  │  ├─ approvals.py            Code-enforced HIGH-risk gate (per-user dedupe)
│  │  ├─ history.py              Trimming that never splits tool pairs
│  │  ├─ scheduling.py           Free-slot calculation
│  │  ├─ health.py               Status rows and connection tests
│  │  ├─ timeutil.py             ISO 8601 + zoneinfo helpers
│  │  ├─ email_utils.py          Strict address and header validation
│  │  ├─ secrets.py              Masking and scrubbing
│  │  └─ events.py, models.py    Typed data shared between layers
│  ├─ llm/
│  │  ├─ client.py               Provider-independent LLMClient interface
│  │  ├─ gemini_client.py        Streaming Gemini implementation (default)
│  │  ├─ anthropic_client.py     Streaming Claude implementation (optional)
│  │  └─ prompts.py              System prompt with injected context and notes
│  ├─ google/
│  │  ├─ oauth.py                Per-user OAuth 2.0 (PKCE/state), encrypted tokens, revoke
│  │  ├─ auth.py                 Legacy file-token helper (doctor + one-time migration)
│  │  ├─ sheets.py               Batched reads, ID-based rows, 5s cache
│  │  ├─ calendar_api.py         Events, free/busy
│  │  └─ gmail_api.py            Drafts, send, optional search/read
│  ├─ tools/
│  │  ├─ registry.py             ToolSpec, risk levels, timeouts
│  │  ├─ tasks.py, calendar.py, gmail.py, reminders.py, notes.py
│  │  └─ common.py               Shared validation and task resolution
│  ├─ db/
│  │  ├─ schema.py               Multi-user schema, idempotent migration, WAL
│  │  └─ repositories.py         All SQL, user-scoped, grouped by table
│  └─ worker/
│     ├─ __main__.py             python -m hashbot.worker (APScheduler 3.x)
│     └─ jobs.py                 Per-user briefing, reminders, reply checks
├─ tests/                        Unit/integration tests, incl. test_launch.py
├─ .streamlit/config.toml        localhost binding, XSRF, appearance, no telemetry
├─ pyproject.toml                ruff and pytest configuration
└─ README.md                     This file
```

**Created on your machine at runtime — all gitignored, never commit them:**

| Path | What it is |
|---|---|
| `.venv/` | Local Python virtual environment (recreated automatically if deleted) |
| `.env` | Your private configuration, keys and admin hash |
| `hashbot.db` (+ `-wal`, `-shm`) | Local SQLite database: chats, approvals, notes, accounts, sessions |
| `.hashbot/run.json` | PID/port of the running instance (used by `stop`) |
| `.hashbot/logs/app.log`, `worker.log` | Logs of the web app and background worker |
| `credentials.json`, `token.json` | Optional Google OAuth client file / legacy token |
| `.hashbot_token_key` | Only if `HASHBOT_TOKEN_ENCRYPTION_KEY` is not set |

---

## 12. How to Stop the Application

### STEP 6 — Stop HASHBOT

**The normal way**

Go to the terminal/console window where HASHBOT is running and press
**Ctrl + C**.

```text
[HASHBOT] Stopping HASHBOT...
[HASHBOT] HASHBOT stopped.
```

The launcher stops both the web app and the background worker, frees the port and
removes the run-state file. You can close the window afterwards. (If you
double-clicked `start.bat`, that same window is the one to press Ctrl+C in.)

**If the window is already closed, or HASHBOT is running in the background**

Open a terminal in the project folder and run:

```bat
:: Windows
start.bat stop
```

```bash
# macOS / Linux
./stop.sh
# or equivalently
./start.sh stop
```

You can also double-click `stop.bat` on Windows. Expected output:

```text
[HASHBOT] Stopped: worker, web app.
```

If nothing is running you will see
`[HASHBOT] Nothing to stop: HASHBOT is not running.`

**To start again**

Run `start.bat` / `./start.sh` again. Dependencies are not reinstalled, so it
starts in seconds. If you see “HASHBOT is already running”, it was not stopped —
run the stop command first or open the URL it prints.

To start completely fresh, stop HASHBOT and delete `hashbot.db` (this removes
chats, notes, approvals, accounts and sessions). Delete `.env` only if you want
to redo the setup wizard.

---

## 13. Future Improvements

Ideas that would make HASHBOT even easier to run and extend — **none of these are
built yet**; they are listed for future work:

* One-line installers (e.g. `winget` / Homebrew) and a prebuilt Docker image.
* A guided Google Cloud setup wizard inside the app (creating the project and
  checking the redirect URI automatically).
* Editing every `.env` setting from the **Settings** page (secrets would remain
  write-only and masked).
* An “Install the worker to start at login” button that sets up Windows Task
  Scheduler / launchd / systemd for you.
* Additional LLM providers behind the existing `LLMClient` interface.
* Richer email support (attachments, HTML composition) and more task views.
* Optional server/PostgreSQL backend for teams that need more than one machine.
* More end-to-end tests (including automated browser tests) and CI runs on
  Linux and macOS to execute `start.sh` natively.

---

**Security in one line:** never commit `.env`, `credentials.json`, `token.json`,
`.hashbot_token_key` or `hashbot.db`; HASHBOT is meant to run locally, and the
approval card is the final gate for risky actions. See
[MULTIUSER_SETUP.md](MULTIUSER_SETUP.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full security model,
privacy disclosure and how to add a new tool.
