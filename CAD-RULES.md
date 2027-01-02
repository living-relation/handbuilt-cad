# handbuilt-cad CAD rules (for your projects)

These are the CAD rules every project that uses the handbuilt-cad plugin follows. The plugin's session hook points
each Claude Code session here. The project's own rules (its AGENTS.md, decision log, revision register) win where
they are stricter or say otherwise. Rules for editing the handbuilt-cad plugin itself are in its `CONTRIBUTING.md`, not here.
Paths below such as `tools/...`, `drawing/...` and `docs/...` are inside the handbuilt-cad clone (`$CAD_HOME`).

## Problems with the handbuilt-cad plugin: report, don't fix
The "HB and WS Plugins" project owns this plugin and fixes it. An agent using the plugin's skills, tools, hooks,
rules or drawing engine in any other repo that finds a problem with them (a bug, a wrong or clashing rule, a broken
step, a missing tool, setup or doctor trouble) does this:
- **Don't change the plugin.** No edits, commits, branches, PRs or pushes to the handbuilt-cad repo, and no edits to
  its installed copy or the CAD clone (`$CAD_HOME`). Work around it in your own project only when that is safe, and say
  that you did.
- **Hand it to the user.** End your reply with a short plain-language block the user can paste into the "HB and WS
  Plugins" project, then carry on with your own task where the problem does not block it:

  ```
  Plugin problem: handbuilt-cad
  What broke: <one or two sentences, plain words>
  Where: <skill, tool, hook or rule, with its file path>; repo <name>, PC <name>
  How to see it: <exact steps or command>; got <what happened>, expected <what should happen>
  Suggested fix: <your best idea, or "unknown">
  Versions: plugin <install commit or claude.ai version>, PC setup <cad-doctor stamp>, <Claude Code or Cursor version>
  ```
  `cad-doctor` (`scripts/doctor.py`) shows the plugin and setup stamps. Leave out secrets, passwords and personal paths.
- A scratch-clone patch (`toolkit-patch-handoff`) is optional; if you made one, give its folder in the block. Nobody
  outside the "HB and WS Plugins" project applies it.
- **Exception:** a session whose task is changing this plugin in its own repo, for the "HB and WS Plugins" project,
  follows `CONTRIBUTING.md` instead.

