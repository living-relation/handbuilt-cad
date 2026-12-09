"""Stage 55 - auto-sketch: survey the part on three axes, list its features, write a
build123d starter script, and (with the CAD python) build it.

Plan "Auto-sketch and starter script" (docs/SURFACE_FIT_PLAN.md). Runs after stage 30 and
reads only its report, the frame and the modelling mesh. Writes into the run folder:

  55_features.json  the named feature list (shared with the closed-solid and freeform work)
  55_starter.py     the build123d script, every size a named number, no fillets
  55_starter.step   only when the script built exactly one valid solid

Grading against the scan and choosing the run's result happen in the pipeline, not here.

Run standalone:
    python -m fairsolid.stages.s55_sketch MESH FRAME FIT_REPORT OUT_DIR [--cad-py PATH]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import trimesh

from ..axis_survey import survey
from ..feature_plan import plan_features
from ..geom import Frame
from ..script_writer import run_script, write_script
from ..subproc import emit


def sketch(mesh_path: Path, frame_path: Path, report_path: Path, out_dir: Path, *,
           cad_py: Path | None = None) -> dict:
    report = json.loads(Path(report_path).read_text(encoding="utf-8"))
    tol = float(report["tolerance"]["value_mm"])
    mesh = trimesh.load(mesh_path, force="mesh", process=False)
    mesh.vertices = Frame.load(frame_path).to_canonical(np.asarray(mesh.vertices, dtype=float))
    plan = plan_features(survey(mesh, report, tol), report)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    features = out_dir / "55_features.json"
    features.write_text(json.dumps(plan, indent=1), encoding="utf-8")
    script = Path(write_script(plan, out_dir / "55_starter.py")["path"])
    out = {"stage": "sketch", "features": str(features), "script": str(script),
           "main_axis": plan["main_axis"], "volume_ratio": plan["volume_ratio"],
           "n_features": len(plan["features"]), "flags": plan["flags"], "tolerance_mm": tol}
    if cad_py is None or not Path(cad_py).exists():
        out["build"] = {"ok": False, "error": "no CAD python (set CAD_PY); script not run"}
        return out
    step = out_dir / "55_starter.step"
    if step.exists():
        step.unlink()
    out["build"] = run_script(Path(cad_py), script, step)
    out["step"] = str(step) if out["build"].get("ok") and step.exists() else None
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mesh", type=Path)
    ap.add_argument("frame", type=Path)
    ap.add_argument("report", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--cad-py", type=Path, default=None)
    a = ap.parse_args()
    emit(sketch(a.mesh, a.frame, a.report, a.out_dir, cad_py=a.cad_py))


if __name__ == "__main__":
    main()
