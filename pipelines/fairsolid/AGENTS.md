# Notes for AI assistants running Fairsolid

## Read first, before starting work or asking
Before starting work or asking the maintainer anything, read in order: (1) this guide and handbuilt-cad's
`AGENTS.md` (Fairsolid lives in handbuilt-cad's `pipelines/fairsolid/`, see `docs/FAIRSOLID.md`), (2) the binding
rules there (`AGENTS.md`, `CONTRIBUTING.md`), (3) live state in handbuilt-cad's root `STATE.md` /
`STATE-<slug>.md` and `BACKLOG.md` (no HANDOFF/handoffs files; STATE-<slug> is the handoff), (4) notes only in
`<Projects>\_claude\Claude Projects\Working Memory\memory\handbuilt-cad\INDEX.md`. If a rule or note already answers a question, act on it and cite it - never ask the
maintainer something the rules already answer.

Fairsolid is Grok Bot's private helper tool (see README). It is not meant for manual use.

- Always run the venv: `.venv\Scripts\fairsolid.exe ...` (or `.venv\Scripts\python.exe -m fairsolid.cli ...`).
  Don't install into the system Python, and don't set PYTHONIOENCODING.
- On Linux / WSL, use the checkout's own venv: `.venv/bin/fairsolid ...` (setup in README,
  "Linux / WSL"). Keep the clone on the Linux file system, not `/mnt/c`. Use `runs/X` paths.
  Other tools find it through `FAIRSOLID_HOME` (handbuilt-cad's `tools/scan_helper.py` falls back to this folder).
- Put each scan in its own new folder under `runs\`. Never reuse or overwrite an existing run
  folder unless the user asks. `runs\` is not committed.
- Never rescale a scan. If a size or units check stops a run, report it; don't "fix" it with
  a scale factor. `fit --units` only picks the hole-size table.
- Closed part: `prepare SCAN --run runs\X`, show `runs\X\20_previews\*.png`, then `choose N --run runs\X`,
  then `fit --run runs\X`. Use `run SCAN --run runs\X` for unattended runs.
- Open space (reference scan): `prepare SCAN --run runs\X`, then `refscan --run runs\X`
  (`--knit`, `--patch-box x0,y0,z0,x1,y1,z1`, `--no-tidy`, `--cell MM`).
- Which STEP to hand over: the `"primary"` entry in `runs\X\state.json` for parts. After `fit`, `sketch --run runs\X` writes the feature list and a build123d starter script (`55_starter.py`, run with the CAD python, `$CAD_PY`); a result that passes the deviation check becomes `"primary"`, a failure leaves `55_failure.md`, the script as a draft and the rejected build as `55_starter_rejected_NOT_A_PART.step` (never handed over or made primary; delete the run only if it is a blob or nowhere near the part). The starter script, `fits/fits.csv` and `55_features.json` go into the working project repo; STEP and scans stay out of git.
  For reference scans, use `40_ref_surfaces.step` and `40_ref_datums.step`.
- Pictures for the user: shaded result next to a plain grey scan render from the same angles.
  No heat maps or coloured-deviation images. Still report the numbers (median, p95, % within tolerance).
- To picture a part result: tessellate the STEP with cadquery, move `10_clean.ply` into the frame
  (`Frame.load(20_frame.json).to_canonical`), and draw both with `render_pair` from
  `fairsolid.stages.s40_refscan` (grey scan on top, shaded result below, same cameras).
- Large scans (1-3 million faces) take minutes. Run them in the background and check back.
- Tests: `.venv\Scripts\python.exe -m pytest -q` (takes about 8 minutes).
- Don't commit `CLAUDE.local.md` or any memory files.
