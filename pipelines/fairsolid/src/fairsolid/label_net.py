"""Who owns every face of the scan: the area map with nothing left over (stage 60).

Stage 30 leaves thin unlabelled bands between areas, whole unfitted patches,
and jagged borders. The curved route of stage 60 (net_solid) needs the
opposite: every scan face owned by exactly one region, each region one
connected piece, and borders smooth enough to become CAD edges. Because the
cleaned scan is closed, a solid with one face per region is closed too.

A region sits on a fitted flat or round ("exact": its surface is the fit and
never moves) or is freeform (its surface is filled in later, between its
neighbours' edges). Nothing here fits a surface.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from functools import cached_property

import numpy as np
import trimesh

from .scan_tunnels import SHORT_EDGES, close_tunnels, drop_short_edges

# A face may join an exact region only this close to its surface (x tolerance)
# and this well lined up with it.
JOIN_TOL = 2.0
JOIN_ANGLE_DEG = 35.0

# An unlabelled strip narrower than this many face widths is an edge band, not
# a surface of its own: it is shared out between its neighbours.
BAND_WIDTH_FACES = 4.0
# Scan faces further than this off a flat or round, in scan edges, are not part of it.
STRAY_EDGES = 1.0
# A strip of them narrower than this many scan edges can't hold a patch.
STRIP_WIDTH_FACES = 2.0
# A piece below this share of the smallest patch is a crumb.
CRUMB_SHARE = 0.125

# Border smoothing: what one face width of extra border costs, against one
# tolerance of extra distance to the owner's surface.
BORDER_WEIGHT = 0.6
SMOOTH_SWEEPS = 12
# Parts of a region narrower than about this many scan faces are trimmed off.
MAX_EDGE_SPLITS = 12
LONG_EDGE_FACES = 3.0            # longest scan edge kept, in typical edges
TONGUE_FACES = 4.0

# Largest share of the scan's surface that may sit on loose pieces beside the part.
MAX_LOOSE_SHARE = 0.02


@dataclass
class Exact:
    """A fitted flat (n . p = d) or round (axis a through p, radius r)."""
    kind: str
    area: int
    n: np.ndarray | None = None
    d: float = 0.0
    a: np.ndarray | None = None
    p: np.ndarray | None = None
    r: float = 0.0

    def signed(self, P) -> np.ndarray:
        P = np.asarray(P, float)
        if self.kind == "plane":
            return P @ self.n - self.d
        rel = P - self.p
        return np.linalg.norm(rel - np.outer(rel @ self.a, self.a), axis=1) - self.r

    def normals(self, P) -> np.ndarray:
        """Unit gradient of `signed` (away from the axis on a round)."""
        P = np.asarray(P, float)
        if self.kind == "plane":
            return np.broadcast_to(self.n, P.shape).copy()
        rel = P - self.p
        rad = rel - np.outer(rel @ self.a, self.a)
        return rad / np.maximum(np.linalg.norm(rad, axis=1), 1e-12)[:, None]

    def project(self, P) -> np.ndarray:
        return np.asarray(P, float) - self.signed(P)[:, None] * self.normals(P)

    def same(self, other: "Exact | None") -> bool:
        return other is not None and other.area == self.area


def exact_from_area(area: dict) -> Exact | None:
    """The exact surface of a stage-30 flat, hole or boss; None for anything else."""
    f = area.get("final")
    if not isinstance(f, dict):
        return None
    try:
        if area.get("kind") == "plane":
            n = np.asarray(f["normal"], float).reshape(3)
            size = float(np.linalg.norm(n))
            d = float(f["offset_mm"])
            if not (math.isfinite(size) and size > 1e-9 and math.isfinite(d)):
                return None
            return Exact("plane", int(area["id"]), n=n / size, d=d / size)
        if area.get("kind") in ("hole", "boss"):
            a = np.asarray(f["axis"], float).reshape(3)
            p = np.asarray(f["point_mm"], float).reshape(3)
            r = float(f["diameter_mm"]) / 2.0
            size = float(np.linalg.norm(a))
            if not (np.isfinite(a).all() and np.isfinite(p).all() and size > 1e-9
                    and math.isfinite(r) and r > 0):
                return None
            return Exact("round", int(area["id"]), a=a / size, p=p, r=r)
    except (KeyError, TypeError, ValueError):
        return None
    return None


@dataclass
class Net:
    mesh: trimesh.Trimesh
    lab: np.ndarray                      # region id per face, never -1
    surf: dict[int, Exact | None]        # None = freeform
    areas: dict[int, list[int]]          # stage-30 area ids behind each region
    normals: np.ndarray                  # smoothed face normals
    tol: float
    edge_mm: float                       # typical scan edge length
    log: dict = field(default_factory=dict)

    @cached_property
    def scan_tree(self):
        from scipy.spatial import cKDTree
        return cKDTree(np.asarray(self.mesh.vertices))

    def reshape(self, vertices) -> None:
        """Move scan points. Faces, labels and earlier copies of this net stay."""
        self.mesh = trimesh.Trimesh(vertices, np.asarray(self.mesh.faces), process=False)
        self.normals = smooth_normals(self.mesh)
        self.__dict__.pop("scan_tree", None)

    def points_near(self, spots) -> list[int]:
        """The scan point nearest to each spot, leaving out points no face uses."""
        used = np.unique(np.asarray(self.mesh.faces))
        P = np.asarray(self.mesh.vertices)[used]
        return [int(used[np.linalg.norm(P - x, axis=1).argmin()]) for x in spots]

    def mend(self, spots, before) -> tuple[set[int], np.ndarray]:
        """Clean up after the ground near these spots was smoothed: close the tunnels
        it drew narrow, and join points it drew together (`before` has them as they
        were; the rest of the scan is not touched). Returns the freeform
        regions whose ground changed, and for each face the number it had before
        (-1 for a new one)."""
        n = len(self.lab)
        old, lab0 = np.asarray(self.mesh.triangles), self.lab
        rounds = [r for r, s in self.surf.items() if s is not None and s.kind == "round"]
        mesh, lab, necks = close_tunnels(self.mesh, self.lab, rounds, self.points_near(spots))
        V = np.asarray(mesh.vertices)
        loose = np.ones(len(V), bool)
        loose[:len(before)] = (V[:len(before)] != before).any(1)
        mesh, left = drop_short_edges(mesh, SHORT_EDGES * self.edge_mm, loose)
        came = np.where(left < n, left, -1)
        if mesh is self.mesh:
            return set(), came
        self.mesh, self.lab = mesh, lab[left]
        self.normals = smooth_normals(mesh)
        self.__dict__.pop("scan_tree", None)
        if necks:
            done = self.log.setdefault("tunnels_closed", {"count": 0, "longest_neck_mm": 0.0})
            done["count"] += len(necks)
            done["longest_neck_mm"] = round(max(done["longest_neck_mm"], *necks), 2)
        same = (came >= 0) & (np.asarray(mesh.triangles) == old[came]).all((1, 2))
        gone = np.setdiff1d(np.arange(n), came)
        hit = set(self.lab[~same].tolist()) | set(lab0[gone].tolist())
        hit = {r for r in hit if self.surf.get(r, 0) is None}
        for r in set(self.surf) - set(self.region_ids()):
            del self.surf[r], self.areas[r]
        return hit, came

    def region_ids(self) -> list[int]:
        return [int(x) for x in np.unique(self.lab)]

    def copy(self) -> "Net":
        """Same scan, own region map: later cuts do not touch it."""
        return replace(self, lab=self.lab.copy(), surf=dict(self.surf),
                       areas={r: list(a) for r, a in self.areas.items()})

    def new_id(self) -> int:
        return max(self.surf) + 1


class NetError(ValueError):
    """The scan or its area map cannot be turned into a closed net of regions."""


def split_long_edges(mesh: trimesh.Trimesh, labels, limit: float):
    """The same surface with no edge over `limit`: (mesh, labels).

    A capped opening is a few long triangles: too few points to fit a patch to or
    to draw a border along. An edge is split for both its triangles at once, so a
    closed mesh stays closed."""
    V, F, lab = np.asarray(mesh.vertices), np.asarray(mesh.faces), np.asarray(labels)
    for _ in range(MAX_EDGE_SPLITS):
        side = np.sort(F[:, [[0, 1], [1, 2], [2, 0]]], axis=2)
        edges, back = np.unique(side.reshape(-1, 2), axis=0, return_inverse=True)
        long = np.linalg.norm(V[edges[:, 0]] - V[edges[:, 1]], axis=1) > limit
        if not long.any():
            break
        mid = np.where(long, len(V) + np.cumsum(long) - 1, -1)[back.reshape(-1, 3)]
        V = np.vstack([V, V[edges[long]].mean(1)])
        cut = (mid >= 0).sum(1)
        new, who = [F[cut == 0]], [np.flatnonzero(cut == 0)]

        def add(rows, *tri):
            new.extend(np.column_stack(t) for t in tri)
            who.extend([rows] * len(tri))
        for k in range(3):
            # Corner k faces the one split side, or sits between the two.
            r = np.flatnonzero((cut == 1) & (mid[:, (k + 1) % 3] >= 0))
            a, b, c, m = F[r, k], F[r, (k + 1) % 3], F[r, (k + 2) % 3], mid[r, (k + 1) % 3]
            add(r, (a, b, m), (a, m, c))
            r = np.flatnonzero((cut == 2) & (mid[:, (k + 1) % 3] < 0))
            a, b, c = F[r, k], F[r, (k + 1) % 3], F[r, (k + 2) % 3]
            m, n = mid[r, k], mid[r, (k + 2) % 3]
            add(r, (a, m, n), (m, b, c), (m, c, n))
        r = np.flatnonzero(cut == 3)
        a, b, c, m, n, o = *F[r].T, *mid[r].T
        add(r, (a, m, o), (b, n, m), (c, o, n), (m, n, o))
        F, who = np.vstack(new), np.concatenate(who)
        lab = lab[who]
    return trimesh.Trimesh(V, F, process=False), lab


def closed_scan(mesh: trimesh.Trimesh, labels, areas: list[dict], tol: float):
    """One closed body and its labels: (mesh, labels, areas, log).

    Loose specks are dropped and false tunnels closed (scan_tunnels.py). A pinhole is
    capped, and a flat opening gets a flat of its own (the rule stage 55 uses). Any
    other opening is missing data and is refused, never guessed."""
    from .axis_survey import SurveyError, close_small_holes
    lab = np.asarray(labels)
    if lab.shape != (len(mesh.faces),):
        raise NetError(f"labels has shape {lab.shape}; the mesh has {len(mesh.faces)} faces")
    lab = lab.astype(np.int64)
    comps = trimesh.graph.connected_components(mesh.face_adjacency,
                                               nodes=np.arange(len(mesh.faces)))
    farea = np.asarray(mesh.area_faces)
    comps = sorted(comps, key=lambda c: -farea[c].sum())
    lost = 1.0 - float(farea[comps[0]].sum() / farea.sum())
    if lost > MAX_LOOSE_SHARE:
        raise NetError(f"the scan is {len(comps)} separate pieces; {lost * 100:.0f}% of it is "
                       "not on the largest one")
    log = {"loose_pieces_dropped": len(comps) - 1, "openings_closed": []}
    keep = np.sort(comps[0])
    if len(comps) > 1:
        mesh = trimesh.Trimesh(mesh.vertices, np.asarray(mesh.faces)[keep], process=False)
        mesh.remove_unreferenced_vertices()
        lab = lab[keep]
    n0 = len(mesh.faces)
    try:
        mesh, capped = close_small_holes(mesh, tol)
    except SurveyError as exc:
        raise NetError(str(exc)) from exc
    log["openings_closed"] = capped
    lab = np.r_[lab, np.full(len(mesh.faces) - n0, -1)]
    areas = list(areas)
    if len(mesh.faces) > n0:
        extra = np.zeros(len(lab), bool)
        extra[n0:] = True
        piece = components(extra, np.asarray(mesh.face_adjacency))
        for rec in (c for c in capped if c["how"] == "flat"):
            near = [np.linalg.norm(mesh.triangles_center[piece == c].mean(0) - rec["centre_mm"])
                    for c in range(piece.max() + 1)]
            k = piece == int(np.argmin(near))
            n = (mesh.face_normals[k] * mesh.area_faces[k, None]).sum(0)
            n /= np.linalg.norm(n)
            aid = max(int(a["id"]) for a in areas) + 1
            areas.append({"id": aid, "type": "flat", "kind": "plane", "opening": True,
                          "final": {"normal": n.tolist(),
                                    "offset_mm": float(np.mean(mesh.triangles_center[k] @ n))}})
            lab[k] = aid
    if mesh.volume < 0:
        mesh.invert()
    mesh, lab, necks = close_tunnels(mesh, lab, [a["id"] for a in areas if a.get("kind") in ("hole", "boss")])
    log["tunnels_closed"] = {"count": len(necks), "longest_neck_mm": round(max(necks, default=0.0), 2)}
    edge = float(np.median(mesh.edges_unique_length))
    mesh, left = drop_short_edges(mesh, SHORT_EDGES * edge)
    mesh, lab = split_long_edges(mesh, lab[left], LONG_EDGE_FACES * edge)
    return mesh, lab, areas, log


def smooth_normals(mesh: trimesh.Trimesh, rounds: int = 3) -> np.ndarray:
    """Face normals averaged over neighbouring faces, area weighted."""
    n = np.asarray(mesh.face_normals, float).copy()
    w = np.asarray(mesh.area_faces, float)
    a, b = np.asarray(mesh.face_adjacency).T
    for _ in range(rounds):
        s = n * w[:, None]
        for k in range(3):
            s[:, k] += np.bincount(a, n[b, k] * w[b], len(n)) + np.bincount(b, n[a, k] * w[a], len(n))
        n = s / np.maximum(np.linalg.norm(s, axis=1), 1e-12)[:, None]
    return n


def components(mask: np.ndarray, adj: np.ndarray, lab: np.ndarray | None = None) -> np.ndarray:
    """Connected-piece number per face (-1 outside `mask`), split by label if given."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    ok = mask[adj[:, 0]] & mask[adj[:, 1]]
    if lab is not None:
        ok &= lab[adj[:, 0]] == lab[adj[:, 1]]
    e = adj[ok]
    n = len(mask)
    _, comp = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n)),
                                   directed=False)
    out = np.where(mask, comp, -1)
    ids = np.unique(out[out >= 0])
    remap = np.full(n, -1)
    remap[ids] = np.arange(len(ids))
    out[mask] = remap[out[mask]]
    return out


