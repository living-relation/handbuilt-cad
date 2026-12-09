"""Vote each cell part or air against the cleaned scan (stage 60).

Points are drawn at random inside each cell (inside the cell's own boundary,
not just its bounding box - a ring-shaped cell's centre is in the hole) and
the scan is asked whether each one is inside the part. The share of "inside"
answers decides the cell.

Clear cells are decided outright. A cell whose share sits between UNSURE_LOW
and UNSURE_HIGH is kept on the majority but flagged: on a clean scan this
only happens to sliver cells between near-identical surfaces, and on a messy
one it marks a place a person should look at.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

SAMPLES_PER_CELL = 48
MAX_DRAWS_PER_CELL = 4_000
MIN_SAMPLES = 8
UNSURE_LOW = 0.3
UNSURE_HIGH = 0.7
CLASSIFY_TOL_MM = 1e-6


def _cell_volume(cell) -> float:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(cell, g)
    return float(g.Mass())


def _points_inside_cell(cell, rng: np.random.Generator, want: int, max_draws: int) -> np.ndarray:
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN

    box = Bnd_Box()
    BRepBndLib.Add_s(cell, box)
    lo_hi = np.asarray(box.Get(), dtype=float).reshape(2, 3)
    cls = BRepClass3d_SolidClassifier(cell)
    got = []
    draws = 0
    while len(got) < want and draws < max_draws:
        batch = rng.uniform(lo_hi[0], lo_hi[1], size=(64, 3))
        draws += len(batch)
        for p in batch:
            cls.Perform(gp_Pnt(*p), CLASSIFY_TOL_MM)
            if cls.State() == TopAbs_IN:
                got.append(p)
                if len(got) >= want:
                    break
    return np.asarray(got, dtype=float).reshape(-1, 3)


def pick_cells(cells, inside: Callable[[np.ndarray], np.ndarray], *,
               samples: int = SAMPLES_PER_CELL, seed: int = 0) -> list[dict]:
    """One decision per cell: keep, unsure, inside share, samples used, volume."""
    rng = np.random.default_rng(seed)
    out = []
    for i, cell in enumerate(cells):
        pts = _points_inside_cell(cell, rng, samples, MAX_DRAWS_PER_CELL)
        vol = _cell_volume(cell)
        if len(pts) < MIN_SAMPLES:
            out.append({"cell": i, "volume_mm3": round(vol, 6), "samples": int(len(pts)),
                        "inside_share": None, "keep": False, "unsure": True})
            continue
        ans = np.asarray(inside(pts))
        if ans.shape != (len(pts),):
            raise ValueError(f"inside test answered {ans.shape} for {len(pts)} points")
        share = float(np.count_nonzero(ans)) / len(pts)
        out.append({"cell": i, "volume_mm3": round(vol, 6), "samples": int(len(pts)),
                    "inside_share": round(share, 4), "keep": share >= 0.5,
                    "unsure": bool(UNSURE_LOW < share < UNSURE_HIGH)})
    return out
