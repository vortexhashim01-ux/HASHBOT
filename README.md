# HASHBOT

HASHBOT is a local-first, two-role personal AI assistant. It chats with Google
Gemini or Anthropic Claude, keeps tasks in Google Sheets, manages Google
Calendar, prepares Gmail drafts and sends them only after you approve, answers
routine email replies, and sends reminders and a daily briefing from a small
background worker. Exactly one configured administrator runs the platform; every
other person gets their own isolated USER account and their own encrypted AI
provider key.

> **No default login exists.** You choose the administrator email and password
> during setup. HASHBOT never ships with a demo account or a hardcoded key.

---

## 1. Introduction

HASHBOT lives on your computer. Your chats, approvals, notes, accounts and usage
records are stored in a local SQLite database (`hashbot.db`), and secrets stay in
your private `.env`, `.hashbot_token_key` file and encrypted database columns.

The platform has exactly two roles:

* **ADMIN** - the single administrator identified by `HASHBOT_ADMIN_EMAIL` and
  its password in `.env`. The administrator gets the Admin Dashboard, Admin API
  Management, account management and application-wide settings.
* **USER** - unlimited normal accounts. People create one on the sign-in screen
  with email + password (12+ characters), or with Google sign-in when Google
  OAuth is configured. A USER sees only their own dashboard, chat, tasks,
  approvals, replies, settings and personal API key configuration.

Three ideas shape the product:

1. **One rule for risky actions.** The AI model can never send email, delete,
   change calendar events or run other HIGH-risk tools by itself. Those calls
   become approval cards with frozen arguments. Only a click on **Approve** runs
   them.
2. **Personal keys belong to one person.** Each account saves and tests its own
   Gemini and/or Claude key on **My API Configuration**. Keys are encrypted at
   rest and are never used for another account. A USER without a key gets a
   clear "add your own key" message instead of silently borrowing someone
   else's key.
3. **Roles are enforced on the server.** Hiding a menu item is cosmetic only.
   Every page and every admin API call re-checks the signed-in account against
   the database.

The minimum to start is Python 3.11+ and one AI provider key. Google features
are optional; without them chat and personal API key management still work.

---

## 2. Features

* **Chat** - streaming replies, markdown rendering, multiple conversations
  (new / rename / delete), long-chat trimming that never splits tool calls, and
  cost guards.
* **Tasks** - add, list, update, complete, schedule and (with approval) delete
  tasks stored in a Google Sheet. Each person reads through their own Google
  connection; the administrator chooses the shared spreadsheet ID.
* **Calendar** - list events, find real free slots, create events, and
  update/delete events behind the approval gate. Events with guests need
  approval.
* **Email (Gmail)** - create drafts, and send only after you click **Approve** on
  a card showing To, Cc, Subject and the full body. First-time recipients are
  flagged; edits made after the card appears abort the send safely.
* **Replies** - when inbox reading is turned on, HASHBOT checks answers to
  emails it sent. Routine/scheduling replies from known addresses can be
  answered automatically; money, complaints, legal, personal or negative replies,
  first-time senders and anything uncertain are held as approval cards. What it
  read and decided is visible on the **Replies** page. Automatic replies use the
  account's **own** AI key.
* **Reminders and daily briefing** - handled by the background worker that the
  launcher starts for you. The briefing is built from your own tasks, calendar
  and reminders; it does not call an AI model.
* **Saved notes** - facts you explicitly ask HASHBOT to remember.
* **Approval gate** - every HIGH-risk tool call becomes a pending card with a
  preview and frozen arguments; double clicks cannot run it twice; cards expire
  after 30 minutes.
* **Personal API configuration** - cards for the two providers HASHBOT really
  supports, **Google Gemini** and **Anthropic Claude**, with provider logo,
  masked key field, show/hide toggle, **Save key**, **Test Connection**, remove
  confirmation, connection status, last test result, official **Get API Key ↗**
  link and a step-by-step beginner guide.
* **Encrypted personal keys** - personal keys are encrypted at rest with Fernet.
  The full key is never returned to the browser, written to logs, put in a URL or
  browser storage. Only the owner sees a last-four hint; the administrator never
  sees another account's key value or hint.
* **Separate dashboards** - the **Admin Dashboard** is the ADMIN landing page;
  the **Dashboard** is the USER landing page. Neither role can open the other
  role's dashboard.
* **Admin API Management and monitoring** - providers and app-level config,
  connection status, HASHBOT-tracked request analytics, error inspection,
  per-account usage, HASHBOT-enforced rate-limit settings, automation/system
  health and recent events. Provider-side quotas, rate limits, billing and spend
  are labelled **Not available** because the provider APIs do not expose them to
  HASHBOT.
* **Account management** - registration with email + password, unified sign-in,
  Google sign-in where configured, disable / re-enable accounts, revoke
  sessions, and permanent removal of a non-admin account together with all data
  scoped to it.
* **Visibility and control** - **Environment & APIs** shows every application
  setting, its source and masked secrets plus connection tests; **Activity Log**
  records tool calls and security events; **Settings** lets each person set
  their own timezone, working hours and email preferences while the
  administrator also controls app-wide values.
* **One-command startup** - `START_HASHBOT.bat` (double-click on Windows),
  `run.bat` (Windows terminal) and the preserved `start.bat` / `start.sh`
  scripts create the virtual environment when needed, install Python packages
  only when something is missing, guide `.env` setup, start the web app and
  worker together, print the URL and stop both on Ctrl+C.
* **Clean stop** - `stop.bat` / `stop.sh` (or `run.bat stop`) stops a running
  instance even if its terminal window is gone.
