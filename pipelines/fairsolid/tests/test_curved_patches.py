"""Stage 60's patch route: curved areas filled between their neighbours' edges.

Every shape here has a known true surface, so the checks are against the truth:
no gap, no crease where the part is smooth, a crease where it has one, scan
texture left out, and a refusal, never triangles, when it cannot be done.
"""
import json
import re
from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

from curved_parts import CURVED_PARTS
from fairsolid.geom import Frame
from fairsolid.label_net import Exact, Net, NetError, build_net, closed_scan, smooth_normals, split_long_edges, tidy
from fairsolid import net_solid
from fairsolid.net_joints import spline_through
from fairsolid.net_edges import Corner, Edge, EdgeNet, _farthest, smooth_curve
from fairsolid.net_solid import _between, _crossing, _folded_area, _outline_ok, _worst
from fairsolid.patch_fill import FillError, Unrolled, fill, unroll
from fairsolid.region_plan import is_disc, iron, recut, smooth_ground, split_region
from fairsolid.scan_local import ScanSurface
from fairsolid.scan_tunnels import close_tunnels, drop_short_edges
from fairsolid.stages import s60_assemble
from fairsolid.stages.s60_assemble import assemble
from fairsolid.stages.s70_deviate import compare
from fairsolid.solid_tidy import AssemblyError, write_step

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
        # The dome meets four walls and a hole at a real edge: those edges must stay.
        # Only the two cuts across the ring-shaped dome itself are smooth.
        assert len(smooth) <= 2 and max(smooth) < 1.0
        assert min(b["angle_deg"] for b in borders if not b["smooth"]) > 60
    else:
        assert smooth and max(smooth) < 3.0


def test_the_file_says_how_close_its_borders_are_held(built):
    """A file that claims more than the borders hold makes the program that opens it
    redraw them: on the pump hanger scan three came back up to 0.46 mm loose."""
    import cadquery as cq
    from OCP.BRep import BRep_Tool
    from OCP.TopoDS import TopoDS
    paths = built[3]
    assert _claimed_accuracy(paths[4]) == pytest.approx(net_solid.MAX_GAP_MM)
    opened = cq.importers.importStep(str(paths[4])).val()
    assert opened.isValid()
    assert max(BRep_Tool.Tolerance_s(TopoDS.Edge_s(e.wrapped)) for e in opened.Edges()) < net_solid.OPEN_MM


def _claimed_accuracy(step):
    return float(re.search(r"UNCERTAINTY_MEASURE_WITH_UNIT\(\s*LENGTH_MEASURE\(([^)]*)\)", step.read_text())[1])


def test_the_accuracy_of_one_file_does_not_stick_to_the_next(tmp_path):
    import cadquery as cq
    box = cq.Workplane().box(5, 5, 5).val().wrapped
    write_step(box, tmp_path / "patches.step", 0.02)
    write_step(box, tmp_path / "cells.step")
    assert _claimed_accuracy(tmp_path / "patches.step") == pytest.approx(0.02)
    assert _claimed_accuracy(tmp_path / "cells.step") < 0.01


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


def test_dents_in_a_flat_part_are_not_taken_for_curves():
    """Little curved ground that no smooth surface fits is scan damage; a real
    curve of the same size keeps the patch route."""
    box = trimesh.creation.box((30.0, 20.0, 10.0)).subdivide_to_size(1.0)
    labels = np.zeros(len(box.faces), int)
    labels[(box.triangles_center[:, 2] > 4.9) & (np.linalg.norm(box.triangles_center[:, :2], axis=1) < 4)] = 1
    areas = [{"id": 0, "kind": "plane", "within_tol": True}, {"id": 1, "kind": "spline", "within_tol": False}]
    assert s60_assemble._only_dents(box, labels, areas, [1])
    areas[1]["within_tol"] = True
    assert not s60_assemble._only_dents(box, labels, areas, [1])
    areas[1]["within_tol"] = False
    labels[box.triangles_center[:, 2] > 4.9] = 1                     # a whole side: not a dent
    assert not s60_assemble._only_dents(box, labels, areas, [1])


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


# == thin, rough scans =======================================================

