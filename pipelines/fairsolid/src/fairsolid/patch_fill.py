"""One smooth B-spline surface over a curved scan region, tied to its borders.

This is the boundary fill (plan part 4, phase B). A stage-30 patch is a height
over one flat plane, so it cannot fold and stops wherever its outline happened
to fall. Here the region is first unrolled flat (so it may fold), then a cubic
B-spline surface is solved for that

  * runs through every border curve (no gap),
  * is square to the given normal along a border marked smooth (no crease), and
  * follows the scan inside, but only as far as a stiff surface can.

Stiffness: the energy is the third derivative, so any quadratic surface is free
(the stage-30 "stiffest" patch) and what costs is a change of curvature. Waves
shorter than about six fairness lengths (fair_length) are not followed, so scan texture stays
out. The length is never lowered to make a patch pass; a patch that misses is
cut into smaller ones by the caller.

Only numpy and scipy here; no OpenCascade.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import splu

DEGREE = 3
# Fairness length, mm: at least FAIR_MIN_MM, more on a large patch. Set on shapes of
# known truth: a 3 mm texture is left out, a 6 mm radius is followed to 0.03 mm.
FAIR_MIN_MM = 1.0
FAIR_SIZE_SHARE = 0.08

GRID_CELLS_START = 8
GRID_CELLS_MAX = 64
# Round a spot that would not come down onto its border, the grid is this much finer.
FINER = 3
FINE_REACH_MM = 1.2
GRID_MIN_CELL_MM = 0.25
UV_PAD_SHARE = 0.06

# A border is met when the surface runs within this of it, mm.
BORDER_CELL_MM = 0.5
BORDER_GOAL_MM = 4e-3

# A region whose normals all stay this close to their mean is unrolled by plain
# projection; anything that folds further is unrolled with a conformal map.
PROJECT_MIN_COS = 0.45
SMOOTHED_LAYOUTS = (0, 5, 25)     # smoothing sweeps tried, in this order

# How far a border's demands reach into the patch, mm (they fade within about
# three times this).
TIE_MM = 0.8

# In the first, joint solve the border counts like a strip of scan this wide, and
# a slope error like a height error this far away, mm.
BORDER_WIDTH_MM = 2.0
SLOPE_LEVER_MM = 1.5

# How softly the border rows are held in one solve, and how often it is repeated.
HOLD_SOFTNESS = 1e-6
HOLD_STEPS = 2

# Touching a border is held hard; the slope along a smooth one is a very strong
# pull. Where three or more patches meet, their slopes never agree perfectly,
# and then the edge must stay closed and the slope give way, not the other way
# round. The pull eases off over CORNER_RAMP_MM from a corner.
SMOOTH_PULL = 1e5
CORNER_RAMP_MM = 2.0
CORNER_FLOOR = 1e-3


class FillError(ValueError):
    """The patch cannot be filled as asked. `where` is the trouble spot, if one is known."""

    def __init__(self, reason: str, where=None):
        super().__init__(reason)
        self.where = None if where is None else np.asarray(where, float)


# == unrolling ================================================================

def _face_normals(V, F):
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    return n, np.linalg.norm(n, axis=1) / 2.0


def _uv_area(uv, F):
    a, b, c = uv[F[:, 0]], uv[F[:, 1]], uv[F[:, 2]]
    return 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))


def _conformal(V, F):
    """Least-squares conformal map of a disc (keeps angles; may fold over if the
    disc is badly curved, which the caller checks)."""
    e1 = V[F[:, 1]] - V[F[:, 0]]
    L1 = np.linalg.norm(e1, axis=1)
    x = e1 / np.maximum(L1, 1e-12)[:, None]
    e2 = V[F[:, 2]] - V[F[:, 0]]
    n = np.cross(e1, e2)
    A2 = np.maximum(np.linalg.norm(n, axis=1), 1e-12)
    y = np.cross(n / A2[:, None], x)
    P = [np.zeros((len(F), 2)), np.column_stack([L1, np.zeros(len(F))]),
         np.column_stack([np.einsum("ij,ij->i", e2, x), np.einsum("ij,ij->i", e2, y)])]
    rt = np.sqrt(A2)
    rows, cols, re, im = [], [], [], []
    for j in range(3):
        w = (P[(j + 2) % 3] - P[(j + 1) % 3]) / rt[:, None]
        rows.append(np.arange(len(F)))
        cols.append(F[:, j])
        re.append(w[:, 0])
        im.append(w[:, 1])
    nf, nv = len(F), len(V)
    r, c = np.concatenate(rows), np.concatenate(cols)
    Mr = sp.csr_matrix((np.concatenate(re), (r, c)), shape=(nf, nv))
    Mi = sp.csr_matrix((np.concatenate(im), (r, c)), shape=(nf, nv))
    far = int(np.argmax(np.linalg.norm(V - V.mean(0), axis=1)))
    far2 = int(np.argmax(np.linalg.norm(V - V[far], axis=1)))
    pins = np.array([far, far2])
    free = np.setdiff1d(np.arange(nv), pins)
    up = np.array([[0.0, 0.0], [float(np.linalg.norm(V[far2] - V[far])), 0.0]])
    A = sp.bmat([[Mr[:, free], -Mi[:, free]], [Mi[:, free], Mr[:, free]]]).tocsc()
    B = sp.bmat([[Mr[:, pins], -Mi[:, pins]], [Mi[:, pins], Mr[:, pins]]]).tocsc()
    rhs = -B @ np.r_[up[:, 0], up[:, 1]]
    K = (A.T @ A).tocsc()
    K = K + 1e-12 * sp.eye(K.shape[0], format="csc") * K.diagonal().max()
    sol = splu(K).solve(A.T @ rhs)
    uv = np.empty((nv, 2))
    uv[pins] = up
    uv[free, 0], uv[free, 1] = sol[:len(free)], sol[len(free):]
    return uv


def _length_along(P) -> np.ndarray:
    return np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]


@dataclass
class Unrolled:
    """A flat layout of a disc-shaped piece of the scan, true size on average."""
    V: np.ndarray
    F: np.ndarray
    uv: np.ndarray
    folds: bool
    basis: tuple | None = None

    @cached_property
    def _middles(self):
        """Search tree over the triangles' middles."""
        from scipy.spatial import cKDTree
        return cKDTree(self.V[self.F].mean(1))

    def locate(self, P) -> np.ndarray:
        """(u, v) of points on or near the piece; just past an edge is fine."""
        P = np.asarray(P, float)
        if self.basis is not None:
            o, u, v = self.basis
            return np.column_stack([(P - o) @ u, (P - o) @ v])
        T = self.V[self.F]
        k = min(12, len(T))
        _, near = self._middles.query(P, k=k)
        near = near.reshape(len(P), -1)
        best_d = np.full(len(P), np.inf)
        out = np.zeros((len(P), 2))
        for j in range(near.shape[1]):
            f = near[:, j]
            a, b, c = T[f, 0], T[f, 1], T[f, 2]
            v0, v1, v2 = b - a, c - a, P - a
            d00, d01, d11 = (np.einsum("ij,ij->i", p, q) for p, q in ((v0, v0), (v0, v1), (v1, v1)))
            d20, d21 = np.einsum("ij,ij->i", v2, v0), np.einsum("ij,ij->i", v2, v1)
            den = np.maximum(d00 * d11 - d01 * d01, 1e-18)
            s, t = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
            sc, tc = np.clip(s, 0, 1), np.clip(t, 0, 1)
            over = np.maximum(sc + tc, 1.0)
            sc, tc = sc / over, tc / over
            dist = np.linalg.norm(a + sc[:, None] * v0 + tc[:, None] * v1 - P, axis=1)
            q = self.uv[self.F[f]]
            uv = q[:, 0] + s[:, None] * (q[:, 1] - q[:, 0]) + t[:, None] * (q[:, 2] - q[:, 0])
            hit = dist < best_d
            best_d[hit], out[hit] = dist[hit], uv[hit]
        return out

    def follow(self, P, path, reach: float) -> np.ndarray:
        """(u, v) of a border curve, found by walking the scan border it came from.

        `path` numbers the piece's own points along that border. The nearest
        triangle to a point just off the piece jumps about where the ground is
        ragged or doubles back, and an outline laid out that way ties itself in a
        knot. Here every point is carried over by the turn and scale that the ground
        round its place on the border has in the layout, averaged over `reach` mm."""
        if self.basis is not None:
            return self.locate(P)
        from scipy.sparse.csgraph import dijkstra
        P, path = np.asarray(P, float), np.asarray(path)
        V, F = self.V, self.F
        ij = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        length = np.linalg.norm(V[ij[:, 0]] - V[ij[:, 1]], axis=1)
        far = 6.0 * reach
        graph = sp.coo_matrix((np.maximum(length, 1e-9), ij.T), shape=(len(V), len(V))).tocsr()
        graph.data /= np.maximum(sp.coo_matrix((np.ones(len(ij)), ij.T), shape=graph.shape).tocsr().data, 1.0)
        along = np.minimum(dijkstra(graph, directed=False, indices=path, limit=far), far)
        # Where on the scan border each point belongs, never running backwards.
        s = _length_along(V[path])
        t = _length_along(P)
        t = t * (s[-1] / max(t[-1], 1e-12))
        fine = np.linspace(0.0, s[-1], max(2, int(4 * s[-1] / reach) + 1))
        Q = np.column_stack([np.interp(fine, s, V[path, k]) for k in range(3)])
        d = np.linalg.norm(P[:, None] - Q, axis=2)
        d[np.abs(t[:, None] - fine) > max(2.0 * reach, 0.1 * s[-1])] = np.inf
        at = np.maximum.accumulate(fine[d.argmin(1)])
        at[0], at[-1] = 0.0, s[-1]
        i = np.clip(np.searchsorted(s, at, side="right") - 1, 0, len(s) - 2)
        x = ((at - s[i]) / np.maximum(s[i + 1] - s[i], 1e-12))[:, None]
        G = (1 - x) * along[i] + x * along[i + 1]
        away = np.linalg.norm(P[:, None] - V, axis=2)
        away = away ** 2 - away.min(1, keepdims=True) ** 2
        w = np.exp(-away / (2 * reach ** 2) - G ** 2 / (8 * reach ** 2)) + 1e-300
        w /= w.sum(1, keepdims=True)
        n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
        N = np.zeros_like(V)
        for k in range(3):
            np.add.at(N, F[:, k], n)
        N = w @ N
        N /= np.maximum(np.linalg.norm(N, axis=1), 1e-12)[:, None]
        e1 = np.cross(N, np.eye(3)[np.abs(N).argmin(1)])
        e1 /= np.linalg.norm(e1, axis=1)[:, None]
        e2 = np.cross(N, e1)
        mean, flat = w @ V, w @ self.uv
        z = (np.einsum("ijk,ik->ij", V[None] - mean[:, None], e1)
             + 1j * np.einsum("ijk,ik->ij", V[None] - mean[:, None], e2))
        q = (self.uv[None, :, 0] - flat[:, None, 0]) + 1j * (self.uv[None, :, 1] - flat[:, None, 1])
        turn = (w * z.conj() * q).sum(1) / np.maximum((w * np.abs(z) ** 2).sum(1), 1e-12)
        off = P - mean
        out = turn * (np.einsum("ij,ij->i", off, e1) + 1j * np.einsum("ij,ij->i", off, e2))
        return flat + np.column_stack([out.real, out.imag])


