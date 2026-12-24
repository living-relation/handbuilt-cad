"""The shared edges and corners between regions (stage 60, curved parts).

Every border between two regions becomes one curve that both faces use, so
there is no gap to close afterwards. Where a region sits on a fitted flat or
round, the curve is put exactly on that surface: two fitted surfaces meet in
their true intersection, and a freeform patch starts from a smooth curve drawn
on its fitted neighbour. Only between two freeform patches does the curve come
from the scan alone (smoothed).

A corner lies on every fitted surface that meets there. Where that is not
possible (two surfaces that only graze each other, or that meet far from where
the scan turns), the smaller one is given up as an exact surface and becomes a
freeform patch that joins the other smoothly; it is listed, never fudged.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .label_net import Exact, Net

# Two fitted surfaces meeting flatter than this have no usable intersection.
MIN_CROSS_DEG = 12.0
# How far a corner or border may move off the scan to reach the fitted surfaces,
# in tolerances, on top of what a folded-in fillet needs.
MAX_MOVE_TOL = 8.0
# Border curves bend no tighter than about this, mm (knot spacing).
CURVE_KNOT_MM = 4.0
# A border held close to the scan's own zigzag: the finer of what a curve can carry.
CLOSE_KNOT_MM = 1.2
CLOSE_KNOT_EDGES = 1.5
ON_SURFACE_MM = 1e-7
# How far along a curve to look for the way it really leaves its corner, mm.
HOOK_LOOK_MM = 2.0


@dataclass
class Corner:
    vertex: int
    regions: list[int]
    pos: np.ndarray
    cuts: list[Exact] = field(default_factory=list)   # half-shell planes through it


@dataclass
class Edge:
    """One border. `left` has it running anticlockwise seen from outside."""
    left: int
    right: int
    start: int                           # corner numbers
    end: int
    verts: np.ndarray                    # scan vertices along it
    kind: str = ""                       # "exact", "seam", "drawn" or "free"
    points: np.ndarray | None = None     # along the final curve
    curve: object = None                 # OCC curve for "exact" edges
    params: np.ndarray | None = None
    angle_deg: float = 0.0
    smooth: bool = False
    normals: np.ndarray | None = None    # shared outward normal per point, if smooth
    spline: tuple | None = None          # (knots, control points) of a drawn or free curve
    flat_spline: tuple | None = None     # the same on the fitted surface's flat layout


@dataclass
class EdgeNet:
    corners: list[Corner]
    edges: list[Edge]
    demote: dict[int, str] = field(default_factory=dict)

    def border_of(self, rid: int) -> list[int]:
        return [i for i, e in enumerate(self.edges) if rid in (e.left, e.right)]

    def loops(self, rid: int) -> list[list[tuple[int, bool]]]:
        """Closed loops of (edge number, runs forward) round a region."""
        out_of: dict[int, list] = {}
        for i, e in enumerate(self.edges):
            if e.left == rid:
                out_of.setdefault(e.start, []).append((i, True, e.end))
            if e.right == rid:
                out_of.setdefault(e.end, []).append((i, False, e.start))
        loops = []
        while out_of:
            start = next(iter(out_of))
            at, loop = start, []
            while True:
                i, fwd, to = out_of[at].pop()
                if not out_of[at]:
                    del out_of[at]
                loop.append((i, fwd))
                at = to
                if at == start:
                    break
                if at not in out_of:
                    raise ValueError(f"the outline of region {rid} does not close")
            loops.append(loop)
        return loops


def trace(net: Net) -> tuple[list[Corner], list[Edge]]:
    """Corners and borders of the area map, straight from the scan's edges."""
    m = net.mesh
    faces = np.asarray(m.faces)
    adj, ae = np.asarray(m.face_adjacency), np.asarray(m.face_adjacency_edges)
    x = net.lab[adj[:, 0]] != net.lab[adj[:, 1]]
    deg = np.bincount(ae[x].ravel(), minlength=len(m.vertices))
    is_corner = deg > 2
    # Half edges with their left region (the face they run anticlockwise round).
    nxt: dict[tuple[int, int, int], list[int]] = {}
    for (f, g), (a, b) in zip(adj[x].tolist(), ae[x].tolist()):
        t = faces[f].tolist()
        i = t.index(a)
        u, v = (a, b) if t[(i + 1) % 3] == b else (b, a)
        lf, lg = int(net.lab[f]), int(net.lab[g])
        if lf < lg:
            nxt.setdefault((lf, lg, u), []).append(v)
        else:
            nxt.setdefault((lg, lf, v), []).append(u)
    chains = []

    def walk(key, first):
        lf, lg, u = key
        chain = [u, first]
        while not is_corner[chain[-1]] and chain[-1] != chain[0]:
            k = (lf, lg, chain[-1])
            if k not in nxt:
                break
            v = nxt[k].pop()
            if not nxt[k]:
                del nxt[k]
            chain.append(v)
        chains.append((lf, lg, chain))

    for key in [k for k in nxt if is_corner[k[2]]]:
        for v in nxt.pop(key):
            walk(key, v)
    while nxt:
        key = next(iter(nxt))
        v = nxt[key].pop()
        if not nxt[key]:
            del nxt[key]
        walk(key, v)

    number: dict[int, int] = {}
    corners: list[Corner] = []

    def corner(v: int) -> int:
        if v not in number:
            number[v] = len(corners)
            fs = [f for f in m.vertex_faces[v] if f >= 0]
            corners.append(Corner(v, sorted({int(net.lab[f]) for f in fs}),
                                  np.asarray(m.vertices[v], float).copy()))
        return number[v]

    edges = []
    V = np.asarray(m.vertices)
    for lf, lg, chain in chains:
        parts = [chain]
        if chain[0] == chain[-1]:
            s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(V[chain], axis=0), axis=1))]
            i, j = (int(np.argmin(np.abs(s - s[-1] * q))) for q in (1 / 3, 2 / 3))
            i = min(max(i, 1), len(chain) - 3)
            j = min(max(j, i + 1), len(chain) - 2)
            parts = [chain[:i + 1], chain[i:j + 1], chain[j:]]
        for p in parts:
            edges.append(Edge(lf, lg, corner(p[0]), corner(p[-1]), np.asarray(p)))
    return corners, edges


