[![Starting work with handbuilt-cad](docs/site/starting-work.png)](https://living-relation.github.io/handbuilt-cad/)

# handbuilt-cad

A toolkit for hand-built CAD parts: build scripts (build123d), model checks, drawings and
revision tooling, simple FEA/sim helpers, and a scan-to-STEP pipeline. It holds **code, specs
and docs only** - no part models. Finished models live in a `models` folder outside the repo
(`$MODELS_DIR`, default `<Desktop>/models`, created by setup).

## Setup (about 5 minutes)

Skip this if you don't use Claude.

1. Open https://claude.ai/customize/plugins and sign in.
2. Click Add, then Add marketplace, then Add from a repository.
3. Paste https://github.com/living-relation/handbuilt-cad, turn Sync automatically on, and confirm.
4. Wait for it to load; it opens the handbuilt-cad summary page.
5. Click Add (top right) on that page to install it. Adding the repo alone does not install it.
6. Fully quit Claude desktop from the tray icon and reopen it.

Updates arrive automatically after merges to main.

**Claude Code.** Nothing to install: claude.ai sync reaches every Claude Code session signed in to that account (DECISIONS 2026-12-18, one plugin channel). The `cleanup` part of setup removes the extra command-line copy older setups added.

## PC setup without a clone (Windows)

No clone is needed (DECISIONS 2026-12-18). Ask Claude "set up this PC for CAD" (skill `handbuilt-cad:cad-setup`): it runs `setup.ps1` straight from the plugin copy Claude already has, as a dry run first, asks which parts you want, then runs only those. With no agent, paste this one line into a normal PowerShell window (not Administrator); it downloads the small launcher `pc-setup.ps1`, which uses the plugin copy on this PC (else a download of main) and shows a menu of the parts:

```powershell
$f = "$env:TEMP\hb-pc-setup.ps1"; Invoke-WebRequest https://raw.githubusercontent.com/living-relation/handbuilt-cad/main/pc-setup.ps1 -OutFile $f -UseBasicParsing; powershell -NoProfile -ExecutionPolicy Bypass -File $f; Remove-Item $f
```

- Setup copies the package to one fixed folder, `%LOCALAPPDATA%\handbuilt-cad\package` (the package home), and runs from there. WSL links to that folder.
- Every part is optional: `venv`, `models`, `freecad`, `wsl`, `sim`, `cfd`, `cursor`, `cleanup` (`-Pieces a,b` or `-Skip a,b`; the last choice is the next default, and a part added in a later version is switched on). `cfd` (OpenFOAM and Elmer in WSL, about 3 GB) is off unless named, also in `all`. `-WhatIf` changes nothing.
- Setup always puts **handbuilt-cad setup** on the Desktop for later re-runs and updates.
- CAD programs: part `freecad` uses the FreeCAD already on the PC, or installs FreeCAD 1.1.4 for your user (no admin) into `%LOCALAPPDATA%\Programs\FreeCAD 1.1.4` with a Start menu entry. Part `wsl` installs WSL with Ubuntu when it is missing: Windows asks once for permission, Ubuntu asks for a Linux user name and password, and a restart may be needed (setup then stops with exit 6; double-click the shortcut after the restart). Autodesk Fusion is never installed unasked: a run by hand asks when it is missing (`-InstallFusion` for an agent run). Other CAD programs (SolidWorks and the like) are found or typed in (`-OtherCad 'SolidWorks'`) and only recorded in `local.toml` `[apps]`, so Claude knows they are there. Uninstall never removes any of these programs.
- The `cleanup` part removes the extra command-line plugin copy older setups added, only where the claude.ai copy is already there (claude.ai sync is the only plugin channel).
- Setup refuses (exit 4) on a PC with the file `%LOCALAPPDATA%\handbuilt-cad-no-install`, and a first setup on a drive with less than 20 GB free. Put that file on a PC that must never get the CAD toolkit.
- A PC that already runs the toolkit from a git clone keeps that clone (setup says so, exit 5): pull it and run its `setup.ps1`, or add `-UsePackageHome` to move.
- A clone is only for changing this repo; the commands below cover it.

## Setup from a clone (changing this repo)

`<projects>` is your Projects folder. Each block below is one command.

**Windows PowerShell, normal window (not Administrator).** One clone, in Windows. WSL uses that same folder through a link (`~/projects/handbuilt-cad`).

```powershell
git clone https://github.com/living-relation/handbuilt-cad.git <projects>\active\handbuilt-cad
```

```powershell
cd <projects>\active\handbuilt-cad
```

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
```

`setup.ps1` makes the WSL link only if nothing is there. A link that already points to this clone is left
as is. If `~/projects/handbuilt-cad` is a real folder (an old WSL clone) or a link to somewhere else,
it stops and changes nothing; move the old folder to an archive yourself and re-run. Windows uses
`<repo>\.venv`; the Linux venv lives outside the repo at `~/.venvs/handbuilt-cad` (`UV_PROJECT_ENVIRONMENT`).
`-NoWsl` skips WSL. `-NoModels` and `-NoSim` pass through. Setup does not copy skills onto this machine.

**Plain Linux, normal terminal (not root):**

```bash
git clone https://github.com/living-relation/handbuilt-cad.git ~/projects/handbuilt-cad
```

```bash
cd ~/projects/handbuilt-cad
```

```bash
bash setup.sh
```

`.gitattributes` keeps LF in the repo (CRLF only for .bat/.cmd/.ps1).

Skip this if you don't use Cursor.

Open a Cursor agent chat in any folder and paste this:

```text
Install the handbuilt-cad Cursor plugin from https://github.com/living-relation/handbuilt-cad: if it is not cloned yet, clone it into my projects folder; then from the clone run install-plugins (Windows: powershell -NoProfile -ExecutionPolicy Bypass -File .\install-plugins.ps1; Linux: bash install-plugins.sh), which copies .cursor-plugin, skills, commands and hooks to ~/.cursor/plugins/local/handbuilt-cad and replaces any old copy. Tell me when done so I can fully quit and reopen Cursor.
```

Manual fallback. Windows PowerShell 5.1, normal window, not admin. `<projects-folder>` is the folder where you keep clones, for example `C:\Users\<you>\projects`.

1. `cd <projects-folder>`

```powershell
cd <projects-folder>
```

2. Clone if needed: `git clone https://github.com/living-relation/handbuilt-cad`

```powershell
git clone https://github.com/living-relation/handbuilt-cad
```

3. `cd <projects-folder>\handbuilt-cad`

```powershell
cd <projects-folder>\handbuilt-cad
```

4. Copy the Cursor plugin. This does not open a browser.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\install-plugins.ps1
```

5. Fully quit and reopen Cursor.

Double-click `pull.cmd` in the clone (or run it from a prompt) to `git pull --ff-only` this repo only. Double-click `install.cmd` (or run it from a normal prompt, not Administrator; extra args pass through, e.g. `install.cmd -NoSim`) to run `setup.ps1`. That shortcut installs the toolkit only. It does not add the plugin and it does not open a browser. Double-click `install-plugins.cmd` for the Cursor copy. That runs only because you started it. It does not open a browser. It copies `.cursor-plugin`, `skills`, `commands` and `hooks` to `~/.cursor/plugins/local/handbuilt-cad` and replaces the old copy. Fully quit and reopen Cursor after the copy.

Then use the venv: `$CAD_PY tools/cnc_check.py --help` (`setup.sh` prints the `CAD_PY` to export: `.venv/bin/python`, or `~/.venvs/handbuilt-cad/bin/python` in WSL).

Setup ends with `scripts/verify-install.sh`; if it prints MISSING, setup failed. Where each tool lives: `CAD-RULES.md`.

## What's where
| Folder | What |
|---|---|
| `tools/` | CAD tools (cnc_check, blend, rev, scan_helper, features, quick_fea, views, viewer, an_fitting), `checks/`, `render/` (smooth renders, capped sections) |
| `drawing/` | drawing engine, rev letters (`revs.py`), drawing rules and templates |
| `sim/` | meshing/FEA helper scripts, smoke tests, FreeCAD launcher wrappers |
| parts home (`~/cad-parts`, outside git) | working outputs (`<job>/runs`) and scans; build scripts live in the working project repo (`CAD-RULES.md`); created by `setup.sh`, found through `HBCAD_PARTS_HOME` (`tools/paths.py`). Finished results go to the models folder (`publish-to-models`) |
| `pipelines/fairsolid/` | scan mesh -> parametric STEP pipeline (own venv, see its README). This is Fairsolid (the old fairsolid GitHub repo was deleted on 2026-10-21), see [`docs/FAIRSOLID.md`](docs/FAIRSOLID.md) |
| `fusion/sr-cadlib/` | SR CADLib: agent helper library for Fusion API scripts (build, place, save and reopen parts in Fusion). Not an add-in; an agent puts this folder on `sys.path` inside Fusion. See its README. Was the separate sr-cadlib repo until 2026-12-14 |
| `examples/` | small generic examples |
| `skills/` | agent skills. They reach Claude and Cursor through the handbuilt-cad plugin ([INSTALL.md](INSTALL.md), `skills/README.md`) |
| `docs/` | wiki, tools index (`docs/TOOLS.md`), history |

## Rules in one line
PRs only, no part files, no secrets, follow `AGENTS.md` and `CONTRIBUTING.md`, never bypass the hooks.
