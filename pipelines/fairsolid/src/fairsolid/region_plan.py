"""Cut and join the freeform regions so each one is a single fillable patch.

Stage 30 cuts curved areas into charts that stay within 30 degrees of one
plane, because its patch is a height over that plane. The boundary fill can
fold, so charts are joined again wherever one stiff surface still describes
both, which removes the joint altogether. A real crease fails that test and
stays a joint. The other way round, a region that is not a plain disc (a ring
round a boss) or that one stiff surface misses is cut in two until it fits.

Rounds that go most of the way round are cut into two half shells here, so
every face has a simple outline; the halves are merged back in the solid.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, replace

import numpy as np

from .label_net import Exact, Net, components
from .patch_fill import FillError, Filled, Unrolled, fill, unroll

# A round covering more of the turn than this is cut into half shells.
HALF_SHELL_TURN = 0.55

MAX_CUTS = 6
# Fresh patches: how far a face may be from its seed (share of the patch size),
# how often seeds are moved to the middle of their patch, and the turn between
# neighbouring faces that starts to count, and counts in full, as distance.
SEED_REACH = 0.7
RECUT_ROUNDS = 4
TURN_FREE_DEG = 12.0
TURN_FULL_DEG = 25.0
# Two patches are joined only into a shape at least this compact. A rim of
# triangle edges zigzags; RIM_STRAIGHT is its length once smoothed.
JOIN_COMPACT = 0.5
RIM_STRAIGHT = 0.85

# The scan rounds off every real edge, so points this near a border (in scan
# edge lengths) count for little; the border itself holds the surface there.
RIM_FACES = 1.5
RIM_WEIGHT = 0.02


@dataclass
class Trial:
    flat: Unrolled
    verts: np.ndarray                    # scan vertex numbers behind flat.V
    filled: Filled
    area: float
    p95: float
    ok: bool


# Where a smooth border may sit on a flat or round: the averaged scan must lean
# less than this and lie this close (in tolerances). Searched this far back, mm.
LEAN_OK_DEG = 2.5
HEIGHT_OK_TOL = 0.4
PULL_BACK_MM = 5.0
# How far to either side of a narrow neck its two ends are looked for, in scan edges.
NECK_REACH_EDGES = (1.0, 1.5, 2.0, 3.0, 4.5)
NECK_NEXT_EDGES = 2.5
NECK_TRIES = 60
# A region whose normals add up to less than this share of its area is folded double.
FOLDED_DOUBLE = 0.5
# Crumpled ground is smoothed this many scan edges round a spot, in this many sweeps.
GROUND_EDGES = 4.0
GROUND_SWEEPS = 10


def piece(mesh, face_mask) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    F = np.asarray(mesh.faces)[face_mask]
    vid, inv = np.unique(F, return_inverse=True)
    return vid, np.asarray(mesh.vertices)[vid], inv.reshape(F.shape)


def is_disc(F) -> bool:
    """One border loop, no holes, no handles (V - E + F = 1)."""
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    uq, n = np.unique(e, axis=0, return_counts=True)
    if len(np.unique(F)) - len(uq) + len(F) != 1:
        return False
    rim = uq[n == 1]
    return bool(len(rim)) and bool((np.unique(rim, return_counts=True)[1] == 2).all())


def vertex_weights(mesh, vid, F) -> np.ndarray:
    V = np.asarray(mesh.vertices)[vid]
    a = np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1) / 6.0
    return np.bincount(F.ravel(), np.repeat(a, 3), len(vid))


def inner_weights(w, off_border, edge_mm: float) -> np.ndarray:
    return w * np.clip((off_border / (RIM_FACES * edge_mm)) ** 2, RIM_WEIGHT, 1.0)


def on_rim(F, n: int) -> np.ndarray:
    """Which of a piece's n points lie on its border."""
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    uq, k = np.unique(e, axis=0, return_counts=True)
    out = np.zeros(n, bool)
    out[uq[k == 1]] = True
    return out


def rim_distance(V, F) -> np.ndarray:
    """Distance of each vertex from the piece's own rim."""
    from scipy.spatial import cKDTree
    return cKDTree(V[on_rim(F, len(V))]).query(V)[0]


