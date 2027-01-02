"""Part drawings after the owner's 2026-12-17 drawing reviews (DRAWING-RULES 44-46, 51, 52, 56, 61, 65, 67, 68, 71, 73): several sheets in
one PDF, no labels on standard views, one trimetric, no empty NOTES block, sections in projection with their parent view, named
ordinates, hole tables, angle dims, detail 'at' placement, captions under ordinates, the detail dim side fix, and the redline copy."""
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402
import part  # noqa: E402
from build123d import Box, Cylinder, Location, export_step  # noqa: E402


def _plate(tmp_path):
    """60 x 30 x 10 plate with four 4 mm through holes (centred on the origin, base on Z=0 after the engine moves it)."""
    p = Box(60, 30, 10)
    for x, y in ((-20, -8), (-20, 8), (20, -8), (20, 8)):
        p = p - Cylinder(2, 10).moved(Location((x, y, 0)))
    f = str(tmp_path / 'plate.step')
    export_step(p, f)
    return f


def _spec(f, **kw):
    d = dict(file=f, pn='T-200', title='PLATE', material='6061-T6', process='machined', process_confirmed=True, units='mm',
             )
    d.update(kw)
    return d


@pytest.fixture
def capture(monkeypatch):
    """the engine's sheets, as rendered (PDF still written)."""
    got = []
    real = part.render

    def render(sheets, *a, **k):
        got.extend(sheets)
        return real(sheets, *a, **k)
    monkeypatch.setattr(part, 'render', render)
    return got


def _texts(sh):
    return [str(it[3]) for it in sh.items if it[0] == 'tx']


def test_standard_views_have_no_label_and_no_empty_notes(tmp_path, capture):
    """Rules 44 and 56: no FRONT / TOP / RIGHT / TRIMETRIC captions; no NOTES block when there are no notes."""
    part.make_part(_spec(_plate(tmp_path)), str(tmp_path / 'a.pdf'))
    t = _texts(capture[0])
    assert not any(x.startswith(('TRIMETRIC', 'FRONT', 'TOP', 'RIGHT')) for x in t)
    assert 'NOTES:' not in t


def test_trimetric_scale_printed_only_when_it_differs(tmp_path, capture):
    part.make_part(_spec(_plate(tmp_path), scale=1, iso_scale=0.5), str(tmp_path / 'a.pdf'))
    assert 'SCALE 1:2' in _texts(capture[0])
    capture.clear()
    part.make_part(_spec(_plate(tmp_path), scale=1, iso_scale=1), str(tmp_path / 'b.pdf'))
    assert not any(x.startswith('SCALE ') for x in _texts(capture[0]))


def test_extra_sheets_one_pdf_one_trimetric(tmp_path, capture):
    """Rule 45: sheet 1 is the display sheet; detail sheets follow in the same PDF, numbered, with no repeated trimetric,
    no notes block and none of sheet 1's dimensions unless asked."""
    f = _plate(tmp_path)
    sp = _spec(f, notes=['ANODIZE CLEAR.'], extra_sheets=[dict(views=['front', 'top', 'right'], hide_views=['right', 'top'],
                                                         view_at={'front': (150, 150)}, scale=2)])
    out = str(tmp_path / 'm.pdf')
    part.make_part(sp, out, None, str(tmp_path / 'pv'))
    assert len(capture) == 2
    t1, t2 = _texts(capture[0]), _texts(capture[1])
    assert '1 OF 2' in t1 and '2 OF 2' in t2
    a, b = capture[1].frame_span   # the continuation strip's own pointer to sheet 1 is title block, not a notes block
    t2_body = [str(it[3]) for i, it in enumerate(capture[1].items) if it[0] == 'tx' and not a <= i < b]
    assert 'NOTES:' in t1 and 'NOTES:' not in t2 and not any('SEE SHEET' in x for x in t2_body)
    assert 'iso' in capture[0].anch['view'] and 'iso' not in capture[1].anch['view']
    assert set(capture[1].anch['view']) == {'front'}
    assert os.path.exists(str(tmp_path / 'pv_sh2.png'))
    ck = json.load(open(str(tmp_path / 'm.checks.json')))
    assert ck['sheets'] == 2 and ck['ok'] is True
    assert ck['repeated_views'] == {'front': [1, 2]}


def test_section_cut_line_is_on_its_parent_view(tmp_path, capture):
    """Rule 46: a right-slot section lines up with the front view, so its cutting line is drawn across the front view."""
    sp = _spec(_plate(tmp_path), section=dict(slot='right', origin=(20, 0, 5), label='A-A'))
    part.make_part(sp, str(tmp_path / 's.pdf'))
    sh = capture[0]
    fv = sh.anch['view']['front']
    cut = [it[1] for it in sh.items if it[0] == 'pl' and it[2] == 'cut']
    assert len(cut) == 1
    (xa, ya), (xb, yb) = cut[0]
    x0, y0, x1, y1 = fv.bbox()
    assert xa == pytest.approx(xb) and x0 < xa < x1        # vertical line inside the front view's width
    assert min(ya, yb) < y0 and max(ya, yb) > y1          # runs across the front view
    sv = sh.anch['view']['right']
    assert abs(sv.cy - fv.cy) < 1e-6                       # section lines up with its parent
    assert 'A-A' in _texts(sh)


