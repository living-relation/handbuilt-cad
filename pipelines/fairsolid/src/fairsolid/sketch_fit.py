"""Sketch fitter: redraw a closed slice outline as the fewest true lines and arcs.

Plan "Auto-sketch and starter script", step 2. A slice through the cleaned scan gives a dense,
noisy ring of points. CAD wants a sketch: a few lines and arcs joined end to end. This module
finds that sketch and nothing else - it knows nothing about meshes, axes or features.

Method:

  1. A ring that fits one circle within tolerance is a circle. When a measured hole from
     stage 30 is that circle (centre and radius both within tolerance), its exact numbers win.
  2. Otherwise the ring is opened at its sharpest corner and walked greedily: each piece is
     the longest run of points that a line or an arc holds within tolerance.
  3. Neighbours that one line or one circle still holds are merged, across the seam too.
  4. Snaps, each kept only if every point stays within tolerance: lines nearly square to
     the sketch axes become exactly square; arcs with nearly equal radii share one radius.
  5. Pieces are joined at their true intersections, and arcs are rebuilt through those
     joins, so the sketch closes exactly. Joins where the direction carries on are marked
     tangent.

Tolerance is the caller's: stage 30's tolerance for the part, never a constant here.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from shapely.geometry import Polygon

MIN_POINTS = 8
MAX_POINTS = 200_000
AXIS_SNAP_DEG = 2.0
TANGENT_DEG = 3.0
NEAR_TANGENT_DEG = 12.0
MAX_ARC_RADIUS_FACTOR = 50.0
MIN_ARC_SWEEP_DEG = 5.0
CORNER_WINDOW = 5
SHARPEN_MIN_TURN_DEG = 20.0


class OutlineError(ValueError):
    """The outline or its settings can't be fitted; nothing is returned."""


@dataclass
class Segment:
    kind: str
    start: tuple[float, float]
    end: tuple[float, float]
    mid: tuple[float, float] | None = None
    center: tuple[float, float] | None = None
    radius: float | None = None

    def to_dict(self) -> dict:
        d = {"kind": self.kind, "start": list(self.start), "end": list(self.end)}
        if self.kind == "arc":
            d.update(mid=list(self.mid), center=list(self.center), radius=self.radius)
        return d


@dataclass
class Outline:
    segments: list[Segment] = field(default_factory=list)
    tangent: list[bool] = field(default_factory=list)
    circle: tuple[float, float, float] | None = None
    circle_source: int | None = None
    max_deviation: float = 0.0
    sharpened: list[dict] = field(default_factory=list)
    fallback: str | None = None

    def to_dict(self) -> dict:
        return {"segments": [s.to_dict() for s in self.segments],
                "tangent": list(self.tangent),
                "circle": None if self.circle is None else list(self.circle),
                "circle_source": self.circle_source,
                "max_deviation_mm": self.max_deviation,
                "sharpened": list(self.sharpened),
                "fallback": self.fallback}


# -- primitive fits -----------------------------------------------------------------