def _cost(net_surf, C, N, tol):
    """cost(face indices, region) -> misfit of those faces on that region's surface,
    whether they really fit it, and how far off it they lie (mm)."""
    cos_ok = math.cos(math.radians(JOIN_ANGLE_DEG))
    free = 0.75

    def cost(fi, rid):
        s = net_surf[rid]
        if s is None:
            return np.full(len(fi), free), np.ones(len(fi), bool), np.zeros(len(fi))
        dist = np.abs(s.signed(C[fi])) / tol
        line = np.abs(np.einsum("ij,ij->i", s.normals(C[fi]), N[fi]))
        return dist + 2.0 * (1.0 - line), (dist <= JOIN_TOL) & (line >= cos_ok), dist * tol
    return cost


def _grow(lab, adj, cost, *, forced: np.ndarray | None = None, ban: np.ndarray | None = None,
          reach: float = np.inf) -> None:
    """Fill unlabelled faces from their neighbours, cheapest owner first, in place.

    Without `forced`, a face joins only a region it really fits. Faces in
    `forced` take the best neighbour whatever it costs, as long as they lie within
    `reach` mm of its surface. `ban` names a region each face must not join."""
    ab = np.vstack([adj, adj[:, ::-1]])
    while True:
        front = (lab[ab[:, 0]] >= 0) & (lab[ab[:, 1]] < 0)
        if forced is not None:
            front &= forced[ab[:, 1]]
        if ban is not None:
            front &= lab[ab[:, 0]] != ban[ab[:, 1]]
        src, tgt = lab[ab[front, 0]], ab[front, 1]
        if len(tgt) == 0:
            return
        c = np.full(len(tgt), np.inf)
        for rid in np.unique(src):
            k = np.flatnonzero(src == rid)
            v, ok, off = cost(tgt[k], int(rid))
            c[k] = np.where(off <= reach if forced is not None else ok, v, np.inf)
        good = np.isfinite(c)
        if not good.any():
            return
        tgt, src, c = tgt[good], src[good], c[good]
        order = np.lexsort((src, c, tgt))
        tgt, src = tgt[order], src[order]
        first = np.r_[True, tgt[1:] != tgt[:-1]]
        lab[tgt[first]] = src[first]