## Where files go
Everything a person writes or decides lives in the working project repo; big files stay outside git (the user's E1 a, 2026-12-08).
- **Project repo** (where its rules say; if they say nothing, `cad/<job>/`): build scripts, specs and spec dicts, params, interface JSON, `MADE-WITH.md`, notes, small result summaries (JSON/CSV, a few review PNGs).
- **Outside git:** finished AP242 STEP files and drawings go to the models folder (`$MODELS_DIR`, publish-to-models); working outputs (meshes, solver files, iteration STEPs, renders) go to the parts home run folder (`~/cad-parts/<job>/runs/<stamp>/`, `tools/paths.py run_dir`); 3D scans stay in the parts home and are never deleted.
- A project rule that says otherwise wins (for example a project that files its STEP in its own repo).
- Older jobs whose build scripts are still in `~/cad-parts/<job>/src/` keep working there; moving them into a project repo is the user's call.
- Nothing a project makes goes into the handbuilt-cad repo.

## CAD and drawing rules
The rules about the model stand here, the rules about the sheet in `drawing/DRAWING-RULES.md`; where both had one, the other now only points. Each ends with what holds it (the tags are explained at the top of the drawing rules). The numbers, exceptions and history behind a rule are under the same number in `docs/CAD-RULES-DETAILS.md`: read that entry before you do what the rule covers for the first time in a session, or when the line here does not answer your question. Rev letters come from `drawing/revs.py`. CNC machined parts also follow `docs/CNC-MACHINING-RULES.md`.

1. **Model drives the rev letter.** The drawing comes from the model and both letters always match, one letter for both. Which letters: DRAWING-RULES 2; Rev A and counting past releases: DRAWING-RULES 3. [build: test_revs]
2. **Clerical vs model revs:** which change takes a letter and which a decimal is DRAWING-RULES 4, 5. Before every issue compare the STEP's faces with the last filed version (`tools/checks/step_diff.py`); the same volume or size box is not enough. Any real difference is a model change. [gate: rev_change_problems] [build: test_revs, test_step_diff]
3. **Redline workflow:** see DRAWING-RULES 61. Never fix a design problem on the drawing alone: change the model, then regenerate. [person]
4. **Rev log table:** see DRAWING-RULES 8. [build: test_revlog_table, test_revs]
5. **View display modes, per view:** see DRAWING-RULES 14, 15. [build: test_owner_template, test_drawing_rules]
6. **Smooth bodies, no mesh** in renders or drawings. [look]
7. **Walls.** CNC parts: 0.030 in metal, 0.060 in plastic or composite, or the project's stricter value; thinner fails. 3D printed parts: critical or structural walls only, and anything questionable is flagged for a person, never fixed or failed by itself. [build: test_cnc_check, test_walls]
8. **Edge breaks are never auto-applied,** and what is not modeled is never noted: see DRAWING-RULES 19. Tools that add chamfers run only when the user asks; 45° chamfers, not fillets. [build: test_edge_notes_dims, test_edge_break]
9. **Dimension each feature once:** see DRAWING-RULES 49. The count goes first, `4X`. [gate: drafting_warnings]
10. **Correct view:** see DRAWING-RULES 49, 50. [gate: unclear_dims]
11. **Fillets go last.** A fillet that fails is listed in the build report and the drawing notes, never dropped silently. [look]
12. **Made with.** Each version's `SUMMARY.md` names the tool and its version, else "unconfirmed"; so does the revision register. [release: test_release_structure]
13. **STEP in the models folder, plus .f3d when needed** to keep working on the model. No STL or other model format; a print mesh stays in the parts home. [release: test_release_structure]
14. **Project naming** rules live in that project, not here; rev letters in file names: DRAWING-RULES 7. [person]
15. **Capped sections only.** A cut part shows filled cut faces, in renders and drawings; never just the outer skin. Use `tools/render/section.py`. [build: test_sections]
16. **Version folders:** `$MODELS_DIR/<Claude project>/<job>/rev<LETTER>/` (clerical `rev<LETTER>.<NN>/`). One folder per Claude project, named like it; a new job needs `--project`. `tools/rev.py` makes the next one, never edits one of an earlier day (one letter a day where nobody approves: DRAWING-RULES 4a). Existing job names stay as they are. [build: test_rev_folders]
17. **Initials, never agent names:** see DRAWING-RULES 32. Missing initials stop the tool: ask, never guess. [build: test_initials]
18. **Revision triangles:** see DRAWING-RULES 33. [gate: rev_marks_missing]
19. **Retention: only the newest version of each assembly.** The older one goes after the new one is filed and checked (`tools/rev.py <job> --prune --apply`). Never delete a 3D scan. Runs, scans, scripts and notes never go in the models folder. [release: test_release_structure]
20. **One part, one solid.** A part that installs in its own step is its own part. Several pieces are an assembly of linked parts, never one fused body. [release: test_release_structure]
21. **External STEP files.** Every part and sub-assembly is its own STEP that opens from the top assembly; the release is the assembly STEP with references to `Parts\<part>.stp`, made by `tools/step_release.py`. SR fastener bodies may stay inside it. [release: test_release_structure, test_step_external]
22. **Fasteners: always SR Fasteners, no exceptions,** press-in hardware and spacers included; never modeled by hand or taken from a maker STEP. Stainless steel is the default. One SR Fasteners does not offer: the maker's CAD, or modeled once from the maker's published specs, as its own linked part. Built outside Fusion: no fasteners until the assembly is in Fusion. Press-in holes and edge distances follow the maker's documents. BOM: DRAWING-RULES 104. [build: test_fastener_pns] [look]
23. **One AP242 STEP** per item in a version; a .f3d beside it is not a second one (13). [release: test_release_structure]
24. **One assembly,** always built from the newest part models; no copy per rev. [look]
25. **Release checks:** `tools/checks/release_structure.py` runs on every filed version; a part with more than one solid is a warning only. [release: test_release_structure]
26. **Assembly packages and part drawings:** which item gets which drawing is DRAWING-RULES 40, 41. Every part still needs its full model. [release: test_release_structure] [look]
27. **Materials.** A part's material is the model's own: set the right one on the part when modeling, and the drawing and the BOM read it from there. A person may type other words over it on one drawing; an agent or a script never does, and none is guessed. The description says printed or machined. [gate: blank_materials] [build: test_material_from_model] [person]
28. **Where created: one build method per model, recorded, kept.** A model is always rebuilt with the tool and source that made it, written in its `MADE-WITH.md`; read that first. Only the user changes the method, after both outputs match. Checks, drawings and simulation may use any tool. [person]
29. **Fusion save location: ask, every project,** before its first save: hub, project and folder. Every model being worked on is also exported as AP242 STEP. [person]
30. **Model first, then everything from the model.** Drawings, parts lists and BOMs are regenerated, never typed or edited by hand. [look]
31. **Weldments and tube stock.** Every welded piece is its own part file and gets its own drawing; the weldment holds only welded pieces, and parts bolted on later go in the parent assembly. Tube stock: one solid per different piece, mirrored pieces are separate models. Sheets: DRAWING-RULES 74-97. [build: test_sheetmetal] [look]
32. **Show the problem.** A CAD problem or design question comes with a picture of the real model, the parts in question highlighted and labelled, posted with or before the question. No picture yet, no question yet. Moves made for the picture are never saved. [person]
33. **Show the proposal: visual confirmation, not words.** Every proposed part or layout comes with renders, highlighted and labelled; not modeled yet, model it first. It is not saved over the real model until the user approves. [person]
34. **Structural minimum wall and FEA before showing load-carrying parts.** The project sets its own structural wall; never assume one. Thin walls are fixed or approved by the user (`approved_thin`). FEA uses the project's real loads; report cases, safety factors and deflection. [build: test_cnc_structural] [look]
35. **No cloud Fusion** until the user lifts it: never start or drive a Fusion session in the cloud. Use Fusion on the work PC or build123d. [hook: test_no_cloud_fusion]

## App locks (one agent at a time on this PC)
Two desktop apps have a per-PC lock, so only one agent drives each at a time: local Autodesk **Fusion Desktop** (`-Name fusion-desktop`) and the **harness.design** desktop app (`-Name harness-design`). Each has its own lock; holding one never blocks the other. Any session in any repo is blocked while another holder has that lock (`-Repo` is recorded and shown only).
- **Script:** `tools\app-lock\app-lock.ps1` in the handbuilt-cad clone or plugin folder on the PC, run with `powershell -NoProfile -ExecutionPolicy Bypass -File`. The session-start note gives its full path.
- **Lock files:** `%LOCALAPPDATA%\handbuilt-cad\fusion-desktop.lock` and `harness-design.lock`, with a log beside each. They are outside every repo. Never delete a lock file by hand, and never clear a lock on time alone.
- **Fusion Desktop needs the lock** for running a script in the Fusion app, or driving or clicking the app. Save your work before release.
- **harness.design needs the lock** for the desktop app only: an agent clicking it, or the user driving it by hand. The harness.design cloud (MCP) tools do not need it, except an agent delete, which goes through the desktop app under the lock. `-Files` takes harness document ids or titles (`rBjB,QjYZ`).
- **Acquire** before use: `... app-lock.ps1 acquire -Name fusion-desktop|harness-design -Holder <your name> -Kind claude-code|cursor|remote -Repo <repo path> -Files <documents>`
- **Waiting line:** a refused acquire puts you in line. Run acquire again every few minutes to keep your place (45 minutes without a try drops it), or add `-WaitSec 240` so one call keeps trying. When the lock comes free, only the first in line can take it, for twice its longest gap between tries (2 to 15 minutes; 10 if it asked once), then the next. Stopped waiting: `... app-lock.ps1 leave -Name <name> -Holder <your name>`. `status` shows the line: with someone waiting, release between jobs.
- **Check in** at least every 10 minutes while working: `... app-lock.ps1 checkin -Name <name> -Holder <your name>` (Claude Code and Cursor may add `-StartPinger` on acquire; a hidden pinger then checks in every 5 minutes and exits with the session).
- **Close your windows first.** Before you release, close the documents, windows and dialogs your scripts opened in the app. Never close one you can't tie to your own work, and never end Fusion or harness.design by name.
- **Release** when done: `... app-lock.ps1 release -Name <name> -Holder <your name>`
- **Stale locks:** `... app-lock.ps1 check -Name <name>` clears a lock only when the last check-in was 15+ minutes ago AND the app is idle (`Fusion360.exe` not running; `harness.design.exe` with no open editor). Otherwise it says to ask the owner. `status` shows who holds it.

## Electrical and design plans
1. **Plan document.** Every design with electronics includes a plan document with wiring tables, a schematic, and an electronics BOM.
2. **Wiring tables.** List every required wire for each device signal. If GPIO/PCB pins can't be planned yet, leave the pin as TBA instead of assigning one.
3. **Real wiring.** Electrical designs carry real planned wiring (wire gauges, connectors, routing) and real device specs.
4. **Off-the-shelf CAD.** Off-the-shelf parts (dev boards, extrusion brackets, plates and similar hardware) use the supplier's official CAD model. Fasteners are the exception: they come from SR Fasteners, or as rule 22 says when SR Fasteners lacks one. Every other bought part is the maker's downloaded CAD model, and it must be accurate; where the maker publishes none, model the closest approximation from the maker's drawing, with the drawing number and every dimension source cited in the part's `MADE-WITH.md` (the user, 2026-11-23). A bought part with no maker model fails `tools/checks/release_structure.py`. Put the supplier's part number on the BOM. Every part model, purchased and fabricated, is filed as "Where files go" says: its build script or source in the project repo, its AP242 STEP in the models folder (a bought part's maker STEP in the version's `Parts/`, rule 21).

## Folder notes
Every folder the toolkit creates or uses (the parts home `~/cad-parts` root, each `<job>`, `<job>/src`, `<job>/runs`, the models folder, each Claude project folder and each job folder in it) has a README.md or AGENTS.md saying what is in it, who owns it, and where its paired folder is. An agent that creates a new job or folder adds one from `templates/notes/` (`tools/folder_notes.py` writes a note only when it is missing, never overwriting; it is the only writer of these notes, called by `setup.sh` and publish-to-models). Parts-home job folders are named `<name>_<MMDD>`. A models job folder is any folder holding `rev*` version folders, whatever its name (rule 16). Other folders are reported as warnings. `tools/folder_notes.py --check` lists folders missing one. This is the full rule.

## Where every tool lives
WSL/Linux paths; `bash scripts/verify-install.sh` checks all of them (setup runs it last). Env vars load in any `bash -lc` from `~/.config/handbuilt-cad/env.sh`.

| Tool | Path / command | Used by (skill) |
|---|---|---|
| CAD venv (build123d, OCP) | `$CAD_PY` (`~/.venvs/handbuilt-cad/bin/python`) | all CAD skills, cnc-part-check, cad-drawing, blend-fillet |
| Sim venv (gmsh, meshio) | `$SIM_VENV/bin/python` (`~/simvenv`) | sim-stack (`tools/quick_fea.py`) |
| CalculiX | `ccx` (`/usr/bin/ccx`, apt) | sim-stack |
| Gmsh | `gmsh` (`/usr/bin/gmsh`, apt) | sim-stack |
| ParaView | `xvfb-run -a pvpython` (apt `paraview`) | sim-stack |
| uv | `uv` (`~/.local/bin/uv`) | setup, venvs |
| Elmer, OpenFOAM | optional, **not installed by setup** (`sim/SIM_TOOLS.md`) | sim-stack full studies |
| App locks (Windows) | `tools\\app-lock\\app-lock.ps1` (PowerShell; "App locks" above) | any work in Fusion Desktop or the harness.design app |
| Job pack (share a whole job) | `$CAD_PY tools/job_pack.py --job <job> --out <folder>`: one zip with the STEP, drawings, test data and rebuild scripts, a README and a hashed file list | sharing a part or design with a person, a shop or another agent |
| Repo / parts / models | `$CAD_HOME`, `$HBCAD_PARTS_HOME`, `$MODELS_DIR` | publish-to-models, all |
