---
name: cad-setup
description: Use when the user asks to set up this PC (or a new PC) for CAD work with handbuilt-cad, or a "PC setup is behind" notice says to re-run it: dry run, ask which parts, then set up. No clone needed.
---
# CAD setup

**In one line:** set up this Windows PC for handbuilt-cad straight from the plugin copy Claude already has, with only the parts the user wants (decision 2026-12-18, no-clone setup).

No clone is needed. `setup.ps1` copies the package into its own fixed folder, `%LOCALAPPDATA%\handbuilt-cad\package` (the package home), and runs from there. It can also make a **handbuilt-cad setup** desktop shortcut for later re-runs. A PC that already keeps a git clone of handbuilt-cad (a plugin developer's PC) keeps using that clone: setup says so and stops; pull the clone and run its `setup.ps1` instead.

## The parts (every one is optional)
| Part | What it sets up |
|---|---|
| `venv` | uv and the Windows Python environment for the CAD tools (build123d and friends) |
| `models` | the models folder where finished parts are filed |
| `wsl` | the WSL half: links the toolkit into WSL and sets up its Python there |
| `sim` | the WSL simulation tools (Gmsh, CalculiX, Elmer, OpenFOAM); needs `wsl` |
| `cursor` | the Cursor copy of the plugin (skills and slash commands) |
| `shortcut` | the handbuilt-cad setup desktop shortcut |
| `cleanup` | removes the extra command-line plugin copy older setups added (only where the claude.ai copy is there) |

The checks (free disk space, the do-not-install marker) and the PC setup stamp always run.

## Steps
1. **Where:** a Windows PC only (plain Linux: `bash <plugin>/setup.sh`). In a cloud session, say "run this on your PC" and stop.
2. **Never on a small-disk PC.** Setup refuses by itself (exit 4) when `%LOCALAPPDATA%\handbuilt-cad-no-install` exists, or on a first setup when the drive has less than 20 GB free. Never override that (no `-MinFreeGB 0`) without the user's explicit yes for that PC.
3. **Dry run first:** `powershell -NoProfile -ExecutionPolicy Bypass -File "<plugin>\setup.ps1" -WhatIf`, where `<plugin>` is this plugin's folder (two levels above this skill's folder). Show the plan as a short list in plain words.
4. **Ask once** which parts to set up: the parts above as choices, the last choice (from the notice, or all) marked as the pick. Say it can take many minutes (the `sim` part most).
5. **Run** with exactly the chosen parts: `powershell -NoProfile -ExecutionPolicy Bypass -File "<plugin>\setup.ps1" -Pieces <a,b,c>`.
6. **Report:** what was set up, every WARN in plain words, then run `scripts/verify-install.sh` (in WSL) when `wsl` was chosen. Exit 5 = clone PC (see above), exit 4 = refused (disk or marker).

## Hard rules
- Nothing without the user's yes after the dry run. No backups, no `--no-verify`, no admin window.
- Never install, uninstall or change anything the user did not choose. Outside software setup installs (Python, uv, apt packages, CAD apps) is never removed by uninstall.
- A person at the PC can do the same with no agent: double-click **handbuilt-cad setup** (or run `pc-setup.ps1`). It finds the newest copy on the PC, else downloads it, and shows a menu of the parts.