def test_named_ordinates_hole_table_angle_and_section_caption_above(tmp_path, capture):
    """Rules 51, 52, 65, 67: values alone on ordinate lines, positive values from the bottom-left 0, a hole table with size lines and
    datums, and the section's letters right above it."""
    f = _plate(tmp_path)
    holes = [((-20, -8, 10), 'HOLE'), ((20, -8, 10), 'HOLE')]
    sp = _spec(f, overall=False, section=dict(slot='right', origin=(20, 0, 5), label='A-A'), dims=[
        ('ord', 'front', 'u', 'below', (-30, 0, 0), [((-20, 0, 10), 'HOLE'), ((30, 0, 0), 'END')], {'origin_name': 'END FACE'}),
        ('ord', 'right', 'u', 'below', (0, -15, 0), [((0, 15, 0), 'WALL')], {'origin_name': 'EDGE'}),
        ('htable', 'top', (-30, -15, 10), [('A1', holes[0][0]), ('A2', holes[1][0])],
         {'at': (40, 250), 'sizes': ['A1 - A2: ⌀4.0 THRU'], 'datums': ['0,0 = LEFT EDGE, BOTTOM EDGE']}),
        ('ang', 'front', (-30, 0, 0), (30, 0, 0), (-30, 0, 10), {'r': 10, 'text': '90°'}),
    ])
    part.make_part(sp, str(tmp_path / 'o.pdf'))
    sh = capture[0]
    t = _texts(sh)
    assert '10' in t and '60' in t and not any(w in x.split() for x in t for w in ('END', 'WALL')) and 'HOLE' not in t      # the values alone (rule 51)
    assert not any(x.startswith('-') and x[1:2].isdigit() for x in t)
    for want in ('HOLE TABLE', 'TAG', 'X LOC', 'Y LOC', 'SIZE', 'A1', 'A2', '⌀4.0 THRU', '0,0 = LEFT EDGE, BOTTOM EDGE', '90°'):
        assert want in t
    assert 'A1 - A2: ⌀4.0 THRU' not in t                  # the size line went into the SIZE column (rule 52)
    assert t.count('⌀4.0 THRU') == 2
    cap = [it for it in sh.items if it[0] == 'tx' and it[3] == 'A-A'][0]
    ordtxt = [it for it in sh.items if it[0] == 'tx' and str(it[3]) in ('0', '30') and it[2] < 200 and abs(it[1] - cap[1]) < 60]
    assert ordtxt
    low = min(dwg._text_box(it)[1] for it in ordtxt)
    assert low < sh.anch['view']['right'].bbox()[1] and dwg._text_box(cap)[1] >= sh.anch['view']['right'].bbox()[3]      # values below the section, letters above


def test_detail_at_and_low_dim_goes_below(tmp_path, capture):
    """Rules 68 and 73: a detail with 'at' is placed there; an 'h' detail dim with a negative offset goes below the points,
    and the letter with the scale goes above."""
    f = _plate(tmp_path)
    dt = dict(parent='front', center=(-20, 0, 10), radius=6, scale=4, label='C', at=(200, 120),
              dims=[('lin', (-22, 0, 10), (-18, 0, 10), 'h', -6, '4.0')])
    part.make_part(_spec(f, details=[dt]), str(tmp_path / 'd.pdf'))
    sh = capture[0]
    four = [it for it in sh.items if it[0] == 'tx' and it[3] == '4.0']
    assert four and four[-1][2] < 120 - 3                    # below the points (they sit at the detail centre height)
    cap = [it for it in sh.items if it[0] == 'tx' and str(it[3]).startswith('C (4:1)')][0]
    assert dwg._text_box(cap)[1] >= 120 + 6 * 4 - 1e-6        # above the detail's circle
    assert any(it[0] == 'tx' and it[3] == 'C' for it in sh.items)


def test_redline_compare_is_the_agent_check(tmp_path):
    """Rule 61: the full old / new overlay is the agent's own check (compare), never sent to the owner."""
    import pymupdf
    import redline
    old, new = str(tmp_path / 'old.pdf'), str(tmp_path / 'new.pdf')
    for path, txt in ((old, 'HOLE 4.0 THRU'), (new, 'SLOT 9.5 WIDE')):
        d = pymupdf.open()
        pg = d.new_page(width=1224, height=792)
        pg.insert_text((300, 300), txt, fontsize=14)
        pg.draw_rect(pymupdf.Rect(100, 100, 200, 200))
        d.save(path)
    rows = redline.compare(old, new, str(tmp_path / 'red.pdf'), notes=['hole grew'])
    assert rows and any('HOLE' in r and 'SLOT' in r for r in rows)
    out = pymupdf.open(str(tmp_path / 'red.pdf'))
    assert out.page_count == 2 and 'REDLINE - CHANGE LIST' in out[1].get_text()


