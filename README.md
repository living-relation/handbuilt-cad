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

**Install in one repo (Claude Code)**

Run both from inside the target repo, then commit its `.claude/settings.json` through a PR. The first command writes the catalog source to that file and the second turns the plugin on there. The install command alone only writes the plugin line, and it fails on a PC that does not have the catalog yet.

```powershell
claude plugin marketplace add living-relation/handbuilt-cad --scope project
```

```powershell
claude plugin install handbuilt-cad@handbuilt-cad-plugins --scope project
```

Committing the file does not install the plugin on other clones. In each other clone, run the install command above once. On a PC that does not have the catalog yet, run `claude plugin marketplace add living-relation/handbuilt-cad` first.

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
