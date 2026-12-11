#!/usr/bin/env python3
"""Light working mesh from a STEP, and safe mesh helpers for slow checks.

Final print files stay STEP. Slow checks (fit, clash, renders, thin-wall scans) run on a lighter mesh
made from that STEP at the slicer-default tolerance (linear 0.003, angular 0.5). Fine meshes (0.001 /
0.01) are refused on big STEP files (the 187 MB carriage choked on them). The mesh lives in the run
folder and goes away with it.

    python tools/light_mesh.py part.step out.stl [--lin 0.003] [--ang 0.5]

The CAD venv's trimesh has no embree, manifold3d or fcl, so use these helpers for checks:
  closest_points(mesh, pts)   proximity.closest_point in chunks of 4000 points
  ray_sample(n)               keeps ray counts at or below 60,000
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

LIN, ANG = 0.003, 0.5
BIG_STEP_BYTES = 50 * 1024 * 1024
CHUNK = 4000
MAX_RAYS = 60_000


def check_tolerance(step: Path, lin: float, ang: float) -> None:
    if step.stat().st_size >= BIG_STEP_BYTES and (lin < LIN or ang < ANG):
        raise SystemExit(f"light_mesh: {step.name} is {step.stat().st_size / 1e6:.0f} MB; "
                         f"tolerance finer than lin {LIN} / ang {ANG} is refused")


def make_mesh(step: Path, out: Path, lin: float = LIN, ang: float = ANG) -> Path:
    check_tolerance(step, lin, ang)
    from build123d import export_stl, import_step
    export_stl(import_step(str(step)), str(out), tolerance=lin, angular_tolerance=ang)
    return out


def closest_points(mesh, pts, chunk: int = CHUNK):
    """(closest, distance, triangle_id) for many points without one huge call."""
    import numpy as np
    from trimesh.proximity import closest_point
    pts = np.asarray(pts, dtype=float)
    parts = [closest_point(mesh, pts[i:i + chunk]) for i in range(0, len(pts), chunk)]
    if not parts:
        return np.zeros((0, 3)), np.zeros(0), np.zeros(0, dtype=int)
    return tuple(np.concatenate([p[k] for p in parts]) for k in range(3))


def ray_sample(n: int) -> int:
    return max(1, min(int(n), MAX_RAYS))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", type=Path); ap.add_argument("out", type=Path)
    ap.add_argument("--lin", type=float, default=LIN); ap.add_argument("--ang", type=float, default=ANG)
    a = ap.parse_args(argv)
    print(make_mesh(a.step, a.out, a.lin, a.ang))
    return 0


if __name__ == "__main__":
    sys.exit(main())
