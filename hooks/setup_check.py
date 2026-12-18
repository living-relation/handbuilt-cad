#!/usr/bin/env python3
"""SessionStart: say so when the PC setup is behind the plugin. Compares two short ids and speaks only on a difference.

  plugin   SETUP-ID (a committed file at the plugin root)
  PC       setup-id.json written by setup: %LOCALAPPDATA%\\handbuilt-cad\\ on Windows, ~/.config/handbuilt-cad/ on WSL/Linux

Silent when they match, and silent on a machine where setup never ran (no stamp): such a machine is not set up on
purpose or not yet, and this check never suggests installing there. It reads two small files, runs nothing, and never
installs. The agent is told to ask the user first. Fails open (exit 0). Off switch: HBCAD_SETUP_CHECK=off.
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
            if not win:
                how = ('`bash "%s/setup.sh"` (plain Linux; on WSL the Windows setup.ps1 does both halves)' % clone)
            elif (Path(clone) / ".git").exists():
                how = ('this PC runs from the clone %s: `git -C "%s" pull --ff-only`, then '
                       '`powershell -NoProfile -ExecutionPolicy Bypass -File "%s\\setup.ps1" -WhatIf`, then the real run'
                       % (clone, clone, clone))
            else:
                how = ('use the handbuilt-cad:cad-setup skill: dry run `powershell -NoProfile -ExecutionPolicy Bypass '
                       '-File "%s" -WhatIf` (this plugin copy; no clone or pull needed; it moves itself into the package '
                       'home, last set up from %s), ask which parts to set up (last time: %s), then the real run with '
                       '-Pieces' % (PLUGIN / "setup.ps1", clone, last))
            return (
                "handbuilt-cad PC setup is behind (plugin SETUP-ID %s, this PC %s). Ask the user whether to run it now. "
                "Setup is a full, safe re-run that installs tools and can take minutes, so say that first. On a yes, %s; "
                "`scripts/verify-install.sh` must pass. Never run it without a yes. It is once per PC, not per project."
                % (want, have or "none", how))
    return ""


def main() -> int:
    if os.environ.get("HBCAD_SETUP_CHECK", "").lower() == "off":
        return 0
    try:
        text = finding()
    except Exception:
        return 0
    if text:
        sys.stdout.write(json.dumps({"systemMessage": text, "hookSpecificOutput": {
            "hookEventName": "SessionStart", "additionalContext": text}}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