def _pierced_plate(holes):
    """A thin plate scanned at 1 mm, with square tunnels: (mesh, labels)."""
    n, t = 24, 1.0
    g = np.zeros((n, n), bool)
    for x, y, w in holes:
        g[x:x + w, y:y + w] = True
    top, low, wall = [], [], []
    i = np.arange((n + 1) ** 2).reshape(n + 1, n + 1)
    lift = (n + 1) ** 2
    for x in range(n):
        for y in range(n):
            if g[x, y]:
                continue
            a, b, c, d = i[x, y], i[x + 1, y], i[x + 1, y + 1], i[x, y + 1]
            top += [(a, b, c), (a, c, d)]
            low += [(a + lift, c + lift, b + lift), (a + lift, d + lift, c + lift)]
            for (p, q), (u, v) in (((a, b), (x, y - 1)), ((b, c), (x + 1, y)),
                                   ((c, d), (x, y + 1)), ((d, a), (x - 1, y))):
                if not (0 <= u < n and 0 <= v < n) or g[u, v]:
                    wall += [(q, p, p + lift), (q, p + lift, q + lift)]
    X, Y = np.meshgrid(np.arange(n + 1.0), np.arange(n + 1.0), indexing="ij")
    V = np.vstack([np.column_stack([X.ravel(), Y.ravel(), np.full(lift, z)]) for z in (t, 0.0)])
    mesh = trimesh.Trimesh(V, np.array(top + low + wall), process=False)
    mesh.remove_unreferenced_vertices()
    return mesh, np.r_[np.zeros(len(top), int), np.ones(len(low), int), np.full(len(wall), 2)]


def test_pinholes_through_a_thin_wall_are_closed_and_real_holes_stay():
    mesh, lab = _pierced_plate([(4, 4, 1), (15, 6, 1), (10, 14, 6)])
    assert mesh.is_watertight and mesh.euler_number == 2 - 2 * 3
    got, lab2, closed = close_tunnels(mesh, lab)
    assert len(closed) == 2
    assert got.is_watertight and got.is_winding_consistent and len(lab2) == len(got.faces)
    assert got.euler_number == 0                      # the 6 mm hole is still there
    assert got.volume == pytest.approx(mesh.volume + 2, abs=0.5)


def test_a_narrow_slit_is_closed_and_a_thin_rib_is_not_cut():
    slit, lab = _pierced_plate([(4, y, 1) for y in range(4, 8)])
    got, _, closed = close_tunnels(slit, lab)
    assert len(closed) == 1 and got.is_watertight and got.euler_number == 2
    rib, lab = _pierced_plate([(3, 3, 8), (14, 3, 7)])           # 3 mm wide, 1 mm thick
    assert close_tunnels(rib, lab)[2] == []


def test_points_drawn_into_one_spot_are_joined():
    """A smoothed-away bump leaves a heap of tiny triangles that no patch can cover."""
    mesh = trimesh.creation.icosphere(4, 10.0)
    V = np.asarray(mesh.vertices).copy()
    heap = np.linalg.norm(V - V[0], axis=1) < 3.0
    V[heap] = V[0] + 0.02 * (V[heap] - V[0])
    mesh = trimesh.Trimesh(V, mesh.faces, process=False)
    edge = float(np.median(mesh.edges_unique_length))
    got, left = drop_short_edges(mesh, 0.2 * edge)
    assert got.is_watertight and got.is_winding_consistent and got.euler_number == 2
    assert got.edges_unique_length.min() >= 0.2 * edge and len(left) == len(got.faces) < len(mesh.faces)
    assert got.volume == pytest.approx(mesh.volume, rel=1e-3)
    far = ~heap[mesh.faces[left]].any(1)
    assert np.array_equal(got.triangles[far], mesh.triangles[left][far])


def test_a_fitted_hole_is_never_closed():
    mesh, lab = _pierced_plate([(4, 4, 1)])
    assert close_tunnels(mesh, lab, keep=[2])[2] == []


def test_a_ring_is_cut_through_its_hole():
    mesh, lab = _pierced_plate([(3, 3, 2)])
    net = SimpleNamespace(lab=lab.copy(), mesh=mesh, surf={0: None, 1: None, 2: None},
                          areas={0: [], 1: [], 2: []}, normals=mesh.face_normals, new_id=lambda: 9)
    assert not is_disc(np.asarray(mesh.faces)[net.lab == 0])
    for r in split_region(net, 0):
        assert is_disc(np.asarray(mesh.faces)[net.lab == r])


