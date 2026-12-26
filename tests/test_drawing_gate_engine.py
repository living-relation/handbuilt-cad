"""The engine writes the gate's verdict for real drawings: one that should fail and one that should pass (DRAWING-RULES 111)."""
import json
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("build123d")
ROOT = Path(__file__).resolve().parents[1]
for d in ("drawing", "tools/checks"):
    sys.path.insert(0, str(ROOT / d))
import gate  # noqa: E402
import part  # noqa: E402
import step_diff  # noqa: E402,F401


@pytest.fixture(scope="module")
def plate(tmp_path_factory):
    from build123d import Box, Cylinder, Pos, export_step
    f = tmp_path_factory.mktemp("m") / "plate.step"
    export_step(Pos(0, 0, 5) * (Box(80, 50, 10) - Pos(20, 10, 0) * Cylinder(4, 20)), str(f))
    return str(f)


def _draw(plate, folder, **kw):
    spec = dict(dict(file=plate, pn="P-1", title="PLATE", material="6061-T6", process="CNC MACHINED", process_confirmed=True, customer="ACME",
                     units="mm", notes=[], scale=1.0), **kw)
    pdf = str(folder / "P-1.pdf")
    part.make_part(spec, pdf)
    return pdf, json.load(open(pdf.replace(".pdf", ".checks.json")))


def test_a_good_drawing_is_ready(tmp_path, plate, capsys):
    pdf, ck = _draw(plate, tmp_path)
    assert ck["ready"], ck["open_items"]
    assert "DRAWING READY: P-1: " in capsys.readouterr().out
    assert gate.creator(pdf) == "drawing" and gate.check_pdf(pdf) == []
    from build123d import import_step
    assert gate.same_model(ck["model"], gate.model_print(import_step(plate)))


@pytest.mark.parametrize("kw,rule", [
    (dict(notes=["BOLTS TO THE FRAME."]), "105"),                       # what goes in a hole (86b), a part it meets (106)
    (dict(notes=["SEE SHEET 7."]), "13b"),
    (dict(notes=["ANODIZE PER MIL-A-8625."]), "110"),
    (dict(material="TBD"), "42"),
    (dict(notes=["FLATNESS ±.05 ALL OVER."]), "58"),
    (dict(drafting_check=False), "111"),
])
def test_a_bad_drawing_is_not_ready(tmp_path, plate, capsys, kw, rule):
    pdf, ck = _draw(plate, tmp_path, **kw)
    assert not ck["ready"] and rule in [i["rule"] for i in ck["open_items"]], ck["open_items"]
    assert "DRAWING NOT READY: P-1: " in capsys.readouterr().out and gate.check_pdf(pdf)


def test_an_item_a_person_accepts_clears_it(tmp_path, plate):
    note = dict(notes=["BOLT CIRCLE IS A REFERENCE.", "SEE SHEET 7."])
    _, ck = _draw(plate, tmp_path, **note)
    assert [i["rule"] for i in ck["open_items"] if i["when"] == "review"] == ["13b"]       # a bolt circle is a shape, not a bolt
    _, ck = _draw(plate, tmp_path, **note, accepted=[dict(item=ck["open_items"][0]["text"], by="TP", why="sheet 7 is the customer's")])
    assert ck["ready"] and ck["accepted_items"][0]["by"] == "TP"
