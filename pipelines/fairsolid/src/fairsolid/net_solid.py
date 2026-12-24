"""One closed solid from the area map: a face per region, shared edges (stage 60).

Used when a part has curved areas. Fitted flats and rounds keep their exact
surface; every freeform region is filled between its neighbours' edges
(patch_fill), smooth to them where the scan is smooth. Two faces always share
the very same edge, so the solid is closed by construction rather than sewn
together afterwards. A patch that cannot be filled well is cut in two and the
net is drawn again; if it still fails the whole build is refused. Nothing here
ever falls back to triangles.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from .label_net import Exact, Net, tidy
from .net_edges import (EdgeNet, _newton, build_edges, closer, draw_edges, flat_coords, from_flat, occ_surface,
                        smooth_curve, stiffer)
from .net_joints import (_arc_mm, _ease, _eval, classify, crease_points, outward_sign, refine_corners, refine_curves,
                         set_joints, spline_through)
from .patch_fill import FillError, Filled, fill
from .region_plan import (Trial, RIM_FACES, cut_neck, half_shells, inner_weights, iron, is_disc, join_patches, judge,
                          pull_back, recut, refit, smooth_ground, split_region, split_until_filled, try_fill,
                          vertex_weights)
from .scan_local import ScanSurface
from .solid_tidy import AssemblyError

# A joint further apart than this, mm, is a gap: the patch is cut and refilled.
MAX_GAP_MM = 0.02
MAX_ROUNDS = 30
# Stop sooner when this many rounds in a row leave as many patches open as before.
IDLE_ROUNDS = 8
# Trouble spots closer together than this are named once.
PLACE_MM = 10.0
# A curved area that leaves a flat or round at less than this is taken to flow out
# of it, and their border is moved back to where the scan starts to lean.
PULL_BACK_DEG = 40.0
# Curved ground is first cut into patches about this far across, mm; ones that do
# not fit are cut again, ones that fit together are joined.
PATCH_MM = 14.0
PATCH_EDGES = 23.0
# A patch that misses the scan once it is tied to its borders is cut again, this
# many times at most and only while it is this many times the smallest patch.
REFINE_ROUNDS = 2
# Sharp tips whose borders cross again within TIP_LOOK_MM of the corner lose this many
# scan edges, in up to so many rounds.
TIP_LOOK_MM = 2.5
TIP_EDGES = 2.0
TIP_ROUNDS = 5
TIP_STEP = 25                    # of the 250 steps looked at: far enough out to read the angle
TIP_IDLE = 6
CALM_NEW_MM = 1.0
MAX_TURN_DEG = 60.0
BULGE_TOL = 4.0
# A patch's border is looked at this many times as closely as it is drawn; where the
# surface swings off it between the points, it is held at more of them.
BORDER_LOOK = 24
BORDER_FINER = 3, 12
# At a tight corner three borders can ask for more than one smooth surface can do.
# A crumple smaller than this is kept and listed; a bigger one is refused.
MAX_FOLD_MM2 = 0.25
FOLD_LOOK_MM = 3.0
FOLD_STEP_MM = 0.05
ABSORB_MIN_AREAS = 3.0
OPEN_MM = 0.05
DRAW_MM, DRAW_RAD = 0.1, 0.5     # triangles about as coarse as a viewer's
CRUMB_AREAS = 0.25
TIRED_ROUNDS = 3
CRUMB_RINGS = 3
CORNER_SHIFT_MM = 4.0
LET_GO_DEG = 45.0
# How often a patch may let go of the slope it was asked for, and how far apart, mm.
EASE_TRIES = 3
EASE_APART_MM = 0.5
# Two borders that cross within this many scan edges of their corner leave a tail
# too thin to fill; the corner moves back to the crossing.
PULL_EDGES = 4.0
TAIL_WIDTH_EDGES = 0.25
IRON_ROUNDS = 8
# How much wider the smoothed ground gets each time trouble comes back within this
# many scan edges.
GROUND_WIDER = (1.0, 1.5, 2.25, 3.4)
GROUND_NEAR_EDGES = 4.0
TIED_KNOT_MM = 2.0
UNTANGLE_PASSES = 8
JOINT_PASSES = 4
REFINE_MIN_AREAS = 2.0


@dataclass
class Patch:
    filled: Filled
    pcurves: dict[int, tuple]            # edge number -> (knots, control points) in (u, v)
    p95: float
    fold_mm2: float = 0.0                # crumple kept at a tight corner


def fold_slack(areas: list[dict]) -> dict[int, float]:
    """How far a folded-in fillet lets each of its flats' corners sit off the scan."""
    out: dict[int, float] = {}
    for a in areas:
        if a.get("kind") != "fillet":
            continue
        try:
            r = float(a["final"]["diameter_mm"]) / 2.0
            flats = [int(x) for x in a["fillet"]["between_flats"]]
        except (KeyError, TypeError, ValueError):
            continue
        for f in flats:
            out[f] = max(out.get(f, 0.0), r)
    return out


def _sizes(net: Net) -> dict[int, float]:
    fa = np.asarray(net.mesh.area_faces)
    per = np.bincount(net.lab, fa, max(net.surf) + 1)
    out: dict[int, float] = {}
    for r, s in net.surf.items():
        if s is not None:
            out[s.area] = out.get(s.area, 0.0) + float(per[r])
    return out


def _free(net: Net, why: dict[int, str]) -> list[int]:
    hit = [r for r, s in net.surf.items() if s is not None and s.area in why]
    for r in hit:
        net.surf[r] = None
    net.log.setdefault("given_up", []).extend(
        {"area": int(a), "reason": w} for a, w in sorted(why.items()))
    return hit


def settle(net: Net, cuts, slack) -> EdgeNet:
    """Draw the borders, freeing fitted surfaces that cannot hold their corners."""
    while True:
        en = build_edges(net, cuts, _sizes(net), slack)
        if not en.demote:
            return en
        _free(net, en.demote)


def _region_borders(en: EdgeNet, rid: int) -> list[tuple[int, bool]]:
    return [x for loop in en.loops(rid) for x in loop]


def _key(scan, V, en: EdgeNet, border, calm=()) -> str:
    h = hashlib.sha1(np.ascontiguousarray(scan).tobytes())
    h.update(np.asarray(calm, float).tobytes())
    h.update(V.tobytes())
    for i, _ in border:
        e = en.edges[i]
        h.update(np.round(e.points, 7).tobytes())
        h.update(np.nan_to_num(np.round(e.normals, 7), nan=9.0).tobytes() if e.smooth else b"-")
    return h.hexdigest()


def _outline_ok(loops_uv) -> bool:
    from shapely.geometry import Polygon
    p = Polygon(np.vstack([u[:-1] for u in loops_uv]))
    return bool(p.is_valid and p.exterior.is_ccw)


def border_uv(net: Net, trial: Trial, e) -> np.ndarray:
    """Where one border runs on a patch's flat layout."""
    path = np.searchsorted(trial.verts, e.verts)
    path = np.minimum(path, len(trial.verts) - 1)
    # The labels can move by a face or two after a patch was laid flat.
    lost = trial.verts[path] != e.verts
    if lost.any():
        P = np.asarray(net.mesh.vertices)[e.verts[lost]]
        path[lost] = np.linalg.norm(P[:, None] - trial.flat.V, axis=2).argmin(1)
    return trial.flat.follow(e.points, path, net.edge_mm)


