---
name: cad-doctor
description: >-
  Use when the user asks if the handbuilt-cad plugin or this PC's CAD setup is
  up to date, after a "PC setup is behind" notice, or to turn automatic CAD
  updates on or off for this PC or a repo: one table, then re-runs a behind setup with the
  same parts (by itself where the PC's automatic updates are on, else on the user's word). CAD tools and CAD setup only, not general plugin or PC checks.
---
# CAD doctor

**In one line:** answer "is the CAD setup current?" with one table; a behind PC setup is re-run with the same parts: at once where automatic updates are on for this PC, else when the user says so (the owner, 2026-12-24).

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
3. If PC setup is behind: with automatic updates on for this PC (the `Updates` row), or when the user asked for the update, start right away; otherwise tell the user in one line that it is out of date and wait for their word. Then: say in one line that the CAD setup is re-running with the same parts as last time and takes a few minutes, then run what the behind notice says (cad-setup step 0: this plugin copy's `setup.ps1 -Pieces <last parts> -NoPopup -IfBehind`; a clone PC: `git -C <clone> pull --ff-only` when it is on main with no local changes, then its `setup.ps1`; plain Linux: `bash "${CLAUDE_PLUGIN_ROOT}/setup.sh"`). Then `bash "$CAD_HOME/scripts/verify-install.sh"` must pass. Look for running CAD jobs first and wait for them, skip it when another session already runs the setup, and take a refusal as the answer: all as in cad-setup step 0. A PC with no setup stamp is never set up from here (setup also refuses a do-not-install PC).
4. If the plugin is behind: claude.ai sync updates it; `/reload-plugins` loads it now.
5. Re-run the doctor after a fix and show the new table.

## The two automatic update switches
Each is off until the user chooses, and neither changes the other (DECISIONS 2026-12-24, one switch per PC). `python "${CLAUDE_PLUGIN_ROOT}/hooks/auto_update.py" status` shows both.

| The user says | Covers | Run, only on the user's own words |
|---|---|---|
| "turn automatic CAD updates on for this PC" / "off" | the CAD setup every repo on this PC shares | `python "${CLAUDE_PLUGIN_ROOT}/hooks/auto_update.py" on --pc` (or `off --pc`) |
| "turn automatic CAD updates on for this repo" / "off" | only this repo's copy of the drawing template | `python "${CLAUDE_PLUGIN_ROOT}/hooks/auto_update.py" on --repo .` (or `off`), then commit `.handbuilt-cad.json` in the repo's next pull request |

1. The words name neither: an answer to a question or a line you just gave means that one. Else take this PC, say so in one line, and say how to switch the repo.
2. **This PC, On:** the setup updates with no question, one run at a time and never under a CAD job. It adds one sentence to Claude's settings here (Claude's documented `autoMode.allow` list, in every Claude Code profile). **Off:** takes that sentence out; one line says when the setup is behind. Exit 2: this computer has no CAD setup. Exit 3: a settings file could not be changed; say which one and why. A second PC has its own switch.
3. **Refused:** run the switch yourself when the user asks for it, once. Turning a PC on changes Claude's own permission settings, so auto mode, a permission check or you yourself may refuse it even on the user's yes. That is the answer: no second try, no other way to add the sentence. In the same reply say what refused it and why, and give the user the line to paste into PowerShell, in a code block: `status` prints it with this PC's real paths. When they say it ran, run `status` again and say whether it reads ON.

## Hard rules
- The table is read-only; the only change it leads to without a question is the behind re-run of step 3, where automatic updates are on for this PC. Never a first install. No backups, no force-push, no `--no-verify`.
- Outside software (Python, uv, apt packages, CAD apps) may be installed by setup but is never removed by uninstall.
