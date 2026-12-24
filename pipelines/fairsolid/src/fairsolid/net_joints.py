"""Which borders are smooth, and the shared slope both sides must take there.

A border is smooth when the two surfaces, each fitted on its own, already lean
the same way there (within SMOOTH_MAX_DEG). Both patches are then filled square
to one shared normal, so they meet with no crease. Next to a fitted flat or
round that normal is the fitted surface's own. A sharper border is a real edge
of the part: the patches touch along it and keep their corner.
"""
from __future__ import annotations

import math

import numpy as np

from .label_net import Net
from .net_edges import Edge, EdgeNet, flat_coords, from_flat, smooth_curve
from .region_plan import Trial
from .scan_local import EDGE_NEIGHBOURS, ScanSurface

SMOOTH_MAX_DEG = 12.0
MAYBE_MAX_DEG = 20.0
SMOOTH_RMS_TOL = 0.5
# Corners where the patches cannot all share one slope: the joint is let go
# over this length, mm (or a fifth of a short edge).
CORNER_EASE_MM = 1.5
CORNER_BLEND_MM = 4.0
TURN_MM = 2.5
FIT_KNOT_MM = 1.5
# A fitted curve leaves its end within 30 degrees of the points it follows.
END_COS = 0.87
REFINED_KNOT_MM = 2.0
SHORT_EDGE_MM = 2.0
CALM_MM = 2.0
# How far a real edge may stand off the scan, in tolerances.
EDGE_ROOM_TOL = 2.0
TANGENT_MM = 1.8
# How little the averaged slope counts against the curves' own directions.
SLOPE_PRIOR = 0.03


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _arc_mm(P):
    return np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]


def outward_sign(net: Net, rid: int) -> float:
    """+1 when the fitted surface's own normal points out of the part."""
    k = np.flatnonzero(net.lab == rid)
    s = net.surf[rid]
    d = np.einsum("ij,ij->i", s.normals(np.asarray(net.mesh.triangles_center)[k]),
                  np.asarray(net.mesh.face_normals)[k])
    return 1.0 if float(d @ np.asarray(net.mesh.area_faces)[k]) >= 0 else -1.0


def side_normals(net: Net, rid: int, P, trials: dict[int, Trial], signs) -> np.ndarray | None:
    s = net.surf[rid]
    if s is not None:
        return signs[rid] * s.normals(P)
    t = trials.get(rid)
    if t is None:
        return None
    surf = t.filled.surface
    uv = t.flat.locate(P)
    lo, hi = np.array([surf.tu[0], surf.tv[0]]), np.array([surf.tu[-1], surf.tv[-1]])
    return surf.normals(np.clip(uv, lo, hi))


def side_gap(net: Net, rid: int, P, trials, signs):
    """(signed height of P over the side's own surface, outward normals), or None."""
    s = net.surf[rid]
    if s is not None:
        return signs[rid] * s.signed(P), signs[rid] * s.normals(P)
    t = trials.get(rid)
    if t is None:
        return None
    surf = t.filled.surface
    lo, hi = np.array([surf.tu[0], surf.tv[0]]), np.array([surf.tu[-1], surf.tv[-1]])
    uv = np.clip(t.flat.locate(P), lo, hi)
    uv = surf.footpoints(P, uv, 2)
    at, a, b = surf.frame(uv)
    n = _unit(np.cross(a, b))
    return np.einsum("ij,ij->i", P - at, n), n


