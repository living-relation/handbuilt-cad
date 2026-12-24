#!/usr/bin/env python3
"""doctor: one read-only table of "am I current?" for the plugin and the PC setup.

    python scripts/doctor.py [--strict]

  Plugin    this copy's commit (or cache folder) and the latest main on GitHub (skipped when offline)
  PC setup  plugin SETUP-ID vs the stamp setup wrote (Windows: %LOCALAPPDATA%\\handbuilt-cad\\setup-id.json,
            WSL/Linux: ~/.config/handbuilt-cad/setup-id.json). No stamp = setup never ran on this machine: reported,
            never suggested as a fix.
  Updates   whether automatic updates are on for the repo in the current folder, and allowed on this PC

Ends with "Up to date" or "Fix with: ...". Changes nothing. Exit 0 (a report); --strict exits 1 when behind.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "hooks")]
import auto_update  # noqa: E402
import markers  # noqa: E402

REMOTE = "https://github.com/living-relation/handbuilt-cad"


def latest_main() -> str:
    try:
        out = subprocess.run(["git", "ls-remote", REMOTE, "refs/heads/main"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=15).stdout.split()
        return out[0] if out else ""
    except Exception:
        return ""


def this_copy() -> str:
    if (ROOT / ".git").exists():
        try:
            return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=10).stdout.strip()
        except Exception:
            pass
    return ROOT.name


def stamps() -> list[Path]:
    out = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        out.append(Path(local) / "handbuilt-cad" / "setup-id.json")
    out.append(Path.home() / ".config" / "handbuilt-cad" / "setup-id.json")
    return [p for p in out if p.is_file()]


def run() -> tuple[list[tuple[str, str, str]], list[str]]:
    rows, fixes = [], []
    mine, top = this_copy(), latest_main()
    hexlike = len(mine) >= 12 and all(c in "0123456789abcdef" for c in mine[:12])
    if not top:
        rows.append(("--", "Plugin", "copy %s; latest main not checked (offline?)" % mine[:12]))
    elif not hexlike:
        rows.append(("--", "Plugin", "copy %s (cache folder); latest main %s" % (mine, top[:12])))
    elif top.startswith(mine[:12]):
        rows.append(("OK", "Plugin", "copy %s is the latest main" % mine[:12]))
    else:
        rows.append(("BEHIND", "Plugin", "copy %s, latest main %s" % (mine[:12], top[:12])))
        fixes.append("Plugin: claude.ai sync updates it by itself; or `claude plugin update handbuilt-cad@handbuilt-cad-plugins`, then /reload-plugins.")
    want = markers.committed()
    found = stamps()
    if not found:
        rows.append(("--", "PC setup", "no setup stamp here: setup never ran on this machine (that is fine on a machine that should not have it)"))
    for p in found:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        have = str(d.get("setup_id", "")) if isinstance(d, dict) else ""
        if want and have == want:
            rows.append(("OK", "PC setup", "setup_id %s matches the plugin (%s)" % (have, p)))
        elif markers.set_up_by_newer(have):
            rows.append(("OK", "PC setup", "setup_id %s is newer than this plugin copy (%s): leave it (%s)" % (have, want, p)))
        else:
            rows.append(("BEHIND", "PC setup", "plugin %s, stamp %s (%s)" % (want, have or "none", p)))
            fixes.append("PC setup: re-run with the same parts (automatic updates on: now, no questions; else on the user's word), once no CAD job is running (cad-setup step 0: setup.ps1 -Pieces <last parts> from this plugin copy, Windows, does both halves; a clone PC pulls its clone first when on main and clean), or the handbuilt-cad setup shortcut; setup.sh on plain Linux; verify-install must pass. Once per PC.")
    root = auto_update.repo_root(Path.cwd())
    if root is not None:
        got = auto_update.choice(root)
        rows.append(("--", "Updates", {"on": "automatic CAD updates are on for this repo", "off": "automatic CAD updates are off for this repo"}.get(
            got, "automatic CAD updates are off for this repo (not chosen yet)") + (
            ", but not allowed on this PC yet" if got == "on" and found and not auto_update.allowed_here() else "")
            + "; switch with hooks/auto_update.py on|off"))
    return rows, sorted(set(fixes), key=fixes.index)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    rows, fixes = run()
    for st, name, detail in rows:
        print("[%-6s] %-9s %s" % (st, name, detail))
    print("\nUp to date" if not fixes else "\nNot up to date. Fix with:")
    for f in fixes:
        print("  - " + f)
    return 1 if (a.strict and fixes) else 0


if __name__ == "__main__":
    sys.exit(main())