def outline_uv(net: Net, en: EdgeNet, trial: Trial, loop, laid=None) -> list[np.ndarray]:
    """Where each border of a patch runs on its flat layout, corners shared.

    Two borders can put their corner a hair apart; each is shifted onto the middle,
    and the shift dies out along it, so neither ends in a kink."""
    uv = [(laid or border_uv)(net, trial, en.edges[i]).copy() for i, _ in loop]
    at: dict[int, list] = {}
    for q, (i, _) in zip(uv, loop):
        at.setdefault(en.edges[i].start, []).append(q[0].copy())
        at.setdefault(en.edges[i].end, []).append(q[-1].copy())
    for q, (i, _) in zip(uv, loop):
        s = _arc_mm(en.edges[i].points)
        for c, k, d in ((en.edges[i].start, 0, s), (en.edges[i].end, -1, s[-1] - s)):
            q += _ease(d, s[-1], CORNER_SHIFT_MM)[:, None] * (np.mean(at[c], axis=0) - q[k])
            q[k] = np.mean(at[c], axis=0)
    return uv


def _between(en: EdgeNet, pcurves, normals=None, finer: int = 3):
    """A patch's border sampled `finer` times as closely: (uv, points, normals)."""
    uv, P, N = [], [], []
    for i, (kn, c) in pcurves.items():
        e = en.edges[i]
        x = np.linspace(0, 1, finer * (len(e.points) - 1) + 1)
        uv.append(_eval(kn, c, x))
        P.append(_eval(*e.spline, x))
        n = np.full((len(x), 3), np.nan)
        if e.smooth:
            own = e.normals if normals is None else normals[i]
            n = np.column_stack([np.interp(x, np.linspace(0, 1, len(e.points)), own[:, k]) for k in range(3)])
            n = n / np.linalg.norm(n, axis=1)[:, None]
        N.append(n)
    return np.vstack(uv), np.vstack(P), np.vstack(N)


def _worst(surface, border) -> tuple[float, np.ndarray]:
    d = np.linalg.norm(surface.at(border[0]) - border[1], axis=1)
    return float(d.max()), border[1][int(d.argmax())]


def _inside(outline, step: float) -> np.ndarray:
    """Layout points on an even grid inside an outline."""
    from shapely import contains_xy
    from shapely.geometry import Polygon
    lo, hi = outline.min(0), outline.max(0)
    step = max(step, float((hi - lo).max()) / 200)
    g = np.stack(np.meshgrid(*(np.arange(a + step / 2, b, step) for a, b in zip(lo, hi))), -1).reshape(-1, 2)
    return g[contains_xy(Polygon(outline), *g.T)]


def _folded_area(surface, trial, outline, at) -> float:
    """Area (mm2) round one layout point where the surface faces the wrong way."""
    from shapely import contains_xy
    from shapely.geometry import Polygon
    g = np.arange(-FOLD_LOOK_MM, FOLD_LOOK_MM, FOLD_STEP_MM)
    uv = at + np.stack(np.meshgrid(g, g), -1).reshape(-1, 2)
    uv = uv[contains_xy(Polygon(outline), *uv.T)]
    if not len(uv):
        return 0.0
    _, a, b = surface.frame(uv)
    n = np.cross(a, b)
    back = np.einsum("ij,ij->i", n, trial.normals(uv)) < 0
    return float(np.linalg.norm(n[back], axis=1).sum()) * FOLD_STEP_MM ** 2


def _crossing(uv, P):
    """The border point nearest to where this outline crosses itself."""
    from shapely.geometry import Polygon
    from shapely.validation import explain_validity
    spot = re.search(r"\[(\S+) (\S+)\]", explain_validity(Polygon(uv)))
    if spot is None:
        return None
    return P[int(np.linalg.norm(uv - np.array(spot.groups(), float), axis=1).argmin())]


def _tied(en: EdgeNet, trial: Trial, w, border, pcurves, normals, eased, fine, rim) -> tuple[Filled, float]:
    """The surface tied to its border, and how much of it is crumpled (mm2).
    Near the `eased` points the slope is not forced; the grid is finer round `fine`.
    Raises FillError."""
    flat = trial.flat
    got = fill(flat, flat.V, w, area=trial.area, border=(*border, eased), fine=fine)
    # Held only at its sample points, a fine surface can still swing between them:
    # by 0.9 mm within a tenth of a millimetre, seen on the pump hanger.
    look = _between(en, pcurves, finer=BORDER_LOOK)
    for finer in (*BORDER_FINER, None):
        gap, spot = _worst(got.surface, look)
        if gap <= MAX_GAP_MM or finer is None:
            break
        got = fill(flat, flat.V, w, area=trial.area, border=(*_between(en, pcurves, normals, finer), eased),
                   fine=fine)
    got = replace(got, border_gap_mm=gap, gap_at=spot)
    fold = 0.0
    if got.border_angle_deg > MAX_TURN_DEG:
        fold = _folded_area(got.surface, trial.filled.surface, rim, flat.locate(got.turn_at[None])[0])
        if fold > MAX_FOLD_MM2:
            raise FillError("the surface turns over at its border", got.turn_at)
    if got.border_gap_mm > MAX_GAP_MM:
        raise FillError(f"the surface stays {got.border_gap_mm:.3f} mm off its border", got.gap_at)
    return got, fold


