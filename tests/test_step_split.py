"""tools/step_release.py --from-export: a one-file assembly STEP becomes a release (CAD-RULES 21-22)."""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "checks"))

from build123d import import_step  # noqa: E402
from OCP.BRep import BRep_Builder  # noqa: E402
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder  # noqa: E402
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB  # noqa: E402
from OCP.TCollection import TCollection_ExtendedString  # noqa: E402
from OCP.TDataStd import TDataStd_Name  # noqa: E402
from OCP.TDocStd import TDocStd_Document  # noqa: E402
from OCP.TopLoc import TopLoc_Location  # noqa: E402
from OCP.TopoDS import TopoDS_Compound  # noqa: E402
from OCP.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool  # noqa: E402
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec  # noqa: E402

import release_structure as rs  # noqa: E402
import step_release as sr  # noqa: E402

SCREW = "SSH-M3-0.5 x 12 18-8 SS"
FLOATING_NUT = "LAS-M4-1MD"   # SR Fasteners makes this one from two bodies


class Tree:
    """A named assembly tree, written as one STEP with every body inside, as Fusion exports it."""

    def __init__(self):
        self.doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
        self.tool = XCAFDoc_DocumentTool.ShapeTool_s(self.doc.Main())
        self.colors = XCAFDoc_DocumentTool.ColorTool_s(self.doc.Main())

    def part(self, name, *shapes, color=None):
        shape = shapes[0]
        if len(shapes) > 1:
            shape = TopoDS_Compound()
            BRep_Builder().MakeCompound(shape)
            for s in shapes:
                BRep_Builder().Add(shape, s)
        label = self.tool.AddShape(shape, False)
        TDataStd_Name.Set_s(label, TCollection_ExtendedString(name))
        if color:
            self.colors.SetColor(label, Quantity_Color(*color, Quantity_TOC_RGB), XCAFDoc_ColorSurf)
        return label

    def assembly(self, name, *placed):
        label = self.tool.NewShape()
        TDataStd_Name.Set_s(label, TCollection_ExtendedString(name))
        for part, (x, y, z), turn in placed:
            move = gp_Trsf()
            move.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), turn)
            move.SetTranslationPart(gp_Vec(x, y, z))
            self.tool.AddComponent(label, part, TopLoc_Location(move))
        self.tool.UpdateAssemblies()
        return label

    def write(self, top, path, descriptions=None):
        sr._write_label(top, path, descriptions or {}, {})
        return path


def _box(x, y, z):
    return BRepPrimAPI_MakeBox(float(x), float(y), float(z)).Shape()


def _export(path):
    """top: a plate, the same subassembly twice (two legs, one turned, and two screws), one more screw, a floating nut."""
    t = Tree()
    plate = t.part("plate", _box(100, 50, 5), color=(1.0, 0.0, 0.0))
    leg = t.part("leg", _box(10, 20, 30))
    screw = t.part(SCREW, BRepPrimAPI_MakeCylinder(1.5, 12.0).Shape())
    nut = t.part(FLOATING_NUT, _box(8, 8, 1), BRepPrimAPI_MakeCylinder(3.0, 0.5).Shape())
    side = t.assembly("side", (leg, (0, 0, 0), 0), (leg, (20, 0, 0), 1.0), (screw, (5, 5, 30), 0), (screw, (25, 5, 30), 0))
    top = t.assembly("rack v3", (plate, (0, 0, 40), 0), (side, (0, 0, 0), 0), (side, (200, 0, 0), 0.5),
                     (screw, (50, 25, 45), 0), (nut, (70, 25, 45), 0))
    return t.write(top, path, {"plate": "Base plate, 6061-T6"})


def _where(path):
    return sorted((round(s.volume, 1), *(round(c, 2) for c in s.center())) for s in import_step(str(path)).solids())


def test_split_keeps_tree_placements_repeats_and_inside_screws(tmp_path):
    export = _export(tmp_path / "fusion.step")
    ver = tmp_path / "rack" / "revA"
    written = sr.split_export(export, ver / "rack.step")
    assert sorted(p.name for p in written) == ["leg.stp", "plate.stp", "side.stp"]
    assert sorted(p.name for p in (ver / "Parts").iterdir()) == ["leg.stp", "plate.stp", "side.stp"]
    assert len(_where(export)) == 12
    assert _where(ver / "rack.step") == _where(export)   # nested references resolve, every repeat in its place
    top, side = ((ver / f).read_text() for f in ("rack.step", "Parts/side.stp"))
    assert sorted(set(rs.body_products(top))) == [FLOATING_NUT, SCREW]
    assert rs.body_products(side) == [SCREW]             # one body, placed twice
    assert "'Parts/side.stp'" in top and "'leg.stp'" in side and "'Parts/leg.stp'" not in top
    for p in (ver / "rack.step", *written):
        assert "AP242" in p.read_text().split("DATA;", 1)[0]
    warns = []
    assert rs.check_release(tmp_path / "rack", warns) == [] and warns == []


