#!/usr/bin/env python3
"""SessionStart: when this PC's CAD setup is behind the plugin, have one session ask the user "Update it now?".

  plugin   SETUP-ID (a committed file at the plugin root)
  PC       setup-id.json written by setup: %LOCALAPPDATA%\\handbuilt-cad\\ on Windows, ~/.config/handbuilt-cad/ on WSL/Linux

Silent when they match, silent when the PC was set up by a newer version than this copy (its id is not in this copy's
SETUP-ID-HISTORY: an older synced copy must not report or roll back a newer setup), and silent on a machine where setup never ran (no stamp): such a machine is not set up on
purpose or not yet, and this check never suggests installing there. It reads two small files, runs nothing, and never
installs itself.

Behind: one yes/no question, no switch (DECISIONS 2026-12-24). Every repo on the PC shares this setup, so one session per PC
asks, once per version (hooks/update_ask.py), and the others stay quiet; in WSL the Windows side asks. Yes: the agent runs the
setup with the parts chosen last time. No: not asked again until the next version. No answer in 10 minutes counts as yes, for
this question only and only where the card says so and the session can wake itself up; every other question just waits.
Setup lets one run at a time and does nothing when it is already current. Any update waits while a CAD job runs (setup and
builds share the CAD Python). When auto mode or a permission check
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
import cad_rules_pointer  # noqa: E402
import update_ask  # noqa: E402

SHOWN = "handbuilt-cad: the CAD setup on this PC is out of date. Claude will ask you once whether to update it now."
ASK = (
    "Ask the user before you update it. Only this session was told to ask; the others on this PC stay quiet. Do the user's "
    "request first, then ask once, on a question card where there is a card tool. If this chat or the project already asked "
    "it, don't ask again. In a session that a claude.ai project thread started on this PC, don't ask here: say in your report that the "
    "CAD setup on this PC is out of date, and that thread asks.\n"
    "The question: \"The CAD setup on this PC is out of date. Update it now?\" a) \u2b50 Yes: I update it for you, with the same "
    "parts as last time. b) No: I ask again only when the next version is out.\n"
    "Time limit, for this question only: where the card does not hold up your turn and you can wake yourself up (a project "
    "thread: `request_decision` with `send_later`), add to the question \"No answer in 10 minutes = Yes, it installs.\", set the "
    "wake-up for 10 minutes and end your turn. Still no answer then: close the card and do the update as on a yes. Everywhere "
    "else (AskUserQuestion, Cursor, plain text) leave that sentence out and wait: there, a question without an answer is not a "
    "yes. Never change Claude Code's own question timeout setting; it covers every question.\n"
    "No: run `python \"%s\" not-now` and leave the setup alone. Yes: do all of the steps below yourself, with nothing for the user to "
    "paste, and never under a running CAD job, because setup and CAD builds share the same Python.\n"
    % (PLUGIN / "hooks" / "update_ask.py"))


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
    """How this PC's setup is behind and what to do about it; '' when it is not."""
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
            pieces += " -NoPopup -IfBehind"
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
                       '(otherwise leave the clone as it is, say so and stop), then `powershell -NoProfile -ExecutionPolicy Bypass '
                       '-File "%s\\setup.ps1" %s`' % (clone, clone, clone, pieces))
            else:
                how = ('`powershell -NoProfile -ExecutionPolicy Bypass -File "%s" %s` (this plugin copy; no clone '
                       'or pull needed; it moves itself into the package home, last set up from %s)'
                       % (PLUGIN / "setup.ps1", pieces, clone))
            head = "handbuilt-cad PC setup is behind (plugin SETUP-ID %s, this PC %s). " % (want, have or "none")
            head += ASK
            return head + (
                "1. Look for running CAD jobs first, before any pull: `%s` (read-only). Exit 7 (one is running) or 8 (could "
                "not check): do not pull and do not run setup. Tell the user in one line that the CAD setup waits for that "
                "job, never stop the job, look once more before your last reply, and leave it for the next session if it "
                "still runs. Exit 9, here or from setup itself: another session is already running the setup. Skip it: no pull, no "
                "setup, no second try, and one line to the user at most. Setup makes the same checks itself.\n"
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


def notice(payload: dict) -> str:
    """What the agent reads; '' when there is nothing to say or another session has the question."""
    text = finding()
    session = str(payload.get("session_id") or payload.get("conversation_id") or "")
    if not text or update_ask.is_wsl() or not update_ask.claim_ask(session, _read(PLUGIN / "SETUP-ID")):
        return ""
    return text


def main() -> int:
    if os.environ.get("HBCAD_SETUP_CHECK", "").lower() == "off":
        return 0
    payload = read_payload()
    cursor = cad_rules_pointer.is_cursor(payload)
    try:
        text = notice(payload)
    except Exception:
        return 0
    if text:
        if cursor:
            out = {"additional_context": text}
        else:
            out = {"systemMessage": SHOWN, "hookSpecificOutput": {"hookEventName": "SessionStart",
                                                                  "additionalContext": text}}
        sys.stdout.write(json.dumps(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