def fill_region(net: Net, en: EdgeNet, rid: int, trial: Trial, cap: float, calm=()) -> Patch:
    """Fill one freeform region between its borders. Raises FillError.

    Close to a `calm` point, as at a corner, the slope is not forced."""
    loops = en.loops(rid)
    if len(loops) != 1:
        raise FillError("the patch has more than one outline")
    flat = trial.flat
    pcurves, normals, uvs, pts, nrm, outline, steep = {}, {}, [], [], [], [], []
    for (i, fwd), uv in zip(loops[0], outline_uv(net, en, trial, loops[0])):
        e = en.edges[i]
        P = e.points
        L = _arc_mm(P)
        t = (e.params - e.params[0]) / (e.params[-1] - e.params[0])
        kn, c2 = spline_through(t, uv, L[-1])
        pcurves[i] = (kn, c2)
        uv = _eval(kn, c2, t)
        uvs.append(uv)
        pts.append(P)
        N = np.full(P.shape, np.nan)
        if e.smooth:
            # A joint can be smooth but for a stretch by a corner. Asked for a slope
            # so far from its own there, the patch would roll over to meet it.
            lean = np.einsum("ij,ij->i", trial.filled.surface.normals(uv), e.normals)
            far = lean < math.cos(math.radians(LET_GO_DEG))
            N = np.where(far[:, None], np.nan, e.normals)
            steep += list(P[far])
        normals[i] = N
        nrm.append(N)
        outline.append(uv if fwd else uv[::-1])
    if not _outline_ok(outline):
        run = [P if fwd else P[::-1] for P, (_, fwd) in zip(pts, loops[0])]
        raise FillError("the patch outline crosses itself", _crossing(np.vstack(outline), np.vstack(run)))
    border = np.vstack(uvs), np.vstack(pts), np.vstack(nrm)
    from scipy.spatial import cKDTree
    band = RIM_FACES * net.edge_mm
    w = vertex_weights(net.mesh, trial.verts, flat.F)
    sharp = crease_points(net, en, rid)
    d = cKDTree(sharp).query(flat.V)[0] if len(sharp) else np.full(len(flat.V), np.inf)
    w = inner_weights(w, d, net.edge_mm)
    rim = np.vstack([u[:-1] for u in outline])
    ends = {c for i, _ in loops[0] for c in (en.edges[i].start, en.edges[i].end)}
    eased = [en.corners[c].pos for c in sorted(ends)] + list(calm) + steep
    # Where the asked-for slope cannot be had, let go of it just there and look again.
    # A new border for this patch would mean new borders for all its neighbours.
    # And where the grid is too coarse to come down onto the border, refine it there.
    fine: list[np.ndarray] = []
    for left in range(EASE_TRIES, -1, -1):
        try:
            got, fold = _tied(en, trial, w, border, pcurves, normals, np.vstack(eased), fine, rim)
            break
        except FillError as exc:
            x = exc.where
            uv = None if x is None else border[0][int(np.linalg.norm(border[1] - x, axis=1).argmin())]
            slack = x is not None and min(np.linalg.norm(x - c) for c in eased) >= EASE_APART_MM
            coarse = x is not None and not any(np.linalg.norm(uv - c) < EASE_APART_MM for c in fine)
            if not left or not (slack or coarse):
                raise
            eased += [x] if slack else []
            fine += [uv] if coarse else []
    probe = got.surface.normals(flat.uv)
    n = np.cross(flat.V[flat.F[:, 1]] - flat.V[flat.F[:, 0]], flat.V[flat.F[:, 2]] - flat.V[flat.F[:, 0]])
    lean = np.einsum("ij,ij->i", probe[flat.F[:, 0]], n)
    if float(np.abs(lean[lean < 0]).sum()) > 0.05 * float(np.abs(lean).sum()):
        raise FillError("the surface folds over itself", flat.V[flat.F[int(lean.argmin())]].mean(0))
    # The scan's points say nothing about a stretch that has none.
    room = BULGE_TOL * net.tol + 2 * net.edge_mm
    P = got.surface.at(_inside(rim, 2 * net.edge_mm))
    if len(P):
        # No place is named: it lies out in the air, and the cure is a cut.
        if net.scan_tree.query(P)[0].max() > room:
            raise FillError("the surface bulges away from the scan")
    # A smoothed border cuts across the scan's zigzag; points it leaves outside
    # belong to the patch next door.
    from shapely import contains_xy
    from shapely.geometry import Polygon
    mine = contains_xy(Polygon(rim), *flat.uv.T)
    inside = mine & (d > band)
    if inside.sum() < 9:
        inside = mine if mine.sum() >= 9 else np.ones(len(d), bool)
    return Patch(got, pcurves, judge(flat.V[inside], np.maximum(w[inside], 1e-12), got.residual[inside], net.tol, cap),
                 fold)


_job: tuple | None = None                 # what forked workers fill from


def _fill_one(rid: int, job=None):
    net, en, trials, cap, near = job or _job
    try:
        return fill_region(net, en, rid, trials[rid], cap, near[rid])
    except FillError as exc:
        return exc


def _fill_many(job, rids) -> list:
    """Fill these patches side by side, in the order asked."""
    global _job
    from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
    n = max(1, min(8, (os.cpu_count() or 2) - 1))
    if sys.platform != "linux" or min(n, len(rids)) < 2:
        with ThreadPoolExecutor(n) as pool:
            return list(pool.map(lambda r: _fill_one(r, job), rids))
    # Threads spend much of the time waiting for each other. A forked worker sees
    # the whole net without a copy; elsewhere it would have to be sent over.
    import multiprocessing
    import warnings
    _job = job
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)    # forking beside idle BLAS threads
            with ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("fork")) as pool:
                return list(pool.map(_fill_one, rids))
    finally:
        _job = None


def fill_all(net: Net, en: EdgeNet, trials, cap: float, cache: dict,
             calm=()) -> tuple[dict[int, Patch], dict[int, FillError]]:
    """The filled patches, and why the others failed. A flat or round fails too when
    its outline crosses itself."""
    done, failed, keys, near = {}, {}, {}, {}
    corners = np.asarray(net.mesh.triangles)
    for rid, s in net.surf.items():
        if s is not None:
            loops = en.loops(rid)
            uv = _flat_outline(s, en, loops)
            if not _runs_clean(loops, uv):
                P = np.vstack([en.edges[i].points for i, _ in _region_borders(en, rid)])
                failed[rid] = FillError("the outline of a flat or round crosses itself",
                                        _where_loops_cross(loops, uv, P))
            continue
        if rid not in trials:
            failed[rid] = FillError("the patch does not lay flat as one piece",
                                    np.asarray(net.mesh.triangles_center)[net.lab == rid].mean(0))
            continue
        border = _region_borders(en, rid)
        P = np.vstack([en.edges[i].points for i, _ in border])
        near[rid] = [c for c in calm if np.linalg.norm(P - c, axis=1).min() < CALM_NEW_MM]
        keys[rid] = _key(corners[net.lab == rid], trials[rid].flat.V, en, border, near[rid]), border

    new = [r for r, (key, _) in keys.items() if key not in cache]
    for rid, got in zip(new, _fill_many((net, en, trials, cap, near), new)):
        cache[keys[rid][0]] = got
    for rid, (key, border) in keys.items():
        got = cache[key]
        if isinstance(got, FillError):
            failed[rid] = got
        else:
            # Edge numbers change when another patch is cut; the order round the
            # outline does not.
            curves = dict(zip([i for i, _ in border], got.pcurves.values()))
            done[rid] = Patch(got.filled, curves, got.p95, got.fold_mm2)
    return done, failed


# == OpenCascade ==============================================================

def _curve3(kn, c):
    from OCP.Geom import Geom_BSplineCurve
    from OCP.gp import gp_Pnt
    from OCP.TColgp import TColgp_Array1OfPnt
    from .surfaces import _knot_arrays
    A = TColgp_Array1OfPnt(1, len(c))
    for i, p in enumerate(c):
        A.SetValue(i + 1, gp_Pnt(*map(float, p)))
    K, M = _knot_arrays(kn)
    return Geom_BSplineCurve(A, K, M, 3)


def _curve2(kn, c):
    from OCP.Geom2d import Geom2d_BSplineCurve
    from OCP.gp import gp_Pnt2d
    from OCP.TColgp import TColgp_Array1OfPnt2d
    from .surfaces import _knot_arrays
    A = TColgp_Array1OfPnt2d(1, len(c))
    for i, p in enumerate(c):
        A.SetValue(i + 1, gp_Pnt2d(*map(float, p)))
    K, M = _knot_arrays(kn)
    return Geom2d_BSplineCurve(A, K, M, 3)