def _border_len(comp, adj, seg, n):
    """Border length of each piece against everything else."""
    a, b = comp[adj[:, 0]], comp[adj[:, 1]]
    x = a != b
    out = np.zeros(n)
    for side in (a, b):
        k = x & (side >= 0)
        out += np.bincount(side[k], seg[k], n)
    return out


def _smooth_borders(lab, adj, seg, cost, edge_mm, only=None) -> None:
    """Move border faces to the neighbour that gives a shorter border, unless the
    scan says they lie on their own surface. With `only`, just those regions'
    borders move."""
    ab = np.vstack([adj, adj[:, ::-1]])
    w = np.r_[seg, seg] / edge_mm * BORDER_WEIGHT
    for sweep in range(SMOOTH_SWEEPS):
        x = lab[ab[:, 0]] != lab[ab[:, 1]]
        if only is not None:
            mine = np.isin(lab, list(only))
            x &= mine[ab[:, 0]] | mine[ab[:, 1]]
        faces = np.unique(ab[x, 0])
        faces = faces[(faces % 2) == (sweep % 2)]
        if len(faces) == 0:
            continue
        pos = np.full(len(lab), -1)
        pos[faces] = np.arange(len(faces))
        k = pos[ab[:, 0]] >= 0
        rows, nb, ww = pos[ab[k, 0]], lab[ab[k, 1]], w[k]
        total = np.bincount(rows, ww, len(faces))
        key = rows * (lab.max() + 1) + nb
        uq, inv = np.unique(key, return_inverse=True)
        same = np.bincount(inv, ww)
        r, cand = np.divmod(uq, lab.max() + 1)
        own = lab[faces]
        have = np.unique(r[cand == own[r]])
        lone = np.setdiff1d(np.arange(len(faces)), have)
        r, cand, same = np.r_[r, lone], np.r_[cand, own[lone]], np.r_[same, np.zeros(len(lone))]
        c = np.empty(len(r))
        for rid in np.unique(cand):
            q = np.flatnonzero(cand == rid)
            c[q] = np.minimum(cost(faces[r[q]], int(rid))[0], 6.0)
        c += total[r] - same
        order = np.lexsort((cand != own[r], c, r))
        r, cand = r[order], cand[order]
        first = np.r_[True, r[1:] != r[:-1]]
        new = cand[first]
        if np.array_equal(new, own[r[first]]):
            if sweep % 2:
                return
            continue
        lab[faces[r[first]]] = new


