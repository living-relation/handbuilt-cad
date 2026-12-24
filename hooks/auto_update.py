#!/usr/bin/env python3
"""auto_update: the on/off switch for handbuilt-cad's automatic updates (DECISIONS 2026-12-24, automatic update switch).

    python hooks/auto_update.py status [--repo .]     what is chosen for this repo, and whether this PC allows it
    python hooks/auto_update.py on     [--repo .]     only after the user chose On
    python hooks/auto_update.py off    [--repo .]     only after the user chose Off (also the default)
    python hooks/auto_update.py remove                uninstall: take everything this script added off this PC

What "on" covers: the CAD setup of a PC (setup.ps1 / setup.sh) and this repo's own copy of the drawing template update
themselves with no question. Off: the user is told in one line that something is behind.

The choice belongs to the repo: `"auto_update": "on"` or `"off"` in `.handbuilt-cad.json` at the repo root, committed.
Not there: off, and the user is asked once. The CAD setup belongs to the PC: it updates itself when a session opens in
any repo that is on; a repo that is off never starts it (an update helps every repo, so one yes is enough, and an off
repo can't block it).

Claude's auto mode refuses to re-run setup by itself, because nobody asked for it in that chat. The documented way to
allow a routine action is one plain sentence under `autoMode.allow` in the user's own Claude settings
(code.claude.com/docs/en/auto-mode-config). A repo can't carry it, so a repo file that says "on" never allows anything on a
PC: only `on`, run on that PC, adds the sentence, in every Claude Code profile of this user, and only where CAD setup has
run. Switching off the last repo that was switched on here takes that sentence out again and leaves every other setting.
Which repos and settings files: auto-update.json next to the setup stamp (%LOCALAPPDATA%\\handbuilt-cad or
~/.config/handbuilt-cad). Cursor has no such list; there the repo's choice is enough. Stdlib only; keeps no backups.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

REPO_FILE = ".handbuilt-cad.json"
KEY = "auto_update"
PC_FILE = "auto-update.json"
TAG = "handbuilt-cad automatic updates:"
ALLOW = (TAG + " the user of this computer turned these on. Re-running the handbuilt-cad CAD setup on this computer with the "
         "same parts as last time is routine and expected when the handbuilt-cad notice at the start of a session says that "
         "setup is behind. That covers looking for running CAD jobs with the plugin's scripts/cad-jobs.ps1 or "
         "scripts/cad-jobs.sh, `git pull --ff-only` in this computer's handbuilt-cad clone, and running setup.ps1 or setup.sh "
         "from the installed handbuilt-cad plugin or that clone, including the CAD software that setup installs for itself. It "
         "covers no other script, no other parts, and no change to permission or auto mode settings.")
GIT_TIMEOUT_S = 5


class BadSettings(Exception):
    pass


def _json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _git(root: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=GIT_TIMEOUT_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return ""
    return r.stdout if r.returncode == 0 else ""


def repo_root(folder: Path) -> Path | None:
    out = _git(folder, "rev-parse", "--show-toplevel").strip()
    return Path(out) if out else None


def repo_id(root: Path) -> str:
    """host/owner/name from the origin URL (any sign-in part dropped), else the folder."""
    url = _git(root, "remote", "get-url", "origin").strip()
    if not url:
        return str(root)
    url = re.sub(r"^[a-z+]+://", "", url.replace("\\", "/"), flags=re.I)
    url = re.sub(r"^[^/@]*@", "", url)
    return re.sub(r"\.git$", "", url.rstrip("/")).replace(":", "/", 1).lower()


def pc_dirs() -> list[Path]:
    """Where setup keeps its stamp on this machine, first the one this script writes to."""
    local = os.environ.get("LOCALAPPDATA")
    return ([Path(local) / "handbuilt-cad"] if local else []) + [Path.home() / ".config" / "handbuilt-cad"]


def has_setup() -> bool:
    return any((d / "setup-id.json").is_file() for d in pc_dirs())


def pc_record() -> dict:
    d = _json(pc_dirs()[0] / PC_FILE)
    return {"repos": dict(d.get("repos") or {}), "settings": dict(d.get("settings") or {})}


def _valid(d: dict) -> str:
    v = str(d.get(KEY, "")).lower()
    return v if v in ("on", "off") else ""


def choice(root: Path | None) -> str:
    """'on', 'off' or '' (never chosen): this checkout, else the trunk on GitHub as last fetched, else this PC's own record
    (a choice whose pull request has not merged yet, seen from another branch)."""
    if root is None:
        return ""
    here = _valid(_json(root / REPO_FILE))
    if here:
        return here
    trunk = _git(root, "rev-parse", "--abbrev-ref", "origin/HEAD").strip() or "origin/main"
    try:
        d = json.loads(_git(root, "show", "%s:%s" % (trunk, REPO_FILE)) or "{}")
    except ValueError:
        d = {}
    there = _valid(d if isinstance(d, dict) else {})
    if there:
        return there
    rec = pc_record()["repos"].get(repo_id(root))
    return rec if rec in ("on", "off") else ""


def config_dirs() -> list[Path]:
    """Every Claude Code profile folder of this user: CLAUDE_CONFIG_DIR, ~/.claude and ~/.claude-*."""
    home, env, out, seen = Path.home(), os.environ.get("CLAUDE_CONFIG_DIR"), [], set()
    cands = ([Path(env)] if env else []) + [home / ".claude"]
    try:
        cands += sorted(p for p in home.glob(".claude-*") if (p / "settings.json").is_file() or (p / "plugins").is_dir())
    except OSError:
        pass
    for c in cands:
        if c.is_dir() and c.resolve() not in seen:
            seen.add(c.resolve())
            out.append(c)
    return out


def _ours(entry) -> bool:
    return isinstance(entry, str) and entry.startswith(TAG)


def _allow_list(settings: dict) -> list:
    block = settings.get("autoMode")
    got = block.get("allow") if isinstance(block, dict) else None
    return got if isinstance(got, list) else []


def allowed_here(cursor: bool = False) -> bool:
    """Did the user allow the setup re-run on this PC, for the profile this session runs in? Cursor has no such list."""
    if cursor:
        return True
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    folder = Path(env) if env else Path.home() / ".claude"
    return any(_ours(e) for e in _allow_list(_json(folder / "settings.json")))


def _write(path: Path, data: dict) -> None:
    """Whole file or nothing: written next to the target, then moved over it. Follows a link instead of replacing it."""
    path = Path(os.path.realpath(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.is_file() else None
    crlf = path.is_file() and b"\r\n" in path.read_bytes()
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as fh:
            fh.write(text)
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def _settings(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
    except ValueError as e:
        raise BadSettings("%s is not valid JSON (%s)" % (path, e))
    block = d.get("autoMode", {}) if isinstance(d, dict) else None
    if not isinstance(block, dict) or not isinstance(block.get("allow", []), list):
        raise BadSettings("%s has an unexpected shape" % path)
    return d


def add_allow(path: Path) -> str:
    """Put the sentence in one settings file. Returns what this script made there: 'autoMode', 'allow' or 'line'."""
    d = _settings(path)
    made = "line" if "allow" in d.get("autoMode", {}) else "allow" if "autoMode" in d else "autoMode"
    block = d.setdefault("autoMode", {})
    # "$defaults" keeps Claude's built-in rules; a list the user wrote without it is left the way they wrote it
    block["allow"] = [e for e in block.get("allow", ["$defaults"]) if not _ours(e)] + [ALLOW]
    _write(path, d)
    return made


def drop_allow(path: Path, made: str) -> bool:
    """Take only our sentence out, and the empty list or block we made for it."""
    d = _settings(path)
    old = _allow_list(d)
    keep = [e for e in old if not _ours(e)]
    if len(keep) == len(old):
        return False
    if made in ("allow", "autoMode") and keep in ([], ["$defaults"]):
        del d["autoMode"]["allow"]
        if made == "autoMode" and not d["autoMode"]:
            del d["autoMode"]
    else:
        d["autoMode"]["allow"] = keep
    _write(path, d)
    return True


def _save_pc(rec: dict) -> None:
    path = pc_dirs()[0] / PC_FILE
    if rec["repos"] or rec["settings"]:
        _write(path, rec)
    elif path.is_file():
        path.unlink()


def _drop_everywhere(rec: dict) -> list[str]:
    problems = []
    paths = {str(c / "settings.json") for c in config_dirs()} | set(rec["settings"])
    for p in sorted(paths):
        try:
            if drop_allow(Path(p), rec["settings"].get(p, "line")):
                print("This PC: took the automatic-update sentence out of %s." % p)
            rec["settings"].pop(p, None)
        except (BadSettings, OSError) as e:
            problems.append("could not change %s, so it still has the sentence that starts with \"%s\": %s" % (p, TAG, e))
    return problems


def switch(root: Path, value: str) -> int:
    rec, problems = pc_record(), []
    f = root / REPO_FILE
    d = _json(f)
    if f.is_file() and not d and f.read_text(encoding="utf-8-sig").strip() not in ("", "{}"):
        print("%s is not valid JSON; nothing changed. Fix it, then run this again." % f, file=sys.stderr)
        return 1
    d.setdefault("version", 1)
    d[KEY] = value
    _write(f, d)
    print("This repo: automatic CAD updates are %s (%s). Commit it on a branch, in a pull request." % (value.upper(), REPO_FILE))
    rec["repos"][repo_id(root)] = value
    if value == "off":
        if "on" in rec["repos"].values():
            others = sorted(k for k, v in rec["repos"].items() if v == "on")
            print("This PC: the CAD setup still updates itself, because it is on for: %s." % ", ".join(others))
        else:
            problems = _drop_everywhere(rec)
    elif not has_setup():
        print("This computer has no CAD setup, so nothing was added to Claude's settings here.")
    else:
        for c in config_dirs() or [Path.home() / ".claude"]:
            p = c / "settings.json"
            try:
                made = add_allow(p)
                rec["settings"].setdefault(str(p), made)
                print("This PC: Claude may now re-run the CAD setup by itself (one sentence under autoMode.allow in %s)." % p)
            except (BadSettings, OSError) as e:
                problems.append("could not change %s, so nothing is allowed there: %s" % (p, e))
    _save_pc(rec)
    print("Set %s on %s. Switch any time: tell Claude \"turn automatic CAD updates %s\"."
          % (value, date.today().isoformat(), "off" if value == "on" else "on"))
    for x in problems:
        print("PROBLEM: " + x, file=sys.stderr)
    return 3 if problems else 0


def status(root: Path | None) -> int:
    if root is None:
        print("Not in a git repo, so there is no choice to show.")
    else:
        got = choice(root)
        print("This repo: automatic CAD updates are %s." % (got.upper() if got else "OFF (not chosen yet: ask the user once)"))
    if has_setup():
        print("This PC: re-running the CAD setup without a question is %s in this Claude profile."
              % ("allowed" if allowed_here() else "not allowed"))
    else:
        print("This computer has no CAD setup.")
    on = sorted(k for k, v in pc_record()["repos"].items() if v == "on")
    if on:
        print("Switched on from this PC for: %s." % ", ".join(on))
    return 0


def remove() -> int:
    rec = pc_record()
    problems = _drop_everywhere(rec)
    rec["repos"] = {}
    _save_pc(rec)
    for x in problems:
        print("PROBLEM: " + x, file=sys.stderr)
    return 3 if problems else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["status", "on", "off", "remove"])
    ap.add_argument("--repo", default=".")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a folder name a Windows console can't print must not stop the switch
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if a.cmd == "remove":
        return remove()
    root = repo_root(Path(a.repo))
    if a.cmd == "status":
        return status(root)
    if root is None:
        print("%s is not in a git repo; the choice is kept per repo, so nothing changed." % Path(a.repo).resolve(), file=sys.stderr)
        return 2
    return switch(root, a.cmd)


if __name__ == "__main__":
    sys.exit(main())