* **Privacy by default** - no analytics or telemetry; Gmail inbox reading is off
  by default; only the smallest Google scopes are requested; audit and usage
  records never contain API keys or passwords.

---

## 3. Tech Stack

| Layer | Technology | What it does |
|---|---|---|
| Language | **Python 3.11+** (pinned dependencies tested on 3.13.14) | Runs the app, worker and launcher |
| User interface | **Streamlit 1.67.0** | Browser UI: sign-in card, dashboard, chat, pages |
| AI providers | **google-genai 3.3.0** (Gemini, default) · **anthropic 2.8.0** (Claude) | Streaming chat and tool calls; real connection probes |
| Google integrations | `google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2`, `gspread` | Sheets, Calendar, Gmail, Google sign-in |
| Database | **SQLite** (Python standard library, WAL mode) | Conversations, approvals, notes, accounts, personal keys, usage, audit log |
| Background worker | **APScheduler 3.11.3** (3.x line) | Reminders, daily briefing and reply checks in its own process |
| Configuration | **pydantic-settings 2.16.3**, **python-dotenv 1.2.4** | Typed `.env` settings and validation |
| Security | **argon2-cffi 25.1.0**, **cryptography 50.0.2** (Fernet) | Password hashing, encrypted Google tokens and personal API keys |
| Time zones | **tzdata**, **tzlocal** | Reliable timezone handling on Windows and elsewhere |
| Launcher | `hashbot/launch.py` (standard library only at import) | Dependency check/install, setup wizard, process management |
| Development | **pytest 9.2.0**, **ruff 0.17.5** | Automated tests and linting |

All Python packages are pinned in [`requirements.txt`](requirements.txt).
Deeper technical notes are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## 4. Architecture

```text
Browser
  │  HTTPS/HTTP on localhost
  ▼
Streamlit app (app.py)
  ├─ server-side session check (token in this session → users row in SQLite)
  ├─ Google OAuth callback handling
  └─ role-aware navigation (only pages allowed for ADMIN or USER)
        │
        ▼
Each page (pages/*.py)
  └─ ui.page(page_key=...) → auth.policy.require_page(role, key)   ← real gate
        │
        ▼
AppContext (per signed-in account)
  ├─ Settings (.env / Settings overrides / per-user preferences)
  ├─ Repositories(db, user_id)   → every query is scoped to this account
  ├─ ApiKeyService (api_credentials: Fernet ciphertext + hint + status)
  ├─ resolve_llm_credential()    → personal key rules (below)
  ├─ GuardedLLMClient            → HASHBOT limits + api_usage telemetry
  └─ lazy Google clients         → this account's encrypted OAuth token

Background worker (python -m hashbot.worker)
  └─ per-account AppContext → reminders, briefing, reply checker (guarded LLM)

SQLite: hashbot.db (users, user_credentials, user_sessions, api_credentials,
                   api_usage, oauth_tokens, conversations/messages, approvals,
                   notes, reminders, settings, user_settings, audit_log, …)
```

**Where an AI key comes from**

| Account | Resolution order |
|---|---|
| USER | 1) own personal key for the selected provider → 2) own personal key for the other supported provider (the UI explains the switch) → 3) actionable "add your own key on My API Configuration" message. Never `.env`, never another account's key. |
| ADMIN (configured administrator) | 1) own personal key for the selected provider → 2) app-level key in `.env` (`GEMINI_API_KEY` or `ANTHROPIC_API_KEY`). |
| Legacy worker context (`user=None`) | App-level `.env` key, used only for rows that predate accounts. |

**Guarded model calls.** `GuardedLLMClient` wraps the real Gemini or Anthropic
client for chat and automatic replies. Before every call it reads
`LLM_REQUESTS_PER_MINUTE` and `LLM_DAILY_REQUEST_LIMIT` fresh from the `settings`
table (falling back to `.env` and then to 20 requests/minute and 200/day), so a
saved change applies immediately in both the web app and the worker. Every
attempt is recorded in `api_usage` as `ok`, `error`, `rate_limited` (HASHBOT's
own block) or `cancelled`. Connection tests are stored with
`source='connection_test'`; connection tests and blocked attempts never count
towards limits. Error text is redacted before storing.

**Monitoring boundary.** `hashbot/apis/monitoring.py` (`AdminApi`) backs the admin
pages. Every public method re-reads the acting account from the database and
raises `PermissionError` unless it is still an active ADMIN. HASHBOT reports its
own telemetry (`api_usage`) and personal-key *status* only; provider-side quotas,
RPM/RPD/TPM limits, billing and spend are returned explicitly as
**"Not available"**.

**Storage changes for this release.** New tables `api_credentials` (encrypted
personal keys, last-four hint, test status), `api_usage` (HASHBOT request
telemetry) and `user_credentials` (Argon2id hashes for password accounts). The
`users` table gained password-account fields through an idempotent in-place
migration, so existing databases upgrade automatically on first start.

---

## 5. Requirements

| Requirement | Notes |
|---|---|
| Operating system | Windows 10/11, macOS or Linux. Windows one-click startup is tested on Windows 11. |
| Python **3.11 or newer** | Tested on Python 3.13.14. On Windows, tick **"Add python.exe to PATH"** in the installer. |
| One AI provider key | **Gemini** (free tier available, recommended) **or** Anthropic (paid). Needed for the app-level key at startup; users add their own keys in the app. |
| Internet connection | Needed for the first dependency download, AI requests and Google features. |
| Disk space | Room for the `.venv` virtual environment (a few hundred MB) and the small local database. |
| Web browser | Any modern browser (Chrome, Edge, Firefox, Safari). |
| Optional: Google account | Needed for Tasks, Calendar, Gmail, replies and Google sign-in. |
| Optional: Google Cloud project | Needed to create `credentials.json` (see [docs/GOOGLE_CLOUD_SETUP.md](docs/GOOGLE_CLOUD_SETUP.md)). |

