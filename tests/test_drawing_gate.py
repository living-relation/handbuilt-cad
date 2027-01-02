"""The drawing gate (DRAWING-RULES 111): an open item in the check report means the drawing is not ready."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "drawing"))
import explode  # noqa: E402
import gate  # noqa: E402
import textcheck  # noqa: E402

CLEAN = dict(pn="P-1", ok=True, approval=dict(approved=True, problems=[]), drafting_warnings=[], naming_warnings=[])


def _open(**kw):
    return gate.add_verdict(dict(CLEAN, **kw))


def test_a_clean_report_is_ready_for_release():
    ck = _open()
    assert ck["ready"] and ck["release_ready"] and ck["open_items"] == []
    assert gate.verdict(ck, "a.pdf")[0].startswith("DRAWING READY: P-1: no open items: ")


@pytest.mark.parametrize("key", list(gate.GATED))
def test_every_gated_entry_stops_a_drawing(key):
    entry = dict(sheet=2, view="top", problem="made_up", dim="10", rule="49")
    ck = _open(**{key: [entry]})
    assert not ck["release_ready"] and "made up (sheet 2, view top, dim 10)" in ck["open_items"][0]["text"]
    assert ck["ready"] is (gate.GATED[key][3] == gate.RELEASE)
    assert _open(**{key: []})["ready"]


@pytest.mark.parametrize("key", list(gate.SHEET_METAL))
def test_every_sheet_metal_entry_stops_a_drawing(key):
    assert not _open(sheet_metal={key: ["bad"]})["ready"] and _open(sheet_metal={key: []})["ready"]


@pytest.mark.parametrize("kw", [dict(ok=False), dict(dims_made_ordinate=[dict(view="top", dim="lin", not_printed="±.05")]),
                                dict(sheet_metal=dict(unfold=dict(reason="no bend found"))), dict(bom_tree="not checked: no assembly STEP"),
                                dict(ok=False, balloon_views=[dict(view="LABELS 1", overlaps=2, crowded=0, hidden=0)])])
def test_what_has_no_list_of_its_own_stops_a_drawing_too(kw):
    assert not _open(**kw)["ready"]


def test_what_only_matters_at_release_lets_a_review_drawing_through():
    ck = _open(approval=dict(approved=False, process=True), company_row=dict(problems=["logo not set on this PC"]), release_warnings=[dict(rule="8", text="no rev log")])
    assert ck["ready"] and not ck["release_ready"] and [i["rule"] for i in ck["open_items"]] == ["8", "43", "57"]


def test_the_owner_does_not_want_these_flagged():
    assert _open(no_tolerance_row=[dict(size=".1875")], decimals_not_given=[dict(size="10")])["release_ready"]     # 2026-12-25


def test_what_the_model_owns_is_never_an_open_item():
    """DRAWING-RULES 111a; the owner, 2027-01-02: "Drawing checks should never check things that are owned by the model"."""
    assert _open(thread_warnings=[dict(at=[0, 0, 0])])["release_ready"]
    assert not {"seated_screw_problems", "fastener_finish_warnings", "asm_process_missing", "thread_warnings"} & set(gate.GATED)
    assert not {"wrong_way", "wrong_way_head_first"} & set(explode.WHY)


def test_an_item_is_accepted_by_a_person_word_for_word():
    bad = [dict(sheet=1, text="2.150 ±.002")]
    line = _open(added_tolerances=bad)["open_items"][0]["text"]
    yes = dict(item=line, by="TP", why="press fit, the engineer's own")
    ck = _open(added_tolerances=bad, accepted=[yes])
    assert ck["ready"] and ck["accepted_items"][0]["by"] == "TP"
    assert not _open(added_tolerances=[dict(sheet=1, text="2.150 ±.001")], accepted=[yes])["ready"]        # another tolerance
    for wrong in (dict(yes, by="Claude"), dict(yes, by=""), dict(yes, why=" "), dict(by="TP", why="all of them")):
        ck = _open(added_tolerances=bad, accepted=[wrong])
        assert not ck["ready"] and "not used" in ck["accept_notes"][0]


def test_an_approval_is_never_accepted_away():
    ck = _open(approval=dict(approved=False, process=True))
    assert not _open(approval=dict(approved=False, process=True), accepted=[dict(item=ck["open_items"][0]["text"], by="TP", why="x")])["release_ready"]


def test_every_list_the_engine_reports_is_gated_or_left_out_on_purpose():
    """a new warning list in the engine has to be put in GATED or, with a reason, in NOT_GATED."""
    src = "".join((ROOT / "drawing" / f).read_text(encoding="utf-8") for f in ("part.py", "asm.py", "sheetmetal.py", "dwg.py", "revmarks.py", "noteflags.py", "steps.py"))
    named = set(re.findall(r"\b([a-z_]+_(?:problems|warnings|missing|crossings|differ|unplaced|flags|refused|trimmed|fewer|unchecked))\s*=\s*(?!\s*=)", src))
    known = set(gate.GATED) | set(gate.SHEET_METAL) | set(gate.NOT_GATED) | {"note_flags", "layout_problems", "aux_warnings", "cell_problems", "covered_unchecked"}
    assert sorted(named - known) == []


def _pdf(tmp_path, **kw):
    import hashlib
    f = tmp_path / "P-1.pdf"
    f.write_bytes(b"%PDF-1.4 " + gate.CREATOR.encode())
    ck = _open(pdf_sha=hashlib.sha256(f.read_bytes()).hexdigest()[:16], **kw)
    (tmp_path / "P-1.checks.json").write_text(json.dumps(ck))
    return f


def _cli(*a):
    r = subprocess.run([sys.executable, str(ROOT / "drawing" / "gate.py"), *map(str, a)], capture_output=True, text=True)
    return r.returncode, r.stdout


def test_command_line_on_good_bad_edited_and_reportless_files(tmp_path):
    f = _pdf(tmp_path, approval=dict(approved=False, process=True))
    assert _cli(tmp_path)[0] == 0 and _cli(tmp_path, "--release")[0] == 1
    f.write_bytes(f.read_bytes() + b" typed over")
    code, out = _cli(f)
    assert code == 1 and "not the one the engine wrote" in out
    _pdf(tmp_path, naming_warnings=[dict(sheet=1, word="FUSE", text="FUSE SLOT")])
    code, out = _cli(tmp_path)
    assert code == 1 and "FUSE SLOT" in out and "name it by its shape" in out
    os.remove(tmp_path / "P-1.checks.json")
    code, out = _cli(tmp_path)
    assert code == 1 and "no check report" in out
    (tmp_path / "P-1.pdf").write_bytes(b"%PDF-1.4 a maker's datasheet")
    assert _cli(tmp_path)[0] == 0


# ---- the typed words ----
def test_a_standard_needs_a_link_to_the_text_that_was_read():
    spec = dict(material="ASTM A36", weld_quality="ISO 5817-C", process="MJF", notes=["ANODIZE PER MIL-A-8625 TYPE II.", "MATERIAL: ASTM A1011"])
    assert [x["standard"] for x in textcheck.standards_not_read(spec)] == ["MIL-A-8625"]
    assert textcheck.standards_not_read(dict(spec, standards_read={"MIL-A-8625": "https://example.com/mil-a-8625"})) == []
    assert textcheck.standards_not_read(dict(spec, standards_read={"MIL-A-8625": "yes"})) != []
    assert textcheck.standards_not_read(dict(notes=["BREAK 3 TABS.", "SAND TO 220 GRIT", "M4 X 0.7", "END 2 UP", "BEND 90"])) == []


def test_a_name_that_ends_like_a_standard_is_none():
    """ST185-FB-100L: relay K-EPS-EN, terminals 30, 85, 86 and 87, and the template's view iso2 were each held as a standard."""
    names = lambda *t, **k: [x["standard"] for x in textcheck.standards_not_read(dict(k, notes=list(t)))]
    assert names("K-EPS-EN 30", "K-EPS-EN 85 - PINK", "K_EPS_EN 86", "K-EPS-EN 87", "PIN EN1", iso="iso2") == []
    assert names("PER EN 10025-2", "PER DIN EN 10025", "PER BS-EN 10025", "PER NF-EN 10025", "ISO2768-mK", "DIN912", "UL94 V-0", "AWS D1.1", "ISO-2768", "(EN 485-4)") == [
        "EN 10025-2", "DIN EN 10025", "BS-EN 10025", "EN 10025", "ISO2768-mK", "DIN912", "UL94", "AWS D1.1", "ISO-2768", "EN 485-4"]


def test_a_typed_sheet_number_must_exist():
    assert textcheck.typed_sheet_numbers(dict(notes=["SEE SHEET 3."]), 2) and not textcheck.typed_sheet_numbers(dict(notes=["SEE SHEET 2."]), 2)


def test_blank_materials():
    assert textcheck.blank_materials(dict(material="-"), "part") and not textcheck.blank_materials(dict(material="6061-T6"), "part")
    items = [dict(item=1, pn="P-2", desc="LEG"), dict(item=2, pn="P-3", desc="PLATE", mat="6061-T6"), dict(item=3, pn="", desc="PUMP", mfr="MKP-1"),
             dict(item=4, pn="A-4", desc="FRAME WELDMENT"), dict(item=5, pn="SSH-M3-0.5 x 12 18-8 SS", desc="Socket Head Screw, M3 x 0.5")]
    assert textcheck.blank_materials(dict(items=items), "assembly") == ["item 1, P-2"]
