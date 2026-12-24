"""Fillets last: measured fillets go onto the finished sharp solid.

The sharp solid is built from the flats alone, then each fitted fillet is put
on the edge between its two flats. Asserted against the true filleted part:
volume matches, the solid stays one valid closed body. A fillet that cannot be
made is skipped and listed (CAD-RULES.md rule 11), never dropped silently and
never allowed to break the solid.
"""
import copy

import pytest

from fairsolid.cell_pick import pick_cells
from fairsolid.cell_split import make_cells
from fairsolid import fillet_apply
from fairsolid.fillet_apply import apply_fillets
from fairsolid.occ_surfaces import area_margins, face_for_area
from fairsolid.solid_tidy import fuse_cells

from s60_parts import FILLET_PARTS

MARGIN = 3.0


def _sharp(flats, support, mesh, fillets):
    margins = area_margins(flats + fillets, MARGIN)
    faces = {a["id"]: face_for_area(a, support[a["id"]], margin=margins[a["id"]]) for a in flats}
    cells = make_cells(list(faces.values()))
    picks = pick_cells(cells, mesh.contains)
    res = fuse_cells([c for c, p in zip(cells, picks) if p["keep"]], sources=faces)
    return res, faces


@pytest.fixture(scope="module", params=sorted(FILLET_PARTS))
def part(request):
    return FILLET_PARTS[request.param]()


@pytest.mark.parametrize("apart", [False, True])
def test_fillets_bring_the_sharp_solid_to_the_true_part(part, apart):
    solid, mesh, flats, support, fillets = part
    sharp, faces = _sharp(flats, support, mesh, fillets)
    assert sharp.report["volume_mm3"] != pytest.approx(solid.Volume(), rel=1e-4)
    out = apply_fillets(sharp.shape, fillets, faces, apart=apart)
    assert out.report["applied"] == sorted(f["id"] for f in fillets)
    assert out.report["skipped"] == []
    assert out.report["valid"] and out.report["closed"] and out.report["n_solids"] == 1
    assert out.report["volume_mm3"] == pytest.approx(solid.Volume(), rel=1e-3)


def test_impossible_fillet_is_skipped_and_listed_and_solid_survives():
    solid, mesh, flats, support, fillets = FILLET_PARTS["plate"]()
    sharp, faces = _sharp(flats, support, mesh, fillets)
    huge = copy.deepcopy(fillets[0])
    huge["final"]["diameter_mm"] = 200.0
    huge["fillet"]["radius_mm"] = 100.0
    out = apply_fillets(sharp.shape, [huge] + fillets[1:], faces)
    assert [s["area"] for s in out.report["skipped"]] == [huge["id"]]
    assert out.report["skipped"][0]["reason"]
    assert out.report["valid"] and out.report["n_solids"] == 1


def test_a_fillet_that_never_ends_is_stopped_and_listed(monkeypatch):
    solid, mesh, flats, support, fillets = FILLET_PARTS["plate"]()
    sharp, faces = _sharp(flats, support, mesh, fillets)
    monkeypatch.setattr(fillet_apply, "FILLET_S", 0.01)
    out = apply_fillets(sharp.shape, fillets[:1], faces, apart=True)
    assert out.report["applied"] == [] and "still busy" in out.report["skipped"][0]["reason"]
    monkeypatch.setattr(fillet_apply, "FILLETS_S", 0.0)
    out = apply_fillets(sharp.shape, fillets[:1], faces, apart=True)
    assert "not tried" in out.report["skipped"][0]["reason"]
    assert out.report["valid"] and out.report["n_solids"] == 1


def test_fillet_between_flats_that_never_meet_is_skipped():
    solid, mesh, flats, support, fillets = FILLET_PARTS["plate"]()
    sharp, faces = _sharp(flats, support, mesh, fillets)
    lost = copy.deepcopy(fillets[0])
    lost["fillet"]["between_flats"] = [0, 1]
    out = apply_fillets(sharp.shape, [lost], faces)
    assert out.report["applied"] == []
    assert "no shared edge" in out.report["skipped"][0]["reason"]


@pytest.mark.parametrize("bad", [
    {"id": 50, "kind": "fillet", "final": {"diameter_mm": -1}, "fillet": {"between_flats": [2, 4]}},
    {"id": 51, "kind": "fillet", "final": {"diameter_mm": float("nan")}, "fillet": {"between_flats": [2, 4]}},
    {"id": 52, "kind": "fillet", "final": {"diameter_mm": 10}, "fillet": {"between_flats": [2]}},
    {"id": 53, "kind": "fillet", "final": {"diameter_mm": 10}},
])
def test_bad_fillet_records_are_skipped_with_a_reason(bad):
    solid, mesh, flats, support, fillets = FILLET_PARTS["plate"]()
    sharp, faces = _sharp(flats, support, mesh, fillets)
    out = apply_fillets(sharp.shape, [bad], faces)
    assert out.report["applied"] == []
    assert out.report["skipped"][0]["area"] == bad["id"]
    assert out.report["volume_mm3"] == pytest.approx(sharp.report["volume_mm3"], rel=1e-9)


def test_fillet_faces_are_counted_not_reported_as_orphans(part):
    solid, mesh, flats, support, fillets = part
    sharp, faces = _sharp(flats, support, mesh, fillets)
    out = apply_fillets(sharp.shape, fillets, faces)
    assert out.report["fillet_faces"] >= len(fillets)
    assert out.report["faces_without_area"] == 0


def test_a_fillet_that_leaves_a_face_with_crossed_edges_is_refused():
    """Seen on the knuckle: the validity check passed it, an STL export dropped it."""
    import cadquery as cq
    box = cq.Workplane().box(10, 10, 10).val()
    rounded = box.fillet(1.0, box.Edges()[:1])
    assert not fillet_apply._no_triangles(box.wrapped, rounded.wrapped)
    corners = [(20, 0, 0), (30, 10, 0), (30, 0, 0), (20, 10, 0), (20, 0, 0)]          # a bow tie
    bow = cq.Face.makeFromWires(cq.Wire.makePolygon([cq.Vector(*p) for p in corners]))
    both = cq.Compound.makeCompound([rounded, bow])
    assert fillet_apply._no_triangles(box.wrapped, both.wrapped)
    assert not fillet_apply._no_triangles(both.wrapped, both.wrapped)                 # not this fillet's doing
