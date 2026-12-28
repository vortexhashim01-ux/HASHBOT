# Troubleshooting

## Launcher and startup problems

| Symptom | Cause and fix |
|---|---|
| `Python 3.11 or newer was not found` | Install Python from <https://www.python.org/downloads/> and tick **Add python.exe to PATH** in the installer. Close and reopen the terminal, then run `START_HASHBOT.bat` / `run.bat` again. On macOS/Linux install `python3` (>= 3.11) and `python3-venv`. |
| `Could not create the virtual environment` | The project folder is not writable, or Python was installed without the `venv` module. On Debian/Ubuntu run `sudo apt install python3-venv`; on Windows re-run the Python installer and choose **Modify -> pip / venv**. Delete any partial `.venv` folder and retry. |
| `Dependency installation failed` | Check your internet connection, proxy or firewall, then run `start.bat` again. Manual command: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` (`.venv/bin/python -m pip install -r requirements.txt` on macOS/Linux). |
| First start seems stuck on "Installing Python dependencies" | Downloading all packages can take a few minutes on a slow connection. Progress lines keep appearing; wait until it finishes. Later starts skip installation entirely. |
| `HASHBOT cannot start yet` with `GEMINI_API_KEY is not set` | Get a free key at <https://aistudio.google.com/apikey> and run `start.bat setup` (or `./start.sh setup`), or put `GEMINI_API_KEY=...` in `.env`. |
| Setup says it needs an interactive terminal | Run `start.bat setup` / `./start.sh setup` in a normal terminal window, not from a script or piped input. |
| `Port 8501 is already in use` | Another program (or another copy of HASHBOT) has the port. Close it or choose another port: `start.bat --port 8502` / `./start.sh --port 8502`. If you use Google sign-in on the new port, also update `HASHBOT_PUBLIC_URL` in `.env`. |
| `Something is already answering at http://localhost:8501` | HASHBOT is running outside the launcher (or a previous launcher window is still open). Stop that process first, or use it at the printed URL. |
| `HASHBOT is already running at ...` when starting again | This is normal: only one copy runs at a time. Open the URL, or stop it first with `start.bat stop` / `./start.sh stop`. |
| `the web app exited during startup` or `did not answer within 75 seconds` | Read the last lines of the log printed on screen and `.hashbot/logs/app.log`. Common causes: a bad value in `.env`, the port being taken, an incomplete dependency install. |
| Worker warning: `the background worker stopped` | Chat still works, but reminders, briefings and email replies are paused. Check `.hashbot/logs/worker.log`; run `start.bat` again after fixing the error. |
| A window flashes and closes when double-clicking `START_HASHBOT.bat` | `START_HASHBOT.bat` pauses at the end unless `HASHBOT_NO_PAUSE` is set. If you closed it yourself, run `run.bat` from a terminal (`cmd`) to read the full output. The older `start.bat` / `start.sh` launchers still work. |
| `start.sh: Permission denied` (macOS/Linux) | Run `chmod +x start.sh stop.sh` once, then `./start.sh`. |
| `$'\r': command not found` when running `start.sh` | The file was converted to Windows line endings. Run `sed -i 's/\r$//' start.sh stop.sh` or re-clone; `.gitattributes` keeps `*.sh` as LF. |
| Nothing stops after closing the terminal window | Run `stop.bat` (Windows) / `./stop.sh` (macOS/Linux) in the project folder. It reads `.hashbot/run.json` and stops the web app and worker. |

## Accounts, roles and personal API keys

| Symptom | Cause and fix |
|---|---|
| Signed in but no Admin Dashboard | You signed in as a USER, or `.env` has no/incorrect `HASHBOT_ADMIN_EMAIL` and password hash. There is no separate admin tab: configure the admin with `run.bat setup`, restart, and use the **Sign in** tab |
| "The email or password is incorrect." | Generic failure for a wrong email/password or missing account. Check `.env` admin credentials if you are the administrator; hash a new admin password with `python -m hashbot.auth.cli hash-password` if unsure |
| "This account cannot sign in with Google. Use email and password sign-in instead." | That email is the configured admin, an existing email+password account, or a non-USER row. Use the **Sign in** tab |
| "An account with this email already exists. Try signing in instead." | You already registered, or tried the admin email. Sign in instead. There is no password-reset flow; the administrator can remove the account on **Users** so it can be created again |
| "Too many failed sign-in attempts" / "Too many sign-up attempts" | Built-in throttling after repeated failures. Wait for the window to pass |
| "Administrator access required" | The page or action is ADMIN-only; USER accounts cannot open it |
| Chat says "Your own API key is needed" / "No usable AI key" | You are a USER without a personal key for the selected provider. Open **My API Configuration**, paste and save your own Gemini or Claude key, then **Test Connection**. A USER never uses the `.env` key or another account's key |
| "Your saved ... key cannot be decrypted" | `HASHBOT_TOKEN_ENCRYPTION_KEY` changed or the stored ciphertext was damaged. Restore the original key if possible; otherwise remove the key on **My API Configuration** and save it again |
| "The key could not be encrypted" | `HASHBOT_TOKEN_ENCRYPTION_KEY` is missing or malformed. Generate one with `python -m hashbot.auth.cli generate-key`, put it in `.env`, restart, and save keys again |
| Test Connection fails with a rejected key | Copy the entire key again (no spaces or line breaks), make sure it belongs to the chosen provider and is not revoked. Gemini keys usually start with `AIza` or `AQ.`; Anthropic keys usually start with `sk-ant-` |
| Test Connection says "was not found" (model) | The provider does not offer the configured model for that key/project. Ask the admin to check `GEMINI_MODEL` / `ANTHROPIC_MODEL` on Settings |
| Test Connection says quota / HTTP 429 | The provider is limiting that key, or the Anthropic account needs credit. Wait, or check the provider's own console/billing |
| Test Connection times out or "Could not reach" | Check the internet connection, then test again |
| Admin monitoring shows "Not available" for provider quotas/billing | Expected. Provider APIs do not give HASHBOT provider-side quotas, RPM/RPD/TPM limits, billing or spend, so these are never estimated. HASHBOT reports only its own request telemetry |

