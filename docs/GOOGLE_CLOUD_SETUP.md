# Google Cloud setup (click by click)

This is the optional part of HASHBOT. Skip it if you only want chat and
personal API keys: the app picks up Google automatically when
`credentials.json` and `GOOGLE_SHEET_ID` are present, Google sign-in shows as
unavailable without it, and Google tools are simply not offered until an
account connects Google.

> For the multi-user model (ADMIN + USER roles, per-user Google accounts,
> redirect URIs for deployed apps), read **[MULTIUSER_SETUP.md](../MULTIUSER_SETUP.md)**
> as well.

## 1. Create a project and enable APIs

1. Go to <https://console.cloud.google.com/>.
2. Top bar: **Select a project -> New project**. Name it `HASHBOT` (any name),
   then **Create**.
3. **APIs & Services -> Library**. Search for and enable each of these:
   * **Google Sheets API**
   * **Google Calendar API**
   * **Gmail API**
4. Wait until each one says **Enabled**.

## 2. Configure the OAuth consent screen

Google has renamed this area; you may see **Google Auth Platform** with
**Branding**, **Audience**, **Clients** and **Data access** pages.

1. Open **Google Auth Platform -> Branding** (or **APIs & Services -> OAuth
   consent screen**).
2. App name: `HASHBOT`. User support email: your email. Developer contact: your
   email. Save.
3. **Audience** (or **User type**): choose **External** for a normal Gmail
   account. Google Workspace users can choose **Internal**, which avoids the
   unverified-app warning and the 7-day expiry below.
4. While the app is in **Testing**, add your own Gmail address under **Test
   users**. Only test users can sign in.

> **Important: 7-day expiry in Testing mode.** For an External app whose
> publishing status is **Testing**, Google expires the refresh token after
> 7 days. HASHBOT then shows `invalid_grant` / "Reconnect Google" and the worker
> pauses. For personal use, switch **Publishing status** from **Testing** to
> **In production** in the **Audience** section. Google will show an
> "unverified app" warning at sign-in; that is expected for your own app. You do
> not need to submit for verification when only you use it.

## 3. Create the OAuth client

The redirect URI must match `{HASHBOT_PUBLIC_URL}/`. For local use the default is
`http://localhost:8501/`.

**Local install:**

1. **Google Auth Platform -> Clients** (or **APIs & Services -> Credentials**)
   -> **Create client** / **Create credentials -> OAuth client ID**.
2. Application type: **Desktop app**. Name: `HASHBOT desktop`. Create.
3. **Download JSON**.
4. Rename the downloaded file to `credentials.json` and put it in the project
   folder next to `app.py`.
5. Put `HASHBOT_PUBLIC_URL=http://localhost:8501` in `.env`.

