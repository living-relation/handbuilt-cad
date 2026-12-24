"""Close false tunnels in a scan.

Where a wall is thin next to the scan's own triangle size, cleaning the scan
leaves pinholes from one skin to the other, and threads that bridge two skins.
A rough bezel had about 300. No patch can cover ground with a tunnel in it, so
stage 60 would cut that ground into crumbs. The loop round a tunnel's neck, or
round a thread, is cut, both ends are capped, and the ground round each cap is
drawn tight, so a filled tunnel is wall again and not two pits back to back.

Only a neck too short, or a slit too narrow, to be a hole the scan can show is
closed, and never one that a fitted hole or boss owns.
"""
from __future__ import annotations

import numpy as np
import trimesh

# A neck this many typical scan edges round, or less: a hole under two edges across.
NECK_EDGES = 6.0
# A longer slit counts too, up to this far round, if it is this narrow or less.
SLIT_EDGES = 12.0
SLIT_WIDTH_EDGES = 2.0
MAX_PASSES = 60
IDLE_PASSES = 3
TIGHT_RINGS = 2            # this many edges round a cap are drawn tight


def necks(mesh: trimesh.Trimesh, limit: float, roots) -> tuple[list[tuple[float, np.ndarray]], np.ndarray]:
    """Closed vertex loops no longer than `limit` that do not cut the scan in two:
    (length, vertices), shortest first; and where to put the roots next time.

    Shortest-path trees over the edges and a tree over the faces that crosses
    none of them leave two edges over for every tunnel (Erickson and Whittlesey),
    besides the ones that tie the trees together. Each closes one loop, a tight one
    when its root is close to the neck, so the next roots go where edges were left."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra, minimum_spanning_tree
    V = np.asarray(mesh.vertices)
    adj, E = np.asarray(mesh.face_adjacency), np.asarray(mesh.face_adjacency_edges)
    w = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1)
    G = coo_matrix((np.r_[w, w], (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(len(V),) * 2).tocsr()
    d, up, tree = dijkstra(G, indices=np.asarray(roots), min_only=True, return_predecessors=True)
    k = np.flatnonzero((up[E[:, 0]] != E[:, 1]) & (up[E[:, 1]] != E[:, 0]) & np.isfinite(d[E[:, 0]]))
    round_trip = d[E[k, 0]] + d[E[k, 1]] + w[k]
    one = tree[E[k, 0]] == tree[E[k, 1]]
    round_trip[~one] += round_trip.max()
    # The face tree takes the longest round trips, so the short ones are left over.
    T = minimum_spanning_tree(coo_matrix((round_trip.max() + 1 - round_trip, adj[k].T),
                                         shape=(len(mesh.faces),) * 2).tocsr()).tocoo()
    n = len(mesh.faces)
    used = np.sort(np.column_stack([T.row, T.col]), axis=1) @ [n, 1]
    over = ~np.isin(np.sort(adj[k], axis=1).astype(np.int64) @ [n, 1], used)
    out = []
    for i in k[over & one].tolist():
        a, b = [int(E[i, 0])], [int(E[i, 1])]
        while a[-1] != b[-1]:
            side = a if d[a[-1]] >= d[b[-1]] else b
            side.append(int(up[side[-1]]))
        length = float(d[a[0]] + d[b[0]] + w[i] - 2 * d[a[-1]])
        if length <= limit and len(a) + len(b) - 1 >= 3:
            out.append((length, np.array(a + b[-2::-1])))
    return sorted(out, key=lambda x: x[0]), E[k[over], 0]


def _slit(P, N, wide: float) -> bool:
    """True when a loop runs round air, not round a rib, and is narrower than `wide`."""
    off = P - P.mean(0)
    across = np.linalg.svd(off, full_matrices=False)[2][1]
    return float(np.ptp(off @ across)) <= wide and float(np.einsum("ij,ij->i", off, N).mean()) < 0


def _spread(P, apart: float) -> np.ndarray:
    """Numbers of points no closer than `apart` to each other."""
    from scipy.spatial import cKDTree
    free, got = np.ones(len(P), bool), []
    near = cKDTree(P).query_ball_point(P, apart)
    for i in range(len(P)):
        if free[i]:
            got.append(i)
            free[near[i]] = False
    return np.array(got, int)


def _cut(V: list, F: np.ndarray, around, loop: np.ndarray):
    """Part the mesh along a loop and cap both sides. Returns the new faces and,
    for each, the old face its label comes from; None when the loop is not clean."""
    m = len(loop)
    nxt = np.roll(loop, -1)
    on = set(zip(loop.tolist(), nxt.tolist())) | set(zip(nxt.tolist(), loop.tolist()))
    left = []
    for a, b in zip(loop.tolist(), nxt.tolist()):
        f = [t for t in around[a] if t >= 0 and any(F[t, j] == a and F[t, (j + 1) % 3] == b for j in range(3))]
        if len(f) != 1:
            return None
        left.append(f[0])
    twin = {}
    for i, v in enumerate(loop.tolist()):
        # The faces round v on the left: from the loop edge until the loop comes back.
        fan, todo = {left[i]}, [left[i]]
        ring = [t for t in around[v] if t >= 0]
        while todo:
            t = todo.pop()
            for u in F[t].tolist():
                if u != v and (v, u) not in on:
                    for s in ring:
                        if s not in fan and u in F[s]:
                            fan.add(s)
                            todo.append(s)
        if len(fan) == len(ring) or left[i - 1] not in fan:
            return None
        twin[v] = (len(V) + i, fan)
    P = np.array([V[v] for v in loop])
    V.extend(P)
    for v, (new, fan) in twin.items():
        for t in fan:
            F[t, F[t] == v] = new
    ln = np.array([twin[v][0] for v in loop.tolist()])
    if m == 3:
        return np.array([ln[::-1], loop]), [left[0], left[0]]
    V.extend([P.mean(0), P.mean(0)])
    c = len(V) - 2
    caps = np.vstack([np.column_stack([np.roll(ln, -1), ln, np.full(m, c)]),
                      np.column_stack([loop, nxt, np.full(m, c + 1)])])
    return caps, left + left


def _draw_tight(mesh: trimesh.Trimesh, caps: np.ndarray) -> None:
    """Pull the points round the caps to the average of their neighbours."""
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import splu
    E, n = np.asarray(mesh.edges_unique), len(mesh.vertices)
    A = coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(n, n)).tocsr()
    free = np.zeros(n, bool)
    free[caps] = True
    for _ in range(TIGHT_RINGS):
        free |= (A @ free.astype(float)) > 0
    V, k = np.asarray(mesh.vertices).copy(), np.flatnonzero(free)
    L = diags(np.asarray(A.sum(1)).ravel()).tocsr()[k] - A[k]
    V[k] = splu(L[:, k].tocsc()).solve(-(L[:, np.flatnonzero(~free)] @ V[~free]))
    mesh.vertices = V


def close_tunnels(mesh: trimesh.Trimesh, labels, keep=(), near=None):
    """The scan without its false tunnels: (mesh, labels, neck lengths in mm).

    Faces with a label in `keep` are never cut. New faces come after the old ones,
    which keep their numbers. `near` lists vertices to look round first."""
    lab = np.asarray(labels)
    edge = float(np.median(mesh.edges_unique_length))
    limit = SLIT_EDGES * edge
    closed: list[float] = []
    caps = [np.zeros(0, int)]
    start = np.asarray(mesh.faces)[:1, 0] if near is None else np.unique(near)
    idle = before = 0
    roots = start
    for _ in range(MAX_PASSES):
        V, F = list(np.asarray(mesh.vertices)), np.asarray(mesh.faces).copy()
        around = mesh.vertex_faces
        busy = np.zeros(len(V), bool)
        busy[np.unique(F[np.isin(lab, list(keep))])] = True
        new, who, n = [], [], len(closed)
        loops, spots = necks(mesh, limit, roots)
        for length, loop in loops:
            if length > NECK_EDGES * edge and not _slit(
                    np.asarray(mesh.vertices)[loop], np.asarray(mesh.vertex_normals)[loop], SLIT_WIDTH_EDGES * edge):
                continue
            near = np.unique(np.asarray(mesh.faces)[np.unique(around[loop][around[loop] >= 0])])
            if len(set(loop.tolist())) < len(loop) or busy[near].any():
                continue
            got = _cut(V, F, around, loop)
            if got is None:
                continue
            busy[near] = True
            new.append(got[0])
            caps.append(np.unique(got[0]))
            who += got[1]
            closed.append(length)
        if len(spots) == 0:
            break
        roots = spots[_spread(np.asarray(mesh.vertices)[spots], 2 * limit)]
        if len(closed) > n:
            idle = 0
            mesh = trimesh.Trimesh(np.array(V), np.vstack([F, *new]), process=False)
            lab = np.r_[lab, lab[who]]
        elif (idle := idle + 1) == IDLE_PASSES:
            # The roots gather round the wide holes that stay. A tight one can hide
            # from them, so look once more from the start.
            if len(closed) == before:
                break
            roots, idle, before = start, 0, len(closed)
    if closed:
        _draw_tight(mesh, np.concatenate(caps))
    return mesh, lab, closed
