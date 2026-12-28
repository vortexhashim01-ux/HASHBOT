# HASHBOT multi-user setup (one ADMIN + unlimited USER accounts)

This guide covers the two-role HASHBOT platform: a single configured
administrator, normal USER accounts (email + password and, when configured,
Google sign-in), per-account data isolation, encrypted personal AI API keys,
admin monitoring, and the unified sign-in screen.

For the beginner walk-through see [README.md](README.md). Everything here is
real configuration - there is no mock login and no fake Google integration.

---

## 1. What you get

| Area | Behaviour |
|---|---|
| Roles | Exactly two: `ADMIN` and `USER`. Only the configured administrator can ever hold `ADMIN` |
| Account creation | Self-service **Create account** tab (email + password, 12+ chars), or **Continue with Google** when Google OAuth is configured |
| Sign-in | One neutral card with **Sign in** / **Create account** tabs and a Google button. No separate admin tab and no hint of which email is the administrator |
| Admin identity | `HASHBOT_ADMIN_EMAIL` + `HASHBOT_ADMIN_PASSWORD_HASH` (or the discouraged plaintext fallback). On a successful admin password sign-in the row is created/promoted/re-activated and any other `ADMIN` row is demoted |
| Google sign-in | Only for normal USER accounts. Refuses the configured admin email, email+password accounts and any non-USER row with "This account cannot sign in with Google. Use email and password sign-in instead." |
| Personal AI keys | Every account saves and tests its own Gemini / Anthropic key on **My API Configuration**. Fernet-encrypted in `api_credentials`, owner-only |
| Key isolation | A USER uses only their own personal key. No key means an actionable message - never `.env`, never another account's key |
| Reserved password features | No password-reset email flow and no "remember me" cookie. The admin removes and the person re-registers |

**Navigation**

* **ADMIN** (11 pages): Admin Dashboard (default), Chat, Tasks, Approvals,
  Replies, Activity Log, Admin API Management, Environment & APIs, Settings,
  My API Configuration, Users.
* **USER** (7 pages): Dashboard (default), Chat, Tasks, Approvals, Replies,
  Settings, My API Configuration.
* The router only registers allowed pages and every page calls
  `ui.page(...)` -> `require_page(role, page_key)` from `hashbot/auth/policy.py`.
  Opening an admin page URL directly as a USER is refused on the server.
* Admin-only data APIs (`hashbot/apis/monitoring.py`, `AdminApi`) re-read the
  acting account from the database on every call and raise `PermissionError`
  unless it is still an active ADMIN.
* Settings: ADMIN can save application-wide keys plus their own preferences.
  A USER can save only their own keys (`USER_OVERRIDABLE_KEYS`); anything else
  is rejected by `require_setting_keys`.

---

## 2. Environment variables

Add these to `.env` next to `app.py` (copy `.env.example` if needed). Restart
HASHBOT after editing `.env`; values saved on the Settings or Admin API
Management pages apply without a restart.

```ini
# --- Administrator identity (required to sign in as ADMIN) ---
HASHBOT_ADMIN_EMAIL=you@example.com
HASHBOT_ADMIN_PASSWORD_HASH=$argon2id$v=19$m=65536,t=3,p=4$...   # see section 3

# Optional convenience fallback, used only when the hash above is blank.
# Not recommended: it sits in plaintext in .env.
# HASHBOT_ADMIN_PASSWORD=

# --- Google OAuth redirect base (only needed for Google sign-in/tools) ---
# Local:    http://localhost:8501
# Deployed: https://your-domain.example
HASHBOT_PUBLIC_URL=http://localhost:8501

# --- Encrypts Google OAuth tokens AND every personal AI API key at rest ---
HASHBOT_TOKEN_ENCRYPTION_KEY=

# --- Session lifetime, 1-720 hours (default 12) ---
HASHBOT_SESSION_HOURS=12

# --- HASHBOT-enforced AI request limits per account (admin-editable in the UI) ---
LLM_REQUESTS_PER_MINUTE=20
LLM_DAILY_REQUEST_LIMIT=200
```

The app-level provider key (`GEMINI_API_KEY` or `ANTHROPIC_API_KEY`) is still
required to start. It is the administrator's fallback; normal USER accounts
never use it.