**Deployment over HTTPS:** create a **Web application** client instead, add the
exact authorised redirect URI `https://your-domain.example/` (root path, trailing
slash), and set `HASHBOT_PUBLIC_URL=https://your-domain.example`. Full details:
[MULTIUSER_SETUP.md](../MULTIUSER_SETUP.md#4-google-cloud-oauth-client).

## 4. Create the task sheet

1. Create a spreadsheet at <https://sheets.new>.
2. Copy the long ID from its URL:
   `https://docs.google.com/spreadsheets/d/`**`THIS_LONG_ID`**`/edit`
3. Put it in `.env`:

   ```ini
   GOOGLE_SHEET_ID=THIS_LONG_ID
   GOOGLE_SHEET_TAB=Tasks
   ```

4. Leave the tab empty or create a `Tasks` tab. On first use HASHBOT offers to
   create the header row. The columns are:

   `ID | Task | Description | Due | Priority | Status | Project | Created | Updated | CalendarEventID`

   Rows are found by their short `ID`, never by row number, so sorting the sheet
   by hand is safe.

## 5. Calendar and email settings

```ini
GOOGLE_CALENDAR_ID=primary
ENABLE_GMAIL_READ=false
MY_EMAIL_ADDRESS=you@gmail.com
AUTO_REPLY_MODE=auto
AUTO_REPLY_DAILY_CAP=10
AUTO_REPLY_INTERVAL_MINUTES=5
AUTO_REPLY_LOOKBACK_DAYS=7
```

* `primary` means your main calendar. Another calendar's ID is in Google
  Calendar -> Settings -> that calendar -> **Integrate calendar**.
* Keep `ENABLE_GMAIL_READ=false` unless you want HASHBOT to read your inbox.
  Turning it on adds the `gmail.readonly` scope and means email text is sent to
  the LLM when you use search/read.
* `MY_EMAIL_ADDRESS` is where briefings and reminders go when the Gmail profile
  cannot be read with your scopes. Unattended jobs only ever email this
  address (or the address returned by the Gmail profile).

### Replies to emails HASHBOT sent

When `ENABLE_GMAIL_READ=true` and the worker is running, HASHBOT checks the
inbox every `AUTO_REPLY_INTERVAL_MINUTES` for answers to emails **it** sent
(matched by Gmail thread). It reads the reply, judges the tone and topic, and
then:

* **answers by itself** only for a routine or scheduling reply, from an address
  it has written to before, when the model is confident and the daily cap is not
  reached. The answer is sent inside the original thread.
* **holds everything else** as a normal approval card on the **Approvals** page:
  money, complaints, legal, personal or negative replies, first-time senders,
  no-reply addresses, an unsure model, a placeholder answer, or a reply past
  `AUTO_REPLY_DAILY_CAP`.

Everything it read and decided appears on the **Replies** page, including the
draft it wrote. `AUTO_REPLY_MODE=approve` holds every reply;
`AUTO_REPLY_MODE=off` stops checking. Switching `ENABLE_GMAIL_READ` on or off
changes the requested scopes, so click **Reconnect Google** on **Settings**
afterwards.

## 6. First sign-in

1. Configure the administrator: run `run.bat setup` (or `start.bat setup` on
   Windows) / `./start.sh setup` (macOS/Linux), or set `HASHBOT_ADMIN_EMAIL` and an
   Argon2id `HASHBOT_ADMIN_PASSWORD_HASH` in `.env` (generate it with
   `python -m hashbot.auth.cli hash-password`). See
   [MULTIUSER_SETUP.md](../MULTIUSER_SETUP.md#3-generate-the-admin-password-hash-and-encryption-key).
2. Start HASHBOT. Use the **Sign in** tab with the configured admin email and
   password for the Admin Dashboard. Normal accounts use **Create account**
   (email + password) or **Continue with Google**; there is no separate admin
   login tab, and Google sign-in never grants admin access.
3. Every account connects its own Google account on **Settings -> Google
   account**. Nothing is shared between accounts. Google tools and Google
   sign-in are optional: without `credentials.json` the Google button shows as
   unavailable and email + password accounts plus chat still work.
4. On the first successful admin login, an existing `token.json` is imported
   into the admin's encrypted token row, so the previous Sheets/Calendar/Gmail
   access keeps working.

## Google scopes used (smallest possible)

| Service | Scope | What it allows |
|---|---|---|
| Sheets | `https://www.googleapis.com/auth/spreadsheets` | Read and edit the task sheet |
| Calendar | `https://www.googleapis.com/auth/calendar.events` | List, create, change events |
| Gmail | `https://www.googleapis.com/auth/gmail.compose` | Create drafts and send them; cannot read existing mail |
| Gmail (optional) | `https://www.googleapis.com/auth/gmail.readonly` | Only added when `ENABLE_GMAIL_READ=true` |

No Drive scope, no full Gmail scope.

* `gmail.compose` is classed by Google as a **restricted** scope. That matters
  for public apps that need verification and a security assessment. For your own
  account it works, with an "unverified app" warning at sign-in.
* If you change scopes (for example turning on email reading), open
  **Settings -> Google account** and click **Reconnect Google** so the new
  permission is granted.
* A refresh token can also stop working if you revoke access, change your Google
  password (for Gmail scopes), or leave it unused for about six months. HASHBOT
  shows "Reconnect Google" instead of crashing.
