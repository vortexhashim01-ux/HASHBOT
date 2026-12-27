#!/usr/bin/env bash
# HASHBOT one-command starter for macOS and Linux.
# First run: creates .venv, installs dependencies (only when needed), then
# hands over to "python -m hashbot.launch", which configures .env, starts the
# web app + background worker, prints the URL and stops both on Ctrl+C.
set -Eeuo pipefail
cd "$(dirname "$0")"

info() { printf '[HASHBOT] %s\n' "$*"; }
fail() { printf '[HASHBOT] ERROR: %s\n' "$*" >&2; exit 1; }

VENV_PY=".venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
  info "First run: creating the local Python environment (.venv)..."
  SYS_PY=""
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1 \
      && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      SYS_PY="$candidate"
      break
    fi
  done
  if [ -z "$SYS_PY" ]; then
    if command -v python3 >/dev/null 2>&1; then
      fail "Python 3.11 or newer is required, but $(python3 --version 2>&1) was found. Install Python 3.11+ and run ./start.sh again."
    fi
    fail "Python 3.11 or newer was not found. Install it (macOS: https://www.python.org/downloads/ or 'brew install python'; Debian/Ubuntu: sudo apt install python3 python3-venv) and run ./start.sh again."
  fi
  if ! "$SYS_PY" -m venv .venv; then
    fail "Could not create the virtual environment (.venv). On Debian/Ubuntu run: sudo apt install python3-venv - then delete any partial .venv folder and run ./start.sh again."
  fi
fi

if [ ! -x "$VENV_PY" ]; then
  fail "The .venv folder looks incomplete. Delete it and run ./start.sh again."
fi

exec "$VENV_PY" -m hashbot.launch "$@"
