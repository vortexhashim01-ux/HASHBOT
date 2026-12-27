"""HASHBOT one-command launcher and configuration wizard.

Normally you never call this module yourself: ``start.bat`` (Windows) and
``start.sh`` (macOS/Linux) create the virtual environment if needed and then
run ``python -m hashbot.launch``. It can also be run directly::

    python -m hashbot.launch            # same as "start"
    python -m hashbot.launch setup      # guided .env configuration
    python -m hashbot.launch stop       # stop a running HASHBOT

``start`` checks the installed packages against ``requirements.txt`` (installing
only when something is missing), creates ``.env`` from ``.env.example`` on the
first run, asks the few required questions, then launches the Streamlit app and
the background worker together, waits until the app answers, prints the URL and
stops both processes cleanly on Ctrl+C.

Only the standard library is imported at module level: dependency installation
must work before third-party packages exist.
"""

from __future__ import annotations

import argparse
import getpass
import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS_FILE = PROJECT_ROOT / "requirements.txt"
ENV_EXAMPLE = PROJECT_ROOT / ".env.example"
ENV_FILE = PROJECT_ROOT / ".env"
STATE_DIR = PROJECT_ROOT / ".hashbot"
RUN_FILE = STATE_DIR / "run.json"
LOG_DIR = STATE_DIR / "logs"

DEFAULT_PORT = 8501
MIN_PASSWORD_LENGTH = 12
APP_START_TIMEOUT_SECONDS = 75

_ENV_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LaunchError(Exception):
    """A user-facing startup problem; ``main`` prints it without a traceback."""


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def check_python_version(version_info: tuple[int, ...] | None = None) -> None:
    info = version_info or tuple(sys.version_info[:3])
    if tuple(info[:2]) < (3, 11):
        found = ".".join(str(part) for part in info[:3])
        raise LaunchError(
            f"Python 3.11 or newer is required, but Python {found} is running.\n"
            "  Install Python 3.11+ from https://www.python.org/downloads/ and run start again."
        )


def _venv_hint() -> str:
    if os.name == "nt":
        return r".venv\Scripts\python.exe"
    return ".venv/bin/python"


# --------------------------------------------------------------------------
# Dependencies
# --------------------------------------------------------------------------
def parse_requirements(req_path: Path = REQUIREMENTS_FILE) -> list[tuple[str, str]]:
    """Return ``(distribution, version)`` pairs for pinned requirements."""
    pinned: list[tuple[str, str]] = []
    for raw in Path(req_path).read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].split(";", 1)[0].strip()
        if not line or "==" not in line:
            continue
        name, version = line.split("==", 1)
        name, version = name.strip(), version.strip()
        if name and version:
            pinned.append((name, version))
    return pinned


def requirements_satisfied(req_path: Path = REQUIREMENTS_FILE) -> bool:
    """True only when every pinned package is installed at its exact version."""
    try:
        pinned = parse_requirements(req_path)
    except OSError:
        return False
    if not pinned:
        return False
    for name, expected in pinned:
        try:
            installed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            return False
        if installed != expected:
            return False
    return True


def ensure_dependencies(
    req_path: Path = REQUIREMENTS_FILE,
    *,
    say=print,
    runner=subprocess.run,
) -> None:
    """Install ``requirements.txt`` only when something pinned is missing."""
    if requirements_satisfied(req_path):
        return
    say("[HASHBOT] Installing Python dependencies (first run only - this can take a minute)...")
    if importlib.util.find_spec("pip") is None:
        try:
            runner([sys.executable, "-m", "ensurepip", "--upgrade"], check=False)
        except OSError:
            pass
    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "-r",
        str(req_path),
    ]
    try:
        completed = runner(command)
    except OSError as exc:
        raise LaunchError(f"Could not run pip: {exc}") from exc
    if completed.returncode != 0 or not requirements_satisfied(req_path):
        raise LaunchError(
            "Dependency installation failed.\n"
            "  Check your internet connection (or proxy/firewall) and run start again.\n"
            "  Manual command:\n"
            f"    {sys.executable} -m pip install -r requirements.txt"
        )
    say("[HASHBOT] Dependencies installed.")