You do **not** need Node.js, Docker, a separate database server or a second
terminal. The very first start downloads and installs the Python packages, so it
can take a few minutes on a slow connection; later starts skip installation.

---

## 6. Installation

> You do not need to run `pip install` yourself. The start script creates the
> environment and installs the pinned packages automatically on first run.

**STEP 1 - Download the project.** Choose one:

* **With Git:** `git clone <repository-url> HASHBOT` (use the clone URL from the
  repository page).
* **Without Git:** open the repository page in your browser → **Code** →
  **Download ZIP** → extract it. On Windows right-click the ZIP → **Extract
  All…**. Do not run HASHBOT from inside the ZIP.

You should now have a folder containing `app.py`, `requirements.txt`,
`START_HASHBOT.bat`, `run.bat`, `start.bat`, `start.sh` and the `hashbot` and
`pages` folders.

**STEP 2 - Open the project folder.**

* **Windows:** double-click `START_HASHBOT.bat` in File Explorer, or open a
  terminal in the folder (click the address bar, type `cmd`, press Enter) and
  run `run.bat`.
* **macOS / Linux:** open a terminal in the folder (`cd /path/to/HASHBOT`), then
  continue with section 10.

**STEP 3 - Optional manual installation (experienced users only).**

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

The start scripts still work afterwards and skip installation when every pinned
package is already present.

Files created on your machine at runtime (all gitignored, never commit them):

| Path | What it is |
|---|---|
| `.venv/` | Local Python virtual environment |
| `.env` | Your private configuration, keys and admin hash |
| `hashbot.db` (+ `-wal`, `-shm`) | Local SQLite database |
| `.hashbot/run.json` | PID/port of the running instance (used by `stop`) |
| `.hashbot/logs/app.log`, `worker.log` | Logs of the web app and background worker |
| `credentials.json`, `token.json` | Optional Google OAuth client file / legacy token |
| `.hashbot_token_key` | Only if `HASHBOT_TOKEN_ENCRYPTION_KEY` is not set |

---

## 7. Environment Configuration

All application configuration lives in a file called **`.env`** in the project
folder. It is created for you on the first start and is never committed to git.

**The easy way (recommended): let the first start do it.** When no `.env`
exists, HASHBOT copies `.env.example` to `.env` and asks a few short questions
(typing is hidden):

1. which AI provider to use (`gemini` or `anthropic`);
2. your API key for that provider (hidden input);
3. your administrator email and password (recommended; the password is stored
   only as an Argon2id hash).

It also generates a Fernet encryption key if none exists and sets
`HASHBOT_PUBLIC_URL=http://localhost:8501` if blank. Timezone stays automatic
unless you set `TIMEZONE` later. Run the wizard again at any time:

```bat
run.bat setup
```

```bash
./start.sh setup
```

**The manual way.** Copy `.env.example` to `.env`, edit it in a plain text
editor and set at least:

```ini
LLM_PROVIDER=gemini
GEMINI_API_KEY=paste-your-key-here
```

**Important variables**

| Variable | Required? | Default | Purpose |
|---|---|---|---|
| `LLM_PROVIDER` | No | `gemini` | `gemini` or `anthropic` |
| `GEMINI_API_KEY` | To start with Gemini | - | App-level Gemini key (administrator fallback) |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Gemini model ID |
| `ANTHROPIC_API_KEY` | To start with Claude | - | App-level Claude key (administrator fallback) |
| `ANTHROPIC_MODEL` | No | `claude-sonnet-5-5` | Claude model ID |
| `LLM_REQUESTS_PER_MINUTE` | No | `20` | HASHBOT-enforced AI requests per minute per account |
| `LLM_DAILY_REQUEST_LIMIT` | No | `200` | HASHBOT-enforced AI requests per local day per account |
| `DAILY_MESSAGE_CAP` | No | `200` | Existing per-account daily chat message cap |
| `HASHBOT_ADMIN_EMAIL` | Recommended | - | Email of the one ADMIN account |
| `HASHBOT_ADMIN_PASSWORD_HASH` | Recommended | - | Argon2id hash of the admin password (wizard creates it) |
| `HASHBOT_ADMIN_PASSWORD` | Not recommended | - | Plaintext fallback used only when the hash is empty |
| `HASHBOT_PUBLIC_URL` | Recommended | `http://localhost:8501` | Exact URL you open; Google OAuth redirect is this URL + `/` |
| `HASHBOT_TOKEN_ENCRYPTION_KEY` | Recommended | auto-generated file | Fernet key for Google OAuth tokens **and personal AI keys** |
| `HASHBOT_SESSION_HOURS` | No | `12` | How long a sign-in lasts (1-720) |
| `HASHBOT_ACCESS_PASSWORD` | No | blank | Optional extra shared lock in front of the app; not a role system |
| `DB_PATH` | No | `hashbot.db` | Local SQLite database file |
| `TIMEZONE`, `WORK_START`, `WORK_END` | No | auto / `09:00` / `18:00` | Working hours and timezone |
| `GOOGLE_CREDENTIALS_FILE` | No | `credentials.json` | Optional Google OAuth client file |
| `GOOGLE_SHEET_ID`, `GOOGLE_SHEET_TAB` | No | blank / `Tasks` | Shared task spreadsheet and tab (admin setting) |
| `GOOGLE_CALENDAR_ID` | No | `primary` | Default calendar |
| `ENABLE_GMAIL_READ` | No | `false` | Turns on inbox reading (`gmail.readonly`); off by default |
| `MY_EMAIL_ADDRESS` | No | blank | Where briefings/reminders go; fallback "email me" address |
| `AUTO_REPLY_MODE`, `AUTO_REPLY_DAILY_CAP`, … | No | `auto`, `10`, … | Reply-handler behaviour |
| `DAILY_BRIEFING_ENABLED`, `DAILY_BRIEFING_TIME` | No | `true`, `08:30` | Daily briefing from the worker |

