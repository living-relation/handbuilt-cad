#!/usr/bin/env python3
"""drawing_copy_check: SessionStart and UserPromptSubmit (Claude Code), sessionStart (Cursor). Tells a repo that keeps
its own copy of HB's drawing template when HB's template is newer than the copy (DECISIONS 2026-12-22, copies follow HB).

    python hooks/drawing_copy_check.py          < hook payload (JSON with cwd, session_id, hook_event_name)

HB holds the one drawing template (`drawing/DRAWING-RULES.md`). Its version is the newest line of
`drawing/TEMPLATE-LOG.md` (a short id, the date and what changed). A repo that keeps its own copy (SR Drawing in
sr-tools) commits a stamp, `hb-drawing-template.json`, anywhere in the repo, with the `template_id` it last matched.
This hook, run in that repo:
  - stamp id = HB's newest id: silent;
  - HB is newer: tells the agent what changed since the stamp (the log lines above it) and to bring the copy up to
    date through that repo's own branch, PR and checks, setting the stamp in the same PR, without asking the user
    (DECISIONS 2026-12-27, a template copy updates without a question). A part changed in that repo that HB's change would
    overwrite is left alone and named. One session per version is told (hooks/update_ask.py); the user's own no holds until
    the next version.
    Silent when every newer line says "(no copy change)";
  - stamp id is not in this plugin's log: when the stamp was matched on or after the log's newest day, this plugin may be
    the older one (a session that has not synced yet), so it says it can't tell, names HB's log on GitHub to check, and
    never sends the copy back. Matched earlier than that, or not an id at all: the id is wrong, compare the whole copy;
  - no stamp, but the repo is listed in `drawing/template-copies.json` (matched by the repo name in its origin URL):
    tells the agent to bring the copy up to date and add the stamp, so switching a known copy on needs no step by hand;
  - any other repo, no git repo, the handbuilt-cad repo itself, or a plugin copy without the log: silent.
At session start it speaks every time the copy is behind (each new session is told again until the PR merges). On a
prompt it speaks only when HB's id or the stamp changed since this session last checked (HB updated mid-session).
State: <Claude config>/plugin-update-seen/<session id>.hb-drawing-copy.json (own files older than 14 days removed).
Cursor runs it at session start only. It reads files and runs git read-only commands; it never edits anything.
Fails open: any error is exit 0 with no output. Off switch for the owner only: HBCAD_DRAWING_COPY_CHECK=off.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "hooks"))
import update_ask  # noqa: E402

LOG = Path("drawing") / "TEMPLATE-LOG.md"
RULES = Path("drawing") / "DRAWING-RULES.md"
COPIES = Path("drawing") / "template-copies.json"
STAMP = "hb-drawing-template.json"
STATE_SUFFIX = "hb-drawing-copy.json"
NO_COPY_CHANGE = "(no copy change)"
LOG_LINE = re.compile(r"^- ([0-9a-f]{12}) (\d{4}-\d{2}-\d{2}): (.+)$")
STAMP_ID = re.compile(r"[0-9a-f]{12}")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
HB_LOG_URL = "https://github.com/living-relation/handbuilt-cad/blob/main/drawing/TEMPLATE-LOG.md"
MAX_LINES = 12
KEEP_DAYS = 14
GIT_TIMEOUT_S = 5
ASK_LINE = "this repo's copy of the HB drawing template is out of date. Claude updates it through a pull request; parts you changed there stay as they are."


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _json(p: Path) -> dict:
    try:
        d = json.loads(_read(p) or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def log_lines(plugin: Path) -> list[tuple[str, str, str]]:
    """(id, date, text), newest first."""
    return [m.groups() for m in map(LOG_LINE.match, _read(plugin / LOG).splitlines()) if m]


def _git(root: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=GIT_TIMEOUT_S,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return ""
    return r.stdout if r.returncode == 0 else ""


def repo_root(cwd: Path) -> Path | None:
    out = _git(cwd, "rev-parse", "--show-toplevel").strip()
    return Path(out) if out else None


def stamps(root: Path) -> list[str]:
    out = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
               ":(glob)**/" + STAMP)
    return sorted({p for p in out.split("\0") if p})


def repo_name(root: Path) -> str:
    url = _git(root, "remote", "get-url", "origin").strip()
    return re.sub(r"\.git$", "", url.rstrip("/")).replace("\\", "/").split("/")[-1].split(":")[-1]


def known_copy(plugin: Path, name: str) -> dict:
    for c in _json(plugin / COPIES).get("copies") or []:
        if isinstance(c, dict) and name and str(c.get("repo", "")).lower() == name.lower():
            return c
    return {}


def _since(lines: list[tuple[str, str, str]], have: str) -> tuple[list[tuple[str, str, str]], bool]:
    """Log lines newer than `have`, and whether `have` was found in the log."""
    for i, (lid, _, _) in enumerate(lines):
        if lid == have:
            return lines[:i], True
    return lines, False


def _bullets(lines: list[tuple[str, str, str]]) -> str:
    shown = ["- %s %s: %s" % (d, lid, t) for lid, d, t in lines[:MAX_LINES]]
    if len(lines) > MAX_LINES:
        shown.append("- (+%d older lines in the log)" % (len(lines) - MAX_LINES))
    return "\n".join(shown)


def _plugin_may_be_older(stamp: dict, have: str, newest_day: str) -> bool:
    """A stamp id this log does not have: could it be newer than the log? Every id up to the log's newest day is in the log,
    so only one matched on that day or later can be. The day alone can't prove it: a mistyped id looks the same."""
    day = str(stamp.get("matched", "")).strip()
    return bool(STAMP_ID.fullmatch(have) and DAY.fullmatch(day) and day >= newest_day)


