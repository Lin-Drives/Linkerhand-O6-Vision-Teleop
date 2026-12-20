#!/usr/bin/env bash
# Run the gesture teleoperation demo with the shared Python environment.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-/Users/hpp/Work/05_Tools/Python/venvs/common/bin/python}"

if [[ ! -x "$PYTHON" ]]; then
  echo "Python interpreter not found or not executable: $PYTHON" >&2
  echo "Set PYTHON=/path/to/python or install the shared common environment." >&2
  exit 1
fi

export MPLCONFIGDIR="${MPLCONFIGDIR:-$ROOT/.artifacts/mplconfig}"
mkdir -p "$MPLCONFIGDIR"
cd "$ROOT"
exec "$PYTHON" -m gesture_hand "$@"
