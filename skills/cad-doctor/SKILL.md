---
name: cad-doctor
description: >-
  Use when the user asks if the handbuilt-cad plugin or this PC's CAD setup is
  up to date, or after a "PC setup is behind" notice: one table, then asks
  one yes/no question and re-runs a behind setup with the same parts. CAD tools and CAD setup only, not general plugin or PC checks.
---
# CAD doctor

**In one line:** answer "is the CAD setup current?" with one table; a behind PC setup is re-run with the same parts on the user's yes to one question (the owner, 2026-12-24).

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
3. If PC setup is behind: start right away when the user asked for the update; otherwise ask the question below first. Then: say in one line that the CAD setup is re-running with the same parts as last time and takes a few minutes, then run what the behind notice says (cad-setup step 0: this plugin copy's `setup.ps1 -Pieces <last parts> -NoPopup -IfBehind`; a clone PC: `git -C <clone> pull --ff-only` when it is on main with no local changes, then its `setup.ps1`; plain Linux: `bash "${CLAUDE_PLUGIN_ROOT}/setup.sh"`). Then `bash "$CAD_HOME/scripts/verify-install.sh"` must pass. Look for running CAD jobs first and wait for them, skip it when another session already runs the setup, and take a refusal as the answer: all as in cad-setup step 0. A PC with no setup stamp is never set up from here (setup also refuses a do-not-install PC).
4. If the plugin is behind: claude.ai sync updates it; `/reload-plugins` loads it now.
5. Re-run the doctor after a fix and show the new table.

## One yes/no question, no switch
There is no automatic update switch (DECISIONS 2026-12-24, one yes/no question, no switch). If the user asks for one, say so and that Claude asks once when this PC's setup is out of date; a repo's template copy updates by itself.

**This PC:** "The CAD setup on this PC is out of date. Update it now?" a) ⭐ Yes: I update it for you, with the same parts as last time. b) No: I ask again only when the next version is out.
- One session per PC asks, once: the one the behind notice speaks to. If this chat or the project already asked it, don't ask again.
- **Yes:** do step 3 yourself, with nothing for the user to paste.
- **No:** `python "${CLAUDE_PLUGIN_ROOT}/hooks/update_ask.py" not-now` on that PC; every session there stays quiet until the next version.
- **10 minutes, this question only.** Only where the card does not hold up your turn and you can wake yourself up (a claude.ai project thread: `request_decision` with `send_later`): add "No answer in 10 minutes = Yes, it installs." to the question, set the wake-up for 10 minutes and end the turn. When it fires and nobody answered, close the card and do the update as on a yes. An answer that came in first wins. Without that sentence on the card, no answer is never a yes.
- Everywhere else (AskUserQuestion, Cursor, plain text) the question waits. Never change Claude Code's `askUserQuestionTimeout`; it covers every question.
- **Refused** (auto mode, a permission check, or your own judgment): that is the answer. No second try and no other way; say so plainly.

**A repo's copy of the drawing template:** no question (DECISIONS 2026-12-27, a template copy updates without a question). One session updates it through that repo's own pull request and checks. A part someone changed in that repo stays as it is, and the PR and the report name it. Only when the user says by themselves not to update: the same command with `--repo .`, then commit `.handbuilt-cad.json` with the repo's next pull request; it holds until the next version.

## Hard rules
- The table is read-only; it leads to a change of this PC only on the user's yes, or on the 10-minute rule above. Never a first install. No backups, no force-push, no `--no-verify`.
- Outside software (Python, uv, apt packages, CAD apps) may be installed by setup but is never removed by uninstall.