If `HASHBOT_TOKEN_ENCRYPTION_KEY` is blank, HASHBOT generates a local
`.hashbot_token_key` file on first use. That is fine for one machine, but on
any deployment set the variable and back it up. **Changing or losing this key
makes existing Google tokens and saved personal API keys unreadable**; affected
users must reconnect Google or remove and re-save their personal key.

`HASHBOT_PUBLIC_URL` is the exact URL people open. HASHBOT appends `/` to form
the Google OAuth redirect URI.

The admin password, its hash, the encryption key and all API keys are secrets.
`.env` values are never written to the database by the app; HASHBOT never
prints them and never shows a full personal key after saving.

---

## 3. Generate the admin password hash and encryption key

Windows PowerShell, from the project folder:

```powershell
# Ask for the password twice (hidden input) and print the .env line.
.\.venv\Scripts\python.exe -m hashbot.auth.cli hash-password

# Print a new Fernet key.
.\.venv\Scripts\python.exe -m hashbot.auth.cli generate-key
```

macOS / Linux:

```bash
./.venv/bin/python -m hashbot.auth.cli hash-password
./.venv/bin/python -m hashbot.auth.cli generate-key
```

Copy the printed `HASHBOT_ADMIN_PASSWORD_HASH=...` line into `.env` with a text
editor (not through PowerShell, which can expand `$` characters). The password
must be at least 12 characters; hashing is Argon2id. A plaintext
`HASHBOT_ADMIN_PASSWORD` is accepted only when the hash is blank and is compared
in constant time - prefer the hash.

The first-run setup wizard (`run.bat` / `START_HASHBOT.bat` / `./start.sh`) can
create both values for you.

---

## 4. Google Cloud OAuth client (optional)

Skip this if nobody needs Google sign-in or Google tools. Email + password
accounts and personal API keys work without it. To use Google at all you need
your own OAuth client `credentials.json` (see
[GOOGLE_CLOUD_SETUP.md](GOOGLE_CLOUD_SETUP.md)).

### 4.1 Project and APIs

1. Open <https://console.cloud.google.com/> and create (or select) a project.
2. **APIs & Services -> Library**: enable **Google Sheets API**, **Google
   Calendar API** and **Gmail API**.

### 4.2 OAuth consent screen

1. **Google Auth Platform -> Branding** (older UI: **OAuth consent screen**):
   app name `HASHBOT`, support and developer email.
2. **Audience / User type**: **External** for normal Gmail accounts;
   **Internal** works for a Google Workspace domain.
3. **Data access**: scopes HASHBOT may request:
   * `openid`, `email`, `profile` (sign-in identity)
   * `https://www.googleapis.com/auth/spreadsheets`
   * `https://www.googleapis.com/auth/calendar.events`
   * `https://www.googleapis.com/auth/gmail.compose`
   * `https://www.googleapis.com/auth/gmail.readonly` (only if inbox reading
     is enabled; off by default)
4. While publishing status is **Testing**, add every Google address that should
   sign in under **Test users**. Google expires refresh tokens after **7 days**
   in Testing mode. Switch **Publishing status** to **In production** for durable
   tokens; you do not need Google verification for your own use, but other
   people may see an "unverified app" warning.

### 4.3 Create the client

**Local install (simplest):** create a **Desktop app** client, download the
JSON, save it as `credentials.json` next to `app.py`, and set
`HASHBOT_PUBLIC_URL=http://localhost:8501`. The loopback redirect
`http://localhost:8501/` is allowed for Desktop clients.

**Deployment (HTTPS):** create a **Web application** client and add exactly
`https://your-domain.example/` (root path, trailing slash) under **Authorised
redirect URIs**. Save the JSON as `credentials.json` and set
`HASHBOT_PUBLIC_URL=https://your-domain.example`. For local testing add
`http://localhost:8501/` too.

The redirect URI is always `{HASHBOT_PUBLIC_URL}/`. `redirect_uri_mismatch`
means the URI Google received does not exactly match one in the client.

### 4.4 Scopes and least privilege

* Google sign-in asks only for `openid email profile`.
* Each account chooses Google tools' permissions on **Settings -> Google
  account**: Sheets, Calendar, Gmail compose (drafts + approved sending), and
  optionally Gmail inbox reading. A user who only wants chat never has to
  connect Google.