def _absorb_small(lab, adj, seg, surf, farea, cost, min_area, reach: float, narrow: float, only=None) -> int:
    """Pieces under `min_area` go to their neighbours. Returns how many went.

    A cluster of them that lies further than `reach` mm off the flats and rounds
    beside it becomes one freeform region instead, if together they are big enough and wider
    than `narrow`. With `only`, a piece of any other region stays unless it is a
    crumb: joining it up again would undo the cut that made it fit."""
    gone = 0
    for _ in range(6):
        comp = components(np.ones(len(lab), bool), adj, lab)
        n = comp.max() + 1
        area = np.bincount(comp, farea, n)
        small = area < min_area
        if only is not None:
            whose = np.zeros(n, np.int64)
            whose[comp] = lab
            small &= np.isin(whose, list(only)) | (area < CRUMB_SHARE * min_area)
        if small.all() or not small.any():
            break
        kill, was = small[comp], lab.copy()
        lab[kill] = -1
        gone += int(small.sum())
        _grow(lab, adj, cost, forced=kill, reach=reach)
        left = components(lab < 0, adj)
        size = np.bincount(left[left >= 0], farea[left >= 0])
        width = 2.0 * size / np.maximum(_border_len(left, adj, seg, len(size)), 1e-9)
        for c in np.flatnonzero((size >= min_area) & (width > narrow)):
            k = left == c
            names = np.bincount(was[k], farea[k])
            names[[r for r in range(len(names)) if surf.get(r, 0) is not None]] = 0
            if names.any():
                lab[k] = int(names.argmax())
        _grow(lab, adj, cost, forced=kill)
    return gone


