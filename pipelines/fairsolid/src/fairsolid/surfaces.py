"""Smooth surfaces as real CAD geometry: B-spline building, outlines, trimming.

Shared by stage 30 (freeform patches on parts) and stage 40 (reference
scans), so both modes make surfaces the same way. Everything written here is
an exact OpenCascade B-spline surface trimmed by a smooth outline. Nothing
here ever falls back to triangles: a patch that cannot be trimmed is listed
as failed and left out.
"""
from __future__ import annotations

from math import comb
from pathlib import Path

import numpy as np

PRISM_MARGIN_MM = 10.0
PATCH_MARGIN_FRAC = 0.05
PATCH_MARGIN_MIN_MM = 5.0
OUTLINE_CELL_FACTOR = 2.0
OUTLINE_MIN_CELL_MM = 0.2
OUTLINE_SMOOTH_SIGMA = 2.0
MIN_OUTLINE_POINTS = 6


# == outlines (shapely, no OpenCascade) ========================================

def raw_outline(uv: np.ndarray, cell: float):
    """Union of occupied grid cells, closed over one-cell gaps (stair-stepped)."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    ij = np.unique(np.floor(uv / cell).astype(int), axis=0)
    occ = unary_union([box(i * cell, j * cell, (i + 1) * cell, (j + 1) * cell) for i, j in ij])
    occ = occ.buffer(cell).buffer(-cell)
    return occ if occ.geom_type == "Polygon" else max(occ.geoms, key=lambda p: p.area)


def tidy_outline(poly, cell: float, *, spacing: float | None = None,
                 sigma: float = OUTLINE_SMOOTH_SIGMA, margin: float = 0.0):
    """Even, smooth boundary: resample every `spacing` mm along the outline and
    smooth the samples along the loop (Gaussian, `sigma` samples). Small notches
    and the grid's stair steps go; the overall shape and size stay. `margin`
    then grows the outline (round corners) so neighbouring surfaces meet
    instead of leaving a gap where the scan bends from one patch to the next."""
    from scipy.ndimage import gaussian_filter1d
    from shapely.geometry import Polygon
    spacing = spacing or 1.5 * cell
    ring = poly.exterior
    n = max(12, int(ring.length / spacing))
    pts = np.array([ring.interpolate(t, normalized=True).coords[0]
                    for t in np.linspace(0, 1, n, endpoint=False)])
    sm = np.column_stack([gaussian_filter1d(pts[:, k], sigma, mode="wrap") for k in (0, 1)])
    out = Polygon(sm).buffer(0)
    if margin:
        out = out.buffer(margin, quad_segs=8)
    if out.geom_type != "Polygon":
        out = max(out.geoms, key=lambda p: p.area)
    return out


def _point_spacing(uv: np.ndarray) -> float:
    from scipy.spatial import cKDTree
    d, _ = cKDTree(uv).query(uv, k=2)
    return float(np.median(d[:, 1]))


def patch_outline(points, frame):
    """The patch's outline in its own (u, v) plane, smoothed and kept inside
    the fitted patch's box. None when the points do not span an area."""
    from shapely.geometry import box
    P = np.asarray(points, float)
    if P.ndim != 2 or len(P) < MIN_OUTLINE_POINTS or not np.isfinite(P).all():
        return None
    X = P - frame["origin"]
    uv = np.column_stack([X @ frame["u"], X @ frame["v"]])
    if float(np.ptp(uv[:, 0])) <= 0 or float(np.ptp(uv[:, 1])) <= 0:
        return None
    cell = max(OUTLINE_MIN_CELL_MM, OUTLINE_CELL_FACTOR * _point_spacing(uv))
    poly = tidy_outline(raw_outline(uv, cell), cell)
    limit = box(frame["x0"], frame["y0"], frame["x0"] + frame["xs"], frame["y0"] + frame["ys"])
    limit = limit.buffer(PATCH_MARGIN_FRAC / 2 * min(frame["xs"], frame["ys"]), join_style="mitre")
    poly = poly.intersection(limit)
    if poly.is_empty or poly.area <= 0:
        return None
    if poly.geom_type != "Polygon":
        poly = max(poly.geoms, key=lambda p: p.area)
    return poly


