#!/usr/bin/env python3
"""update_ask: which session updates or asks, and what the user said no to (DECISIONS 2026-12-24, one yes/no question, no
switch; 2026-12-27, a template copy updates without a question).

    python hooks/update_ask.py not-now                 the user said no to updating this PC's CAD setup
    python hooks/update_ask.py not-now --repo .        the user said no to updating this repo's drawing template copy
    python hooks/update_ask.py remove [--preview]      uninstall: take everything this script and the old switch left off this PC

Two things can go out of date: the CAD setup of this PC, which every repo on it shares, and a repo's own copy of the drawing
template. For each, one session per version gets the job (claim_ask). The CAD setup: it asks the user one yes/no question. A
template copy: it updates it through that repo's pull request without asking. A no from the user keeps both quiet until the
next version. Notes go next to the setup stamp (%LOCALAPPDATA%\\handbuilt-cad or
~/.config/handbuilt-cad), update-asked-*.json; a repo's no is also kept in its `.handbuilt-cad.json`, committed.

For part of 2026-12-24 there was an on/off switch instead, and "on" put one sentence under `autoMode.allow` in the user's
Claude settings. Nothing reads or writes that choice any more; setup deletes the saved choice, and `remove` still takes the
sentence out of the settings. This script never adds anything to Claude's settings. Stdlib only; keeps no backups.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
REPO_FILE = ".handbuilt-cad.json"
KEY = "not_now"
ASK_AGAIN_HOURS = 24
OLD_FILE, OLD_ASKED = "auto-update.json", "auto-update-asked.txt"  # the switch of 2026-12-24
TAG = "handbuilt-cad automatic updates:"  # how the sentence it added starts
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


def is_wsl() -> bool:
    try:
        return bool(os.environ.get("WSL_DISTRO_NAME")) or "microsoft" in Path("/proc/version").read_text().lower()
    except OSError:
        return False


def _note(root: Path | None) -> Path:
    """The note about one question: this PC's CAD setup (root None), or one repo's template copy."""
    name = "pc" if root is None else hashlib.sha256(repo_id(root).encode("utf-8")).hexdigest()[:12]
    return pc_dirs()[0] / ("update-asked-%s.json" % name)


def claim_ask(session: str, version: str, root: Path | None = None) -> bool:
    """May this session ask about (the CAD setup) or do (a template copy) the update to `version`? The first one that wants
    to takes it and the others stay quiet, so ten open sessions do it once. The same session gets it again after a resume. Not
    done for a day: another session may. A no holds until the next version."""
    path = _note(root)
    for _ in range(2):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "x", encoding="utf-8") as fh:
                json.dump({"version": version, "session": session}, fh)
            return True
        except FileExistsError:
            try:
                d, age = _json(path), time.time() - path.stat().st_mtime
                if not d and age < 60:
                    return False  # another session is writing it right now
                if d.get("version") == version:
                    if d.get("answer") == "no":
                        return False
                    if session and d.get("session") == session:
                        return True
                    if age < ASK_AGAIN_HOURS * 3600:
                        return False
                path.unlink()
            except OSError:
                return False
        except OSError:
            return True  # nothing can be written here: asking twice is better than never
    return False


def repo_said_no(root: Path, version: str) -> bool:
    """Did the user say no to this version of the template copy: in this checkout, or on the trunk as last fetched?"""
    if _json(root / REPO_FILE).get(KEY) == version:
        return True
    trunk = _git(root, "rev-parse", "--abbrev-ref", "origin/HEAD").strip() or "origin/main"
    try:
        d = json.loads(_git(root, "show", "%s:%s" % (trunk, REPO_FILE)) or "{}")
    except ValueError:
        return False
    return isinstance(d, dict) and d.get(KEY) == version


def not_now_pc() -> int:
    version = (PLUGIN / "SETUP-ID").read_text(encoding="utf-8").strip()
    _write(_note(None), {"version": version, "answer": "no"})
    print("Noted: nobody asks again about this update of the CAD setup on this PC. The next version asks once.")
    return 0


def not_now_repo(root: Path) -> int:
    import drawing_copy_check

    lines = drawing_copy_check.log_lines(PLUGIN)
    if not lines:
        print("This copy of the plugin has no drawing template log; nothing changed.", file=sys.stderr)
        return 2
    f = root / REPO_FILE
    d = _json(f)
    if f.is_file() and not d and f.read_text(encoding="utf-8-sig").strip() not in ("", "{}"):
        print("%s is not valid JSON; nothing changed. Fix it, then run this again." % f, file=sys.stderr)
        return 1
    d.setdefault("version", 1)
    d.pop("auto_update", None)  # the old switch's choice
    d[KEY] = lines[0][0]
    _write(f, d)
    _write(_note(root), {"version": lines[0][0], "answer": "no"})
    print("Noted: this version of the drawing template is not put in this repo; the next version is. Commit %s with the repo's next "
          "pull request." % REPO_FILE)
    return 0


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


def remove(preview: bool = False) -> int:
    folder = pc_dirs()[0]
    old = _json(folder / OLD_FILE).get("settings")
    made = old if isinstance(old, dict) else {}
    problems = []
    for p in sorted({str(c / "settings.json") for c in config_dirs()} | set(made)):
        try:
            if preview:
                if any(_ours(e) for e in _allow_list(_settings(Path(p)))):
                    print("  would remove: the old automatic-update sentence in %s; every other setting stays" % p)
            elif drop_allow(Path(p), made.get(p, "line")):
                print("  removed: the old automatic-update sentence in %s" % p)
        except (BadSettings, OSError) as e:
            problems.append("could not read or change %s; if autoMode.allow there has a line that starts with \"%s\", take it out "
                            "by hand: %s" % (p, TAG, e))
    for f in [folder / OLD_ASKED, *folder.glob("update-asked-*.json")] + ([] if problems else [folder / OLD_FILE]):
        if f.is_file():
            print("  %s: %s" % ("would remove" if preview else "removed", f))
            if not preview:
                f.unlink()
    for x in problems:
        print("PROBLEM: " + x, file=sys.stderr)
    return 3 if problems else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["not-now", "remove"])
    ap.add_argument("--repo", help="not-now: this repo's template copy instead of this PC's CAD setup")
    ap.add_argument("--preview", action="store_true", help="remove: say what would go, change nothing")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # a folder name a Windows console can't print must not stop this
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if a.cmd == "remove":
        return remove(a.preview)
    if a.repo is None:
        return not_now_pc()
    root = repo_root(Path(a.repo))
    if root is None:
        print("%s is not in a git repo; nothing changed." % Path(a.repo).resolve(), file=sys.stderr)
        return 2
    return not_now_repo(root)


if __name__ == "__main__":
    sys.exit(main())