def unroll(V, F) -> Unrolled:
    """Lay a disc-shaped piece of mesh flat, outward side up, without overlaps.

    Ragged ground can fold in its small teeth where its shape does not, so a
    piece that will not lie flat is laid out by a smoothed copy of itself. Only
    the layout sees the copy; the surface is still fitted to the scan's points."""
    V, F = np.asarray(V, float), np.asarray(F, int)
    for k, sweeps in enumerate(SMOOTHED_LAYOUTS):
        try:
            return _lay_flat(V, F, _smoothed(V, F, sweeps))
        except FillError:
            if k + 1 == len(SMOOTHED_LAYOUTS):
                raise


def _smoothed(V, F, sweeps: int) -> np.ndarray:
    """Every point moved to the average of itself and its neighbours, `sweeps` times."""
    if not sweeps:
        return V
    from scipy.sparse import coo_matrix, diags
    e = np.unique(np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1), axis=0)
    i = np.arange(len(V))
    A = coo_matrix((np.ones(2 * len(e) + len(V)), (np.r_[e[:, 0], e[:, 1], i], np.r_[e[:, 1], e[:, 0], i])),
                   shape=(len(V), len(V))).tocsr()
    A = diags(1 / np.asarray(A.sum(1)).ravel()) @ A
    for _ in range(sweeps):
        V = A @ V
    return V