def findings(plugin: Path, root: Path) -> tuple[str, str, bool]:
    """(notice text, state key, whether the copy is known to need work). Empty text when there is nothing to say."""
    lines = log_lines(plugin)
    if not lines or (root / LOG).is_file():  # no log in this copy, or this is the handbuilt-cad repo itself
        return "", "", False
    want, want_date = lines[0][0], lines[0][1]
    rules, log = plugin / RULES, plugin / LOG
    found = stamps(root)
    data = {s: _json(root / s) for s in found}
    key = want + "|" + ",".join("%s=%s" % (s, d.get("template_id", "")) for s, d in data.items())

    def act(what: str) -> str:
        return ("%s yourself, without asking the user (DECISIONS 2026-12-27): no card, no question. Do the user's request first. "
                "Look at this repo's open pull requests: when one already does this update, leave it to that one, and tell it about "
                "any newer line above. In a claude.ai project thread whose task is something else, tell the main chat in one line "
                "instead; it starts the update. Only when the user says by themselves not to update: run `python \"%s\" not-now "
                "--repo \"%s\"` and leave the copy alone."
                % (what, PLUGIN / "hooks" / "update_ask.py", root))

    how = ("on a branch, change the copy to match each item, run this repo's own tests and checks, set `template_id` "
           "to %s and `matched` to today's date in the stamp in the same PR, and open and close out the PR by this "
           "repo's own rules. Tell the owner in one line that the copy is being brought up to HB's template %s. A "
           "deliberate difference stays only if this repo's own decisions record it; list it in the stamp's "
           "`kept_differences`. A part of the copy that someone changed in this repo, that no decision explains and that HB's change "
           "would overwrite: leave that part as it is, do the rest, list it in `kept_differences` as \"waits for the owner\", and "
           "name it in the PR and to the user. Take an `auto_update` line out of `.handbuilt-cad.json` in the same PR if it has one (the old "
           "switch; nothing reads it). HB's full rules: %s; the log: %s." % (want, want, rules, log))
    if found:
        parts, unsure = [], []
        for s in found:
            have = str(data[s].get("template_id", "")).strip()
            if have == want:
                continue
            newer, known = _since(lines, have)
            if known and all(NO_COPY_CHANGE in t for _, _, t in newer):
                continue
            if known:
                parts.append("`%s` matched HB template %s; HB is now %s (%s). Changes since, newest first:\n%s"
                             % (s, have, want, want_date, _bullets(newer)))
            elif _plugin_may_be_older(data[s], have, want_date):
                unsure.append("`%s` names HB template %s, matched %s." % (s, have, data[s]["matched"]))
            else:
                parts.append("`%s` names HB template %s, which is not in HB's log, so compare the whole copy with "
                             "HB's rules. HB is now %s (%s). Newest changes:\n%s"
                             % (s, have or "(none)", want, want_date, _bullets(newer)))
        ahead = ("handbuilt-cad drawing template: this repo keeps its own copy, and its stamp names a version that this "
                 "session's handbuilt-cad plugin does not know.\n" + "\n".join(unsure) + "\nThe newest the plugin knows is "
                 "%s (%s), so the plugin is probably older than the copy, but a mistyped id would look the same. Do not set "
                 "the stamp or the copy back to %s. Look the id up in HB's own log: %s. There, and the newest: nothing to do. "
                 "There, with newer lines above it: bring the copy up to those. Not there: the id is wrong, so compare the "
                 "whole copy with HB's rules on GitHub and correct the stamp through this repo's own PR. If you can't open "
                 "that log, change nothing; this notice ends when the plugin updates." % (want, want_date, want, HB_LOG_URL)
                 if unsure else "")
        if not parts:
            return ahead, key, False
        return ((ahead + "\n\n" if ahead else "") + "handbuilt-cad drawing template (DECISIONS 2026-12-22, copies follow HB): this repo keeps its own copy "
                "of HB's drawing template and it is behind.\n" + "\n".join(parts) + "\n" + act("Bring the copy up to date")
                + "\nHow: " + how), key, True
    copy = known_copy(plugin, repo_name(root))
    if not copy:
        return "", "", False
    what = str(copy.get("what") or "its copy")
    return ("handbuilt-cad drawing template (DECISIONS 2026-12-22, copies follow HB): HB lists this repo (%s: %s) as "
            "keeping its own copy of HB's drawing template, but the repo has no `%s` stamp, so nothing tells it when "
            "HB's template changes. %s\nHow: compare the copy with HB's current "
            "rules (this repo's own records name the HB version it last matched; HB's log lists every change since "
            "2026-12-21 with its id), bring the copy up to date, and add the stamp next to the copy "
            '(`{"template_id": "%s", "matched": "<today>", "copy": "<folder of the copy>", "kept_differences": []}`). '
            "Newest HB changes:\n%s\nThen %s" % (repo_name(root), what, STAMP, act("Bring the copy up to date and add the stamp"), want,
                                                  _bullets(lines), how)), key, True


