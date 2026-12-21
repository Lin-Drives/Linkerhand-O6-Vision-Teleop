#!/usr/bin/env bash
# Read-only identity/telemetry probe for a real Linker Hand O6 on RS485.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z "${PYTHON:-}" ]]; then
  if [[ -n "${TOOLS_ROOT:-}" ]]; then
    PYTHON="$TOOLS_ROOT/Python/venvs/common/bin/python"
  else
    echo "Set PYTHON=/path/to/python or TOOLS_ROOT=/path/to/tools." >&2
    echo "See README.md for the recommended Python environment." >&2
    exit 1
  fi
fi

if [[ ! -x "$PYTHON" ]]; then
  echo "Python interpreter not found or not executable: $PYTHON" >&2
  echo "Set PYTHON=/path/to/python or install the shared common environment." >&2
  exit 1
fi

cd "$ROOT"
exec "$PYTHON" -m gesture_hand.probe "$@"
