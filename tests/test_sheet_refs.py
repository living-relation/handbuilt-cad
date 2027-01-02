"""Sheet references by anchor (DRAWING-RULES 13b): notes name sheets by anchor, the engine numbers them after layout, so BOM
continuation sheets right after sheet 1 renumber every reference; a typed sheet number or an anchor that does not resolve
fails the build."""
import json
import os
import sys

import pytest
from build123d import Box, Location

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import asm  # noqa: E402
import dwg  # noqa: E402
import sheetrefs as SR  # noqa: E402


def _items(n):
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    cover = Box(80, 60, 20).moved(Location((0, 0, 14)))
    items = [dict(item=1, qty=1, pn="P-1", desc="BASE", shapes=[base], primary=True),
             dict(item=2, qty=1, pn="P-2", desc="COVER", shapes=[cover], primary=True)]
    for i in range(3, n + 1):
        items.append(dict(item=i, qty=2, pn=f"HW-{i:03d}", desc=f"HARDWARE ITEM {i}, A LONGER TEXT TO WRAP TWO LINES",
                          mat="STEEL, ZINC PLATED"))
    return items


def _steps():
    mk = lambda no: dict(no=no, title=f"COVER ON {no}", subtitle="SEE {sheet:main} FOR THE BOM", base=[1], move=[(2, (0, 0, 40))])
    return [[mk(1), mk(2), mk(3), mk(4)], [mk(5)]]     # two install sheets: steps 1-4, step 5


def _texts(sh):
    return [str(it[3]) for it in sh.items if it[0] == 'tx']


@pytest.fixture
def captured(monkeypatch):
    got = {}
    real = asm.render

    def keep(sheets, *a, **k):
        got['sheets'] = sheets
        return real(sheets, *a, **k)
    monkeypatch.setattr(asm, 'render', keep)
    return got


NOTES = ["INSTALL ORDER: {sheets:step:1..step:5} (STEPS 1-5).", "STEP 5 IS ON {sheet:step:5}; LAST SHEET {sheetno:last}."]


@pytest.mark.parametrize("n_items,n_bom", [(5, 0), (60, 1), (200, 2)])
def test_references_follow_the_bom_sheets(tmp_path, captured, n_items, n_bom):
    rep = asm.make_assembly(dict(title="T", pn=f"T-R{n_bom}", items=_items(n_items), notes=NOTES, asked_for=dict(build_steps='TP'), stage_sheets=_steps()),
                            str(tmp_path / 't.pdf'))
    b = len(rep['bom_sheets'])
    if n_bom < 2:
        assert b == n_bom
    else:
        assert b >= 2
    # order: sheet 1, BOM sheets, install sheets
    assert [s['kind'] for s in rep['sheet_order']] == ['main'] + ['bom'] * b + ['install', 'install']
    assert rep['bom_sheets'] == list(range(2, 2 + b))
    i1, i2 = 2 + b, 3 + b
    assert rep['notes'][0] == f"INSTALL ORDER: SHEETS {i1}-{i2} (STEPS 1-5)."
    assert rep['notes'][1] == f"STEP 5 IS ON SHEET {i2}; LAST SHEET {i2}."
    sheets = captured['sheets']
    assert any(t.startswith('STEP 1:') for t in _texts(sheets[i1 - 1]))
    assert any(t.startswith('STEP 5:') for t in _texts(sheets[i2 - 1]))
    assert rep['sheet_ref_problems'] == [] and rep['ok'] is True and rep['layout_overlaps'] == []
    assert {r['resolved'] for r in rep['sheet_refs']} >= set(rep['notes'])
    if b:
        assert f"BOM CONTINUED ON SHEET 2" in _texts(sheets[0])
        assert 'BILL OF MATERIALS (CONTINUED FROM SHEET 1)' in _texts(sheets[1])
    if b >= 2:
        assert 'BILL OF MATERIALS (CONTINUED FROM SHEET 2)' in _texts(sheets[2])
        assert any(t == 'BOM CONTINUED ON SHEET 3' for t in _texts(sheets[1]))
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['sheet_order'][i1 - 1] == dict(sheet=i1, kind='install', k=1, steps=[1, 2, 3, 4])


@pytest.mark.parametrize("note", ["INSTALL ORDER: SHEETS 2-3.", "SEE SHEET 4", "SEE SHT 2", "BOM ON SH. 2", "sheet #3"])
def test_typed_sheet_number_fails(tmp_path, note):
    with pytest.raises(SR.SheetRefError, match='typed sheet number'):
        asm.make_assembly(dict(title="T", pn="T-X", items=_items(3), notes=[note]), str(tmp_path / 't.pdf'))


