#!/usr/bin/env bash
# The one test entry point. PYTHON picks the interpreter (default python3).
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Codex Libre tests need Python 3.9 or newer. '$PY' was not found." >&2
  exit 2
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
  echo "Codex Libre tests need Python 3.9 or newer. This one is $("$PY" -c 'import platform; print(platform.python_version())')." >&2
  exit 2
fi
cd "$ROOT" && exec "$PY" -m unittest discover -s tests -t . -p 'test_*.py'
