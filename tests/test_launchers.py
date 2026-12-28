"""Windows one-click and CLI launcher scripts, plus preserved start/stop scripts."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUN_BAT = ROOT / "run.bat"
START_BAT = ROOT / "START_HASHBOT.bat"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _uses_crlf(path: Path) -> bool:
    data = path.read_bytes()
    return b"\r\n" in data and data.count(b"\r\n") == data.count(b"\n")


def _run_bat(path: Path, *args: str, cwd: Path | None = None, extra_env: dict | None = None):
    env = os.environ.copy()
    env["HASHBOT_NO_PAUSE"] = "1"
    env.update(extra_env or {})
    return subprocess.run(
        ["cmd.exe", "/c", str(path), *args],
        cwd=str(cwd or ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


# ------------------------------------------------------------------- content
def test_run_bat_checks_python_and_venv_then_delegates_to_the_launcher() -> None:
    text = _read(RUN_BAT)
    assert '@echo off' in text
    assert 'cd /d "%~dp0"' in text
    assert "sys.version_info >= (3, 11)" in text
    assert '-m venv ".venv"' in text
    assert '"%VPY%" -m hashbot.launch %*' in text
    # Python dependency installation and .env handling live in the launcher
    # (only when something is missing), not in this batch file.
    assert "pip install" not in text.lower()
    commands = [line.strip().lower() for line in text.splitlines() if line.strip() and not line.strip().lower().startswith("rem")]
    assert not any("requirements.txt" in line for line in commands)
    # It only delegates: no direct streamlit/worker commands.
    assert not any("streamlit run" in line for line in commands)
    # No pause in the CLI script, and no secret values or echo of keys.
    assert "pause" not in text.lower()
    assert "GEMINI_API_KEY=" not in text and "ANTHROPIC_API_KEY=" not in text
    assert _uses_crlf(RUN_BAT)


def test_start_hashbot_bat_is_double_click_wrapper_around_run_bat() -> None:
    text = _read(START_BAT)
    assert '@echo off' in text
    assert 'cd /d "%~dp0"' in text
    assert 'call "%~dp0run.bat" %*' in text
    assert 'if not defined HASHBOT_NO_PAUSE pause' in text
    assert "exit /b %RC%" in text
    assert "pip install" not in text.lower()
    assert "GEMINI_API_KEY=" not in text and "ANTHROPIC_API_KEY=" not in text
    assert _uses_crlf(START_BAT)


def test_existing_start_and_stop_scripts_are_preserved() -> None:
    for name in ("start.bat", "stop.bat", "start.sh", "stop.sh"):
        path = ROOT / name
        assert path.exists(), name
        assert path.stat().st_size > 50, name
    assert "python -m hashbot.launch" in _read(ROOT / "start.bat")
    assert "python -m hashbot.launch" in _read(ROOT / "start.sh")
    assert '"%VPY%" -m hashbot.launch stop' in _read(ROOT / "stop.bat")
    assert "-m hashbot.launch stop" in _read(ROOT / "stop.sh")


# ---------------------------------------------------------------- execution
@pytest.mark.skipif(sys.platform != "win32", reason="Windows batch scripts")
def test_run_bat_help_runs_from_another_directory_and_prints_no_secret() -> None:
    sentinel = "SENTINEL_DO_NOT_PRINT_1234567890"
    result = _run_bat(
        RUN_BAT,
        "--help",
        cwd=ROOT.parent,
        extra_env={
            "GEMINI_API_KEY": sentinel,
            "ANTHROPIC_API_KEY": sentinel,
            "HASHBOT_ADMIN_PASSWORD": sentinel,
            "HASHBOT_TOKEN_ENCRYPTION_KEY": sentinel,
        },
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "usage: python -m hashbot.launch" in output
    assert "--port" in output
    assert sentinel not in output


@pytest.mark.skipif(sys.platform != "win32", reason="Windows batch scripts")
def test_start_hashbot_bat_runs_run_bat_and_does_not_pause_in_noninteractive_use() -> None:
    result = _run_bat(START_BAT, "--help")
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "usage: python -m hashbot.launch" in output
    assert "[HASHBOT] HASHBOT stopped." in output
    # With HASHBOT_NO_PAUSE set the wrapper must not wait for a key press.
    assert "Press any key" not in output


@pytest.mark.skipif(sys.platform != "win32", reason="Windows batch scripts")
def test_run_bat_reports_a_clear_error_and_exit_code_for_bad_arguments() -> None:
    result = _run_bat(RUN_BAT, "--definitely-not-a-real-flag")
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "[HASHBOT] HASHBOT exited with code" in output
    assert ".hashbot\\logs" in output
