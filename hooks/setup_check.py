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
            clone = d.get("clone", "<your handbuilt-cad clone>") if isinstance(d, dict) else "<your handbuilt-cad clone>"
            win = bool(os.environ.get("LOCALAPPDATA"))
            run = ('powershell -NoProfile -ExecutionPolicy Bypass -File "%s\\setup.ps1"' % clone) if win else \
                  ('bash "%s/setup.sh"' % clone)
            return (
                "handbuilt-cad PC setup is behind (plugin SETUP-ID %s, this PC %s). Ask the user whether to run it now. "
                "Setup is a full, safe re-run that installs tools and can take minutes, so say that first. On a yes: "
                "`git -C \"%s\" pull --ff-only`, then `%s`, then `scripts/verify-install.sh` must pass. Never run it "
                "without a yes. It is once per PC, not per project; on WSL the Windows setup.ps1 does both halves."
                % (want, have or "none", clone, run))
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