# --------------------------------------------------------------------------
# .env reading and writing
# --------------------------------------------------------------------------
def read_env_file(path: Path) -> dict[str, str]:
    """Parse a ``.env`` file into a plain dict (comments and blanks ignored)."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    values: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _ENV_LINE.match(line)
        if not match:
            continue
        key = match.group(1)
        raw = match.group(2).strip()
        if raw[:1] in {"'", '"'}:
            quote = raw[0]
            # A quoted value may contain anything up to the closing quote.
            end = raw.find(quote, 1)
            raw = raw[1:end] if end != -1 else raw[1:]
        else:
            raw = re.split(r"\s+#", raw, maxsplit=1)[0].rstrip()
        values[key] = raw
    return values


def update_env_text(text: str, updates: dict[str, str]) -> str:
    """Return ``text`` with ``updates`` applied, keeping comments and order.

    Existing ``KEY=...`` lines are replaced in place, duplicates of an updated
    key are dropped, and keys that are not present are appended at the end.
    """
    for key, value in updates.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"Invalid environment variable name: {key!r}")
        if any(char in value for char in ("\n", "\r", "\x00")):
            raise ValueError(f"The value for {key} must be a single line.")
    lines = text.splitlines()
    done: set[str] = set()
    out: list[str] = []
    for line in lines:
        match = _ENV_LINE.match(line)
        if match and match.group(1) in updates:
            key = match.group(1)
            if key not in done:
                out.append(f"{key}={updates[key]}")
                done.add(key)
            continue
        out.append(line)
    missing = [key for key in updates if key not in done]
    if missing:
        if out and out[-1].strip():
            out.append("")
        out.append("# ---- Added by HASHBOT setup ----")
        out.extend(f"{key}={updates[key]}" for key in missing)
    return "\n".join(out).rstrip("\n") + "\n"


def write_env_updates(path: Path, updates: dict[str, str]) -> None:
    """Apply ``updates`` to a ``.env`` file, preserving comments and newlines."""
    path = Path(path)
    try:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            original = handle.read()
    except FileNotFoundError:
        original = ""
    newline = "\r\n" if "\r\n" in original else "\n"
    updated = update_env_text(original, updates)
    if newline == "\r\n":
        updated = updated.replace("\n", "\r\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(updated, encoding="utf-8", newline="")
    os.replace(temporary, path)


# --------------------------------------------------------------------------
# Configuration wizard
# --------------------------------------------------------------------------
def _hidden_input(prompt: str) -> str:
    if sys.stdin.isatty():
        return getpass.getpass(prompt)
    return input(prompt)


def _hash_admin_password(password: str) -> str:
    from hashbot.auth.passwords import hash_password

    return hash_password(password)


def _new_encryption_key() -> str:
    from cryptography.fernet import Fernet

    return Fernet.generate_key().decode("ascii")


def _ask_new_password(secret_prompt, say) -> str:
    for _ in range(3):
        first = secret_prompt(
            f"  Choose an admin password (at least {MIN_PASSWORD_LENGTH} characters, typing is hidden): "
        )
        if len(first) < MIN_PASSWORD_LENGTH:
            say(f"  Too short - use at least {MIN_PASSWORD_LENGTH} characters.")
            continue
        second = secret_prompt("  Type the password again: ")
        if first != second:
            say("  The passwords did not match. Try again.")
            continue
        return first
    say("  Too many attempts - the admin password was not changed.")
    return ""


def run_setup(
    env_path: Path | None = None,
    *,
    prompt=input,
    secret_prompt=None,
    say=print,
    port: int = DEFAULT_PORT,
) -> dict[str, str]:
    """Guided configuration of the required (and recommended) ``.env`` values.

    Only asks what is missing: existing keys are kept when the user presses
    Enter. Returns the dictionary of written values (never printed in full).
    """
    env_path = Path(env_path) if env_path is not None else ENV_FILE
    secret_prompt = secret_prompt or _hidden_input
    env = read_env_file(env_path)
    updates: dict[str, str] = {}

    say("")
    say("=" * 66)
    say("  HASHBOT setup")
    say("=" * 66)
    say("  Your answers are saved to .env in this folder (never committed to git).")
    say("  Press Ctrl+C at any time to cancel. Nothing is saved until the end.")
    say("")

    # ---- 1. AI provider -------------------------------------------------
    say("STEP 1 of 2 - AI provider")
    current_provider = (env.get("LLM_PROVIDER") or "gemini").strip().lower()
    if current_provider not in {"gemini", "anthropic"}:
        current_provider = "gemini"
    while True:
        answer = prompt(
            f"  Provider - gemini (free tier) or anthropic (paid) [{current_provider}]: "
        ).strip().lower()
        provider = answer or current_provider
        if provider in {"gemini", "anthropic"}:
            break
        say("  Please type 'gemini' or 'anthropic'.")
    key_name = "GEMINI_API_KEY" if provider == "gemini" else "ANTHROPIC_API_KEY"
    existing_key = (env.get(key_name) or "").strip()
    if provider == "gemini":
        say("  Get a free key at https://aistudio.google.com/apikey -> Create API key")
        say("  (no card needed; the key usually starts with AIza or AQ.)")
    else:
        say("  Get a key at https://platform.claude.com -> API keys (paid, pay per use).")
    while True:
        if existing_key:
            instruction = "  Paste your API key (press Enter to keep the existing one): "
        else:
            instruction = "  Paste your API key: "
        entered = prompt(instruction).strip().strip('"').strip("'")
        if entered:
            key_value = entered
            break
        if existing_key:
            key_value = existing_key
            break
        say("  An API key is required for chat. Please paste the key from the page above.")
    updates["LLM_PROVIDER"] = provider
    updates[key_name] = key_value
    say("")

    # ---- 2. Administrator ----------------------------------------------
    say("STEP 2 of 2 - Administrator account (for the full dashboard)")
    say("  Google sign-in can only create normal USER accounts. The administrator")
    say("  signs in with the email and password you choose here.")
    existing_email = (env.get("HASHBOT_ADMIN_EMAIL") or "").strip()
    while True:
        suffix = f" [{existing_email}]" if existing_email else " (leave blank to skip)"
        entered = prompt(f"  Admin email{suffix}: ").strip()
        if not entered:
            admin_email = existing_email
            break
        if _EMAIL_RE.match(entered):
            admin_email = entered
            break
        say("  That does not look like an email address. Example: you@gmail.com")
    updates["HASHBOT_ADMIN_EMAIL"] = admin_email

    has_password = bool(
        (env.get("HASHBOT_ADMIN_PASSWORD_HASH") or "").strip()
        or (env.get("HASHBOT_ADMIN_PASSWORD") or "").strip()
    )
    password_to_hash = ""
    if admin_email:
        change = not has_password
        if has_password:
            while True:
                answer = prompt("  An admin password is already set. Change it? [y/N]: ")
                answer = answer.strip().lower()
                if answer in {"", "n", "no"}:
                    break
                if answer in {"y", "yes"}:
                    change = True
                    break
                say("  Please answer y or n.")
        if change:
            new_password = _ask_new_password(secret_prompt, say)
            if new_password:
                password_to_hash = new_password
                if has_password:
                    # The Argon2id hash replaces any plaintext fallback.
                    updates["HASHBOT_ADMIN_PASSWORD"] = ""
    if password_to_hash:
        updates["HASHBOT_ADMIN_PASSWORD_HASH"] = _hash_admin_password(password_to_hash)
    if not admin_email:
        say("  Skipped admin setup. Run setup again whenever you want to add it.")
    elif not password_to_hash and not has_password:
        say("  No password was set; admin login stays disabled until you run setup again.")
    say("")

    # ---- 3. Safe automatic values --------------------------------------
    generated_key = False
    if not (env.get("HASHBOT_TOKEN_ENCRYPTION_KEY") or "").strip():
        updates["HASHBOT_TOKEN_ENCRYPTION_KEY"] = _new_encryption_key()
        generated_key = True
    if not (env.get("HASHBOT_PUBLIC_URL") or "").strip():
        updates["HASHBOT_PUBLIC_URL"] = f"http://localhost:{port}"

    write_env_updates(env_path, updates)
    say("=" * 66)
    say(f"  Setup complete - saved to {env_path}")
    say("=" * 66)
    shown = [key for key in updates if key != "HASHBOT_ADMIN_PASSWORD"]
    say("  Updated: " + ", ".join(shown))
    if generated_key:
        say("  Generated a new key that encrypts your saved Google logins.")
    say("")
    return updates


# --------------------------------------------------------------------------
# Settings validation
# --------------------------------------------------------------------------
def _load_settings():
    from hashbot.config.settings import invalidate_settings, load_settings

    invalidate_settings()
    try:
        return load_settings()
    except Exception as exc:  # pydantic validation errors and friends
        detail = " | ".join(line.strip() for line in str(exc).splitlines() if line.strip())
        raise LaunchError(
            "The settings in .env could not be read: "
            + detail[:500]
            + "\n  Fix the value in .env (or run the setup wizard again) and retry."
        ) from exc


def config_issues(settings) -> list[str]:
    """Human-readable reasons HASHBOT cannot start with these settings."""
    from hashbot.core.health import validation_errors

    issues: list[str] = []
    if not settings.llm_api_key:
        key = settings.required_llm_key
        where = (
            "https://aistudio.google.com/apikey"
            if key == "GEMINI_API_KEY"
            else "https://platform.claude.com"
        )
        issues.append(
            f"{key} is not set in .env. Chat needs an API key (get one at {where}). "
            "Run the setup wizard to add it: start.bat setup (macOS/Linux: ./start.sh setup)."
        )
    for key, message in validation_errors(settings).items():
        issues.append(f"{key} in .env is not valid: {message}")
    return issues


# --------------------------------------------------------------------------
# Ports and local health checks
# --------------------------------------------------------------------------
def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.3)
        try:
            if probe.connect_ex((host, int(port))) == 0:
                return True
        except OSError:
            pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("", int(port)))
        except OSError:
            return True
    return False


def health_url(port: int, host: str = "localhost") -> str:
    return f"http://{host}:{int(port)}/_stcore/health"


def _http_get_text(url: str, timeout: float = 1.0) -> str | None:
    """GET a local URL, bypassing any configured system proxy."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as response:  # noqa: S310 - localhost only
            return response.read(256).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - not up yet, or not HTTP
        return None


