"""Stage 60's patch route: curved areas filled between their neighbours' edges.

Every shape here has a known true surface, so the checks are against the truth:
no gap, no crease where the part is smooth, a crease where it has one, scan
texture left out, and a refusal, never triangles, when it cannot be done.
"""
import json
from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

from curved_parts import CURVED_PARTS
from fairsolid.geom import Frame
from fairsolid.label_net import NetError, closed_scan, split_long_edges
from fairsolid.net_edges import _farthest, smooth_curve
from fairsolid.net_solid import _between, _crossing, _folded_area, _outline_ok, _worst
from fairsolid.patch_fill import FillError, fill, unroll
from fairsolid.scan_local import ScanSurface
from fairsolid.stages import s60_assemble
from fairsolid.stages.s60_assemble import assemble
from fairsolid.stages.s70_deviate import compare
from fairsolid.solid_tidy import AssemblyError

TOL = 0.05


def _bent_sheet(turn_deg, r=6.0, length=20.0, step=0.5):
    """Part of a round, as (points, faces, angle of each point, normals)."""
    turn = np.radians(turn_deg)
    a = np.linspace(-turn / 2, turn / 2, int(r * turn / step) + 1)
    z = np.linspace(0, length, int(length / step) + 1)
    A, Z = (x.ravel() for x in np.meshgrid(a, z, indexing="ij"))
    i = np.arange(len(A)).reshape(len(a), len(z))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    F = np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])])
    N = np.column_stack([np.cos(A), np.sin(A), np.zeros(len(A))])
    return r * N + np.column_stack([np.zeros((len(A), 2)), Z]), F, i, N


def _rim(i):
    return np.r_[i[0], i[1:, -1], i[-1, -2::-1], i[-2:0:-1, 0]]


# == one patch ===============================================================

