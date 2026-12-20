#!/usr/bin/env bash
# Read-only identity/telemetry probe for a real Linker Hand O6 on RS485.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-/Users/hpp/Work/05_Tools/Python/venvs/common/bin/python}"

if [[ ! -x "$PYTHON" ]]; then
  echo "Python interpreter not found or not executable: $PYTHON" >&2
  echo "Set PYTHON=/path/to/python or install the shared common environment." >&2
  exit 1
fi

cd "$ROOT"
exec "$PYTHON" -m gesture_hand.probe "$@"