def wait_for_health(
    port: int,
    *,
    timeout: float = APP_START_TIMEOUT_SECONDS,
    get=_http_get_text,
    on_tick=None,
    clock=time.monotonic,
    sleep=time.sleep,
) -> bool:
    deadline = clock() + timeout
    while clock() < deadline:
        if on_tick is not None and on_tick():
            return False
        body = get(health_url(port))
        if body is not None and body.strip().lower() == "ok":
            return True
        sleep(0.4)
    return False


def tail_file(path: Path, lines: int = 25) -> str:
    try:
        content = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(content[-lines:])


# --------------------------------------------------------------------------
# Run state and process management
# --------------------------------------------------------------------------
def save_run_state(state: dict, state_file: Path = RUN_FILE) -> None:
    state_file = Path(state_file)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    temporary = state_file.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(temporary, state_file)


def load_run_state(state_file: Path = RUN_FILE) -> dict | None:
    try:
        data = json.loads(Path(state_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def clear_run_state(state_file: Path = RUN_FILE) -> None:
    try:
        Path(state_file).unlink()
    except OSError:
        pass


def pid_alive(pid: int | None) -> bool:
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000 | 0x00100000, False, pid)  # QUERY_LIMITED | SYNCHRONIZE
        if not handle:
            return False
        try:
            # WAIT_TIMEOUT (0x102) means the process is still running.
            return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def live_state(state: dict | None) -> dict | None:
    if not state:
        return None
    if pid_alive(state.get("app_pid")) or pid_alive(state.get("worker_pid")):
        return state
    return None


def _terminate_pid(pid: int, *, grace: float = 6.0) -> bool:
    """Stop a detached process by PID. Returns True when something was stopped."""
    if not pid_alive(pid):
        return False
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except OSError:
            pass
        deadline = time.monotonic() + grace
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    deadline = time.monotonic() + grace
    while pid_alive(pid) and time.monotonic() < deadline:
        time.sleep(0.15)
    if pid_alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return True


def stop_child(proc: subprocess.Popen | None, *, grace: float = 8.0) -> None:
    """Stop a child started by this launcher, asking nicely first."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        # The child runs in its own process group, so Ctrl+Break reaches only
        # it (never this launcher). Python turns that into a clean shutdown.
        try:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        except (OSError, ValueError):
            pass
        try:
            proc.wait(timeout=grace)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except OSError:
            pass
    else:
        try:
            proc.send_signal(signal.SIGINT)
        except OSError:
            pass
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def run_stop(*, state_file: Path = RUN_FILE, say=print) -> int:
    state = load_run_state(state_file)
    if not live_state(state):
        clear_run_state(state_file)
        say("[HASHBOT] Nothing to stop: HASHBOT is not running.")
        return 0
    assert state is not None
    stopped: list[str] = []
    for label, key in (("worker", "worker_pid"), ("web app", "app_pid")):
        pid = state.get(key)
        try:
            pid_int = int(pid or 0)
        except (TypeError, ValueError):
            pid_int = 0
        if pid_int and _terminate_pid(pid_int):
            stopped.append(label)
    clear_run_state(state_file)
    if stopped:
        say("[HASHBOT] Stopped: " + ", ".join(stopped) + ".")
    else:
        say("[HASHBOT] HASHBOT was not running.")
    return 0


# --------------------------------------------------------------------------
# start
# --------------------------------------------------------------------------
def _should_open_browser(args) -> bool:
    if getattr(args, "no_browser", False):
        return False
    if (os.environ.get("HASHBOT_NO_BROWSER") or "").strip().lower() in {"1", "true", "yes", "on"}:
        return False
    return bool(sys.stdin.isatty())


def _open_browser(url: str, say=print) -> None:
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001 - never fail startup over a browser
        say(f"[HASHBOT] Open this address in your browser: {url}")


def _child_popen_kwargs(root: Path, env: dict[str, str]) -> dict:
    kwargs: dict = {
        "cwd": str(root),
        "stdin": subprocess.DEVNULL,
        "stderr": subprocess.STDOUT,
        "env": env,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return kwargs


def run_start(args, *, project_root: Path = PROJECT_ROOT, say=print) -> int:
    root = Path(project_root)
    env_path = root / ".env"
    example_path = root / ".env.example"
    state_dir = root / ".hashbot"
    logs_dir = state_dir / "logs"
    run_file = state_dir / "run.json"
    port = int(getattr(args, "port", None) or DEFAULT_PORT)
    interactive = sys.stdin.isatty()

    say("[HASHBOT] Starting...")

    # 0. Already running?
    previous = live_state(load_run_state(run_file))
    if previous:
        url = previous.get("url") or f"http://localhost:{previous.get('port', port)}"
        say(f"[HASHBOT] HASHBOT is already running at {url}")
        say("          To restart it, stop it first (start.bat stop / ./start.sh stop,")
        say("          or press Ctrl+C in the window where it is running).")
        return 0
    clear_run_state(run_file)

    # 1. .env must exist; create it from the template on the first run.
    fresh_install = not env_path.exists()
    if fresh_install:
        if not example_path.exists():
            raise LaunchError(
                ".env is missing and .env.example could not be found. "
                "Restore the project files and try again."
            )
        shutil.copyfile(example_path, env_path)
        say("[HASHBOT] Created .env from .env.example.")

    # 2. Guided setup when something required is missing (or --setup was given).
    settings = _load_settings()
    needs_setup = fresh_install or not settings.llm_api_key
    force_setup = bool(getattr(args, "setup", False))
    if (needs_setup or force_setup) and interactive and not getattr(args, "non_interactive", False):
        say("[HASHBOT] Guided configuration: a couple of questions, then everything")
        say("          starts automatically. Press Ctrl+C to cancel.")
        run_setup(env_path, say=say, port=port)
        settings = _load_settings()
        say("")
    elif needs_setup and not interactive:
        say("[HASHBOT] .env needs a few values, but no terminal is attached for the questions.")

    # 3. Validate configuration and fail with clear, actionable messages.
    issues = config_issues(settings)
    if issues:
        say("")
        say("[HASHBOT] HASHBOT cannot start yet - please fix the following:")
        for issue in issues:
            say(f"  - {issue}")
        say("")
        say("  Guided setup:  start.bat setup   (macOS/Linux: ./start.sh setup)")
        return 2

    say(f"[HASHBOT] AI provider: {settings.llm_provider} ({settings.llm_model})")
    if settings.admin_configured:
        say(f"[HASHBOT] Admin login: {settings.admin_email}")
    else:
        say(
            "[HASHBOT] Admin login: not configured yet (optional). "
            "Run 'start.bat setup' or './start.sh setup' to add it."
        )
    if not settings.credentials_path.exists():
        say(
            "[HASHBOT] Google features: not configured (optional). "
            "Chat works without them - see README.md."
        )

    # 4. Port checks.
    if port_in_use(port):
        say("")
        if (_http_get_text(health_url(port)) or "").strip().lower() == "ok":
            say(f"[HASHBOT] Something is already answering at http://localhost:{port}.")
            say("          It looks like HASHBOT is running outside this launcher.")
            say("          Stop that process first, then start again.")
        else:
            say(f"[HASHBOT] Port {port} is already in use by another program.")
            say("          Free that port, or choose another one, for example:")
            say("            start.bat --port 8502        (Windows)")
            say("            ./start.sh --port 8502       (macOS/Linux)")
        return 2
    if getattr(args, "port", None) and settings.public_url and str(port) not in settings.public_url:
        say(
            f"[HASHBOT] Note: HASHBOT_PUBLIC_URL is {settings.public_url}. "
            f"Google sign-in uses that URL; change it to http://localhost:{port} in .env "
            "if you use Google sign-in on this port."
        )

    # 5. Launch both processes.
    worker_enabled = not getattr(args, "no_worker", False)
    logs_dir.mkdir(parents=True, exist_ok=True)
    app_log_path = logs_dir / "app.log"
    worker_log_path = logs_dir / "worker.log"

    child_env = os.environ.copy()
    child_env["PYTHONUNBUFFERED"] = "1"
    child_env["PYTHONIOENCODING"] = "utf-8"
    popen_kwargs = _child_popen_kwargs(root, child_env)

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = f"\n===== HASHBOT start {stamp} (port {port}) =====\n".encode()

    app_log = None
    worker_log = None
    app_proc: subprocess.Popen | None = None
    worker_proc: subprocess.Popen | None = None
    exit_code = 0
    try:
        app_log = open(app_log_path, "ab")
        app_log.write(header)
        app_log.flush()
        worker_log = open(worker_log_path, "ab")
        worker_log.write(header)
        worker_log.flush()

        if worker_enabled:
            worker_proc = subprocess.Popen(
                [sys.executable, "-m", "hashbot.worker"],
                stdout=worker_log,
                **popen_kwargs,
            )
            say("[HASHBOT] Background worker starting (reminders, daily briefing, email replies).")

        app_cmd = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(root / "app.py"),
            "--server.port",
            str(port),
            "--server.address",
            "localhost",
            "--server.headless",
            "true",
            "--browser.gatherUsageStats",
            "false",
        ]
        app_proc = subprocess.Popen(app_cmd, stdout=app_log, **popen_kwargs)

        state = {
            "app_pid": app_proc.pid,
            "worker_pid": worker_proc.pid if worker_proc is not None else None,
            "port": port,
            "url": f"http://localhost:{port}",
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "project_root": str(root),
        }
        save_run_state(state, run_file)
        say(f"[HASHBOT] Waiting for the web app to answer at http://localhost:{port} ...")

        def _app_exited() -> bool:
            return app_proc is not None and app_proc.poll() is not None

        ready = wait_for_health(port, on_tick=_app_exited)
        if not ready:
            say("")
            if _app_exited():
                say(
                    "[HASHBOT] ERROR: the web app exited during startup "
                    f"(exit code {app_proc.returncode})."
                )
            else:
                say(
                    f"[HASHBOT] ERROR: the web app did not answer within "
                    f"{APP_START_TIMEOUT_SECONDS} seconds."
                )
            tail = tail_file(app_log_path, 30)
            if tail:
                say("---- last lines of the web app log ----")
                say(tail)
                say("---------------------------------------")
            say(f"Full log: {app_log_path}")
            say(
                "Common causes: the port was taken by another program, a value in .env is "
                "wrong, or dependency installation did not finish. Fix the message above and "
                "run start again."
            )
            exit_code = 1
        else:
            url = f"http://localhost:{port}"
            say("")
            say("=" * 66)
            say("  HASHBOT is running")
            say("")
            say(f"  Open in your browser:  {url}")
            say("")
            admin_line = (
                f"configured ({settings.admin_email})"
                if settings.admin_configured
                else "not configured yet"
            )
            say(f"  Admin login:  {admin_line}")
            if worker_proc is not None:
                say("  Background worker: running (reminders, daily briefing, email replies)")
            else:
                say("  Background worker: not started")
            say(f"  Logs: {logs_dir}")
            say("")
            say("  Press Ctrl+C in this window to stop HASHBOT (web app + worker).")
            say("=" * 66)
            say("")
            if _should_open_browser(args):
                _open_browser(url, say=say)

            worker_warned = False
            while True:
                time.sleep(0.4)
                if app_proc.poll() is not None:
                    say("")
                    say(
                        "[HASHBOT] The web app stopped unexpectedly "
                        f"(exit code {app_proc.returncode})."
                    )
                    tail = tail_file(app_log_path, 25)
                    if tail:
                        say("---- last lines of the web app log ----")
                        say(tail)
                        say("---------------------------------------")
                    say(f"Full log: {app_log_path}")
                    exit_code = 1
                    break
                if (
                    worker_proc is not None
                    and not worker_warned
                    and worker_proc.poll() is not None
                ):
                    worker_warned = True
                    say("")
                    say(
                        "[HASHBOT] WARNING: the background worker stopped "
                        f"(exit code {worker_proc.returncode})."
                    )
                    say(
                        "          Chat still works, but reminders, the daily briefing and "
                        "email replies are paused."
                    )
                    tail = tail_file(worker_log_path, 12)
                    if tail:
                        say("---- last lines of the worker log ----")
                        say(tail)
                        say("--------------------------------------")
                    say(f"Full log: {worker_log_path}")
    except KeyboardInterrupt:
        say("")
        say("[HASHBOT] Stopping HASHBOT...")
        exit_code = 0
    finally:
        stop_child(worker_proc)
        stop_child(app_proc)
        for handle in (app_log, worker_log):
            if handle is not None:
                try:
                    handle.close()
                except OSError:
                    pass
        current = load_run_state(run_file)
        if current and app_proc is not None and current.get("app_pid") == app_proc.pid:
            clear_run_state(run_file)
    say("[HASHBOT] HASHBOT stopped.")
    return exit_code


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m hashbot.launch",
        description="HASHBOT launcher: guided setup, one-command start, clean stop.",
    )
    sub = parser.add_subparsers(dest="command")

    start = sub.add_parser("start", help="Start HASHBOT (default when no command is given).")
    start.add_argument("--port", type=int, default=None, help="Web port (default 8501).")
    start.add_argument(
        "--no-worker",
        action="store_true",
        help="Do not start the background worker (reminders/briefings stay off).",
    )
    start.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the browser automatically.",
    )
    start.add_argument(
        "--setup",
        action="store_true",
        help="Run the configuration wizard before starting.",
    )
    start.add_argument(
        "--non-interactive",
        action="store_true",
        help="Never ask questions; fail with instructions if configuration is missing.",
    )

    setup = sub.add_parser("setup", help="Guided .env configuration wizard.")
    setup.add_argument("--port", type=int, default=None, help="Port for the default public URL.")
    setup.add_argument(
        "--non-interactive",
        action="store_true",
        help="Do not prompt (prints how to run the wizard instead).",
    )

    sub.add_parser("stop", help="Stop HASHBOT if it is running in the background.")
    return parser


def main(argv: list[str] | None = None) -> int:
    # Line-buffer output so progress appears immediately, including when
    # stdout is redirected to a file.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(line_buffering=True)
        except (AttributeError, ValueError, OSError):
            pass
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        arguments = ["start"]
    elif arguments[0].startswith("-"):
        arguments = ["start", *arguments]

    parser = build_parser()
    args = parser.parse_args(arguments)

    def _handle_sigterm(signum, frame):  # noqa: ANN001, ARG001
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _handle_sigterm)
    except (AttributeError, OSError, ValueError):  # pragma: no cover - platform detail
        pass

    try:
        if args.command == "stop":
            return run_stop()
        if args.command == "setup":
            check_python_version()
            ensure_dependencies()
            if not ENV_FILE.exists() and ENV_EXAMPLE.exists():
                shutil.copyfile(ENV_EXAMPLE, ENV_FILE)
                print("[HASHBOT] Created .env from .env.example.")
            if getattr(args, "non_interactive", False) or not sys.stdin.isatty():
                print(
                    "[HASHBOT] The setup wizard needs an interactive terminal.\n"
                    "          Open a terminal window in the project folder and run:\n"
                    "            start.bat setup            (Windows)\n"
                    "            ./start.sh setup           (macOS/Linux)"
                )
                return 2
            run_setup(ENV_FILE, port=int(getattr(args, "port", None) or DEFAULT_PORT))
            print("[HASHBOT] Restart HASHBOT if it is already running so the new settings apply.")
            return 0
        # start (the default)
        check_python_version()
        ensure_dependencies()
        return run_start(args)
    except LaunchError as exc:
        print(f"\n[HASHBOT] ERROR: {exc}", file=sys.stderr)
        return 1
    except EOFError:
        print(
            "\n[HASHBOT] Setup cancelled: the questions need an interactive terminal.",
            file=sys.stderr,
        )
        return 130
    except KeyboardInterrupt:
        print("\n[HASHBOT] Cancelled.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