@pytest.mark.parametrize("turn", [60, 150, 200])
def test_one_patch_folds_and_meets_its_border(turn):
    """A height over a flat plane cannot turn past 90 degrees a side; this can."""
    V, F, i, N = _bent_sheet(turn)
    flat = unroll(V, F)
    rim = _rim(i)
    corners = V[[i[0, 0], i[0, -1], i[-1, 0], i[-1, -1]]]
    got = fill(flat, V, np.ones(len(V)), area=6 * np.radians(turn) * 20,
               border=(flat.locate(V[rim]), V[rim], N[rim], corners))
    assert got.border_gap_mm < 2e-3
    assert got.border_angle_deg < 1.5
    assert np.abs(got.residual).max() < 0.035
    mid = got.surface.at(flat.uv[[i[len(i) // 2, 5]]])[0]
    assert np.linalg.norm(mid[:2]) == pytest.approx(6.0, abs=0.02)


def test_scan_texture_is_not_copied():
    V, F, i, N = _bent_sheet(100)
    wave = 0.05 * np.sin(V[:, 2] * 2 * np.pi / 3.0)

    def radius(P):
        got = fill(unroll(P, F), P, np.ones(len(P)), area=6 * np.radians(100) * 20)
        return np.linalg.norm(got.surface.at(got.foot)[:, :2], axis=1)
    left = radius(V + wave[:, None] * N) - radius(V)
    inside = (V[:, 2] > 3) & (V[:, 2] < 17)
    assert np.std(left[inside]) < 0.1 * np.std(wave)


def test_bad_points_are_refused():
    V, F, i, N = _bent_sheet(60)
    flat = unroll(V, F)
    bad = V.copy()
    bad[7, 1] = np.nan
    with pytest.raises(FillError):
        fill(flat, bad, np.ones(len(V)), area=100.0)
    rim = _rim(i)
    P = V[rim].copy()
    P[3] = np.inf
    with pytest.raises(FillError):
        fill(flat, V, np.ones(len(V)), area=100.0, border=(flat.locate(V[rim]), P, N[rim], P[:0]))
    small, sf, *_ = _bent_sheet(30, r=1.0, length=0.5)
    with pytest.raises(FillError):
        fill(unroll(small, sf), small, np.ones(len(small)), area=0.5)


# == whole parts through the stage ===========================================

def _files(tmp_path, mesh, labels, areas):
    mesh.export(tmp_path / "10_clean.ply")
    Frame().save(tmp_path / "20_frame.json")
    (tmp_path / "30_fit.json").write_text(json.dumps(
        {"areas": areas, "tolerance": {"value_mm": TOL}, "noise_floor_mm": 0.02}))
    np.save(tmp_path / "30_labels.npy", labels)
    return [tmp_path / n for n in ("10_clean.ply", "20_frame.json", "30_fit.json",
                                   "30_labels.npy", "60_part.step")]


@pytest.fixture(scope="module", params=sorted(CURVED_PARTS))
def built(request, tmp_path_factory):
    solid, mesh, labels, areas = CURVED_PARTS[request.param]()
    paths = _files(tmp_path_factory.mktemp(request.param), mesh, labels, areas)
    return request.param, solid, areas, paths, assemble(*paths)


def test_curved_part_is_one_closed_accurate_solid(built):
    name, truth, areas, paths, rep = built
    assert rep["method"] == "patches" and rep["refused_routes"] == {}
    s = rep["solid"]
    assert (s["n_solids"], s["valid"], s["closed"]) == (1, True, True)
    assert s["volume_mm3"] == pytest.approx(truth.Volume(), rel=2e-3)
    dev = compare(paths[4], paths[0], paths[1], tol=TOL)
    assert dev["verdict"] == "PASS"


def test_curved_part_is_not_facets(built):
    """Few, large faces; the fitted flats and rounds are still true ones."""
    import cadquery as cq
    name, truth, areas, paths, rep = built
    faces = cq.importers.importStep(str(paths[4])).val().Faces()
    kinds = [f.geomType() for f in faces]
    fitted = [a for a in areas if a["kind"] != "spline"]
    assert kinds.count("BSPLINE") == rep["n_patches"] <= 20
    assert kinds.count("PLANE") + kinds.count("CYLINDER") >= len(fitted)
    assert set(rep["solid"]["areas_used"]) == {a["id"] for a in fitted}


def test_joints_have_no_gap_and_no_false_crease(built):
    name, truth, areas, paths, rep = built
    borders = json.loads(paths[4].with_name("60_borders.json").read_text())
    assert len(borders) == rep["joints"]["count"]
    assert max(b["gap_mm"] for b in borders) < 0.02
    smooth = [b["angle_deg"] for b in borders if b["smooth"]]
    if name == "crowned":
        # The dome meets four walls at a real edge: that edge must stay.
        assert not smooth
        assert min(b["angle_deg"] for b in borders) > 60
    else:
        assert smooth and max(smooth) < 3.0


# == refusals ================================================================

def test_scan_with_a_missing_curved_piece_is_refused():
    _, mesh, labels, areas = CURVED_PARTS["rolled_nose"]()
    keep = np.linalg.norm(mesh.triangles_center - [9, 12, 0], axis=1) > 5
    torn = trimesh.Trimesh(mesh.vertices, mesh.faces[keep], process=False)
    with pytest.raises(NetError):
        closed_scan(torn, labels[keep], areas, TOL)


def test_failed_patches_leave_no_step_and_say_why(tmp_path, monkeypatch):
    _, mesh, labels, areas = CURVED_PARTS["rolled_nose"]()
    paths = _files(tmp_path, mesh, labels, areas)

    def broken(*a, **k):
        raise AssemblyError("a patch would not settle")
    monkeypatch.setattr(s60_assemble, "assemble_patches", broken)
    with pytest.raises(AssemblyError, match="would not settle.*Cells:"):
        assemble(*paths)
    assert not list(tmp_path.glob("60_*"))


def test_long_scan_edges_are_split_without_opening_the_scan():
    box = trimesh.creation.box((30.0, 20.0, 3.0))
    fine, lab = split_long_edges(box, np.arange(12), 2.0)
    assert fine.is_watertight and fine.is_winding_consistent
    assert fine.volume == pytest.approx(1800.0) and fine.edges_unique_length.max() <= 2.0
    for k in range(12):
        assert np.allclose(fine.face_normals[lab == k], box.face_normals[k])


def test_scan_average_does_not_shoot_off_with_too_few_points():
    """A strip a few points wide cannot carry a curved fit."""
    box = trimesh.creation.box((30.0, 20.0, 3.0))
    lab = np.arange(12)
    net = SimpleNamespace(mesh=box, lab=lab, normals=np.asarray(box.face_normals))
    P = np.array([[1.0, 2.0, 1.6], [-4.0, 3.0, 1.4]])
    top = np.flatnonzero(box.face_normals[:, 2] > 0.9)
    pos, n, _ = ScanSurface(net).at(P, top, 14)
    assert np.allclose(pos[:, 2], 1.5, atol=1e-6) and np.allclose(n, [0, 0, 1], atol=1e-6)


def test_crossed_outline_is_caught_and_located():
    t = np.linspace(0, 2 * np.pi, 80, endpoint=False)
    eight = np.column_stack([10 * np.sin(t), 5 * np.sin(2 * t + 0.02)])
    assert not _outline_ok([np.vstack([eight, eight[:1]])])
    spot = _crossing(eight, np.column_stack([eight, np.full(80, 7.0)]))
    assert np.linalg.norm(spot - [0, 0, 7]) < 1.0


def test_edge_that_takes_the_long_way_round_is_seen_from_its_own_side():
    """Every scan point is near the full circle; most of the circle is not near the scan."""
    a = np.linspace(0, 0.5, 20)
    scan = np.column_stack([np.cos(a), np.sin(a), np.zeros(20)]) * 10
    b = np.linspace(-0.05, 2 * np.pi, 200)
    long = np.column_stack([np.cos(b), np.sin(b), np.zeros(200)]) * 10
    assert _farthest(scan, long) < 0.01 and _farthest(long, scan) > 15


def test_wild_border_point_does_not_break_the_curve():
    P = np.column_stack([np.linspace(0, 10, 25), np.zeros((25, 2))])
    P[12, 1] = 900.0
    out = smooth_curve(P, P[0], P[-1], 100, knot_mm=2.0)
    assert out.shape == (101, 3) and np.isfinite(out).all()


def test_surface_that_leaves_its_border_between_samples_is_seen():
    """One real patch met its border at every sample and swung 2.3 mm between them."""
    knots, ctrl = np.repeat([0.0, 1.0], 4), np.outer(np.arange(4), [10 / 3, 0, 0])
    edge = SimpleNamespace(points=np.column_stack([np.linspace(0, 10, 11), np.zeros((11, 2))]),
                           spline=(knots, ctrl), smooth=False)
    wavy = SimpleNamespace(at=lambda uv: np.column_stack([uv, 0.5 * np.sin(np.pi * uv[:, 0])]))
    at_samples = edge.points[:, :2], edge.points
    assert _worst(wavy, at_samples)[0] < 1e-9
    gap, spot = _worst(wavy, _between(SimpleNamespace(edges=[edge]), {0: (knots, ctrl[:, :2])}))
    assert gap > 0.4
    assert abs(spot[0] - round(spot[0])) > 0.2


def test_fold_is_measured_where_the_surface_faces_back():
    V, F, i, _ = _bent_sheet(60)
    flat = unroll(V, F)
    good = fill(flat, V, np.ones(len(V)), area=120.0).surface
    back = type(good)(good.tu, good.tv, good.poles[::-1])
    mid = flat.uv.mean(0)
    box = mid + np.array([[-2, -2], [2, -2], [2, 2], [-2, 2.0]])
    assert _folded_area(good, good, box, mid) == 0
    assert _folded_area(back, good, box, mid) == pytest.approx(16.0, rel=0.1)
