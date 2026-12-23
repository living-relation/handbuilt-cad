"""The scan's own surface at a point: a small averaged quadratic (stage 60).

Used for the smooth borders between patches. A patch fitted on its own is least
certain right at its rim, so the shared edge and slope of a smooth joint are
read from the scan on both sides at once instead. Averaging over a few dozen
scan points keeps noise and texture out of the edge.
"""
from __future__ import annotations

import numpy as np

NEIGHBOURS = 60
# Close to a real edge only this many, so the edge's own rounding is seen.
EDGE_NEIGHBOURS = 14
SAME_SIDE_COS = 0.3
MIN_FIT_POINTS = 8


class ScanSurface:
    def __init__(self, net):
        self.net = net
        self.V = np.asarray(net.mesh.vertices, float)
        self.F = np.asarray(net.mesh.faces)
        self._sets: dict[tuple, tuple] = {}

    def forget(self) -> None:
        """Call after the regions have changed."""
        self._sets.clear()

    def _near(self, regions):
        """Points, normals and search tree of these regions' own part of the scan.

        Only their faces count: next to a real edge, points from round the corner
        would tilt and round off the average."""
        from scipy.spatial import cKDTree
        key = tuple(sorted(regions))
        if key not in self._sets:
            mask = np.isin(self.net.lab, key)
            F = self.F[mask]
            used, F = np.unique(F, return_inverse=True)
            F, fn = F.reshape(-1, 3), self.net.normals[mask]
            n = sum(np.column_stack([np.bincount(F[:, k], fn[:, c], len(used)) for c in range(3)])
                    for k in range(3))
            N = n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
            self._sets[key] = (self.V[used], N, cKDTree(self.V[used]))
        return self._sets[key]

    def at(self, P, regions, count: int = NEIGHBOURS):
        """(points on the averaged surface nearest P, outward normals, rms misfit)."""
        P = np.asarray(P, float).reshape(-1, 3)
        V, N, tree = self._near(regions)
        dist, idx = tree.query(P, k=min(count, len(V)))
        width = dist[:, -1:] / 1.5
        w = np.exp(-(dist / np.maximum(width, 1e-9)) ** 2)
        near = N[idx[:, :6]].sum(1)
        n = near / np.maximum(np.linalg.norm(near, axis=1), 1e-12)[:, None]
        Q = V[idx]
        # The far wall of a thin part is close by but faces the other way.
        w = w * (np.einsum("ijk,ik->ij", N[idx], n) > SAME_SIDE_COS)
        pos = P.copy()
        for _ in range(2):
            u = np.cross(n, np.eye(3)[np.argmin(np.abs(n), axis=1)])
            u /= np.linalg.norm(u, axis=1)[:, None]
            v = np.cross(n, u)
            X = Q - pos[:, None]
            x, y, h = (np.einsum("ijk,ik->ij", X, a) for a in (u, v, n))
            s = np.maximum(dist[:, -1:], 1e-9)
            a, b = x / s, y / s
            A = np.stack([np.ones_like(a), a, b, a * a, a * b, b * b], axis=2)
            AtW = np.einsum("ijk,ij->ikj", A, w)
            M = AtW @ A + 1e-9 * np.eye(6)
            c = np.linalg.solve(M, np.einsum("ikj,ij->ik", AtW, h)[..., None])[..., 0]
            # Too few points on this side to carry a curved fit (a thin strip, or
            # most neighbours facing away): it would shoot off, so take their mean.
            wild = ((w > 1e-3).sum(1) < MIN_FIT_POINTS) | (np.abs(h[:, 0] - c[:, 0]) > s[:, 0])
            if wild.any():
                c[wild] = 0.0
                c[wild, 0] = ((w * h).sum(1) / np.maximum(w.sum(1), 1e-12))[wild]
            rms = np.sqrt((w * (np.einsum("ijk,ik->ij", A, c) - h) ** 2).sum(1) / np.maximum(w.sum(1), 1e-12))
            pos = pos + c[:, :1] * n
            t = n - (c[:, 1:2] * u + c[:, 2:3] * v) / s
            n = t / np.linalg.norm(t, axis=1)[:, None]
        return pos, n, rms
