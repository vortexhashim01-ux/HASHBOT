# HASHBOT multi-user setup (ADMIN + USER, Google sign-in)

This guide covers the multi-user upgrade: two roles, a private administrator
login, "Continue with Google" for everyone else, per-user Google accounts, and
strict per-account data isolation.

Everything below is real configuration. There is no mock login and no fake
Google integration.

---

## 1. What changed

| Before | Now |
|---|---|
| One optional app password (`HASHBOT_ACCESS_PASSWORD`) | Accounts and sessions. The old password gate still works if you leave it set |
| One `token.json` for the owner | Each account connects its own Google account; tokens are encrypted in SQLite |
| One shared chat, task sheet, approvals list | Every row carries a `user_id`; repositories only ever query the signed-in user's rows |
| Every page visible to anyone who opened the app | ADMIN sees 8 pages, USER sees 4; the server blocks the rest |
| No roles | `ADMIN` (admin email + password only) and `USER` (Google sign-in only) |

**Role model**

* **ADMIN** - the one email configured in `HASHBOT_ADMIN_EMAIL`, after a correct
  password. Sees Chat, Tasks, Approvals, Activity Log, Environment & APIs,
  Settings, Replies, Users.
* **USER** - created automatically by Google sign-in. Sees Chat, Approvals,
  Replies, Settings. Tasks, Activity Log, Environment & APIs and Users are not
  registered in the router and every one of those page scripts also refuses a
  USER on its own. Settings shows only personal preferences: application-wide
  values (API credentials, LLM provider/model and limits, shared Google Sheet
  and Calendar targets, scheduling and timeouts) are never rendered to a USER
  and cannot be saved by one.

Google sign-in can **never** create an ADMIN, even with the admin email. That
address is explicitly refused on the Google flow and told to use Admin Login.

---

## 2. Environment variables

Add these to `.env` next to `app.py` (copy `.env.example` if you have not
already). Restart Streamlit after changing them.

```ini
# --- Administrator identity (required for Admin Login) ---
HASHBOT_ADMIN_EMAIL=you@example.com
HASHBOT_ADMIN_PASSWORD_HASH=$argon2id$v=19$m=65536,t=3,p=4$...   # see section 3

# Optional convenience fallback, used only when the hash above is empty.
# Not recommended: it sits in plaintext in .env.
# HASHBOT_ADMIN_PASSWORD=

# --- Google OAuth redirect base (required for Google sign-in) ---
# Local:    http://localhost:8501
# Deployed: https://your-domain.example   (HTTPS)
HASHBOT_PUBLIC_URL=http://localhost:8501

# --- Encrypts Google refresh/access tokens at rest ---
# Generate once with section 3. Keep it out of git. If it changes, every user
# must reconnect Google (tokens become unreadable by design).
HASHBOT_TOKEN_ENCRYPTION_KEY=

# --- Session lifetime, 1-720 hours (default 12) ---
HASHBOT_SESSION_HOURS=12
```

If `HASHBOT_TOKEN_ENCRYPTION_KEY` is blank, HASHBOT generates a local key file
`.hashbot_token_key` on first use. That is fine for a single machine, but on any
deployment set the environment variable and back it up: losing it means every
connected Google account must be reauthorised.

`HASHBOT_PUBLIC_URL` is the **exact** URL people open. HASHBOT appends `/` to it
to form the OAuth redirect URI. If it is blank, HASHBOT falls back to the
request's `Host` / `X-Forwarded-Proto` headers, which is fine locally and
fragile behind a proxy.

The admin password, its hash, the encryption key and API keys are secrets:
HASHBOT never writes them to SQLite and never displays them on a page.

---

## 3. Generate the admin password hash and encryption key

Windows PowerShell, from the project folder:

```powershell
# Ask for the password twice (input is hidden) and print the .env line.
.\.venv\Scripts\python.exe -m hashbot.auth.cli hash-password

# Print a new Fernet key.
.\.venv\Scripts\python.exe -m hashbot.auth.cli generate-key
```

macOS / Linux:

```bash
./.venv/bin/python -m hashbot.auth.cli hash-password
./.venv/bin/python -m hashbot.auth.cli generate-key
```