def test_curved_ground_on_a_coarse_scan_is_not_cut_into_crumbs():
    """Sharp turns between faces used to leave single faces as patches of their own."""
    mesh, lab = _pierced_plate([])
    rng = np.random.default_rng(1)
    mesh.vertices = np.asarray(mesh.vertices) + rng.normal(0, 0.18, mesh.vertices.shape)

    def cut(least):
        net = SimpleNamespace(lab=np.zeros(len(lab), int), mesh=mesh, surf={0: None}, areas={0: []},
                              normals=np.asarray(mesh.face_normals), new_id=lambda: 1)
        recut(net, 8.0, least)
        return [mesh.area_faces[net.lab == r].sum() for r in net.surf]
    assert np.median(cut(0.0)) < 5.0
    assert np.median(cut(10.0)) > 10.0


def test_border_of_a_wall_that_doubles_back_stays_on_its_own_side():
    """Two sides 0.4 mm apart: the nearest triangle to a border point can be on the
    wrong one, a long way off in the flat layout."""
    gap, long, step = 0.4, 12.0, 0.4
    x = np.arange(0, long, step)
    turn = np.linspace(-np.pi / 2, np.pi / 2, 7)[1:-1]
    line = np.vstack([np.column_stack([x, np.zeros(len(x))]),
                      np.column_stack([long + gap / 2 * np.cos(turn), gap / 2 * (1 + np.sin(turn))]),
                      np.column_stack([x[::-1], np.full(len(x), gap)])])
    z = np.arange(0, 8, step)
    V = np.column_stack([np.repeat(line, len(z), 0), np.tile(z, len(line))])
    i = np.arange(len(V)).reshape(len(line), len(z))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    flat = unroll(V, np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])]))
    path = i[:, 0]
    P = V[path].copy()
    near = slice(4, 24)
    P[near, 1] += 0.25                       # nearer to the far side than to its own
    away = [np.linalg.norm(uv - flat.uv[path], axis=1).max() for uv in (flat.locate(P), flat.follow(P, path, step))]
    assert away[0] > 5
    assert away[1] < 0.5


def test_patch_is_fitted_again_when_tidying_moves_its_border(monkeypatch):
    """A fit made for the old border describes ground the patch no longer has."""
    net = SimpleNamespace(lab=np.array([1, 1, 2, 2, 3]), surf={1: None, 2: None, 3: None},
                          mesh=SimpleNamespace(area_faces=np.ones(5)))
    monkeypatch.setattr(net_solid, "tidy", lambda net, *a, **k: net.lab.__setitem__(1, 2))
    monkeypatch.setattr(net_solid, "split_until_filled", lambda net, cap, min_area, only: dict.fromkeys(only, "new"))
    assert net_solid._refit_changed(net, dict.fromkeys((1, 2, 3), "old"), 1.0, 1.0) == {1: "new", 2: "new", 3: "old"}


def test_corner_moves_back_to_where_its_borders_cross():
    """Two borders that cross just short of their corner leave a tail behind it."""
    at = np.array([[0, 0, 0], [12, 0, 0], [6, 10, 0]], float)
    side = [np.array([[0, 0, 0], [0.6, 1.0, 0], [1.6, 0.6, 0]] + [[x, 0, 0] for x in np.arange(3, 12.1)], float),
            np.linspace(at[1], at[2], 14),
            np.vstack([np.linspace(at[2], [2.4, 4, 0], 10), [[1.8, 2.2, 0], [1.3, 0.4, 0], [0.6, 0, 0], [0, 0, 0]]])]
    en = EdgeNet([Corner(k, [1, 2], p.copy()) for k, p in enumerate(at)],
                 [Edge(1, 2, k, (k + 1) % 3, np.array([k, (k + 1) % 3]), "free", P) for k, P in enumerate(side)])
    flat = Unrolled(at, np.array([[0, 1, 2]]), at[:, :2], False, (np.zeros(3), np.eye(3)[0], np.eye(3)[1]))
    trial = SimpleNamespace(flat=flat, verts=np.arange(3))
    net = SimpleNamespace(surf={1: None, 2: None}, mesh=SimpleNamespace(vertices=at), edge_mm=1.0, log={})

    def outline():
        return [e.points[:, :2] for e in en.edges]
    assert not _outline_ok(outline())
    net_solid._untangle(net, en, {1: trial}, {k: P.copy() for k, P in enumerate(side)}, {})
    assert _outline_ok(outline())
    assert np.linalg.norm(en.corners[1].pos - at[1]) < 1e-9
    assert 0.5 < np.linalg.norm(en.corners[0].pos) < 2.5
    for k, e in enumerate(en.edges):
        assert np.allclose(e.points[[0, -1]], [en.corners[e.start].pos, en.corners[e.end].pos])


