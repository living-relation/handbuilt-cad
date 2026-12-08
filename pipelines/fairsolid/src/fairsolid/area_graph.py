"""Which fitted areas touch each other on the scan - stage 60's topology hint.

Stage 30 labels every face of the averaged scan with the area it belongs to
(30_labels.npy, -1 = "other"). Two areas that share mesh edges are neighbours,
and only neighbours are allowed to trim each other when stage 60 builds the
solid. That keeps a far-away plane from slicing through the whole part and
multiplying cells for nothing.

Between two fitted areas there is usually a thin unlabelled band: the edge
faces stage 30 refuses to judge, fillets it skipped, scan noise at a corner.
Labels are therefore grown a few face steps into unlabelled faces first, so a
band of a couple of faces still joins its two sides. A wide unlabelled region
(an area that was never fitted) is NOT bridged: growth stops after
`max_gap_steps`, and such a gap is reported rather than guessed over.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np
import trimesh

# Face steps a label may grow into unlabelled faces. Stage 30's edge bands are
# one to three faces wide on the reference scans; 4 joins those with margin
# while a genuinely unfitted area (tens of faces across) stays a gap.
GAP_STEPS = 4

# A border counts as "direct" when at least this share of its length runs
# between faces that stage 30 itself labelled (not grown labels).
DIRECT_SHARE = 0.5


@dataclass
class AreaGraph:
    edges: dict[tuple[int, int], dict]
    grown: np.ndarray
    missing: list[int] = field(default_factory=list)

    def neighbours(self, area: int) -> set[int]:
        return {b if a == area else a for a, b in self.edges if area in (a, b)}

    def to_json(self) -> dict:
        return {
            "edges": [{"areas": [a, b], **info} for (a, b), info in sorted(self.edges.items())],
            "missing": list(self.missing),
        }


def _check_labels(mesh: trimesh.Trimesh, labels) -> np.ndarray:
    lab = np.asarray(labels)
    if lab.ndim != 1 or len(lab) != len(mesh.faces):
        raise ValueError(f"labels has shape {lab.shape}; the mesh has {len(mesh.faces)} faces")
    if not np.issubdtype(lab.dtype, np.integer):
        if not np.all(np.isfinite(lab)) or np.any(lab != np.round(lab)):
            raise ValueError("labels must be whole area ids")
    return lab.astype(np.int64)


def _grow(lab: np.ndarray, adj: np.ndarray, steps: int) -> np.ndarray:
    grown = lab.copy()
    for _ in range(max(0, int(steps))):
        a, b = adj[:, 0], adj[:, 1]
        fill_b = (grown[a] >= 0) & (grown[b] < 0)
        fill_a = (grown[b] >= 0) & (grown[a] < 0)
        if not (fill_a.any() or fill_b.any()):
            break
        tgt = np.concatenate([b[fill_b], a[fill_a]])
        src = np.concatenate([grown[a[fill_b]], grown[b[fill_a]]])
        order = np.lexsort((src, tgt))
        tgt, src = tgt[order], src[order]
        first = np.r_[True, tgt[1:] != tgt[:-1]]
        grown[tgt[first]] = src[first]
    return grown


def build_area_graph(mesh: trimesh.Trimesh, labels, *, expected: Iterable[int] | None = None,
                     max_gap_steps: int = GAP_STEPS) -> AreaGraph:
    """Neighbour graph of the labelled areas, with shared border lengths in mm."""
    lab = _check_labels(mesh, labels)
    adj = np.asarray(mesh.face_adjacency, dtype=np.int64).reshape(-1, 2)
    edge_v = np.asarray(mesh.face_adjacency_edges, dtype=np.int64).reshape(-1, 2)
    verts = np.asarray(mesh.vertices, dtype=float)
    seg = np.linalg.norm(verts[edge_v[:, 0]] - verts[edge_v[:, 1]], axis=1)

    grown = _grow(lab, adj, max_gap_steps)
    ga, gb = grown[adj[:, 0]], grown[adj[:, 1]]
    cross = (ga >= 0) & (gb >= 0) & (ga != gb)
    direct = cross & (lab[adj[:, 0]] == ga) & (lab[adj[:, 1]] == gb)

    edges: dict[tuple[int, int], dict] = {}
    lo, hi = np.minimum(ga, gb)[cross], np.maximum(ga, gb)[cross]
    for a, b, length, is_direct in zip(lo.tolist(), hi.tolist(), seg[cross].tolist(),
                                       direct[cross].tolist()):
        info = edges.setdefault((a, b), {"length_mm": 0.0, "direct_mm": 0.0})
        info["length_mm"] += length
        if is_direct:
            info["direct_mm"] += length
    for info in edges.values():
        info["direct"] = bool(info["direct_mm"] >= DIRECT_SHARE * info["length_mm"])
        info["length_mm"] = round(info["length_mm"], 6)
        info["direct_mm"] = round(info["direct_mm"], 6)

    present = set(np.unique(lab[lab >= 0]).tolist())
    missing = sorted(set(int(x) for x in expected) - present) if expected is not None else []
    return AreaGraph(edges=edges, grown=grown, missing=missing)
