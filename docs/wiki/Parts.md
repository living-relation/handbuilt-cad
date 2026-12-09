# Parts

[← Home](../../README.md)

Part build scripts are not kept in this repo. They live in the working project repo (`CAD-RULES.md` "Where files go"); big working files stay in each machine's **parts home**, created by `setup.sh`:

| What | Where | Notes |
|---|---|---|
| Build scripts, inputs, params, interface JSON, notes | the working project repo (else `cad/<job>/`); older jobs: `$HBCAD_PARTS_HOME/<job>/src/` | the editable source of a part |
| Working outputs (meshes, solver files, iteration STEPs, topo `.npz`, renders, interim JSON) | `$HBCAD_PARTS_HOME/<job>/runs/<YYYYMMDD-HHMM>/` | disposable; `tools/paths.py run_dir()` |
| Iteration history, superseded versions, costly results | `$HBCAD_PARTS_HOME/_archive/<job>/` | read-only by convention |
| Finished STEP and drawings | `$MODELS_DIR/<job>/rev<LETTER>/` | AP242 STEP; assembly references `Parts/`; 2 latest versions kept; .f3d only when needed; no scripts |

Cleanup: once a run is published or superseded, delete its regenerable outputs; keep only results that are costly to regenerate, in `_archive/<job>/`. Logs and caches are deleted.
