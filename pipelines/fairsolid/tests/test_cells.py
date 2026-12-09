"""Cells -> picked cells -> one closed solid, on known CAD parts.

Asserted as relationships against the true part: one solid, valid, closed,
volume equal to the true volume within a small share, every fitted area
present as a face. Red-team cases: a missing surface, a near-duplicate
surface, a cell explosion and garbage input must fail loudly or be caught by
the volume check - never pass silently.
"""
import copy

import numpy as np
import pytest

from fairsolid.cell_pick import pick_cells
from fairsolid.cell_split import CellError, make_cells
from fairsolid.occ_surfaces import face_for_area
from fairsolid.solid_tidy import AssemblyError, fuse_cells

from s60_parts import PARTS

MARGIN = 3.0


@pytest.fixture(scope="module", params=sorted(PARTS))
def part(request):
    return PARTS[request.param]()


def _faces(areas, support):
    return [face_for_area(a, support[a["id"]], margin=MARGIN) for a in areas]


def _assemble(areas, support, mesh):
    faces = _faces(areas, support)
    cells = make_cells(faces)
    picks = pick_cells(cells, mesh.contains)
    kept = [c for c, p in zip(cells, picks) if p["keep"]]
    return fuse_cells(kept, sources=dict(zip([a["id"] for a in areas], faces)))


def test_part_becomes_one_valid_closed_solid_of_true_volume(part):
    solid, mesh, areas, support = part
    res = _assemble(areas, support, mesh)
    assert res.report["n_solids"] == 1
    assert res.report["valid"]
    assert res.report["closed"]
    assert res.report["volume_mm3"] == pytest.approx(solid.Volume(), rel=1e-3)


def test_every_area_shows_up_as_a_face(part):
    solid, mesh, areas, support = part
    res = _assemble(areas, support, mesh)
    assert set(res.report["areas_used"]) == {a["id"] for a in areas}
    assert res.report["faces_without_area"] == 0


def test_picks_are_clear_on_clean_parts(part):
    _, mesh, areas, support = part
    cells = make_cells(_faces(areas, support))
    picks = pick_cells(cells, mesh.contains)
    assert all(not p["unsure"] for p in picks)
    assert any(p["keep"] for p in picks)
    assert all(p["inside_share"] in (0.0, 1.0) for p in picks)


def test_missing_surface_is_caught_not_hidden():
    solid, mesh, areas, support = PARTS["plate"]()
    areas = [a for a in areas if a["id"] != 1]
    try:
        res = _assemble(areas, support, mesh)
    except (CellError, AssemblyError):
        return
    assert abs(res.report["volume_mm3"] / solid.Volume() - 1) > 0.05


def test_near_duplicate_plane_still_gives_the_true_solid():
    solid, mesh, areas, support = PARTS["plate"]()
    dup = copy.deepcopy(areas[1])
    dup["id"] = 99
    dup["final"]["offset_mm"] += 0.01
    support = dict(support)
    support[99] = support[1] + np.array([0, 0, 0.01])
    res = _assemble(areas + [dup], support, mesh)
    assert res.report["n_solids"] == 1 and res.report["valid"]
    assert res.report["volume_mm3"] == pytest.approx(solid.Volume(), rel=1e-2)


def test_cell_cap_stops_an_explosion():
    _, _, areas, support = PARTS["plate"]()
    with pytest.raises(CellError, match="cells"):
        make_cells(_faces(areas, support), max_cells=2)


def test_no_faces_is_refused():
    with pytest.raises(CellError):
        make_cells([])


def test_nothing_kept_is_refused():
    with pytest.raises(AssemblyError):
        fuse_cells([], sources={})


def test_inside_test_must_answer_every_point():
    _, _, areas, support = PARTS["plate"]()
    cells = make_cells(_faces(areas, support))
    with pytest.raises(ValueError):
        pick_cells(cells, lambda p: np.ones(len(p) - 1, bool))


def test_open_shell_is_reported_open_not_solid():
    _, _, areas, support = PARTS["plate"]()
    face = face_for_area(areas[0], support[0], margin=MARGIN)
    res = fuse_cells([face], sources={0: face})
    assert res.report["n_solids"] == 0
    assert not res.report["closed"]