def _laps_over(uv, F) -> bool:
    """True when a layout's rim crosses itself: the piece then lies over itself,
    though no triangle is turned over."""
    from shapely import LinearRing
    run = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    key, back = run[:, 0] * (F.max() + 1) + run[:, 1], run[:, 1] * (F.max() + 1) + run[:, 0]
    after = {int(a): int(b) for a, b in run[~np.isin(key, back)]}
    at = first = next(iter(after))
    loop = [first]
    while (at := after.pop(at)) != first and at in after:
        loop.append(at)
    return len(loop) > 2 and not LinearRing(uv[loop]).is_simple


def _lay_flat(scan, F, V) -> Unrolled:
    n, area = _face_normals(V, F)
    ok = area > 1e-12
    total = float(area.sum())
    if total <= 0:
        raise FillError("the region has no area")
    mean = n.sum(0)
    size = float(np.linalg.norm(mean))
    unit = n / np.maximum(2 * area, 1e-12)[:, None]
    if size > 1e-9:
        mean = mean / size
        c = unit @ mean
        if float(np.percentile(c[ok], 0.5)) > PROJECT_MIN_COS and float(area[c <= 0.1].sum()) < 1e-3 * total:
            o = V.mean(0)
            X = V - o
            X = X - np.outer(X @ mean, mean)
            u = np.linalg.svd(X, full_matrices=False)[2][0]
            u = u - (u @ mean) * mean
            u /= np.linalg.norm(u)
            v = np.cross(mean, u)
            flat = np.column_stack([(scan - o) @ u, (scan - o) @ v])
            if not _laps_over(flat, F):
                return Unrolled(scan, F, flat, False, (o, u, v))
    uv = _conformal(V, F)
    if float(_uv_area(uv, F).sum()) < 0:
        uv[:, 1] *= -1
    A = _uv_area(uv, F)
    if float(np.abs(A[A < 0]).sum()) > 0.002 * float(np.abs(A).sum()):
        raise FillError("the region curls too much to lay flat in one piece")
    if not float(A.sum()) > 0 or not total > 0:
        raise FillError("the region is drawn together into one spot")
    uv *= np.sqrt(total / float(A.sum()))
    w = area[ok] / np.maximum(np.abs(_uv_area(uv, F))[ok], 1e-12)
    if float(np.percentile(w, 95) / max(np.percentile(w, 5), 1e-12)) > 60.0:
        raise FillError("laying the region flat stretches it too much")
    if _laps_over(uv, F):
        raise FillError("the region laps over itself when laid flat")
    uv -= uv.mean(0)
    axes = np.linalg.svd(uv - uv.mean(0), full_matrices=False)[2]
    if np.linalg.det(axes) < 0:
        axes[1] *= -1
    return Unrolled(scan, F, uv @ axes.T, True)


