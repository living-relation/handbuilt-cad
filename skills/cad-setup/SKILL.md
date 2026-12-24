---
name: cad-setup
description: >-
  Use when the user asks to set up this PC (or a new PC) for CAD work with
  handbuilt-cad, or to add or repair its pieces (CAD venv, models folder, WSL
  sim tools, desktop shortcut), or a "handbuilt-cad PC setup is behind" notice
  says to re-run it: dry run, ask which parts, then set up (a behind notice
  re-runs the same parts, with no questions where automatic updates are on for this PC). No clone needed. CAD tools and CAD setup only,
  not general PC or plugin setup.
---
# CAD setup

**In one line:** set up this Windows PC for handbuilt-cad straight from the plugin copy Claude already has, with only the parts the user wants (decision 2026-12-18, no-clone setup).

Paths: `${CLAUDE_PLUGIN_ROOT}` is this plugin's folder; Claude Code fills it in. Where it is not filled in (the Cursor copy), use the folder two levels above this skill's folder. `$CAD_HOME` is the CAD toolkit folder setup made (WSL/Linux).

No clone is needed. `setup.ps1` copies the package into its own fixed folder, `%LOCALAPPDATA%\handbuilt-cad\package` (the package home), and runs from there. It always puts a **handbuilt-cad setup** shortcut on the Desktop for later re-runs (the owner, 2026-12-22). A PC that already keeps a git clone of handbuilt-cad (a plugin developer's PC) keeps using that clone: `setup.ps1` from a plugin copy says so and stops; pull the clone and run its `setup.ps1` instead. The Desktop shortcut does both by itself when the clone is a clean `main`.

## The parts (every one is optional)
| Part | What it sets up |
|---|---|
| `venv` | uv and the Windows Python environment for the CAD tools (build123d and friends) |
| `models` | the models folder where finished parts are filed |
| `freecad` | uses the FreeCAD on this PC, or installs FreeCAD 1.1.4 for this user (no admin, about 2.5 GB) and records its folder |
| `wsl` | the WSL half: installs WSL with Ubuntu when missing, links the toolkit into WSL and sets up its Python there |
| `sim` | the WSL simulation tools (Gmsh, CalculiX, ParaView and the sim venv); needs `wsl` |
| `cfd` | OpenFOAM (CFD) and Elmer (heat, multiphysics) in WSL, about 3 GB, Elmer builds for about 15 minutes; **off unless named** (not in `all`, never switched on by itself); needs `wsl` |
| `cursor` | the Cursor copy of the plugin (skills and slash commands) |
| `cleanup` | removes the extra command-line plugin copy older setups added (only where the claude.ai copy is there) |

The checks (free disk space, the do-not-install marker), the Desktop shortcut and the PC setup stamp always run. A saved choice from an older version gets the parts added since switched on (so an automatic re-run installs FreeCAD too).

**CAD programs** (DECISIONS 2026-12-22): Autodesk Fusion is never installed unasked: when the dry run says `ASK fusion`, ask the user and add `-InstallFusion` on a yes. Other CAD programs (SolidWorks and the like) are only recorded in `local.toml` `[apps]` so Claude knows they are there: the dry run lists the ones it found; ask once whether there are others and pass them as `-OtherCad 'Name1,Name2'` (or `-OtherCad none`). Uninstall never removes FreeCAD, Fusion or WSL.

## Gotchas
- In WSL, `env.sh` from setup points `UV_PROJECT_ENVIRONMENT` at the CAD venv (default `~/.venvs/handbuilt-cad`) in every login shell. Run CAD tools with `$CAD_PY`; a `uv sync` or `uv pip` you run there for anything else changes the CAD venv.
- Windows PowerShell 5.1 with `$ErrorActionPreference = 'Stop'` turns a child program's stderr line (git, wsl.exe) into a terminating error. When you script around setup, catch it or set `Continue` around native commands, as `${CLAUDE_PLUGIN_ROOT}/scripts/retire-cli-copy.ps1` does.
- WSL missing: `wsl --install` needs administrator rights (Microsoft's Install WSL page), so setup shows one Windows permission prompt, Ubuntu then asks for a Linux user name and password in its own window, and a restart may be needed: setup stops with exit 6 and the user double-clicks the shortcut after the restart. Someone has to be at the PC for this; say so before you run it. The automatic re-run (`-NoPopup`) never opens that prompt and stops instead. The prompt must be answered with the same Windows account that uses WSL.
- PowerShell expands `$` and strips quotes in a command passed to WSL inline. Write a `.sh` file and run it: `wsl -e bash -c "tr -d '\r' < file.sh | bash"`.

## Steps
0. **Behind notice.** Automatic updates on for this PC: update at once, no questions. Off or not chosen: tell the user in one line and update only when they say so (the owner, 2026-12-24; the switch: cad-doctor skill; no repo's choice counts here). To update, tell the user in one line that the CAD setup is re-running with the same parts as last time and takes a few minutes, run the command the notice gives (the last parts as `-Pieces`, no dry run), then step 6. Three limits (DECISIONS 2026-12-23 and 2026-12-24):
   - **A CAD job is running:** setup and builds share the same Python, so look first, before any clone pull: `powershell -NoProfile -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/scripts/cad-jobs.ps1"` (plain Linux: `bash "${CLAUDE_PLUGIN_ROOT}/scripts/cad-jobs.sh"`). Exit 7 = running, 8 = could not check: do not pull or run setup, tell the user it waits for that job, never stop the job, look once more before your last reply, else leave it for the next session.
   - **Another session already runs the setup** (exit 9 from that check or from setup): skip it, no pull and no second try. Setup lets one run at a time on a PC, and `-IfBehind` makes a later one stop at once when nothing is left to do.
   - **Auto mode, a permission check or the user refuses a command:** do not retry it, reword it or get it done another way, and do not touch a permission or auto mode setting. Say plainly that this PC's CAD setup is out of date, what refused the update and why, that nothing changed, and that a double-click on **handbuilt-cad setup** (Enter at each question) does it by hand.

   Steps 3-5 are only for a first setup or when the user asks to change the parts.
1. **Where:** a Windows PC only (plain Linux: `bash "${CLAUDE_PLUGIN_ROOT}/setup.sh"`). In a cloud session, say "run this on your PC" and stop.
2. **Never on a small-disk PC.** Setup refuses by itself (exit 4) when `%LOCALAPPDATA%\handbuilt-cad-no-install` exists, or on a first setup when the drive has less than 20 GB free. Never override that (no `-MinFreeGB 0`) without the user's explicit yes for that PC.
3. **Dry run first:** `powershell -NoProfile -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/setup.ps1" -WhatIf`. Show the plan as a short list in plain words.
4. **Ask once** which parts to set up: the parts above as choices, the last choice (from the notice, or all) marked as the pick. Say it can take many minutes (the `sim` and `freecad` parts most). In the same round ask, as their own questions: install Fusion (only when the dry run says `ASK fusion`), and any other CAD program to record.
5. **Run** with exactly the chosen parts: `powershell -NoProfile -ExecutionPolicy Bypass -File "${CLAUDE_PLUGIN_ROOT}/setup.ps1" -Pieces <a,b,c> [-InstallFusion] [-OtherCad '<names>'|none]`.
6. **Report:** what was set up, every WARN in plain words, then run `bash "$CAD_HOME/scripts/verify-install.sh"` (in WSL) when `wsl` was chosen. Exit 7 = a CAD job is running, nothing changed: run it again when the job is done. Exit 9 = another setup is already running: leave it. Exit 5 = clone PC (see above), exit 4 = refused (disk or marker), exit 6 = WSL needs a restart or its first user name: tell the user to finish that, then double-click **handbuilt-cad setup**.
7. **Ask about automatic updates of this PC, every time setup is done with the user** (first time or again, also when a choice is there; not after an automatic re-run): "Should the CAD setup on this PC update itself? It is the CAD programs, Python tools and folders that all your projects on this PC share, so I ask once for the whole PC, not per project. a) ⭐ Off (the default): I tell you in one line when it is out of date. b) On: it updates without asking, one update at a time and never while a CAD job runs. On also adds one sentence to Claude's settings on this PC, which lets Claude run that update. You can switch it any time: just say 'turn automatic CAD updates on for this PC' or 'off'. If Claude is not allowed to make that change here, I give you one line to paste instead." Then run the switch as in the cad-doctor skill, "The two automatic update switches". A repo's copy of the drawing template has its own question, asked only in a repo that keeps one.

## Hard rules
- Nothing without the user's yes after the dry run, except the re-run of the same parts after a behind notice where automatic updates are on for this PC (step 0). No backups, no `--no-verify`, no admin window, except the one Windows permission prompt that installing WSL needs.
- Never install, uninstall or change anything the user did not choose. Outside software setup installs (Python, uv, apt packages, CAD apps) is never removed by uninstall.
- A person at the PC can do the same with no agent: double-click **handbuilt-cad setup** (or run `pc-setup.ps1`). It finds the newest copy on the PC, else downloads it, and shows a menu of the parts.