The complete commented list is in [`.env.example`](.env.example).

**What belongs where**

* **`.env` only:** app-level provider keys, `HASHBOT_ADMIN_EMAIL`,
  `HASHBOT_ADMIN_PASSWORD_HASH`, `HASHBOT_TOKEN_ENCRYPTION_KEY`, Google client
  file paths. They are read from the environment and never written to the
  database by the app.
* **Database, per account:** personal AI keys live encrypted in
  `api_credentials` and are managed on **My API Configuration**. Never put
  another person's key in `.env` expecting their account to use it - a USER
  account never uses the app-level key.
* **Settings page:** values saved by the administrator go to the `settings`
  table and override `.env`; normal users' preferences go to `user_settings` and
  only override keys their role may edit. Precedence is **Settings page →
  `.env` → built-in default**.
* **Restart after editing `.env`.** The app and worker read `.env` at start.
  Changes saved on the Settings page or on **Admin API Management → Rate
  limits** take effect immediately, including in the worker.
* Never commit or share `.env`, `credentials.json`, `token.json` or
  `.hashbot_token_key`. Never put real keys or passwords into `.env.example`,
  this README or a screenshot.

To create the admin hash or encryption key manually from a terminal:

```powershell
.\.venv\Scripts\python.exe -m hashbot.auth.cli hash-password
.\.venv\Scripts\python.exe -m hashbot.auth.cli generate-key
```

Copy the generated lines into `.env` (they are never printed by the app again).

---

## 8. Obtaining API Keys

HASHBOT supports exactly two AI providers. Both are configured the same way:
get a key from the official page, then save it on **My API Configuration**
(section 9).

### Google Gemini (free tier available)

Official key page: **<https://aistudio.google.com/app/apikey>**

1. Open the link above and sign in with your Google account.
2. Accept the terms if asked.
3. Click **Create API key**.
4. Pick an existing Google Cloud project or let AI Studio create one.
5. Wait for the key to appear, then copy it. Gemini keys usually start with
   `AIza` or `AQ.`.
6. Keep it private. On the free tier Google may use your content to improve its
   products; the paid tier opts out.

### Anthropic Claude (paid, pay-as-you-go)

Official key page: **<https://platform.claude.com/keys/api-keys>**

1. Open the link above and sign in to your Claude Console account (or create
   one).
2. Click **Create key**.
3. When asked where the key will be used, choose **Somewhere else**.
4. Give it a name, choose an expiry and the workspace/scope you need.
5. Create the key and copy it immediately - it is shown only once and usually
   starts with `sk-ant-`.
6. Make sure the Console account has credit or a payment method. API billing is
   separate from a Claude subscription.

Never share a key in chat, email or a screenshot. If a key leaks, revoke it in
the provider's console, then save a new key in HASHBOT. The same steps (with
the same official links) are shown inside the app on the provider cards.

---

## 9. Configuring Personal API Keys

Every signed-in account - ADMIN and USER alike - has its own **My API
Configuration** page. Nothing there is shared between accounts.

1. Sign in and open **My API Configuration** in the sidebar (both roles see it;
   **Settings** also links to it).
2. You see one card per supported provider with its logo, status, a key field
   and a **Get API Key ↗** button that opens the official page in a new tab.
3. Click **Get API Key ↗** (or use the steps in section 8) and create a key.
4. Paste the key into the matching provider field. Use **Show key while typing**
   only if you need to check what you pasted.
5. Click **Save key**. The key is encrypted immediately. The input is cleared
   and the card shows a status and a last-four hint such as `••••WXYZ`. The full
   key is never displayed again.
6. Click **Test Connection**. HASHBOT sends one tiny real request to that
   provider and reports the truth:
   * **Connected** - the provider answered; the last tested time and result are
     shown.
   * **Connection failed** - a safe explanation appears (wrong/incomplete key,
     model not found, quota used up, timeout, network problem, ...).
   * **Saved - not tested yet** - saved but never tested.
7. To change a key, paste the new key and click **Save key** again. The status
   resets to untested until you test it.
8. To remove a key, open **Remove saved key**, tick the confirmation and click
   **Remove saved key**. This deletes it from HASHBOT only; revoke it in the
   provider console too if it may have leaked.

**Testing without saving.** If you type a new key and click **Test Connection**
before clicking **Save key**, HASHBOT tests exactly what you typed and does not
store it. Click **Save key** afterwards to keep it.

**What the status means.** There are three *active* things to distinguish:
status (not configured / untested / connected / failed), the last test message,
and the card's "Active for your account" box. The active box shows which
provider and model HASHBOT will actually use for your requests and whether the
key is your own personal key (or, for the administrator only, the app-level
`.env` fallback).

**How HASHBOT chooses your key**

* A **USER** uses their own key for the selected provider first. If they only
  saved a key for the other supported provider, HASHBOT uses that other key and
  says so on the page. With no personal key at all, chat and replies stop with
  an actionable message linking to **My API Configuration** and the official
  key page. It never uses `.env` or another account's key.