class _Builder:
    """Vertices and edges are made once and shared by every face that uses them."""

    def __init__(self, net: Net, en: EdgeNet, signs):
        from OCP.BRep import BRep_Builder
        self.net, self.en, self.signs, self.b = net, en, signs, BRep_Builder()
        self.v, self.e = {}, {}

    def vertex(self, c: int):
        from OCP.gp import gp_Pnt
        from OCP.TopoDS import TopoDS_Vertex
        if c not in self.v:
            v = TopoDS_Vertex()
            self.b.MakeVertex(v, gp_Pnt(*map(float, self.en.corners[c].pos)), 1e-6)
            self.v[c] = v
        return self.v[c]

    def edge(self, i: int):
        """(edge, first parameter, last parameter, runs start-to-end)."""
        from OCP.Geom import Geom_Line
        from OCP.gp import gp_Dir, gp_Pnt
        from OCP.TopAbs import TopAbs_FORWARD, TopAbs_REVERSED
        from OCP.TopoDS import TopoDS_Edge
        if i in self.e:
            return self.e[i]
        e = self.en.edges[i]
        if e.kind == "exact":
            c, t0, t1 = e.curve, float(e.params[0]), float(e.params[-1])
        elif e.kind == "seam":
            d = e.points[-1] - e.points[0]
            t0, t1 = 0.0, float(np.linalg.norm(d))
            c = Geom_Line(gp_Pnt(*map(float, e.points[0])), gp_Dir(*map(float, d / t1)))
            e.params = np.linspace(t0, t1, len(e.points))
        else:
            c, t0, t1 = _curve3(*e.spline), 0.0, 1.0
        ahead = t1 > t0
        ed = TopoDS_Edge()
        self.b.MakeEdge(ed, c, 1e-6)
        a, z = (self.vertex(e.start), self.vertex(e.end)) if ahead else (self.vertex(e.end), self.vertex(e.start))
        self.b.Add(ed, a.Oriented(TopAbs_FORWARD))
        self.b.Add(ed, z.Oriented(TopAbs_REVERSED))
        self.b.Range(ed, min(t0, t1), max(t0, t1))
        self.e[i] = (ed, min(t0, t1), max(t0, t1), ahead)
        return self.e[i]

    def _face(self, surface, loops, reverse: bool, pcurve):
        from OCP.TopAbs import TopAbs_FORWARD, TopAbs_REVERSED
        from OCP.TopLoc import TopLoc_Location
        from OCP.TopoDS import TopoDS, TopoDS_Face, TopoDS_Wire
        f = TopoDS_Face()
        self.b.MakeFace(f, surface, TopLoc_Location(), 1e-6)
        for loop in loops:
            w = TopoDS_Wire()
            self.b.MakeWire(w)
            for i, fwd in loop:
                ed, _, _, ahead = self.edge(i)
                if pcurve is not None:
                    c2, off = pcurve(i)
                    self.b.UpdateEdge(ed, c2, surface, TopLoc_Location(), off)
                along = (fwd == ahead) != reverse
                self.b.Add(w, ed.Oriented(TopAbs_FORWARD if along else TopAbs_REVERSED))
            w.Closed(True)
            self.b.Add(f, w)
        return TopoDS.Face_s(f.Reversed()) if reverse else f

    def exact_face(self, rid: int):
        s, sign = self.net.surf[rid], self.signs[rid]
        loops = self.en.loops(rid)
        if s.kind == "plane":
            surf, area = occ_surface(s, flip=sign < 0), Exact("plane", s.area, n=sign * s.n, d=sign * s.d)
            flats = [flat_coords(area, np.vstack([self._run(i, f)[:-1] for i, f in lp])) for lp in loops]
            self._check_outline(rid, flats)
            return self._face(surf, self._outer_first(loops, flats), False, None)
        surf = occ_surface(s)
        k = np.asarray(self.net.mesh.triangles_center)[self.net.lab == rid]
        mid = flat_coords(s, k)[:, 0]
        q = mid / s.r
        base = math.atan2(float(np.sin(q).mean()), float(np.cos(q).mean()))

        def layout(P):
            uv = flat_coords(s, P)
            a = uv[:, 0] / s.r
            uv[:, 0] = a - 2 * math.pi * round((float(a.mean()) - base) / (2 * math.pi))
            return uv
        flats = [layout(np.vstack([self._run(i, f)[:-1] for i, f in lp])) for lp in loops]
        self._check_outline(rid, [f * [s.r, 1] * [sign, 1] for f in flats])

        def pcurve(i):
            e = self.en.edges[i]
            uv = layout(e.points)
            t = np.asarray(e.params, float)
            if t[-1] < t[0]:
                t, uv = t[::-1], uv[::-1]
            x = (t - t[0]) / (t[-1] - t[0])
            kn, c = spline_through(x, uv, _arc_mm(e.points)[-1], 0.6)
            back = _eval(kn, c, x)
            off = float(np.linalg.norm((back - uv) * [s.r, 1], axis=1).max())
            return _curve2(t[0] + kn * (t[-1] - t[0]), c), max(1e-6, 2 * off)
        return self._face(surf, self._outer_first(loops, flats), sign < 0, pcurve)

    def patch_face(self, rid: int, patch: Patch):
        from .surfaces import _surface_from_poles
        s = patch.filled.surface
        surf = _surface_from_poles(s.poles, s.tu, s.tv, 3, 3)

        def pcurve(i):
            e = self.en.edges[i]
            kn, c = patch.pcurves[i]
            t = np.asarray(e.params, float)
            x = (t - t[0]) / (t[-1] - t[0])
            off = float(np.linalg.norm(s.at(_eval(kn, c, x)) - e.points, axis=1).max())
            if t[-1] < t[0]:
                kn, c, t = 1.0 - kn[::-1], c[::-1], t[::-1]
            return _curve2(t[0] + kn * (t[-1] - t[0]), c), max(1e-6, 2 * off)
        return self._face(surf, self.en.loops(rid), False, pcurve)

    def _run(self, i, fwd):
        P = self.en.edges[i].points
        return P if fwd else P[::-1]

    @staticmethod
    def _turn(q):
        n = np.roll(q, -1, axis=0)
        return float((q[:, 0] * n[:, 1] - n[:, 0] * q[:, 1]).sum()) / 2

    def _outer_first(self, loops, flats):
        order = sorted(range(len(loops)), key=lambda k: -abs(self._turn(flats[k])))
        return [loops[k] for k in order]

    def _check_outline(self, rid, flats):
        from shapely.geometry import Polygon
        order = sorted(range(len(flats)), key=lambda k: -abs(self._turn(flats[k])))
        outer, holes = Polygon(flats[order[0]]), [Polygon(flats[k]) for k in order[1:]]
        whole = Polygon(flats[order[0]], [flats[k] for k in order[1:]])
        if not (outer.is_valid and all(h.is_valid for h in holes) and whole.is_valid
                and self._turn(flats[order[0]]) > 0 and all(self._turn(flats[k]) < 0 for k in order[1:])):
            raise OutlineError(rid)


class OutlineError(Exception):
    """A fitted face whose outline crosses itself once its edges are exact."""


def to_solid(net: Net, en: EdgeNet, signs, patches: dict[int, Patch]):
    """(solid, {region: face}). Raises OutlineError for a face with a bad outline."""
    from OCP.BRepLib import BRepLib
    from OCP.TopoDS import TopoDS_Shell, TopoDS_Solid
    mk = _Builder(net, en, signs)
    faces = {}
    bad = []
    for rid, s in sorted(net.surf.items()):
        try:
            faces[rid] = mk.exact_face(rid) if s is not None else mk.patch_face(rid, patches[rid])
        except OutlineError:
            bad.append(rid)
    if bad:
        raise OutlineError(bad)
    shell, solid = TopoDS_Shell(), TopoDS_Solid()
    mk.b.MakeShell(shell)
    for f in faces.values():
        mk.b.Add(shell, f)
    shell.Closed(True)
    mk.b.MakeSolid(solid)
    mk.b.Add(solid, shell)
    BRepLib.SameParameter_s(solid, 1e-6, True)
    BRepLib.UpdateTolerances_s(solid, True)
    return solid, faces


