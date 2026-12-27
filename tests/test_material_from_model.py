"""A part's material is the model's own; a person may type other words over it on one drawing (DRAWING-RULES 42, CAD-RULES 27;
the owner, 2026-12-26: "model by default. User may overwrite in drawing editor"). Typed words are noted, never a stop; with
nothing from the model and nothing typed the box stays blank and the drawing is held. Typed words print exactly as typed."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drawing"))
import dwg  # noqa: E402
import gate  # noqa: E402
import part  # noqa: E402


@pytest.fixture(scope="module")
def plate(tmp_path_factory):
    from build123d import Box, Cylinder, Pos, export_step
    f = tmp_path_factory.mktemp("m") / "plate.step"
    export_step(Pos(0, 0, 5) * (Box(80, 50, 10) - Pos(20, 10, 0) * Cylinder(4, 20)), str(f))
    return str(f)


@pytest.mark.parametrize("spec,text,src,notes", [
    (dict(model_material="Aluminum 6061"), "Aluminum 6061", "model", 0),                              # the model's own words
    (dict(model_material="Aluminum 6061", material="aluminum-6061"), "aluminum-6061", "typed", 0),    # typed words print as typed
    (dict(model_material="Aluminum 6061", material="6061-T6 PLATE"), "6061-T6 PLATE", "typed", 1),    # a person typed over it
    (dict(model_material="Aluminum 6061", material="TBD"), "TBD", "typed", 1),                        # a placeholder too, as before
    (dict(material="PA12 MJF"), "PA12 MJF", "typed", 1),                                              # the model names none
    (dict(), "", None, 0),
])
def test_the_model_gives_the_material_and_typed_words_go_over_it(spec, text, src, notes):
    got = dwg.resolve_material(dict(spec, pn="P-1"))
    assert got[:2] == (text, src) and len(got[2]) == notes
    assert all("typed" in n for n in got[2])


def test_the_file_beside_the_step_names_the_models_material(tmp_path, plate):
    step = tmp_path / "p.step"
    step.write_bytes(Path(plate).read_bytes())
    side = tmp_path / "p.bom.json"
    side.write_text(json.dumps(dict(step_sha256=hashlib.sha256(step.read_bytes()).hexdigest(), material="PA12 (MJF)")))
    assert dwg.resolve_material(dict(file=str(step)))[:2] == ("PA12 (MJF)", "model")
    assert dwg.resolve_material(dict(file=str(step), model_material="ABS"))[0] == "ABS"       # the spec's own reading comes first
    side.write_text(json.dumps(dict(step_sha256="0" * 64, material="PA12 (MJF)")))            # written with another STEP: not used
    assert dwg.resolve_material(dict(file=str(step)))[:2] == ("", None)


def _draw(plate, folder, **kw):
    spec = dict(dict(file=plate, pn="P-1", title="PLATE", process="CNC MACHINED", process_confirmed=True, customer="ACME", units="mm", notes=[],
                     scale=1.0), **kw)
    got = []
    real = part.render
    part.render = lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1]
    try:
        part.make_part(spec, str(folder / "P-1.pdf"))
    finally:
        part.render = real
    return json.load(open(folder / "P-1.checks.json")), [str(it[3]) for it in got[0].items if it[0] == "tx"]


def test_the_title_block_prints_the_models_material(tmp_path, plate):
    ck, texts = _draw(plate, tmp_path, model_material="Aluminum 6061")
    assert "Aluminum 6061" in texts and ck["material_from"] == "model" and ck["material_notes"] == [] and ck["ready"], ck["open_items"]


def test_what_prints_is_what_the_rest_of_the_build_reads():
    """the rev record, the tolerance block and the blank check all read spec['material'] (DRAWING-RULES 5, 58, 42)."""
    spec = dict(pn="P-1", model_material="PA12 (MJF)")
    assert dwg.apply_material(spec) == spec["material"] == "PA12 (MJF)" and spec["_material_src"] == "model"


def test_a_typed_material_prints_and_is_only_noted(tmp_path, plate, capsys):
    ck, texts = _draw(plate, tmp_path, model_material="Aluminum 6061", material="6061-T6 PLATE")
    assert "6061-T6 PLATE" in texts and "Aluminum 6061" not in texts
    assert ck["material_from"] == "typed" and ck["model_material"] == "Aluminum 6061" and len(ck["material_notes"]) == 1
    assert ck["ready"], ck["open_items"]                       # a note, never a stop
    assert "NOTE: P-1: MATERIAL prints the typed '6061-T6 PLATE'; the model says 'Aluminum 6061'" in capsys.readouterr().out
    assert "material_notes" in gate.NOT_GATED


def test_no_material_from_the_model_or_a_person_leaves_the_box_blank_and_holds_the_drawing(tmp_path, plate):
    ck, texts = _draw(plate, tmp_path)
    assert ck["material_from"] is None and not ck["ready"]
    assert "42" in [i["rule"] for i in ck["open_items"]], ck["open_items"]
    assert not any("6061" in t or "ALUMIN" in t.upper() for t in texts)      # nothing is guessed


def test_a_sheet_metal_part_keeps_its_gauge_line_on_a_second_build(tmp_path):
    """the gauge line a build wrote into the spec is not read as typed by the next one (rules 74, 76)."""
    spec = dict(sheet_metal=dict(material="steel"), material="16 GA (.0598 ±.006) STEEL", _material_line="16 GA (.0598 ±.006) STEEL")
    assert dwg.resolve_material(spec)[:3] == ("", "model", [])
    spec["material"] = "CUSTOMER SUPPLIED SHEET"
    assert dwg.resolve_material(spec)[:2] == ("CUSTOMER SUPPLIED SHEET", "typed")


def test_a_typed_placeholder_prints_as_before_and_holds_the_drawing(tmp_path, plate):
    ck, texts = _draw(plate, tmp_path, material="TBD")
    assert "TBD" in texts and not ck["ready"] and "42" in [i["rule"] for i in ck["open_items"]]
