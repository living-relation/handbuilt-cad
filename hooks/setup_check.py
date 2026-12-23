#!/usr/bin/env python3
"""SessionStart: say so when the PC setup is behind the plugin. Compares two short ids and speaks only on a difference.

  plugin   SETUP-ID (a committed file at the plugin root)
  PC       setup-id.json written by setup: %LOCALAPPDATA%\\handbuilt-cad\\ on Windows, ~/.config/handbuilt-cad/ on WSL/Linux

Silent when they match, and silent on a machine where setup never ran (no stamp): such a machine is not set up on
purpose or not yet, and this check never suggests installing there. It reads two small files, runs nothing, and never
installs itself. The agent is told to update it at once, without asking (the owner, 2026-12-22: out-of-date plugin pieces
are updated automatically), with the parts chosen last time, and to say so in one line. Fails open (exit 0). Off switch:
HBCAD_SETUP_CHECK=off. Runs in Claude Code (SessionStart) and in Cursor (sessionStart, additional_context; the Cursor
copy carries SETUP-ID).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def stamps() -> list[Path]:
    out = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        out.append(Path(local) / "handbuilt-cad" / "setup-id.json")
    out.append(Path.home() / ".config" / "handbuilt-cad" / "setup-id.json")
    return [p for p in out if p.is_file()]


def finding() -> str:
    want = _read(PLUGIN / "SETUP-ID")
    if not want:
        return ""
    for p in stamps():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        have = str(d.get("setup_id", "")) if isinstance(d, dict) else ""
        if have != want:
            d = d if isinstance(d, dict) else {}
            clone = str(d.get("clone") or "<the toolkit folder>")
            last = ", ".join(str(x) for x in d.get("pieces") or []) or "all"
            win = bool(os.environ.get("LOCALAPPDATA"))
            pieces = ("-Pieces " + ",".join(str(x) for x in d.get("pieces"))) if d.get("pieces") else "-Pieces all"
            if not win:
                how = ('`bash "%s/setup.sh"` (plain Linux; on WSL the Windows setup.ps1 does both halves)' % clone)
            elif (Path(clone) / ".git").exists():
                how = ('this PC runs from the clone %s: if it is on main with no local changes, `git -C "%s" pull --ff-only` '
                       '(otherwise leave the clone as it is and say so), then `powershell -NoProfile -ExecutionPolicy Bypass '
                       '-File "%s\\setup.ps1" %s -NoPopup`' % (clone, clone, clone, pieces))
            else:
                how = ('`powershell -NoProfile -ExecutionPolicy Bypass -File "%s" %s -NoPopup` (this plugin copy; no clone '
                       'or pull needed; it moves itself into the package home, last set up from %s)'
                       % (PLUGIN / "setup.ps1", pieces, clone))
            return (
                "handbuilt-cad PC setup is behind (plugin SETUP-ID %s, this PC %s). Update it now, without asking (the "
                "owner, 2026-12-22: out-of-date plugin pieces are updated automatically): tell the user in one line that "
                "the CAD setup is re-running with the same parts as last time (%s) and takes a few minutes, then run %s in "
                "the background; `scripts/verify-install.sh` must pass. Report the result in one plain line; on a failure, "
                "say what failed and stop. Setup refuses a PC marked do-not-install by itself. It is once per PC, not per "
                "project." % (want, have or "none", last, how))
    return ""


def is_cursor() -> bool:
    """Cursor sets CURSOR_VERSION for its hooks; its payload on stdin also names cursor_version."""
    if os.environ.get("CURSOR_VERSION"):
        return True
    try:
        raw = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except (ValueError, OSError):
        return False
    return isinstance(payload, dict) and ("cursor_version" in payload or "conversation_id" in payload)


def main() -> int:
    if os.environ.get("HBCAD_SETUP_CHECK", "").lower() == "off":
        return 0
    try:
        text = finding()
    except Exception:
        return 0
    if text:
        if is_cursor():
            out = {"additional_context": text}
        else:
            out = {"systemMessage": text, "hookSpecificOutput": {"hookEventName": "SessionStart",
                                                                 "additionalContext": text}}
        sys.stdout.write(json.dumps(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