def _line_fit(p: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    c = p.mean(axis=0)
    _, _, vt = np.linalg.svd(p - c, full_matrices=False)
    d = vt[0]
    n = np.array([-d[1], d[0]])
    return c, d, float(np.abs((p - c) @ n).max())


def _circle_fit(p: np.ndarray) -> tuple[np.ndarray, float, float]:
    x, y = p[:, 0], p[:, 1]
    a = np.column_stack([x, y, np.ones(len(x))])
    sol, *_ = np.linalg.lstsq(a, x * x + y * y, rcond=None)
    c = np.array([sol[0] / 2, sol[1] / 2])
    r2 = sol[2] + c @ c
    if not np.isfinite(r2) or r2 <= 0:
        return c, math.inf, math.inf
    for _ in range(3):
        d = np.linalg.norm(p - c, axis=1)
        r = d.mean()
        u = (p - c) / np.maximum(d, 1e-12)[:, None]
        j = np.column_stack([-u, -np.ones(len(p))])
        step, *_ = np.linalg.lstsq(j, -(d - r), rcond=None)
        c = c + step[:2]
    d = np.linalg.norm(p - c, axis=1)
    r = float(d.mean())
    return c, r, float(np.abs(d - r).max())


def _sweep(p: np.ndarray, c: np.ndarray) -> float:
    ang = np.unwrap(np.arctan2(p[:, 1] - c[1], p[:, 0] - c[0]))
    return float(abs(ang[-1] - ang[0]))


def _arc_ok(p: np.ndarray, tol: float, scale: float):
    if len(p) < 4:
        return None
    c, r, dev = _circle_fit(p)
    if dev > tol or r > MAX_ARC_RADIUS_FACTOR * scale:
        return None
    sw = _sweep(p, c)
    if sw < math.radians(MIN_ARC_SWEEP_DEG) or sw >= 2 * math.pi - 1e-6:
        return None
    return c, r


def _line_ok(p: np.ndarray, tol: float) -> bool:
    return len(p) >= 2 and _line_fit(p)[2] <= tol


# -- checks --------------------------------------------------------------------------

def _clean_points(points) -> np.ndarray:
    p = np.asarray(points, dtype=float)
    if p.ndim != 2 or p.shape[1] != 2:
        raise OutlineError("points must be an N x 2 array")
    if len(p) > MAX_POINTS:
        raise OutlineError(f"{len(p)} points, more than the {MAX_POINTS} allowed")
    if not np.isfinite(p).all():
        raise OutlineError("points contain NaN or infinity")
    if len(p) and np.allclose(p[0], p[-1]):
        p = p[:-1]
    keep = np.ones(len(p), bool)
    keep[1:] = np.linalg.norm(np.diff(p, axis=0), axis=1) > 0
    p = p[keep]
    if len(p) < MIN_POINTS:
        raise OutlineError(f"need at least {MIN_POINTS} distinct points, got {len(p)}")
    return p


def _clean_known(known) -> list[tuple[float, float, float]]:
    out = []
    for k in known:
        k = tuple(float(v) for v in k)
        if len(k) != 3 or not all(math.isfinite(v) for v in k) or k[2] <= 0:
            raise OutlineError(f"known circle {k} is not (x, y, radius > 0)")
        out.append(k)
    return out


# -- segmentation --------------------------------------------------------------------

def _sharpest_corner(p: np.ndarray) -> int:
    k = min(CORNER_WINDOW, len(p) // 4)
    a = np.roll(p, k, axis=0) - p
    b = np.roll(p, -k, axis=0) - p
    cos = (a * b).sum(1) / np.maximum(np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1), 1e-12)
    return int(np.argmax(cos))


def _kind(q: np.ndarray, tol: float, scale: float):
    if _line_ok(q, tol):
        return ("line",)
    arc = _arc_ok(q, tol, scale)
    return None if arc is None else ("arc", *arc)


def _greedy_cuts(ring: np.ndarray, tol: float, scale: float) -> list[int]:
    n = len(ring)
    closed = np.vstack([ring, ring[:1]])
    cuts, i = [0], 0
    while i < n:
        lo, hi, step = i + 1, i + 1, 1
        while hi <= n and _kind(closed[i:hi + 1], tol, scale) is not None:
            lo = hi
            step *= 2
            hi = i + step if hi < n else n + 1
        hi = min(hi, n + 1)
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if _kind(closed[i:mid + 1], tol, scale) is not None:
                lo = mid
            else:
                hi = mid
        cuts.append(lo)
        i = lo
    return cuts[:-1]


def _piece(ring: np.ndarray, a: int, b: int) -> np.ndarray:
    n = len(ring)
    if b <= a:
        b += n
    return ring[np.arange(a, b + 1) % n]


def _sse(q: np.ndarray, kind: str) -> float:
    if kind == "line":
        c, d, _ = _line_fit(q)
        nrm = np.array([-d[1], d[0]])
        return float((((q - c) @ nrm) ** 2).sum())
    if len(q) < 4:
        return math.inf
    c, r, _ = _circle_fit(q)
    if not math.isfinite(r):
        return math.inf
    return float(((np.linalg.norm(q - c, axis=1) - r) ** 2).sum())


def _piece_kind(q: np.ndarray, tol: float, scale: float) -> str:
    k = _kind(q, tol, scale)
    if k is not None:
        return k[0]
    return "line" if _sse(q, "line") <= _sse(q, "arc") else "arc"


def _refine(ring: np.ndarray, cuts: list[int], tol: float, scale: float) -> list[int]:
    n, m = len(ring), len(cuts)
    if m < 2:
        return cuts
    cuts = list(cuts)
    for _ in range(4):
        moved = False
        kinds = [_piece_kind(_piece(ring, cuts[k], cuts[(k + 1) % m]), tol, scale) for k in range(m)]
        for k in range(m):
            prev, here, nxt = cuts[k - 1], cuts[k], cuts[(k + 1) % m]
            left = (here - prev) % n
            right = (nxt - here) % n
            span = max(1, min(left, right) // 2)
            best, best_cost = here, math.inf
            for s in range(-span, span + 1):
                c = (here + s) % n
                q1, q2 = _piece(ring, prev, c), _piece(ring, c, nxt)
                if len(q1) < 3 or len(q2) < 3:
                    continue
                cost = _sse(q1, kinds[k - 1]) + _sse(q2, kinds[k])
                if cost < best_cost - 1e-15:
                    best, best_cost = c, cost
            if best != here:
                cuts[k] = best
                moved = True
        if not moved:
            break
    return cuts


def _merge_cuts(ring: np.ndarray, cuts: list[int], tol: float, scale: float) -> list[int]:
    cuts = list(cuts)
    changed = True
    while changed and len(cuts) > 2:
        changed = False
        m = len(cuts)
        for k in range(m):
            if _kind(_piece(ring, cuts[k - 1], cuts[(k + 1) % m]), tol, scale) is not None:
                del cuts[k]
                changed = True
                break
    return cuts


def _segment(ring: np.ndarray, tol: float, scale: float) -> list[np.ndarray]:
    cuts = _greedy_cuts(ring, tol, scale)
    for _ in range(3):
        cuts = _merge_cuts(ring, _refine(ring, cuts, tol, scale), tol, scale)
    m = len(cuts)
    return [_piece(ring, cuts[k], cuts[(k + 1) % m]) for k in range(m)]


# -- geometry for the joined sketch ---------------------------------------------------

@dataclass
class _Prim:
    kind: str
    pts: np.ndarray
    c: np.ndarray
    d: np.ndarray | None = None
    r: float | None = None


def _prims(pieces, tol, scale) -> list[_Prim]:
    out = []
    for q in pieces:
        k = _kind(q, tol, scale)
        if k is None or k[0] == "line":
            c, d, _ = _line_fit(q)
            if (q[-1] - q[0]) @ d < 0:
                d = -d
            out.append(_Prim("line", q, c, d=d))
        else:
            out.append(_Prim("arc", q, np.asarray(k[1]), r=float(k[2])))
    return out


def _line_dev(pr: _Prim) -> float:
    n = np.array([-pr.d[1], pr.d[0]])
    return float(np.abs((pr.pts - pr.c) @ n).max())


def _arc_dev(pts, c, r) -> float:
    return float(np.abs(np.linalg.norm(pts - c, axis=1) - r).max())


def _arc_sse(pts, c, r) -> float:
    return float(((np.linalg.norm(pts - c, axis=1) - r) ** 2).sum())


def _snap_axes(prims: list[_Prim], tol: float) -> None:
    lim = math.sin(math.radians(AXIS_SNAP_DEG))
    for pr in prims:
        if pr.kind != "line":
            continue
        for axis in (np.array([1.0, 0.0]), np.array([0.0, 1.0])):
            if abs(pr.d[0] * axis[1] - pr.d[1] * axis[0]) <= lim:
                d = axis if pr.d @ axis > 0 else -axis
                trial = _Prim("line", pr.pts, pr.pts.mean(axis=0), d=d)
                if _line_dev(trial) <= tol:
                    pr.c, pr.d = trial.c, d
                break


def _snap_equal_radii(prims: list[_Prim], tol: float) -> None:
    arcs = sorted((p for p in prims if p.kind == "arc"), key=lambda p: p.r)
    groups, cur = [], []
    for a in arcs:
        if cur and a.r - cur[0].r > tol:
            groups.append(cur)
            cur = []
        cur.append(a)
    if cur:
        groups.append(cur)
    for g in groups:
        if len(g) < 2:
            continue
        r = float(np.mean([a.r for a in g]))
        refit = []
        for a in g:
            c = _center_for_radius(a.pts, a.c, r)
            if _arc_dev(a.pts, c, r) > tol:
                break
            refit.append(c)
        else:
            for a, c in zip(g, refit):
                a.c, a.r = c, r


def _center_for_radius(p: np.ndarray, c0: np.ndarray, r: float) -> np.ndarray:
    c = c0.copy()
    for _ in range(10):
        d = np.linalg.norm(p - c, axis=1)
        u = (p - c) / np.maximum(d, 1e-12)[:, None]
        step, *_ = np.linalg.lstsq(-u, -(d - r), rcond=None)
        c = c + step
        if np.linalg.norm(step) < 1e-12:
            break
    return c


def _line_line(a: _Prim, b: _Prim, near: np.ndarray):
    m = np.column_stack([a.d, -b.d])
    if abs(np.linalg.det(m)) < 1e-9:
        return None
    t = np.linalg.solve(m, b.c - a.c)
    return a.c + t[0] * a.d


def _line_circle(ln: _Prim, c: np.ndarray, r: float, near: np.ndarray):
    f = ln.c - c
    b = f @ ln.d
    disc = b * b - (f @ f - r * r)
    if disc < 0:
        return None
    s = math.sqrt(disc)
    cands = [ln.c + t * ln.d for t in (-b - s, -b + s)]
    return min(cands, key=lambda q: np.linalg.norm(q - near))


def _circle_circle(a: _Prim, b: _Prim, near: np.ndarray):
    d = np.linalg.norm(b.c - a.c)
    if d < 1e-12 or d > a.r + b.r or d < abs(a.r - b.r):
        return None
    x = (d * d + a.r * a.r - b.r * b.r) / (2 * d)
    h = math.sqrt(max(a.r * a.r - x * x, 0.0))
    e = (b.c - a.c) / d
    base = a.c + x * e
    perp = np.array([-e[1], e[0]])
    return min((base + h * perp, base - h * perp), key=lambda q: np.linalg.norm(q - near))


def _project(pr: _Prim, q: np.ndarray) -> np.ndarray:
    if pr.kind == "line":
        return pr.c + ((q - pr.c) @ pr.d) * pr.d
    v = q - pr.c
    return pr.c + pr.r * v / max(np.linalg.norm(v), 1e-12)


def _joint(a: _Prim, b: _Prim, tol: float) -> np.ndarray:
    near = a.pts[-1]
    if a.kind == "line" and b.kind == "line":
        q = _line_line(a, b, near)
    elif a.kind == "line":
        q = _line_circle(a, b.c, b.r, near)
    elif b.kind == "line":
        q = _line_circle(b, a.c, a.r, near)
    else:
        q = _circle_circle(a, b, near)
    if q is None or np.linalg.norm(q - near) > 4 * tol:
        q = _project(b, _project(a, near)) if a.kind == "line" else _project(a, _project(b, near))
    return q


def _three_point_center(p1, p2, p3):
    ax, ay = p1
    bx, by = p2
    cx, cy = p3
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    return np.array([ux, uy])


def _tangent_at(seg: Segment, at_start: bool) -> np.ndarray:
    if seg.kind == "line":
        d = np.asarray(seg.end) - np.asarray(seg.start)
        return d / max(np.linalg.norm(d), 1e-12)
    c = np.asarray(seg.center)
    p = np.asarray(seg.start if at_start else seg.end)
    v = p - c
    t = np.array([-v[1], v[0]])
    m = np.asarray(seg.mid) - c
    s = np.asarray(seg.start) - c
    if s[0] * m[1] - s[1] * m[0] < 0:
        t = -t
    return t / max(np.linalg.norm(t), 1e-12)


def _seg_dist(seg: Segment, pts: np.ndarray) -> np.ndarray:
    a, b = np.asarray(seg.start), np.asarray(seg.end)
    if seg.kind == "line":
        d = b - a
        t = np.clip(((pts - a) @ d) / max(d @ d, 1e-24), 0, 1)
        return np.linalg.norm(pts - (a + np.outer(t, d)), axis=1)
    c = np.asarray(seg.center)
    def ang(q):
        q = np.atleast_2d(q) - c
        return np.arctan2(q[:, 1], q[:, 0])
    a0, am, a1 = ang(a)[0], ang(np.asarray(seg.mid))[0], ang(b)[0]
    ccw = ((am - a0) % (2 * math.pi)) <= ((a1 - a0) % (2 * math.pi))
    sweep = ((a1 - a0) if ccw else (a0 - a1)) % (2 * math.pi)
    rel = ((ang(pts) - a0) if ccw else (a0 - ang(pts))) % (2 * math.pi)
    on = rel <= sweep
    radial = np.abs(np.linalg.norm(pts - c, axis=1) - seg.radius)
    ends = np.minimum(np.linalg.norm(pts - a, axis=1), np.linalg.norm(pts - b, axis=1))
    return np.where(on, radial, ends)


def _sketch_dev(segs: list[Segment], pts: np.ndarray) -> float:
    return float(np.min([_seg_dist(s, pts) for s in segs], axis=0).max())


def _sample(seg: Segment, n: int = 16) -> np.ndarray:
    a = np.asarray(seg.start, dtype=float)
    if seg.kind == "line":
        return a[None, :]
    c = np.asarray(seg.center, dtype=float)
    a0 = math.atan2(*(a - c)[::-1])
    am = math.atan2(*(np.asarray(seg.mid) - c)[::-1])
    a1 = math.atan2(*(np.asarray(seg.end) - c)[::-1])
    ccw = ((am - a0) % (2 * math.pi)) <= ((a1 - a0) % (2 * math.pi))
    sweep = ((a1 - a0) % (2 * math.pi)) if ccw else -((a0 - a1) % (2 * math.pi))
    t = a0 + sweep * np.arange(n) / n
    return c + seg.radius * np.column_stack([np.cos(t), np.sin(t)])


def _is_simple(segs: list[Segment]) -> bool:
    """The sketch closes one area without crossing itself, so CAD can make a face of it."""
    ring = np.vstack([_sample(sg) for sg in segs])
    if len(ring) < 3:
        return False
    poly = Polygon(ring)
    return bool(poly.is_valid and poly.area > 0)


def _lines_only(p: np.ndarray, tol: float) -> list[Segment]:
    poly = Polygon(p)
    if not poly.is_valid:
        poly = poly.buffer(0)
        if poly.geom_type != "Polygon":
            raise OutlineError("outline crosses itself and can't be redrawn")
    ring = np.asarray(poly.simplify(tol, preserve_topology=True).exterior.coords)[:-1]
    if len(ring) < 3:
        raise OutlineError("outline collapsed to fewer than three corners")
    return [Segment("line", tuple(map(float, ring[i])), tuple(map(float, ring[(i + 1) % len(ring)])))
            for i in range(len(ring))]


def _near_tangent(ln: _Prim, arc: _Prim, near: np.ndarray) -> bool:
    v = near - arc.c
    v = v / max(np.linalg.norm(v), 1e-12)
    return abs(float(ln.d @ v)) <= math.sin(math.radians(NEAR_TANGENT_DEG))


def _fillet_center(a: _Prim, arc: _Prim, b: _Prim, r: float | None):
    na = np.array([-a.d[1], a.d[0]])
    nb = np.array([-b.d[1], b.d[0]])
    sa = 1.0 if (arc.c - a.c) @ na > 0 else -1.0
    sb = 1.0 if (arc.c - b.c) @ nb > 0 else -1.0
    if abs(a.d[0] * b.d[1] - a.d[1] * b.d[0]) < 1e-9:
        r = abs((b.c - a.c) @ na) / 2
        mid_c = a.c + sa * r * na
        return mid_c + ((arc.c - mid_c) @ a.d) * a.d, r
    if r is None:
        lo, hi = 0.5 * arc.r, 1.5 * arc.r
        for _ in range(60):
            m1, m2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
            c1, _ = _fillet_center(a, arc, b, m1)
            c2, _ = _fillet_center(a, arc, b, m2)
            e1 = math.inf if c1 is None else _arc_sse(arc.pts, c1, m1)
            e2 = math.inf if c2 is None else _arc_sse(arc.pts, c2, m2)
            if e1 <= e2:
                hi = m2
            else:
                lo = m1
        r = (lo + hi) / 2
    oa = _Prim("line", a.pts, a.c + sa * r * na, d=a.d)
    ob = _Prim("line", b.pts, b.c + sb * r * nb, d=b.d)
    return _line_line(oa, ob, arc.c), r


def _fillet(a: _Prim, arc: _Prim, b: _Prim, tol: float, r: float | None = None) -> bool:
    c, r = _fillet_center(a, arc, b, r)
    if c is None or _arc_dev(arc.pts, c, r) > tol:
        return False
    arc.c, arc.r = c, float(r)
    return True


def _equal_fillets(prims: list[_Prim], filleted: set[int], tol: float) -> None:
    n = len(prims)
    order = sorted(filleted, key=lambda k: prims[k].r)
    groups, cur = [], []
    for k in order:
        if cur and prims[k].r - prims[cur[0]].r > tol:
            groups.append(cur)
            cur = []
        cur.append(k)
    if cur:
        groups.append(cur)
    for g in groups:
        if len(g) < 2:
            continue
        r = float(np.mean([prims[k].r for k in g]))
        trial = []
        for k in g:
            c, rr = _fillet_center(prims[k - 1], prims[k], prims[(k + 1) % n], r)
            if c is None or _arc_dev(prims[k].pts, c, rr) > tol:
                break
            trial.append((k, c, rr))
        else:
            for k, c, rr in trial:
                prims[k].c, prims[k].r = c, float(rr)


def _build(prims: list[_Prim], tol: float) -> tuple[list[Segment], list[bool], float]:
    n = len(prims)
    filleted = set()
    for k, pr in enumerate(prims):
        a, b = prims[k - 1], prims[(k + 1) % n]
        if (pr.kind == "arc" and n >= 3 and a.kind == "line" and b.kind == "line"
                and _near_tangent(a, pr, pr.pts[0]) and _near_tangent(b, pr, pr.pts[-1])
                and _fillet(a, pr, b, tol)):
            filleted.add(k)
    _equal_fillets(prims, filleted, tol)
    joints = []
    for k in range(n):
        a, b = prims[k], prims[(k + 1) % n]
        if k in filleted:
            joints.append(_project(b, a.c))
        elif (k + 1) % n in filleted:
            joints.append(_project(a, b.c))
        else:
            joints.append(_joint(a, b, tol))
    segs = []
    for k, pr in enumerate(prims):
        s, e = joints[k - 1], joints[k]
        if pr.kind == "line":
            segs.append(Segment("line", tuple(map(float, s)), tuple(map(float, e))))
            continue
        mid = _project(pr, pr.pts[len(pr.pts) // 2])
        c = _three_point_center(s, mid, e)
        if c is None:
            segs.append(Segment("line", tuple(map(float, s)), tuple(map(float, e))))
            continue
        r = float(np.linalg.norm(s - c))
        segs.append(Segment("arc", tuple(map(float, s)), tuple(map(float, e)),
                            tuple(map(float, mid)), tuple(map(float, c)), r))
    lim = math.cos(math.radians(TANGENT_DEG))
    tangent = [bool(_tangent_at(segs[k], False) @ _tangent_at(segs[(k + 1) % n], True) >= lim)
               for k in range(n)]
    dev = _sketch_dev(segs, np.vstack([pr.pts for pr in prims]))
    return segs, tangent, dev


def _sharpen(prims: list[_Prim], limit: float) -> tuple[list[_Prim], list[np.ndarray]]:
    dropped = []
    lim = math.sin(math.radians(SHARPEN_MIN_TURN_DEG))
    changed = True
    while changed and len(prims) > 3:
        changed = False
        n = len(prims)
        for k in range(n):
            pr, a, b = prims[k], prims[k - 1], prims[(k + 1) % n]
            if a.kind != "line" or b.kind != "line" or a is b:
                continue
            size = pr.r if pr.kind == "arc" else np.linalg.norm(pr.pts[-1] - pr.pts[0])
            if size > limit:
                continue
            if abs(a.d[0] * b.d[1] - a.d[1] * b.d[0]) < lim:
                continue
            dropped.append(pr.pts)
            prims = prims[:k] + prims[k + 1:]
            changed = True
            break
    return prims, dropped


# -- entry point -----------------------------------------------------------------------

def fit_outline(points, tol: float, *, known_circles=(), sharpen_mm: float = 0.0) -> Outline:
    """Fit one closed outline. Raises OutlineError on bad input or settings."""
    if not isinstance(tol, (int, float)) or not math.isfinite(tol) or tol <= 0:
        raise OutlineError(f"tolerance must be a finite number above zero, not {tol!r}")
    p = _clean_points(points)
    known = _clean_known(known_circles)
    scale = float(np.ptp(p, axis=0).max())
    if scale <= 0:
        raise OutlineError("outline has no size")

    c, r, dev = _circle_fit(p)
    if dev <= tol:
        for idx, (kx, ky, kr) in enumerate(known):
            kc = np.array([kx, ky])
            if (np.linalg.norm(kc - c) <= tol and abs(kr - r) <= tol
                    and _arc_dev(p, kc, kr) <= tol):
                return Outline(circle=(kx, ky, kr), circle_source=idx,
                               max_deviation=_arc_dev(p, kc, kr))
        return Outline(circle=(float(c[0]), float(c[1]), float(r)), max_deviation=dev)

    ring = np.roll(p, -_sharpest_corner(p), axis=0)
    pieces = _segment(ring, tol, scale)
    if len(pieces) < 2:
        raise OutlineError("outline collapsed to a single open piece")
    prims = _prims(pieces, tol, scale)
    _snap_axes(prims, tol)
    dropped = []
    if sharpen_mm > 0:
        prims, dropped = _sharpen(prims, sharpen_mm)
    _snap_equal_radii(prims, tol)
    segs, tangent, dev = _build(prims, tol)
    if _is_simple(segs):
        sharp = []
        for q in dropped:
            d = np.min([_seg_dist(sg, q) for sg in segs], axis=0)
            sharp.append({"at": [float(v) for v in q[len(q) // 2]], "max_mm": float(d.max())})
        return Outline(segments=segs, tangent=tangent, max_deviation=dev, sharpened=sharp)
    prims = _prims(pieces, tol, scale)
    segs, tangent, dev = _build(prims, tol)
    if _is_simple(segs):
        return Outline(segments=segs, tangent=tangent, max_deviation=dev, fallback="unsnapped")
    segs = _lines_only(p, tol)
    return Outline(segments=segs, tangent=[False] * len(segs), max_deviation=_sketch_dev(segs, p),
                   fallback="lines")