def _onto(P, sides, reach: float) -> np.ndarray:
    """Move points onto the given surfaces, first come first served.

    `sides` are functions P -> (height over the surface, normals). Surfaces that
    cross are all met; one that runs smoothly into an earlier one is left out."""
    P0 = np.asarray(P, float)
    P = P0.copy()
    cross = math.sin(math.radians(SMOOTH_MAX_DEG))
    for _ in range(4):
        got = [f(P) for f in sides]
        step = np.zeros_like(P)
        for i in range(len(P)):
            rows, rhs = [], []
            for h, n in got:
                if len(rows) == 3 or any(np.linalg.norm(np.cross(r, n[i])) < cross for r in rows):
                    continue
                rows.append(n[i])
                rhs.append(-float(h[i]))
            if rows:
                step[i] = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=0.2)[0]
        off = P + step - P0
        size = np.linalg.norm(off, axis=1)
        P = P0 + off * np.minimum(1.0, reach / np.maximum(size, 1e-12))[:, None]
    return P


def _scan_side(scan: ScanSurface, regions):
    def f(P):
        q, n, _ = scan.at(P, regions)
        return np.einsum("ij,ij->i", P - q, n), n
    return f


def _near_scan(P, scan: ScanSurface, regions, room: float) -> np.ndarray:
    """P, moved no further than needed to lie within `room` of the scan.

    Two patches carried on to where they cross make a sharper edge than the part
    has: on a casting every edge is rounded, and the crossing hangs in the air."""
    q, _, _ = scan.at(P, regions, EDGE_NEIGHBOURS)
    off = P - q
    d = np.linalg.norm(off, axis=1)
    return q + off * np.minimum(1.0, room / np.maximum(d, 1e-12))[:, None]


def _sides(net: Net, regions, trials, signs) -> list:
    """The regions' own surfaces, fitted ones first."""
    order = sorted(regions, key=lambda r: net.surf[r] is None)
    return [(lambda P, r=r: side_gap(net, r, P, trials, signs)) for r in order
            if net.surf[r] is not None or r in trials]


def refine_corners(net: Net, en: EdgeNet, trials, signs, scan: ScanSurface, reach: float, calm=()) -> None:
    """Put each corner where the surfaces round it really meet, not where the
    scan's rounded-off corner happened to have a vertex.

    Corners next to a `calm` point stay where the scan has them."""
    from .net_edges import _newton
    blends: dict[int, set[int]] = {}
    for e in en.edges:
        if e.smooth and e.kind == "free":
            for c in (e.start, e.end):
                blends.setdefault(c, set()).update((e.left, e.right))
    was = [c.pos.copy() for c in en.corners]
    for i, c in enumerate(en.corners):
        if all(net.surf[r] is not None for r in c.regions):
            continue
        if len(calm) and np.linalg.norm(np.asarray(calm) - c.pos, axis=1).min() < CALM_MM:
            continue
        exact = [r for r in c.regions if net.surf[r] is not None]
        sides = _sides(net, exact, trials, signs)
        # Patches that blend into each other share the scan's own averaged surface;
        # each one's separate fit is least certain just here.
        if i in blends:
            sides.append(_scan_side(scan, blends[i]))
        sides += _sides(net, [r for r in c.regions if net.surf[r] is None and r not in blends.get(i, ())],
                        trials, signs)
        new = _onto(c.pos[None], sides, reach)
        if len(exact) < 2:
            new = _near_scan(new, scan, c.regions, EDGE_ROOM_TOL * net.tol)
        new = new[0]
        if exact:
            surfs = [net.surf[r] for r in exact]
            distinct = [s for k, s in enumerate(surfs) if not any(s.same(o) for o in surfs[:k])]
            new = _newton(new, distinct + c.cuts)
            if new is None:
                continue
        c.pos = new
    # Two corners a hair apart, each moved on its own, can swap places and tie the
    # border in a knot. Such a pair stays where it was.
    for e in en.edges:
        old, now = was[e.end] - was[e.start], en.corners[e.end].pos - en.corners[e.start].pos
        if e.start != e.end and np.linalg.norm(old) < SHORT_EDGE_MM and now @ old < 0.6 * (old @ old):
            for c in (e.start, e.end):
                en.corners[c].pos = was[c].copy()