## Chat and AI provider

| Symptom | Cause and fix |
|---|---|
| Chat says an API key is required (admin / startup) | Put the app-level `GEMINI_API_KEY=...` (or `ANTHROPIC_API_KEY`) in `.env` with `run.bat setup`, then restart HASHBOT (free key: <https://aistudio.google.com/apikey>). A USER account instead needs its own key on **My API Configuration** |
| "Google rejected your API key" | Wrong/revoked key, a key restricted to another API, or extra spaces/quotes around it in `.env` (or in the saved personal key) |
| "The model ... was not found" | Update `GEMINI_MODEL` (or `ANTHROPIC_MODEL` if you switched provider) to a current model ID on Settings |
| Gemini says "free tier is rate-limiting you" | You hit the provider's free-tier quota. Wait a minute, or lower `DAILY_MESSAGE_CAP` |
| Gemini times out or says its servers are busy | Full Flash models are slow at peak times on the free tier. Set `GEMINI_MODEL=gemini-3.5-flash-lite` on Settings |
| Nothing changes after editing `.env` | The app and worker read `.env` at start: restart HASHBOT. Values saved on **Settings** or **Admin API Management -> Rate limits** apply without a restart |
| "You have reached the HASHBOT limit of N AI request(s)..." | HASHBOT's own per-account guard (`LLM_REQUESTS_PER_MINUTE` / `LLM_DAILY_REQUEST_LIMIT`; admin can change them on **Admin API Management -> Rate limits** or Settings) blocked the call. Wait, or raise the limit. Connection tests and blocked attempts do not count |
| Daily limit reached | `DAILY_MESSAGE_CAP` (Settings or `.env`). It resets at local midnight |

## Google sign-in and integrations

| Symptom | Cause and fix |
|---|---|
| `invalid_grant` / "Reconnect Google" | Token expired or was revoked. For External apps in **Testing**, refresh tokens expire after 7 days. Switch publishing status to **In production** in the Google Auth Platform **Audience** section, then use **Disconnect Google -> Connect Google** on Settings |
| Google sign-in shows "unverified app" | Expected for your own app. Click **Advanced -> Go to HASHBOT** |
| Google sign-in redirects to the wrong address / `redirect_uri_mismatch` | `HASHBOT_PUBLIC_URL` must match exactly where you open HASHBOT, including the port, and the OAuth client's redirect URI must be that URL plus `/`. Default local value: `http://localhost:8501` |
| `invalid_client` / missing `credentials.json` | Download the OAuth client JSON from Google Cloud, rename it to `credentials.json`, and put it in the project folder next to `app.py`. Without it, Google sign-in shows as unavailable; email + password accounts and personal API keys still work |
| Google sign-in fails for the admin email / a password account | By design: Google is refused for the configured admin, password-auth accounts and non-USER rows. Use the **Sign in** tab |
| Sheets test fails with 404 | Wrong `GOOGLE_SHEET_ID` or tab name for that account |
| Sheets test fails with 403 | The signed-in Google account cannot edit that spreadsheet |
| Gmail test says "set my email address" | `gmail.compose` cannot always read the profile. Set `MY_EMAIL_ADDRESS` in Settings |
| Turning on email reading does nothing | Open Settings, tick **Allow HASHBOT to read my inbox**, then click **Reconnect Google** so `gmail.readonly` is granted |
| "No time zone found" on Windows | `tzdata` is missing; reinstall from `requirements.txt` |

## Approvals and worker

| Symptom | Cause and fix |
|---|---|
| Worker heartbeat is stale | The worker is not running, or it crashed. Start HASHBOT with `start.bat` / `./start.sh` (it starts the worker too) and check `.hashbot/logs/worker.log` |
| Approve says "already being handled" | Another tab/click already claimed it; that is the double-run protection working |
| Approve says "expired" | The card is older than 30 minutes. Ask again |
| Approve aborts because the draft changed | The draft was edited in Gmail after the card appeared. Review it and ask HASHBOT to send again |
| "database is locked" | Another process is writing for too long. WAL and a 5-second timeout are enabled; close stray copies of the app/worker (`stop.bat` / `./stop.sh` then start again) |

## Manual / advanced commands

| Symptom | Cause and fix |
|---|---|
| `streamlit` is not recognised (Windows) | Use the venv form: `.\.venv\Scripts\python.exe -m streamlit run app.py`, or just run `start.bat` |
| PowerShell blocks activation scripts | You do not need to activate the venv; call the venv Python directly or use `start.bat` / `start.sh` |
| Port 8501 already in use with manual Streamlit | Run `.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8502` |
| Manual worker in a second terminal | `.\.venv\Scripts\python.exe -m hashbot.worker` (not needed with `start.bat` / `start.sh`) |
