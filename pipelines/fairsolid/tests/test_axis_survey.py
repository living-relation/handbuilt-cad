"""Three-axis survey: slice a part along X, Y and Z and sketch each layer.

Plan "Auto-sketch and starter script", step 3. Meshes are tessellated straight from
CadQuery parts of known size (no scan noise), so these are fast unit checks of the slicing,
axis choice and layer sketches. The noisy end-to-end check lives in test_s55_system.py.
"""
import math

import numpy as np
import pytest
import trimesh

from fairsolid.axis_survey import AXES, PRISMATIC_BAND, SurveyError, survey

TOL = 0.1


def _mesh(part):
    import cadquery as cq

    verts, tris = part.val().tessellate(0.01, 0.1)
    m = trimesh.Trimesh(np.array([v.toTuple() for v in verts]), np.array(tris), process=True)
    assert m.is_watertight
    return m


@pytest.fixture(scope="module")
def l_block():
    """60 x 40 x 10 base with a 10 x 40 x 30 upright at x 0..10; d8 side hole along X
    through the upright at z 25; two d6 holes down through the base."""
    import cadquery as cq

    base = cq.Workplane("XY").box(60, 40, 10, centered=(False, True, False))
    up = cq.Workplane("XY").box(10, 40, 40, centered=(False, True, False))
    part = base.union(up)
    part = part.cut(cq.Workplane("YZ").workplane(offset=-1).center(0, 25).circle(4).extrude(12))
    for y in (-10, 10):
        part = part.cut(cq.Workplane("XY").workplane(offset=-1).center(40, y).circle(3).extrude(12))
    return _mesh(part)


@pytest.fixture(scope="module")
def turned():
    """Stepped round part on Z: d30 x 20 then d20 x 15, d8 bore through."""
    import cadquery as cq

    part = (cq.Workplane("XY").circle(15).extrude(20)
            .faces(">Z").workplane().circle(10).extrude(15)
            .faces(">Z").workplane().circle(4).cutThruAll())
    return _mesh(part)


def _holes_report(*holes):
    areas = []
    for i, (axis, point, d) in enumerate(holes):
        areas.append({"id": i, "type": "round", "kind": "hole",
                      "final": {"axis": axis, "point_mm": point, "diameter_mm": d}})
    return {"areas": areas, "tolerance": {"value_mm": TOL}}


# -- axis choice ----------------------------------------------------------------------

def test_every_axis_is_surveyed(l_block):
    s = survey(l_block, _holes_report(), TOL)
    assert set(s["axes"]) == set(AXES)
    for a in AXES:
        assert s["axes"][a]["volume_ratio"] > 0


def test_l_block_main_axis_is_the_one_its_profile_extrudes_along(l_block):
    s = survey(l_block, _holes_report(), TOL)
    assert s["main_axis"] == "Y"
    band = [a for a in AXES if abs(1 - s["axes"][a]["volume_ratio"]) <= PRISMATIC_BAND]
    assert "Y" in band
    assert len(s["axes"]["Y"]["layers"]) == min(len(s["axes"][a]["layers"]) for a in band)


def test_l_block_profile_is_one_layer_of_lines(l_block):
    s = survey(l_block, _holes_report(), TOL)
    layers = s["axes"]["Y"]["layers"]
    assert len(layers) == 1
    outer = layers[0]["islands"][0]["outer"]
    kinds = [seg["kind"] for seg in outer["segments"]]
    assert kinds.count("line") == 6 and "arc" not in kinds
    assert layers[0]["to_mm"] - layers[0]["from_mm"] == pytest.approx(40.0, abs=TOL)


def test_layer_slices_avoid_side_holes(l_block):
    s = survey(l_block, _holes_report(), TOL)
    for layer in s["axes"]["Y"]["layers"]:
        for island in layer["islands"]:
            assert island["holes"] == []


def test_turned_part_main_axis_is_z_with_two_layers(turned):
    s = survey(turned, _holes_report(([0, 0, 1], [0, 0, 0], 8.0)), TOL)
    assert s["main_axis"] == "Z"
    layers = s["axes"]["Z"]["layers"]
    assert len(layers) == 2
    radii = sorted(layer["islands"][0]["outer"]["circle"][2] for layer in layers)
    assert radii == pytest.approx([10.0, 15.0], abs=TOL)


def test_turned_part_is_offered_as_a_revolve(turned):
    s = survey(turned, _holes_report(([0, 0, 1], [0, 0, 0], 8.0)), TOL)
    assert s["axes"]["Z"]["coaxial_circles"] is not None
    cx, cy = s["axes"]["Z"]["coaxial_circles"]
    assert math.hypot(cx, cy) <= TOL


def test_bore_matches_the_measured_hole(turned):
    s = survey(turned, _holes_report(([0, 0, 1], [0.0003, -0.0002, 0], 8.0)), TOL)
    for layer in s["axes"]["Z"]["layers"]:
        hole = layer["islands"][0]["holes"][0]
        assert hole["circle_source"] == 0
        assert hole["circle"][2] == pytest.approx(4.0)