def test_redline_proposal_marks_only_the_named_items(tmp_path):
    """Rule 61 (the owner, 2026-12-19): a redline is for a PROPOSED change: the old drawing with light marks on only the items
    that would change, no change-list sheet, no clouds; never the title block."""
    import pymupdf
    import redline
    f = _plate(tmp_path)
    old = str(tmp_path / 'old.pdf')
    part.make_part(_spec(f, notes=['ANODIZE CLEAR.']), old)
    out = str(tmp_path / 'prop.pdf')
    rows = redline.propose(old, out, items=['ANODIZE CLEAR=>ANODIZE BLACK'], at=[(1, 100, 150, 'MOVE HOLE 1.0 RIGHT')])
    assert len(rows) == 2 and 'ANODIZE CLEAR -> ANODIZE BLACK' in rows[0]
    d = pymupdf.open(out)
    assert d.page_count == pymupdf.open(old).page_count     # no extra change-list sheet
    txt = d[0].get_text()
    assert 'PROPOSED CHANGE, NOT MADE YET' in txt and 'ANODIZE BLACK' in txt and 'MOVE HOLE 1.0 RIGHT' in txt
    with pytest.raises(ValueError):                         # the title block is never marked
        redline.propose(old, str(tmp_path / 'tb.pdf'), items=['PLATE'])
    with pytest.raises(ValueError):                         # an item that is not on the drawing stops the run
        redline.propose(old, str(tmp_path / 'x.pdf'), items=['NOT ON THIS DRAWING'])
    with pytest.raises(ValueError, match='times'):          # whole words, and more than one hit is refused
        redline.propose(old, str(tmp_path / 'y.pdf'), items=['10'])
    assert not redline.find_text(pymupdf.open(old)[0], 'EBURR')


def test_hole_table_size_column_from_row_and_size_of(tmp_path, capture):
    """Rule 52 (the owner, 2026-12-19: hole tables need more than location): TAG | X LOC | Y LOC | SIZE; SIZE from the row's 4th
    item, else size_of by tag or letter; a row with no size is listed in checks.json; a long title is shrunk to the table."""
    f = _plate(tmp_path)
    rows = [('A1', (-20, -8, 10), None, '⌀4.0 THRU'), ('A2', (20, -8, 10)), ('B1', (20, 8, 10)), ('C1', (-20, 8, 10))]
    title = 'HOLE TABLE, ORIGIN AT THE LOWER LEFT CORNER OF THE PLATE'
    sp = _spec(f, dims=[('htable', 'top', (-30, -15, 10), rows,
                         {'at': (190, 266), 'size_of': {'A': '⌀4.0 THRU', 'B1': 'M4x0.7 - 6H THRU'}, 'title': title})])
    out = str(tmp_path / 'h.pdf')
    part.make_part(sp, out)
    sh = capture[0]
    t = _texts(sh)
    assert 'SIZE' in t and t.count('⌀4.0 THRU') == 2 and 'M4x0.7 - 6H THRU' in t
    ck = json.load(open(str(tmp_path / 'h.checks.json')))
    assert ck['htable_problems'] == [{'tag': 'C1', 'problem': 'no size callout', 'sheet': 1}]
    tit = [it for it in sh.items if it[0] == 'tx' and it[3] == title][0]
    assert tit[4] < 2.6                                      # shrunk below the normal title height to fit the table


def test_part_layout_checked_on_every_sheet(tmp_path):
    """Rule 13a: every sheet of every drawing; a note run off the frame fails the build and is in checks.json."""
    f = _plate(tmp_path)
    sp = _spec(f, extra_sheets=[dict(views=['front', 'top', 'right'], hide_views=['right', 'top'], dims=[('text', 380, 150, 'THIS NOTE RUNS OFF THE FRAME ' * 3)])])
    with pytest.raises(dwg.LayoutOverlap):
        part.make_part(sp, str(tmp_path / 'l.pdf'))
    ck = json.load(open(str(tmp_path / 'l.checks.json')))
    assert ck['ok'] is False and any(p['sheet'] == 2 and 'border' in p['hits'] for p in ck['layout_overlaps'])
    part.make_part(_spec(f), str(tmp_path / 'ok.pdf'))
    assert json.load(open(str(tmp_path / 'ok.checks.json')))['layout_overlaps'] == []


def test_detail_scale_change_is_reported(tmp_path, capture, capsys):
    """Rule 68: a detail grown to min_pg_r and printed at a smaller scale than asked is warned and listed."""
    f = _plate(tmp_path)
    dt = dict(parent='front', center=(-20, 0, 10), radius=0.5, scale=4, label='C', at=(200, 120), min_pg_r=40)
    part.make_part(_spec(f, details=[dt]), str(tmp_path / 'd.pdf'))
    ck = json.load(open(str(tmp_path / 'd.checks.json')))
    assert ck['detail_scale_changed'] and ck['detail_scale_changed'][0]['asked'] == '4:1'
    assert ck['detail_scale_changed'][0]['printed'] != '4:1'
    assert 'detail C: asked 4:1' in capsys.readouterr().out