def _newton(x0, surfs: list[Exact]) -> np.ndarray | None:
    """The point nearest x0 on all the surfaces, or None when they do not meet."""
    x = np.array(x0, float)
    for _ in range(30):
        g = np.array([s.signed(x[None])[0] for s in surfs])
        if np.abs(g).max() < ON_SURFACE_MM / 10:
            return x
        J = np.array([s.normals(x[None])[0] for s in surfs])
        U, sv, Vt = np.linalg.svd(J, full_matrices=False)
        inv = np.where(sv > 1e-3, 1 / np.maximum(sv, 1e-12), 0.0)
        step = -(Vt.T * inv) @ (U.T @ g)
        size = float(np.linalg.norm(step))
        x = x + step * min(1.0, 5.0 / max(size, 1e-12))
    g = np.array([s.signed(x[None])[0] for s in surfs])
    return x if np.abs(g).max() < ON_SURFACE_MM else None


def _distinct(net: Net, regions) -> dict[int, Exact]:
    """One region per different fitted surface."""
    out: dict[int, Exact] = {}
    for r in regions:
        s = net.surf[r]
        if s is not None and not any(s.same(o) for o in out.values()):
            out[r] = s
    return out


def _cut_planes(cuts, regions) -> list[Exact]:
    seen, out = set(), []
    for i, a in enumerate(regions):
        for b in regions[i + 1:]:
            c = cuts.get((min(a, b), max(a, b)))
            if c is not None and c.area not in seen:
                seen.add(c.area)
                out.append(c)
    return out


def _cross_sin(a: Exact, b: Exact, P) -> np.ndarray:
    return np.linalg.norm(np.cross(a.normals(P), b.normals(P)), axis=1)