def refit(net: Net, trial: Trial, crease_points) -> Trial:
    """The trial surface again, now that it is known which borders are real edges:
    right up to a smooth border the scan is trusted in full."""
    from scipy.spatial import cKDTree
    w = vertex_weights(net.mesh, trial.verts, trial.flat.F)
    if len(crease_points):
        w = inner_weights(w, cKDTree(crease_points).query(trial.flat.V)[0], net.edge_mm)
    try:
        got = fill(trial.flat, trial.flat.V, w, area=trial.area)
    except FillError:
        return trial
    return replace(trial, filled=got)


def judge(P, w, res, tol: float, cap: float) -> float:
    """Stage 30's pass check: the 95% distance with scan texture smoothed out."""
    from .stages.s30_fit import pass_check
    return float(pass_check(P, w, res, tol=tol, cap=cap)["stats"]["p95_mm"])


def try_fill(net: Net, mask, cap: float) -> Trial | None:
    """One stiff surface over these faces with nothing holding its border, or None."""
    vid, V, F = piece(net.mesh, mask)
    if not is_disc(F):
        return None
    try:
        flat = unroll(V, F)
        area = float(np.asarray(net.mesh.area_faces)[mask].sum())
        d = rim_distance(V, F)
        w = inner_weights(vertex_weights(net.mesh, vid, F), d, net.edge_mm)
        got = fill(flat, V, w, area=area)
    except FillError:
        return None
    k = d > net.edge_mm
    if k.sum() < 9:
        k[:] = True
    p95 = judge(V[k], w[k], got.residual[k], net.tol, cap)
    return Trial(flat, vid, got, area, p95, p95 <= net.tol)


def _compact(P, F) -> float:
    """1 for a disc, 0.79 for a square, towards 0 for a hook or a sliver."""
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    uq, n = np.unique(e, axis=0, return_counts=True)
    rim = uq[n == 1]
    around = float(np.linalg.norm(P[rim[:, 0]] - P[rim[:, 1]], axis=1).sum()) * RIM_STRAIGHT
    area = float(np.linalg.norm(np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]), axis=1).sum()) / 2
    return 4 * math.pi * area / max(around ** 2, 1e-12)


def half_shells(net: Net) -> dict[tuple[int, int], Exact]:
    """Cut nearly full rounds in two along their axis. Returns the cutting plane
    of each new pair of halves."""
    cuts: dict[tuple[int, int], Exact] = {}
    C = np.asarray(net.mesh.triangles_center)
    adj = np.asarray(net.mesh.face_adjacency)
    for rid in list(net.surf):
        s = net.surf[rid]
        if s is None or s.kind != "round":
            continue
        k = np.flatnonzero(net.lab == rid)
        u = np.cross(s.a, np.eye(3)[int(np.argmin(np.abs(s.a)))])
        u /= np.linalg.norm(u)
        v = np.cross(s.a, u)
        rel = C[k] - s.p
        th = np.mod(np.arctan2(rel @ v, rel @ u), 2 * math.pi)
        q = np.sort(th)
        gaps = np.diff(np.r_[q, q[0] + 2 * math.pi])
        i = int(np.argmax(gaps))
        if 1.0 - gaps[i] / (2 * math.pi) < HALF_SHELL_TURN:
            continue
        # The cut goes through the axis, so it leaves no sliver at an open side.
        mid = q[i] + gaps[i] / 2
        n = -math.sin(mid) * u + math.cos(mid) * v
        plane = Exact("plane", -1 - rid, n=n, d=float(s.p @ n))
        other = net.new_id()
        net.surf[other], net.areas[other] = s, list(net.areas[rid])
        net.lab[k[C[k] @ n > plane.d]] = other
        both = [rid, other]
        for r in list(both):
            comp = components(net.lab == r, adj)
            for c in range(1, comp.max() + 1):
                new = net.new_id()
                net.surf[new], net.areas[new] = s, list(net.areas[rid])
                net.lab[comp == c] = new
                both.append(new)
        for a in both:
            for b in both:
                if a < b:
                    cuts[(a, b)] = plane
    return cuts