def test_split_keeps_descriptions_and_colors(tmp_path):
    sr.split_export(_export(tmp_path / "fusion.step"), tmp_path / "revA" / "rack.step")
    plate = (tmp_path / "revA" / "Parts" / "plate.stp").read_text()
    assert "Base plate, 6061-T6" in plate
    assert "DRAUGHTING_PRE_DEFINED_COLOUR('red')" in plate or "COLOUR_RGB" in plate


def test_split_never_overwrites(tmp_path):
    export = _export(tmp_path / "fusion.step")
    root = tmp_path / "revA" / "rack.step"
    (root.parent / "Parts").mkdir(parents=True)
    (root.parent / "Parts" / "leg.stp").write_text("mine")
    with pytest.raises(sr.StepReleaseError, match="already in .*leg.stp"):
        sr.split_export(export, root)
    assert (root.parent / "Parts" / "leg.stp").read_text() == "mine" and not root.exists()


def test_split_that_reads_back_wrong_leaves_no_files(tmp_path, monkeypatch):
    export = _export(tmp_path / "fusion.step")
    monkeypatch.setattr(sr, "_same_solids", lambda a, b: False)
    with pytest.raises(sr.StepReleaseError, match="does not match"):
        sr.split_export(export, tmp_path / "revA" / "rack.step")
    assert [p for p in (tmp_path / "revA").rglob("*") if p.is_file()] == []


def test_same_solids_sees_a_moved_or_missing_part():
    a = [(10.0, 0.0, 0.0, 0.0), (10.0, 5.0, 0.0, 0.0)]
    assert sr._same_solids(a, a[::-1])
    assert not sr._same_solids(a, a[:1])
    assert not sr._same_solids(a, [a[0], a[0]])


def test_split_stops_on_two_parts_with_one_name_and_on_a_single_part(tmp_path):
    t = Tree()
    one, two = t.part("leg", _box(1, 2, 3)), t.part("leg", _box(4, 5, 6))
    export = t.write(t.assembly("top", (one, (0, 0, 0), 0), (two, (20, 0, 0), 0)), tmp_path / "e.step")
    with pytest.raises(sr.StepReleaseError, match="both named 'leg'"):
        sr.split_export(export, tmp_path / "revA" / "top.step")
    sr.write_shape(_box(1, 2, 3), tmp_path / "one.step")
    with pytest.raises(sr.StepReleaseError, match="not an assembly"):
        sr.split_export(tmp_path / "one.step", tmp_path / "revA" / "top.step")
    assert not (tmp_path / "revA").exists()


def test_split_stops_on_a_body_that_is_not_a_component(tmp_path):
    t = Tree()
    export = t.write(t.assembly("top", (t.part("leg", _box(1, 2, 3)), (0, 0, 0), 0)), tmp_path / "e.step")
    sr.write_shape(_box(4, 5, 6), tmp_path / "loose.step")
    # put the loose box straight into the top assembly's own representation, with its entity numbers out of the way
    text = export.read_text()
    box = re.sub(r"#(\d+)", lambda m: f"#{int(m[1]) + 100000}", (tmp_path / "loose.step").read_text().split("DATA;")[1])
    solid = re.search(r"#(\d+) = MANIFOLD_SOLID_BREP", box)[1]
    top_rep = re.search(r"SHAPE_DEFINITION_REPRESENTATION\(#\d+,#(\d+)\)", text)[1]
    text = re.sub(rf"(#{top_rep} = SHAPE_REPRESENTATION\(''\s*,\()", rf"\g<1>#{solid},", text)
    # only the box's geometry comes along, not its product
    text = text.replace("DATA;", "DATA;" + "".join(e + ";" for e in box.split("ENDSEC;")[0].split(";")[:-1] if not re.search(
        r"= (PRODUCT|SHAPE_DEFINITION|APPLICATION|ADVANCED_BREP)", e)), 1)
    export.write_text(text)
    with pytest.raises(sr.StepReleaseError, match="'top' holds a loose body"):
        sr.split_export(export, tmp_path / "revA" / "top.step")


def test_split_file_names_drop_characters_windows_refuses(tmp_path):
    t = Tree()
    export = t.write(t.assembly("top", (t.part("plate 1/4", _box(1, 2, 3)), (7, 0, 0), 0)), tmp_path / "e.step")
    written = sr.split_export(export, tmp_path / "revA" / "top.step")
    assert [p.name for p in written] == ["plate 1-4.stp"]
    assert _where(tmp_path / "revA" / "top.step") == _where(export)


def test_command_line(tmp_path, capsys):
    export = _export(tmp_path / "fusion.step")
    root = tmp_path / "revA" / "rack.step"
    assert sr.main(["--from-export", str(export), str(root)]) == 0
    assert sr.main(["--from-export", str(export), str(root)]) == 1   # already filed
    assert sr.main(["--from-export", str(export)]) == 2
    assert "usage" in capsys.readouterr().err