def test_a_burr_on_a_short_stem_is_ironed_flat():
    """A bubble cannot be laid flat, and cutting it only makes crumbs."""
    ball = trimesh.creation.icosphere(subdivisions=4, radius=1.5)
    low = ball.triangles_center[:, 2] > -1.44               # open at the bottom: a short rim
    lab = np.where(low, 1, 2)
    net = Net(ball, lab.copy(), {1: None, 2: None}, {1: [], 2: []}, ball.face_normals, TOL, 0.12)
    rim = np.unique(np.asarray(ball.faces)[lab == 2])
    before = np.asarray(ball.vertices).copy()
    with pytest.raises(FillError):
        unroll(before, np.asarray(ball.faces)[lab == 1])
    assert iron(net, [1]) == 1
    V, F = np.asarray(net.mesh.vertices), np.asarray(net.mesh.faces)[lab == 1]
    assert np.array_equal(V[rim], before[rim])
    assert np.ptp(V[np.unique(F)][:, 2]) < 0.4
    unroll(*(lambda v, i: (V[v], i.reshape(-1, 3)))(*np.unique(F, return_inverse=True)))
    assert net.log["burrs_flattened"]["count"] == 1
    assert np.array_equal(np.asarray(ball.vertices), before)         # the scan itself is not touched


def test_crumpled_ground_is_smoothed_only_where_it_is():
    """Spots that no border can cross are smoothed, and one patch gets them."""
    x = np.arange(0, 20.01, 0.5)
    X, Y = (a.ravel() for a in np.meshgrid(x, x, indexing="ij"))
    i = np.arange(len(X)).reshape(len(x), len(x))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    F = np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])])
    V = np.column_stack([X, Y, np.zeros(len(X))])
    spot = np.array([10.0, 10.0, 0.0])
    near = np.linalg.norm(V - spot, axis=1) < 1.0
    V[near, 2] = np.random.default_rng(0).choice([-0.2, 0.2], near.sum())
    mesh = trimesh.Trimesh(V, F, process=False)
    C = mesh.triangles_center
    lab = np.where(C[:, 0] < 10, 1, 2)
    lab[C[:, 1] < 9] = 3                                     # a fitted flat close by
    net = Net(mesh, lab.copy(), {1: None, 2: None, 3: Exact("plane", 3, n=np.array([0.0, 0.0, 1.0]))}, {1: [], 2: [], 3: []}, mesh.face_normals, TOL, 0.5)
    assert smooth_ground(net, [spot])[0] == {1, 2}
    got = np.asarray(net.mesh.vertices)
    assert np.abs(got[near, 2]).max() < 0.08
    assert np.array_equal(got[F[lab == 3].ravel()], V[F[lab == 3].ravel()])
    far = np.linalg.norm(V - spot, axis=1) > 3.0
    assert np.array_equal(got[far], V[far])
    mid = (np.linalg.norm(C - spot, axis=1) < 0.7) & (lab != 3)
    assert len(set(net.lab[mid].tolist())) == 1
    assert net.log["ground_smoothed"]["count"] == 1
    # A flat gives up the corner it has on crumpled ground, and keeps the rest.
    before = net.lab == 3
    smooth_ground(net, [np.array([10.0, 9.0, 0.0])], [2.0])
    lost = before & (net.lab != 3)
    assert lost.any() and np.linalg.norm(C[lost] - [10.0, 9.0, 0.0], axis=1).max() < 2.5


