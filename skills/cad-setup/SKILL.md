---
name: cad-setup
description: >-
  Use when the user asks to set up this PC (or a new PC) for CAD work with
  handbuilt-cad, or to add or repair its pieces (CAD venv, models folder, WSL
  sim tools, desktop shortcut), or a "handbuilt-cad PC setup is behind" notice
  says to re-run it: dry run, ask which parts, then set up (a behind notice
  re-runs the same parts at once, no questions). No clone needed. CAD tools and CAD setup only,
  not general PC or plugin setup.
---
# CAD setup

**In one line:** set up this Windows PC for handbuilt-cad straight from the plugin copy Claude already has, with only the parts the user wants (decision 2026-12-18, no-clone setup).

Paths: `${CLAUDE_PLUGIN_ROOT}` is this plugin's folder; Claude Code fills it in. Where it is not filled in (the Cursor copy), use the folder two levels above this skill's folder. `$CAD_HOME` is the CAD toolkit folder setup made (WSL/Linux).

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

## Gotchas
- In WSL, `env.sh` from setup points `UV_PROJECT_ENVIRONMENT` at the CAD venv (default `~/.venvs/handbuilt-cad`) in every login shell. Run CAD tools with `$CAD_PY`; a `uv sync` or `uv pip` you run there for anything else changes the CAD venv.
- Windows PowerShell 5.1 with `$ErrorActionPreference = 'Stop'` turns a child program's stderr line (git, wsl.exe) into a terminating error. When you script around setup, catch it or set `Continue` around native commands, as `${CLAUDE_PLUGIN_ROOT}/scripts/retire-cli-copy.ps1` does.
- PowerShell expands `$` and strips quotes in a command passed to WSL inline. Write a `.sh` file and run it: `wsl -e bash -c "tr -d '\r' < file.sh | bash"`.

## Steps
0. **Behind notice: update at once, no questions** (the owner, 2026-12-22: out-of-date plugin pieces are updated automatically). Tell the user in one line that the CAD setup is re-running with the same parts as last time and takes a few minutes, run the command the notice gives (the last parts as `-Pieces`, no dry run), then step 6. Steps 3-5 are only for a first setup or when the user asks to change the parts.
1. **Where:** a Windows PC only (plain Linux: `bash "${CLAUDE_PLUGIN_ROOT}/setup.sh"`). In a cloud session, say "run this on your PC" and stop.
2. **Never on a small-disk PC.** Setup refuses by itself (exit 4) when `%LOCALAPPDATA%\handbuilt-cad-no-install` exists, or on a first setup when the drive has less than 20 GB free. Never override that (no `-MinFreeGB 0`) without the user's explicit yes for that PC.
3. **Dry run first:** `powershell -NoProfile -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/setup.ps1" -WhatIf`. Show the plan as a short list in plain words.
4. **Ask once** which parts to set up: the parts above as choices, the last choice (from the notice, or all) marked as the pick. Say it can take many minutes (the `sim` part most).
5. **Run** with exactly the chosen parts: `powershell -NoProfile -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/setup.ps1" -Pieces <a,b,c>`.
6. **Report:** what was set up, every WARN in plain words, then run `bash "$CAD_HOME/scripts/verify-install.sh"` (in WSL) when `wsl` was chosen. Exit 5 = clone PC (see above), exit 4 = refused (disk or marker).

## Hard rules
- Nothing without the user's yes after the dry run, except the automatic re-run of the same parts after a behind notice (step 0). No backups, no `--no-verify`, no admin window.
- Never install, uninstall or change anything the user did not choose. Outside software setup installs (Python, uv, apt packages, CAD apps) is never removed by uninstall.
- A person at the PC can do the same with no agent: double-click **handbuilt-cad setup** (or run `pc-setup.ps1`). It finds the newest copy on the PC, else downloads it, and shows a menu of the parts.
