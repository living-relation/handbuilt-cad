#!/usr/bin/env python3
"""SETUP-ID and the drawing template id: short fingerprints (D 2026-12-14 setup marker, D 2026-12-22 template copies).

The plugin carries `SETUP-ID` (a committed file). Setup writes the value it ran from to a stamp:
  Windows  %LOCALAPPDATA%\\handbuilt-cad\\setup-id.json      (written by setup.ps1)
  WSL/Linux ~/.config/handbuilt-cad/setup-id.json           (written by setup.sh)
The SessionStart check compares the two and speaks only when they differ. A test fails when SETUP-ID is stale.

    python scripts/markers.py show     print the computed id
    python scripts/markers.py write    rewrite SETUP-ID and add it to SETUP-ID-HISTORY
    python scripts/markers.py check    exit 1 when SETUP-ID is stale

The drawing template id is a fingerprint of `drawing/DRAWING-RULES.md` and `drawing/DRAWING-DETAILS.md` (the one drawing template). It is the newest
line of `drawing/TEMPLATE-LOG.md`, which repos that keep their own copy of the template compare with their
`hb-drawing-template.json` stamp (hooks/drawing_copy_check.py). A test fails when the rules changed without a new line.

    python scripts/markers.py drawing-show                     print the computed id and the log's newest id
    python scripts/markers.py drawing-check                    exit 1 when the log's newest id is stale
    python scripts/markers.py drawing-log "<what changed>"     add the newest line (today's ET date, computed id)
        end the text with "(no copy change)" when a copy has nothing to follow (wording, process notes)
"""
from __future__ import annotations

import hashlib
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# What setup runs or reads. Relative to the plugin root.
SETUP_FILES = [
    "setup.ps1",
    "setup.sh",
    "install.cmd",
    "pc-setup.ps1",
    "install-plugins.ps1",
    "scripts/cad-jobs.ps1",
    "scripts/cad-jobs.sh",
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
SETUP_HISTORY = "SETUP-ID-HISTORY"  # every SETUP-ID so far, oldest first: tells an older plugin copy that a PC is newer


def setup_id(root: Path = ROOT) -> str:
    return _fingerprint(root, SETUP_FILES)


DRAWING_TEMPLATE_FILES = ["drawing/DRAWING-RULES.md", "drawing/DRAWING-DETAILS.md"]
DRAWING_LOG = "drawing/TEMPLATE-LOG.md"
LOG_LINE = re.compile(r"^- ([0-9a-f]{12}) (\d{4}-\d{2}-\d{2}): (.+)$")
NO_COPY_CHANGE = "(no copy change)"


def _fingerprint(root: Path, files: list[str]) -> str:
    h = hashlib.sha256()
    for rel in sorted(files):
        p = root / rel
        h.update(rel.encode("utf-8") + b"\0")
        h.update(p.read_bytes().replace(b"\r\n", b"\n") if p.is_file() else b"<missing>")
        h.update(b"\0")
    return h.hexdigest()[:12]


def drawing_template_id(root: Path = ROOT) -> str:
    return _fingerprint(root, DRAWING_TEMPLATE_FILES)


def drawing_log(root: Path = ROOT) -> list[tuple[str, str, str]]:
    """(id, date, text) for each log line, newest first."""
    p = root / DRAWING_LOG
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    return [m.groups() for m in map(LOG_LINE.match, text.splitlines()) if m]


def _today_et() -> str:
    """Today's date in US Eastern time (the owner's rule: dates in ET). Without a time zone database (Windows Python
    with no tzdata), a fixed offset: -4 h April to October, else -5 h (off by a day only near midnight in March/November)."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    except Exception:
        now = datetime.now(timezone.utc)
        return (now + timedelta(hours=-4 if 4 <= now.month <= 10 else -5)).strftime("%Y-%m-%d")


def add_drawing_log_line(text: str, root: Path = ROOT) -> str:
    want = drawing_template_id(root)
    log = drawing_log(root)
    if log and log[0][0] == want:
        raise SystemExit("the newest log line already has id %s: the rules did not change since" % want)
    text = " ".join(text.split())
    if not text:
        raise SystemExit("say what changed, in plain words, with the rule numbers")
    line = "- %s %s: %s" % (want, _today_et(), text)
    p = root / DRAWING_LOG
    lines = p.read_text(encoding="utf-8").splitlines()
    at = next((i for i, l in enumerate(lines) if LOG_LINE.match(l)), len(lines))
    lines.insert(at, line)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return line


def committed(root: Path = ROOT) -> str:
    p = root / SETUP_FILE
    return p.read_text(encoding="utf-8").strip() if p.is_file() else ""


def setup_history(root: Path = ROOT) -> list[str]:
    p = root / SETUP_HISTORY
    return p.read_text(encoding="utf-8").split() if p.is_file() else []


def set_up_by_newer(have: str, root: Path = ROOT) -> bool:
    """True when a stamp's id is not in this copy's list: a newer version set this PC up, so this copy leaves it alone."""
    known = setup_history(root)
    return bool(have and known and have not in known)


def main(argv=None) -> int:
    args = argv if argv is not None else sys.argv[1:] or ["show"]
    cmd = args[0]
    if cmd.startswith("drawing-"):
        return drawing_main(cmd, args[1:])
    want = setup_id()
    if cmd == "show":
        print("SETUP-ID %s" % want)
        return 0
    if cmd == "write":
        (ROOT / SETUP_FILE).write_text(want + "\n", encoding="utf-8")
        if want not in setup_history():
            with open(ROOT / SETUP_HISTORY, "a", encoding="utf-8", newline="\n") as f:
                f.write(want + "\n")
        print("wrote SETUP-ID %s" % want)
        return 0
    if cmd == "check":
        if committed() != want:
            print("SETUP-ID is stale: run python scripts/markers.py write")
            return 1
        return 0
    print(__doc__)
    return 2


def drawing_main(cmd: str, rest: list[str]) -> int:
    want = drawing_template_id()
    log = drawing_log()
    newest = log[0][0] if log else ""
    if cmd == "drawing-show":
        print("drawing template id %s; newest log line %s" % (want, newest or "none"))
        return 0
    if cmd == "drawing-check":
        if newest != want:
            print("%s is stale: the drawing rules changed. Run python scripts/markers.py drawing-log "
                  "\"<what changed> (DRAWING-RULES <n>)\"" % DRAWING_LOG)
            return 1
        return 0
    if cmd == "drawing-log":
        print("added: " + add_drawing_log_line(" ".join(rest)))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