# == B-spline surfaces (OpenCascade) ===========================================

def _knot_arrays(t):
    from OCP.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
    uq, mult = np.unique(np.round(np.asarray(t, float), 9), return_counts=True)
    K, M = TColStd_Array1OfReal(1, len(uq)), TColStd_Array1OfInteger(1, len(uq))
    for i, (x, m) in enumerate(zip(uq, mult)):
        K.SetValue(i + 1, float(x))
        M.SetValue(i + 1, int(m))
    return K, M


def _surface_from_poles(poles_xyz: np.ndarray, knots_u, knots_v, deg_u: int, deg_v: int):
    from OCP.Geom import Geom_BSplineSurface
    from OCP.gp import gp_Pnt
    from OCP.TColgp import TColgp_Array2OfPnt
    nu, nv = poles_xyz.shape[:2]
    poles = TColgp_Array2OfPnt(1, nu, 1, nv)
    for i in range(nu):
        for j in range(nv):
            poles.SetValue(i + 1, j + 1, gp_Pnt(*map(float, poles_xyz[i, j])))
    (KU, MU), (KV, MV) = _knot_arrays(knots_u), _knot_arrays(knots_v)
    return Geom_BSplineSurface(poles, KU, KV, MU, MV, deg_u, deg_v)


def bernstein_design(t: np.ndarray, deg: int) -> np.ndarray:
    """Bernstein basis of degree `deg` at parameters t in [0, 1], one column each."""
    t = np.asarray(t, float)
    return np.column_stack([comb(deg, i) * t ** i * (1.0 - t) ** (deg - i)
                            for i in range(deg + 1)])


def _expanded_box(frame: dict, margin_frac: float):
    mx = max(margin_frac * frame["xs"], PATCH_MARGIN_MIN_MM)
    my = max(margin_frac * frame["ys"], PATCH_MARGIN_MIN_MM)
    return frame["x0"] - mx, frame["xs"] + 2 * mx, frame["y0"] - my, frame["ys"] + 2 * my


