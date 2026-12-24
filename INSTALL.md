# Install handbuilt-cad

Claude Chat, Cowork, and Claude Code get the skills when you add this repo's catalog on claude.ai and turn on **handbuilt-cad**. That is the recommended Claude route; other install methods are fine too. Cursor is separate. Setup does not copy skills onto this machine. When you run it, `install-plugins.ps1` or `bash install-plugins.sh` copies `.cursor-plugin`, `skills`, `commands` and `hooks` to `~/.cursor/plugins/local/handbuilt-cad` and replaces the old copy. There is no zip upload. Nothing here adds or updates the plugin in the background, and nothing is scheduled.

The Claude catalog is in this repo: `.claude-plugin/marketplace.json`, named `handbuilt-cad-plugins`. It lists only handbuilt-cad, with source `./` (this repo). On claude.ai you paste `living-relation/handbuilt-cad`. Do not add another plugin to that file. The Cursor marketplace at `.cursor-plugin/marketplace.json` also lists only this plugin (`"source": "."`). Do not add a marketplace here that lists other repos.

Two words are used everywhere. **Plugin** is the handbuilt-cad copy from claude.ai; it updates itself and carries skills, hooks and rules. **PC setup** is running `setup.ps1` (from the plugin copy, the **handbuilt-cad setup** shortcut or a clone) or `setup.sh` on a computer (tools, venvs, WSL link); once per PC, no clone needed. A session-start notice says when the PC setup is behind the plugin (`SETUP-ID`), and the `cad-doctor` skill shows both. A machine where setup never ran gets no notice. Whether a behind setup updates itself is your choice per repo: [Automatic updates](#automatic-updates-on-or-off).

`<projects>` means your Projects folder.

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
- A PC that already runs the toolkit from a git clone keeps that clone. The **handbuilt-cad setup** shortcut updates the clone (only a clean `main`) and runs its setup. `setup.ps1` started from a plugin copy only says so (exit 5): pull the clone and run its `setup.ps1`, or add `-UsePackageHome` to move.
- Setup never runs under a CAD job, because both use the same Python: it lists the running job, changes nothing and stops (exit 7). Run it again when the job is done. A second setup on the same PC stops the same way (exit 9). `scripts/cad-jobs.ps1` (Windows with WSL) and `scripts/cad-jobs.sh` (Linux) only show what is running.
- A clone is only for changing this repo; the sections below cover it.

## 1. Installer or shortcut

Windows only. Two shortcuts. Neither one adds the plugin by itself.

**Toolkit.** In File Explorer, double-click `install.cmd` in the clone. That opens a normal window (not Administrator), runs `setup.ps1` with no extra flags, and waits. It does not open a browser and it does not copy skills onto this machine.

**Plugin page.** Double-click `install-plugins.cmd` for the Cursor copy. That runs only because you started it. It copies `.cursor-plugin`, `skills`, `commands` and `hooks` to `~/.cursor/plugins/local/handbuilt-cad` and replaces the old copy. It does not open a browser. It prints the clicks, including Turn Sync automatically on. It cannot turn the plugin on. It does not schedule anything. Fully quit and reopen Cursor after the copy.

**Update the toolkit.** Double-click `install.cmd` again. That is a full re-run of setup. It still does not add or update the plugin.

**Update or remove the plugin.** On claude.ai, Turn Sync automatically on. Updates arrive automatically after merges to main. Check for updates in the catalog forces it sooner. To remove it, open handbuilt-cad, open its menu, choose Remove. Run `install-plugins.cmd` again to replace the Cursor copy. To remove that copy, delete `~/.cursor/plugins/local/handbuilt-cad` and reload.

Removing the toolkit is at the bottom of this page.

## 2. README commands

Each block is one command. The clone, toolkit, and plugin-page commands are also in [README.md](README.md). Update and uninstall notes for the toolkit are on this page.

### Toolkit

**Windows PowerShell, normal window (not Administrator).**

```powershell
git clone https://github.com/living-relation/handbuilt-cad.git <projects>\active\handbuilt-cad
```

```powershell
cd <projects>\active\handbuilt-cad
```

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
```

**Plain Linux, normal terminal (not root).**

```bash
git clone https://github.com/living-relation/handbuilt-cad.git ~/projects/handbuilt-cad
```

```bash
cd ~/projects/handbuilt-cad
```

```bash
bash setup.sh
```

On Windows, do not also clone inside WSL. `setup.ps1` points WSL at the Windows clone through `~/projects/handbuilt-cad` and runs `setup.sh` there. Setup does not copy skills onto this machine.

**Update the toolkit.** Run the same `setup.ps1` or `bash setup.sh` command again. That refreshes the toolkit. It does not update the plugin.

### Cursor copy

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

**Update the plugin.** On claude.ai, Turn Sync automatically on. Updates arrive automatically after merges to main. Check for updates in the catalog forces it sooner. Run the same install-plugins command again to replace the Cursor copy, then reload Cursor.

**Remove the plugin.** Open handbuilt-cad, open its menu, choose Remove. That does not delete the clone.

### Cursor cloud, web and phone chats

The Cursor copy only reaches chats that run on that PC. A chat on one of Cursor's own cloud machines (what the web and phone apps start) never loads it, so handbuilt-cad is missing there (cursor.com/docs/customize-cursor, checked 2026-12-23). Add this once as a rule of its own in Cursor under **Customize > Rules > User Rules**. It is saved to your Cursor account, so every chat gets it:

```text
CAD work (models, drawings, BOMs, fasteners, scans) uses my handbuilt-cad plugin. If its skills are not in your skill list, load it yourself first: read ~/.cursor/plugins/local/handbuilt-cad if this machine has it; else run git clone --depth 1 https://github.com/living-relation/handbuilt-cad in the system temp folder; else, with no terminal, read the same files under https://raw.githubusercontent.com/living-relation/handbuilt-cad/main/. Read CAD-RULES.md and drawing/DRAWING-RULES.md there, and the skills/<name>/SKILL.md that fits. Only read there: never edit, commit or push it. The CAD tools need my PC: say so when a step needs them, never skip a check silently. Start your reply with one line that says where you loaded handbuilt-cad from.
```

A Cursor worker on your PC (My Machines) does load the copy, when it was started on Cursor CLI 2026.11.19 or later. A running worker never updates itself: run `agent update`, then stop and start the worker.

Do not also add this repo under Cursor's **Customize** page for this: the editor on the PC would then load the plugin twice.

## 3. Agent prompt

Copy all of [SETUP-PROMPT.txt](SETUP-PROMPT.txt) into a new agent chat. The agent runs the toolkit setup and the install-plugins command (no browser; it copies `.cursor-plugin`, `skills`, `commands` and `hooks` to `~/.cursor/plugins/local/handbuilt-cad` and replaces the old copy), then gives you the claude.ai clicks. It must not copy skills into `~/.claude/skills` or `~/.cursor/skills`, and it must not upload zips.

```prompt
Set up handbuilt-cad on this PC, then stop for the plugin steps. Skills come only from the handbuilt-cad plugin (claude.ai is the recommended way to add it). Do not copy skills into ~/.claude/skills or ~/.cursor/skills. Do not upload skill zips. Turn Sync automatically on. Leave Cursor Auto Refresh off. Do not create a CLAUDE.md. Do not edit Claude memory files. Do not touch st185-link-ecu-config. Do not add a scheduled task or a startup task. The catalog is already in this repo. Do not add a second catalog file, and do not add another plugin to it. This setup adds the plugin through claude.ai, the recommended Claude route; do not add or install it from the Claude Code command line (claude.ai sync is the only plugin channel). Cursor is separate. On Windows no clone is needed: the handbuilt-cad:cad-setup skill, or the one line in INSTALL.md (PC setup without a clone), runs setup straight from the plugin copy and asks which parts to set up; then skip steps 1, 3 and 4.

1. Find the clone. On Windows it is <projects>\active\handbuilt-cad (one clone, in Windows). On plain Linux it is ~/projects/handbuilt-cad. If it is missing, clone it in a normal terminal (not Administrator, not root). On Windows the last argument is <projects>\active\handbuilt-cad. On plain Linux the last argument is ~/projects/handbuilt-cad. The URL is https://github.com/living-relation/handbuilt-cad.git. Do not make a second WSL clone. WSL uses the Windows clone through ~/projects/handbuilt-cad.

2. Read README.md and INSTALL.md in that folder before you change anything.

3. Install the toolkit. cd to the clone. On Windows, a normal PowerShell window (not Administrator), run powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1. On plain Linux, a normal terminal (not root), run bash setup.sh. Double-click install.cmd is the same Windows setup and adds no flags. Show the exit code. If it fails, stop. This step does not add the plugin and does not open a browser.

4. Run the install-plugins command. cd to the clone. On Windows, a normal PowerShell window (not Administrator), run powershell -NoProfile -ExecutionPolicy Bypass -File .\install-plugins.ps1. On plain Linux, a normal terminal (not root), run bash install-plugins.sh. It does not open a browser and it cannot add the Claude plugin. It copies .cursor-plugin, skills, commands and hooks to ~/.cursor/plugins/local/handbuilt-cad and replaces the old copy. It does not copy skills into ~/.claude/skills or ~/.cursor/skills. Show the exit code.

5. Then give me the claude.ai clicks and wait; I do them, not you. The page is https://claude.ai/customize/plugins. Clicks: Add, Add marketplace, paste living-relation/handbuilt-cad, Turn Sync automatically on, then turn on handbuilt-cad. claude.ai covers chat, Cowork, and Claude Code signed in to that account. The catalog name is handbuilt-cad-plugins. It is .claude-plugin/marketplace.json in this repo. It lists only handbuilt-cad, source ./. Do not add a second catalog file and do not add another plugin to it. For Cursor, step 4 already made the copy. Leave Auto Refresh off. Tell me to fully quit and reopen Cursor after the copy.

6. Updates: re-run the same setup command for the toolkit. That is a full reinstall of the toolkit pieces setup manages, and it still must not copy skills onto this machine. On claude.ai, Turn Sync automatically on. Updates arrive automatically after merges to main. Check for updates in the catalog forces it sooner. The Cursor local copy still updates by re-running the install-plugins script, which replaces the old copy. Leave Cursor Auto Refresh off.

7. Ask me whether the CAD setup on this PC may update itself: off (the default) or on. Say that all my projects on this PC share it, so you ask once for the whole PC, and that I can switch it any time ("turn automatic CAD updates on for this PC" or "off"). Then run hooks/auto_update.py on --pc or off --pc, as the cad-doctor skill says. If you are refused, give me the one line that hooks/auto_update.py status prints, to paste into PowerShell. On also adds one sentence to Claude's settings on this PC.

8. Finish with a short report: what you ran, the exit code, which plugin clicks are still mine, and anything you could not run.
```

## Automatic updates: on or off

The plugin itself always updates through claude.ai sync. Two things it leaves behind can go out of date, and each has its own switch. **Both are off until you choose**, and neither changes the other.

| | This PC | This repo |
|---|---|---|
| Covers | the CAD setup, which all your projects on the PC share | the repo's own copy of the drawing template (`hb-drawing-template.json`) |
| Asked | once per PC, and after every setup you do | once, only in a repo that keeps such a copy |
| Tell Claude | "turn automatic CAD updates on for this PC" (or "off") | "turn automatic CAD updates on for this repo" (or "off") |
| By hand, or when Claude is refused | the line Claude gives you, or `python <plugin or clone>/hooks/auto_update.py on --pc` (or `off --pc`) | the same without `--pc`, from the repo folder |
| Saved in | the setup's own folder on that PC | `.handbuilt-cad.json` in the repo |

- **Off:** one line tells you when something is out of date. "Update the CAD setup" does it once.
- **On for this PC:** the setup updates with no question at the start of a session, never while a CAD job runs. Only one setup runs at a time: when two sessions both find it out of date, the second one skips it.
- **What On adds to your PC:** one sentence under `autoMode.allow` in Claude's own settings (`~/.claude/settings.json`, and any other Claude Code profile you have). Without it Claude's auto mode refuses to re-run setup by itself. Off and uninstall take it out again. Claude may be refused that change, because it widens its own permissions; it then gives you one ready line to paste.
- **On for a repo:** the copy is brought up to date through that repo's own pull request and checks.

## 4. Manual steps

Do these clicks yourself. A script cannot do them.

### claude.ai

Skip this if you don't use Claude.

1. Open https://claude.ai/customize/plugins and sign in.
2. Click Add, then Add marketplace, then Add from a repository.
3. Paste https://github.com/living-relation/handbuilt-cad, turn Sync automatically on, and confirm.
4. Wait for it to load; it opens the handbuilt-cad summary page.
5. Click Add (top right) on that page to install it. Adding the repo alone does not install it.
6. Fully quit Claude desktop from the tray icon and reopen it.

Updates arrive automatically after merges to main.

### Cursor

Skip this if you don't use Cursor. The paste-in prompt and the manual fallback are under [Cursor copy](#cursor-copy) in section 2. Fully quit and reopen Cursor after the copy.

## Remove the toolkit

The uninstall removes only what setup made for the plugin itself: its own Python envs (the ones carrying the `.handbuilt-cad-owned` marker), the `.tools` downloads in the clone, `~/.config/handbuilt-cad`, the tagged login-file lines, the WSL link to the clone, and unchanged FreeCAD wrapper files. It never removes outside software that setup installed or checked for (apt packages, Python, uv, Elmer, OpenFOAM, FreeCAD), and never your files (the clone, `local.toml`, models, parts home, scans, run folders). Both scripts preview first and change nothing until you add the apply switch.

In WSL or Linux:

```
bash ~/projects/handbuilt-cad/scripts/uninstall.sh
```

```
bash ~/projects/handbuilt-cad/scripts/uninstall.sh --apply
```

In Windows PowerShell, from the clone (add `-FreeCADDir <folder>` if setup put wrappers there):

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\uninstall.ps1
```

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\uninstall.ps1 -Apply
```

Then delete the clone yourself if you want it gone.
- **This guide does not delete** `~/.claude/skills`. Setup does not copy skills there.
