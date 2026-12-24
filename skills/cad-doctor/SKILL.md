---
name: cad-doctor
description: >-
  Use when the user asks if the handbuilt-cad plugin or this PC's CAD setup is
  up to date, or after a "PC setup is behind" notice: one table, then
  re-runs a behind setup with the same parts. CAD tools and CAD setup only, not general plugin or PC checks.
---
# CAD doctor

**In one line:** answer "is the CAD setup current?" with one table; a behind PC setup is re-run at once with the same parts (the owner, 2026-12-22).

Paths: `${CLAUDE_PLUGIN_ROOT}` is this plugin's folder; Claude Code fills it in. Where it is not filled in (the Cursor copy), use the folder two levels above this skill's folder. `$CAD_HOME` is the CAD toolkit folder setup made (WSL/Linux).

Two layers, two words:
- **Plugin**: the handbuilt-cad copy from claude.ai. It updates itself.
- **PC setup**: what `setup.ps1` (from the plugin copy, no clone) / `setup.sh` installed on this computer (uv, venvs, WSL link, sim tools, models folder). Once per PC. Compared by `SETUP-ID`.

## Gotchas
- Windows and WSL keep separate setup stamps (`%LOCALAPPDATA%\handbuilt-cad\setup-id.json` and `~/.config/handbuilt-cad/setup-id.json`). Run the doctor on the side you are asked about; a Windows run says nothing about the WSL half.
- The plugin row needs the network; offline it is skipped, which is not "up to date".

## Steps
1. Run `python "${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py"`. Show the table as it is.
2. "Up to date": stop. A stamp "newer than this plugin copy" is fine too: leave that PC alone. A "no setup stamp" line is not a problem; never offer to install on a machine that has none.
3. If PC setup is behind: update it at once, without asking (the owner, 2026-12-22): say in one line that the CAD setup is re-running with the same parts as last time and takes a few minutes, then run what the behind notice says (cad-setup step 0: this plugin copy's `setup.ps1 -Pieces <last parts> -NoPopup`; a clone PC: `git -C <clone> pull --ff-only` when it is on main with no local changes, then its `setup.ps1`; plain Linux: `bash "${CLAUDE_PLUGIN_ROOT}/setup.sh"`). Then `bash "$CAD_HOME/scripts/verify-install.sh"` must pass. Look for running CAD jobs first and wait for them, and take a refusal as the answer: both as in cad-setup step 0. A PC with no setup stamp is never set up from here (setup also refuses a do-not-install PC).
4. If the plugin is behind: claude.ai sync updates it; `/reload-plugins` loads it now.
5. Re-run the doctor after a fix and show the new table.

## Hard rules
- The table is read-only; the only change it leads to without a question is the behind re-run of step 3. Never a first install. No backups, no force-push, no `--no-verify`.
- Outside software (Python, uv, apt packages, CAD apps) may be installed by setup but is never removed by uninstall.
