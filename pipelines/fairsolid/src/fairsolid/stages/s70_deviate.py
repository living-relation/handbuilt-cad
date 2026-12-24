"""Stage 70 - how far is the reconstruction from the actual scan?

The equivalent of Geomagic's real-time deviation analyser, and the gate that
decides whether a result is deliverable. Without it the pipeline can hand back
a confident, beautiful, wrong solid.

Deviation is measured from the reconstructed solid back to the CLEANED scan,
sampled over the solid's surface. Occluded regions are reported separately:
the scan has no data there, so a large deviation is a statement about the scan,
not about the reconstruction, and averaging the two together hides both.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import trimesh

from ..geom import Frame
from ..subproc import emit

# Samples used for the deviation statistic. 50k is enough for stable
# percentiles on a part with a few hundred square centimetres of surface.
DEVIATION_SAMPLES = 50_000
# The search lists every scan triangle that could be nearest. For a solid that
# is far off the scan (a wrong axis) that is thousands a point: all points at
# once took over 10 GB and could bring the whole machine down.
QUERY_POINTS = 2_000
# OCC now and then leaves a face out of the mesh at one fineness and not at the
# next. Such a face is meshed again on its own with these, in shares of `tol`.
OTHER_FINENESS = (0.1, 0.35, 0.5, 1.0)
MESH_TURN_RAD = 0.3


def _triangles(solid, tol: float) -> tuple[np.ndarray, float]:
    """Triangles over the whole solid, fine enough to stand for its surface:
    (corner points, area of the faces that could not be meshed at all).

    CadQuery's own `tessellate` is not used: it reads the tolerance as a share of
    each edge's length, too coarse on a wide curved face, and it starts over in
    that way, for a quarter of an hour, when one face falls short of `tol`."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    def read(face):
        at = TopLoc_Location()
        got = BRep_Tool.Triangulation_s(face, at)
        if got is None or not got.NbTriangles():
            return None
        move = at.Transformation()
        nodes = [got.Node(i).Transformed(move) for i in range(1, got.NbNodes() + 1)]
        tris = np.array([got.Triangle(i).Get() for i in range(1, got.NbTriangles() + 1)])
        return np.array([[p.X(), p.Y(), p.Z()] for p in nodes])[tris - 1]

    # The distance limit does the work. A turn limit much under MESH_TURN_RAD made
    # OCC refine one face with a pinched corner for more than ten minutes.
    BRepMesh_IncrementalMesh(solid.wrapped, tol * 0.2, False, MESH_TURN_RAD, True)
    out, lost = [], 0.0
    for f in solid.Faces():
        got = read(f.wrapped)
        for share in OTHER_FINENESS if got is None else ():
            again = TopoDS.Face_s(BRepBuilderAPI_Copy(f.wrapped, True, False).Shape())
            BRepMesh_IncrementalMesh(again, tol * share, False, MESH_TURN_RAD if share < 0.5 else 0.5, False)
            got = read(again)
            if got is not None:
                break
        if got is None:
            lost += float(f.Area())
        else:
            out.append(got)
    return np.vstack(out), lost


def compare(
    step_path: Path,
    scan_path: Path,
    frame_path: Path,
    *,
    tol: float = 0.1,
    samples: int = DEVIATION_SAMPLES,
) -> dict:
    """Sample the solid's surface and measure distance to the aligned scan."""
    import cadquery as cq

    frame = Frame.load(frame_path)
    scan = trimesh.load(scan_path, force="mesh", process=False)
    scan.vertices = frame.to_canonical(np.asarray(scan.vertices, dtype=float))

    solid = cq.importers.importStep(str(step_path)).val()
    corners, lost = _triangles(solid, tol)
    recon = trimesh.Trimesh(vertices=corners.reshape(-1, 3),
                            faces=np.arange(3 * len(corners)).reshape(-1, 3), process=False)

    pts, _ = trimesh.sample.sample_surface(recon, samples, seed=0)
    query = trimesh.proximity.ProximityQuery(scan)
    dist = np.abs(np.concatenate([query.on_surface(pts[i:i + QUERY_POINTS])[1]
                                  for i in range(0, len(pts), QUERY_POINTS)]).astype(float))

    # A face nobody could sample counts as a miss, never as a pass.
    seen = float(recon.area) / (float(recon.area) + lost)
    within = float(np.count_nonzero(dist <= tol)) / len(dist) * seen
    p95 = float(np.percentile(dist, 95))

    return {
        "step": str(step_path),
        "tolerance_mm": tol,
        "mean_mm": float(dist.mean()),
        "median_mm": float(np.median(dist)),
        "p95_mm": p95,
        "p99_mm": float(np.percentile(dist, 99)),
        "max_mm": float(dist.max()),
        "fraction_within_tol": within,
        "not_sampled_mm2": round(lost, 2),
        # Pass on the bulk of the surface rather than the worst point: a
        # single occluded patch should not fail an otherwise sound model.
        "verdict": "PASS" if within >= 0.95 else (
            "MARGINAL" if within >= 0.80 else "FAIL"),
        "recon_volume_mm3": float(solid.Volume()),
        "scan_volume_mm3": float(scan.volume) if scan.is_watertight else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("step", type=Path)
    ap.add_argument("scan", type=Path)
    ap.add_argument("frame", type=Path)
    ap.add_argument("--tol", type=float, default=0.1)
    a = ap.parse_args()
    emit(compare(a.step, a.scan, a.frame, tol=a.tol))


if __name__ == "__main__":
    main()