* The **ADMIN** uses their own personal key first and falls back to the
  app-level `.env` key only if their own key for the selected provider is
  missing.
* Personal keys are used for chat and for the automatic email-reply checker.
  The daily briefing itself does not call an AI model.

**Protection.** Personal keys are Fernet-encrypted at rest with
`HASHBOT_TOKEN_ENCRYPTION_KEY` (or `.hashbot_token_key` if the variable is
blank). Keep that key stable and backed up: if it changes, saved personal keys
and Google logins can no longer be decrypted, and the owner must remove and
re-save their key. Connection tests are recorded as `connection_test` telemetry
and never count towards limits. The full key never appears in the activity log,
admin pages, error messages, URLs or browser storage.

---

## 10. How to Run

**Windows, easiest:** double-click **`START_HASHBOT.bat`** (see section 11).

**Windows, from a terminal** (open `cmd` in the project folder):

```bat
.\run.bat
```

**macOS / Linux:**

```bash
chmod +x start.sh stop.sh
./start.sh
```

The older `start.bat` and `start.sh` keep working exactly as before and use the
same launcher.

On first run the launcher checks Python 3.11+, creates `.venv`, installs the
pinned packages only when something is missing, creates `.env` from the template
and runs the setup questions, checks the port, starts the **background worker**
and the **web app** together, waits until the app answers, prints the URL and
opens it in your browser when a terminal is attached. A successful start ends
with a banner like:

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

The email shown is your configured admin email; keys and passwords are never
printed. Keep the window open while you use HASHBOT. Starting again while it is
already running just reports the URL; it does not start a second copy or
reinstall anything.

**Options** (the same flags work after `run.bat`, `start.bat` or `./start.sh`):

| Command (Windows) | Command (macOS/Linux) | What it does |
|---|---|---|
| `run.bat` | `./start.sh` | Start HASHBOT (web app + worker) |
| `run.bat --port 8502` | `./start.sh --port 8502` | Use another port (open `http://localhost:8502`) |
| `run.bat --no-browser` | `./start.sh --no-browser` | Do not open the browser automatically |
| `run.bat --no-worker` | `./start.sh --no-worker` | Start only the web app (no reminders/briefings/replies) |
| `run.bat --setup` | `./start.sh --setup` | Run the setup wizard, then start |
| `run.bat setup` | `./start.sh setup` | Run the setup wizard only |
| `run.bat stop` | `./stop.sh` or `./start.sh stop` | Stop a running HASHBOT |
| `run.bat --help` | `./start.sh --help` | Show all options |

`HASHBOT_NO_BROWSER=1` also disables opening the browser. On Windows,
`HASHBOT_NO_PAUSE=1` prevents `START_HASHBOT.bat` from waiting for a key press
(useful in scripts).

If you change the port and use Google sign-in, also set
`HASHBOT_PUBLIC_URL=http://localhost:8502` in `.env`. It must match exactly
where you open the app.

**Open HASHBOT.** Go to **<http://localhost:8501>** (the launcher normally opens
it for you and always prints it). The sign-in card has two tabs and a Google
button:

* **Sign in** - email and password. The administrator signs in here with the
  email and password configured in `.env`. The screen never says which email is
  the administrator.
* **Create account** - optional name, email, password (at least 12 characters,
  typed twice with a show/hide toggle). This always creates a **USER** account
  and signs the person in. If the email already exists, including the admin
  email, the message is the same generic "An account with this email already
  exists. Try signing in instead."
* **Continue with Google** - shown as an active button only when Google OAuth is
  configured; otherwise a neutral caption says it is not available. Google
  sign-in creates a USER account and never grants admin access.

Failed sign-in always says "The email or password is incorrect." - it never
reveals whether the email exists or is the administrator. There is **no
"forgot password" email flow and no "remember me" checkbox** in this local app.
If someone forgets a password, the administrator removes that account on
**Users** and the person creates it again. Sessions expire after
`HASHBOT_SESSION_HOURS` or when you click **Log out**.

**Stop HASHBOT.** Normally press **Ctrl+C** in the window where it is running;
both web app and worker stop cleanly. If the window is gone, run `run.bat stop`
(macOS/Linux: `./stop.sh` or `./start.sh stop`), or double-click `stop.bat` on
Windows.

<details>
<summary>Advanced: run the two services manually (not needed for normal use)</summary>

```powershell
# Windows - web app
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
# Windows - worker (second terminal)
.\.venv\Scripts\python.exe -m hashbot.worker
```

```bash
# macOS / Linux - web app
.venv/bin/python -m streamlit run app.py --server.port 8501
# macOS / Linux - worker (second terminal)
.venv/bin/python -m hashbot.worker
```

Other useful commands:

```powershell
.\.venv\Scripts\python.exe -m hashbot.doctor    # terminal health report
.\.venv\Scripts\python.exe -m pytest            # automated tests
.\.venv\Scripts\python.exe -m ruff check .      # linter
```

Do not run two copies of the worker against the same database. Streamlit must
not run the scheduler itself (it re-runs scripts and would duplicate jobs),
which is why the worker is a separate process.
</details>

---

## 11. Windows One-Click Startup

Two batch files are provided:

* **`START_HASHBOT.bat`** - the double-click launcher. It calls `run.bat`,
  keeps the window open at the end and shows whether HASHBOT stopped normally or
  with an error code. Extra arguments pass through, for example
  `START_HASHBOT.bat --port 8502`.
* **`run.bat`** - the command-line launcher for a terminal. It does not pause,
  so it is safe to call from scripts.

What happens when you double-click `START_HASHBOT.bat`:

