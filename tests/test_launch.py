"""Tests for the one-command launcher: env editing, wizard, dependency checks, process helpers."""

from __future__ import annotations

import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

import hashbot.launch as launch
from hashbot.auth.models import ADMIN
from hashbot.auth.passwords import verify_password
from hashbot.auth.service import AuthError, AuthService
from hashbot.config.settings import EnvSettings, Settings
from hashbot.core.health import check_calendar, check_gmail
from hashbot.tools.errors import ReconnectRequiredError

EXAMPLE = "# Header comment\nLLM_PROVIDER=gemini\nGEMINI_API_KEY=\n# keep me\nMY_EMAIL_ADDRESS=\n"


# ------------------------------------------------------------------ env files
def test_update_env_text_replaces_in_place_and_appends_new_keys() -> None:
    updated = launch.update_env_text(
        EXAMPLE,
        {"GEMINI_API_KEY": "AIza-test", "HASHBOT_ADMIN_EMAIL": "me@example.com"},
    )
    lines = updated.splitlines()
    assert lines[0] == "# Header comment"
    assert "GEMINI_API_KEY=AIza-test" in lines
    assert "HASHBOT_ADMIN_EMAIL=me@example.com" in lines
    assert "# keep me" in lines
    assert lines[-1].startswith("HASHBOT_ADMIN_EMAIL=") or "HASHBOT_ADMIN_EMAIL=" in lines
    assert updated.endswith("\n")


def test_update_env_text_drops_duplicate_of_an_updated_key() -> None:
    updated = launch.update_env_text("A=1\nA=2\nB=3\n", {"A": "9"})
    assert updated.splitlines().count("A=9") == 1
    assert "A=1" not in updated and "A=2" not in updated
    assert "B=3" in updated


def test_update_env_text_rejects_bad_names_and_multiline_values() -> None:
    with pytest.raises(ValueError):
        launch.update_env_text("", {"BAD-NAME": "x"})
    with pytest.raises(ValueError):
        launch.update_env_text("", {"GOOD": "line1\nline2"})
    with pytest.raises(ValueError):
        launch.update_env_text("", {"GOOD": "line1\rline2"})


def test_read_env_file_handles_quotes_comments_and_export(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n"
        "PLAIN=value\n"
        'QUOTED="value with spaces"\n'
        "SINGLE='single value'\n"
        "export EXPORTED=yes\n"
        "HASH=$argon2id$v=19$m=65536,t=3,p=4$abc$def\n"
        "COMMENTED=value # trailing comment\n"
        "EMPTY=\n",
        encoding="utf-8",
    )
    values = launch.read_env_file(env_file)
    assert values["PLAIN"] == "value"
    assert values["QUOTED"] == "value with spaces"
    assert values["SINGLE"] == "single value"
    assert values["EXPORTED"] == "yes"
    assert values["HASH"] == "$argon2id$v=19$m=65536,t=3,p=4$abc$def"
    assert values["COMMENTED"] == "value"
    assert values["EMPTY"] == ""
    assert launch.read_env_file(tmp_path / "missing.env") == {}


