# Parts

[← Home](../../README.md)

Part build scripts are not kept in this repo. They live in the working project repo (`CAD-RULES.md` "Where files go"); big working files stay in each machine's **parts home**, created by `setup.sh`:

| What | Where | Notes |
|---|---|---|
| Build scripts, inputs, params, interface JSON, notes | the working project repo (else `cad/<job>/`); older jobs: `$HBCAD_PARTS_HOME/<job>/src/` | the editable source of a part |
| Working outputs (meshes, solver files, iteration STEPs, topo `.npz`, renders, interim JSON) | `$HBCAD_PARTS_HOME/<job>/runs/<YYYYMMDD-HHMM>/` | disposable; `tools/paths.py run_dir()` |
| Old versions of build scripts | git history of the working project repo | no `_archive` folder |
| Finished STEP and drawings | `$MODELS_DIR/<Claude project>/<job>/rev<LETTER>/` | AP242 STEP; assembly references `Parts/`; only the newest version kept; .f3d only when needed; no scripts |

Cleanup: the cad-cleanup skill (`tools/cad_sweep.py`) lists which runs stay and which go, report first, and deletes only after the user's yes. Runs are never moved aside to an archive.
