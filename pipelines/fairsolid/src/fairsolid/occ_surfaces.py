"""Stage-30 area records -> OCC faces, grown a margin past their own points.

Stage 60 lets fitted surfaces cut each other into closed cells. For two
neighbours to actually cross, each surface has to reach a little past the scan
points it was fitted to (Point2CAD grows its surfaces the same way). Too little
and a corner never closes; too much and a surface slices through parts of the
model it has nothing to do with. The margin is the caller's choice.

Only exact analytic surfaces are built here: planes and cylinders (holes,
bosses, partial rounds). Fillets go on last, on the finished solid, so they
are refused here; level blends and freeform patches wait for real B-spline
patches. Every refusal is an UnsupportedArea with the reason, never a guessed
surface. All geometry is in the stage-20 canonical frame, true millimetres.
"""
from __future__ import annotations

import math

import numpy as np

# Largest coordinate or size accepted from a fit record, mm. Anything bigger is
# a broken record (a unit slip, a diverged fit), not a part.
MAX_SIZE_MM = 1.0e5

# A round whose points plus margin cover at least this much of the circle is
# built as the full cylinder band: a seam-less band intersects more cleanly.
FULL_TURN_SHARE = 0.85

BUILT_KINDS = {"plane", "hole", "boss"}


class UnsupportedArea(ValueError):
    """The area cannot (or must not yet) become a surface; the message says why."""


def _finite_vec(rec: dict, key: str, area_id) -> np.ndarray:
    try:
        v = np.asarray(rec[key], dtype=float).reshape(3)
    except (KeyError, TypeError, ValueError) as exc:
        raise UnsupportedArea(f"area {area_id}: missing or malformed {key}") from exc
    if not np.all(np.isfinite(v)) or np.abs(v).max() > MAX_SIZE_MM:
        raise UnsupportedArea(f"area {area_id}: {key} is not a finite, sane value")
    return v


def _unit(v: np.ndarray, what: str, area_id) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        raise UnsupportedArea(f"area {area_id}: {what} has zero length")
    return v / n


def _basis(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    helper = np.eye(3)[int(np.argmin(np.abs(a)))]
    u = np.cross(a, helper)
    u /= np.linalg.norm(u)
    return u, np.cross(a, u)


def _check_points(pts, area_id) -> np.ndarray:
    p = np.asarray(pts, dtype=float)
    if p.ndim != 2 or p.shape[1] != 3 or len(p) == 0:
        raise UnsupportedArea(f"area {area_id}: no support points")
    if not np.all(np.isfinite(p)):
        raise UnsupportedArea(f"area {area_id}: support points are not finite")
    return p


def _plane_face(rec: dict, pts: np.ndarray, margin: float, area_id):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt

    n = _unit(_finite_vec(rec, "normal", area_id), "normal", area_id)
    try:
        d = float(rec["offset_mm"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UnsupportedArea(f"area {area_id}: missing offset_mm") from exc
    if not math.isfinite(d) or abs(d) > MAX_SIZE_MM:
        raise UnsupportedArea(f"area {area_id}: offset_mm is not a finite, sane value")
    u, v = _basis(n)
    origin = n * d
    rel = pts - origin
    s, t = rel @ u, rel @ v
    ax = gp_Ax3(gp_Pnt(*origin), gp_Dir(*n), gp_Dir(*u))
    mk = BRepBuilderAPI_MakeFace(gp_Pln(ax), float(s.min() - margin), float(s.max() + margin),
                                 float(t.min() - margin), float(t.max() + margin))
    if not mk.IsDone():
        raise UnsupportedArea(f"area {area_id}: OCC could not make the plane face")
    return mk.Face()


def _arc_range(theta: np.ndarray, pad: float) -> tuple[float, float] | None:
    """(start, end) angle covering the points plus pad, or None for a full turn."""
    th = np.sort(np.mod(theta, 2 * math.pi))
    gaps = np.diff(np.r_[th, th[0] + 2 * math.pi])
    k = int(np.argmax(gaps))
    covered = 2 * math.pi - float(gaps[k]) + 2 * pad
    if covered >= FULL_TURN_SHARE * 2 * math.pi:
        return None
    start = float(th[(k + 1) % len(th)]) - pad
    return start, start + covered


def _cylinder_face(rec: dict, pts: np.ndarray, margin: float, area_id):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.gp import gp_Ax3, gp_Cylinder, gp_Dir, gp_Pnt

    a = _unit(_finite_vec(rec, "axis", area_id), "axis", area_id)
    p = _finite_vec(rec, "point_mm", area_id)
    try:
        r = float(rec["diameter_mm"]) / 2.0
    except (KeyError, TypeError, ValueError) as exc:
        raise UnsupportedArea(f"area {area_id}: missing diameter_mm") from exc
    if not math.isfinite(r) or r <= 0 or 2 * r > MAX_SIZE_MM:
        raise UnsupportedArea(f"area {area_id}: diameter_mm is not a positive, sane value")
    u, v = _basis(a)
    rel = pts - p
    along = rel @ a
    theta = np.arctan2(rel @ v, rel @ u)
    arc = _arc_range(theta, margin / r)
    a0, a1 = (0.0, 2 * math.pi) if arc is None else arc
    ax = gp_Ax3(gp_Pnt(*p), gp_Dir(*a), gp_Dir(*u))
    mk = BRepBuilderAPI_MakeFace(gp_Cylinder(ax, r), a0, a1,
                                 float(along.min() - margin), float(along.max() + margin))
    if not mk.IsDone():
        raise UnsupportedArea(f"area {area_id}: OCC could not make the cylinder face")
    return mk.Face()


def face_for_area(area: dict, pts, *, margin: float):
    """OCC face for one stage-30 area, grown `margin` mm past its support points."""
    area_id = area.get("id")
    kind = area.get("kind")
    if kind not in BUILT_KINDS:
        raise UnsupportedArea(f"area {area_id}: kind {kind!r} is not built as a cell surface")
    if not (isinstance(margin, (int, float)) and math.isfinite(margin) and 0 < margin < MAX_SIZE_MM):
        raise UnsupportedArea(f"area {area_id}: margin must be a positive size in mm")
    rec = area.get("final")
    if not isinstance(rec, dict):
        raise UnsupportedArea(f"area {area_id}: no final fit record")
    pts = _check_points(pts, area_id)
    if kind == "plane":
        return _plane_face(rec, pts, float(margin), area_id)
    return _cylinder_face(rec, pts, float(margin), area_id)
