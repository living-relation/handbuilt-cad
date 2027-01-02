# Workflow — scan to machined part

[← Home](../../README.md)

> **For the agent.** You (the person) don't need to run anything on this page. Your AI agent reads it and runs the commands. Your part is the [3 steps on the Install page](Install.md#the-whole-thing-in-3-steps).

```
 scan (Creality)  →  triage  →  Fairsolid helper  →  hand-built script  →  STEP / Fusion
                                                         │
                                                         └→  FEA / topology  →  machining plan
```

1. **Scan.** Parts are scanned with a Creality scanner (Creality Scan app). Projects live in the scanner's project folder (for example `%USERPROFILE%\AppData\Local\Creality\CrealityScan\Projects\…`); exported meshes are `result\Mesh.ply` / `Fused.ply`. Scans stay outside git ([scans/INDEX.md](../../scans/INDEX.md)).
2. **Triage.** Pick the best mesh for the part (closed, clean, highest detail), note its size, triangle count and hash in `scans/INDEX.md`. Triage pictures go next to the part (for example `bezel/triage_a.png`).
3. **Fairsolid helper** (`pipelines/fairsolid/`). Cleans and decimates the scan (`10_clean.ply`), idealises it (`15_ideal.ply`), finds a coordinate frame (`20_frame`) and can fit reference surfaces (`refscan` → `40_ref_surfaces.step`). Runs live outside git (`FAIRSOLID_RUNS`; runs before 2026-10-17 in the archived checkout, see `docs/FAIRSOLID.md`). The hand-built work only reads Fairsolid outputs.
4. **Measure and hand-build.** In the working project repo, a part script loads the scan (or the Fairsolid output), applies a rigid frame (`frame_hb.json`, never a scale), measures features (circle fits for holes/bores, plane fits for faces, sections), rounds them to real values and records them (`MEASURED.md`). The build123d script then builds the solid from named dimensions and writes STEP (STL only for a print job). A fit check compares the solid to the scan (median / p95 distance, % within 0.5 mm) and renders model-vs-scan pictures.
5. **STEP / Fusion.** Open the STEP in Fusion from the models folder (`$MODELS_DIR/<Claude project>/<job>/rev<LETTER>/`) or the run folder. It is a normal solid body.
6. **FEA and topology (optional).** For structural parts (scripts in the project repo; older jobs in `~/cad-parts/<job>/src/`; outputs in the parts home `runs/`): loads from `LOADS.md` → `mesh_*.py` (Gmsh, tet10) → `fea_*.py` writes CalculiX decks → `ccx` → `post_*.py` reads `.frd`, reports safety factor per load case and renders. Topology: `topo_simp*.py` (density), `topo_stress.py` (stress-limited, nlopt MMA + pypardiso), then a manual rebuild as a machinable solid and a full FEA re-check. Every derived design must pass the interface / location checks of that part.
7. **Machining.** Pick a final version, check wall thickness / tool access (`wall_check.py`), write setups, stock and tolerances (`MACHINING.md`). Publish the final STEP to the models folder (`publish-to-models`).