def test_a_patch_round_a_neighbour_is_cut_at_its_neck():
    """A letter C whose ends nearly touch: a cut anywhere else leaves a knot."""
    x = np.arange(-6, 6.01, 0.25)
    X, Y = (a.ravel() for a in np.meshgrid(x, x, indexing="ij"))
    i = np.arange(len(X)).reshape(len(x), len(x))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    mesh = trimesh.Trimesh(np.column_stack([X, Y, np.zeros(len(X))]),
                           np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])]), process=False)
    C = mesh.triangles_center
    inner = np.linalg.norm(C[:, :2] - [0, 4.0], axis=1) < 1.5        # leaves a neck half a mm wide at the top
    lab = np.where(inner, 2, 1)
    net = Net(mesh, lab.copy(), {1: None, 2: None}, {1: [], 2: []}, mesh.face_normals, TOL, 0.25)
    assert split_region(net, 1, np.array([0.0, -4.0, 0.0])) == [1]    # nothing narrow there
    assert len(split_region(net, 1, np.array([0.0, 5.8, 0.0]))) == 2
    top = (np.abs(C[:, 1] - 5.75) < 0.2) & ~inner
    left, right = (set(net.lab[top & side].tolist()) for side in (C[:, 0] < -1, C[:, 0] > 1))
    assert left and right and not left & right


def _ridge():
    """A flat with a rounded ridge across it, 5 mm wide and 2 mm high."""
    x, y = np.arange(-8, 8.01, 0.5), np.arange(0, 30.01, 0.5)
    X, Y = (a.ravel() for a in np.meshgrid(x, y, indexing="ij"))
    i = np.arange(len(X)).reshape(len(x), len(y))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    Z = 2.0 * np.sqrt(np.clip(1 - (X / 2.5) ** 2, 0, None))
    mesh = trimesh.Trimesh(np.column_stack([X, Y, Z]),
                           np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])]), process=False)
    flat = Exact("plane", 1, n=np.array([0.0, 0.0, 1.0]), d=0.0)
    return mesh, flat, mesh.triangles_center


def test_a_narrow_strip_well_off_every_flat_is_a_surface_of_its_own():
    mesh, _, C = _ridge()
    area = {"id": 1, "kind": "plane", "final": {"normal": [0.0, 0.0, 1.0], "offset_mm": 0.0}}
    net = build_net(mesh, np.where(np.abs(C[:, 2]) < 1e-9, 1, -1), [area], TOL,
                    charts=lambda mask, normals: [], min_area=10.0)
    assert net.log["strips_added"] == 1
    high = C[:, 2] > 1.0
    assert all(net.surf[r] is None for r in set(net.lab[high].tolist()))


