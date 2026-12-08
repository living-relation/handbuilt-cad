"""Surface builder: a stage-30 area record becomes an OCC face grown past its points.

Checks are relationships: every support point lies on the built surface, the
face reaches at least `margin` past the points, and bad records are refused
with a clear reason instead of a crash or a guessed surface.
"""
import math

import numpy as np
import pytest

from fairsolid.occ_surfaces import UnsupportedArea, face_for_area

MARGIN = 3.0
RNG = np.random.default_rng(7)


def _plane_area(n, d):
    return {"id": 0, "type": "flat", "kind": "plane",
            "final": {"normal": list(n), "offset_mm": d}}


def _round_area(kind, axis, point, diameter):
    return {"id": 1, "type": "round", "kind": kind,
            "final": {"axis": list(axis), "point_mm": list(point), "diameter_mm": diameter}}


def _distance_to_face(face, pts):
    from OCP.BRep import BRep_Tool
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    surf = BRep_Tool.Surface_s(face)
    out = []
    for p in pts:
        proj = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surf)
        out.append(proj.LowerDistance())
    return np.asarray(out)


def _face_bbox(face):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    b = Bnd_Box()
    BRepBndLib.Add_s(face, b)
    return np.asarray(b.Get()).reshape(2, 3)


def _area_of(face):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, g)
    return g.Mass()


def test_tilted_plane_holds_its_points_and_grows_by_margin():
    n = np.array([0.2, -0.3, 0.93])
    n /= np.linalg.norm(n)
    d = 7.5
    u = np.cross(n, [1, 0, 0]); u /= np.linalg.norm(u)
    v = np.cross(n, u)
    st = RNG.uniform(-10, 10, size=(300, 2))
    pts = n * d + st[:, :1] * u + st[:, 1:] * v
    face = face_for_area(_plane_area(n, d), pts, margin=MARGIN)
    assert _distance_to_face(face, pts).max() < 1e-6
    span = np.ptp(st, axis=0)
    assert _area_of(face) >= (span[0] + 2 * MARGIN) * (span[1] + 2 * MARGIN) * 0.999


def test_full_hole_becomes_a_closed_cylinder_band():
    a, p, r = np.array([0, 0, 1.0]), np.array([5.0, -2.0, 0.0]), 4.0
    t = RNG.uniform(0, 2 * math.pi, 400)
    z = RNG.uniform(0, 12, 400)
    pts = p + np.column_stack([r * np.cos(t), r * np.sin(t), z])
    face = face_for_area(_round_area("hole", a, p, 2 * r), pts, margin=MARGIN)
    assert _distance_to_face(face, pts).max() < 1e-6
    lo, hi = _face_bbox(face)
    assert lo[2] <= z.min() - MARGIN + 1e-6 and hi[2] >= z.max() + MARGIN - 1e-6
    assert _area_of(face) == pytest.approx(2 * math.pi * r * (np.ptp(z) + 2 * MARGIN), rel=1e-3)


def test_partial_round_keeps_its_arc_plus_margin_only():
    a, p, r = np.array([1.0, 0, 0]), np.zeros(3), 10.0
    t = RNG.uniform(0, math.pi / 2, 400)
    x = RNG.uniform(0, 20, 400)
    pts = np.column_stack([x, r * np.cos(t), r * np.sin(t)])
    face = face_for_area(_round_area("boss", a, p, 2 * r), pts, margin=MARGIN)
    assert _distance_to_face(face, pts).max() < 1e-6
    full = 2 * math.pi * r * (np.ptp(x) + 2 * MARGIN)
    assert _area_of(face) < 0.5 * full


@pytest.mark.parametrize("kind,typ", [("fillet", "round"), ("level_blend", "blend"),
                                      ("spline", "freeform")])
def test_kinds_built_later_are_refused_with_a_reason(kind, typ):
    area = {"id": 3, "type": typ, "kind": kind, "final": {}}
    with pytest.raises(UnsupportedArea, match=kind):
        face_for_area(area, RNG.normal(size=(10, 3)), margin=MARGIN)


@pytest.mark.parametrize("bad", [
    _plane_area([0, 0, 0], 1.0),
    _plane_area([float("nan"), 0, 1], 1.0),
    _plane_area([0, 0, 1], float("inf")),
    _round_area("hole", [0, 0, 1], [0, 0, 0], -2.0),
    _round_area("hole", [0, 0, 1], [0, 0, 0], 1e9),
    {"id": 9, "type": "flat", "kind": "plane"},
])
def test_bad_records_are_refused(bad):
    with pytest.raises(UnsupportedArea):
        face_for_area(bad, RNG.normal(size=(20, 3)), margin=MARGIN)


def test_no_points_is_refused():
    with pytest.raises(UnsupportedArea):
        face_for_area(_plane_area([0, 0, 1], 0.0), np.empty((0, 3)), margin=MARGIN)


def test_non_finite_points_are_refused():
    pts = RNG.normal(size=(20, 3))
    pts[3, 1] = np.nan
    with pytest.raises(UnsupportedArea):
        face_for_area(_plane_area([0, 0, 1], 0.0), pts, margin=MARGIN)
