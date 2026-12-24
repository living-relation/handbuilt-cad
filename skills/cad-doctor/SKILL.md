---
name: cad-doctor
description: >-
  Use when the user asks if the handbuilt-cad plugin or this PC's CAD setup is
  up to date, after a "PC setup is behind" notice, or to turn automatic CAD
  updates on or off for a repo: one table, then re-runs a behind setup with the
  same parts (by itself where automatic updates are on, else on the user's word). CAD tools and CAD setup only, not general plugin or PC checks.
---
# CAD doctor

**In one line:** answer "is the CAD setup current?" with one table; a behind PC setup is re-run with the same parts: at once where automatic updates are on, else when the user says so (the owner, 2026-12-24).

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
3. If PC setup is behind: with automatic updates on (the `Updates` row), or when the user asked for the update, start right away; otherwise tell the user in one line that it is out of date and wait for their word. Then: say in one line that the CAD setup is re-running with the same parts as last time and takes a few minutes, then run what the behind notice says (cad-setup step 0: this plugin copy's `setup.ps1 -Pieces <last parts> -NoPopup`; a clone PC: `git -C <clone> pull --ff-only` when it is on main with no local changes, then its `setup.ps1`; plain Linux: `bash "${CLAUDE_PLUGIN_ROOT}/setup.sh"`). Then `bash "$CAD_HOME/scripts/verify-install.sh"` must pass. Look for running CAD jobs first and wait for them, and take a refusal as the answer: both as in cad-setup step 0. A PC with no setup stamp is never set up from here (setup also refuses a do-not-install PC).
4. If the plugin is behind: claude.ai sync updates it; `/reload-plugins` loads it now.
5. Re-run the doctor after a fix and show the new table.

## The automatic update switch
"Turn automatic CAD updates on" / "off", or the question a session asks in a repo with no choice yet (DECISIONS 2026-12-24):
1. Run `python "${CLAUDE_PLUGIN_ROOT}/hooks/auto_update.py" on --repo .` (or `off`), only on the user's own words. `status` shows both the repo and this PC.
2. Commit `.handbuilt-cad.json` in the repo's next pull request. Exit 3: a settings file could not be changed; say which one and why.
3. Tell the user what it does. **On:** the PC's CAD setup and this repo's copy of the drawing template (if it keeps one) update with no question, and this PC's Claude settings get one sentence that allows the setup re-run (Claude's documented `autoMode.allow` list, in every Claude Code profile here). **Off:** that sentence goes again once no repo switched on here is left; they get one line when something is behind.
4. The PC setup is shared by all repos: it updates itself when a session opens in any repo that is on. A second PC needs "turn automatic CAD updates on" once too, because a repo file can't allow anything on a PC.
5. Auto mode or a permission check refuses the switch: give the user the command to paste into a terminal. Never add the sentence another way.

## Hard rules
- The table is read-only; the only change it leads to without a question is the behind re-run of step 3, where automatic updates are on. Never a first install. No backups, no force-push, no `--no-verify`.
- Outside software (Python, uv, apt packages, CAD apps) may be installed by setup but is never removed by uninstall.