def test_a_cluster_of_specks_is_not_given_to_a_flat_far_below_it():
    mesh, flat, C = _ridge()
    high = C[:, 2] > 1e-9
    lab = np.where(high, 2 + (C[:, 1] // 2).astype(int), 1)              # each speck is too small on its own
    ids = np.unique(lab).tolist()
    net = Net(mesh, lab, {r: flat if r == 1 else None for r in ids}, {r: [] for r in ids},
              mesh.face_normals, TOL, 0.5)
    tidy(net, 20.0, smooth=False)
    top = set(net.lab[C[:, 2] > 1.0].tolist())
    assert len(top) == 1 and net.surf[top.pop()] is None


def test_tidying_does_not_join_a_small_patch_that_fits():
    """Joined up again it no longer lies flat, and is cut again, for ever."""
    mesh, flat, C = _ridge()
    lab = np.where(C[:, 2] > 1e-9, 2 + (C[:, 1] // 5).astype(int), 1)
    ids = np.unique(lab).tolist()
    net = Net(mesh, lab.copy(), {r: flat if r == 1 else None for r in ids}, {r: [] for r in ids},
              mesh.face_normals, TOL, 0.5)
    tidy(net, 60.0, smooth=False, only={3})
    assert not (net.lab == 3).any()                          # too small, and it did not fit
    assert (net.lab[lab == 5] == 5).all()


def test_a_flat_whose_edge_crosses_itself_is_straightened_not_given_up():
    """Two borders of a flat that swap sides near a corner go back to the scan's."""
    flat = Exact("plane", 9, n=np.array([0.0, 0.0, 1.0]), d=0.0)
    pos = [np.array(p, float) for p in ([0, 0, 0], [20, 0, 0], [20, 1, 0], [0, 20, 0])]
    t = np.linspace(0, 1, 41)[:, None]
    runs = [(1 - t) * pos[k] + t * pos[(k + 1) % 4] for k in range(4)]
    plain = {k: P.copy() for k, P in enumerate(runs)}
    runs[0] = runs[0] + np.sin(np.pi * t) * [0, 12.0, 0]                  # bulges across the slanted side
    edges = [Edge(0, 1, k, (k + 1) % 4, np.arange(3), kind="drawn", points=P) for k, P in enumerate(runs)]
    en = EdgeNet([Corner(k, [0, 1], p) for k, p in enumerate(pos)], edges)
    net = SimpleNamespace(surf={0: flat, 1: None}, edge_mm=0.5)
    assert not net_solid._runs_clean(en.loops(0), net_solid._flat_outline(flat, en, en.loops(0)))
    assert net_solid._untangle(net, en, {}, plain, {})
    assert net_solid._runs_clean(en.loops(0), net_solid._flat_outline(flat, en, en.loops(0)))


def test_a_region_bent_over_an_edge_is_cut_along_the_edge():
    """Both sides of a fold in one patch make it fold over itself."""
    x, y = np.arange(-5, 5.01, 0.5), np.arange(0, 30.01, 0.5)
    X, Y = (a.ravel() for a in np.meshgrid(x, y, indexing="ij"))
    i = np.arange(len(X)).reshape(len(x), len(y))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    mesh = trimesh.Trimesh(np.column_stack([np.abs(X), Y, 0.15 * X]),               # a blade, 30 mm long
                           np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])]), process=False)
    net = Net(mesh, np.ones(len(mesh.faces), int), {1: None}, {1: []}, smooth_normals(mesh), TOL, 0.5)
    assert len(split_region(net, 1)) == 2
    z = mesh.triangles_center[:, 2]
    up, down = set(net.lab[z > 0.2].tolist()), set(net.lab[z < -0.2].tolist())
    assert len(up) == len(down) == 1 and up != down


def test_refusal_says_how_many_faces_fail_and_where():
    mesh = SimpleNamespace(triangles_center=np.array([[1.0, 2, 3], [40, 41, 42], [42, 41, 42]]))
    net = SimpleNamespace(region_ids=lambda: list(range(40)), mesh=mesh, lab=np.array([0, 5, 5]))
    stuck = {3: FillError("the surface stays 0.04 mm off its border", [10.2, 0, 5]),
             4: FillError("the surface stays 0.31 mm off its border", [12, 0, 5]),
             9: FillError("the patch outline crosses itself", [80, 1, 5]),
             5: FillError("the surface bulges away from the scan")}          # no place named: its middle
    text = net_solid._still_open(net, stuck, 11)
    assert "4 of 40 faces" in text and "(10, 0, 5), (80, 1, 5), (41, 41, 42)" in text
    assert text.count("off its border") == 1                  # the same reason once, whatever its number


def test_a_fitted_curve_leaves_its_end_without_a_hook():
    """Points that start close together and turn: too few knots shot backwards first,
    crossed the next border and left a face no program could turn into triangles."""
    Q = np.array([[0.0, 0.0], [-0.277, 0.056], [-0.667, 0.064], [-1.37, -0.005], [-2.193, -0.118], [-3.0, -0.17],
                  [-3.6, -0.18], [-4.2, -0.16], [-4.8, -0.1], [-5.4, 0.0], [-6.0, 0.1], [-6.6, 0.1]])
    kn, c = spline_through(np.linspace(0, 1, len(Q)), Q, 4.5)
    a, b = c[1] - c[0], Q[1] - Q[0]
    assert a @ b > 0.85 * np.linalg.norm(a) * np.linalg.norm(b)
    assert np.array_equal(c[0], Q[0]) and np.array_equal(c[-1], Q[-1])