def refine_curves(net: Net, en: EdgeNet, trials, signs, scan: ScanSurface, reach: float, calm=()) -> None:
    """Pull each drawn or free curve onto what it separates: the scan itself for a
    smooth joint, the crossing of the two sides' surfaces for a real edge.

    Near a `calm` point, where that has already tied a patch in a knot, the curve
    stays with the scan's own border."""
    for e in en.edges:
        if e.kind not in ("drawn", "free"):
            continue
        if e.smooth and e.kind == "drawn":
            continue
        both = (e.left, e.right)
        sides = [_scan_side(scan, both)] if e.smooth else _sides(net, both, trials, signs)
        P = _onto(e.points, sides, reach)
        if not e.smooth:
            P = _near_scan(P, scan, (e.left, e.right), EDGE_ROOM_TOL * net.tol)
        if len(calm):
            d = np.linalg.norm(e.points[:, None] - np.asarray(calm), axis=2).min(1)
            P = P + _ease(np.maximum(d - CALM_MM, 0), np.inf, CALM_MM)[:, None] * (e.points - P)
        s = _arc_mm(e.points)
        for flip in (False, True):
            Q, end = (P[::-1], e.points[-1]) if flip else (P, e.points[0])
            d = s[-1] - s[::-1] if flip else s
            Q = Q + _ease(d, s[-1], CORNER_BLEND_MM)[:, None] * (end - Q[0])
            P = Q[::-1] if flip else Q
        e.points = smooth_curve(P, e.points[0], e.points[-1], len(P) - 1, knot_mm=REFINED_KNOT_MM)


def _end_tangent(P, s):
    """Direction the curve leaves its first point in, its bend taken out.

    The chord to the next point leans by the bend itself on a tight nose."""
    k = max(3, int(np.searchsorted(s, TANGENT_MM)))
    x = s[1:k]
    if len(x) < 2:
        return _unit(P[1] - P[0])
    A = np.column_stack([x, x * x])
    return _unit(np.linalg.lstsq(A, P[1:k] - P[0], rcond=None)[0][0])


def _leaving(e: Edge, corner: int):
    P = e.points if e.start == corner else e.points[::-1]
    return _end_tangent(P, _arc_mm(P))


def _ease(s, length, blend):
    """1 at the start of an edge, falling smoothly to 0 after `blend` mm."""
    x = np.clip(s / max(min(blend, length / 2.0), 1e-9), 0, 1)
    return 1.0 - x ** 3 * (10 - 15 * x + 6 * x * x)