def _undrawn(solid, faces) -> set[int]:
    """Regions whose finished face cannot be turned into triangles once the solid has
    been saved as STEP and opened again. The CAD engine's validity check passes such
    a face; a viewer or an STL export leaves it out. Opening a STEP file mends borders
    that meet at a sharp tip, and can break them, so the solid in memory says too little."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    def in_order(shape):
        out, ex = [], TopExp_Explorer(shape, TopAbs_FACE)
        while ex.More():
            out.append(TopoDS.Face_s(ex.Current()))
            ex.Next()
        return out
    with tempfile.TemporaryDirectory(prefix="reopen_") as tmp:
        path = str(Path(tmp, "solid.step"))
        writer, reader = STEPControl_Writer(), STEPControl_Reader()
        writer.Transfer(solid, STEPControl_AsIs)
        writer.Write(path)
        reader.ReadFile(path)
        reader.TransferRoots()
        opened = in_order(reader.OneShape())
    if len(opened) != len(faces):                   # a face went missing: nothing to match by
        opened = list(faces.values())
    out = set()
    for rid, face in zip(faces, opened):
        BRepMesh_IncrementalMesh(face, DRAW_MM, False, DRAW_RAD, False)
        if BRep_Tool.Triangulation_s(face, TopLoc_Location()) is None:
            out.add(rid)
    return out


def _stray(faces) -> list[int]:
    """Regions whose own drawing of a border leaves the shared border by more than
    OPEN_MM between the points it was held at. CAD calls the face valid and only
    loosens the tolerance there, which a STEP file does not carry."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    out = []
    for rid, face in faces.items():
        surface, ex, gap = BRepAdaptor_Surface(face), TopExp_Explorer(face, TopAbs_EDGE), 0.0
        while ex.More() and gap <= OPEN_MM:
            edge = TopoDS.Edge_s(ex.Current())
            ex.Next()
            if BRep_Tool.Tolerance_s(edge) <= OPEN_MM:
                continue
            curve, flat = BRepAdaptor_Curve(edge), BRepAdaptor_Curve2d(edge, face)
            for t in np.linspace(curve.FirstParameter(), curve.LastParameter(), 400):
                uv = flat.Value(t)
                gap = max(gap, curve.Value(t).Distance(surface.Value(uv.X(), uv.Y())))
        if gap > OPEN_MM:
            out.append(rid)
    return out


def _knotted_tips(net: Net, en: EdgeNet, patches, undrawn=()) -> list[tuple[int, int]]:
    """Tips where the two borders cross once more past the corner they share:
    (region, corner). The crossing is often a hair wide and CAD calls the face valid,
    but a program that turns it into triangles can leave the face out. An `undrawn`
    region with no such tip is given by its sharpest corner."""
    def leaving(rid, i, from_start):
        """The first stretch of a border away from its corner, on the face's layout."""
        e = en.edges[i]
        reach = min(0.98, TIP_LOOK_MM / max(_arc_mm(e.points)[-1], 1e-9))
        x = np.linspace(0, reach, 250) if from_start else np.linspace(1, 1 - reach, 250)
        if net.surf[rid] is None:
            return _eval(*patches[rid].pcurves[i], x)
        if e.kind == "drawn":
            P = _eval(*e.spline, x)
        else:
            s = _arc_mm(e.points)
            P = np.column_stack([np.interp(x * s[-1], s, e.points[:, k]) for k in range(3)])
        return flat_coords(net.surf[rid], P)

    def side(a, b, c):
        return (a[..., 0] - c[..., 0]) * (b[..., 1] - c[..., 1]) - (a[..., 1] - c[..., 1]) * (b[..., 0] - c[..., 0])

    out = []
    for rid in net.surf:
        found, sharpest = [], []
        for loop in en.loops(rid):
            for (i, fwd_i), (j, fwd_j) in zip(loop, loop[1:] + loop[:1]):
                a, b = leaving(rid, i, not fwd_i), leaving(rid, j, fwd_j)
                corner = en.edges[j].start if fwd_j else en.edges[j].end
                p, q, r, z = a[:-1, None], a[1:, None], b[None, :-1], b[None, 1:]
                hit = (side(p, q, r) * side(p, q, z) < 0) & (side(r, z, p) * side(r, z, q) < 0)
                hit[0, 0] = False                # the two first steps share the corner itself
                if hit.any():
                    found.append((rid, corner))
                u, v = a[TIP_STEP] - a[0], b[TIP_STEP] - b[0]
                sharpest.append((-(u @ v) / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-12), corner))
        if rid in undrawn and not found and sharpest:
            found = [(rid, min(sharpest)[1])]
        out += found
    return out


def _blunt(net: Net, en: EdgeNet, tips, tries: list) -> bool:
    """Give each sharp tip to a patch beside it, so the corner there is wide. A patch
    whose tip runs into a flat or round takes the bit of that round the tip instead.
    A tip that comes back near the same place moves more. True when anything changed."""
    changed = False
    C = np.asarray(net.mesh.triangles_center)
    adj = np.asarray(net.mesh.face_adjacency)
    for rid, c in tips:
        x = en.corners[c].pos
        again = sum(np.linalg.norm(x - y) < GROUND_NEAR_EDGES * net.edge_mm for y in tries)
        tries.append(x)
        close = np.linalg.norm(C - x, axis=1) < TIP_EDGES * (1 + again / 2) * net.edge_mm
        tip = close & (net.lab == rid)
        a, b = adj[tip[adj[:, 0]] != tip[adj[:, 1]]].T
        near = net.lab[np.where(tip[a], b, a)]
        near = near[near != rid]
        free = near[[net.surf[int(r)] is None for r in near]]
        if len(free) and (net.lab[~tip] == rid).any():
            ids, n = np.unique(free, return_counts=True)
            net.lab[tip] = ids[n.argmax()]
            changed = True
        elif len(near) and not len(free) and net.surf[rid] is None:
            net.lab[close & np.isin(net.lab, near)] = rid
            changed = True
    return changed


def _swallow(net: Net, rids, tries: list) -> set[int]:
    """Iron out these crumbs and give each to the patch it shares most border with.
    A crumb whose place had one in an earlier round takes in the ground around it
    first, a ring of triangles more each time: its rim is crumpled too. One with no
    patch beside it stays. Returns the regions that are gone."""
    adj = np.asarray(net.mesh.face_adjacency)
    F = np.asarray(net.mesh.faces)
    free = np.array([net.surf[int(r)] is None for r in net.lab])
    before, gone = list(tries), set()
    for rid in rids:
        if rid in gone:                                    # a crumb beside it took it along
            continue
        mask = net.lab == rid
        spot = np.asarray(net.mesh.triangles_center)[mask].mean(axis=0)
        tries.append(spot)
        rings = sum(np.linalg.norm(spot - x) < GROUND_NEAR_EDGES * net.edge_mm for x in before)
        for k in range(rings + CRUMB_RINGS):
            if k >= rings and is_disc(F[mask]):
                break
            mask = np.isin(F, F[mask]).any(axis=1) & free
        a, b = adj[mask[adj[:, 0]] != mask[adj[:, 1]]].T
        near = net.lab[np.where(mask[a], b, a)]
        near = near[[net.surf[int(r)] is None for r in near]]
        if not len(near):
            continue
        ids, n = np.unique(near, return_counts=True)
        inside = {int(r) for r in np.unique(net.lab[mask])}
        net.lab[mask] = rid
        iron(net, [rid])
        net.lab[mask] = ids[n.argmax()]
        for r in inside - set(np.unique(net.lab).tolist()):
            del net.surf[r], net.areas[r]
            gone.add(r)
    return gone


