"""Shared test setup.

The tests run against the checkout directly (no installation step).  Keep the
project root on sys.path and give MediaPipe/Matplotlib a writable cache inside
the workspace so a test run never depends on the user's home directory.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

cache = ROOT / ".artifacts" / "mplconfig"
cache.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(cache))
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