* `gmail.readonly` is off by default and must be granted again through
  **Reconnect Google** if enabled later.

---

## 5. First start and migration

You do **not** run a separate migration command. `hashbot/db/schema.py`
(`init_db()`) runs at startup and is idempotent:

* Creates any missing tables and columns, including `user_credentials`,
  `api_credentials` and `api_usage`.
* Adds `user_id` and password-account fields to existing tables where needed.
* Rebuilds composite-key tables so `user_id` is part of the key and recreates
  the partial unique index on active approval cards per account.

**Back up first** (the upgrade edits your database in place):

```powershell
Copy-Item hashbot.db "hashbot.db.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
```

**Existing single-user data.** Rows created before accounts existed have
`user_id = ''`. The **first successful admin login** adopts them: chats,
approvals, reminders, notes, audit rows and usage become the admin's, and an
existing `token.json` (if present) is imported into the admin's encrypted token
row so Sheets/Calendar/Gmail keeps working. Before that first login nobody sees
those rows. New accounts start empty.

---

## 6. Signing in and creating accounts

Open the URL printed by the launcher (default <http://localhost:8501>).

### Administrator

1. Stay on the **Sign in** tab.
2. Enter `HASHBOT_ADMIN_EMAIL` and the admin password.
3. HASHBOT verifies the password against the Argon2id hash, creates or promotes
   the ADMIN row (and demotes any other row marked ADMIN), creates a
   DB-backed session, and opens **Admin Dashboard**.

Wrong password, wrong email, an unconfigured admin and a normal user's wrong
password all return the same generic "The email or password is incorrect."
Repeated failures are throttled.

### Normal USER - email and password

1. Open the **Create account** tab.
2. Optional display name, email, and a password of at least 12 characters
   (typed twice, with show/hide).
3. HASHBOT stores an Argon2id hash in `user_credentials`, creates the row with
   role **USER** (never anything else) and signs the person in to their
   **Dashboard**.
4. If the email already exists - including the configured admin email - the
   message is the same generic "An account with this email already exists. Try
   signing in instead."

### Normal USER - Google sign-in

1. Click **Continue with Google** (active only when OAuth is configured; an
   unconfigured install shows a neutral caption).
2. Choose a Google account and approve the identity scopes.
3. HASHBOT verifies the ID token (audience + nonce), creates or retrieves the
   row with role **USER**, and opens the USER dashboard.
4. To use Google tools, open **Settings -> Google account**, tick the
   permissions needed, and click **Connect Google**.

Google sign-in refuses the configured admin email, email+password accounts and
any non-USER row. It can never create or promote an ADMIN. Disconnecting Google
deletes the encrypted token and best-effort revokes it at Google; the account's
chats and notes are untouched.

### Sessions

Sessions are random server-side tokens; only a SHA-256 hash is stored in
`user_sessions`. They expire after `HASHBOT_SESSION_HOURS`, on **Log out**, or
when an admin revokes sessions / disables the account. There is no "remember
me" cookie and no password-reset email.

---

## 7. Personal AI API keys

Each signed-in account (ADMIN and USER) opens **My API Configuration** in the
sidebar. Only two providers are offered because only these have real
integrations: **Google Gemini** and **Anthropic Claude**.

* Cards show the provider logo, status (not configured / untested / connected /
  failed), a masked key input with show/hide, **Save key**, **Test Connection**,
  remove-with-confirmation, last test message, the official **Get API Key ↗**
  link and a beginner guide:
  * Gemini: <https://aistudio.google.com/app/apikey>
  * Anthropic: <https://platform.claude.com/keys/api-keys>
* **Save key** stores Fernet ciphertext in `api_credentials` keyed by
  `(user_id, provider)`. The full key is never returned to the page, logs, audit
  rows, URLs or browser storage. Only the owner sees a last-four hint.
* **Test Connection** makes one small real provider request. Testing an unsaved
  key never stores it. Tests are recorded in `api_usage` with
  `source='connection_test'` and never count towards limits.
* **Remove saved key** deletes only the caller's row for that provider.
* Audit entries record `apikey.saved` / `apikey.removed` / `apikey.tested`
  without key values or hints, so cross-account admin views (which read audit
  summaries) never receive any part of another account's key.
* Provider errors shown by tests are written by HASHBOT, never raw SDK text;
  `api_usage` additionally redacts key-shaped strings before storing error
  messages.

**How a key is chosen for a request** (`AppContext.resolve_llm_credential()`):

| Account | Resolution |
|---|---|
| USER | 1) own personal key for the selected provider; 2) own personal key for the other supported provider (the UI explains the switch); 3) actionable "add your own key on My API Configuration" error. Never `.env`, never another account's key, even if own key is corrupt |
| ADMIN | 1) own personal key for the selected provider; 2) app-level `.env` key for the selected provider |
| Legacy worker context (`user=None`) | App-level `.env` key, for rows that predate accounts |