Copy the printed `HASHBOT_ADMIN_PASSWORD_HASH=...` line into `.env`. The password
must be at least 12 characters; hashing is Argon2id (memory-hard, OWASP
baseline parameters). Paste it with a text editor rather than through
PowerShell, because `$` characters can be expanded by the shell.

A plaintext `HASHBOT_ADMIN_PASSWORD` is accepted when the hash is blank and is
compared in constant time. Prefer the hash.

---

## 4. Google Cloud OAuth client

Skip this only if nobody will use Google sign-in or Google tools.

### 4.1 Project and APIs

1. Open <https://console.cloud.google.com/> and create (or select) a project.
2. **APIs & Services -> Library**: enable
   * **Google Sheets API**
   * **Google Calendar API**
   * **Gmail API**

### 4.2 OAuth consent screen

1. **Google Auth Platform -> Branding** (older UI: **OAuth consent screen**).
   App name `HASHBOT`, your support and developer email.
2. **Audience / User type**: **External** for normal Gmail accounts.
   **Internal** works for a Google Workspace domain.
3. **Data access**: add the scopes HASHBOT may request:
   * `openid`, `email`, `profile` (sign-in identity)
   * `https://www.googleapis.com/auth/spreadsheets`
   * `https://www.googleapis.com/auth/calendar.events`
   * `https://www.googleapis.com/auth/gmail.compose`
   * `https://www.googleapis.com/auth/gmail.readonly` (only if inbox reading is enabled)
4. While the publishing status is **Testing**, add every Google address that
   should be able to sign in under **Test users**. Google expires refresh tokens
   after **7 days** in Testing mode, so HASHBOT will ask users to reconnect every
   week. Switch **Publishing status** to **In production** for durable tokens;
   you do not need Google verification for your own use, but outside users may
   see an "unverified app" warning.

### 4.3 Create the client

**Local install (simplest):**

1. **Clients -> Create client**.
2. Application type: **Desktop app**. Create, then **Download JSON**.
3. Save it as `credentials.json` next to `app.py`.
4. Set `HASHBOT_PUBLIC_URL=http://localhost:8501`. The loopback redirect
   `http://localhost:8501/` is allowed for Desktop clients.

**Deployment (HTTPS):**

1. Application type: **Web application**.
2. **Authorised redirect URIs**: add exactly
   `https://your-domain.example/`
   (root path, **with the trailing slash**, no query string).
   For local testing add `http://localhost:8501/` too.
3. Save the JSON as `credentials.json`.
4. Set `HASHBOT_PUBLIC_URL=https://your-domain.example` (no trailing slash
   needed; it is normalised).

The redirect URI is always `{HASHBOT_PUBLIC_URL}/`, because the app is one
Streamlit root and finishes the OAuth callback there. If Streamlit is served
under a sub-path, put that path in `HASHBOT_PUBLIC_URL` **and** register
`https://host/subpath/`; serving HASHBOT at a dedicated domain root is simpler.

Common error: **`redirect_uri_mismatch`** means the URI Google received does not
exactly match one in the client. Check scheme, host, port, path and trailing
slash.

### 4.4 Scopes and least privilege

* Login asks only for `openid email profile`.
* After login, each user chooses which Google permissions to grant on
  **Settings -> Google account**: Sheets, Calendar, Gmail compose (drafts +
  approved sending), and optionally Gmail inbox reading.
* Nothing is requested at login beyond identity. A user who only wants chat
  never has to connect Google at all.
* `gmail.readonly` is off by default and must be granted again if the box is
  ticked later (use **Reconnect Google**).

---

## 5. First start and migration

You do **not** run a separate migration command. `init_db()` runs at startup and
is idempotent:

* Creates `users`, `user_sessions`, `oauth_tokens`, `oauth_states`,
  `login_attempts`, `user_settings`.
* Adds `user_id` to every content table (`conversations`, `messages`,
  `audit_log`, `pending_actions`, `reminders`, `notes`, `sent_emails`,
  `email_replies`).
* Rebuilds the two composite-key tables (`known_recipients`, `usage_daily`) so
  the user is part of the key.
* Recreates the partial unique index on active approval cards so two accounts
  can queue the same action independently.

