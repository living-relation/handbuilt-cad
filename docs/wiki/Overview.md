# Overview

[← Home](../../README.md)

## What this is

The handbuilt-cad plugin: tools, rules and skills for parts rebuilt by hand from 3D scans (or designed from scratch), and for checking and drawing them. It holds no part files: build scripts live in the working project repo, finished STEP and drawings in the models folder (`CAD-RULES.md` "Where files go"). The approach is deliberately "hand-built": instead of auto-converting a mesh to CAD, each part is measured from the scan (holes, bores, faces, angles), the numbers are rounded to sensible real values, and a short Python script (build123d) builds a clean solid from named dimensions. Change a number at the top of the script, run it again, get a new STEP.

On top of that, some parts get:

- **Strength checks (FEA):** Gmsh meshes the STEP, CalculiX solves load cases from each part LOADS.md (in its parts-home `src/`), ParaView/matplotlib render the results.
- **Topology optimisation:** density (SIMP) and stress-limited runs to see where material can go, then a rebuild as a machinable solid.
- **Machining plans:** setups, stock size, tools and tolerances (`MACHINING.md` in the billet knuckle part folder under `$MODELS_DIR`).

## The pieces and where they live

| Piece | Where | Notes |
|---|---|---|
| This repo (tools, rules, skills, docs; no part files) | GitHub `living-relation/handbuilt-cad`; on a PC the package home `%LOCALAPPDATA%\handbuilt-cad\package` (no clone), or the one clone `<projects>\active\handbuilt-cad` on a PC that changes this repo; WSL reaches either through `~/projects/handbuilt-cad` | The single source of truth for the toolkit |
| Fairsolid (scan cleanup / measuring helper) | `pipelines/fairsolid/` (older runs: the archived checkout, see `docs/FAIRSOLID.md`) | Part of this repo since 2026-10-17; the old GitHub repo was deleted on 2026-10-21 |
| Raw scans | Creality Scan folders on the PC, OneDrive, Google Drive | Not in git; listed in `scans/INDEX.md` |
| Simulation tools | WSL (CalculiX, Gmsh, ParaView, `~/simvenv`; Elmer and OpenFOAM with setup part `cfd`) | Installed by setup ([Setup](Setup.md)) |
| FreeCAD | Windows, the folder in `local.toml` `[paths] freecad_dir` (setup part `freecad` installs 1.1.4 in `%LOCALAPPDATA%\Programs\FreeCAD 1.1.4` when none is there) | Optional front end |
| Older trials | the owner's scratch folders (outside this repo) | Historical; not needed to use this repo |
| Agent box | A Linux machine the AI agent works on (a cloud session) | Some heavy runs happen there; results go to the parts home or the project repo, never into this repo |

## Where the parts are

Finished parts (for example the rear knuckle, billet knuckles, bezel, pedal adapter and PCV pipes) are in the models folder, one folder per Claude project with its jobs inside (`$MODELS_DIR/<Claude project>/<job>/rev<LETTER>/`). See [Parts](Parts.md) for where each kind of file goes.
