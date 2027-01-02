# Fairsolid

**A private helper tool for Grok Bot. It is not a product, and nobody is meant to run it by hand.**

Grok Bot uses Fairsolid as one step in building clean CAD models from the user's 3D scans. Grok Bot builds the final solid parts itself, as parametric build123d scripts. Fairsolid does the groundwork and makes surfaces for open spaces.

## What Grok Bot uses it for

- **Cleanup and scale check.** Load a scan, repair it, smooth away scan texture, and confirm the size is true. Fairsolid never rescales. If a size check fails, it stops.
- **Frame.** Find the part's main directions and origin, so measurements come out square.
- **Measuring.** Fit flats, holes, rounds, fillets, posts and blends, measure the scan noise, and snap sizes. Grok Bot reads these numbers to write the parametric model. The fit also writes `fits/fits.csv`, one row per fitted area; a snapped size's source stays `TBD` until someone cites a primary source.
- **Closed solid (stage 60).** Grow the fitted flats and rounds past their edges, let them cut space into cells, keep the cells the scan fills, then add the measured fillets. The result is one valid, closed solid (AP242 STEP) with true flats and rounds, but no feature history. The better passing of this and the stage-50 rebuild becomes `"primary"`; if neither passes, the failed solids are kept renamed `*_rejected_attempt_NOT_A_PART.step` and the labelled faceted fallback is written. A part with curved areas takes a second way: every scan face belongs to one surface, and each curved area is filled between its neighbours' edges, smooth to the ones it blends into, so the edges are shared and the solid is closed by construction. A part whose curved areas can't be filled that way is refused with the reason.
- **Reference-scan surfaces.** For scans of a space instead of a part (like the engine bay around the catch can), it makes smooth open B-spline surfaces plus datums as STEP to design against.

The automatic fit stage alone does not make a finished machined-looking solid. That job belongs to Grok Bot's hand-built models.

## Goals it serves

- Final models look like perfect machined parts, with straight flats, true rounds and clean sizes. They are not copies of the imperfect scan.
- Scan texture is never carried into a model.
- Scan scale is locked. Units only affect snapping and display.

## Commands (for Grok Bot)

Always run inside the venv. Put each scan in its own new folder under `runs\`.

    .venv\Scripts\fairsolid.exe prepare SCAN --run runs\X
    .venv\Scripts\fairsolid.exe choose N --run runs\X
    .venv\Scripts\fairsolid.exe fit --run runs\X --units metric
    .venv\Scripts\fairsolid.exe assemble --run runs\X
    .venv\Scripts\fairsolid.exe fits-csv --run runs\X [--out JOB\fits\fits.csv]
    .venv\Scripts\fairsolid.exe sketch --run runs\X [--cad-py CAD_PYTHON]
    .venv\Scripts\fairsolid.exe refscan --run runs\X [--knit] [--patch-box x0,y0,z0,x1,y1,z1] [--no-tidy]

Tests: `.venv\Scripts\python.exe -m pytest -q` (about 8 minutes). See `AGENTS.md` for working rules.

### Linux / WSL

Fairsolid also runs on Linux and in WSL (Ubuntu). It lives in handbuilt-cad (the old `living-relation/fairsolid`
repo was deleted on 2026-10-21), so use the handbuilt-cad clone and give
`pipelines/fairsolid/` its own Python 3.13 venv with [uv](https://docs.astral.sh/uv/) (or `bash setup.sh --with-fairsolid`).
It matches the Windows pin, 3.13.12. **On a Windows PC with WSL don't clone again:** the one clone is in the Windows
projects folder (`projects\active\handbuilt-cad`) and WSL uses it through its link, so skip the first line. The clone
line is for a plain Linux machine:

    git clone https://github.com/living-relation/handbuilt-cad ~/projects/handbuilt-cad
    cd ~/projects/handbuilt-cad/pipelines/fairsolid
    uv venv --python 3.13.12 .venv
    uv pip install --python .venv/bin/python -e ".[test]"

Then use the same commands with `.venv/bin/fairsolid` and forward slashes:

    .venv/bin/fairsolid prepare SCAN --run runs/X
    .venv/bin/fairsolid choose N --run runs/X
    .venv/bin/fairsolid fit --run runs/X --units metric
    .venv/bin/fairsolid assemble --run runs/X

Tests: `.venv/bin/python -m pytest -q`. Tools that call Fairsolid from elsewhere (for example the
handbuilt-cad `tools/scan_helper.py`) find it through the `FAIRSOLID_HOME` environment variable,
which should point at this folder (handbuilt-cad `pipelines/fairsolid/`; the helper falls back to it).
Test meshes (`tests/data/*.stl`, `nominal.step`) are synthetic and gitignored; `tests/make_fixture.py` makes them.
To share a whole job (model, test data, rebuild scripts) use the toolkit's `tools/job_pack.py`; `--with-fairsolid` adds this pipeline's source.

## Stages

| Stage | Does |
|---|---|
| `s00_ingest` | load STL/OBJ/PLY/XYZ |
| `s10_sanitize` | repair, smooth, decimate |
| `s15_idealize` | snap vertices onto measured planes and cylinders |
| `s20_frame` | measure primitives, pick orientation and origin |
| `s30_fit` | area map, surface fits, snapping, size check; the hard-point table `fits/fits.csv` |
| `s40_refscan` | open B-spline surfaces and datums for reference scans |
| `s50_reconstruct` | prismatic rebuild |
| `s55_sketch` | three-axis slice sketches, named feature list `55_features.json`, build123d starter script `55_starter.py`, built with `$CAD_PY` and graded |
| `s60_assemble` | one closed solid: flats and rounds by cells picked against the scan, parts with curved areas by patches filled between shared edges (borders in `60_borders.json`); fillets last |
| `s70_deviate` | grade against the cleaned scan |
| `s75_review` | check-report pictures of a result that did not pass (deviation heatmap) |
| `s80_export` | world placement; on a failed build the labelled faceted fallback STEP (not editable, never primary) and, if asked, a mesh-only STL |

## Docs

- `docs/SURFACE_FIT_PLAN.md` is the design plan and decisions.
- `recipes/` has verified commands for the underlying tools.

Fairsolid was formerly named scan2step.