# Notes for AI assistants running Fairsolid

## Read first, before starting work or asking
Before starting work or asking the maintainer anything, read in order: (1) this guide and handbuilt-cad's
`AGENTS.md` (Fairsolid lives in handbuilt-cad's `pipelines/fairsolid/`, see `docs/FAIRSOLID.md`), (2) the binding
rules there (`AGENTS.md`, `CONTRIBUTING.md`), (3) live state in handbuilt-cad's root `STATE.md` /
`STATE-<slug>.md` and `BACKLOG.md` (no HANDOFF/handoffs files; STATE-<slug> is the handoff), (4) notes only in
`<Projects>\_claude\Claude Projects\Working Memory\memory\handbuilt-cad\INDEX.md`. If a rule or note already answers a question, act on it and cite it - never ask the
maintainer something the rules already answer.

Fairsolid is Grok Bot's private helper tool (see README). It is not meant for manual use.

**Development of the fitting has ended (the owner, 2026-12-24).** Use the tool as it is. When a part does not
close or grades badly, don't tune it or write more fitting code: model the part by hand from the scan and the
fits (scan-to-parametric skill). Fix only real bugs, where a stage crashes or reports something false.

- Always run the venv: `.venv\Scripts\fairsolid.exe ...` (or `.venv\Scripts\python.exe -m fairsolid.cli ...`).
  Don't install into the system Python, and don't set PYTHONIOENCODING.
- On Linux / WSL, use the checkout's own venv: `.venv/bin/fairsolid ...` (setup in README,
  "Linux / WSL"). A plain Linux machine keeps its clone on its own file system; on a Windows PC, WSL uses the one Windows clone. Use `runs/X` paths.
  Other tools find it through `FAIRSOLID_HOME` (handbuilt-cad's `tools/scan_helper.py` falls back to this folder).
- Put each scan in its own new folder under `runs\`. Never reuse or overwrite an existing run
  folder unless the user asks. `runs\` is not committed.
- Never rescale a scan. If a size or units check stops a run, report it; don't "fix" it with
  a scale factor. `fit --units` only picks the hole-size table.
- Closed part: `prepare SCAN --run runs\X`, show `runs\X\20_previews\*.png`, then `choose N --run runs\X`,
  then `fit --run runs\X`, then `assemble --run runs\X`. Use `run SCAN --run runs\X` for unattended runs.
- Open space (reference scan): `prepare SCAN --run runs\X`, then `refscan --run runs\X`
  (`--knit`, `--patch-box x0,y0,z0,x1,y1,z1`, `--no-tidy`, `--cell MM`).
- Which STEP to hand over: the `"primary"` entry in `runs\X\state.json` for parts (`primary_route` says
  s50 or s60; the better passing one wins). Solid bodies only:
  if the build fails there is no `"primary"`, only `runs\X\FAILED.md` (where and by how much it missed, with the
  miss map). The run's working files and `50_rejected_attempt_NOT_A_PART.step` stay so the part can be retried;
  never hand that over. Delete a failed run only when it is a blob or nowhere near the intended part.
  A failed run also writes `80_part_faceted_NOT_EDITABLE.step` (state key `"fallback"`, never `"primary"`):
  the scan triangles wrapped in STEP, openable but not editable. You choose per part whether that is
  acceptable (the owner, 2026-12-09); if you hand it over, say it is a mesh in STEP. `--no-faceted` skips it.
  Then build the part by hand from the fits (scan-to-parametric skill). Never hand over a mesh as a part.
  A failed `assemble` keeps its solid as `60_rejected_attempt_NOT_A_PART.step` (never hand it over).
  `choose N --mesh-fallback` also writes `80_mesh_only_NOT_A_SOLID.stl`; only when the user asks for a mesh.
- After `fit`, `sketch --run runs\X` writes the feature list and a build123d starter script
  (`55_starter.py`, run with the CAD python, `$CAD_PY`). Its solid is one more candidate for
  `"primary"` beside s50 and s60 (`primary_route` s55). A failing one is kept as
  `55_rejected_attempt_NOT_A_PART.step` (never hand it over), and `FAILED.md` points at the draft
  script. The starter script, `fits/fits.csv` and `55_features.json` go into the working project
  repo; STEP and scans stay out of git.
  For reference scans, use `40_ref_surfaces.step` and `40_ref_datums.step`.
- Always run `fit`, then `assemble` (stage 60, closed solid) beside the stage-50 result; the better
  passing one becomes `"primary"` (the owner, 2026-12-09). Stage 60 picks its own way: cells for flats
  and rounds, filled patches for a part with curved areas (`method` in `60_assemble.json`). A curved
  casting takes 10 to 60 minutes. Report the numbers from `60_assemble.json`: how many patches, the
  largest gap and crease at a smooth joint, `patches_off_scan`, and `scan_repairs` (bad scan that was
  smoothed over: how much, how far it moved). Tell the user when `weak_faces_left` or the grade's
  `not_sampled_mm2` is not 0: a print or STL export can miss those faces. If it is refused, the reason
  and the open places are in `FAILED.md`; build the part by hand from the scan. Ask the user before a result with freeform patches
  goes any further than a check (scan-to-parametric skill).
- Pictures for the user: shaded result next to a plain grey scan render from the same angles.
  Always report the numbers (median, p95, % within tolerance).
- Deviation heatmaps (scan coloured by distance from the model) go only in check reports for parts made
  from a scan or mesh, e.g. `review\` from stage 75. Fix the colour scale to the tolerance. Never put one
  in everyday pictures. (Owner decision C3 a, 2026-12-08.)
- To picture a part result: tessellate the STEP with cadquery, move `10_clean.ply` into the frame
  (`Frame.load(20_frame.json).to_canonical`), and draw both with `render_pair` from
  `fairsolid.stages.s40_refscan` (grey scan on top, shaded result below, same cameras).
- Large scans (1-3 million faces) take minutes. Run them in the background and check back.
- Tests: `.venv\Scripts\python.exe -m pytest -q` (takes about 8 minutes).
- Don't commit `CLAUDE.local.md` or any memory files.