def test_a_sharp_tip_whose_borders_cross_again_is_found_and_blunted():
    """Two borders leave one corner almost side by side and swap places 0.3 mm on."""
    x = np.arange(0, 20.01, 1.0)
    X, Y = (a.ravel() for a in np.meshgrid(x, x, indexing="ij"))
    i = np.arange(len(X)).reshape(len(x), len(x))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    mesh = trimesh.Trimesh(np.column_stack([X, Y, 0 * X]),
                           np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])]), process=False)
    C = mesh.triangles_center
    lab = np.where((C[:, 0] > 5) & (np.abs(C[:, 1] - 10) < 0.6 * (C[:, 0] - 5)), 1, 2)
    net = Net(mesh, lab.copy(), {1: None, 2: None}, {1: [], 2: []}, mesh.face_normals, TOL, 1.0)
    d = np.linspace(0, 1, 41)

    def edge(bend):
        P = np.column_stack([5 + 8 * d, 10 + 8 * d * bend(8 * d), 0 * d])
        return SimpleNamespace(kind="free", points=P, start=0, end=1)

    def knotted(first, second, undrawn=()):
        edges = [edge(first), edge(second)]
        fits = {1: SimpleNamespace(pcurves={k: spline_through(d, e.points[:, :2], 8.0, 0.4)
                                            for k, e in enumerate(edges)})}
        ends = [Corner(0, [1, 2], np.array([x, 10.0, 0.0])) for x in (5.0, 13.0)]
        en = SimpleNamespace(edges=edges, corners=ends,
                             loops=lambda r: [[(0, True), (1, False)]] if r == 1 else [])
        return net_solid._knotted_tips(net, en, fits, undrawn), en
    apart = (lambda s: 0.2 + 0.01 * s, lambda s: -0.2 - 0.01 * s)
    assert knotted(*apart)[0] == []
    # Nothing crosses, yet the CAD engine cannot draw the face: its sharpest corner is widened.
    assert knotted(*apart, {1})[0] == [(1, 0)] and knotted(*apart, {2})[0] == []
    tips, en = knotted(lambda s: 0.2 * np.tanh(s - 0.3), lambda s: -0.2 * np.tanh(s - 0.35))
    assert (1, 0) in tips
    assert net_solid._blunt(net, en, [(1, 0)], [])
    changed = net.lab != lab
    assert changed.any() and (net.lab[changed] == 2).all()
    assert np.linalg.norm(C[changed] - [5, 10, 0], axis=1).max() < 2.0
    # Seen on the knuckle: the tip runs into a flat, so there is no patch to give it to.
    net.lab[:], net.surf[2] = lab, {"kind": "plane"}
    assert net_solid._blunt(net, en, [(1, 0)], [])
    changed = net.lab != lab
    assert changed.any() and (net.lab[changed] == 1).all()
    assert np.linalg.norm(C[changed] - [5, 10, 0], axis=1).max() < 2.0


def test_a_face_that_cannot_be_turned_into_triangles_is_found():
    import cadquery as cq
    good = cq.Face.makePlane(10, 10)
    corners = [(20, 0, 0), (30, 10, 0), (30, 0, 0), (20, 10, 0), (20, 0, 0)]          # a bow tie
    bow = cq.Face.makeFromWires(cq.Wire.makePolygon([cq.Vector(*p) for p in corners]))
    both = cq.Compound.makeCompound([good, bow])
    assert net_solid._undrawn(both.wrapped, {3: good.wrapped, 8: bow.wrapped}) == {8}


def test_a_border_that_strays_between_its_points_is_found():
    """Seen on the pump hanger: 0.63 mm off, hidden in the edge's tolerance."""
    import cadquery as cq
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.gp import gp_Vec2d
    from OCP.TopoDS import TopoDS
    points = [[cq.Vector(x, y, 0.02 * x * y) for y in range(0, 11, 2)] for x in range(0, 11, 2)]
    face = cq.Face.makeSplineApprox(points)
    assert net_solid._stray({5: face.wrapped}) == []
    edge = TopoDS.Edge_s(face.Edges()[0].wrapped)
    drawn = BRep_Tool.CurveOnSurface_s(edge, face.wrapped, 0.0, 1.0)
    u0, u1, v0, v1 = face._uvBounds()
    BRep_Builder().UpdateEdge(edge, drawn.Translated(gp_Vec2d(0.06 * (u1 - u0), 0.06 * (v1 - v0))),
                              face.wrapped, 0.7)
    assert net_solid._stray({5: face.wrapped}) == [5]