**Back up first** (the upgrade edits your database in place):

```powershell
Copy-Item hashbot.db "hashbot.db.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
```

macOS / Linux: `cp hashbot.db "hashbot.db.backup-$(date +%Y%m%d-%H%M%S)"`.

**What happens to existing single-user data**

Rows created before the upgrade have `user_id = ''`. They are not visible to any
Google user. The **first successful admin login** adopts them:

* existing chats, approvals, reminders, notes, audit rows and usage become the
  admin's;
* the existing `token.json` (if present) is imported into the admin's encrypted
  token row, so current Sheets/Calendar/Gmail access keeps working;
* the admin sees the old data exactly as before.

Before that first login you can still browse the sign-in page; the old data is
simply unowned. New Google users start with an empty account.

**Rollback**: stop the app, restore the database backup and the pre-upgrade
source backup (`E:\HASHBOT_backup_pre_multiuser_20261116` by default). The old
code ignores the new tables.

---

## 6. Signing in

### Admin

1. Open HASHBOT.
2. Stay on the **Admin login** tab.
3. Enter `HASHBOT_ADMIN_EMAIL` and the password whose hash is in `.env`.
4. The backend verifies the password, creates a DB-backed ADMIN session, and
   the router registers the full dashboard.

Wrong password, wrong email and an unconfigured admin all return the same
"email or password is incorrect" style message; five failures in 15 minutes
throttle that email (and a higher threshold applies per IP).

### User

1. Open HASHBOT -> **Continue with Google**.
2. Choose a Google account and approve the identity scopes.
3. HASHBOT verifies the Google ID token (audience + nonce), creates or retrieves
   the account with role **USER**, and opens the four-page user dashboard.
4. To use Google tools, open **Settings -> Google account**, tick the
   permissions, and click **Connect Google**.

Disconnecting deletes the encrypted token and best-effort revokes it at Google.
The user's HASHBOT chats/notes are untouched, and other users are unaffected.

---

## 7. Security model

| Requirement | How it is implemented |
|---|---|
| Backend RBAC | Role is read from the `users` row for the session on every rerun. The router registers only allowed pages, and each page calls `ui.page(..., admin_only=True)` which stops a USER even when the page script is requested directly |
| No frontend trust | The browser receives HTML only. There is no role flag, user id or permission list in the client that the server reads back |
| Password hashing | Argon2id via `argon2-cffi`; plaintext fallback only if configured, compared with `hmac.compare_digest` |
| Session mechanism | A 48-byte random token lives only in Streamlit server-side session state. SQLite stores its SHA-256 hash, user, expiry, revocation and metadata. The browser never receives the token, so it cannot be replayed from JavaScript, a URL or a cookie |
| Session expiry / logout | Absolute expiry (`HASHBOT_SESSION_HOURS`), explicit revoke on logout, admin "revoke all sessions", and disabled accounts are rejected on the next request |
| CSRF | Streamlit XSRF protection is enabled in `.streamlit/config.toml`; OAuth adds a single-use `state` (10 min TTL) plus PKCE and a nonce check |
| Rate limiting | Failed admin logins are counted per hashed email and per hashed IP in `login_attempts`; old failures are purged |
| OAuth token storage | Fernet-encrypted in `oauth_tokens`, one row per user, never logged, never rendered. Encryption key from env or `.hashbot_token_key` |
| Privilege escalation | Google login always creates USER and refuses the configured admin email or an existing ADMIN row. Changing a role is not exposed to users at all. Admin-only service methods call `require_admin` |
| Settings writer | The Settings page and `AuthStore.set_user_settings` both call `require_setting_keys(role, ...)`, so a USER can only persist personal keys. Stale or injected `user_settings` rows for global keys are filtered out on read and never applied to that account |
| Data isolation | `Repositories(db, user_id=...)` is built from the verified session. Every SELECT/UPDATE/DELETE filters `user_id = ?`; message inserts verify conversation ownership; approval dedupe hashes include the user id |
| Admin privacy | The Users page shows email, role, status, Google connection address, session count and timestamps. The Activity Log is cross-user but holds scrubbed operational summaries, never passwords, session tokens or Google tokens. Admins cannot read another user's chats, notes, sheet contents or email through the admin pages |