Only chat and the automatic email-reply checker call the model. The daily
briefing is built in code from tasks, calendar and reminders and does not use
an AI key.

---

## 8. Admin API management and monitoring

**Admin API Management** (`pages/11_Admin_API_Management.py`) is backed by
`hashbot/apis/monitoring.py` (`AdminApi`), which re-checks the ADMIN role in
the database on every call. It shows:

* Provider cards for Gemini and Anthropic: app-level key configured (yes/no),
  how many personal keys exist, connection-status counts, HASHBOT-tracked usage.
* HASHBOT-tracked analytics from `api_usage`: requests, successes, failures,
  rate-limit blocks, connection tests, tokens returned by the provider,
  latency, by provider/source/day/account.
* Filters over recent requests (ok / error / rate_limited / cancelled / errors)
  with redacted error messages and per-account mapping.
* Per-account usage and personal-key *status only* (configured / status) - never
  a key value and never the last-four hint.
* HASHBOT-enforced rate limits (`LLM_REQUESTS_PER_MINUTE`,
  `LLM_DAILY_REQUEST_LIMIT`) which `GuardedLLMClient` reads fresh from the
  `settings` table before every model call, in both the web app and worker.
* System health (database check, worker heartbeat, configured app-level keys)
  and recent events.

**Honesty boundary:** HASHBOT reports only its own telemetry. Provider-side
quotas, RPM/RPD/TPM limits, billing, spend and provider-reported history are
not exposed by the provider APIs, so they are returned explicitly as
**"Not available"** - never estimated or fabricated.