def test_a_crumb_that_cannot_be_filled_goes_to_the_patch_round_it():
    x = np.arange(0, 10.01, 0.5)
    X, Y = (a.ravel() for a in np.meshgrid(x, x, indexing="ij"))
    i = np.arange(len(X)).reshape(len(x), len(x))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    F = np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])])
    V = np.column_stack([X, Y, np.where(np.hypot(X - 5, Y - 5) < 0.8, 1.5, 0.0)])       # a burr
    mesh = trimesh.Trimesh(V, F, process=False)
    lab = np.where(np.linalg.norm(mesh.triangles_center[:, :2] - 5, axis=1) < 1.7, 7, 1)
    net = Net(mesh, lab, {1: None, 7: None}, {1: [], 7: []}, mesh.face_normals, TOL, 0.5)
    assert net_solid._swallow(net, [7], []) == {7}
    assert set(net.lab.tolist()) == {1} and set(net.surf) == {1}
    assert np.abs(np.asarray(net.mesh.vertices)[:, 2]).max() < 0.1


def test_a_crumb_that_comes_back_takes_in_the_ground_round_it():
    x = np.arange(0, 10.01, 0.5)
    X, Y = (a.ravel() for a in np.meshgrid(x, x, indexing="ij"))
    i = np.arange(len(X)).reshape(len(x), len(x))
    p, q, s, t = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    F = np.vstack([np.column_stack([p, q, s]), np.column_stack([p, s, t])])
    V = np.column_stack([X, Y, np.where(np.hypot(X - 5, Y - 5) < 1.6, 1.0, 0.0)])       # wider than the crumb
    lab = np.where(np.linalg.norm(V[F].mean(axis=1)[:, :2] - 5, axis=1) < 0.9, 7, 1)

    def height(tries):
        net = Net(trimesh.Trimesh(V, F, process=False), lab.copy(), {1: None, 7: None}, {1: [], 7: []},
                  None, TOL, 0.5)
        net_solid._swallow(net, [7], tries)
        return np.asarray(net.mesh.vertices)[:, 2].max()
    assert height([]) > 0.9 and height([np.array([5.0, 5.0, 1.0])] * 2) < 0.1


def test_a_patch_that_keeps_failing_is_cut_whatever_the_reason(monkeypatch):
    """Failing somewhere else each time, it was only ever given calmer borders."""
    _, mesh, labels, areas = CURVED_PARTS["rolled_nose"]()
    real, cuts, rounds = net_solid.fill_all, [], []

    def fails(net, en, trials, cap, cache, calm):
        patches, failed = real(net, en, trials, cap, cache, calm)
        rounds.append(1)
        if not cuts:
            r = max(patches, key=lambda r: trials[r].area)
            patches.pop(r)
            failed[r] = FillError("the patch outline crosses itself", [100.0 * len(rounds), 0, 0])
        return patches, failed
    real_cut = net_solid._cut

    def cut(net, trials, rids, *a, **k):
        cuts.extend(rids)
        return real_cut(net, trials, rids, *a, **k)
    monkeypatch.setattr(net_solid, "fill_all", fails)
    monkeypatch.setattr(net_solid, "_cut", cut)
    s60_assemble.assemble_patches(mesh, labels, areas, tol=TOL, noise_mm=0.02)
    assert cuts and len(rounds) >= net_solid.TIRED_ROUNDS


@pytest.mark.parametrize("cured", [True, False])
def test_a_patch_with_a_stray_border_is_cut_and_the_best_solid_is_kept(monkeypatch, cured):
    _, mesh, labels, areas = CURVED_PARTS["rolled_nose"]()
    looks, cuts = [], []

    def stray(faces):
        looks.append(1)
        return [max(faces)] if len(looks) == 1 or not cured else []
    real_cut = net_solid._cut

    def cut(net, trials, rids, *a, **k):
        cuts.extend(rids)
        return real_cut(net, trials, rids, *a, **k)
    monkeypatch.setattr(net_solid, "_stray", stray)
    monkeypatch.setattr(net_solid, "_cut", cut)
    done, report = s60_assemble.assemble_patches(mesh, labels, areas, tol=TOL, noise_mm=0.02)
    assert cuts and len(looks) > 1 and done.report["valid"]
    assert report["weak_faces_left"] == (0 if cured else 1)