def _absorb(net: Net, rid: int, cap: float) -> bool:
    """Give a small patch to the neighbouring patch it fits best, if it fits one."""
    a, b = net.lab[np.asarray(net.mesh.face_adjacency)].T
    near = np.r_[b[(a == rid) & (b != rid)], a[(b == rid) & (a != rid)]]
    ids, shared = np.unique(near, return_counts=True)
    for r in ids[np.argsort(-shared)]:
        if net.surf[int(r)] is None:
            t = try_fill(net, np.isin(net.lab, (rid, r)), cap)
            if t is not None and t.ok:
                net.lab[net.lab == rid] = r
                net.surf.pop(rid)
                net.areas.pop(rid, None)
                return True
    return False


def _bad_faces(solid, faces) -> list[int]:
    """Regions whose finished face CAD would call broken."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    check = BRepCheck_Analyzer(solid)
    return [] if check.IsValid() else [r for r, f in faces.items() if not check.IsValid(f)]


def _cut(net: Net, trials, rids, cap: float, min_area: float, was=None) -> dict[int, Trial]:
    """Cut these patches in two, tidy up, and fit again whatever changed.

    One too small to be worth cutting goes to the patch next door instead."""
    was = net.lab.copy() if was is None else was
    farea = np.asarray(net.mesh.area_faces)
    for rid in rids:
        mask = net.lab == rid
        if not mask.any():
            continue
        small = float(farea[mask].sum()) < ABSORB_MIN_AREAS * min_area
        if small and _absorb(net, rid, cap):
            continue
        if int(mask.sum()) >= 12:
            split_region(net, rid)
    return _refit_changed(net, trials, cap, min_area, was)


def _refit_changed(net: Net, trials, cap: float, min_area: float, was=None) -> dict[int, Trial]:
    """Tidy the borders and fit every patch again whose faces are no longer those
    in `was` (by default the labels as they are on the way in).

    Small pieces that still cannot be laid flat are burrs in the scan: they are
    ironed out and go to the patch next door."""
    was = net.lab.copy() if was is None else was
    farea = np.asarray(net.mesh.area_faces)
    keep = trials
    for k in range(IRON_ROUNDS):
        # A patch that was fine keeps its border, or curing one would unsettle the rest.
        new = {r for r, s in net.surf.items() if s is None and r not in keep}
        new |= set(net.lab[was != net.lab].tolist())
        # A cut leaves a jagged border; its short hooks would tie knots later on.
        tidy(net, min_area, smooth=bool(keep) and k == 0, only=new if keep else None)
        diff = was != net.lab
        changed = set(was[diff].tolist()) | set(net.lab[diff].tolist())
        keep = {r: t for r, t in keep.items() if r not in changed and r in net.surf and net.surf[r] is None}
        missing = {r for r, s in net.surf.items() if s is None and r not in keep}
        keep.update(split_until_filled(net, cap, min_area, only=missing))
        was = net.lab.copy()
        burrs = [r for r, s in net.surf.items() if s is None and r not in keep
                 and float(farea[net.lab == r].sum()) < 2 * min_area]
        if not burrs:
            break
        iron(net, burrs)
        farea = np.asarray(net.mesh.area_faces)
    return keep


def _pull_corner(net: Net, en: EdgeNet, corner: int, X, plain: dict[int, np.ndarray]) -> bool:
    """Move a corner back to X, where two of its borders cross just short of it."""
    c = en.corners[corner]
    ids = [i for i, e in enumerate(en.edges) if corner in (e.start, e.end)]
    if any(en.edges[i].kind not in ("drawn", "free") for i in ids):
        return False
    surfs = [net.surf[r] for r in c.regions if net.surf[r] is not None]
    if surfs:
        X = _newton(X, [s for k, s in enumerate(surfs) if not any(s.same(o) for o in surfs[:k])] + c.cuts)
        if X is None:
            return False
    c.pos = np.asarray(X, float)
    for i in ids:
        e = en.edges[i]
        base = net.surf[e.left] or net.surf[e.right]
        P = plain[i] if base is None else flat_coords(base, np.vstack([plain[i], en.corners[e.start].pos,
                                                                       en.corners[e.end].pos]))
        p0, p1 = (en.corners[e.start].pos, en.corners[e.end].pos) if base is None else P[-2:]
        P = smooth_curve(P if base is None else P[:-2], p0, p1, len(plain[i]) - 1, knot_mm=TIED_KNOT_MM)
        P = P if base is None else from_flat(base, P)
        P[0], P[-1] = en.corners[e.start].pos, en.corners[e.end].pos
        plain[i] = e.points = P
    return True


def _flat_outline(s: Exact, en: EdgeNet, loops) -> list[np.ndarray]:
    """The borders of a flat or round in its own flat layout, one array per border."""
    out = []
    for loop in loops:
        runs = [en.edges[i].points if fwd else en.edges[i].points[::-1] for i, fwd in loop]
        flat = np.split(flat_coords(s, np.vstack(runs)), np.cumsum([len(P) for P in runs])[:-1])
        out += [q if fwd else q[::-1] for q, (_, fwd) in zip(flat, loop)]
    return out


def _runs_clean(loops, uv) -> bool:
    """True when no loop crosses itself or another one. `uv` lists the borders of
    all loops, one after the other."""
    from shapely import LinearRing
    rings, k = [], 0
    for loop in loops:
        run = [q if fwd else q[::-1] for q, (_, fwd) in zip(uv[k:k + len(loop)], loop)]
        k += len(loop)
        rings.append(LinearRing(np.vstack([q[:-1] for q in run])))
    return all(a.is_simple for a in rings) and not any(a.intersects(b) for j, a in enumerate(rings) for b in rings[:j])


def _where_loops_cross(loops, uv, P):
    """The border point where one of these loops crosses itself or another one."""
    from shapely import LineString, get_coordinates
    lines = [LineString(q) for q in uv]
    ends = np.vstack([q[[0, -1]] for q in uv])
    for a in range(len(lines)):
        for b in range(a):
            for X in get_coordinates(lines[a].intersection(lines[b])):
                if np.linalg.norm(ends - X, axis=1).min() > 1e-6:
                    return P[int(np.linalg.norm(np.vstack(uv) - X, axis=1).argmin())]
        if not lines[a].is_simple:
            return P[sum(len(q) for q in uv[:a]) + len(uv[a]) // 2]
    return None


def _thin_tails(en: EdgeNet, loop, uv, near: float, width: float):
    """Corners where two borders of a patch run side by side, closer than `width`,
    before they meet: (corner, the point where they part)."""
    from shapely import LineString, points
    for j in range(len(loop)):
        (a, fa), (b, fb) = loop[j - 1], loop[j]
        if a == b:
            continue
        qa, Pa = (uv[j - 1], en.edges[a].points) if not fa else (uv[j - 1][::-1], en.edges[a].points[::-1])
        qb, Pb = (uv[j], en.edges[b].points) if fb else (uv[j][::-1], en.edges[b].points[::-1])
        s = _arc_mm(Pa)
        k = s < min(near, s[-1] / 2)
        line = LineString(qb)
        close = line.distance(points(qa[k])) < width
        n = int(np.argmin(close)) if not close.all() else len(close)
        if n < 2 or s[n - 1] < 4 * width:
            continue
        at = np.interp(line.project(points(qa[n - 1])), _arc_mm(qb), np.arange(len(Pb)))
        far = np.array([np.interp(at, np.arange(len(Pb)), Pb[:, i]) for i in range(3)])
        yield en.edges[b].start if fb else en.edges[b].end, (Pa[n - 1] + far) / 2


def _untangle(net: Net, en: EdgeNet, trials, plain: dict[int, np.ndarray], pulled: dict[int, int],
              loose: set[int] | None = None) -> int:
    """Calm the borders of regions whose outline crosses itself.

    Where two surfaces meet at a shallow angle their crossing wanders, and near a
    corner two borders can then swap sides. Those borders go back to where the
    scan puts them (`plain`), then to a stiffer curve, and in the end they follow the
    scan's every bend, corners included. Two that run into each other just short of
    their corner leave a tail with nothing in it: the corner belongs where they meet.
    `pulled` counts how often each corner has moved, and the corners of the calmed
    borders join `loose`. Returns how many borders and corners changed."""
    from shapely import LineString, MultiPoint, Point, get_coordinates
    calm: dict[int, int] = {}
    home: set[int] = set()                   # corners put back where the scan turns
    before = sum(pulled.values())
    near = PULL_EDGES * net.edge_mm
    laid: dict[tuple[int, int], tuple] = {}

    def lay(net, trial, e):
        """One border on one patch's layout, worked out again only if it moved."""
        key = id(trial), id(e)
        if key not in laid or laid[key][0] is not e.points:
            laid[key] = e.points, border_uv(net, trial, e)
        return laid[key][1]

    for _ in range(UNTANGLE_PASSES):
        hit: set[int] = set()
        tails: dict[int, tuple] = {}
        for r, surf in net.surf.items():
            loops = en.loops(r)
            if surf is not None:
                uv = _flat_outline(surf, en, loops)
            elif r in trials and len(loops) == 1:
                uv = outline_uv(net, en, trials[r], loops[0], lay)
                for c, X in _thin_tails(en, loops[0], uv, near, TAIL_WIDTH_EDGES * net.edge_mm):
                    if c not in pulled:
                        tails[c] = X,
            else:
                continue
            border = [x for loop in loops for x in loop]
            if _runs_clean(loops, uv):
                continue
            ids = [i for i, _ in border]
            lines = [LineString(q) for q in uv]
            for a in range(len(ids)):
                if not lines[a].is_simple:
                    hit.add(ids[a])
                for b in range(a):
                    # Meeting in their shared corner is all they may do.
                    ends = MultiPoint(np.vstack([uv[a][[0, -1]], uv[b][[0, -1]]]))
                    cross = lines[a].intersection(lines[b]).difference(ends.buffer(1e-6))
                    if cross.is_empty:
                        continue
                    X = get_coordinates(cross)
                    ea, eb = en.edges[ids[a]], en.edges[ids[b]]
                    tail = None
                    for c in {ea.start, ea.end} & {eb.start, eb.end}:
                        far, P = np.zeros(len(X)), np.zeros((len(X), 3))
                        for e, q, line in ((ea, uv[a], lines[a]), (eb, uv[b], lines[b])):
                            at = np.interp([line.project(Point(x)) for x in X], _arc_mm(q), _arc_mm(e.points))
                            s = _arc_mm(e.points)
                            P += np.column_stack([np.interp(at, s, e.points[:, k]) for k in range(3)]) / 2
                            far = np.maximum(far, np.minimum(at if e.start == c else np.inf,
                                                             s[-1] - at if e.end == c else np.inf))
                        if far.max() < near and pulled.get(c, 0) < 3:
                            tail = c, P[int(far.argmax())]
                    if tail:
                        tails[tail[0]] = tail[1], ids[a], ids[b]
                    else:
                        hit.update((ids[a], ids[b]))
        moved = False
        for c, (X, *pair) in tails.items():
            pulled[c] = pulled.get(c, 0) + 1
            if _pull_corner(net, en, c, X, plain):
                moved = True
            else:
                hit.update(pair)
        hit = {i for i in hit if en.edges[i].kind in ("drawn", "free") and calm.get(i, 0) < 3}
        if not hit and not moved:
            break
        for i in hit:
            calm[i] = calm.get(i, 0) + 1
            e = en.edges[i]
            if loose is not None:
                loose.update((e.start, e.end))
            if calm[i] == 3:
                for c in {e.start, e.end} - home:
                    home.add(c)
                    _pull_corner(net, en, c, np.asarray(net.mesh.vertices)[en.corners[c].vertex], plain)
                plain[i] = closer(net, en, e, len(plain[i]) - 1)
            e.points = stiffer(net, e, plain[i]) if calm[i] == 2 else plain[i]
    return len(calm) + sum(pulled.values()) - before


