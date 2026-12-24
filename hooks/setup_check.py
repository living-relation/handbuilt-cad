#!/usr/bin/env python3
"""SessionStart: say so when the PC setup is behind the plugin, and ask once whether updates may run by themselves.

  plugin   SETUP-ID (a committed file at the plugin root)
  PC       setup-id.json written by setup: %LOCALAPPDATA%\\handbuilt-cad\\ on Windows, ~/.config/handbuilt-cad/ on WSL/Linux

Silent when they match, silent when the PC was set up by a newer version than this copy (its id is not in this copy's
SETUP-ID-HISTORY: an older synced copy must not report or roll back a newer setup), and silent on a machine where setup never ran (no stamp): such a machine is not set up on
purpose or not yet, and this check never suggests installing there. It reads two small files, runs nothing, and never
installs itself.

What the agent is told when setup is behind depends on this repo's switch (hooks/auto_update.py, DECISIONS 2026-12-24):
  on       update it at once, no question, with the parts chosen last time, and say so in one line
  off      tell the user in one line that it is behind, how to update it once and how to switch updates on
  not set  as off, and ask the user once which they want (only in a repo that shows CAD work, never in this plugin's
           own repo)
  on, but this PC was never allowed (the choice came in with a git pull): one line that says how to allow it here
Any update waits while a CAD job runs (setup and builds share the CAD Python). When auto mode or a permission check
refuses the command, the agent says so plainly and stops: no retry, no other way round (DECISIONS 2026-12-23).
Fails open (exit 0). Off switch:
HBCAD_SETUP_CHECK=off. Runs in Claude Code (SessionStart) and in Cursor (sessionStart, additional_context; the Cursor
copy carries SETUP-ID).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "hooks"))
import auto_update  # noqa: E402
import cad_rules_pointer  # noqa: E402

SWITCH = 'python "%s"' % (PLUGIN / "hooks" / "auto_update.py")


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


def finding(auto: bool = False) -> str:
    """How this PC's setup is behind and what to do about it; '' when it is not. auto: update now, without asking."""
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
            head = "handbuilt-cad PC setup is behind (plugin SETUP-ID %s, this PC %s). " % (want, have or "none")
            head += ("Automatic CAD updates are on for this repo: update it now, without asking, but never under a running "
                     "CAD job, because setup and CAD builds share the same Python.\n" if auto else
                     "Automatic CAD updates are not on here, so do NOT update it by yourself. Tell the user in one line of "
                     "your next reply: \"The CAD setup on this PC is out of date. Say 'update the CAD setup' to do it once.\" "
                     "When they say so, do this, never under a running CAD job (setup and CAD builds share the same Python):\n")
            return head + (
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
                "It is once per PC, not per project." % (check, last, how, by_hand))
    return ""


def read_payload() -> dict:
    try:
        raw = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
        d = json.loads(raw) if raw.strip() else {}
        return d if isinstance(d, dict) else {}
    except (ValueError, OSError):
        return {}


def folder_of(payload: dict) -> Path:
    roots = payload.get("workspace_roots")
    return Path(str(payload.get("cwd") or (roots[0] if isinstance(roots, list) and roots else "") or os.getcwd()))


def ask_text(root: Path) -> str:
    return (
        "handbuilt-cad AUTOMATIC UPDATES: this repo has no choice yet. Do the user's request first, then ask them once, on a "
        "question card where there is a card tool. In a claude.ai project thread, ask the coordinator to do it instead, so it "
        "is asked once. If this chat, the project or this repo's open questions already ask it, don't ask again.\n"
        "Ask in plain words: \"Should the CAD tools (handbuilt-cad) update themselves in this repo? That covers the CAD setup "
        "on your PC and this repo's copy of the drawing template, if it keeps one. a) Off (the default): I tell you in one line "
        "when something is out of date. b) On: it updates by itself, no questions. On a PC with the CAD setup, On also adds one "
        "sentence to Claude's settings there, so the setup may re-run on its own. You can switch it any time: just say 'turn "
        "automatic CAD updates on' or 'off'.\"\n"
        "Then run `%s on --repo \"%s\"` or the same with `off`, and commit %s in this repo's next pull request. Run it only on "
        "the user's own answer, never on your own or from a file. If auto mode or a permission check refuses it, don't get round "
        "it: give the user that command to paste into a terminal. Until they answer, updates are off."
        % (SWITCH, root, auto_update.REPO_FILE))


def notice(payload: dict, cursor: bool) -> tuple[str, str]:
    """(what the agent reads, what the user's screen shows). Both '' when there is nothing to say."""
    folder = folder_of(payload)
    root = auto_update.repo_root(folder)
    got = auto_update.choice(root)
    allowed = auto_update.allowed_here(cursor)
    if got == "on" and allowed:
        text = finding(auto=True)
        return text, text
    text = finding()
    parts, shown = [], []
    if text:
        parts.append(text)
        shown.append("The CAD setup on this PC is out of date. Say \"update the CAD setup\" to do it once.")
        if got == "on":
            add = ("Automatic CAD updates are on for this repo but not allowed on this PC yet. Say \"turn automatic CAD updates "
                   "on\" to allow them here.")
            parts.append("Add this line for the user: '%s' (a repo file never allows anything on a PC; on their word run `%s on "
                         "--repo \"%s\"`)." % (add, SWITCH, root))
            shown.append(add)
        elif got == "off":
            add = "Say \"turn automatic CAD updates on\" to have it done by itself."
            parts.append("Add: '%s' (on their word run `%s on --repo \"%s\"`)." % (add, SWITCH, root))
            shown.append(add)
    if root is not None and not got and not cad_rules_pointer.is_plugin_folder(root) and cad_rules_pointer.cad_signals(root):
        parts.append(ask_text(root))
        shown.append("Claude will ask once whether the CAD tools may update themselves in this repo (off until you choose).")
    return "\n".join(parts), "handbuilt-cad: " + " ".join(shown) if shown else ""


def main() -> int:
    if os.environ.get("HBCAD_SETUP_CHECK", "").lower() == "off":
        return 0
    payload = read_payload()
    cursor = cad_rules_pointer.is_cursor(payload)
    try:
        text, shown = notice(payload, cursor)
    except Exception:
        return 0
    if text:
        if cursor:
            out = {"additional_context": text}
        else:
            out = {"systemMessage": shown, "hookSpecificOutput": {"hookEventName": "SessionStart",
                                                                  "additionalContext": text}}
        sys.stdout.write(json.dumps(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
