"""tools/checks/release_structure.py: version folders, AP242 STEP only, multi-solid parts warned, external parts."""
import os
import sys
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "checks"))
import release_structure as rs  # noqa: E402


def _box(path, dx=10.0, dy=20.0, dz=5.0):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from step_release import write_shape
    write_shape(BRepPrimAPI_MakeBox(float(dx), float(dy), float(dz)).Shape(), Path(path))


def _two(path):
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Trsf, gp_Vec
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from step_release import write_shape
    comp = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(comp)
    b.Add(comp, BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape())
    tr = gp_Trsf()
    tr.SetTranslation(gp_Vec(5, 0, 0))
    b.Add(comp, BRepBuilderAPI_Transform(BRepPrimAPI_MakeBox(2.0, 2.0, 2.0).Shape(), tr, True).Shape())
    write_shape(comp, Path(path))


def _embedded(path, names=("leg", "SHCS M4")):
    """One assembly STEP with every body embedded (no external files)."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_Controller
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.gp import gp_Trsf, gp_Vec

    STEPControl_Controller.Init_s()
    Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    doc, = app.NewDocument(TCollection_ExtendedString("MDTV-XCAF"), doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    assy = st.NewShape()
    for i, name in enumerate(names):
        lab = st.AddShape(BRepPrimAPI_MakeBox(4.0 + i, 4.0, 4.0).Shape(), False)
        TDataStd_Name.Set_s(lab, TCollection_ExtendedString(name))
        moved = gp_Trsf()
        moved.SetTranslation(gp_Vec(30 * i, 0, 0))
        st.AddComponent(assy, lab, TopLoc_Location(moved))
    TDataStd_Name.Set_s(assy, TCollection_ExtendedString("bracket"))
    st.UpdateAssemblies()
    w = STEPCAFControl_Writer()
    assert w.Transfer(doc)
    assert w.Write(str(path))


def _release(ver, parts=(("leg", 10.0), ("plate", 30.0))):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from step_release import write_assembly
    ver.mkdir(parents=True, exist_ok=True)
    write_assembly(ver / "bracket.step", [(n, BRepPrimAPI_MakeBox(x, 20.0, 5.0).Shape()) for n, x in parts])


def test_one_solid_part_passes_and_multi_solid_part_is_warned(tmp_path):
    ver = tmp_path / "revA"
    ver.mkdir()
    _box(ver / "leg.step")
    warns = []
    assert rs.check_release(tmp_path, warns) == []
    assert warns == ["revA/leg.step: made part has no drawing in this version (DRAWING-RULES 40)"]
    _two(ver / "leg.step")
    warns = []
    assert rs.check_release(tmp_path, warns) == []
    assert any("has 2 solids" in w for w in warns)
    assert rs.main([str(tmp_path)]) == 0


def test_external_release_passes(tmp_path):
    _release(tmp_path / "revA")
    assert rs.check_release(tmp_path) == []
    assert rs.check_release(tmp_path / "revA") == []


def test_embedded_parts_warned_fasteners_may_stay(tmp_path):
    ver = tmp_path / "revA"
    ver.mkdir()
    _embedded(ver / "bracket.step", names=("leg", "plate", "SHCS M4"))
    warns = []
    assert rs.check_release(tmp_path, warns) == []
    assert any("has 2 solids besides fasteners" in w for w in warns)
    _embedded(ver / "bracket.step", names=("leg", "SHCS M4", "washer M4"))
    assert rs.check_release(tmp_path) == []


def _with_inside(ver, *names):
    """An assembly with one external part and one inside body per name (the PDU enclosure's layout, 2026-12-24)."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    import step_release as sr
    (ver / "Parts").mkdir(parents=True)
    sr.write_shape(BRepPrimAPI_MakeBox(10.0, 20.0, 5.0).Shape(), ver / "Parts" / "leg.stp")
    doc, tool = sr._new_doc()
    top = sr._named(tool.NewShape(), "bracket")
    empty = sr.TopoDS_Compound()
    sr.BRep_Builder().MakeCompound(empty)
    labels = [sr._named(tool.AddShape(empty, False), "leg")]
    labels += [sr._named(tool.AddShape(BRepPrimAPI_MakeBox(4.0 + i, 4.0, 4.0).Shape(), False), n) for i, n in enumerate(names)]
    for lab in labels:
        tool.AddComponent(top, lab, sr.TopLoc_Location())
    tool.UpdateAssemblies()
    sr._write_label(top, ver / "bracket.step", {}, {"leg": "Parts/leg.stp"})


@pytest.mark.parametrize("name", ["SSH-M3-0.5 x 12 18-8 SS", "SBH-M3-0.5 x 6 18-8 SS", "SSC-M3-0.5 x 10 18-8 SS",
                                  "NHX-1/4-20 18-8 SS", "WGP-M5 x 10 18-8 SS", "FHS-M5-12",
                                  "SSH-M3-0.5 x 12 18-8 SS (1)", "SSH-M3-0.5 x 12 18-8 SS (SR Fastener)", "SHCS M4"])
def test_sr_fastener_may_stay_inside_an_assembly(tmp_path, name):
    _with_inside(tmp_path / "revA", name)
    assert rs.check_release(tmp_path) == []


@pytest.mark.parametrize("name", ["cover", "SS-100-A", "AS-12-3", "SSH-BRACKET", "leg (1)"])
def test_ordinary_part_inside_an_assembly_still_fails(tmp_path, name):
    _with_inside(tmp_path / "revA", "SSH-M3-0.5 x 12 18-8 SS", name)
    assert [f for f in rs.check_release(tmp_path) if f"embeds 1 non-fastener bodies ({name})" in f]


def test_a_fastener_in_parts_does_not_excuse_an_inside_part(tmp_path):
    """Bodies used to be counted against fastener names, so one name could cover any body."""
    _with_inside(tmp_path / "revA", "cover")
    root = tmp_path / "revA" / "bracket.step"
    text = root.read_text().replace("PRODUCT('leg','leg'", "PRODUCT('SHCS M4','SHCS M4'")
    root.write_text(text)
    assert any("embeds 1 non-fastener bodies (cover)" in f for f in rs.check_release(tmp_path))


def test_body_owner_is_found_through_a_linked_representation():
    """Some CAD exports keep the solid in a second representation, linked to the product's own one."""
    data = ("#1 = PRODUCT('SSH-M3-0.5 x 12 18-8 SS','SSH-M3-0.5 x 12 18-8 SS','it''s; #9',(#90));"
            "#2=PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE('','',#1,.NOT_KNOWN.);#3=PRODUCT_DEFINITION('','',#2,#91);"
            "#4=PRODUCT_DEFINITION_SHAPE('','',#3);#5=SHAPE_REPRESENTATION('',(#92),#93);#6=SHAPE_DEFINITION_REPRESENTATION(#4,#5);"
            "#7=ADVANCED_BREP_SHAPE_REPRESENTATION('',(#92,#8),#93);#8=MANIFOLD_SOLID_BREP('',#94);"
            "#10=SHAPE_REPRESENTATION_RELATIONSHIP('','',#5,#7);#11=BREP_WITH_VOIDS('',#95,(#96));")
    assert rs.body_products(data) == ["SSH-M3-0.5 x 12 18-8 SS", ""]


def test_screw_filed_as_its_own_file_is_only_a_warning(tmp_path):
    _release(tmp_path / "revA", parts=(("leg", 10.0), ("SSH-M3-0.5 x 12 18-8 SS", 3.0)))
    part = tmp_path / "revA" / "Parts" / "SSH-M3-0.5 x 12 18-8 SS.stp"
    import step_release as sr
    _doc, tool = sr._new_doc()
    sr._write_label(sr._named(tool.AddShape(sr.read_shape(part), False), part.stem), part, {}, {})
    warns = []
    assert rs.check_release(tmp_path, warns) == []
    assert any("belong inside the assembly STEP" in w for w in warns)


def test_missing_and_unused_parts_fail(tmp_path):
    ver = tmp_path / "revA"
    _release(ver)
    (ver / "Parts" / "plate.stp").unlink()
    _box(ver / "Parts" / "spare.stp")
    fails = rs.check_release(tmp_path)
    assert any("plate.stp, which is missing" in f for f in fails)
    assert any("Parts/spare.stp: no assembly references it" in f for f in fails)


def test_bought_part_needs_a_maker_file_and_may_be_multi_body(tmp_path):
    ver = tmp_path / "revA"
    _release(ver, parts=(("leg", 10.0),))
    (ver / "SUMMARY.md").write_text("# bracket / revA\n## Bought parts\n- hinge\n")
    assert any("no maker model" in f for f in rs.check_release(tmp_path))
    _two(ver / "Parts" / "hinge-maker.stp")
    (ver / "SUMMARY.md").write_text("# bracket / revA\n## Bought parts\n- hinge: Parts/hinge-maker.stp\n")
    fails = rs.check_release(tmp_path)
    assert not any("hinge-maker.stp: made part" in f or "no maker model" in f for f in fails)


def test_older_version_warns_until_prune_and_fourth_fails(tmp_path):
    for v in ("revB", "revB.01"):
        (tmp_path / v).mkdir()
    alone: list[str] = []
    assert rs.check_release(tmp_path, alone) == [] and not any("model versions" in w for w in alone)
    (tmp_path / "revA").mkdir()
    two: list[str] = []
    assert rs.check_release(tmp_path, two) == [] and any("2 model versions: prune still to come" in w for w in two)
    (tmp_path / "revC").mkdir()
    warns: list[str] = []
    assert rs.check_release(tmp_path, warns) == []  # just filed; the prune comes after the check
    assert any("3 model versions: prune still to come" in w for w in warns)
    (tmp_path / "revD").mkdir()
    assert any("4 model versions" in f for f in rs.check_release(tmp_path))


def test_clerical_version_with_drawings_only_passes(tmp_path):
    ver = tmp_path / "revD.01"
    (ver / "drawings").mkdir(parents=True)
    (ver / "SUMMARY.md").write_text("drawings only\n")
    (ver / "drawings" / "bracket-revD.01.pdf").write_bytes(b"%PDF")
    assert rs.check_release(tmp_path) == []


def test_other_model_formats_fail_but_f3d_is_allowed(tmp_path):
    # The user's F7 b (2026-11-23): a Fusion .f3d may be filed beside its STEP when needed.
    ver = tmp_path / "revA"
    ver.mkdir()
    (ver / "leg.f3d").write_bytes(b"fusion")
    (ver / "plate.stl").write_bytes(b"mesh")
    fails = rs.check_release(tmp_path)
    assert not any("leg.f3d" in f for f in fails)
    assert any("plate.stl" in f and "STEP only" in f for f in fails)


def test_duplicate_step_copies_fail(tmp_path):
    ver = tmp_path / "revA"
    (ver / "Parts").mkdir(parents=True)
    _box(ver / "leg.step")
    _box(ver / "Parts" / "leg.stp")
    assert any("duplicate" in f for f in rs.check_release(tmp_path))


def test_scripts_scans_and_notes_are_refused(tmp_path):
    ver = tmp_path / "revA"
    (ver / "src").mkdir(parents=True)
    (ver / "src" / "leg.py").write_text("print(1)\n")
    (ver / "scan.ply").write_text("cloud")
    (ver / "notes.md").write_text("todo")
    (ver / "REVLOG.md").write_text("| Rev |")
    fails = rs.check_release(tmp_path)
    assert any("src/" in f for f in fails)
    assert any("scan.ply" in f and "scan" in f for f in fails)
    assert any("notes.md" in f for f in fails)
    assert not any(f.startswith("revA/REVLOG.md") for f in fails)


def test_ap214_header_fails(tmp_path):
    path = tmp_path / "leg.step"
    path.write_text("ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n")
    assert any("not AP242" in f for f in rs.check_release(tmp_path))


def test_cli_exit_code(tmp_path):
    ver = tmp_path / "revA"
    ver.mkdir()
    _two(ver / "arm.step")
    assert rs.main([str(tmp_path)]) == 0  # multi-solid part is only a warning
    (ver / "arm.stl").write_text("solid x")
    assert rs.main([str(tmp_path)]) == 1  # a real failure still exits 1


# ---- the filed drawings (DRAWING-RULES 111) ----
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import gate  # noqa: E402


def _part_drawing(ver, dx=10.0, name="leg", **kw):
    """a filed part drawing: the report the engine writes, without drawing one (tests/test_drawing_gate_engine.py draws)."""
    import hashlib
    import json
    from build123d import Box
    (ver / "drawings").mkdir(parents=True, exist_ok=True)
    pdf = ver / "drawings" / f"{name}.pdf"
    pdf.write_bytes(b"%PDF " + gate.CREATOR.encode())
    ck = dict(dict(pn=name.upper(), ok=True, approval=dict(approved=True), pdf_sha=hashlib.sha256(pdf.read_bytes()).hexdigest()[:16],
                   model=gate.model_print(Box(dx, 20.0, 5.0), "leg.step")), **kw)
    pdf.with_suffix(".checks.json").write_text(json.dumps(gate.add_verdict(ck)))
    return pdf


def _job(tmp_path, ver="revA"):
    v = tmp_path / ver
    v.mkdir()
    _box(v / "leg.step")
    return v


def test_a_clean_filed_drawing_passes(tmp_path):
    _part_drawing(_job(tmp_path))
    warns = []
    assert rs.check_release(tmp_path, warns) == [] and warns == []


@pytest.mark.parametrize("kw,says", [(dict(naming_warnings=[dict(sheet=1, word="FUSE", text="FUSE SLOT")]), "FUSE SLOT"),
                                     (dict(approval=dict(approved=False, process=True)), "not approved yet"),
                                     (dict(dx=12.0), "another model than leg.step")])
def test_a_filed_drawing_with_an_open_item_fails(tmp_path, kw, says):
    _part_drawing(_job(tmp_path), **kw)
    fails = rs.check_release(tmp_path)
    assert len(fails) == 1 and says in fails[0]


def test_a_filed_drawing_needs_its_report_and_may_not_be_edited(tmp_path):
    pdf = _part_drawing(_job(tmp_path))
    pdf.write_bytes(pdf.read_bytes() + b" typed over")
    assert "not the one the engine wrote" in rs.check_release(tmp_path)[0]
    pdf.with_suffix(".checks.json").unlink()
    assert "no check report" in rs.check_release(tmp_path)[0]
    pdf.write_bytes(b"%PDF from before the gate")
    warns = []
    assert rs.check_release(tmp_path, warns) == [] and "no check report" in warns[0]
    pdf.write_bytes(b"%PDF " + gate.REDLINE.encode())
    assert "redline" in rs.check_release(tmp_path)[0]


def test_only_the_newest_version_fails(tmp_path):
    _part_drawing(_job(tmp_path), approval=dict(approved=False, process=True))
    _part_drawing(_job(tmp_path, "revB"))
    warns = []
    assert rs.check_release(tmp_path, warns) == [] and any("not approved yet" in w for w in warns)
    _part_drawing(tmp_path / "revB.01", approval=dict(approved=False, process=True))
    assert any(f.startswith("revB.01/") for f in rs.check_release(tmp_path))


def test_printed_parts_need_their_list(tmp_path):
    v = _job(tmp_path)
    _part_drawing(v, process_kind="printed")
    assert rs.check_release(tmp_path) == []             # one part, no assembly
    _part_drawing(v, name="frame-assembly", balloon_views=[], model=None)
    assert "printed parts list" in rs.check_release(tmp_path)[0]
    (v / "drawings" / "frame-printed-parts.pdf").write_bytes(b"%PDF list")
    assert rs.check_release(tmp_path) == []


def test_the_tool_that_made_the_model_is_named(tmp_path):
    """CAD-RULES 12: the template's hint left in place fails, a named tool or "unconfirmed" passes, no line warns."""
    v = _job(tmp_path)
    (v / "SUMMARY.md").write_text(rs.rev.TEMPLATE)
    assert '"Made with" is not filled in' in rs.check_release(tmp_path)[0]
    for good in ("build123d 0.13", "unconfirmed"):
        (v / "SUMMARY.md").write_text(f"# job / revA\n- Made with: {good}\n")
        assert rs.check_release(tmp_path) == []
    (v / "SUMMARY.md").write_text("# job / revA\n")
    warns = []
    assert rs.check_release(tmp_path, warns) == [] and any("no \"Made with\" line" in w for w in warns)


def test_every_made_part_has_a_drawing(tmp_path):
    v = tmp_path / "revA"
    _release(v)      # leg and plate
    own = dict(company_row=dict(owner="spark", problems=[]))
    _part_drawing(v, **own)
    says = "made part has no drawing in this version (DRAWING-RULES 40)"
    fails = [f for f in rs.check_release(tmp_path) if says in f]
    assert len(fails) == 1 and fails[0].startswith("revA/plate")
    _part_drawing(v, dx=30.0, name="plate", model=None, **own)      # found by its number
    assert [f for f in rs.check_release(tmp_path) if says in f] == []


def test_a_personal_project_needs_no_drawing(tmp_path):
    """the owner, 2026-12-26: a drawing is required only for what goes into a PDM system; a personal project gets what he asks for."""
    v = tmp_path / "revA"
    _release(v)
    _part_drawing(v, company_row=dict(owner="personal", problems=[]))
    warns = []
    assert [f for f in rs.check_release(tmp_path, warns) if "no drawing" in f] == []
    assert [w for w in warns if "no drawing" in w] == []


def test_with_no_drawing_filed_the_repo_mark_says_whose_design_it_is(tmp_path, monkeypatch):
    v = tmp_path / "job" / "revA"
    _release(v)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    monkeypatch.chdir(repo)
    warns = []
    assert [f for f in rs.check_release(tmp_path / "job", warns) if "no drawing" in f] == []
    assert len([w for w in warns if "made part has no drawing" in w]) == 2      # nothing says whose design: leg and plate
    (repo / "handbuilt-cad.toml").write_text("[drawing]\npersonal = true\n")
    warns = []
    assert [f for f in rs.check_release(tmp_path / "job", warns) if "no drawing" in f] == []
    assert [w for w in warns if "no drawing" in w] == []


def test_one_company_drawing_in_a_personal_folder_asks_for_the_rest(tmp_path):
    v = tmp_path / "revA"
    _release(v)
    _part_drawing(v, company_row=dict(owner="spark", problems=[]))
    assert len([f for f in rs.check_release(tmp_path) if "made part has no drawing" in f]) == 1


def test_a_bought_part_needs_no_drawing(tmp_path):
    v = tmp_path / "revA"
    _release(v)
    _part_drawing(v, company_row=dict(owner="spark", problems=[]))
    plate = next(p for p in (v / "Parts").iterdir() if p.stem == "plate")
    (v / "SUMMARY.md").write_text(f"## Bought parts\n- plate: Parts/{plate.name}\n")
    assert [f for f in rs.check_release(tmp_path) if "no drawing" in f] == []
