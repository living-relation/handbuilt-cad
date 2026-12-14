# Layout — where everything goes

> **No part files in this repo.** Build scripts and notes live in the working project repo, finished STEP and drawings in the models folder (`$MODELS_DIR/<job>/rev<LETTER>/`), runs and scans in the parts home. See `CAD-RULES.md` "Where files go".


[← Home](../../README.md)

This is the single CAD toolkit repo (tools, drawings, sim). It replaced handbuilt-models (2026-10-17); where everything came from is in `docs/history/README.md`.

```
handbuilt-cad/
├── README.md, AGENTS.md, CONTRIBUTING.md   front page, agent rules, PR rules
├── INSTALL.md, SETUP-PROMPT.txt   four install routes; the agent prompt
├── setup.sh / setup.ps1   toolkit setup (builds .venv from uv.lock; does not add the plugin)
├── install.cmd            Windows shortcut for setup.ps1
├── install-plugins.*      open the claude.ai Plugins page and copy the Cursor plugin when you run them
├── pyproject.toml, uv.lock, requirements-sim.txt, apt-sim.txt   pinned packages
├── local.toml.example     per-PC paths (models_dir, freecad_dir, ...); copy to local.toml (git-ignored)
├── docs/                  TOOLS.md (tools index), wiki/ (this wiki), history/ (where the code came from)
├── tools/                 the toolkit: features, cnc_check, quick_fea, views, viewer, an_fitting, blend,
│   │                      sketch_blend, chamfer_batch, rev, scan_helper
│   ├── checks/            model checks: mesh, printed walls, round-trip, interference, edge breaks, hole fixes, release structure
│   └── render/            smooth-shaded renders, section plots
├── drawing/               2D drawing engine (part / assembly sheets, rev letters, rev log, templates)
├── pipelines/fairsolid/   scan -> parametric STEP pipeline
├── sim/                   simulation: env.sh, SIM_TOOLS.md, install and smoke scripts, FreeCAD wrappers (freecad/)
├── skills/                agent skills; the plugin installs them
├── commands/              slash commands: one thin wrapper per skill (Cursor / menu)
├── examples/bracket/      worked example (run_all.sh)
├── templates/parts-home/ owner AGENTS.md that setup.sh puts in the parts home
├── scans/INDEX.md         list of raw scans (scans themselves are not in git)
├── scripts/               repo hooks: guard-staged, gitleaks
└── tests/                 pytest suite (.venv/bin/python -m pytest -q)
```

## Where new work goes

- **New part:** in the working project repo (where its rules say; else `cad/<job>/`) with `<part>.py` and notes. Older jobs in `~/cad-parts/<job>/src/` keep working there. Finished AP242 STEP and drawings go to `$MODELS_DIR/<job>/rev<LETTER>/` (skill `publish-to-models`), never into git. Working runs stay in `~/cad-parts/<job>/runs/`.
- **Working outputs and simulation runs:** `~/cad-parts/<job>/runs/<YYYYMMDD-HHMM>/` (`tools/paths.py run_dir`, `quick_fea.py --job`). Delete regenerable outputs once a run is published or superseded.

## What git ignores

Venvs, `__pycache__`, scan point clouds (`*.ply`), STEP/STL over 50 MB (listed by name in `.gitignore`), solver output (`*.frd`, `*.vtu`, `*.12d`, `*.cvg`, `*.sta`, big `.npz` meshes) under the iteration folders, and run folders (`runs/`, `sim-runs/`). Files already committed before these rules stay as they are.