def place_corners(net: Net, corners, edges, cuts, size: dict[int, float], slack: dict[int, float],
                  demote: dict[int, str]) -> None:
    """Move every corner onto the fitted surfaces round it; note what must be given up."""
    lim = math.sin(math.radians(MIN_CROSS_DEG))
    V = np.asarray(net.mesh.vertices)

    def give_up(regs, why):
        r = min(regs, key=lambda q: size[net.surf[q].area])
        demote.setdefault(net.surf[r].area, why)

    for e in edges:
        a, b = net.surf[e.left], net.surf[e.right]
        if a is None or b is None or a.same(b):
            continue
        P = V[e.verts]
        if float(np.median(_cross_sin(a, b, P))) < lim:
            give_up([e.left, e.right], "it only grazes its neighbour, so the two share no clean edge")
    for c in corners:
        own = _distinct(net, c.regions)
        c.cuts = _cut_planes(cuts, c.regions)
        surfs = list(own.values()) + c.cuts
        if not surfs:
            continue
        x = _newton(c.pos, surfs)
        room = MAX_MOVE_TOL * net.tol + net.edge_mm + max((slack.get(s.area, 0.0) for s in own.values()),
                                                          default=0.0)
        if x is None or float(np.linalg.norm(x - V[c.vertex])) > room:
            if len(own) >= 2 or (own and x is None):
                give_up(list(own), "its corner with the surfaces round it is not where the scan turns")
                continue
            if x is None:
                continue
        c.pos = x


def _arc(P) -> np.ndarray:
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    return s / max(s[-1], 1e-12)


def _unhook(P, moved: float) -> np.ndarray:
    """Drop the points at the start of a curve that its corner has moved past.

    A corner sits where the surfaces meet, which can be a little way along the
    border from where the scan's own corner was; going back for the points in
    between would put a hook in the edge."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    half = int(np.searchsorted(s, s[-1] / 2))
    ahead = P[min(int(np.searchsorted(s, moved + HOOK_LOOK_MM)), half)] - P[0]
    off = P[1:half] - P[0]
    back = (np.linalg.norm(off, axis=1) < 1.5 * moved) | (off @ ahead < 0)
    last = int(np.flatnonzero(back)[-1]) + 1 if back.any() else 0
    return np.vstack([P[:1], P[last + 1:]])


def smooth_curve(P, p0, p1, n_out: int | None = None, *, knot_mm: float = CURVE_KNOT_MM) -> np.ndarray:
    """Points along a smooth curve through a jagged border, exact at both ends."""
    from scipy.interpolate import BSpline, make_lsq_spline
    P = np.asarray(P, float).copy()
    moved = float(np.linalg.norm(P[0] - p0)), float(np.linalg.norm(P[-1] - p1))
    P[0], P[-1] = p0, p1
    if len(P) >= 5:
        P = _unhook(_unhook(P, moved[0])[::-1], moved[1])[::-1]
    length = float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())
    n_out = n_out or int(np.clip(math.ceil(length / 0.5), 8, 400))
    t_out = np.linspace(0, 1, n_out + 1)
    chord = p0 + t_out[:, None] * (np.asarray(p1) - p0)
    if len(P) < 5 or length < 1e-9 or not np.isfinite(length):
        return chord
    t = _arc(P)
    dense = np.linspace(0, 1, max(4 * n_out, 40))
    D = np.column_stack([np.interp(dense, t, P[:, k]) for k in range(P.shape[1])])
    spans = int(np.clip(round(length / knot_mm), 1, len(dense) // 4))
    kn = np.r_[[0.0] * 4, np.linspace(0, 1, spans + 1)[1:-1], [1.0] * 4]
    w = np.ones(len(dense))
    w[0] = w[-1] = 1e4
    spl = make_lsq_spline(dense, D, kn, 3, w=w)
    c = spl.c.copy()
    c[0], c[-1] = p0, p1
    return BSpline(kn, c, 3)(t_out)


def _axis_frame(s: Exact):
    u = np.cross(s.a, np.eye(3)[int(np.argmin(np.abs(s.a)))])
    u /= np.linalg.norm(u)
    return u, np.cross(s.a, u)


def flat_coords(s: Exact, P) -> np.ndarray:
    """Points on a fitted surface in its own flat layout (a round is unrolled)."""
    P = np.asarray(P, float)
    if s.kind == "plane":
        u, v = _axis_frame(Exact("round", 0, a=s.n))
        return np.column_stack([P @ u, P @ v])
    u, v = _axis_frame(s)
    rel = P - s.p
    return np.column_stack([np.unwrap(np.arctan2(rel @ v, rel @ u)) * s.r, rel @ s.a])


def from_flat(s: Exact, q) -> np.ndarray:
    q = np.asarray(q, float)
    if s.kind == "plane":
        u, v = _axis_frame(Exact("round", 0, a=s.n))
        return q[:, :1] * u + q[:, 1:] * v + s.d * s.n
    u, v = _axis_frame(s)
    th = q[:, 0] / s.r
    return s.p + s.r * (np.cos(th)[:, None] * u + np.sin(th)[:, None] * v) + q[:, 1:] * s.a


def occ_surface(s: Exact, flip: bool = False):
    """The untrimmed OCC surface; `flip` turns a flat's normal round."""
    from OCP.Geom import Geom_CylindricalSurface, Geom_Plane
    from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt
    if s.kind == "plane":
        n = -s.n if flip else s.n
        u, _ = _axis_frame(Exact("round", 0, a=n))
        return Geom_Plane(gp_Ax3(gp_Pnt(*(s.n * s.d)), gp_Dir(*n), gp_Dir(*u)))
    u, _ = _axis_frame(s)
    return Geom_CylindricalSurface(gp_Ax3(gp_Pnt(*s.p), gp_Dir(*s.a), gp_Dir(*u)), s.r)


