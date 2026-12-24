#!/usr/bin/env python3
"""Remove the extra command-line copy of the plugin on Linux and inside WSL (one plugin channel).

The Windows cleanup (retire-cli-copy.ps1) handles the Windows Claude config folders and then runs this file inside
WSL, because WSL keeps its own Claude Code config folders (~/.claude, ~/.claude-*) with their own copies.
Same rules as the Windows script:
  - only in a config that already has the claude.ai synced copy (plugins/synced/<account>/manifest.json lists the
    plugin); otherwise the copy is kept and a WARN says why, so no session is left without the plugin;
  - removes the user-scope copy (claude plugin uninstall <key> --scope user), then the catalog at user scope if no
    other plugin from it is still installed;
  - project and local scope copies are only reported.
Never touches another plugin or catalog. A missing claude command skips everything.
Usage: python3 retire-cli-copy.py [--dry-run] [--home DIR]
Output: one line per item, starting with DONE, WOULD, OK, SKIP or WARN. Exit 0 unless the script itself failed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

NAME = "handbuilt-cad"
CATALOG = "handbuilt-cad-plugins"
KEY = f"{NAME}@{CATALOG}"


def read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def configs(home: Path, use_env: bool) -> list[Path]:
    cands = []
    if use_env and os.environ.get("CLAUDE_CONFIG_DIR"):
        cands.append(Path(os.environ["CLAUDE_CONFIG_DIR"]))
    cands.append(home / ".claude")
    cands += sorted(p for p in home.glob(".claude-*") if p.is_dir())
    out = []
    for c in cands:
        if (c / "plugins" / "installed_plugins.json").is_file() and c.resolve() not in [o.resolve() for o in out]:
            out.append(c)
    return out


def has_synced(cfg: Path) -> bool:
    for m in (cfg / "plugins" / "synced").glob("*/manifest.json"):
        d = read_json(m) or {}
        if any(isinstance(e, dict) and e.get("name") == NAME for e in d.get("plugins") or []):
            return True
    return False


def claude(exe: str, cfg: Path, *args: str) -> tuple[int, str]:
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(cfg))
    p = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=300)
    return p.returncode, " ".join((p.stdout + " " + p.stderr).split())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--home", help="testing only: home folder to look in")
    a = ap.parse_args()
    home = Path(a.home) if a.home else Path.home()
    cfgs = configs(home, use_env=not a.home)
    if not cfgs:
        print("OK no command-line plugin copies here")
        return 0
    # wsl.exe runs a non-login shell, so ~/.local/bin may be missing from PATH: look there too.
    exe = shutil.which("claude") or next((str(p) for p in (Path.home() / ".local/bin/claude",
                                                         Path.home() / ".claude/local/claude") if p.is_file()), None)
    for cfg in cfgs:
        name = cfg.name
        rows = ((read_json(cfg / "plugins" / "installed_plugins.json") or {}).get("plugins") or {}).get(KEY) or []
        if not rows:
            print(f"OK {name} has no command-line copy of {NAME}")
            continue
        for r in rows:
            if r.get("scope") not in (None, "user"):
                print(f"SKIP {name} keeps the {r.get('scope')}-scope copy for {r.get('projectPath')}: removing it edits "
                      f"that project's settings. If you want it gone: cd there, then claude plugin uninstall {KEY} "
                      f"--scope {r.get('scope')}")
        if not any(r.get("scope") in (None, "user") for r in rows):
            continue
        if not has_synced(cfg):
            print(f"WARN {name} kept its command-line copy: this account has no claude.ai copy of {NAME} yet. Add the "
                  "plugin at claude.ai (Customize, Plugins) for this account, start Claude Code once, then run setup again.")
            continue
        if a.dry_run:
            print(f"WOULD {name}: claude plugin uninstall {KEY} --scope user (the claude.ai copy takes over)")
            print(f"WOULD {name}: claude plugin marketplace remove {CATALOG} --scope user (only if nothing else is installed from it)")
            continue
        if not exe:
            print(f"SKIP {name}: the claude command is missing, so its command-line copy was left")
            continue
        code, text = claude(exe, cfg, "plugin", "uninstall", KEY, "--scope", "user")
        if code:
            print(f"WARN {name}: claude plugin uninstall {KEY} failed (exit {code}): {text}")
            continue
        print(f"DONE {name}: removed the command-line copy of {NAME} (the claude.ai copy takes over)")
        left = [k for k, v in (((read_json(cfg / "plugins" / "installed_plugins.json") or {}).get("plugins") or {}).items())
                if k.endswith("@" + CATALOG) and v]
        if left:
            print(f"SKIP {name} keeps the {CATALOG} catalog: still used by {', '.join(left)}")
            continue
        code, text = claude(exe, cfg, "plugin", "marketplace", "remove", CATALOG, "--scope", "user")
        print(f"WARN {name}: could not remove the {CATALOG} catalog (exit {code}): {text}" if code
              else f"DONE {name}: removed the {CATALOG} catalog")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