# == the surface ==============================================================

def _knots(lo, hi, cells, fine=()):
    """Evenly spaced knots, FINER times as close within FINE_REACH_MM of `fine`."""
    x = np.linspace(lo, hi, cells + 1)
    if len(fine):
        mid = (x[1:] + x[:-1]) / 2
        near = np.abs(mid[:, None] - np.asarray(fine)).min(1) < FINE_REACH_MM
        extra = [x[:-1][near] + np.diff(x)[near] * k / FINER for k in range(1, FINER)]
        x = np.sort(np.concatenate([x, *extra]))
    return np.r_[[lo] * DEGREE, x, [hi] * DEGREE]


def _basis(x, t, der=0):
    """The four cubic basis values (or derivatives) that are not zero at each x:
    (number of the first one, values)."""
    n = len(t) - DEGREE - 1
    x = np.minimum(np.maximum(np.asarray(x, float), t[0]), t[-1])
    i = np.minimum(np.maximum(np.searchsorted(t, x, side="right") - 1, DEGREE), n - 1)
    # Knots are strictly increasing where they matter, so no step is ever zero.
    N = np.zeros((len(x), DEGREE + 1))
    N[:, 0] = 1.0
    for k in range(1, DEGREE + 1):
        # From degree k-1 to k; the last `der` steps take a derivative instead.
        diff = k > DEGREE - der
        carry = np.zeros(len(x))
        for j in range(k):
            lo, hi = t[i - k + 1 + j], t[i + 1 + j]
            f = N[:, j] / (hi - lo)
            if diff:
                N[:, j] = carry - k * f
                carry = k * f
            else:
                N[:, j] = carry + (hi - x) * f
                carry = (x - lo) * f
        N[:, k] = carry
    return i - DEGREE, N


