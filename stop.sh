#!/usr/bin/env bash
# Stops a HASHBOT instance running in the background (web app + worker).
# Normal way to stop: press Ctrl+C in the terminal where ./start.sh runs.
set -Eeuo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "[HASHBOT] Nothing to stop: .venv was not found in this folder."
  exit 0
fi

exec ".venv/bin/python" -m hashbot.launch stop