1. `run.bat` checks for a working `.venv\Scripts\python.exe` with Python 3.11 or
   newer. If `.venv` is missing or too old, it finds system Python (`py -3`,
   `python` or `python3`), confirms the version and creates a fresh `.venv`. If
   Python 3.11+ cannot be found it prints exactly what to install and where,
   then stops with a non-zero exit code.
2. It hands control to `.venv\Scripts\python.exe -m hashbot.launch` with your
   arguments. The launcher compares installed packages with
   `requirements.txt` and runs `pip install` **only if something pinned is
   missing**. Later starts skip this step.
3. If `.env` does not exist, it copies `.env.example` to `.env`. When the file
   is new or the AI key is missing, it asks the short setup questions (hidden
   input). Invalid values are reported clearly before anything starts.
4. It checks that the port (default 8501) is free and that HASHBOT is not
   already running. If it is already running, it prints the URL and exits
   without starting a duplicate.
5. It starts the background worker and the Streamlit web app, waits until the
   app answers, prints the URL and admin status (never keys or passwords) and
   opens your browser. Logs go to `.hashbot\logs\app.log` and
   `.hashbot\logs\worker.log`.
6. Pressing **Ctrl+C** stops the web app and the worker together. At the end
   `START_HASHBOT.bat` prints `[HASHBOT] HASHBOT stopped.` or
   `[HASHBOT] HASHBOT stopped with an error (code N).` and waits for a key press
   so you can read it.

It is safe to run repeatedly: an existing good `.venv` is reused, installed
dependencies are not reinstalled, an existing `.env` is not overwritten, and a
running instance is not started twice. Clear error messages are printed for
missing/old Python, a failed `.venv` creation, a failed dependency install, an
invalid `.env`, a busy port or an app that exits during startup. Set
`HASHBOT_NO_PAUSE=1` to suppress the final key-press pause. The original
`start.bat`, `stop.bat` and `start.sh` / `stop.sh` are still present and work as
before.

---

## 12. Admin vs User Permissions

### Pages by role

| Page | ADMIN | USER | What it does |
|---|:---:|:---:|---|
| **Admin Dashboard** | ✅ (default) | - | Platform overview: accounts, key status counts, today's HASHBOT telemetry, providers, worker/database health, recent events |
| **Dashboard** | - | ✅ (default) | The user's own key status, own usage today, own pending approvals, own Google connection, own recent requests |
| **Chat** | ✅ | ✅ | Talk to HASHBOT; approval cards appear inline; uses the account's own key (or admin fallback) |
| **Tasks** | ✅ | ✅ | Read-only view of the task sheet through the account's own Google connection |
| **Approvals** | ✅ | ✅ | Pending / approved / rejected / expired actions for that account |
| **Replies** | ✅ | ✅ | Replies to that account's sent email and what HASHBOT decided (needs its own key) |
| **My API Configuration** | ✅ | ✅ | Save, test, update and remove that account's own Gemini / Claude keys |
| **Settings** | ✅ | ✅ | ADMIN: app-wide provider/model/rate limits/caps/shared sheet/calendar plus own preferences. USER: only their own timezone, hours, email, inbox and reply preferences |
| **Activity Log** | ✅ | - | Tool calls and security events across accounts, secrets scrubbed |
| **Environment & APIs** | ✅ | - | Application `.env`/Settings status, masked secrets, connection tests |
| **Users** | ✅ | - | Accounts, role, status, Google connection, disable / re-enable, revoke sessions, permanent removal |
| **Admin API Management** | ✅ | - | Providers and app config, rate limits, usage analytics, requests and errors, per-account usage, system health, recent events |

The router (`app.py`) builds navigation from the single policy in
`hashbot/auth/policy.py`, and every page repeats the role check through
`hashbot.ui.page(...)`. Requesting an admin page URL directly as a USER fails
with an access error even if the sidebar were bypassed.

### How the single administrator works

* The only account allowed to hold ADMIN is the one matching
  `HASHBOT_ADMIN_EMAIL` with a verified admin password
  (`HASHBOT_ADMIN_PASSWORD_HASH`, or the discouraged plaintext fallback).
* On a successful admin password sign-in, HASHBOT creates or promotes that
  account to ADMIN, re-activates it and demotes any other row marked ADMIN to
  USER. Until the administrator signs in for the first time, no admin row needs
  to exist.
* Registration (`Create account`) always creates USER and cannot be told to
  create an ADMIN. Registering the admin email returns the same generic
  "already exists" message as any duplicate.
* Google sign-in never grants ADMIN. It refuses the configured admin email,
  existing email+password accounts, and any non-USER row with a generic "use
  email and password sign-in instead" message.
* Any USER row edited to ADMIN by hand is demoted back to USER at its next
  password sign-in and can never obtain an admin session.
* The admin account cannot be disabled or removed, and there is no screen that
  lets anyone change a role.

### What the administrator can and cannot do

**Can:** manage accounts (disable/re-enable, revoke sessions, permanently remove
a non-admin account and all of its data); change application-wide settings and
HASHBOT rate limits; view activity, environment checks and HASHBOT usage
telemetry for all accounts; configure the shared task sheet and calendar
targets; use their own personal API keys.

**Cannot:** open another user's conversations, messages, notes, reminders,
approvals, replies, sent email records or Google connection; see or decrypt
another account's personal API key; see even the last-four hint of another
account's key (admin screens show only configured/status); use another account's
key for their own requests; remove or disable the administrator account.

### What a USER can and cannot do

**Can:** use their own dashboard, chat, tasks, approvals, replies, settings
preferences and personal API configuration; connect their own Google account;
remove their own keys.

