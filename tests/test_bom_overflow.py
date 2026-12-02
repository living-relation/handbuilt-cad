"""BOM overflow and the layout check (DRAWING-RULES 13a): a BOM that does not fit above the title block continues on BOM sheets
(header repeated, "BOM CONTINUED ON SHEET N", revision triangles beside their rows), and nothing may touch the title block,
tolerance block, rev log or border, or make_assembly fails."""
import json
import os
import sys

import pytest
from build123d import Box, Location

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import asm  # noqa: E402
import dwg  # noqa: E402


def _items(n):
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    cover = Box(80, 60, 20).moved(Location((0, 0, 14)))
    items = [dict(item=1, qty=1, pn="P-1", desc="BASE", shapes=[base], primary=True),
             dict(item=2, qty=1, pn="P-2", desc="COVER", shapes=[cover], primary=True)]
    for i in range(3, n + 1):      # bought parts without a model: BOM rows only (fast)
        items.append(dict(item=i, qty=2, pn=f"HW-{i:03d}", desc=f"HARDWARE ITEM {i} WITH A LONGER DESCRIPTION TO WRAP ONTO TWO LINES",
                          mat="STEEL, ZINC PLATED"))
    return items


def _revlog(tmp_path):
    p = tmp_path / 'T-1.REVLOG.md'
    p.write_text('| Rev | Description | By | Date |\n|---|---|---|---|\n| A | Initial | TP | 01/11/26 |\n'
                 '| B | Hardware added | TP | 20/11/26 |\n')
    return str(p)


@pytest.fixture
def captured(monkeypatch):
    """the Sheet objects make_assembly renders"""
    got = {}
    real = asm.render

    def keep(sheets, *a, **k):
        got['sheets'] = sheets
        return real(sheets, *a, **k)
    monkeypatch.setattr(asm, 'render', keep)
    return got


def _texts(sh):
    return [it[3] for it in sh.items if it[0] == 'tx']


def test_long_bom_continues_on_a_bom_sheet(tmp_path, captured):
    items = _items(60)
    spec = dict(title="T", pn="T-1", items=items, revlog=_revlog(tmp_path),
                rev_marks=[dict(rev='B', bom=3), dict(rev='B', bom=58)])
    rep = asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    sheets = captured['sheets']
    assert rep['layout_overlaps'] == [] and rep['ok'] is True
    assert rep['bom_sheets'] == [2] and rep['sheets'] == len(sheets) == 2
    # every row is drawn exactly once, on sheet 1 or the BOM sheet
    rows = [k for sh in sheets for k in sh.anch['bom']]
    assert sorted(rows) == list(range(1, 61))
    # sheet 1 stops KEEP_GAP above the title block and says where the BOM goes on
    tb = dwg.title_block_rect()
    assert min(r[1] for r in sheets[0].anch['bom'].values()) >= tb[3] + dwg.KEEP_GAP - 1e-6
    assert 'BOM CONTINUED ON SHEET 2' in _texts(sheets[0])
    # header row on both sheets; continuation title; sheet count in every title block
    assert _texts(sheets[0]).count('PART NUMBER') == 1 and _texts(sheets[1]).count('PART NUMBER') >= 1
    assert 'BILL OF MATERIALS (CONTINUED FROM SHEET 1)' in _texts(sheets[1])
    for i, sh in enumerate(sheets):
        assert f"{i + 1} OF 2" in _texts(sh)
    # the triangles sit beside their rows, wherever the row is, and nowhere near the title block
    assert rep['rev_marks'] == {'B': 2} and rep['rev_marks_unplaced'] == []
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['bom_sheets'] == [2] and d['layout_overlaps'] == []


def test_short_bom_stays_on_sheet_1(tmp_path, captured):
    rep = asm.make_assembly(dict(title="T", pn="T-2", items=_items(5)), str(tmp_path / 't.pdf'))
    assert rep['bom_sheets'] == [] and rep['sheets'] == 1 and rep['layout_overlaps'] == []
    assert not any(str(t).startswith('BOM CONTINUED') for t in _texts(captured['sheets'][0]))


def test_bom_sheets_come_right_after_sheet_1(tmp_path, captured):
    items = _items(60)
    st = [dict(no=1, title="COVER ON", base=[1], move=[(2, (0, 0, 40))])]
    rep = asm.make_assembly(dict(title="T", pn="T-3", items=items, stage_sheets=[st]), str(tmp_path / 't.pdf'))
    assert rep['bom_sheets'] == [2] and rep['sheets'] == 3
    assert [s['kind'] for s in rep['sheet_order']] == ['main', 'bom', 'install']
    assert 'BOM CONTINUED ON SHEET 2' in _texts(captured['sheets'][0])
    assert any(str(t).startswith('STEP 1:') for t in _texts(captured['sheets'][2]))


def test_long_step_subtitle_wraps_inside_its_cell(tmp_path, captured):
    items = _items(4)
    long = "AFTER THE DECK SCREWS, BEFORE THE LID: " + "PADS SOLDERED, CONTACTS IN FROM INSIDE, PLUGS SEATED, " * 4
    st = [dict(no=1, title="COVER ON", subtitle=long, base=[1], move=[(2, (0, 0, 40))]),
          dict(no=2, title="AGAIN", subtitle=long, base=[1], move=[(2, (0, 0, 40))])]
    rep = asm.make_assembly(dict(title="T", pn="T-6", items=items, stage_sheets=[st]), str(tmp_path / 't.pdf'))
    assert rep['layout_overlaps'] == []
    subs = [t for t in _texts(captured['sheets'][1]) if str(t).startswith('AFTER THE DECK')]
    assert len(subs) == 2 and all('\n' in s for s in subs)


def test_very_long_bom_uses_several_columns_and_sheets(tmp_path, captured):
    rep = asm.make_assembly(dict(title="T", pn="T-4", items=_items(200)), str(tmp_path / 't.pdf'))
    sheets = captured['sheets']
    assert len(rep['bom_sheets']) >= 2 and rep['layout_overlaps'] == []
    assert sorted(k for sh in sheets for k in sh.anch['bom']) == list(range(1, 201))
    assert f"BOM CONTINUED ON SHEET {rep['bom_sheets'][1]}" in _texts(sheets[rep['bom_sheets'][0] - 1])


def test_layout_check_finds_the_title_block_border_and_rev_log():
    sh = dwg.Sheet()
    tb = dwg.title_block_rect()
    sh.txt(tb[0] + 60, tb[1] + 20, 'ON THE TITLE BLOCK')
    sh.line((100, 100), (100, 3))                                 # through the border
    sh.pl([(200, 150), (240, 150), (240, 180)], 'vis')            # clean
    dwg.frame(sh, dict(title='T', pn='T', drawn='TP', revlog=[]), 1, 1)
    got = dwg.layout_problems(sh)
    assert sorted(h for p in got for h in p['hits']) == ['border', 'title block']
    rl = dwg.revlog_rect([])
    sh.txt((rl[0] + rl[2]) / 2, (rl[1] + rl[3]) / 2, 'IN THE REV LOG')
    assert 'rev log' in [h for p in dwg.layout_problems(sh) for h in p['hits']]


def test_overlap_fails_the_build(tmp_path):
    spec = dict(title="T", pn="T-5", items=_items(3), notes=[f"NOTE {i} " + "WORDS " * 20 for i in range(40)])  # notes run off the sheet
    with pytest.raises(dwg.LayoutOverlap):
        asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['ok'] is False and d['layout_overlaps']
