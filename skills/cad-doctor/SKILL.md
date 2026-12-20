---
name: cad-doctor
description: >-
  Use when the user asks if the handbuilt-cad plugin or this PC's CAD setup is
  up to date, or after a "PC setup is behind" notice: one read-only table, then
  offers the fix. CAD tools and CAD setup only, not general plugin or PC checks.
---
# CAD doctor

**In one line:** answer "is the CAD setup current?" with one table, then offer the fix. It changes nothing by itself.

Paths: `${CLAUDE_PLUGIN_ROOT}` is this plugin's folder; Claude Code fills it in. Where it is not filled in (the Cursor copy), use the folder two levels above this skill's folder. `$CAD_HOME` is the CAD toolkit folder setup made (WSL/Linux).

Two layers, two words:
- **Plugin**: the handbuilt-cad copy from claude.ai. It updates itself.
- **PC setup**: what `setup.ps1` (from the plugin copy, no clone) / `setup.sh` installed on this computer (uv, venvs, WSL link, sim tools, models folder). Once per PC. Compared by `SETUP-ID`.

## Gotchas
- Windows and WSL keep separate setup stamps (`%LOCALAPPDATA%\handbuilt-cad\setup-id.json` and `~/.config/handbuilt-cad/setup-id.json`). Run the doctor on the side you are asked about; a Windows run says nothing about the WSL half.
- The plugin row needs the network; offline it is skipped, which is not "up to date".

## Steps
1. Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py"`. Show the table as it is.
2. "Up to date": stop. A "no setup stamp" line is not a problem; never offer to install on a machine that has none.
3. If PC setup is behind: say plainly that setup is a full, safe re-run that installs tools and can take minutes, then ask once. On a yes, follow the `cad-setup` skill (dry run from this plugin copy, ask which parts, then run; no clone or pull needed). A PC that runs from a clone: `git -C <clone> pull --ff-only`, then its `setup.ps1`. Plain Linux: `bash "${CLAUDE_PLUGIN_ROOT}/setup.sh"`. Then `bash "$CAD_HOME/scripts/verify-install.sh"` must pass. Never without a yes.
4. If the plugin is behind: claude.ai sync updates it; `/reload-plugins` loads it now.
5. Re-run the doctor after a fix and show the new table.

## Hard rules
- Read-only until the user says yes. No backups, no force-push, no `--no-verify`.
- Outside software (Python, uv, apt packages, CAD apps) may be installed by setup but is never removed by uninstall.