def store_dir() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(env) if env else Path.home() / ".claude") / "plugin-update-seen"


def _safe(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", key)[:120] or "unknown"


def _prune(folder: Path) -> None:
    cutoff = time.time() - KEEP_DAYS * 86400
    try:
        for p in folder.glob("*." + STATE_SUFFIX):
            if p.stat().st_mtime < cutoff:
                p.unlink()
    except OSError:
        pass


def is_cursor(payload: dict) -> bool:
    return bool(os.environ.get("CURSOR_VERSION") or "cursor_version" in payload or "conversation_id" in payload)


def _cwd(payload: dict) -> Path:
    roots = payload.get("workspace_roots")
    if isinstance(roots, list) and roots and isinstance(roots[0], str):
        return Path(roots[0])
    return Path(str(payload.get("cwd") or os.getcwd()))


def check(payload: dict, plugin: Path = PLUGIN) -> tuple[str, str]:
    """(the notice for the agent or '', the line for the user's screen)."""
    root = repo_root(_cwd(payload))
    if root is None:
        return "", ""
    text, key, work = findings(plugin, root)
    shown = "handbuilt-cad: " + (
        "this repo's copy of the HB drawing template names a version this session's plugin does not know, so the plugin is "
        "probably the older one." if not work else
        ASK_LINE)
    session = str(payload.get("session_id") or payload.get("conversation_id") or "")

    def mine() -> bool:
        """Work to do: may this session ask about it? (The user's no, and another session's question, keep this one quiet.)"""
        version = key.split("|")[0]
        return not work or (not update_ask.repo_said_no(root, version) and update_ask.claim_ask(session, version, root))

    if is_cursor(payload):
        return (text, shown) if text and mine() else ("", "")
    event = str(payload.get("hook_event_name") or "")
    path = store_dir() / ("%s.%s" % (_safe(session), STATE_SUFFIX)) if session else None
    seen = _json(path).get("key") if path else None
    if path and key and key != seen:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"key": key, "updated": int(time.time())}), encoding="utf-8")
            _prune(path.parent)
        except OSError:
            pass
    if not text or (event == "UserPromptSubmit" and key == seen) or not mine():
        return "", ""
    return text, shown


def main() -> int:
    if os.environ.get("HBCAD_DRAWING_COPY_CHECK", "").lower() == "off":
        return 0
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            return 0
        text, shown = check(payload, Path(os.environ.get("HBCAD_DRAWING_COPY_PLUGIN") or PLUGIN))
        if not text:
            return 0
        if is_cursor(payload):
            out = {"additional_context": text}
        else:
            event = str(payload.get("hook_event_name") or "SessionStart")
            out = {"systemMessage": shown,
                   "hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
        sys.stdout.write(json.dumps(out) + "\n")
    except Exception:  # fail open: a notice must never block a session
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
