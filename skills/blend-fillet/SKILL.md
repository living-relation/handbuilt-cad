---
name: blend-fillet
description: >-
  Use when a fillet fails where two bodies meet (a tilted arm on a plate, a
  lofted or multi-face junction) and that edge needs a rolling-ball blend
  instead, even if the user only says the fillet won't take. Runs on the
  user's machine.
---
The project's own rules win over this skill. Fillet order, batching and "skip and list failures" are in cnc-part-check (Fillets and edge breaks); this skill is only the fallback for one junction the kernel can't fillet.

## When
After all cuts, as part of the last fillet pass, and only once the kernel fillet on that junction has failed in small batches. Typical junctions: a tilted arm on a plate, lofted or multi-face bodies. The fallback is a rolling-ball blend solid from `$CAD_HOME/tools/blend.py`, used instead of the kernel fillet. If the blend also fails, skip it and list it with the other skipped fillets (build report and drawing notes); never stall the model on it.

Paths: `$CAD_HOME` is the CAD toolkit folder that setup made (the session hook names it; on Windows `%LOCALAPPDATA%\handbuilt-cad\package`, or the clone on a clone PC). When it is empty, setup has not run here: read the files in this plugin's folder (`${CLAUDE_PLUGIN_ROOT}`; outside Claude Code, two folders above this skill) and run the cad-setup skill before any tool.

## Where it runs
WSL or Linux on the user's machine, with the handbuilt-cad venv (shapely; `compare` also needs scipy). Output to the job's working folder, never into the repo.

## Gotchas
- It runs only under WSL or Linux: `blend.py` imports the Unix-only `resource` module, so Windows Python fails on import.
- Judge the added volume by `rep` (it measures the blend locally), never by `part.volume - base.volume`: the kernel's volume can be about 1 % off on extruded or B-spline bodies, which is more than the whole fillet.

## Use
```python
import os, sys; sys.path.insert(0, os.path.join(os.environ["CAD_HOME"], "tools"))
from blend import blend, fuse_blend
res = blend(arm, plate, r=6)              # .pieces, .expected_mm3, .samples, .notes, .skipped
part, rep = fuse_blend(arm + plate, res)  # fused part + checks
```
CLI: `$CAD_PY $CAD_HOME/tools/blend.py pair A.step B.step --r 6 [--base body.step] -o out`; `demo` / `compare` try it on a test shape. Method (section loft, adaptive spacing, crease-normal fallback) is in the module docstring.

## Accept only if
- `rep` shows one valid solid, a clean STEP re-import, and added volume within 10 % of `expected_mm3` (an inside-out or fake solid fails this).
- Every entry in `res.skipped` (crease sections left out; wide gaps split the blend) is listed as a skipped fillet.
- cnc-part-check is re-run on the final solid, and you've looked at a smooth render of the blend before sending.