**Deployment notes**

* Use HTTPS. Put Streamlit behind a TLS-terminating proxy and forward
  `X-Forwarded-Proto`; set `HASHBOT_PUBLIC_URL` to the public HTTPS URL.
* Keep one Streamlit process (or sticky sessions) because server-side session
  state is per process. The SQLite file and the worker must be shared by the
  same deployment.
* Run exactly one scheduler worker (`python -m hashbot.worker`), not one per
  replica.
* The worker now iterates accounts: each user's briefing, reminders and reply
  poll use that user's repositories and encrypted Google credentials.
* Never commit `.env`, `credentials.json`, `token.json` or
  `.hashbot_token_key` (all are in `.gitignore`).

---

## 8. Verification checklist

Automated:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
```

The suite includes `tests/test_auth.py` (admin success/failure, throttling,
sessions, Google-never-admin, RBAC policy, token encryption, one-use OAuth
state) and `tests/test_user_isolation.py` (two accounts on one database, every
repository checked in both directions, legacy adoption, encrypted per-user
tokens, session mapping).

Manual, in this order:

1. **Admin login** with the configured email/password -> ADMIN dashboard.
2. **Wrong admin password** -> rejected, still signed out.
3. **Continue with Google** with a non-admin address -> new USER account.
4. **Google with the admin address** -> refused with "use Admin Login".
5. As the USER, confirm the sidebar has only Chat, Approvals, Replies, Settings.
6. As the USER, open `/tasks`, `/activity-log`, `/environment`, `/users`
   directly -> "Administrator access is required".
7. Two Google users, A and B: each has separate chats, notes, approvals and
   task sheets. A cannot see B's rows.
8. Each user connects their own Google account on Settings; the connected email
   shown in the sidebar matches that user.
9. **Disconnect Google** -> tools switch off for that user only; the other user
   keeps working.
10. Existing chat/task/approval features still work for the admin after the
    first login (legacy data was adopted).

---

## 9. Troubleshooting

| Symptom | Fix |
|---|---|
| "Admin login is not configured" | Set both `HASHBOT_ADMIN_EMAIL` and `HASHBOT_ADMIN_PASSWORD_HASH` (or the plaintext fallback), then restart |
| `redirect_uri_mismatch` | Register `{HASHBOT_PUBLIC_URL}/` exactly in the Google client, including the trailing slash, scheme and port |
| "Google sign-in is not available yet" | `credentials.json` is missing/invalid, or it has no `client_id`. Download the OAuth client JSON again |
| "This email is the configured administrator" | That address must use the Admin Login tab, by design |
| `invalid_grant` / "Reconnect Google" | Token revoked, expired (7 days in Testing mode) or encryption key changed. Disconnect and connect again |
| Google connected but no Tasks | The account did not grant Sheets, or no sheet ID is saved in that user's Settings |
| `HASHBOT_TOKEN_ENCRYPTION_KEY is not a valid Fernet key` | Regenerate with `python -m hashbot.auth.cli generate-key`; existing tokens must be reconnected |
| Users appear with role USER but need admin | That is intended. Only the configured admin email/password can be ADMIN. There is no UI to promote accounts |

---

## 10. Files added or changed

| File | Purpose |
|---|---|
| `app.py` | Auth router; registers pages by role; handles the OAuth callback |
| `hashbot/auth/` | `models`, `passwords`, `crypto`, `store`, `service`, `policy`, `web`, `cli` |
| `hashbot/google/oauth.py` | Per-user authorization-code flow, PKCE, encrypted token storage, refresh, revoke |
| `hashbot/db/schema.py` | Multi-user schema + idempotent migration |
| `hashbot/db/repositories.py` | User-scoped repositories |
| `hashbot/app_context.py` | Per-user settings and Google clients |
| `hashbot/ui.py` | Page guard, sidebar account, Google connect panel |
| `pages/0_Chat.py` | Chat moved here; `app.py` is now the router |
| `pages/7_Users.py` | Admin user management |
| `hashbot/worker/jobs.py` | Per-user briefing/reminder/reply passes |
| `tests/test_auth.py`, `tests/test_user_isolation.py` | Security and isolation regression tests |
