"""DRAWING-RULES 105-107 (the owner's FB-109 cover review, 2026-12-22): part drawings name features by their shape,
never by what passes through them or a mating part; the build warns on banned words in labels and notes."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402


def test_whole_words_any_case():
    w = dwg.naming_words({}, local={})
    hits = dwg.naming_hits(["COIL SLOT", "wire notch", "SLOT, LONG", "WIREFRAME", "POSITION", "GND TAB"], w)
    assert sorted(h["word"] for h in hits) == ["COIL", "GND", "WIRE"]


def test_phrases_from_rule_106():
    w = dwg.naming_words({}, local={})
    hits = dwg.naming_hits(["CONTACT FACES FLAT .002", "CHECK BY FITTING THE MATING PART", "TOP AND BOTTOM FACES"], w)
    assert {h["word"] for h in hits} == {"CONTACT FACES", "BY FITTING", "MATING PART"}


def test_list_is_configurable():
    base = dwg.naming_words({}, local={})
    assert "COIL" in base and "TERMINAL" in base
    w = dwg.naming_words({"naming_words_ok": ["terminal"], "naming_words_add": ["sensor"]},
                         local={"naming_words_add": ["PUMP"], "naming_words_ok": ["COIL"]})
    assert "TERMINAL" not in w and "COIL" not in w and {"SENSOR", "PUMP"} <= set(w)
    assert dwg.naming_words({"naming_words": ["ONLY"]}, local={}) == ["ONLY"]


def test_title_block_text_is_skipped():
    sh = dwg.Sheet()
    sh.txt(10, 10, "MATERIAL: WIRE EDM C110")      # stands in for frame text
    sh.frame_span = (0, 1)
    sh.txt(100, 100, "LUG HOLE")
    sh.txt(100, 110, "LONG SLOT")
    p = dwg.naming_problems([sh], dwg.naming_words({}, local={}))
    assert p == [dict(word="LUG", text="LUG HOLE", sheet=1)]


def test_part_drawing_reports_naming_warnings(tmp_path):
    """the warning lands in <pdf>.checks.json and does not fail the build."""
    import part
    from build123d import Box, export_step
    step = str(tmp_path / "p.step")
    export_step(Box(40, 20, 3), step)
    spec = dict(file=step, pn="T-105", title="T", material="C110", process="machined", process_confirmed=True,
                notes=["COIL SLOT EDGES BROKEN .01 MAX.", "TOP AND BOTTOM FACES FLAT."])
    out = str(tmp_path / "t.pdf")
    part.make_part(spec, out)
    d = json.load(open(tmp_path / "t.checks.json"))
    assert [h["word"] for h in d["naming_warnings"]] == ["COIL"]
    assert d["naming_warnings"][0]["sheet"] == 1
    assert d["ok"] is True