def _patch_heights(frame: dict, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    deg = int(frame["degree"])
    Bx = bernstein_design((x - frame["x0"]) / frame["xs"], deg)
    By = bernstein_design((y - frame["y0"]) / frame["ys"], deg)
    h = np.asarray(frame["coef"], float).reshape(deg + 1, deg + 1)
    return np.einsum("ki,ij,kj->k", Bx, h, By)


def patch_surface(frame: dict, margin_frac: float = PATCH_MARGIN_FRAC):
    """A stage-30 patch as an exact Bezier B-spline surface in 3-D.

    The patch is a height over its plane, written in the Bernstein basis. The
    same polynomial is re-expressed over a box larger on every side by
    `margin_frac` of its size, at least PATCH_MARGIN_MIN_MM, so a trim along
    the patch's own edge cuts inside the face and a neighbour can cut the
    untrimmed surface.
    x and y are linear in (u, v), so their control points sit evenly across
    the box."""
    deg = int(frame["degree"])
    x0, xs, y0, ys = _expanded_box(frame, margin_frac)
    s = np.linspace(0.0, 1.0, deg + 1)
    gx, gy = np.meshgrid(x0 + xs * s, y0 + ys * s, indexing="ij")
    A = np.einsum("ki,kj->kij", bernstein_design(s[:, None].repeat(deg + 1, 1).ravel(), deg),
                  bernstein_design(np.tile(s, deg + 1), deg)).reshape(-1, (deg + 1) ** 2)
    h = np.linalg.solve(A, _patch_heights(frame, gx.ravel(), gy.ravel())).reshape(deg + 1, deg + 1)
    poles = (frame["origin"] + gx[..., None] * frame["u"] + gy[..., None] * frame["v"]
             + h[..., None] * frame["n"])
    knots = [0.0] * (deg + 1) + [1.0] * (deg + 1)
    return _surface_from_poles(poles, knots, knots, deg, deg)


def scipy_spline_surface(spl, c, e1, e2, n):
    """A scipy RectBivariateSpline height field as an exact B-spline surface in
    3-D. x and y are linear in (u, v), so their control points are the Greville
    abscissae."""
    tx, ty = spl.tck[0], spl.tck[1]
    C = spl.get_coeffs().reshape(len(tx) - 4, len(ty) - 4)
    gx = [tx[i + 1:i + 4].mean() for i in range(len(tx) - 4)]
    gy = [ty[j + 1:j + 4].mean() for j in range(len(ty) - 4)]
    poles = np.empty((len(gx), len(gy), 3))
    for i, a in enumerate(gx):
        for j, b in enumerate(gy):
            poles[i, j] = c + a * e1 + b * e2 + C[i, j] * n
    return _surface_from_poles(poles, tx, ty, 3, 3)


def trimmed_faces(surf, outline, c, e1, e2, n, depth: float) -> tuple[list, str]:
    """Trim the surface to `outline` (in the patch plane) by intersecting it with
    a prism. A periodic spline prism gives smooth edges; a polyline is the
    fallback. Returns ([], "failed") when neither works."""
    import cadquery as cq
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    face = cq.Face(BRepBuilderAPI_MakeFace(surf, 1e-6).Face())
    pl = cq.Plane(origin=tuple(c - n * depth / 2), xDir=tuple(e1), normal=tuple(n))
    pts = [tuple(map(float, p)) for p in list(outline.exterior.coords)[:-1]]
    for how in ("spline", "polyline"):
        try:
            wp = cq.Workplane(pl)
            wp = wp.spline(pts, periodic=True).close() if how == "spline" else wp.polyline(pts).close()
            prism = wp.extrude(depth).val()
            fs = face.intersect(prism).Faces()
            if fs:
                return fs, how
        except Exception:
            continue
    return [], "failed"


def trim_patch(frame: dict, outline):
    """A stage-30 patch trimmed to its outline: (face, how). (None, "failed")
    when the trim does not give a face."""
    if outline is None:
        return None, "failed"
    surf = patch_surface(frame)
    heights = np.abs(np.asarray(frame["coef"], float))
    depth = 4.0 * float(heights.max()) + 2.0 * PRISM_MARGIN_MM
    depth += 2.0 * max(PATCH_MARGIN_FRAC * max(frame["xs"], frame["ys"]), PATCH_MARGIN_MIN_MM)
    fs, how = trimmed_faces(surf, outline, frame["origin"], frame["u"], frame["v"],
                            frame["n"], depth)
    if not fs:
        return None, "failed"
    return max(fs, key=lambda f: f.Area()), how


def export_patches_step(patches: list[dict], out_path: Path) -> dict:
    """Write every patch that trims cleanly to one STEP of smooth faces.

    Each patch is {"id", "frame", "points"}. Returns the ids written (with
    trim kind and area), the ids that failed (with the reason), and the STEP
    path, or None when nothing was written."""
    written, failed, faces = [], [], []
    for p in patches:
        outline = patch_outline(p["points"], p["frame"])
        if outline is None:
            failed.append({"id": p["id"], "reason": "no outline"})
            continue
        face, how = trim_patch(p["frame"], outline)
        if face is None or not face.isValid():
            failed.append({"id": p["id"], "reason": "trim failed"})
            continue
        faces.append(face)
        written.append({"id": p["id"], "trim": how, "area_mm2": round(float(face.Area()), 2)})
    if not faces:
        return {"written": written, "failed": failed, "step": None}
    import cadquery as cq
    out_path = Path(out_path)
    cq.exporters.export(cq.Compound.makeCompound(faces), str(out_path))
    return {"written": written, "failed": failed, "step": str(out_path)}