def _pnt(p):
    from OCP.gp import gp_Pnt
    return gp_Pnt(*map(float, p))


def _whole(c):
    """The curve without a trim that only marks one full turn; closed ones made periodic."""
    from OCP.Geom import Geom_BSplineCurve, Geom_TrimmedCurve
    if isinstance(c, Geom_TrimmedCurve):
        base = c.BasisCurve()
        if base.IsPeriodic() and abs(c.LastParameter() - c.FirstParameter() - base.Period()) < 1e-6:
            return base
    if isinstance(c, Geom_BSplineCurve) and c.IsClosed() and not c.IsPeriodic():
        c.SetPeriodic()
    return c


def _exact_curve(a: Exact, b: Exact, p0, p1, scan_pts):
    """The piece of the true intersection of two fitted surfaces from p0 to p1
    that follows the scan: (curve, params), or None."""
    from OCP.Geom import Geom_Line
    from OCP.GeomAPI import GeomAPI_IntSS, GeomAPI_ProjectPointOnCurve
    from OCP.gp import gp_Dir, gp_Lin
    if float(np.linalg.norm(p1 - p0)) < 1e-6:
        return None
    straight = a.kind == b.kind == "plane"
    if straight:
        d = (p1 - p0) / np.linalg.norm(p1 - p0)
        c = Geom_Line(gp_Lin(_pnt(p0), gp_Dir(*d)))
        return c, np.linspace(0.0, float(np.linalg.norm(p1 - p0)), 9)
    ss = GeomAPI_IntSS(occ_surface(a), occ_surface(b), 1e-7)
    if not ss.IsDone():
        return None
    mid = np.asarray(scan_pts, float)
    best = None
    for i in range(1, ss.NbLines() + 1):
        c = _whole(ss.Line(i))

        def at(P):
            pr = GeomAPI_ProjectPointOnCurve(_pnt(P), c)
            return (pr.LowerDistanceParameter(), pr.LowerDistance()) if pr.NbPoints() else (0.0, np.inf)
        (t0, d0), (t1, d1) = at(p0), at(p1)
        if max(d0, d1) > 1e-4:
            continue
        spans = [(t0, t1)]
        if c.IsPeriodic():
            per = c.Period()
            up = t1 if t1 > t0 else t1 + per
            spans = [(t0, up), (t0, up - per)]
        for s0, s1 in spans:
            t = np.linspace(s0, s1, 33)
            Q = np.array([[q.X(), q.Y(), q.Z()] for q in (c.Value(float(v)) for v in t)])
            far = np.linalg.norm(mid[:, None] - Q[None], axis=2).min(1).max()
            back = np.linalg.norm(mid[:, None] - Q[None], axis=2).min(0).max()
            if best is None or max(far, back) < best[0]:
                best = (max(far, back), c, s0, s1, Q)
    if best is None:
        return None
    _, c, s0, s1, Q = best
    length = float(np.linalg.norm(np.diff(Q, axis=0), axis=1).sum())
    return c, np.linspace(s0, s1, int(np.clip(math.ceil(length / 0.5), 8, 400)) + 1)