def test_typed_sheet_number_in_a_step_subtitle_fails(tmp_path):
    st = [dict(no=1, title="COVER ON", subtitle="BOM ON SHEET 2", base=[1], move=[(2, (0, 0, 40))])]
    with pytest.raises(SR.SheetRefError, match='step 1 subtitle'):
        asm.make_assembly(dict(title="T", pn="T-X", items=_items(3), asked_for=dict(build_steps='TP'), stage_sheets=[st]), str(tmp_path / 't.pdf'))


@pytest.mark.parametrize("note", ["SEE {sheet:bom}", "SEE {sheet:step:9}", "{sheets:step:1..nowhere}", "{sheet:label:1}"])
def test_unresolved_anchor_fails(tmp_path, note):
    st = [dict(no=1, title="COVER ON", base=[1], move=[(2, (0, 0, 40))])]
    with pytest.raises(SR.SheetRefError, match='does not resolve'):
        asm.make_assembly(dict(title="T", pn="T-X", items=_items(3), notes=[note], asked_for=dict(build_steps='TP'), stage_sheets=[st]), str(tmp_path / 't.pdf'))


def test_resolver_words_and_ranges():
    order = SR.sheet_order(2, [dict(id='fuses')], [[1, 2, 3, 4], [5, 6]])
    assert [o[1] for o in order] == ['main', 'bom', 'bom', 'label', 'install', 'install']
    r = SR.Resolver(SR.anchor_map(order))
    assert r("{sheet:bom}") == "SHEET 2" and r("{sheet:bom:last}") == "SHEET 3"
    assert r("{sheet:label:fuses}") == "SHEET 4" == r("{sheet:label:1}")
    assert r("{sheets:step:1..step:6}") == "SHEETS 5-6" and r("{sheets:step:1..step:4}") == "SHEET 5"
    assert r("{sheets:step:6..step:2}") == "SHEETS 5-6" and r("{sheetno:last}") == "6"
    assert r("NO SHEET HERE, SHEET METAL 2 MM THICK") and r.problems == []
    r("SEE SHEET 5")
    assert len(r.problems) == 1 and 'typed sheet number' in r.problems[0]['problem']


def test_drawn_text_check_catches_a_typed_number_from_anywhere():
    r = SR.Resolver(SR.anchor_map(SR.sheet_order(1)))
    ok = r("BOM CONTINUED ON {sheet:bom}")
    sh = dwg.Sheet()
    sh.txt(50, 50, ok)
    sh.txt(50, 80, "1.  INSTALL: SEE\n     SHEET 3")      # typed by hand into a drawn note
    dwg.frame(sh, dict(title='T', pn='T', drawn='TP', scale='1:1', revlog=[]), 1, 2)
    got = r.drawn_problems([sh])
    assert len(got) == 1 and 'SHEET 3' in got[0]['text']


def test_rev_mark_sheet_by_anchor(tmp_path, captured):
    p = tmp_path / 'T-1.REVLOG.md'
    p.write_text('| Rev | Description | By | Date |\n|---|---|---|---|\n| A | Initial | TP | 01/11/26 |\n'
                 '| B | Cover | TP | 20/11/26 |\n')
    st = [dict(no=1, title="COVER ON", base=[1], move=[(2, (0, 0, 40))])]
    spec = dict(title="T", pn="T-1", items=_items(60), revlog=str(p), asked_for=dict(build_steps='TP'), stage_sheets=[st],
                rev_marks=[dict(rev='B', item=2, sheet='step:1')])
    rep = asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    assert rep['rev_marks'] == {'B': 1} and rep['sheet_ref_problems'] == []
    # triangles are drawn after the frame: a closed line and the letter
    tri_sheets = [i + 1 for i, sh in enumerate(captured['sheets']) if any(it[0] == 'tx' and it[3] == 'B' for it in sh.items[sh.frame_span[1]:])]
    assert rep['bom_sheets'] == [2] and tri_sheets == [3]          # the install sheet comes after the BOM sheet


def test_rev_mark_typed_sheet_number_fails(tmp_path):
    p = tmp_path / 'T-1.REVLOG.md'
    p.write_text('| Rev | Description | By | Date |\n|---|---|---|---|\n| A | Initial | TP | 01/11/26 |\n'
                 '| B | Cover | TP | 20/11/26 |\n')
    st = [dict(no=1, title="COVER ON", base=[1], move=[(2, (0, 0, 40))])]
    spec = dict(title="T", pn="T-1", items=_items(3), revlog=str(p), asked_for=dict(build_steps='TP'), stage_sheets=[st], rev_marks=[dict(rev='B', item=2, sheet=2)])
    with pytest.raises(SR.SheetRefError, match='typed sheet number 2'):
        asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['ok'] is False and d['sheet_ref_problems']
