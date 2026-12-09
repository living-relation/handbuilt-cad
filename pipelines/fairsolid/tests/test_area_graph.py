"""Area graph: which fitted areas touch on the scan (stage 60's topology hint).

Built on a finely meshed box whose six sides are the six "areas". Relationships
are asserted (each side touches exactly its four neighbours, never the opposite
side), not fixed counts of faces or lengths.
"""
import numpy as np
import pytest
import trimesh

from fairsolid.area_graph import build_area_graph

SIZE = (40.0, 30.0, 20.0)


def _box():
    mesh = trimesh.creation.box(extents=SIZE)
    for _ in range(4):
        mesh = mesh.subdivide()
    n = mesh.face_normals
    side = np.argmax(np.abs(n), axis=1) * 2 + (n[np.arange(len(n)), np.argmax(np.abs(n), axis=1)] > 0)
    return mesh, side.astype(np.int32)


def _opposite(a: int) -> int:
    return a ^ 1


def test_each_side_touches_its_four_neighbours():
    mesh, lab = _box()
    g = build_area_graph(mesh, lab)
    for a in range(6):
        nb = g.neighbours(a)
        assert len(nb) == 4
        assert _opposite(a) not in nb
        assert a not in nb


def test_border_length_matches_box_edges():
    mesh, lab = _box()
    g = build_area_graph(mesh, lab)
    edge_len = {frozenset((0, 2)): SIZE[2], frozenset((0, 4)): SIZE[1],
                frozenset((2, 4)): SIZE[0]}
    for (a, b), info in g.edges.items():
        key = frozenset((a & ~1, b & ~1))
        assert info["length_mm"] == pytest.approx(edge_len[key], rel=1e-6)
        assert info["direct"]


def test_thin_unlabelled_band_still_joins_areas():
    mesh, lab = _box()
    c = mesh.triangles_center
    band = (np.abs(c[:, 0] - SIZE[0] / 2) < 2.0) & (lab != 1)
    lab = lab.copy()
    lab[band] = -1
    g = build_area_graph(mesh, lab)
    assert 1 in g.neighbours(2)
    assert not g.edges[(1, 2)]["direct"]


def test_area_with_no_faces_is_reported_missing():
    mesh, lab = _box()
    lab = lab.copy()
    lab[lab == 5] = -1
    g = build_area_graph(mesh, lab, expected=range(6), max_gap_steps=2)
    assert g.missing == [5]


def test_wide_unlabelled_region_is_not_bridged():
    mesh, lab = _box()
    lab = lab.copy()
    lab[lab == 5] = -1
    g = build_area_graph(mesh, lab, max_gap_steps=2)
    assert all(_opposite(a) not in g.neighbours(a) for a in range(5))


def test_labels_must_match_faces():
    mesh, lab = _box()
    with pytest.raises(ValueError):
        build_area_graph(mesh, lab[:-1])


def test_labels_must_be_integers():
    mesh, lab = _box()
    with pytest.raises(ValueError):
        build_area_graph(mesh, lab.astype(float) + 0.5)