def _across_hole(F) -> tuple[int, int] | None:
    """Two faces on opposite sides of the smallest hole in a region, if it has one."""
    half = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    n = int(F.max()) + 1
    out = half[~np.isin(half @ [n, 1], half @ [1, n])]
    if len(np.unique(out[:, 0])) < len(out):
        return None                         # rims that touch: there is no telling them apart
    nxt = dict(out.tolist())
    rims = []
    while nxt:
        a, b = nxt.popitem()
        rim = [a]
        while b != rim[0]:
            rim.append(b)
            b = nxt.pop(b)
        rims.append(rim)
    if len(rims) < 2:
        return None
    rim = min(rims, key=len)
    at = [int(np.flatnonzero((F == v).any(1))[0]) for v in (rim[0], rim[len(rim) // 2])]
    return (at[0], at[1]) if at[0] != at[1] else None


def _pieces(edges) -> int:
    """How many separate chains these edges form."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    if len(edges) == 0:
        return 0
    v, e = np.unique(edges, return_inverse=True)
    e = e.reshape(-1, 2)
    return int(connected_components(coo_matrix((np.ones(len(e)), e.T), shape=(len(v),) * 2), directed=False)[0])


def _across_neck(G, C, F, spot, edge_mm: float) -> tuple[int, int] | None:
    """Two faces on either side of the narrow place at `spot`, or None if the piece
    is not narrow there. `G` holds the distances between touching faces."""
    from scipy.sparse.csgraph import connected_components, dijkstra
    side = np.sort(F[:, [[0, 1], [1, 2], [2, 0]]], axis=2).reshape(-1, 2)
    _, back, n = np.unique(side, axis=0, return_inverse=True, return_counts=True)
    rim = (n[back.ravel()] == 1).reshape(-1, 3)
    side = side.reshape(-1, 3, 2)
    # The spot comes from a smoothed outline, so the neck can be a little way off.
    # The narrowest one near it is the one to cut.
    off = np.linalg.norm(C - spot, axis=1)
    here = np.argsort(off)[:NECK_TRIES]
    here = here[off[here] < max(NECK_NEXT_EDGES * edge_mm, 1.01 * off.min())]
    away = np.atleast_2d(dijkstra(G, indices=here, limit=(max(NECK_REACH_EDGES) + 1.5) * edge_mm))
    for wide in NECK_REACH_EDGES:
        for d in away:
            near = d <= wide * edge_mm
            ring = np.flatnonzero((d <= (wide + 1.5) * edge_mm) & ~near)
            # Narrow means that two separate stretches of the border come this close.
            if len(ring) < 2 or _pieces(side[near][rim[near]]) < 2:
                continue
            n, own = connected_components(G[ring][:, ring], directed=False)
            size = np.bincount(own, minlength=n)
            big = np.argsort(-size)[:2]
            if n >= 2 and size[big[1]] >= 4:
                return tuple(int(ring[own == b][d[ring[own == b]].argmax()]) for b in big)
    return None


def _over_an_edge(G, N, area) -> np.ndarray | None:
    """The faces on one side of a region that is folded double, such as both sides
    of a loose flap of scan. None if it is not."""
    from scipy.sparse.csgraph import connected_components
    if float(np.linalg.norm(area @ N)) > FOLDED_DOUBLE * float(area.sum()):
        return None
    side = N @ np.linalg.eigh((N * area[:, None]).T @ N)[1][:, -1] > 0
    for one in (True, False):                # specks on the wrong side change sides
        k = np.flatnonzero(side == one)
        n, own = connected_components(G[k][:, k], directed=False)
        size = np.bincount(own, area[k], n)
        side[k[size[own] < size.max(initial=0)]] = not one
    big = float(area[side].sum() / area.sum())
    return side if 0.15 < big < 0.85 else None


def split_region(net: Net, rid: int, at=None) -> list[int]:
    """Cut a freeform region in two across its longest way, measured along the scan.
    A region folded double over a thin edge is cut along that edge instead.

    Every face goes to the nearer of two faces, so both halves hang together; a
    straight cut through rough ground leaves loose crumbs. The two are the ones
    furthest apart, or, in a region with a hole, two on opposite sides of its
    smallest hole: the cut then runs through the hole and opens it. With `at`, the
    cut runs through the narrow neck at that spot; if there is none, nothing is cut."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    k = np.flatnonzero(net.lab == rid)
    pos = np.full(len(net.lab), -1)
    pos[k] = np.arange(len(k))
    adj = pos[np.asarray(net.mesh.face_adjacency)]
    a, b = adj[(adj >= 0).all(1)].T
    C = np.asarray(net.mesh.triangles_center)[k]
    d = np.maximum(np.linalg.norm(C[a] - C[b], axis=1), 1e-9)
    G = coo_matrix((np.r_[d, d], (np.r_[a, b], np.r_[b, a])), shape=(len(k), len(k))).tocsr()
    out = [rid]
    neck = None if at is None else _across_neck(G, C, np.asarray(net.mesh.faces)[k], at, net.edge_mm)
    if at is not None and neck is None:
        return out
    far = dijkstra(G, indices=0)
    two_sided = _over_an_edge(G, net.normals[k], np.asarray(net.mesh.area_faces)[k]) if neck is None else None
    if np.isinf(far).any():                 # already in pieces: those are the cut
        part = np.isinf(far)
    elif two_sided is not None:
        part = two_sided
    else:
        ends = neck or _across_hole(np.asarray(net.mesh.faces)[k])
        one = dijkstra(G, indices=int(np.argmax(far)) if ends is None else ends[0])
        two = dijkstra(G, indices=int(np.argmax(one)) if ends is None else ends[1])
        part = two < one
    new = net.new_id()
    net.surf[new], net.areas[new] = None, list(net.areas[rid])
    net.lab[k[part]] = new
    out.append(new)
    return out


def cut_neck(net: Net, rid: int, at) -> bool:
    """Cut a patch whose outline is knotted at `at`: through its own narrow neck
    there, or else through that of the neighbour whose tongue reaches into it."""
    C = np.asarray(net.mesh.triangles_center)
    close = np.unique(net.lab[np.linalg.norm(C - at, axis=1) < NECK_NEXT_EDGES * net.edge_mm]).tolist()
    return any(len(split_region(net, r, at)) > 1 for r in [rid] + [r for r in close if r != rid]
               if net.surf.get(r, 0) is None)


def iron(net: Net, rids) -> int:
    """Flatten the burrs and bubbles in these small freeform regions: (how many).

    A scan of a casting has crumpled bits a few triangles wide, hanging on by a
    short rim. No smooth patch can cover one, and cutting it only makes smaller
    crumbs. Its points are drawn tight across their rim like a soap film; the
    grade is still taken against the scan as it came."""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import splu
    V = np.asarray(net.mesh.vertices, float).copy()
    done, area, move = 0, 0.0, 0.0
    for rid in rids:
        mask = net.lab == rid
        vid, P, F = piece(net.mesh, mask)
        if not is_disc(F):
            continue
        rim = on_rim(F, len(vid))
        if rim.all():
            continue
        e = np.unique(np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1), axis=0)
        i, j = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]]
        A = coo_matrix((np.ones(len(i)), (i, j)), shape=(len(vid),) * 2).tocsr()
        L = (diags(np.asarray(A.sum(1)).ravel()) - A).tocsr()
        Q = P.copy()
        Q[~rim] = splu(L[~rim][:, ~rim].tocsc()).solve(-(L[~rim][:, rim] @ P[rim]))
        V[vid] = Q
        done += 1
        area += float(np.asarray(net.mesh.area_faces)[mask].sum())
        move = max(move, float(np.linalg.norm(Q - P, axis=1).max()))
    if done:
        net.reshape(V)
        was = net.log.get("burrs_flattened", {"count": 0, "area_mm2": 0.0, "farthest_mm": 0.0})
        net.log["burrs_flattened"] = {"count": was["count"] + done, "area_mm2": round(was["area_mm2"] + area, 1),
                                      "farthest_mm": round(max(was["farthest_mm"], move), 2)}
    return done


