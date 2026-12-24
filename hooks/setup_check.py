#!/usr/bin/env python3
"""SessionStart: say so when the PC setup is behind the plugin. Compares two short ids and speaks only on a difference.

  plugin   SETUP-ID (a committed file at the plugin root)
  PC       setup-id.json written by setup: %LOCALAPPDATA%\\handbuilt-cad\\ on Windows, ~/.config/handbuilt-cad/ on WSL/Linux

Silent when they match, silent when the PC was set up by a newer version than this copy (its id is not in this copy's
SETUP-ID-HISTORY: an older synced copy must not report or roll back a newer setup), and silent on a machine where setup never ran (no stamp): such a machine is not set up on
purpose or not yet, and this check never suggests installing there. It reads two small files, runs nothing, and never
installs itself. The agent is told to update it at once, without asking (the owner, 2026-12-22: out-of-date plugin pieces
are updated automatically), with the parts chosen last time, and to say so in one line. It is also told to wait while a CAD job runs (setup and
builds share the CAD Python), and, when auto mode or a permission check refuses the command, to say so plainly and stop:
no retry, no other way round (DECISIONS 2026-12-23). Fails open (exit 0). Off switch:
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
    known = _read(PLUGIN / "SETUP-ID-HISTORY").split()
    for p in stamps():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        have = str(d.get("setup_id", "")) if isinstance(d, dict) else ""
        if have and known and have not in known:
            continue  # set up by a newer version than this copy
        if have != want:
            d = d if isinstance(d, dict) else {}
            clone = str(d.get("clone") or "<the toolkit folder>")
            last = ", ".join(str(x) for x in d.get("pieces") or []) or "all"
            win = bool(os.environ.get("LOCALAPPDATA"))
            pieces = ("-Pieces " + ",".join(str(x) for x in d.get("pieces"))) if d.get("pieces") else "-Pieces all"
            if win:
                check = ('powershell -NoProfile -ExecutionPolicy Bypass -File "%s"' % (PLUGIN / "scripts" / "cad-jobs.ps1"))
                by_hand = "double-click \"handbuilt-cad setup\" on the Desktop and press Enter at each question"
            else:
                check = 'bash "%s"' % (PLUGIN / "scripts" / "cad-jobs.sh")
                by_hand = 'run `bash "%s/setup.sh"` in a terminal' % clone
            if win and (Path(clone) / ".git").exists():  # a clone older than 2026-12-23 has a shortcut that stops there
                by_hand = 'paste `git -C "%s" pull --ff-only` into PowerShell, then %s' % (clone, by_hand)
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
                "owner, 2026-12-22: out-of-date plugin pieces are updated automatically), but never under a running CAD job, "
                "because setup and CAD builds share the same Python.\n"
                "1. Look for running CAD jobs first, before any pull: `%s` (read-only). Exit 7 (one is running) or 8 (could "
                "not check): do not pull and do not run setup. Tell the user in one line that the CAD setup waits for that "
                "job, never stop the job, look once more before your last reply, and leave it for the next session if it "
                "still runs. Setup makes the same check itself and also stops with exit 7.\n"
                "2. None running: tell the user in one line that the CAD setup is re-running with the same parts as last time "
                "(%s) and takes a few minutes, then run %s in the background; `scripts/verify-install.sh` must pass. Report "
                "the result in one plain line; on a failure, say what failed and stop. Setup refuses a PC marked "
                "do-not-install by itself.\n"
                "3. If auto mode, a permission check or the user refuses any of these commands: that is the answer for this "
                "session. Do not retry it, reword it, split it or get it done with another tool or script, and do not change "
                "a permission or auto mode setting. Say it plainly in your next reply: the CAD setup on this PC is out of "
                "date, you tried to update it, what refused it and the reason it gave, and nothing changed. Then say how to "
                "do it by hand once no CAD job is running: %s.\n"
                "It is once per PC, not per project." % (want, have or "none", check, last, how, by_hand))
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
