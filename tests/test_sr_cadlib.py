"""Run the SR CADLib library check (its own tests with the Fusion API stub, plus its tree scan).

The library keeps its own `tests` package and `adsk` stub, so it runs in its own pytest process.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "fusion" / "sr-cadlib"


def test_sr_cadlib_check_passes():
    r = subprocess.run(
        [sys.executable, str(LIB / "tools" / "check.py")],
        cwd=LIB,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