**Cannot:** open any ADMIN-only page or admin API; change app-wide settings,
provider/model selection, rate limits or shared sheet/calendar targets; read or
use another account's keys, usage, chats, emails or Google login; see the
activity log or admin dashboards. All of these are rejected on the server on
every request, not merely hidden in the interface.

---

## 13. Troubleshooting

| What you see | What it means / how to fix it |
|---|---|
| `Python 3.11 or newer was not found` | Install Python 3.11+ from <https://www.python.org/downloads/> and tick **Add python.exe to PATH**. Close and reopen the terminal, then run `START_HASHBOT.bat` or `run.bat` again. On Debian/Ubuntu also install `python3-venv`. |
| Start seems stuck on `Installing Python dependencies…` | First-time download on a slow connection. Progress lines keep appearing; later starts skip it. |
| `Dependency installation failed` | Check internet/proxy/firewall. Manual: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. |
| `HASHBOT cannot start yet` and `GEMINI_API_KEY is not set` | Put an app-level key in `.env` with `run.bat setup` (macOS/Linux: `./start.sh setup`). Free key: <https://aistudio.google.com/apikey>. |
| Setup says `needs an interactive terminal` | Run `run.bat setup` in a normal terminal window, not from a script or piped input. |
| `Port 8501 is already in use` | Close the program using it or start on another port: `run.bat --port 8502`. |
| `HASHBOT is already running at http://localhost:8501` | Normal: only one copy runs at a time. Open the URL, or stop it first with `run.bat stop`. |
| `the web app exited during startup` / `did not answer within 75 seconds` | Read the log lines shown and `.hashbot\logs\app.log`. Usually an invalid `.env` value or a port conflict. |
| `WARNING: the background worker stopped` | Chat still works, but reminders/briefings/replies are paused. Check `.hashbot\logs\worker.log`, then restart HASHBOT. |
| `start.sh: Permission denied` | Run `chmod +x start.sh stop.sh` once. |
| `$'\r': command not found` in `start.sh` | The file got Windows line endings. Run `sed -i 's/\r$//' start.sh stop.sh` or re-clone. |
| Chat says "Your own API key is needed" or "No usable AI key" | You are signed in as a USER without a personal key for the selected provider. Open **My API Configuration**, paste your own Gemini or Claude key, **Save key**, then **Test Connection**. A USER never uses the `.env` key. |
| `Test Connection` fails with a rejected key | Copy the entire key again (no spaces or line breaks), make sure it belongs to the chosen provider and is not revoked. For Anthropic check the key starts with `sk-ant-`; for Gemini it usually starts with `AIza` or `AQ.`. |
| `Test Connection` says model not found | The provider does not offer the configured model for that key/project. Ask the administrator to check `GEMINI_MODEL` / `ANTHROPIC_MODEL` on Settings. |
| `Test Connection` says quota used up / rate limited (HTTP 429) | The provider is limiting that key or the Anthropic account needs credit. Wait and retry, or check your plan/billing in the provider console. |
| `Test Connection` times out or cannot reach the provider | Check the internet connection, then test again. |
| `Your saved ... key cannot be decrypted` | `HASHBOT_TOKEN_ENCRYPTION_KEY` changed or the stored ciphertext was damaged. Keep the original key in `.env` if possible; otherwise open **My API Configuration**, remove the saved key and save it again. |
| `The key could not be encrypted` | `HASHBOT_TOKEN_ENCRYPTION_KEY` is missing or malformed. Generate a valid Fernet key with `python -m hashbot.auth.cli generate-key`, put it in `.env`, restart, and save keys again. |
| `The email or password is incorrect.` | Generic sign-in failure - wrong email or password, or the account does not exist. Check `.env` admin email/password if you are the administrator. |
| `Too many failed sign-in attempts` / `Too many sign-up attempts` | Built-in throttling after repeated failures. Wait for the window to pass, then try again. |
| `This account cannot sign in with Google. Use email and password sign-in instead.` | The email is the configured admin email, an email+password account, or a non-USER row. Use the **Sign in** tab with email and password. |
| `An account with this email already exists. Try signing in instead.` | You already registered (or tried the admin email). Use **Sign in**. Password reset is not offered; the administrator can remove the account on **Users** so it can be created again. |
| `You have reached the HASHBOT limit of N AI request(s) per minute / day` | HASHBOT's own per-account rate limit blocked the request. Wait, or ask the administrator to raise **Admin API Management → Rate limits** or `LLM_REQUESTS_PER_MINUTE` / `LLM_DAILY_REQUEST_LIMIT`. Connection tests and blocked attempts do not count. |
| Provider quotas or billing show `Not available` | Expected. Provider APIs do not give HASHBOT provider-side quota or billing data, so HASHBOT never estimates or fabricates it. Check the provider's own console. |
| No Admin Dashboard after signing in | You signed in as a USER, or `.env` has no/incorrect `HASHBOT_ADMIN_EMAIL`/password. Configure them with the wizard, restart, and sign in on the **Sign in** tab with that email and password. |
| Added my Google account to `.env` but Tasks/Replies still off | Each person connects their own Google account on **Settings → Google account**. Inbox reading also needs `ENABLE_GMAIL_READ=true` and the Gmail read scope granted. |
| `invalid_grant` / "Reconnect Google" | Google login expired or was revoked. If the OAuth app is in **Testing**, refresh tokens expire after 7 days - switch it to **In production**, then **Disconnect Google → Connect Google** on Settings. |
| `database is locked` | A stray app or worker is writing. Run `run.bat stop` (or `stop.bat`), then start again. |
| Edited `.env` but nothing changed | Restart HASHBOT - `.env` is read at start by both the app and the worker. Values saved on Settings / Rate limits pages apply without a restart. |

