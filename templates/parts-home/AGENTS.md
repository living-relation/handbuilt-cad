# cad-parts (owner: handbuilt-cad)

Created by handbuilt-cad (https://github.com/living-relation/handbuilt-cad) setup.

Used by: handbuilt-cad's tools (`tools/paths.py`, `quick_fea.py --job`, `folder_notes.py`) and its `publish-to-models` skill. They find it through HBCAD_PARTS_HOME.
Deleting, moving or renaming this folder breaks those tools and loses the part build scripts kept here.

- `<job>/src/` : part build scripts, inputs, params, interface JSON, notes, for older jobs. New jobs keep their build scripts in their project repo (handbuilt-cad `CAD-RULES.md` "Where files go"). Job names match the models folder.
- `<job>/runs/<YYYYMMDD-HHMM>/` : working outputs (meshes, solver files, iteration STEPs, topo .npz, renders, interim JSON). Disposable.
- Finished AP242 STEP and drawings (plus the version's SUMMARY.md) are published to the models folder with publish-to-models. Review views, strength summaries and working notes stay here.
- Old runs are cleaned by the cad-cleanup skill (`tools/cad_sweep.py`), report first. Nothing is moved aside to an archive.
- Logs and caches are deleted, not kept.
- Old script versions live in git (the project repo), not here.
- Never commit anything here to a public repo.
