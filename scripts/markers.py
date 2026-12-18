#!/usr/bin/env python3
"""SETUP-ID: a short fingerprint of the files that define the PC setup (D 2026-12-14 setup marker).

The plugin carries `SETUP-ID` (a committed file). Setup writes the value it ran from to a stamp:
  Windows  %LOCALAPPDATA%\\handbuilt-cad\\setup-id.json      (written by setup.ps1)
  WSL/Linux ~/.config/handbuilt-cad/setup-id.json           (written by setup.sh)
The SessionStart check compares the two and speaks only when they differ. A test fails when SETUP-ID is stale.

    python scripts/markers.py show     print the computed id
    python scripts/markers.py write    rewrite SETUP-ID
    python scripts/markers.py check    exit 1 when SETUP-ID is stale
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# What setup runs or reads. Relative to the plugin root.
SETUP_FILES = [
    "setup.ps1",
    "setup.sh",
    "install.cmd",
    "pc-setup.ps1",
    "install-plugins.ps1",
    "scripts/retire-cli-copy.ps1",
    "scripts/retire-cli-copy.py",
    "scripts/verify-install.sh",
    "scripts/hbcad-env.sh",
    "uv.lock",
    "pyproject.toml",
    ".python-version",
    "apt-sim.txt",
    "requirements-sim.txt",
    ".gitleaks-version",
]
SETUP_FILE = "SETUP-ID"


def setup_id(root: Path = ROOT) -> str:
    h = hashlib.sha256()
    for rel in sorted(SETUP_FILES):
        p = root / rel
        h.update(rel.encode("utf-8") + b"\0")
        h.update(p.read_bytes().replace(b"\r\n", b"\n") if p.is_file() else b"<missing>")
        h.update(b"\0")
    return h.hexdigest()[:12]


def committed(root: Path = ROOT) -> str:
    p = root / SETUP_FILE
    return p.read_text(encoding="utf-8").strip() if p.is_file() else ""


def main(argv=None) -> int:
    cmd = (argv if argv is not None else sys.argv[1:] or ["show"])[0]
    want = setup_id()
    if cmd == "show":
        print("SETUP-ID %s" % want)
        return 0
    if cmd == "write":
        (ROOT / SETUP_FILE).write_text(want + "\n", encoding="utf-8")
        print("wrote SETUP-ID %s" % want)
        return 0
    if cmd == "check":
        if committed() != want:
            print("SETUP-ID is stale: run python scripts/markers.py write")
            return 1
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