def _table(rows, cols, vals, width) -> sp.csr_matrix:
    ptr = np.arange(0, vals.size + 1, vals.shape[1])
    return sp.csr_matrix((vals.ravel(), cols.ravel(), ptr), shape=(rows, width))


def _design(x, t, der=0):
    """Sparse basis values (or derivatives) at x, one column per control point."""
    i, N = _basis(x, t, der)
    return _table(len(i), i[:, None] + np.arange(4), N, len(t) - 4)


def _tensor(uv, tu, tv, du=0, dv=0):
    """One row per (u, v) point, one column per control point of the surface."""
    (i, A), (j, B) = _basis(uv[:, 0], tu, du), _basis(uv[:, 1], tv, dv)
    k = np.arange(4)
    cols = (i[:, None, None] + k[:, None]) * (len(tv) - 4) + j[:, None, None] + k
    return _table(len(i), cols.reshape(len(i), 16), (A[:, :, None] * B[:, None, :]).reshape(len(i), 16),
                  (len(tu) - 4) * (len(tv) - 4))


_GAUSS = np.polynomial.legendre.leggauss(4)


def _gram(t, der):
    x, w = _GAUSS
    kn = np.unique(t)
    mid, half = (kn[1:] + kn[:-1]) / 2, (kn[1:] - kn[:-1]) / 2
    q = (mid[:, None] + half[:, None] * x).ravel()
    D = _design(q, t, der)
    return (D.T @ sp.diags((half[:, None] * w).ravel()) @ D).tocsr()


@dataclass
class Surface:
    tu: np.ndarray
    tv: np.ndarray
    poles: np.ndarray                    # (nu, nv, 3)

    def at(self, uv, du=0, dv=0) -> np.ndarray:
        uv = np.asarray(uv, float)
        (i, A), (j, B) = _basis(uv[:, 0], self.tu, du), _basis(uv[:, 1], self.tv, dv)
        k = np.arange(4)
        P = self.poles[(i[:, None] + k)[:, :, None], (j[:, None] + k)[:, None, :]]
        return np.matmul(A[:, None, :], np.matmul(B[:, None, None, :], P)[:, :, 0])[:, 0]

    def frame(self, uv):
        """(points, u tangents, v tangents) in one go."""
        uv = np.asarray(uv, float)
        (i, A), (j, B) = _basis(uv[:, 0], self.tu), _basis(uv[:, 1], self.tv)
        dA, dB = _basis(uv[:, 0], self.tu, 1)[1], _basis(uv[:, 1], self.tv, 1)[1]
        k = np.arange(4)
        P = self.poles[(i[:, None] + k)[:, :, None], (j[:, None] + k)[:, None, :]]
        row = np.matmul(B[:, None, None, :], P)[:, :, 0]
        return (np.matmul(A[:, None, :], row)[:, 0], np.matmul(dA[:, None, :], row)[:, 0],
                np.matmul(A[:, None, :], np.matmul(dB[:, None, None, :], P)[:, :, 0])[:, 0])

    def normals(self, uv) -> np.ndarray:
        _, a, b = self.frame(uv)
        n = np.cross(a, b)
        return n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]

    def footpoints(self, P, uv, steps: int = 4) -> np.ndarray:
        """(u, v) of the closest surface points, starting from a close guess."""
        uv = np.array(uv, float)
        lo, hi = [self.tu[0], self.tv[0]], [self.tu[-1], self.tv[-1]]
        for _ in range(steps):
            at, a, b = self.frame(uv)
            r = P - at
            aa, ab, bb = (np.einsum("ij,ij->i", x, y) for x, y in ((a, a), (a, b), (b, b)))
            ra, rb = np.einsum("ij,ij->i", r, a), np.einsum("ij,ij->i", r, b)
            den = np.maximum(aa * bb - ab * ab, 1e-12)
            uv += np.column_stack([(bb * ra - ab * rb) / den, (aa * rb - ab * ra) / den])
            uv = np.clip(uv, lo, hi)
        return uv


