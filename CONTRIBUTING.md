# Contributing

- **PRs only.** Branch -> PR -> review -> merge. No commits on `main`, no force-push.
- **Follow this repo's own rules.** Read `AGENTS.md`, this file, the hooks (`.githooks/`, `.pre-commit-config.yaml`) and any CI before changing anything. Never bypass a hook or gate (`--no-verify`, skipping CI, pushing generated or bot-owned files by hand) without the maintainer's explicit yes.
- **No part files.** Build scripts, specs, small JSON/CSV summaries and review PNGs are fine; models go to `$MODELS_DIR`. The guard blocks model formats, archives, `.env` files and anything over 1 MB. A single allow-listed exception goes in `.guard-allow`, by exact path, in its own reviewed PR.
- **No forks, patches only.** Upstream tools are pinned (see `docs/TOOLS.md`); a small upstream fix is a patch file, never a fork or vendored copy.
- **No batch shortcuts.** No scripts that pull, push, merge or commit across many repos at once.
- **No secrets, no personal data.** No tokens, credentials, personal paths, emails or names in code, docs or commit metadata. Commits use a GitHub noreply address.
- **Line endings:** `.gitattributes` keeps LF in the repo (CRLF for .bat/.ps1). Don't override it per clone.
- **Tests:** `$CAD_PY -m pytest -q` (`.venv/bin/python`, or `~/.venvs/handbuilt-cad/bin/python` in WSL with the one-clone layout) plus the checks for what you touched.

## Working on the plugin

### Before you change anything (agents and people)
1. Read `AGENTS.md`, this file, and the hooks/CI that apply (`.githooks/`, `.pre-commit-config.yaml`, `.github/workflows/` if present). Follow them. If a planned step would bypass a hook or gate, stop and ask the maintainer.
2. Never use `--no-verify`, never force-push, never push to `main`. Work on a branch and open a PR.
3. Never commit or push generated or bot-owned files by hand; let the workflow that owns them regenerate them.
4. One clone per machine. On Windows + WSL it is the Windows clone (`<projects>\active\handbuilt-cad`); WSL sees the same files through the link `~/projects/handbuilt-cad`, so there is no WSL clone to keep in sync. Run git from Windows; pull with `git pull --ff-only`, one repo at a time; no batch pull/push scripts. In WSL use the Linux venv (`$CAD_PY`, default `~/.venvs/handbuilt-cad/bin/python`), never the repo's Windows `.venv`.
5. Use the repo's own venv (`.venv`, built by `setup.sh` from `uv.lock`) and the pinned uv version from `setup.sh` (the `uv` on PATH when it is that version, else `.tools/uv`); check `uv --version` first, since another version can rewrite the lock. Don't install into system Python or into another project's venv. No code here imports from FreeCAD's bundled Python.
6. **Uninstall removes only what is ours.** Setup may install outside software the plugin needs (apt packages, Python, uv, Elmer, OpenFOAM, FreeCAD), but `scripts/uninstall.sh` / `scripts/uninstall.ps1` never remove it, and never the user's files. Anything new that setup creates for the plugin must be removable by them and must prove it is ours (a marker file, a tagged line, or the same bytes as the repo copy). No PC-specific package lists in the repo.

### Files that never go in this repo
- Part/model files (STEP, STL, 3MF, F3D, F3Z, FCStd, PLY, OBJ, IGES, BREP, GLB, SolidWorks, Parasolid, SAT, DWG, Inventor, NX), solver outputs, archives, files over 1 MB. Finished models go to `$MODELS_DIR/<job>/rev<LETTER>/` as AP242 STEP (see `skills/publish-to-models`).
- Plugin manifests may be committed: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.cursor-plugin/plugin.json`, and `.cursor-plugin/marketplace.json`. They have no `version` field. The Claude catalog name is `handbuilt-cad-plugins` and its only entry is handbuilt-cad at source `./`. On claude.ai, Turn Sync automatically on for that catalog so updates arrive after merges to main. Check for updates in the catalog forces it sooner. Where that switch sits on the page is unverified until someone clicks through Customize. The Cursor marketplace lists only this plugin at source `.`. Running the install-plugins script copies `.cursor-plugin`, `skills`, `commands` and `hooks` to `~/.cursor/plugins/local/handbuilt-cad` and replaces the old copy. A Cursor local copy still updates by re-running the install-plugins script. Skills stay in `skills/<name>/SKILL.md`. Each skill has a thin slash-command wrapper, `commands/<name>.md`, with the same `name` and `description` and the one line "Read and follow skills/<name>/SKILL.md"; add or rename both together (`tests/test_commands.py` checks it). `.cursor-plugin/plugin.json` names no `commands` path, so Cursor finds `commands/` by its default folder; `.claude-plugin/plugin.json` sets `"commands": []` so Claude Code skips the wrappers and loads only the skills (a same-named wrapper would replace the skill there). The plugin ships one hook and no MCP server or `bin/`: a SessionStart hook (`hooks/hooks.json`, `hooks/cad_rules_pointer.py`) that points every Claude Code session at `CAD-RULES.md`, in full when the working folder shows CAD work and as one line otherwise (the user's G9 a, 2026-11-25), and gives the clone's path as `CAD_HOME`. The Cursor plugin has one hook: a sessionStart hook (`hooks/cursor-hooks.json`, `hooks/cursor_copy_refresh.py`) that refreshes the Cursor copy from main in the background, at most every 30 minutes, and asks for a window reload once (DECISIONS 2026-12-18).
- Secrets, `.env` files, tokens, personal paths or personal data.

### Checks before a PR
- `$CAD_PY -m pytest -q` (repo tests; `CAD_PY` = `.venv/bin/python`, or `~/.venvs/handbuilt-cad/bin/python` in WSL) and the checks for the files you touched.
- The pre-commit hook (guard + pinned gitleaks) must pass.

### Linux runtime
Open3D needs the system library `libEGL.so.1`. On Ubuntu install it with `sudo apt-get install -y --no-install-recommends libegl1` or `import open3d` fails. `setup.ps1` installs the sim apt packages in `apt-sim.txt` as root through `wsl.exe -u root` (no WSL password); `bash setup.sh` run directly tries `sudo -n`, then a sudo prompt only in a terminal, the sim venv and uv, then runs `scripts/verify-install.sh`, which fails with a list of anything missing. `--no-sim` / `-NoSim` skips the sim tools. Fairsolid stays optional (`--with-fairsolid`).