def test_write_env_updates_keeps_comments_and_crlf(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_bytes(b"# keep\r\nA=1\r\nB=2\r\n")
    launch.write_env_updates(env_file, {"B": "changed", "C": "new"})
    raw = env_file.read_bytes()
    assert b"# keep\r\nA=1\r\nB=changed\r\n" in raw
    assert b"C=new\r\n" in raw
    assert b"\n" not in raw.replace(b"\r\n", b"")


def test_env_example_covers_every_setting_and_has_no_real_secrets() -> None:
    example = (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
    for field in EnvSettings.model_fields:
        assert f"{field.upper()}=" in example or f"# {field.upper()}=" in example, field
    for line in example.splitlines():
        if line.startswith("GEMINI_API_KEY="):
            assert line.strip() == "GEMINI_API_KEY="
        if line.startswith("HASHBOT_ADMIN_EMAIL="):
            assert line.strip() == "HASHBOT_ADMIN_EMAIL="
        if line.startswith("HASHBOT_ADMIN_PASSWORD_HASH="):
            assert line.strip() == "HASHBOT_ADMIN_PASSWORD_HASH="


# --------------------------------------------------------------------- wizard
def _answers(values):
    iterator = iter(values)
    return lambda _prompt="": next(iterator)


def test_run_setup_writes_key_admin_hash_and_fernet_key(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(EXAMPLE, encoding="utf-8")
    output: list[str] = []
    updates = launch.run_setup(
        env_file,
        prompt=_answers(["", "AIza-test-key", "owner@example.com"]),
        secret_prompt=_answers(["correct horse battery", "correct horse battery"]),
        say=output.append,
    )
    values = launch.read_env_file(env_file)
    assert values["LLM_PROVIDER"] == "gemini"
    assert values["GEMINI_API_KEY"] == "AIza-test-key"
    assert values["HASHBOT_ADMIN_EMAIL"] == "owner@example.com"
    assert values["HASHBOT_ADMIN_PASSWORD_HASH"].startswith("$argon2")
    assert verify_password(values["HASHBOT_ADMIN_PASSWORD_HASH"], "correct horse battery")
    Fernet(values["HASHBOT_TOKEN_ENCRYPTION_KEY"].encode("ascii"))  # valid key
    assert values["HASHBOT_PUBLIC_URL"] == "http://localhost:8501"
    assert "# keep me" in env_file.read_text(encoding="utf-8")
    # Secrets are never echoed back, and no plaintext password is written.
    joined = "\n".join(output)
    assert "AIza-test-key" not in joined
    assert "correct horse battery" not in joined
    assert "correct horse battery" not in env_file.read_text(encoding="utf-8")
    assert "HASHBOT_ADMIN_PASSWORD" not in updates
    assert updates["GEMINI_API_KEY"] == "AIza-test-key"


def test_run_setup_can_skip_admin(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(EXAMPLE, encoding="utf-8")
    launch.run_setup(
        env_file,
        prompt=_answers(["gemini", "AIza-test-key", ""]),
        secret_prompt=_answers([]),
        say=lambda *_args: None,
    )
    values = launch.read_env_file(env_file)
    assert values["GEMINI_API_KEY"] == "AIza-test-key"
    assert values["HASHBOT_ADMIN_EMAIL"] == ""
    assert values.get("HASHBOT_ADMIN_PASSWORD_HASH", "") == ""
    Fernet(values["HASHBOT_TOKEN_ENCRYPTION_KEY"].encode("ascii"))


def test_run_setup_keeps_existing_key_and_can_change_password(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(EXAMPLE, encoding="utf-8")
    launch.run_setup(
        env_file,
        prompt=_answers(["", "AIza-first-key", "owner@example.com"]),
        secret_prompt=_answers(["first password 123", "first password 123"]),
        say=lambda *_args: None,
    )
    first = launch.read_env_file(env_file)

    launch.run_setup(
        env_file,
        prompt=_answers(["", "", "owner@example.com", "y"]),
        secret_prompt=_answers(["second password 456", "second password 456"]),
        say=lambda *_args: None,
    )
    second = launch.read_env_file(env_file)
    assert second["GEMINI_API_KEY"] == "AIza-first-key"
    assert second["HASHBOT_TOKEN_ENCRYPTION_KEY"] == first["HASHBOT_TOKEN_ENCRYPTION_KEY"]
    assert second["HASHBOT_ADMIN_PASSWORD_HASH"] != first["HASHBOT_ADMIN_PASSWORD_HASH"]
    assert verify_password(second["HASHBOT_ADMIN_PASSWORD_HASH"], "second password 456")
    assert not verify_password(second["HASHBOT_ADMIN_PASSWORD_HASH"], "first password 123")


def test_run_setup_rejects_bad_email_and_short_password(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(EXAMPLE, encoding="utf-8")
    output: list[str] = []
    launch.run_setup(
        env_file,
        prompt=_answers(["gemini", "AIza-key", "not-an-email", "owner@example.com"]),
        secret_prompt=_answers(["short", "long enough password", "long enough password"]),
        say=output.append,
    )
    values = launch.read_env_file(env_file)
    assert values["HASHBOT_ADMIN_EMAIL"] == "owner@example.com"
    assert verify_password(values["HASHBOT_ADMIN_PASSWORD_HASH"], "long enough password")
    assert any("email" in line.lower() for line in output)
    assert any("short" in line.lower() for line in output)


def test_wizard_produced_admin_can_sign_in(tmp_path: Path, monkeypatch) -> None:
    for key in (
        "GEMINI_API_KEY",
        "LLM_PROVIDER",
        "HASHBOT_ADMIN_EMAIL",
        "HASHBOT_ADMIN_PASSWORD_HASH",
        "HASHBOT_ADMIN_PASSWORD",
        "HASHBOT_TOKEN_ENCRYPTION_KEY",
        "HASHBOT_PUBLIC_URL",
    ):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(EXAMPLE, encoding="utf-8")
    launch.run_setup(
        env_file,
        prompt=_answers(["", "AIza-key", "owner@example.com"]),
        secret_prompt=_answers(["correct horse battery", "correct horse battery"]),
        say=lambda *_args: None,
    )
    env = EnvSettings(
        _env_file=env_file,
        db_path=str(tmp_path / "auth.db"),
        google_credentials_file=str(tmp_path / "no-credentials.json"),
        google_token_file=str(tmp_path / "no-token.json"),
    )
    settings = Settings(env=env, overrides={}, env_file_values={})
    assert settings.admin_configured is True
    auth = AuthService(settings)
    result = auth.login_admin(email="owner@example.com", password="correct horse battery")
    assert result.user.role == ADMIN
    with pytest.raises(AuthError):
        auth.login_admin(email="owner@example.com", password="wrong password 123")


# --------------------------------------------------------------- dependencies
def test_requirements_are_installed_in_this_environment() -> None:
    pinned = launch.parse_requirements()
    assert len(pinned) > 10
    assert launch.requirements_satisfied() is True


def test_requirements_satisfied_detects_wrong_or_missing_version(tmp_path: Path) -> None:
    wrong = tmp_path / "requirements.txt"
    wrong.write_text("streamlit==0.0.0\n", encoding="utf-8")
    assert launch.requirements_satisfied(wrong) is False
    missing = tmp_path / "missing.txt"
    missing.write_text("definitely-not-installed-xyz==1.0\n", encoding="utf-8")
    assert launch.requirements_satisfied(missing) is False
    assert launch.requirements_satisfied(tmp_path / "nope.txt") is False


def test_ensure_dependencies_is_a_noop_when_everything_matches() -> None:
    def runner(*_args, **_kwargs):
        raise AssertionError("pip must not run when requirements are satisfied")

    launch.ensure_dependencies(runner=runner)


def test_ensure_dependencies_installs_only_when_missing(monkeypatch) -> None:
    calls: list[list[str]] = []

    def runner(command, **_kwargs):
        calls.append(list(command))
        return SimpleNamespace(returncode=0)

    states = iter([False, True])
    monkeypatch.setattr(launch, "requirements_satisfied", lambda *_args, **_kwargs: next(states))
    output: list[str] = []
    launch.ensure_dependencies(say=output.append, runner=runner)
    assert len(calls) == 1
    assert calls[0][1:4] == ["-m", "pip", "install"]
    assert any("Dependencies installed" in line for line in output)


def test_ensure_dependencies_failure_gives_clear_error(monkeypatch) -> None:
    def runner(command, **_kwargs):
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(launch, "requirements_satisfied", lambda *_args, **_kwargs: False)
    with pytest.raises(launch.LaunchError) as caught:
        launch.ensure_dependencies(say=lambda *_args: None, runner=runner)
    message = str(caught.value)
    assert "pip install -r requirements.txt" in message
    assert "internet connection" in message


def test_python_version_check() -> None:
    launch.check_python_version((3, 11, 0))
    launch.check_python_version((3, 13, 14))
    with pytest.raises(launch.LaunchError) as caught:
        launch.check_python_version((3, 10, 9))
    assert "3.11" in str(caught.value)


# --------------------------------------------------- config, ports and health
def test_config_issues_report_missing_key(settings_factory) -> None:
    settings = settings_factory(gemini_api_key="")
    issues = launch.config_issues(settings)
    assert any("GEMINI_API_KEY" in issue for issue in issues)
    assert launch.config_issues(settings_factory()) == []


def test_config_issues_report_invalid_values(settings_factory) -> None:
    issues = launch.config_issues(settings_factory(timezone="Nowhere/Special"))
    assert any("TIMEZONE" in issue for issue in issues)


def test_port_in_use_detects_a_listening_socket() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    try:
        assert launch.port_in_use(port) is True
    finally:
        server.close()
    assert launch.port_in_use(port) is False


def test_wait_for_health_polls_until_ok_and_stops_on_timeout() -> None:
    attempts = {"count": 0}

    def flaky(_url: str):
        attempts["count"] += 1
        return "ok" if attempts["count"] >= 3 else None

    assert launch.wait_for_health(8501, get=flaky, sleep=lambda _s: None) is True
    assert attempts["count"] == 3
    assert (
        launch.wait_for_health(8501, get=lambda _url: None, timeout=0.05, sleep=lambda _s: None)
        is False
    )
    assert (
        launch.wait_for_health(
            8501,
            get=lambda _url: "ok",
            timeout=5,
            on_tick=lambda: True,
            sleep=lambda _s: None,
        )
        is False
    )


# ------------------------------------------------------------ processes/state
def test_run_state_roundtrip_and_cleanup(tmp_path: Path) -> None:
    state_file = tmp_path / "run.json"
    launch.save_run_state({"app_pid": 123, "worker_pid": 456, "port": 8501}, state_file)
    assert launch.load_run_state(state_file)["port"] == 8501
    launch.clear_run_state(state_file)
    assert launch.load_run_state(state_file) is None
    assert launch.live_state({"app_pid": 99999999, "worker_pid": None}) is None


def test_pid_alive_for_current_and_bogus_pid() -> None:
    assert launch.pid_alive(__import__("os").getpid()) is True
    assert launch.pid_alive(99999999) is False
    assert launch.pid_alive(None) is False


def test_stop_command_terminates_a_live_process(tmp_path: Path) -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        state_file = tmp_path / "run.json"
        launch.save_run_state({"app_pid": process.pid, "worker_pid": None}, state_file)
        output: list[str] = []
        assert launch.run_stop(state_file=state_file, say=output.append) == 0
        assert any("Stopped" in line for line in output)
        assert launch.load_run_state(state_file) is None
        process.wait(timeout=10)
        assert process.poll() is not None
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_stop_command_when_nothing_is_running(tmp_path: Path) -> None:
    output: list[str] = []
    assert launch.run_stop(state_file=tmp_path / "missing.json", say=output.append) == 0
    assert any("Nothing to stop" in line for line in output)


# ---------------------------------------------------------------- run_start
class _FakeProc:
    instances: list["_FakeProc"] = []

    def __init__(self, command, **_kwargs) -> None:
        self.command = list(command)
        self.pid = 40000 + len(_FakeProc.instances)
        self.returncode = None
        self.signals = []
        _FakeProc.instances.append(self)

    def poll(self):
        return self.returncode

    def send_signal(self, sig) -> None:
        self.signals.append(sig)

    def wait(self, timeout=None) -> int:
        self.returncode = 0
        return 0

    def kill(self) -> None:
        self.returncode = -9


def _start_args(**overrides):
    base = {
        "port": None,
        "no_worker": False,
        "no_browser": True,
        "setup": False,
        "non_interactive": True,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_run_start_launches_app_and_worker_and_ctrl_c_stops_both(
    tmp_path: Path, monkeypatch, settings_factory
) -> None:
    _FakeProc.instances = []
    root = tmp_path
    (root / ".env").write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    settings = settings_factory(gemini_api_key="test-key")
    monkeypatch.setattr(launch, "_load_settings", lambda: settings)
    monkeypatch.setattr(launch, "port_in_use", lambda _port: False)
    monkeypatch.setattr(launch, "wait_for_health", lambda *_a, **_k: True)
    monkeypatch.setattr(launch, "_should_open_browser", lambda _args: False)
    monkeypatch.setattr(launch.subprocess, "Popen", _FakeProc)

    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(launch.time, "sleep", interrupt)

    output: list[str] = []
    code = launch.run_start(_start_args(), project_root=root, say=output.append)

    assert code == 0
    assert len(_FakeProc.instances) == 2
    worker, app = _FakeProc.instances
    assert worker.command[1:] == ["-m", "hashbot.worker"]
    assert app.command[1:4] == ["-m", "streamlit", "run"]
    assert "--server.port" in app.command and "8501" in app.command
    assert worker.signals and app.signals  # both were asked to stop
    state_file = root / ".hashbot" / "run.json"
    assert not state_file.exists()
    assert (root / ".hashbot" / "logs" / "app.log").exists()
    assert (root / ".hashbot" / "logs" / "worker.log").exists()
    text = "\n".join(output)
    assert "HASHBOT is running" in text
    assert "http://localhost:8501" in text
    assert "Stopping HASHBOT" in text
    assert "HASHBOT stopped" in text


def test_run_start_creates_env_from_example_and_reports_missing_key(
    tmp_path: Path, monkeypatch, settings_factory, capsys
) -> None:
    example = Path(__file__).resolve().parents[1] / ".env.example"
    (tmp_path / ".env.example").write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
    settings = settings_factory(gemini_api_key="")
    monkeypatch.setattr(launch, "_load_settings", lambda: settings)
    monkeypatch.setattr(launch.sys, "stdin", SimpleNamespace(isatty=lambda: False))

    code = launch.run_start(_start_args(), project_root=tmp_path)
    captured = capsys.readouterr()
    assert code == 2
    assert (tmp_path / ".env").exists()
    text = captured.out + captured.err
    assert "Created .env from .env.example" in text
    assert "GEMINI_API_KEY" in text
    assert "cannot start" in text


def test_run_start_reports_busy_port_and_does_not_spawn(
    tmp_path: Path, monkeypatch, settings_factory, capsys
) -> None:
    (tmp_path / ".env").write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    monkeypatch.setattr(launch, "_load_settings", lambda: settings_factory())
    monkeypatch.setattr(launch, "port_in_use", lambda _port: True)
    monkeypatch.setattr(launch, "_http_get_text", lambda *_a, **_k: None)

    def boom(*_a, **_k):
        raise AssertionError("nothing should be spawned when the port is busy")

    monkeypatch.setattr(launch.subprocess, "Popen", boom)
    code = launch.run_start(_start_args(), project_root=tmp_path)
    captured = capsys.readouterr()
    assert code == 2
    assert "8501" in captured.out and "already in use" in captured.out


# --------------------------------------------------------- health on stale token
def test_google_checks_report_expired_login_instead_of_crashing(
    settings_factory, tmp_path: Path, monkeypatch
) -> None:
    credentials = tmp_path / "credentials.json"
    token = tmp_path / "token.json"
    credentials.write_text("{}", encoding="utf-8")
    token.write_text("{}", encoding="utf-8")
    settings = settings_factory(
        google_credentials_file=str(credentials),
        google_token_file=str(token),
    )
    assert settings.calendar_configured and settings.gmail_configured

    def expired(self):
        raise ReconnectRequiredError("Google needs you to sign in again (expired).")

    monkeypatch.setattr("hashbot.google.auth.GoogleAuth.load_credentials", expired)
    calendar = check_calendar(settings)
    gmail = check_gmail(settings)
    assert calendar.ok is False and "sign in again" in calendar.message
    assert gmail.ok is False and "sign in again" in gmail.message