def spline_through(t, Q, length: float, knot_mm: float = FIT_KNOT_MM):
    """Cubic B-spline (knots, coefficients) close to Q(t), exact at both ends.

    Too few knots for a run that starts unevenly give the curve a hook at its end, a
    hair long. Next to another border at a sharp corner the two then cross, and CAD
    can no longer turn the face into triangles. Such a run gets more knots."""
    from scipy.interpolate import make_lsq_spline
    Q = np.asarray(Q, float)
    most = max(1, (len(t) - 1) // 2)
    spans = int(np.clip(round(length / knot_mm), 1, most))
    ends = [d / max(float(np.linalg.norm(d)), 1e-12) for d in (Q[1] - Q[0], Q[-2] - Q[-1])]
    best = None
    while True:
        dense = np.linspace(0, 1, max(len(t), 4 * (spans + 3)))
        D = np.column_stack([np.interp(dense, t, Q[:, k]) for k in range(Q.shape[1])]) if len(dense) > len(t) else Q
        x = dense if len(dense) > len(t) else np.asarray(t, float)
        kn = np.r_[[0.0] * 4, np.linspace(0, 1, spans + 1)[1:-1], [1.0] * 4]
        w = np.ones(len(x))
        w[0] = w[-1] = 1e4
        c = make_lsq_spline(x, D, kn, 3, w=w).c.copy()
        c[0], c[-1] = Q[0], Q[-1]
        straight = min(float(d @ v) / max(float(np.linalg.norm(v)), 1e-12)
                       for d, v in zip(ends, (c[1] - c[0], c[-2] - c[-1])))
        if best is None or straight > best[0]:
            best = straight, kn, c
        if straight > END_COS or spans >= most:
            return best[1:]
        spans = min(2 * spans, most)


def classify(net: Net, en: EdgeNet, trials, signs, scan: ScanSurface) -> None:
    """Mark each border smooth or a real edge, and give a smooth one its normals.

    The two surfaces' own slopes decide; between SMOOTH_MAX_DEG and MAYBE_MAX_DEG
    the scan does: a border one small averaged patch runs across cleanly is no edge."""
    for e in en.edges:
        nl = side_normals(net, e.left, e.points, trials, signs)
        nr = side_normals(net, e.right, e.points, trials, signs)
        if nl is None or nr is None:
            e.smooth, e.normals, e.angle_deg = False, None, float("nan")
            continue
        ang = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", nl, nr), -1, 1)))
        e.angle_deg = float(np.median(ang))
        e.smooth = e.kind in ("drawn", "free") and e.angle_deg <= MAYBE_MAX_DEG
        if not e.smooth:
            continue
        exact = nl if net.surf[e.left] is not None else nr if net.surf[e.right] is not None else None
        _, n, rms = scan.at(e.points, (e.left, e.right))
        if e.angle_deg > SMOOTH_MAX_DEG:
            lean = 0.0 if exact is None else float(np.median(np.degrees(np.arccos(
                np.clip(np.einsum("ij,ij->i", n, exact), -1, 1)))))
            e.smooth = float(np.median(rms)) <= SMOOTH_RMS_TOL * net.tol and lean <= SMOOTH_MAX_DEG / 2
        e.normals = None if not e.smooth else exact if exact is not None else n


def crease_points(net: Net, en: EdgeNet, rid: int) -> np.ndarray:
    pts = [en.edges[i].points for i in en.border_of(rid) if not en.edges[i].smooth]
    return np.vstack(pts) if pts else np.zeros((0, 3))


def set_joints(net: Net, en: EdgeNet, trials: dict[int, Trial], signs: dict[int, float],
               scan: ScanSurface, loose=()) -> None:
    """Mark smooth borders, straighten free curves into their corners' common
    slope, and give each smooth border its shared normals. No curve is turned at
    the corners in `loose`: there that ties a knot."""
    around: dict[int, list[int]] = {}
    for i, e in enumerate(en.edges):
        around.setdefault(e.start, []).append(i)
        around.setdefault(e.end, []).append(i)
    classify(net, en, trials, signs, scan)
    slope: dict[int, np.ndarray | None] = {}
    on_sheet: dict[int, list[int]] = {}
    for c, es in around.items():
        smooth = [en.edges[i] for i in es if en.edges[i].smooth]
        if not smooth or c in loose:
            slope[c] = None
            continue
        ns = np.array([(e.normals[0] if e.start == c else e.normals[-1]) for e in smooth])
        fixed = np.array([e.kind == "drawn" for e in smooth])
        pick = ns[fixed] if fixed.any() else ns
        mean = _unit(pick.sum(0))
        spread = np.degrees(np.arccos(np.clip(ns @ mean, -1, 1))).max()
        lim = 1.0 if fixed.sum() > 1 else SMOOTH_MAX_DEG
        fixed_ok = not fixed.any() or np.degrees(np.arccos(np.clip(ns[fixed] @ mean, -1, 1))).max() < lim
        slope[c] = mean if spread < SMOOTH_MAX_DEG and fixed_ok else None
        sheet = {r for e in smooth for r in (e.left, e.right)}
        on_sheet[c] = [i for i in es if en.edges[i].kind in ("drawn", "free")
                       and sheet & {en.edges[i].left, en.edges[i].right}]
        if slope[c] is not None and not fixed.any():
            # The curves already lie on the scan, so the shared slope is the one
            # square to all of them; the averaged slope only settles what is left.
            T = np.array([_leaving(en.edges[i], c) for i in on_sheet[c]])
            free = _unit(np.linalg.solve(T.T @ T + SLOPE_PRIOR * np.eye(3), SLOPE_PRIOR * mean))
            if float(free @ mean) > math.cos(math.radians(SMOOTH_MAX_DEG)):
                slope[c] = free

    for i, e in enumerate(en.edges):
        if e.kind not in ("drawn", "free"):
            continue
        base = net.surf[e.left] or net.surf[e.right]
        for flip in (False, True):
            n0 = slope.get(e.end if flip else e.start)
            if n0 is None or i not in on_sheet[e.end if flip else e.start]:
                continue
            P = e.points[::-1] if flip else e.points
            s = _arc_mm(P)
            f = _ease(s, s[-1], TURN_MM)[:, None]
            # Turn the curve's end into the slope the patches share at this corner,
            # without leaving the fitted surface it is drawn on.
            way = n0
            if base is not None:
                m = base.normals(P[:1])[0]
                way = n0 - float(n0 @ m) * m
            room = float(way @ n0)
            tang = _end_tangent(P, s)
            if room > 0.05:
                P = P - f * s[:, None] * (float(tang @ n0) / room) * way
            e.points = P[::-1] if flip else P
            if e.smooth and e.kind == "free":
                N = e.normals[::-1] if flip else e.normals
                # Shift, not replace: how the slope turns along the edge must stay
                # what the surfaces do, or the edges disagree about the twist.
                N = _unit(N + f * (n0 - N[0]))
                e.normals = N[::-1] if flip else N

    for e in en.edges:
        if e.kind not in ("drawn", "free"):
            continue
        s = _arc_mm(e.points)
        t = s / s[-1]
        if e.kind == "drawn":
            base = net.surf[e.left] or net.surf[e.right]
            kn, c = spline_through(t, flat_coords(base, e.points), s[-1])
            e.flat_spline = (kn, c)
            if base.kind == "plane":
                e.spline = (kn, from_flat(base, c))
            else:
                x = np.linspace(0, 1, max(4 * len(t), 64))
                e.spline = spline_through(x, from_flat(base, _eval(kn, c, x)), s[-1], 0.5)
        else:
            e.spline = spline_through(t, e.points, s[-1])
        e.params = np.linspace(0, 1, len(t))
        old = t
        e.points = _eval(*e.spline, e.params)
        if e.smooth:
            if e.kind == "drawn":
                base_r = e.left if net.surf[e.left] is not None else e.right
                e.normals = signs[base_r] * net.surf[base_r].normals(e.points)
            else:
                N = np.column_stack([np.interp(e.params, old, e.normals[:, k]) for k in range(3)])
                T = _unit(_eval(*e.spline, e.params, 1))
                e.normals = _unit(N - np.einsum("ij,ij->i", N, T)[:, None] * T)
            L = _arc_mm(e.points)
            ease = min(CORNER_EASE_MM, 0.2 * L[-1])
            if slope[e.start] is None:
                e.normals[L < ease] = np.nan
            if slope[e.end] is None:
                e.normals[L[-1] - L < ease] = np.nan


def _eval(kn, c, x, der: int = 0):
    from scipy.interpolate import BSpline
    b = BSpline(kn, c, 3)
    return (b.derivative(der) if der else b)(x)


def gap_and_angle(a_pts, b_pts, a_n, b_n) -> tuple[np.ndarray, np.ndarray]:
    """Distance and crease (degrees) between the two sides, point by point."""
    c = np.clip(np.einsum("ij,ij->i", a_n, b_n), -1, 1)
    return np.linalg.norm(np.asarray(a_pts) - np.asarray(b_pts), axis=1), np.degrees(np.arccos(c))
