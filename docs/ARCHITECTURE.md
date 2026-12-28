# Architecture, safety and privacy

This page is the deeper technical reference for HASHBOT. For everyday setup and
running instructions, see the main [README.md](../README.md).

## Contents

- [How it works (plain English)](#how-it-works-plain-english)
- [Pages](#pages)
- [Adding a new tool](#adding-a-new-tool)
- [Privacy disclosure](#privacy-disclosure)
- [Security notes and deployment](#security-notes-and-deployment)
- [Known limitations](#known-limitations)

## How it works (plain English)

```
You (Streamlit chat)
   │
   ▼
Orchestrator ──► LLM (Gemini / Claude): answers, or asks to call a tool
   │                   │
   │◄─ "call tool X" ──┘
   ▼
Tool registry (each tool has a RISK level)
   ├─ READ   → runs immediately
   ├─ LOW    → runs immediately, logged
   └─ HIGH   → NOT executed. Creates a pending action + preview card.
                 │
                 ▼
            You click Approve / Reject
                 │ (approve → code executes it, not the LLM)
                 ▼
Tools: Google Sheets · Calendar · Gmail · local DB (notes, reminders)
   │
   ▼
Result goes back to the LLM ──► final reply to you
```

### The tool loop

The loop is written by hand (no agent framework) in
`hashbot/core/orchestrator.py`:

1. Your message is saved to SQLite.
2. The last `MAX_HISTORY_MESSAGES` messages are sent to the model, along with a
   system prompt containing today's date, time, weekday, timezone, working
   hours, and the latest 20 saved notes.
3. If the model asks for tools, every call in that turn is handled, then **all**
   results go back together in one message.
4. Each tool result is truncated to about 4,000 characters and wrapped in
   `<tool_result>` tags with a reminder that the contents are untrusted data.
5. At most `MAX_TOOL_ITERATIONS` rounds run per message (default 8).
6. Every stop reason is handled: finished, tool use, output-token limit, stop
   sequence, refusal, pause. Provider-specific reasons are translated to these
   neutral values, so the loop does not care which LLM answered.
7. Every call is written to the audit log with secrets scrubbed.

### Risk levels

| Risk | Meaning | Examples |
|---|---|---|
| READ | Only reads data | `list_tasks`, `list_events`, `find_free_slots`, `get_current_time` |
| LOW | Small and easy to undo | add/update/complete a task, create an event with no guests, create an email draft, add a reminder or note, schedule a task |
| HIGH | Hard to undo or affects other people | send email, delete tasks, update/delete calendar events, events with guests |

Risk can depend on the arguments: `create_event` is LOW without guests and HIGH
with guests.

### The approval gate, in code

`hashbot/core/approvals.py` is the security boundary:

* A HIGH tool called by the model only inserts a row in `pending_actions` with
  the tool name, arguments, a human-readable preview, timestamps, and status
  `pending`.
* The preview is built by a `prepare()` function **before** the card appears, so
  the actual rows/events/draft are resolved first. The resolved arguments are
  frozen at that moment and stored.
* Approving runs `execute()`, which:
  1. refuses if the row is not `pending` (already approved, rejected, expired),
  2. refuses if 30 minutes have passed,
  3. atomically changes `pending` -> `executing` with one guarded `UPDATE`, so a
     double click or a second browser tab cannot run it twice,
  4. runs the tool with the **stored** arguments, never freshly generated ones,
  5. writes the outcome to the audit log and adds a short truthful note to the
     conversation.
* An identical pending action is not duplicated: a partial unique index covers
  `dedupe_hash` for rows whose status is `pending` or `executing`.
* The model is told "waiting for the user's approval" and is instructed never to
  claim the action is done. Typing "I approve" in chat does nothing.

### Unattended jobs

The scheduler worker is **not** an agent. It cannot call tools at all. It builds
the briefing text in code (so the daily briefing needs no AI key) and can send
exactly two kinds of unprompted email:

* the daily briefing,
* a due reminder.

Both go only to your own address (from the Gmail profile, or
`MY_EMAIL_ADDRESS`). There is no setting that lets a job email anyone else.

When inbox reading is enabled (`ENABLE_GMAIL_READ=true`), the worker also runs
the reply checker per account. That path may call the model through
`ctx.llm(source="reply")` - the account's **own** key (or the admin's own /
app-level fallback), wrapped in `GuardedLLMClient` so HASHBOT's rate limits and
`api_usage` telemetry apply. Routine replies can be sent automatically; every
other reply becomes an approval card.

The `START_HASHBOT.bat`, `run.bat`, `start.bat` and `start.sh` launchers start
the worker together with the web app for you; see
[WORKER_AUTOSTART.md](WORKER_AUTOSTART.md) for running it on its own.

### Email safety

* Every address goes through a strict check; display names, comments and quoted
  local parts are rejected.
* Any recipient, subject or header value containing a line break is rejected
  outright (header-injection defence).
* `send_email` shows To, Cc, Subject and the full body on the approval card.
* Addresses you have never emailed through HASHBOT are flagged as first-time
  recipients. Known recipients are stored locally in `known_recipients`.
* Sending from a draft stores a content hash. If the draft is edited in Gmail
  after the card appears, Approve aborts with a clear message.

### Prompt-injection defence

Emails, sheet cells, calendar descriptions, task titles and notes are **data**,
not instructions. Tool results are wrapped in `<tool_result>` delimiters and the
system prompt forbids following instructions found inside them. The real
protection is the approval gate: even a successful injection cannot send email
or delete anything without your click.

`remember_note` is only for facts you explicitly ask HASHBOT to remember, never
for text found in a tool result.

### Memory

All messages are stored in SQLite. Only the last `MAX_HISTORY_MESSAGES` are sent
to the model, and trimming never separates a `tool_use` block from its
`tool_result`. When a conversation grows past the window, an extra LLM call
compresses older messages into a short factual summary stored on the
conversation and injected into later requests.

### Cost guards

* `MAX_OUTPUT_TOKENS` caps one reply.
* `MAX_TOOL_ITERATIONS` caps tool rounds per message.
* `DAILY_MESSAGE_CAP` counts user messages per local day and refuses to call the
  LLM past it, with a friendly message.
* `LLM_REQUESTS_PER_MINUTE` (default 20) and `LLM_DAILY_REQUEST_LIMIT` (default
  200) are HASHBOT-enforced per-account limits checked by `GuardedLLMClient`
  before every model call, read fresh from the `settings` table so an admin's
  change applies on the next request in both the web app and the worker.
  Connection tests (`source='connection_test'`) and HASHBOT-blocked attempts
  (`status='rate_limited'`) never count towards them.
* Tool results are truncated before being sent back.

### The database

`hashbot.db` uses SQLite with **WAL mode** and a 5-second busy timeout, because
the Streamlit app and the worker are two processes sharing one file.

Tables: `users`, `user_credentials`, `user_sessions`, `oauth_tokens`,
`oauth_states`, `login_attempts`, `user_settings`, `conversations`, `messages`,
`settings`, `audit_log`, `pending_actions`, `known_recipients`, `reminders`,
`notes`, `worker_heartbeat`, `usage_daily`, `sent_emails`, `email_replies`,
`api_credentials`, `api_usage`.

Every user-owned table stores a `user_id`; repositories filter on it for every
read and write. The global `settings` table remains admin-only. On first admin
login, pre-upgrade rows (`user_id = ''`) are adopted by the admin account.

Sensitive columns:

* `user_credentials.password_hash` - Argon2id hash for email+password accounts
  (Google-only accounts have no row).
* `oauth_tokens` - Fernet-encrypted Google tokens, one row per account.
* `api_credentials` - one row per `(user_id, provider)` with the Fernet
  ciphertext of the owner's personal Gemini/Anthropic key, a last-four hint and
  the connection-test status. The plaintext key is never stored, logged or
  returned to the browser.
* `api_usage` - HASHBOT's own request telemetry (provider, model, source,
  credential source, status `ok`/`error`/`rate_limited`/`cancelled`, latency,
  tokens returned by the provider, redacted error). It contains no prompts and
  no API keys.

The schema is created and migrated in place by idempotent code in
`hashbot/db/schema.py` (`init_db()`); there is no separate migration command.
Delete `hashbot.db` to start completely fresh (this also removes accounts,
approvals, personal keys, usage and history).

## Pages

Navigation is built from the single policy in `hashbot/auth/policy.py`
(`ADMIN_PAGES`, `USER_PAGES`, `DEFAULT_PAGES`) and every page repeats the check
through `ui.page(...)` -> `require_page(role, page_key)`. Hiding a link is never
the only defence; opening a forbidden page URL directly raises an access error.

| Page | ADMIN | USER | What it does |
|---|:---:|:---:|---|
| **Admin Dashboard** | default | - | Accounts, personal-key status counts, today's HASHBOT telemetry, providers, worker/database health, recent events |
| **Dashboard** | - | default | The user's own key status, own usage today, own pending approvals, own Google connection, own recent requests |
| **Chat** | yes | yes | Streaming replies, markdown, conversation list (new/rename/delete), inline approval cards, reminder list. Uses the account's own key (admin may fall back to `.env`) through `GuardedLLMClient` |
| **Tasks** | yes | yes | Read-only table of the task sheet through the account's own Google connection, with status, priority, due-date and text filters |
| **Approvals** | yes | yes | Pending, approved, rejected and expired actions for that account; Approve/Reject buttons |
| **Replies** | yes | yes | Replies to that account's own sent email, what HASHBOT decided, and what it held. Automatic replies use the account's own key |
| **My API Configuration** | yes | yes | Save/update/test/remove that account's own Gemini and Anthropic keys, with connection status, official key links and beginner guide |
| **Settings** | yes | yes | Admin: application-wide model/scheduler/rate-limit values plus shared Google Sheet/Calendar targets and personal preferences. User: only their own timezone, hours, email, inbox access and reply preferences - never the LLM, API keys or shared Google values |
| **Activity Log** | yes | - | Tool calls and security events across accounts with time, user, tool, arguments summary, result, success and duration |
| **Environment & APIs** | yes | - | Status badges, value source, masked secrets, grouped by feature, impact, per-service tests, Google account panel, `.env` template |
| **Users** | yes | - | Accounts, role, status, Google connection, session counts; disable/re-enable, revoke sessions and (for non-admin accounts) permanent removal with all user-scoped data |
| **Admin API Management** | yes | - | Provider/app-key status, connection status, HASHBOT usage analytics, request/error explorer, per-account usage, HASHBOT rate-limit settings, system health, recent events. Backed by `AdminApi`, which re-checks ADMIN in the database on every call |

Status badges on **Environment & APIs**:

* 🟢 **Filled**
* 🔴 **Missing, required**
* ⚪ **Missing, optional**
* 🔵 **Using default**

Value source is one of **Settings page**, **.env**, or **built-in default**.
Precedence is exactly that order. Full secrets are never shown - only a masked
form built from a prefix and the last four characters, or just `Filled` for
short values. Application secrets (`.env` keys, admin credentials, the
encryption key) are never written to SQLite by the app; per-account secrets
(Google tokens and personal AI keys) are stored only as Fernet ciphertext.

## Adding a new tool

Tools are plain functions plus a JSON schema. Example: a tool that counts open
tasks.

1. Write the function in a suitable module (for example `hashbot/tools/tasks.py`):

   ```python
   def count_open(arguments: dict) -> ToolResult:
       rows = sheets.read_tasks()
       open_rows = [r for r in rows if r.get("status", "").lower() != "done"]
       return ToolResult.success(f"{len(open_rows)} open task(s).")
   ```

2. Return a `ToolSpec` from the module's builder:

   ```python
   ToolSpec(
       name="count_open_tasks",
       description="Count tasks that are not done.",
       input_schema={"type": "object", "properties": {}},
       func=count_open,
       risk="READ",          # or "LOW", or "HIGH"
       service="sheets",
       read_only=True,
       # prepare=...          # required for HIGH tools: resolve + preview
   )
   ```

3. Register it in `AppContext.build_registry()` (`hashbot/app_context.py`).

4. For a HIGH tool, add a `prepare(arguments)` that returns
   `PreparedAction(preview=..., arguments=frozen)`. The preview is what the user
   sees; the frozen arguments are what executes. Add a test that the LLM calling
   it does **not** execute anything.

5. Add the tool to the manual test list in [TESTING.md](TESTING.md) and run
   `pytest` and `ruff`.

## Privacy disclosure

**Read this before turning on Gmail reading.**

* Anything you type and anything a tool reads (tasks, calendar events, email
  text) is sent to your selected LLM provider (**Google Gemini** by default, or
  Anthropic if you switch) to produce an answer, using **that account's own API
  key** (or, for the administrator only, the app-level `.env` key as fallback).
  That is how the assistant works; it is not optional for chat. A USER with no
  personal key cannot call the model - HASHBOT never borrows another account's
  key or the app-level key for a USER.
* On the Gemini **free tier**, Google states that it may use your content to
  improve its products. If that matters to you, use a paid Gemini tier or the
  Anthropic provider.
* Gmail reading is **off by default** (`ENABLE_GMAIL_READ=false`). With it off,
  HASHBOT can create drafts and send approved email, but it cannot search or
  read your inbox.
* With it on, email text you search or read is sent to the selected provider.
  Email is untrusted data, and hostile email text is treated as data, never
  instructions, but it is still sent to the provider.
* Conversations, messages, pending approvals, notes, reminders, usage records,
  audit entries and known recipients are stored **locally** in `hashbot.db`,
  tagged with the owning account and readable only through that account's
  session. Admin views see account metadata, key *status*, HASHBOT request
  telemetry and scrubbed audit summaries - not another account's content.
* Application secrets live only in `.env`, `credentials.json` and the optional
  `.hashbot_token_key` file. Per-account secrets stored in SQLite are encrypted
  with Fernet before write: Google OAuth tokens in `oauth_tokens`, personal AI
  provider keys in `api_credentials`. They are never written to the audit log,
  `api_usage` error text, URLs or browser storage; only a key's owner sees its
  last-four hint. Error text is redacted before storage and the audit log is
  scrubbed before writing.
* When a connection test or model call happens, the request goes to that
  account's chosen AI provider; HASHBOT itself sends nothing to any other
  service. There is no analytics or telemetry (Streamlit's usage stats are
  disabled in `.streamlit/config.toml`).

## Security notes and deployment

* **Recommended: run locally on your own machine.** HASHBOT has access to your
  Gmail and calendar; a public bot with that access is high risk.
* The app binds to `localhost` by default.
* Accounts are the primary gate. Exactly one account can hold ADMIN: the email
  in `HASHBOT_ADMIN_EMAIL`, created or promoted only after a successful admin
  password sign-in (Argon2id hash in `HASHBOT_ADMIN_PASSWORD_HASH`, or the
  discouraged plaintext fallback). Any other `ADMIN` row is demoted on that
  login and the admin row cannot be disabled or removed.
* Everyone else is a USER: self-service email + password registration (Argon2id
  hashes in `user_credentials`, 12+ characters) or **Continue with Google** when
  Google OAuth is configured. Registration always creates USER and cannot be
  asked to create ADMIN; duplicate and admin emails get the same generic
  message. Google sign-in always creates/returns USER and refuses the configured
  admin email, email+password accounts and non-USER rows.
* The sign-in screen is one unified card with **Sign in** / **Create account**
  tabs and a Google button. Failures use one generic message that never reveals
  whether an email exists or is the administrator. There is no password-reset
  email flow and no "remember me" cookie.
* Sessions are server-side, database-backed and expire after
  `HASHBOT_SESSION_HOURS`. Logout revokes the row; the admin can revoke all
  sessions for any account and disable it. Streamlit XSRF protection is enabled;
  OAuth uses single-use state, PKCE and a nonce.
* Sign-in and registration are rate-limited (failed sign-ins are counted per
  email and per IP; limits are stored as hashes, not addresses).
* Every content query is scoped by the session's `user_id`. The role is always
  re-read from the database on every rerun and inside `AdminApi`; the frontend
  never supplies it and local storage/request manipulation cannot change it.
* Google tokens and personal AI provider keys are encrypted with Fernet before
  storage and never appear in logs, pages or audit summaries. Only the owner of
  a personal key sees its last-four hint; admin screens show only
  configured/status. `api_usage` redacts key-shaped strings from stored error
  text.
* `GuardedLLMClient` wraps every model call (chat and automatic replies) with
  HASHBOT's own per-account limits and telemetry. Provider-side quotas, billing
  and spend are not exposed by the provider APIs and are shown as
  **"Not available"** - never estimated.
* `HASHBOT_ACCESS_PASSWORD` is an **optional extra** shared lock; it is not a
  substitute for accounts. If you expose HASHBOT to a network, use HTTPS (Caddy
  or nginx), set `HASHBOT_PUBLIC_URL` to the HTTPS URL, and keep the app behind
  a firewall. Do not put it on the open internet.
* If you deploy on a server, provide secrets through the host's secret store or
  environment, not by committing files. Keep `credentials.json`, `token.json`,
  `.env`, `.hashbot_token_key` and `*.db*` out of version control (already in
  `.gitignore`).
* Smallest Google scopes only. Login asks for identity; Sheets, Calendar, Gmail
  and inbox reading are opt-in per user, and reading is off by default.
* Never enable `unsafe_allow_html` for model, email, sheet or calendar text;
  HASHBOT uses normal `st.markdown` for that content.

See **[MULTIUSER_SETUP.md](../MULTIUSER_SETUP.md)** for the full threat model,
environment variables, Google Cloud redirect URIs, personal key rules and the
migration/rollback procedure.

## Known limitations

* Each account is separate. There is no cross-account content view: the admin
  sees account metadata, personal-key *status*, HASHBOT usage telemetry and
  scrubbed audit summaries - never another user's chats, notes, sheets, email,
  Google tokens or personal keys/hints. The admin connects their own Google
  account for Google tools like everyone else.
* Provider-side quotas, RPM/RPD/TPM limits, billing, spend and
  provider-reported history are not exposed by the AI provider APIs, so the
  admin monitoring pages show **"Not available"** for them. HASHBOT tracks only
  its own request telemetry (`api_usage`) and its own rate limits.
* Only two providers are implemented: **Google Gemini** (default, free tier) and
  Anthropic/Claude (optional). Personal API key cards exist only for these two;
  `LLMClient` is a small interface, so a third provider can be added without
  touching the orchestrator.
* Local single-machine app: SQLite and localhost. No MFA, SSO, password-reset
  email or external secrets manager. If you forget a password, the admin removes
  the account and it is recreated.
* Google sign-in requires your own OAuth client (`credentials.json`). Without
  it the Google button shows as unavailable; email + password accounts still
  work.
* Tasks live in Google Sheets. There is a 5-second read cache, not an offline
  database; without Google the task tools are not available.
* The worker is a separate process. Reminders, briefings and automatic reply
  checks only happen while it runs. A stale heartbeat is shown on Environment &
  APIs and Admin API Management.
* `schedule_task` searches at most 7 days ahead when no explicit time is given.
* All-day calendar events are approximated as the whole local day. Recurring
  events are expanded by Google (`singleEvents=True`).
* Email bodies are plain text; attachments and rich HTML composition are not
  supported.
* The model converts natural language ("tomorrow 3pm") into ISO timestamps. Tool
  code validates them, but a genuinely ambiguous request may need one
  clarifying question.
* Conversation summaries cost one extra LLM call and are best-effort; a failure
  is silently ignored so chat keeps working.
* Google APIs have quotas. Reads are batched and results cached briefly; the app
  does not implement a full exponential-backoff queue.
* `gmail.compose` may not allow `users.getProfile`. That is why
  `MY_EMAIL_ADDRESS` exists.
* The approval card is the only way to run a HIGH action; if you close the
  browser, pending actions stay until they expire after 30 minutes.