def shape_edges(net: Net, en: EdgeNet, trials, signs, scan: ScanSurface, slack, calm=()) -> dict[int, Trial]:
    """Give every border its final curve and slope. Returns the refitted trials."""
    for _ in range(2):
        classify(net, en, trials, signs, scan)
        trials = {r: refit(net, t, crease_points(net, en, r)) for r, t in trials.items()}
    reach = 4.0 * net.tol + net.edge_mm
    refine_corners(net, en, trials, signs, scan, reach, calm)
    draw_edges(net, en, _sizes(net), slack)
    if not en.demote:
        plain = {i: e.points.copy() for i, e in enumerate(en.edges)}
        refine_curves(net, en, trials, signs, scan, reach, calm)
        pulled: dict[int, int] = {}
        loose: set[int] = set()
        for k in range(JOINT_PASSES):
            changed = _untangle(net, en, trials, plain, pulled, loose if k else None)
            # Turning the borders into their corners' slopes can tie a new knot.
            plain = {i: e.points.copy() for i, e in enumerate(en.edges)}
            if not changed and any(e.spline for e in en.edges):
                break
            set_joints(net, en, trials, signs, scan, loose)
        net.log["corners_pulled"] = len(pulled)
    return trials


def build(net: Net, areas: list[dict], *, cap: float, min_area: float):
    """Net of regions -> (solid, final net, edge net, patches, faces)."""
    slack = fold_slack(areas)
    scan = ScanSurface(net)
    cuts = half_shells(net)
    en = settle(net, cuts, slack)
    recut(net, max(PATCH_MM, PATCH_EDGES * net.edge_mm), min_area)
    tidy(net, min_area, smooth=True)
    trials = join_patches(net, _refit_changed(net, {}, cap, min_area), cap, min_area)
    en = settle(net, cuts, slack)
    signs = {r: outward_sign(net, r) for r, s in net.surf.items() if s is not None}
    classify(net, en, trials, signs, scan)
    pairs = {(x, y) for e in en.edges if e.kind == "drawn" and e.angle_deg <= PULL_BACK_DEG
             for x, y in ((e.left, e.right), (e.right, e.left)) if net.surf[x] is not None}
    was = net.lab.copy()
    pull_back(net, pairs, scan)
    trials = _refit_changed(net, trials, cap, min_area, was)
    return _rounds(net, trials, scan, cuts, slack, cap=cap, min_area=min_area)