def _corner_ramp(P, corners) -> np.ndarray:
    """1 along a border, easing off close to a corner (see SMOOTH_PULL)."""
    if len(corners) == 0:
        return np.ones(len(P))
    d = np.linalg.norm(P[:, None] - np.asarray(corners)[None], axis=2).min(1)
    return np.clip((d / CORNER_RAMP_MM) ** 2, CORNER_FLOOR, 1.0)


def _spacing(P) -> np.ndarray:
    """Length of border each border point stands for."""
    d = np.linalg.norm(np.diff(P, axis=0), axis=1)
    d = np.minimum(d, 4 * np.median(d))          # the jump from one edge to the next is no border
    return (np.r_[d[:1], d] + np.r_[d, d[-1:]]) / 2


def fair_length(area: float) -> float:
    return max(FAIR_MIN_MM, FAIR_SIZE_SHARE * float(np.sqrt(max(area, 0.0))))


def _factor(A):
    """Factors of a symmetric system that needs no pivoting: positive definite, or
    that with a negative block (quasi-definite). About six times faster than
    SuperLU's defaults, which reckon with an unsymmetric one."""
    return splu(A.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True})


def _solve(tu, tv, uv, P, w, fair, border):
    """The stiff surface through the scan, then the least local change that ties it
    to its border.

    Asking one solve for both lets every small wobble of the border travel deep
    into a stiff patch. Here the border's own demands die out within a few TIE_MM,
    and the inside stays what the scan says."""
    G = [_gram(tu, k) for k in range(4)], [_gram(tv, k) for k in range(4)]
    third = (sp.kron(G[0][3], G[1][0]) + 3 * sp.kron(G[0][2], G[1][1])
             + 3 * sp.kron(G[0][1], G[1][2]) + sp.kron(G[0][0], G[1][3]))
    second = sp.kron(G[0][2], G[1][0]) + 2 * sp.kron(G[0][1], G[1][1]) + sp.kron(G[0][0], G[1][2])
    B = _tensor(uv, tu, tv)
    H = (B.T @ sp.diags(w) @ B + fair ** 6 * third + 1e-5 * fair ** 4 * second).tocsc()
    shape = (len(tu) - 4, len(tv) - 4, 3)
    b = B.T @ (w[:, None] * P)
    if border is None:
        return _factor(H).solve(b).reshape(shape)
    buv, bP, bn, corners = border
    k = np.flatnonzero(np.isfinite(bn).all(1))
    ramp = _corner_ramp(bP[k], corners)
    slopes = [_tensor(buv[k], tu, tv, du, dv) for du, dv in ((1, 0), (0, 1))]
    C0 = _tensor(buv, tu, tv)
    # First the scan and the border as equals: a stiff surface is least sure of
    # itself at its rim, and there the border knows better.
    step = _spacing(bP)
    H1 = H + C0.T @ sp.diags(step * BORDER_WIDTH_MM) @ C0
    b1 = b + C0.T @ ((step * BORDER_WIDTH_MM)[:, None] * bP)
    H1 = sp.block_diag([H1] * 3).tocsc()
    if len(k):
        pull = np.sqrt(ramp * step[k] * BORDER_WIDTH_MM) * SLOPE_LEVER_MM
        for D in slopes:
            T = sp.hstack([sp.diags(pull * bn[k, c]) @ D for c in range(3)]).tocsr()
            H1 = H1 + T.T @ T
    own = _factor(H1).solve(b1.T.ravel()).reshape(3, -1).T
    # Then exactly on the border.
    C, d = sp.block_diag([C0] * 3).tocsr(), (bP - C0 @ own).T.ravel()
    near = sp.kron(G[0][0], G[1][0]) + TIE_MM ** 4 * second
    H3 = sp.block_diag([near] * 3).tocsc()
    n = near.shape[0]
    g = np.zeros(3 * n)
    if len(k):
        pull = np.sqrt(SMOOTH_PULL * ramp)
        for D in slopes:
            T = sp.hstack([sp.diags(pull * bn[k, c]) @ D for c in range(3)]).tocsr()
            H3 = H3 + T.T @ T
            g -= T.T @ (pull * np.einsum("ij,ij->i", bn[k], D @ own))
    # Saddle-point system; the small negative block copes with border rows that
    # say the same thing twice, and the outer steps take its effect back out.
    m = len(d)
    lu = _factor(sp.bmat([[H3, C.T], [C, -HOLD_SOFTNESS * sp.eye(m)]]))
    y = np.zeros(m)
    for _ in range(HOLD_STEPS):
        sol = lu.solve(np.r_[g, d - HOLD_SOFTNESS * y])
        x, y = sol[:3 * n], sol[3 * n:]
    return (own + x.reshape(3, n).T).reshape(shape)


