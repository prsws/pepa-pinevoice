#!/bin/bash
# One-time setup: a private Python environment for the PineVoice kit.
# Finds Python 3.12 or 3.11 by itself (3.13 dropped a module the flash tool needs); if there is none, uses uv to fetch a private one.
# Your default Python stays as it is. To choose one yourself: PYTHON=/path/to/python3.12 ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"
case "$PWD" in *" "*) echo "Put this folder on a path without spaces: the flash tool can't handle them." >&2; exit 1;; esac

fits() { "$1" -c 'import sys, venv, ensurepip; sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,12) else 1)' >/dev/null 2>&1; }

PY=""
if [ -n "${PYTHON:-}" ]; then
  fits "$PYTHON" || { echo "$PYTHON is not a working Python 3.11 or 3.12." >&2; exit 1; }
  PY="$PYTHON"
else
  for v in 3.12 3.11; do
    for c in "python$v" "/opt/homebrew/bin/python$v" "/opt/homebrew/opt/python@$v/bin/python$v" "/usr/local/bin/python$v" \
             "/Library/Frameworks/Python.framework/Versions/$v/bin/python$v"; do
      if fits "$c"; then PY="$c"; break 2; fi
    done
  done
fi

rm -rf .venv
if [ -n "$PY" ]; then
  echo "Using $("$PY" --version) ($PY)"
  "$PY" -m venv .venv
else
  UV=""
  for c in uv "$HOME/.local/bin/uv" /opt/homebrew/bin/uv; do
    if command -v "$c" >/dev/null 2>&1; then UV="$c"; break; fi
  done
  if [ -z "$UV" ]; then
    echo "No Python 3.11 or 3.12 on this Mac, and no uv to fetch one." >&2
    echo "Run this, then ./setup.sh again:   brew install python@3.12" >&2
    exit 1
  fi
  echo "No Python 3.11 or 3.12 found; fetching a private 3.12 with uv..."
  "$UV" venv --quiet --seed --python 3.12 .venv
fi
.venv/bin/python -m pip -q install --disable-pip-version-check -r requirements.txt
.venv/bin/python pv.py selfcheck
