---
name: cad-doctor
description: Use when the user asks if the handbuilt-cad plugin or this PC's CAD setup is up to date, or after a "PC setup is behind" notice: one read-only table, then offers the fix.
---
# CAD doctor

**In one line:** answer "is the CAD setup current?" with one table, then offer the fix. It changes nothing by itself.

Two layers, two words:
- **Plugin**: the handbuilt-cad copy from claude.ai. It updates itself.
- **PC setup**: what `setup.ps1` (from the plugin copy, no clone) / `setup.sh` installed on this computer (uv, venvs, WSL link, sim tools, models folder). Once per PC. Compared by `SETUP-ID`.

## Steps
1. Run `python <plugin>/scripts/doctor.py` (`<plugin>` = this plugin's folder). Show the table as it is.
2. "Up to date": stop. A "no setup stamp" line is not a problem; never offer to install on a machine that has none.
3. If PC setup is behind: say plainly that setup is a full, safe re-run that installs tools and can take minutes, then ask once. On a yes, follow the `cad-setup` skill (dry run from this plugin copy, ask which parts, then run; no clone or pull needed). A PC that runs from a clone: `git -C <clone> pull --ff-only`, then its `setup.ps1`. Plain Linux: `setup.sh`. Then `scripts/verify-install.sh` must pass. Never without a yes.
4. If the plugin is behind: claude.ai sync updates it; `/reload-plugins` loads it now.
5. Re-run the doctor after a fix and show the new table.

## Hard rules
- Read-only until the user says yes. No backups, no force-push, no `--no-verify`.
- Outside software (Python, uv, apt packages, CAD apps) may be installed by setup but is never removed by uninstall.
