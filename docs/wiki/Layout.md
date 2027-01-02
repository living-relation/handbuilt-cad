# Layout — where everything goes

> **No part files in this repo.** Build scripts and notes live in the working project repo, finished STEP and drawings in the models folder (`$MODELS_DIR/<Claude project>/<job>/rev<LETTER>/`), runs and scans in the parts home. See `CAD-RULES.md` "Where files go".


[← Home](../../README.md)

This is the single CAD toolkit repo (tools, drawings, sim). It replaced handbuilt-models (2026-10-17); where everything came from is in `docs/history/README.md`.

```
handbuilt-cad/
├── README.md, AGENTS.md, CONTRIBUTING.md   front page, agent rules, PR rules
├── INSTALL.md, SETUP-PROMPT.txt   four install routes; the agent prompt
├── setup.sh / setup.ps1   toolkit setup (builds .venv from uv.lock; does not add the plugin)
├── install.cmd            Windows shortcut for setup.ps1
├── install-plugins.*      copy the Cursor plugin when you run them (no browser)
├── pc-setup.ps1           launcher for a PC setup with no clone (menu of parts)
├── CAD-RULES.md           the CAD and drawing rules the plugin gives projects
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
├── hooks/                 plugin session hooks (CAD-rules pointer, setup check, update notice, drawing copy check, Cursor copy refresh)
├── fusion/sr-cadlib/      helper library for Fusion API scripts
├── examples/bracket/      worked example (run_all.sh)
├── templates/             files setup and skills copy out: parts-home/ and models-folder/ guides, notes/ starters
├── scans/INDEX.md         list of raw scans (scans themselves are not in git)
├── scripts/               repo checks and helpers: guard-staged, gitleaks, verify-install, uninstall, skill checks
└── tests/                 pytest suite (.venv/bin/python -m pytest -q)
```

## Where new work goes

- **New part:** in the working project repo (where its rules say; else `cad/<job>/`) with `<part>.py` and notes. Older jobs in `~/cad-parts/<job>/src/` keep working there. Finished AP242 STEP and drawings go to `$MODELS_DIR/<Claude project>/<job>/rev<LETTER>/` (skill `publish-to-models`), never into git. Working runs stay in `~/cad-parts/<job>/runs/`.
- **Working outputs and simulation runs:** `~/cad-parts/<job>/runs/<YYYYMMDD-HHMM>/` (`tools/paths.py run_dir`, `quick_fea.py --job`). Delete regenerable outputs once a run is published or superseded.

## What git ignores

Venvs, `__pycache__`, `local.toml`, every part and model format (STEP, STL, PLY, F3D, SolidWorks and the rest; models live in the models folder), solver output (`*.frd`, `*.vtu`, `.npz`/`.npy` arrays, solver decks under `examples/` and `sim/` except the smoke references), archives, logs and run folders (`runs/`, `out/`, `sim-runs/`). Files already committed before these rules stay as they are.