def _trim_tongues(net: Net, lab, adj, cost, only=None) -> int:
    """Hand tongues and necks thinner than about TONGUE_FACES scan faces to the
    neighbour they fit. No smooth edge can be drawn round them. A region that is
    thin all over stays as it is. Returns how many faces changed hands."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra
    C = np.asarray(net.mesh.triangles_center)
    x = lab[adj[:, 0]] != lab[adj[:, 1]]
    a, b = adj[~x].T
    d = np.linalg.norm(C[a] - C[b], axis=1)
    n = len(lab)
    G = coo_matrix((np.r_[d, d], (np.r_[a, b], np.r_[b, a])), shape=(n, n)).tocsr()
    rim = np.unique(adj[x])
    if len(rim) == 0:
        return 0
    w = 0.5 * TONGUE_FACES * net.edge_mm
    core = dijkstra(G, indices=rim, min_only=True) > w
    if not core.any():
        return 0
    thin = dijkstra(G, indices=np.flatnonzero(core), min_only=True, limit=3 * w) > 1.7 * w
    has_core = np.isin(lab, np.unique(lab[core]))
    thin &= has_core
    if only is not None:
        thin &= np.isin(lab, list(only))
    was = lab.copy()
    lab[thin] = -1
    _grow(lab, adj, cost, ban=was)
    lab[lab < 0] = was[lab < 0]
    return int((lab != was).sum())


def fix_pinches(mesh, lab, cost, rounds: int = 20) -> None:
    """No region may touch itself at a single point: give the thinner fan away."""
    for _ in range(rounds):
        bad = pinched_vertices(mesh, lab)
        if len(bad) == 0:
            return
        for v, runs in bad:
            count: dict[int, list] = {}
            for rid, fan in runs:
                count.setdefault(rid, []).append(fan)
            for rid, fans in count.items():
                if len(fans) < 2:
                    continue
                fan = min(fans, key=len)
                k = next(i for i, (q, f) in enumerate(runs) if f is fan)
                lab[fan] = runs[k - 1][0] if len(runs[k - 1][1]) >= len(runs[(k + 1) % len(runs)][1]) \
                    else runs[(k + 1) % len(runs)][0]
                break


def pinched_vertices(mesh, lab) -> list:
    """Vertices round which one region shows up in two separate fans."""
    faces = np.asarray(mesh.faces)
    adj, ae = np.asarray(mesh.face_adjacency), np.asarray(mesh.face_adjacency_edges)
    x = lab[adj[:, 0]] != lab[adj[:, 1]]
    deg = np.bincount(ae[x].ravel(), minlength=len(mesh.vertices))
    cand = np.flatnonzero(deg >= 4)
    out = []
    vf = mesh.vertex_faces
    for v in cand:
        fs = [int(f) for f in vf[v] if f >= 0]
        runs = _fans(v, fs, faces, lab)
        if runs is not None and len({r for r, _ in runs}) < len(runs):
            out.append((int(v), runs))
    return out


def _fans(v, fs, faces, lab):
    """The faces round vertex v in order, grouped into runs of one region."""
    nxt = {}
    for f in fs:
        t = list(faces[f])
        i = t.index(v)
        nxt[int(t[(i + 1) % 3])] = (f, int(t[(i + 2) % 3]))
    start = next(iter(nxt))
    ring, cur = [], start
    for _ in range(len(fs)):
        if cur not in nxt:
            return None
        f, cur = nxt[cur]
        ring.append(f)
    if cur != start:
        return None
    k = next((i for i in range(len(ring)) if lab[ring[i]] != lab[ring[i - 1]]), None)
    if k is None:
        return [(int(lab[ring[0]]), ring)]
    ring = ring[k:] + ring[:k]
    runs: list = []
    for f in ring:
        if runs and runs[-1][0] == lab[f]:
            runs[-1][1].append(f)
        else:
            runs.append((int(lab[f]), [f]))
    return runs


def tidy(net: Net, min_area: float, *, smooth: bool = True, only=None) -> None:
    """Smooth the borders, drop specks and split every region into connected pieces.

    Trimming tongues never quite comes to rest: each pass finds a few more at the
    borders it has just moved. With `only`, just these regions are smoothed and trimmed,
    and a small one that is not among them is left alone."""
    m = net.mesh
    adj = np.asarray(m.face_adjacency)
    ev = np.asarray(m.vertices)[np.asarray(m.face_adjacency_edges)]
    seg = np.linalg.norm(ev[:, 0] - ev[:, 1], axis=1)
    C, farea = np.asarray(m.triangles_center), np.asarray(m.area_faces)
    cost = _cost(net.surf, C, net.normals, net.tol)
    if smooth:
        _smooth_borders(net.lab, adj, seg, cost, net.edge_mm, only)
    net.log["tongue_faces"] = net.log.get("tongue_faces", 0) + _trim_tongues(net, net.lab, adj, cost, only)
    net.log["specks_absorbed"] = net.log.get("specks_absorbed", 0) + \
        _absorb_small(net.lab, adj, seg, net.surf, farea, cost, min_area, STRAY_EDGES * net.edge_mm,
                      STRIP_WIDTH_FACES * net.edge_mm, only)
    fix_pinches(m, net.lab, cost)
    comp = components(np.ones(len(net.lab), bool), adj, net.lab)
    seen: set[int] = set()
    for c in range(comp.max() + 1):
        k = comp == c
        rid = int(net.lab[np.argmax(k)])
        if rid in seen:
            new = net.new_id()
            net.surf[new], net.areas[new] = net.surf[rid], list(net.areas[rid])
            net.lab[k] = new
        seen.add(rid)
    for rid in set(net.surf) - set(net.region_ids()):
        del net.surf[rid], net.areas[rid]


def build_net(mesh: trimesh.Trimesh, labels, areas: list[dict], tol: float, *,
              charts, min_area: float) -> Net:
    """Every scan face owned by one region. `charts(mask, normals)` cuts a set of
    unowned faces into freeform charts (stage 30's rule)."""
    lab = np.asarray(labels).astype(np.int64).copy()
    if lab.shape != (len(mesh.faces),):
        raise NetError(f"labels has shape {lab.shape}; the mesh has {len(mesh.faces)} faces")
    C, N = np.asarray(mesh.triangles_center, float), smooth_normals(mesh)
    adj = np.asarray(mesh.face_adjacency)
    edge_mm = float(np.median(mesh.edges_unique_length))
    surf: dict[int, Exact | None] = {}
    src: dict[int, list[int]] = {}
    for a in areas:
        if a.get("kind") == "fillet":
            continue
        surf[int(a["id"])] = exact_from_area(a)
        src[int(a["id"])] = [int(a["id"])]
    fillets = []
    for a in areas:
        if a.get("kind") != "fillet":
            continue
        k = lab == a["id"]
        pair = [int(x) for x in (a.get("fillet") or {}).get("between_flats", [])]
        if len(pair) == 2 and all(surf.get(x) is not None for x in pair):
            d = [np.abs(surf[x].signed(C[k])) for x in pair]
            lab[k] = np.where(d[0] <= d[1], pair[0], pair[1])
            fillets.append(int(a["id"]))
        else:
            surf[int(a["id"])], src[int(a["id"])] = None, [int(a["id"])]
    lab[~np.isin(lab, list(surf))] = -1
    if not (lab >= 0).any():
        raise NetError("no fitted area is on the scan")

    cost = _cost(surf, C, N, tol)
    _grow(lab, adj, cost)
    ev = np.asarray(mesh.vertices)[np.asarray(mesh.face_adjacency_edges)]
    seg = np.linalg.norm(ev[:, 0] - ev[:, 1], axis=1)
    farea = np.asarray(mesh.area_faces)
    comp = components(lab < 0, adj)
    n_new = 0
    if comp.max() >= 0:
        n = comp.max() + 1
        area = np.bincount(comp[comp >= 0], farea[comp >= 0], n)
        width = 2.0 * area / np.maximum(_border_len(comp, adj, seg, n), 1e-9)
        wide = (width > BAND_WIDTH_FACES * edge_mm) & (area >= min_area)
        mask = np.zeros(len(lab), bool)
        mask[comp >= 0] = wide[comp[comp >= 0]]
        for faces in charts(mask, N):
            rid = max(surf) + 1
            surf[rid], src[rid] = None, []
            lab[faces] = rid
            n_new += 1
    # What is left is narrow, mostly rounded-off edges, and goes to its neighbours.
    # A strip that lies well off every flat and round beside it is a surface too.
    everywhere = np.ones(len(lab), bool)
    _grow(lab, adj, cost, forced=everywhere, reach=STRAY_EDGES * edge_mm)
    comp = components(lab < 0, adj)
    strips = 0
    area = np.bincount(comp[comp >= 0], farea[comp >= 0])
    width = 2.0 * area / np.maximum(_border_len(comp, adj, seg, len(area)), 1e-9)
    for c in np.flatnonzero((area >= min_area) & (width > STRIP_WIDTH_FACES * edge_mm)):
        rid = max(surf) + 1
        surf[rid], src[rid] = None, []
        lab[comp == c] = rid
        strips += 1
    _grow(lab, adj, cost, forced=everywhere)
    if (lab < 0).any():
        raise NetError("part of the scan touches no fitted area")
    net = Net(mesh=mesh, lab=lab, surf=surf, areas=src, normals=N, tol=float(tol), edge_mm=edge_mm)
    net.log.update(fillets_folded_into_flats=fillets, charts_added=n_new, strips_added=strips)
    tidy(net, min_area)
    return net