def _rounds(net: Net, trials, scan: ScanSurface, cuts, slack, *, cap: float, min_area: float, calm=()):
    """Fill, cure what failed, and fill again until the patches close."""
    cache: dict[str, object] = {}
    good: list[tuple] = []
    refined, failed = 0, {}
    calm = list(calm)                    # trouble spots: borders there follow the scan
    worn: list[np.ndarray] = []          # and where that was not enough
    stuck, fewest, idle, turn = {}, math.inf, 0, 0
    failing: dict[int, int] = {}         # rounds in a row each patch has failed
    closed: list[tuple] = []             # (weak faces and sharp tips left, a finished solid)
    blunted: list[np.ndarray] = []
    crumbs: list[np.ndarray] = []
    while turn < MAX_ROUNDS and idle < (TIP_IDLE if closed else IDLE_ROUNDS):
        turn += 1
        en = settle(net, cuts, slack)
        if any(s is None and r not in trials for r, s in net.surf.items()):
            trials = _refit_changed(net, trials, cap, min_area)
            en = settle(net, cuts, slack)
        scan.forget()
        signs = {r: outward_sign(net, r) for r, s in net.surf.items() if s is not None}
        trials = shape_edges(net, en, trials, signs, scan, slack, calm)
        if en.demote:
            _free(net, en.demote)
            continue
        patches, failed = fill_all(net, en, trials, cap, cache, calm)
        off = [r for r, p in patches.items() if p.p95 > net.tol]
        net.log.setdefault("rounds", []).append(
            {"patches": len(patches) + len(failed), "failed": len(failed), "off_scan": len(off)})
        if not failed:
            miss = sum(trials[r].area * (patches[r].p95 - net.tol) for r in off)
            good.append((miss, len(good), net.copy(), en, signs, patches, trials))
        # Tied to its borders a patch is stiffer than it was on its own. One that
        # now misses the scan is cut, never loosened.
        again = [r for r in off if trials[r].area > REFINE_MIN_AREAS * min_area] if refined < REFINE_ROUNDS else []
        stuck = dict(failed)
        if failed:
            idle = 0 if len(failed) < fewest else idle + 1
            fewest = min(fewest, len(failed))
        if failed or again:
            refined += bool(again)
            was = net.lab.copy()
            # Where a patch reaches nearly all the way round a neighbour, its borders
            # run into each other across the neck. It is cut there.
            necks = {r for r, x in failed.items() if x.where is not None and "patch outline crosses" in str(x)
                     and cut_neck(net, r, x.where)}
            failed = {r: x for r, x in failed.items() if r not in necks}
            # A crumb that cannot be filled is a burr; smoothing round it only feeds it.
            farea = np.asarray(net.mesh.area_faces)
            small = [r for r in failed if net.surf[r] is None
                     and farea[net.lab == r].sum() < CRUMB_AREAS * min_area]
            gone = _swallow(net, small, crumbs) if small else set()
            trials = {r: x for r, x in trials.items() if r not in gone}
            failed = {r: x for r, x in failed.items() if r not in gone}
            # One that has failed round after round, each time somewhere else, asks too
            # much of a single surface, whatever is done to its borders.
            failing = {r: failing.get(r, 0) + 1 for r in failed}
            tired = [r for r, n in failing.items() if n >= TIRED_ROUNDS and net.surf[r] is None]
            failing = {r: n for r, n in failing.items() if r not in tired}
            failed = {r: x for r, x in failed.items() if r not in tired}
            # A knot in one corner stays in that corner however the patch is cut,
            # so the first answer to it is a calmer border there.
            spots = {r: x.where for r, x in failed.items() if x.where is not None
                     and not any(np.linalg.norm(x.where - c) < CALM_NEW_MM for c in calm)}
            calm += spots.values()
            # Trouble that comes back in the same place is in the scan, not in the
            # cut: the ground there is crumpled or torn. It is smoothed, only there,
            # and wider and harder each time trouble is still about.
            rough = {r: x.where for r, x in failed.items() if r not in spots and x.where is not None}
            tries = [sum(np.linalg.norm(x - c) < GROUND_NEAR_EDGES * net.edge_mm for c in worn)
                     for x in rough.values()]
            worn += rough.values()
            wider = [GROUND_WIDER[min(k, len(GROUND_WIDER) - 1)] for k in tries]
            moved, came = smooth_ground(net, rough.values(), wider)
            for r in moved:
                trials.pop(r, None)
            was = np.where(came < 0, net.lab, was[came])     # closing a tunnel adds and drops faces
            torn = [r for r in failed if r not in spots and r not in rough and net.surf[r] is None]
            trials = _cut(net, trials, torn + tired + again, cap, min_area, was)
            continue
        # More cuts do not always help; the closest round is the one to keep.
        idle = 0                         # every patch closed: whatever opens next is new trouble
        bad: set[int] = set()
        broken: list[int] = []
        tips, loose = None, []
        for _, _, was, en, signs, patches, fits in sorted(good, key=lambda g: g[:2]):
            try:
                solid, faces = to_solid(was, en, signs, patches)
                was.log = net.log
                broken = _bad_faces(solid, faces)
                if not broken:
                    loose = _stray({r: faces[r] for r in patches})
                    undrawn = _undrawn(solid, faces)
                    tips = _knotted_tips(was, en, patches, undrawn)
                    closed.append(((len(undrawn | set(loose)), len(tips)), len(closed),
                                   (solid, was.copy(), en, patches, faces)))
                net = scan.net = was
                trials = fits
                break
            except OutlineError as exc:
                bad |= {was.surf[r].area for r in exc.args[0]}
        good.clear()
        if tips is not None:
            before = net.lab.copy()
            if len(closed) > TIP_ROUNDS or not (_blunt(net, en, tips, blunted) or loose):
                break
            trials = _cut(net, trials, loose, cap, min_area, before)
            continue
        if broken:
            failed = {r: FillError("its finished face is not valid") for r in broken if net.surf[r] is None}
            calm += [patches[r].filled.turn_at for r in failed if patches[r].fold_mm2 > 0]
            bad = {net.surf[r].area for r in broken if net.surf[r] is not None}
            trials = _cut(net, trials, list(failed), cap, min_area)
        _free(net, {a: "its outline crosses itself once its edges are exact" for a in bad})
    if closed:
        left, _, got = min(closed, key=lambda c: c[:2])
        net.log["weak_faces_left"], net.log["sharp_tips_left"] = left
        got[1].log = net.log
        return got
    raise AssemblyError(_still_open(net, stuck, turn))


def _still_open(net: Net, stuck: dict[int, FillError], turns: int) -> str:
    """What stopped the solid, and where to look in the scan."""
    text = f"the curved patches did not settle after {turns} rounds"
    if not stuck:
        return text
    places: list[np.ndarray] = []
    C = np.asarray(net.mesh.triangles_center)
    for rid, x in stuck.items():
        where = x.where
        if where is None and (net.lab == rid).any():
            where = C[net.lab == rid].mean(axis=0)
        if where is not None and all(np.linalg.norm(where - p) > PLACE_MM for p in places):
            places.append(where)
    text += (f"; {len(stuck)} of {len(net.region_ids())} faces still fail ("
             + "; ".join(sorted({re.sub(r"[0-9.]+ mm", "a little", str(x)) for x in stuck.values()})[:4]) + ")")
    if places:
        text += (". Look for torn or crumpled scan near (x, y, z in mm): "
                 + ", ".join("(" + ", ".join(f"{v:.0f}" for v in p) + ")" for p in places[:12])
                 + (f" and {len(places) - 12} more" if len(places) > 12 else ""))
    return text