@dataclass
class Filled:
    surface: Surface
    residual: np.ndarray                 # signed distance of each scan point
    foot: np.ndarray                     # its (u, v) on the surface
    fair_mm: float
    border_gap_mm: float = 0.0
    border_angle_deg: float = 0.0
    gap_at: np.ndarray | None = None     # where each of the two is worst
    turn_at: np.ndarray | None = None


def fill(flat: Unrolled, points, weights, *, area: float, border=None, fine=()) -> Filled:
    """Fit the surface. `border` is (uv, points, normals, corner points); a row of
    NaN normals asks for touch only (a real edge), a finite one for a smooth
    joint as well. The grid is finer round the layout points `fine`."""
    fine = np.asarray(fine, float).reshape(-1, 2)
    P, w = np.asarray(points, float), np.asarray(weights, float)
    uv = flat.uv if len(flat.uv) == len(P) else flat.locate(P)
    if len(P) < 9 or not np.isfinite(P).all() or not np.isfinite(uv).all():
        raise FillError("too few usable scan points")
    if border is not None and not (np.isfinite(border[0]).all() and np.isfinite(border[1]).all()):
        raise FillError("a border point is not a finite number")
    w = w * (area / max(float(w.sum()), 1e-12))
    allv = uv if border is None else np.vstack([uv, border[0]])
    lo, hi = allv.min(0), allv.max(0)
    span = np.maximum(hi - lo, 1e-6)
    pad = np.maximum(UV_PAD_SHARE * span, 0.2)
    lo, hi, span = lo - pad, hi + pad, span + 2 * pad
    fair = fair_length(area)
    cell = float(span.max()) / GRID_CELLS_START
    if border is not None:
        # The last small move onto the border is a local one: too coarse a grid
        # spreads it over the patch and off the scan.
        cell = max(min(cell, BORDER_CELL_MM), GRID_MIN_CELL_MM)
    best = None
    while True:
        cells = np.clip(np.ceil(span / cell).astype(int), 3, GRID_CELLS_MAX)
        tu, tv = _knots(lo[0], hi[0], cells[0], fine[:, 0]), _knots(lo[1], hi[1], cells[1], fine[:, 1])
        try:
            s = Surface(tu, tv, _solve(tu, tv, uv, P, w, fair, border))
        except RuntimeError as exc:
            raise FillError(f"the surface could not be solved: {exc}") from exc
        if border is None:
            gap, ang, gap_at, turn_at = 0.0, 0.0, None, None
        else:
            off = np.linalg.norm(s.at(border[0]) - border[1], axis=1)
            gap, gap_at = float(off.max()), border[1][int(off.argmax())]
            k = np.isfinite(border[2]).all(1)
            ang, turn_at = 0.0, None
            if k.any():
                c = np.einsum("ij,ij->i", s.normals(border[0][k]), border[2][k])
                ang, turn_at = float(np.degrees(np.arccos(np.clip(c.min(), -1, 1)))), border[1][k][int(c.argmin())]
        if best is None or gap < best[1]:
            best = (s, gap, ang, gap_at, turn_at)
        if gap <= BORDER_GOAL_MM or cells.max() >= GRID_CELLS_MAX or cell <= GRID_MIN_CELL_MM:
            break
        cell = max(cell / 1.6, GRID_MIN_CELL_MM)
    s, gap, ang, gap_at, turn_at = best
    if not np.isfinite(s.poles).all():
        raise FillError("the surface did not come out finite")
    foot = s.footpoints(P, uv)
    res = np.einsum("ij,ij->i", P - s.at(foot), s.normals(foot))
    return Filled(s, res, foot, fair, gap, ang, gap_at, turn_at)