More detail: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) and Google setup
in [docs/GOOGLE_CLOUD_SETUP.md](docs/GOOGLE_CLOUD_SETUP.md).

---

## 14. Security Notes

**Roles and sessions**

* Exactly two roles exist, ADMIN and USER, and only the configured
  `HASHBOT_ADMIN_EMAIL` with a verified admin password can hold ADMIN. Role is
  always read from the server-side database row for the session token; nothing
  in the browser, request body, query string or local storage can promote an
  account.
* Sessions are random server-side tokens stored in `user_sessions` and kept only
  in the server-side Streamlit session state. They expire after
  `HASHBOT_SESSION_HOURS` or on **Log out**; disabling an account or revoking
  sessions invalidates them. Roles, account status and keys are re-read from
  the database on every page run.
* Page access is checked twice: the router only registers allowed pages, and
  each page calls `ui.page(...)` → `require_page(role, key)`. Admin data APIs
  (`AdminApi`) repeat the check against the database on every method call.
* Failed sign-ins are rate-limited and use one generic message. Admin-only
  service methods call `require_admin`.
* CSRF/XSRF protection and localhost binding come from `.streamlit/config.toml`
  and Streamlit. Do not expose the app to the public internet without HTTPS, a
  reverse proxy and your own hardening review.

**Passwords**

* User passwords and admin passwords are hashed with Argon2id
  (`argon2-cffi`). The admin hash lives only in `.env`; the plaintext fallback
  `HASHBOT_ADMIN_PASSWORD` is discouraged and only read when no hash is set.
* User registration requires at least 12 characters and rejects passwords that
  are only whitespace. Password hashes are stored in a separate
  `user_credentials` table (Google-only accounts have none) and are never
  displayed or logged.
* There is no forgot-password email flow and no remember-me cookie. Account
  removal by the administrator is the only reset path.

**Personal API keys**

* Stored only as Fernet ciphertext in `api_credentials`, keyed by
  `(user_id, provider)`, using `HASHBOT_TOKEN_ENCRYPTION_KEY` or the local
  `.hashbot_token_key` file (chmod 600 where supported). The database never
  contains the plain key.
* Every read filters by `user_id`. An account cannot read, test or use another
  account's key, and a USER never falls back to `.env` or another account.
* The full key is never returned to the frontend after saving, never put in a
  URL or browser storage, never written to logs/audit rows, and is cleared from
  the input after save/test. Only the owner sees the last-four hint. Admin
  screens show only configured/status and never key values or hints.
* Error messages from connection tests are written by HASHBOT and never echo
  the key; `api_usage` additionally redacts key-shaped strings before storing
  any error text.
* Connection tests are recorded with `source='connection_test'` and excluded
  from limits; blocked attempts are `status='rate_limited'` and excluded too.
* A missing or undecryptable personal key stops that user's AI calls with an
  actionable message instead of silently using another credential.

**Data isolation**

* Every repository query for chats, messages, approvals, notes, reminders,
  replies, sent emails and audit rows is scoped by `user_id`. Google OAuth tokens
  are per user and Fernet-encrypted.
* The administrator can see account metadata, key connection status and
  HASHBOT's cross-account usage/audit summaries, but not another user's
  conversations, emails, notes, Google tokens or personal keys/hints.
* Permanently removing a non-admin account deletes its user row and all
  user-scoped rows (credentials, API keys and usage, OAuth tokens, sessions,
  settings, notes, reminders, approvals, emails, replies, audit rows). The admin
  account can never be removed or disabled. The action is recorded in the audit
  log as `admin.user_deleted`.

**Monitoring honesty**

* Admin telemetry comes only from `api_usage`, HASHBOT's own record of requests
  it sent. Token counts are what the provider returned in responses, not
  billing. Provider-side quotas, RPM/RPD/TPM limits, billing, spend and
  provider-reported history are shown as **"Not available"** - they are never
  guessed or fabricated.
* HASHBOT-enforced limits (`LLM_REQUESTS_PER_MINUTE`,
  `LLM_DAILY_REQUEST_LIMIT`) are labelled as HASHBOT limits, distinct from the
  provider's own quotas. They are read fresh from the database on every call.

**Secrets and repository hygiene**

* `.env`, `credentials.json`, `token.json`, `.hashbot_token_key`, `.venv/`,
  `hashbot.db*` and `.hashbot/` are gitignored and must never be committed,
  shared or pasted into chat. `.env.example` contains placeholders only.
* Rotate provider keys in the provider console if a key is exposed, then save a
  new key on My API Configuration. Back up `HASHBOT_TOKEN_ENCRYPTION_KEY`
  securely: losing it makes stored tokens and personal keys unreadable.
* Approval cards freeze arguments at creation time; only a human click runs a
  HIGH-risk action; expired cards cannot run.
* Gmail inbox reading is off by default and asks for the extra `gmail.readonly`
  scope only when enabled. Request the smallest Google scopes you need.

**Known limitations (documented honestly)**

* This is a local single-machine app (SQLite, localhost). It is not hardened for
  multi-server deployment, and it has no MFA, SSO, password-reset email or
  external secrets manager.
* Google sign-in requires your own Google Cloud OAuth client; without it the
  button shows as unavailable and email + password sign-in still works.
* Gemini's free tier may use your content to improve Google's products; the
  paid tier opts out. Anthropic API usage is billed separately from a Claude
  subscription.
* Automated tests do not make live calls to Gemini, Anthropic or Google; those
  connection tests are real when you click them in the app with your own keys.