def test_sketch_coordinates_use_the_plane_axes(l_block):
    s = survey(l_block, _holes_report(), TOL)
    assert s["axes"]["X"]["plane"] == "YZ"
    assert s["axes"]["Y"]["plane"] == "ZX"
    assert s["axes"]["Z"]["plane"] == "XY"
    outer = s["axes"]["Y"]["layers"][0]["islands"][0]["outer"]
    us = [p for seg in outer["segments"] for p in (seg["start"][0], seg["end"][0])]
    vs = [p for seg in outer["segments"] for p in (seg["start"][1], seg["end"][1])]
    assert min(us) == pytest.approx(0.0, abs=TOL) and max(us) == pytest.approx(40.0, abs=TOL)
    assert min(vs) == pytest.approx(0.0, abs=TOL) and max(vs) == pytest.approx(60.0, abs=TOL)


def test_layer_bounds_snap_to_measured_flats(turned):
    rep = _holes_report(([0, 0, 1], [0, 0, 0], 8.0))
    rep["areas"].append({"id": 1, "type": "flat", "kind": "plane",
                         "final": {"normal": [0.0, 0.0, 1.0], "offset_mm": 20.0}})
    s = survey(turned, rep, TOL)
    bounds = sorted({b for layer in s["axes"]["Z"]["layers"] for b in (layer["from_mm"], layer["to_mm"])})
    assert 20.0 in bounds


# -- refusal ---------------------------------------------------------------------------

def test_scan_pinholes_are_closed_and_measure_the_same(l_block):
    """A real cleaned scan keeps a few pinholes; they are capped, not a reason to stop."""
    from fairsolid.axis_survey import close_small_holes
    fine = l_block.subdivide_to_size(max_edge=2.0)
    holed = fine.copy()
    holed.update_faces(np.arange(len(holed.faces)) != len(holed.faces) // 2)
    assert not holed.is_watertight
    closed, capped = close_small_holes(holed, TOL)
    assert len(capped) == 1 and capped[0]["how"] == "pinhole" and closed.is_watertight and closed.is_winding_consistent
    assert closed.volume > 0
    assert abs(closed.volume - fine.volume) < 1e-3 * fine.volume
    res = survey(holed, _holes_report(), TOL)
    assert len(res["scan_gaps_capped"]) == 1
    assert res["main_axis"] == survey(fine, _holes_report(), TOL)["main_axis"]


def test_a_flat_opening_is_capped_flat(l_block):
    """A scan cut off at a flat face (here the whole top of the upright) gets that face back."""
    from fairsolid.axis_survey import close_small_holes
    fine = l_block.subdivide_to_size(max_edge=2.0)
    top = fine.triangles_center[:, 2] > 40 - 1e-6
    holed = fine.copy()
    holed.update_faces(~top)
    closed, capped = close_small_holes(holed, TOL)
    assert [c["how"] for c in capped] == ["flat"]
    assert closed.is_watertight and abs(closed.volume - fine.volume) < 1e-6 * fine.volume
    assert survey(holed, _holes_report(), TOL)["main_axis"] == survey(fine, _holes_report(), TOL)["main_axis"]


def test_a_large_opening_that_is_not_flat_is_refused(l_block):
    m = l_block.subdivide_to_size(max_edge=2.0)
    corner = np.linalg.norm(m.triangles_center - np.array([60.0, 20.0, 10.0]), axis=1) < 12
    m.update_faces(~corner)
    with pytest.raises(SurveyError, match="not flat|could not"):
        survey(m, _holes_report(), TOL)


@pytest.mark.parametrize("tol", [0.0, -1.0, math.nan])
def test_bad_tolerance_is_refused(l_block, tol):
    with pytest.raises(SurveyError):
        survey(l_block, _holes_report(), tol)


def test_bad_report_is_refused(l_block):
    with pytest.raises(SurveyError):
        survey(l_block, {"areas": "nope"}, TOL)
    with pytest.raises(SurveyError):
        survey(l_block, _holes_report(([0, 0, math.nan], [0, 0, 0], 8.0)), TOL)


def test_only_closable_loops_are_kept():
    """Real slices carry specks and slivers; a loop a CAD sketch can't close is left out."""
    from fairsolid.axis_survey import _buildable
    line = {"kind": "line"}
    arc = {"kind": "arc"}
    assert _buildable({"circle": [0, 0, 1], "segments": []})
    assert _buildable({"circle": None, "segments": [line, line, line]})
    assert _buildable({"circle": None, "segments": [line, arc]})
    assert not _buildable({"circle": None, "segments": [line, line]})
    assert not _buildable({"circle": None, "segments": []})
    assert not _buildable({"circle": None, "segments": [line, line, line], "error": "bad"})


def test_a_speck_in_the_slice_is_left_out_and_counted(l_block):
    import trimesh as tm
    speck = tm.creation.box(extents=[0.6, 0.6, 30.0])
    speck.apply_translation([30.0, 0.0, 5.0])
    pocket = l_block.difference(speck) if hasattr(l_block, "difference") else None
    if pocket is None or not pocket.is_watertight:
        pytest.skip("no boolean engine for the speck fixture")
    res = survey(pocket, _holes_report(), TOL)
    layers = res["axes"]["Z"]["layers"]
    assert sum(layer["loops_dropped"] for layer in layers) >= 1
    for layer in layers:
        for isl in layer["islands"]:
            assert all(h.get("circle") is not None or len(h["segments"]) >= 2 for h in isl["holes"])
