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
import bomcheck as BC  # noqa: E402
import dwg  # noqa: E402

EX = dict(move=[(2, (0, 0, 40))])      # every assembly drawing has an exploded view (DRAWING-RULES 25c)


def _items(n):
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    cover = Box(80, 60, 20).moved(Location((0, 0, 14)))
    items = [dict(item=1, qty=1, pn="P-1", desc="BASE", shapes=[base], primary=True),
             dict(item=2, qty=1, pn="P-2", desc="COVER", shapes=[cover], primary=True)]
    for i in range(3, n + 1):      # bought parts without a model: BOM rows only (fast)
        items.append(dict(item=i, qty=2, pn=f"HW-{i:03d}", desc=f"HARDWARE ITEM {i}, A LONGER TEXT TO WRAP TWO LINES",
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
    spec = dict(title="T", pn="T-1", items=items, exploded=EX, revlog=_revlog(tmp_path),
                rev_marks=[dict(rev='B', bom=3), dict(rev='B', bom=58)])
    rep = asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    sheets = captured['sheets']
    assert rep['layout_overlaps'] == [] and rep['ok'] is True
    assert rep['bom_sheets'] == [2] and rep['sheets'] == len(sheets) == 2
    # every row is drawn exactly once, on sheet 1 or the BOM sheet
    rows = [k for sh in sheets for k in sh.anch['bom']]
    assert sorted(rows) == list(range(1, 61))
    # sheet 1's list stands against the right border, a little space above the title block (the owner, 2026-12-26:
    # "I like a little space between the title block and the bottom of the bom"), and says where the BOM goes on
    tb = dwg.title_block_rect(); (t1,) = sheets[0].tables
    assert abs(t1[1] - tb[3] - dwg.KEEP_GAP) < 1e-6 and abs(t1[2] - tb[2]) < 1e-6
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
    rep = asm.make_assembly(dict(title="T", pn="T-2", items=_items(5), exploded=EX), str(tmp_path / 't.pdf'))
    assert rep['bom_sheets'] == [] and rep['sheets'] == 1 and rep['layout_overlaps'] == []
    assert not any(str(t).startswith('BOM CONTINUED') for t in _texts(captured['sheets'][0]))


def test_bom_sheets_come_right_after_sheet_1(tmp_path, captured):
    items = _items(60)
    st = [dict(no=1, title="COVER ON", base=[1], move=[(2, (0, 0, 40))])]
    rep = asm.make_assembly(dict(title="T", pn="T-3", items=items, asked_for=dict(build_steps='TP'), stage_sheets=[st]), str(tmp_path / 't.pdf'))
    assert rep['bom_sheets'] == [2] and rep['sheets'] == 3
    assert [s['kind'] for s in rep['sheet_order']] == ['main', 'bom', 'install']
    assert 'BOM CONTINUED ON SHEET 2' in _texts(captured['sheets'][0])
    assert any(str(t).startswith('STEP 1:') for t in _texts(captured['sheets'][2]))


def test_long_step_subtitle_wraps_inside_its_cell(tmp_path, captured):
    items = _items(4)
    long = "AFTER THE DECK SCREWS, BEFORE THE LID: " + "PADS SOLDERED, CONTACTS IN FROM INSIDE, PLUGS SEATED, " * 4
    st = [dict(no=1, title="COVER ON", subtitle=long, base=[1], move=[(2, (0, 0, 40))]),
          dict(no=2, title="AGAIN", subtitle=long, base=[1], move=[(2, (0, 0, 40))])]
    rep = asm.make_assembly(dict(title="T", pn="T-6", items=items, asked_for=dict(build_steps='TP'), stage_sheets=[st]), str(tmp_path / 't.pdf'))
    assert rep['layout_overlaps'] == []
    subs = [t for t in _texts(captured['sheets'][1]) if str(t).startswith('AFTER THE DECK')]
    assert len(subs) == 2 and all('\n' in s for s in subs)


def test_very_long_bom_uses_several_columns_and_sheets(tmp_path, captured):
    rep = asm.make_assembly(dict(title="T", pn="T-4", items=_items(200), exploded=EX), str(tmp_path / 't.pdf'))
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
    dwg.frame(sh, dict(title='T', pn='T', drawn='TP', scale='1:1', revlog=[]), 1, 1)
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


def _view_cx(sh):
    return {k: v.cx for k, v in sh.anch['view'].items()}


def test_ortho_sheet_bom_puts_the_size_views_beside_the_list(tmp_path, captured):
    """ortho_sheet 'bom' (DRAWING-RULES 13c): sheet 1 keeps only the trimetric; the front / top / right views with their
    overall sizes go on the first BOM sheet, right of its one BOM column, larger than they were on sheet 1."""
    main = asm.make_assembly(dict(title="T", pn="T-7", items=_items(60), exploded=EX), str(tmp_path / 'm.pdf'))
    rep = asm.make_assembly(dict(title="T", pn="T-7", items=_items(60), exploded=EX, ortho_sheet='bom'), str(tmp_path / 't.pdf'))
    sheets = captured['sheets']
    assert rep['layout_overlaps'] == [] and rep['ok'] is True
    assert main['ortho_sheet'] == 1 and rep['ortho_sheet'] == 2 == rep['bom_sheets'][0]
    # sheet 1: no size views, no size caption; its SCALE box is the trimetric's real scale (DRAWING-RULES 44a)
    assert set(sheets[0].anch['view']) == {'iso'}
    assert not any(str(t).startswith('FRONT / TOP / RIGHT') for t in _texts(sheets[0]))
    assert 'AS SHOWN' not in _texts(sheets[0]) and dwg.scale_str(sheets[0].anch['view']['iso'].scale) in _texts(sheets[0])
    # BOM sheet: one BOM column on the left, the three views right of it with the overall sizes, caption, scale
    bom2 = sheets[1].anch['bom']
    assert bom2 and max(r[2] for r in bom2.values()) < min(v.bbox()[0] for v in (sheets[1].anch['view'][k] for k in ('front', 'top', 'right')))
    assert set(sheets[1].anch['view']) == {'front', 'top', 'right'}
    # standard views carry no caption; the title block of that sheet gives their scale (DRAWING-RULES 44)
    assert not any('VIEWS' in str(t) or str(t).startswith('SCALE 1:') for t in _texts(sheets[1]))
    assert rep['ortho_scale'] in _texts(sheets[1])
    assert sum(1 for t in _texts(sheets[1]) if str(t).startswith('(')) >= 3      # (X), (Z), (Y) overall sizes
    # as large as fit: a bigger scale than the sheet 1 views had
    scale = lambda s: (float(s.split(':')[0]) / float(s.split(':')[1]))   # noqa: E731
    assert scale(rep['ortho_scale']) > scale(main['ortho_scale'])
    # every BOM row still drawn once; later rows carry on past the views' sheet
    assert sorted(k for sh in sheets for k in sh.anch['bom']) == list(range(1, 61))
    assert json.load(open(tmp_path / 't.checks.json'))['ortho_sheet'] == 2


def test_ortho_sheet_bom_with_a_short_bom_stays_on_sheet_1(tmp_path, captured):
    rep = asm.make_assembly(dict(title="T", pn="T-8", items=_items(5), exploded=EX, ortho_sheet='bom'), str(tmp_path / 't.pdf'))
    assert rep['sheets'] == 1 and rep['ortho_sheet'] == 1 and rep['layout_overlaps'] == []
    assert rep['ortho_warnings'] and 'stay on sheet 1' in rep['ortho_warnings'][0]


def test_ortho_sheet_bad_value_fails_early(tmp_path):
    with pytest.raises(ValueError, match='ortho_sheet'):
        asm.make_assembly(dict(title="T", pn="T-9", items=_items(3), ortho_sheet='side'), str(tmp_path / 't.pdf'))


def _heads(sh):
    return sorted(it[2] for it in sh.items if it[0] == 'tx' and it[3] == 'ITEM')


@pytest.mark.parametrize('n, pages', [(5, []), (34, [2]), (90, [2, 3])])
def test_the_parts_list_reads_up_on_every_sheet(tmp_path, captured, n, pages):
    """DRAWING-RULES 102a (the owner, 2026-12-26: "Bom is always bottom to top"): headings at the bottom, the lowest item
    just above them, the next sheet (and its next column) starts at the bottom with the next item."""
    rep = asm.make_assembly(dict(title="T", pn="T-8", items=_items(n), exploded=EX), str(tmp_path / 't.pdf'))
    sheets = captured['sheets']; s1 = sheets[0]
    assert rep['layout_overlaps'] == [] and rep['ok'] is True and rep['bom_sheets'] == pages and rep['bom_order_problems'] == []
    seen = []
    for sh in sheets:
        cols = {}
        for i, r in sh.anch['bom'].items():
            cols.setdefault(r[0], []).append((r[1], i))
        for x0 in sorted(cols):
            up = [i for _, i in sorted(cols[x0])]
            assert up == sorted(up)                                              # bottom to top: the numbers go up
            seen += up
        assert len(_heads(sh)) == len(cols) and max(_heads(sh)) < min(r[3] for r in sh.anch['bom'].values())
    assert seen == list(range(1, n + 1))                                         # one list, no jump between columns or sheets
    rows = s1.anch['bom']
    assert min(r[1] for r in rows.values()) < dwg.title_block_rect()[3] + 20      # on the title block
    assert max(r[3] for r in rows.values()) <= dwg.revlog_rect(None)[1] - asm.BOM_REV_ROOM      # still clear of the rev log
    strip = dwg.cont_block_rect()
    for sh in sheets[1:]:                                                        # snapped into the corner of the right border and the title strip
        t = max(sh.tables, key=lambda q: q[2])
        assert abs(t[2] - (dwg.PW - dwg.FRAME_M)) < 1e-6 and all(abs(q[1] - strip[3] - dwg.KEEP_GAP) < 1e-6 for q in sh.tables)
    notes = [it for it in s1.items if it[0] == 'tx' and str(it[3]).startswith('BOM CONTINUED ON')]
    assert len(notes) == bool(pages) and all(t[2] > max(r[3] for r in rows.values()) for t in notes)      # above the top row


def test_a_parts_list_that_reads_down_is_stopped(tmp_path):
    """items given highest first would print the highest number at the bottom."""
    with pytest.raises(BC.BomError, match='102a'):
        asm.make_assembly(dict(title="T", pn="T-8", items=_items(6)[::-1], exploded=EX), str(tmp_path / 't.pdf'))
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['bom_order_problems'] and d['bom_order_problems'][0]['sheet'] == 1


def test_headings_on_top_or_a_sheet_that_reads_down_are_found():
    """the check reads the drawn sheets, so a changed table is caught too."""
    rows, rh = asm.bom_rows(_items(6))

    def sheet(rs, x1=dwg.PW - dwg.FRAME_M):
        sh = dwg.Sheet(); asm.bom_draw(sh, rs, rh, x1, 50.0); return sh
    good = [sheet(rows[:3]), sheet(rows[3:])]
    assert BC.order_problems(good) == []
    assert [b['sheet'] for b in BC.order_problems([sheet(rows[:3]), sheet(rows[3:][::-1])])] == [2, 2]      # sheet 2 reads down
    assert BC.order_problems([sheet(rows[3:]), sheet(rows[:3])])[0]['sheet'] == 2                           # sheets swapped
    top = sheet(rows)
    top.items = [(it[0], it[1], 200.0, *it[3:]) if it[0] == 'tx' and it[3] == 'ITEM' else it for it in top.items]
    assert 'headings' in BC.order_problems([top])[0]['problem']


def test_a_parts_list_that_is_not_snapped_is_found():
    """the owner, 2026-12-26: "Anywhere it fits as long as it's snapped to the border or title block at one corner"."""
    rows, rh = asm.bom_rows(_items(6)); W = sum(asm.BOM_COLS); strip = dwg.cont_block_rect()

    def bad(x1, y):
        sh = dwg.Sheet(); sh.keepout = dwg.keepouts(2); asm.bom_draw(sh, rows, rh, x1, y)
        return [b['problem'] for b in BC.order_problems([sh])]
    right = dwg.PW - dwg.FRAME_M
    assert bad(right, strip[3]) == [] == bad(dwg.FRAME_M + W, 60.0) == bad(300.0, strip[3])      # border and strip, left border, strip
    assert 'snapped' in bad(right - 3, strip[3] + 3)[0] and 'snapped' in bad(300.0, 60.0)[0]     # a gap all round


def test_size_views_sheet_has_its_list_against_the_left_border(tmp_path, captured):
    rep = asm.make_assembly(dict(title="T", pn="T-7", items=_items(60), exploded=EX, ortho_sheet='bom'), str(tmp_path / 't.pdf'))
    (t,) = captured['sheets'][1].tables
    assert abs(t[0] - dwg.FRAME_M) < 1e-6 and abs(t[1] - dwg.cont_block_rect()[3] - dwg.KEEP_GAP) < 1e-6
    assert rep['layout_overlaps'] == [] and rep['bom_order_problems'] == []


def test_a_typed_place_for_the_parts_list_wins(tmp_path, captured):
    """the owner, 2026-12-26: "the engineer can always drag the bom anywhere they want including in the middle of a sheet":
    spec bom_place gives the lower right corner of sheet 1's list; the automatic place is used only without it."""
    W = sum(asm.BOM_COLS)
    rep = asm.make_assembly(dict(title="T", pn="T-8", items=_items(4), exploded=EX, bom_place=(300, 120)), str(tmp_path / 't.pdf'))
    (t,) = captured['sheets'][0].tables
    assert abs(t[2] - 300) < 1e-6 and abs(t[1] - 120) < 1e-6 and abs(t[0] - (300 - W)) < 1e-6
    assert rep['bom_order_problems'] == []                                      # not snapped, and that is allowed here
    for bad in ((300,), 'left', (50, 120), (300, 5000)):
        with pytest.raises(ValueError, match='bom_place'):
            asm.make_assembly(dict(title="T", pn="T-9", items=_items(4), exploded=EX, bom_place=bad), str(tmp_path / 'u.pdf'))