def draw_edges(net: Net, en: EdgeNet, size, slack) -> None:
    """Give every border its final curve."""
    V = np.asarray(net.mesh.vertices)
    for e in en.edges:
        a, b = net.surf[e.left], net.surf[e.right]
        p0, p1 = en.corners[e.start].pos, en.corners[e.end].pos
        P = V[e.verts]
        if a is not None and b is not None:
            if a.same(b):
                e.kind = "seam"
                if a.kind == "round":
                    # Along the cut the angle is fixed; the ends are already on it.
                    e.points = np.linspace(p0, p1, 9)
                    if abs(float((p1 - p0) @ a.a)) < 0.999 * float(np.linalg.norm(p1 - p0)):
                        en.demote.setdefault(a.area, "its half shells do not meet in a straight line")
                else:
                    e.points = np.linspace(p0, p1, 9)
                continue
            got = _exact_curve(a, b, p0, p1, P)
            room = MAX_MOVE_TOL * net.tol + 2 * net.edge_mm + max(slack.get(a.area, 0), slack.get(b.area, 0))
            if got is not None:
                c, t = got
                Q = np.array([[q.X(), q.Y(), q.Z()] for q in (c.Value(float(v)) for v in t)])
                # Both ways round: a curve that takes the long way to the far corner
                # passes every border point and still leaves the scan.
                if max(_farthest(P, Q), _farthest(Q, P)) <= room:
                    e.kind, e.curve, e.params, e.points = "exact", c, t, Q
                    continue
            r = min((e.left, e.right), key=lambda q: size[net.surf[q].area])
            en.demote.setdefault(net.surf[r].area, "its edge with a neighbour is not where the scan turns")
            continue
        s = a if a is not None else b
        if s is None:
            e.kind = "free"
            e.points = smooth_curve(P, p0, p1)
        else:
            e.kind = "drawn"
            q = flat_coords(s, np.vstack([p0, s.project(P), p1]))
            e.points = from_flat(s, smooth_curve(q[1:-1], q[0], q[-1]))
            e.points[0], e.points[-1] = p0, p1


def stiffer(net: Net, e: Edge, P) -> np.ndarray:
    """A drawn border again with as little bend as one cubic allows."""
    s = net.surf[e.left] or net.surf[e.right]
    q = P if s is None else flat_coords(s, P)
    q = smooth_curve(q, q[0], q[-1], len(P) - 1, knot_mm=np.inf)
    q = q if s is None else from_flat(s, q)
    q[0], q[-1] = P[0], P[-1]
    return q


def closer(net: Net, en: EdgeNet, e: Edge, count: int) -> np.ndarray:
    """A drawn border again, held closer to the scan's own border.

    That one never crosses itself; a smooth curve cuts its tight bends short, and
    round a small neighbour with a narrow neck it can cut right across."""
    s = net.surf[e.left] or net.surf[e.right]
    p0, p1 = en.corners[e.start].pos, en.corners[e.end].pos
    P = np.asarray(net.mesh.vertices)[e.verts]
    knot = max(CLOSE_KNOT_MM, CLOSE_KNOT_EDGES * net.edge_mm)
    if s is None:
        return smooth_curve(P, p0, p1, count, knot_mm=knot)
    q = flat_coords(s, np.vstack([p0, s.project(P), p1]))
    out = from_flat(s, smooth_curve(q[1:-1], q[0], q[-1], count, knot_mm=knot))
    out[0], out[-1] = p0, p1
    return out


def _farthest(P, path) -> float:
    """How far the worst of points P lies from a drawn path."""
    a, d = path[:-1], np.diff(path, axis=0)
    t = np.einsum("nmk,mk->nm", P[:, None] - a, d) / np.maximum(np.einsum("mk,mk->m", d, d), 1e-18)
    foot = a + np.clip(t, 0, 1)[..., None] * d
    return float(np.linalg.norm(P[:, None] - foot, axis=2).min(1).max())


def build_edges(net: Net, cuts, size, slack) -> EdgeNet:
    """Trace, place and draw every border. `demote` lists fitted surfaces that
    cannot keep their exact place; the caller frees them and builds again."""
    corners, edges = trace(net)
    en = EdgeNet(corners, edges)
    place_corners(net, corners, edges, cuts, size, slack, en.demote)
    if not en.demote:
        draw_edges(net, en, size, slack)
    return en