**Activity and telemetry statuses:** every guarded call is one of `ok`,
`error`, `rate_limited` (HASHBOT's own block) or `cancelled`; connection tests
are `source='connection_test'`. Connection tests and `rate_limited` rows are
excluded from per-account limits.

---

## 9. Security model

| Requirement | How it is implemented |
|---|---|
| Backend RBAC | Role is read from the `users` row for the session on every rerun. The router registers only allowed pages, each page calls `ui.page(...)` -> `require_page`, and `AdminApi` re-verifies the actor from the database on every method |
| Single admin | Only the configured `HASHBOT_ADMIN_EMAIL` with a verified admin password can hold ADMIN (`AuthStore.ensure_single_admin`). Other ADMIN rows are demoted on that login; the admin row cannot be disabled or removed |
| No frontend trust | The browser receives HTML only. No role flag, user id or permission list is read back from the client; the session token lives only in server-side Streamlit session state |
| Password hashing | Argon2id via `argon2-cffi` for admin and user passwords. User hashes live in `user_credentials`; plaintext fallback only applies to the admin and is compared with `hmac.compare_digest` |
| Registration | `register_user` always creates USER; cannot be asked to create ADMIN. Duplicate and admin emails get the same generic message |
| Google sign-in | Always creates/returns USER; refuses configured admin email, password-auth accounts and non-USER rows. Never promotes |
| Session mechanism | 48-byte random token only in server-side session state. SQLite stores its SHA-256 hash, user, expiry, revocation and metadata |
| Session expiry / logout | Absolute expiry (`HASHBOT_SESSION_HOURS`), explicit revoke on logout, admin "revoke sessions", disabled accounts rejected on next request |
| CSRF | Streamlit XSRF protection in `.streamlit/config.toml`; OAuth adds single-use `state` (10 min TTL), PKCE and nonce |
| Rate limiting | Failed sign-ins are counted per hashed email and hashed IP in `login_attempts`; registration is throttled too. HASHBOT LLM limits are separate and labelled as HASHBOT limits |
| OAuth token storage | Fernet-encrypted in `oauth_tokens`, one row per user, never logged or rendered |
| Personal key storage | Fernet-encrypted in `api_credentials`, keyed by `(user_id, provider)`; full key never returned after save; only the owner sees the last-four hint; admins see status only |
| Settings writer | The Settings page and `AuthStore.set_user_settings` call `require_setting_keys(role, ...)`; stale or injected `user_settings` rows for global keys are filtered out on read |
| Data isolation | `Repositories(db, user_id=...)` is built from the verified session; every SELECT/UPDATE/DELETE filters `user_id = ?`; message inserts verify conversation ownership; approval dedupe hashes include the user id |
| Account removal | `AuthService.delete_user` refuses self, the ADMIN row and the configured admin email; otherwise deletes the user and all user-scoped rows and audits `admin.user_deleted` |
| Admin privacy | Admin screens show account metadata, key status and cross-account HASHBOT usage/audit summaries only. Activity summaries never contain password hashes, session tokens, OAuth tokens, API keys or key hints. Admins cannot read another user's chats, notes, sheet contents, emails or Google tokens |
| Monitoring honesty | Provider quotas/billing/spend are shown as "Not available"; token counts are what the provider returned in responses, not billing |

**Deployment notes**

* Use HTTPS. Put Streamlit behind a TLS-terminating proxy, forward
  `X-Forwarded-Proto`, and set `HASHBOT_PUBLIC_URL` to the HTTPS URL.
* Keep one Streamlit process (or sticky sessions): server-side session state is
  per process. The SQLite file and worker must be shared by the deployment.
* Run exactly one scheduler worker (`python -m hashbot.worker`). The launcher
  starts it for you.
* The worker iterates accounts: each user's reminders, briefing and reply poll
  use that user's repositories, encrypted Google credentials and (for replies)
  that user's own AI key through `GuardedLLMClient`.
* `HASHBOT_ACCESS_PASSWORD` is an optional legacy shared lock in front of the
  app, not a role system, and is not needed with accounts enabled.
* Never commit `.env`, `credentials.json`, `token.json`, `.hashbot_token_key`
  or `*.db*` (all are in `.gitignore`).

---

## 10. Verification checklist

Automated (see [TESTING.md](docs/TESTING.md)):

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
```

The suite includes `tests/test_auth.py`, `tests/test_accounts.py`,
`tests/test_user_isolation.py`, `tests/test_api_keys.py` (vault, probes,
guards, credential resolution, admin non-leakage), `tests/test_launchers.py`
(batch launchers, CRLF, no secret echo) and the existing tool/approval/worker
tests.

Manual, in this order:

1. **Admin sign-in** with the configured email and password -> Admin Dashboard
   and sidebar shows **Role: ADMIN**.
2. **Wrong admin password** -> generic error, still signed out.
3. **Create account** with a new email + 12+ char password -> signed in as USER
   on **Dashboard**.
4. As the USER, confirm the sidebar has only Dashboard, Chat, Tasks, Approvals,
   Replies, Settings, My API Configuration.
5. As the USER, open `/admin-dashboard`, `/admin-api`, `/tasks` (allowed, own
   Google only), `/activity-log`, `/environment`, `/users` directly -> each
   admin-only URL is refused.
6. As the USER, open **My API Configuration**; the **Get API Key ↗** link opens
   the official provider page.
7. Save a real key, click **Test Connection** -> result matches the provider
   (Connected or a clear failure); the full key never reappears.
8. Use chat as that USER -> works using that user's own key. Remove the key ->
   chat shows the actionable "add your own key" message, never the `.env` key.
9. Second USER account -> separate chats, notes, approvals, replies, tasks and
   keys; neither sees the other's rows or keys.
10. **Continue with Google** with a normal address -> USER account; with the
    configured admin email -> refused with "use email and password sign-in".
11. **Disconnect Google** -> tools switch off for that user only.
12. Admin opens **Admin API Management** -> provider cards, usage analytics,
    recent requests/errors, per-account usage, rate limits, health and recent
    events appear; provider quotas/billing read **Not available**; no key value
    or hint appears anywhere.
13. Admin changes a rate limit -> the next model call obeys it without restart.
14. Admin opens **Users** -> disable/re-enable, revoke sessions and remove a
    non-admin account; removing deletes that account's data and the admin
    account cannot be removed or disabled.
15. Existing tasks/calendar/approvals/replies/reminders/briefing still work
    for the admin after the first sign-in (legacy data adopted).
16. `START_HASHBOT.bat` double-click starts web app + worker, prints the URL
    and stops both on Ctrl+C; `run.bat stop` frees the port.

---

## 11. Troubleshooting

| Symptom | Fix |
|---|---|
| Generic "The email or password is incorrect." for the admin | Check `HASHBOT_ADMIN_EMAIL` and that the hash matches the password (re-run `hash-password` if unsure), restart HASHBOT |
| No Admin Dashboard after sign-in | You signed in as a USER, or `.env` has no/incorrect admin credentials. Configure them with `run.bat setup`, restart, and use the **Sign in** tab - there is no separate admin tab |
| "This account cannot sign in with Google. Use email and password sign-in instead." | That email is the configured admin, an email+password account, or not a USER row. Use **Sign in** |
| "An account with this email already exists. Try signing in instead." | You already registered (or tried the admin email). Sign in instead; there is no password reset flow - the admin can remove the account on **Users** so it can be created again |
| "Your saved ... key cannot be decrypted" | `HASHBOT_TOKEN_ENCRYPTION_KEY` changed or the ciphertext was damaged. Restore the original key if possible, otherwise remove the key on **My API Configuration** and save it again |
| "The key could not be encrypted" | `HASHBOT_TOKEN_ENCRYPTION_KEY` is missing or malformed. Generate with `python -m hashbot.auth.cli generate-key`, put it in `.env`, restart |
| Chat says "Your own API key is needed" | You are a USER without a personal key. Open **My API Configuration**, save and test your own key. A USER never uses `.env` |
| Test Connection says key rejected / model not found / quota / timeout | Re-copy the whole key for the chosen provider, ask the admin to check the model on Settings, wait for provider quota or check billing, verify internet |
| "You have reached the HASHBOT limit of N AI request(s)..." | HASHBOT's own guard blocked the call. Wait, or the admin can raise **Admin API Management -> Rate limits**. Tests and blocked attempts do not count |
| Provider quotas/billing show "Not available" | Expected - provider APIs do not expose them to HASHBOT |
| "Administrator access required" | That page is ADMIN-only; a USER cannot open it |
| `redirect_uri_mismatch` | Register `{HASHBOT_PUBLIC_URL}/` exactly in the Google client (scheme, host, port, trailing slash) |
| "Google sign-in is not available yet" | `credentials.json` is missing/invalid or has no `client_id`; download the OAuth client JSON again |
| `invalid_grant` / "Reconnect Google" | Token revoked, expired (7 days in Testing mode) or encryption key changed. Disconnect and connect again |
| `HASHBOT_TOKEN_ENCRYPTION_KEY is not a valid Fernet key` | Regenerate with `python -m hashbot.auth.cli generate-key`; existing tokens/keys must be re-saved or reconnected |

More everyday fixes are in [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

---

## 12. Files involved

| File | Purpose |
|---|---|
| `app.py` | Auth router, unified sign-in card, OAuth callback, role-based navigation |
| `hashbot/auth/` | `models`, `passwords`, `crypto`, `store`, `service`, `policy`, `web`, `cli` |
| `hashbot/apis/` | `providers`, `vault`, `probe`, `usage`, `guard`, `monitoring` |
| `hashbot/app_context.py` | Per-account context, credential resolution, guarded LLM client |
| `hashbot/google/oauth.py` | Per-user authorization-code flow, PKCE, encrypted token storage, refresh, revoke |
| `hashbot/db/schema.py` | Schema + idempotent in-place migration |
| `hashbot/db/repositories.py` | User-scoped repositories |
| `hashbot/ui.py` | Page guard, sidebar account, Google connect panel |
| `pages/0_Chat.py` ... `pages/11_Admin_API_Management.py` | Role-specific pages, including dashboards and personal/admin API configuration |
| `hashbot/worker/jobs.py` | Per-user briefing/reminder/reply passes (replies use the guarded own-key client) |
| `tests/test_auth.py`, `tests/test_accounts.py`, `tests/test_user_isolation.py`, `tests/test_api_keys.py`, `tests/test_launchers.py` | Security, isolation, API key, monitoring and launcher regression tests |
