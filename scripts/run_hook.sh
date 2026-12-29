#!/usr/bin/env sh
set -eu
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PY="${SMART_MICROBREAK_PYTHON:-}"
if [ -z "$PY" ]; then
  if command -v python3 >/dev/null 2>&1; then
    PY="python3"
  elif command -v python >/dev/null 2>&1; then
    PY="python"
  else
    printf '{}\n'
    exit 0
  fi
fi
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 exec "$PY" "$SCRIPT_DIR/hook_handler.py" "$@"
