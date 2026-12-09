# Conventions

[← Home](../../README.md)

- **Scan scale stays true.** Only rigid moves (rotate/translate) between scan and part. Never scale a scan to "fix" a size; measure, then round to a real value.
- **Smooth, machined-look solids.** Flat faces, true cylinders, real fillets. No faceted or blobby mesh-derived surfaces in final parts.
- **Named dimensions.** Every size is a named number at the top of the part script (or in `params.json`) so it can be changed and rebuilt.
- **Units:** millimetres, degrees, newtons, MPa, kilograms. Threads named by standard (e.g. 7/8-14 UNF).
- **Fixed interfaces.** Derived designs (billet knuckles) keep every hole, bore, eye and mount exactly where the approved model has them, checked automatically.
- **Safety factor target (knuckle project convention):** 2.0× on yield at the `LOADS.md` cases for its structural parts. Not a repo-wide rule; other jobs use the owner's target.
- **Electronics:** every design with electronics has a plan document (wiring tables, schematic, electronics BOM). Wiring tables list every required wire; unplanned GPIO/PCB pins are TBA. Electrical designs use real gauges, connectors, routing and device specs ([`AGENTS.md`](../../AGENTS.md) "Electrical and design plans").
- **Off-the-shelf CAD.** Off-the-shelf parts use the supplier's official CAD model. A bought part with no maker model fails `tools/checks/release_structure.py`. Put the supplier's part number on the BOM. Save every part model in a `parts/` folder inside the project.
- **Git:** the rules are in [`AGENTS.md`](../../AGENTS.md) and [`CONTRIBUTING.md`](../../CONTRIBUTING.md): branch -> PR -> review -> merge, never commit or push to `main`, never force-push or rewrite pushed history, never skip a hook. There is one clone, in Windows; WSL reaches it through the `~/projects/handbuilt-cad` link. Run git from Windows and pull with `git pull --ff-only`.
- **Backups:** git history is the backup for anything in the repo. The projects `_archive` folder is only for obsolete work, and only with the owner's OK; no zip snapshots there before changes.
- **STEP (plus .f3d when needed):** AP242 STEP is the filed model format in the models folder, with a Fusion .f3d beside it only when it is needed to keep working (CAD-RULES 13); a print STL, if a job needs one, stays in the parts home.
- **One part, one solid.** A separate install step is a separate part. Several pieces are an assembly of linked STEP files in `Parts` (Fusion: right-click > Open), never one fused body. Every fastener is inserted with SR Fasteners, no exceptions, and stays as bodies inside the assembly STEP. The material on the drawing and BOM is the real one; a Fusion material is only a file property (CAD-RULES 27).
- **Models folder:** `$MODELS_DIR/<job>/rev<LETTER>/` (existing job names kept) holds AP242 STEP only, drawings, and the version's SUMMARY.md. An assembly STEP references `Parts/`. A Fusion .f3d only when needed (CAD-RULES 13). Build scripts and notes live in the project repo; runs and scans stay in `~/cad-parts/<job>/` (CAD-RULES "Where files go"). Keep the 2 latest versions of each assembly; never delete 3D scans.
- **Where created:** every model keeps the build method that made it (script + engine, or Fusion document), recorded in `MADE-WITH.md` and the project's model list; switching method is the owner's call after a match check (CAD-RULES 28).
- **FEA after approval:** run strength checks (FEA) only after the owner approves the geometry, unless they ask for early tests.
- **CNC machined parts:** follow [`CNC-MACHINING-RULES.md`](../CNC-MACHINING-RULES.md) (Xometry design guide plus project rules). Project rules in [`AGENTS.md`](../../AGENTS.md) and [`DECISIONS.md`](../../DECISIONS.md) win where they're stricter. A CNC wall under 0.030" (0.762 mm) metal or 0.060" (1.52 mm) plastic/composite fails. Inside corners are 1.3× the nearest standard tool radius, never an exact standard size. Edge breaks are never auto-applied.
- **Minimum wall (3D printed parts):** structural / critical features only, and never assumed: use the value the owner gave (`cnc_check.py --process printed --min-wall`, a walls config). Anything unclear is flagged for the owner.
- **Capped sections:** every rendered section view is closed-surface clipped (cut faces filled), never open cut faces that look like hollow shells (`tools/render/section.py`).
- **Keep out of git:** raw scans, solver output, venvs, secrets, personal files. Files over 50 MB are listed by name in `.gitignore`.
- **Paths don't move.** Existing folders keep their names so scripts keep working; if something must move, update the scripts and leave a pointer.