def smooth_ground(net: Net, spots, wider=None) -> tuple[set[int], np.ndarray]:
    """Smooth the scan within a few triangles of each spot, and give that ground to
    one patch, so no corner is left on it. A flat or round gives up the little bit
    it has there; the rest of it is not touched. `wider` stretches the ground round
    each spot, and smooths it as much more. Returns the freeform regions whose
    ground moved, and for each face the number it had before (-1 for a new one)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    spots = list(spots)
    if not spots:
        return set(), np.arange(len(net.lab))
    m = net.mesh
    F, E = np.asarray(m.faces), np.asarray(m.edges_unique)
    V0 = np.asarray(m.vertices, float)
    V = V0.copy()
    i, j = np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]]
    d = np.tile(np.asarray(m.edges_unique_length), 2)
    G = coo_matrix((d, (i, j)), shape=(len(V),) * 2).tocsr()
    A = coo_matrix((np.ones(len(i)), (i, j)), shape=G.shape).tocsr()
    many = np.maximum(np.asarray(A.sum(1)).ravel(), 1)
    patches = [r for r, s in net.surf.items() if s is None]
    moved: set[int] = set()
    ground = np.zeros(len(F), bool)
    for at, grow in zip(net.points_near(spots), wider or [1.0] * len(spots)):
        room = GROUND_EDGES * net.edge_mm * grow
        away = dijkstra(G, indices=at, limit=room)
        inside = (away[F] < 0.6 * room).all(1)
        ids, n = np.unique(net.lab[inside & np.isin(net.lab, patches)], return_counts=True)
        if len(ids):
            moved |= set(net.lab[inside].tolist())
            net.lab[inside] = ids[n.argmax()]
            ground |= inside
        held = np.zeros(len(V), bool)
        held[F[~np.isin(net.lab, patches)]] = True
        pull = np.where(held, 0.0, np.clip(1.5 * (1 - away / room), 0, 1))
        k = np.flatnonzero(pull > 0)
        for _ in range(int(GROUND_SWEEPS * grow ** 2)):
            V[k] += pull[k, None] * ((A[k] @ V) / many[k, None] - V[k])
        moved |= set(net.lab[(pull[F] > 0).any(1)].tolist())
    far = float(np.linalg.norm(V - V0, axis=1).max())
    old = net.log.get("ground_smoothed", {"count": 0, "area_mm2": 0.0, "farthest_mm": 0.0})
    net.log["ground_smoothed"] = {
        "count": old["count"] + len(spots),
        "at_mm": old.get("at_mm", []) + [np.round(x, 1).tolist() for x in spots],
        "area_mm2": round(old["area_mm2"] + float(np.asarray(m.area_faces)[ground].sum()), 1),
        "farthest_mm": round(max(old["farthest_mm"], far), 2)}
    net.reshape(V)
    moved = {r for r in moved if net.surf.get(r, 0) is None}
    changed, came = net.mend(spots, V0)
    return moved | changed, came


def pull_back(net: Net, smooth_pairs: set[tuple[int, int]], scan) -> set[int]:
    """Move smooth borders back onto the part of a flat or round that is really flat
    or round. Stage 30 lets an area run on until the scan is a tolerance away,
    and by then the scan already leans; a patch made tangent there would kink.
    `smooth_pairs` are (exact region, freeform region). Returns the grown ones."""
    m = net.mesh
    adj = np.asarray(m.face_adjacency)
    ab = np.vstack([adj, adj[:, ::-1]])
    C = np.asarray(m.triangles_center)
    cos_ok = math.cos(math.radians(LEAN_OK_DEG))
    grown: set[int] = set()
    known: dict[int, bool] = {}
    for _ in range(max(1, int(PULL_BACK_MM / (0.5 * net.edge_mm)))):
        la, lb = net.lab[ab[:, 0]], net.lab[ab[:, 1]]
        moved = False
        front: dict[int, dict[int, int]] = {}
        for i in np.flatnonzero(la != lb):
            ex, fr = int(la[i]), int(lb[i])
            if (ex, fr) in smooth_pairs:
                front.setdefault(ex, {}).setdefault(int(ab[i, 0]), fr)
        for ex, faces in front.items():
            s = net.surf[ex]
            new = [f for f in faces if f not in known]
            if new:
                q, n, _ = scan.at(C[new], {ex} | {b for a, b in smooth_pairs if a == ex})
                off = (np.abs(s.signed(q)) > HEIGHT_OK_TOL * net.tol) | \
                    (np.abs(np.einsum("ij,ij->i", s.normals(q), n)) < cos_ok)
                known.update(zip(new, off.tolist()))
            go = [f for f in faces if known[f]]
            if len(go) >= int((net.lab == ex).sum()) - 12:
                continue
            for f in go:
                net.lab[f] = faces[f]
                grown.add(faces[f])
                moved = True
        if not moved:
            break
    return grown


def _sharp(N, a, b) -> np.ndarray:
    """0 where faces a and b lie smoothly side by side, up to 1 across a real edge."""
    turn = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", N[a], N[b]), -1, 1)))
    return np.clip((turn - TURN_FREE_DEG) / TURN_FULL_DEG, 0, 1)


def recut(net: Net, size: float, min_area: float = 0.0) -> int:
    """Cut all curved ground afresh into compact patches about `size` mm across.

    Stage 30's charts grow face by face until they no longer fit, so they come
    out ragged, with necks and hooks no single surface can be tied to. Here every
    face goes to the nearest of a set of evenly spread seeds, measured along the
    scan, and crossing a sharp turn counts as a long way, so real edges still end
    up between patches. On a coarse or noisy scan a sharp turn can also ring a
    face or two; a patch under `min_area` gives its faces to the ones round it.
    Returns the number of patches."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components, dijkstra
    free = np.isin(net.lab, [r for r, s in net.surf.items() if s is None])
    k = np.flatnonzero(free)
    if len(k) == 0:
        return 0
    pos = np.full(len(free), -1)
    pos[k] = np.arange(len(k))
    adj = pos[np.asarray(net.mesh.face_adjacency)]
    adj = adj[(adj >= 0).all(1)]
    C = np.asarray(net.mesh.triangles_center)[k]
    a, b = adj.T
    cost = np.linalg.norm(C[a] - C[b], axis=1) + size * _sharp(net.normals[k], a, b)
    G = coo_matrix((np.r_[cost, cost], (np.r_[a, b], np.r_[b, a])), shape=(len(k), len(k))).tocsr()

    # Seeds: the farthest face from all seeds so far, until none is far.
    far = np.full(len(k), np.inf)
    seeds: list[int] = []
    while far.max() > SEED_REACH * size:
        new = int(np.argmax(far))
        seeds.append(new)
        d = dijkstra(G, indices=new, limit=SEED_REACH * size * 1.01)
        far = np.minimum(far, d)
    area = np.asarray(net.mesh.area_faces)[k]
    piece = connected_components(G, directed=False)[1]

    def share_out(seeds):
        seeds = np.sort(seeds)
        _, _, src = dijkstra(G, indices=seeds, min_only=True, return_predecessors=True)
        return seeds, np.searchsorted(seeds, src)

    while True:
        at, own = share_out(seeds)
        per = np.bincount(own, area, len(at))
        # The biggest patch of each separate piece stays, whatever its size.
        order = np.lexsort((-per, piece[at]))
        keep = per >= min_area
        keep[order[np.r_[True, piece[at][order][1:] != piece[at][order][:-1]]]] = True
        if keep.all():
            break
        # Smallest first, a half at a time: crumbs side by side may join up.
        small = np.flatnonzero(~keep)
        keep[small[np.argsort(per[small])[(len(small) + 1) // 2:]]] = True
        seeds = at[keep].tolist()
    for _ in range(RECUT_ROUNDS):
        seeds, own = share_out(seeds)
        n = len(seeds)
        per = np.maximum(np.bincount(own, area, n), 1e-12)
        mid = np.column_stack([np.bincount(own, area * C[:, c], n) for c in range(3)]) / per[:, None]
        off = np.linalg.norm(C - mid[own], axis=1)
        order = np.lexsort((off, own))
        seeds = order[np.r_[True, own[order][1:] != own[order][:-1]]].tolist()
    old = net.lab[k].copy()
    base = net.new_id()
    for c in range(own.max() + 1):
        net.surf[base + c] = None
        net.areas[base + c] = sorted({x for r in np.unique(old[own == c]) for x in net.areas[int(r)]})
    net.lab[k] = base + own
    for r in set(np.unique(old).tolist()):
        del net.surf[r], net.areas[r]
    return int(own.max() + 1)


def split_until_filled(net: Net, cap: float, min_area: float, only=None) -> dict[int, Trial]:
    """Cut every freeform region until each piece is a disc one stiff surface
    describes, or too small to cut again. Returns the trial surfaces."""
    farea = np.asarray(net.mesh.area_faces)
    todo = [(r, 0) for r, s in net.surf.items() if s is None and (only is None or r in only)]
    got: dict[int, Trial] = {}
    while todo:
        rid, depth = todo.pop()
        mask = net.lab == rid
        t = try_fill(net, mask, cap)
        area = float(farea[mask].sum())
        if (t is None or not t.ok) and depth < MAX_CUTS and (t is None or area > 2 * min_area) \
                and int(mask.sum()) > 24:
            todo += [(r, depth + 1) for r in split_region(net, rid)]
            continue
        if t is not None:
            got[rid] = t
    return got


def join_patches(net: Net, trials: dict[int, Trial], cap: float, min_area: float) -> dict[int, Trial]:
    """Join neighbouring freeform regions, longest shared border first, while one
    stiff surface still passes over both."""
    m = net.mesh
    adj = np.asarray(m.face_adjacency)
    ev = np.asarray(m.vertices)[np.asarray(m.face_adjacency_edges)]
    seg = np.linalg.norm(ev[:, 0] - ev[:, 1], axis=1)
    trials = dict(trials)
    share: dict[int, dict[int, float]] = {r: {} for r in trials}
    a, b = net.lab[adj[:, 0]], net.lab[adj[:, 1]]
    for x, y, s in zip(a[a != b].tolist(), b[a != b].tolist(), seg[a != b].tolist()):
        if x in trials and y in trials:
            share[x][y] = share[x].get(y, 0.0) + s
            share[y][x] = share[y].get(x, 0.0) + s

    def rank(x, y):
        return -share[x][y] / math.sqrt(min(trials[x].area, trials[y].area))

    heap = [(rank(x, y), x, y) for x in share for y in share[x] if x < y]
    heapq.heapify(heap)
    stamp = dict.fromkeys(trials, 0)
    seen: set = set()
    joined = 0
    while heap:
        _, x, y = heapq.heappop(heap)
        if x not in trials or y not in trials or y not in share[x]:
            continue
        key = (x, stamp[x], y, stamp[y])
        if key in seen:
            continue
        seen.add(key)
        t = try_fill(net, (net.lab == x) | (net.lab == y), cap)
        if t is None or not (t.ok or t.p95 <= max(trials[x].p95, trials[y].p95)):
            continue
        if _compact(t.flat.V, t.flat.F) < JOIN_COMPACT and min(trials[x].area, trials[y].area) > min_area:
            continue
        net.lab[net.lab == y] = x
        net.areas[x] = sorted(set(net.areas[x]) | set(net.areas[y]))
        del net.surf[y], net.areas[y], trials[y]
        trials[x] = t
        stamp[x] += 1
        for z, s in share.pop(y).items():
            share[z].pop(y, None)
            if z != x:
                share[x][z] = share[x].get(z, 0.0) + s
                share[z][x] = share[x][z]
        for z in share[x]:
            heapq.heappush(heap, (rank(x, z), min(x, z), max(x, z)))
        joined += 1
    net.log["patches_joined"] = net.log.get("patches_joined", 0) + joined
    return trials
