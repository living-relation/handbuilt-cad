"""What a weldment sheet prints (DRAWING-RULES 90, 93, 94): the cut list, the weld symbol key and an intermittent weld."""
import os
import sys

import fitz

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'drawing'), os.path.join(HERE, '..', 'examples', 'sheetmetal')]
import sheetmetal as SM  # noqa: E402


def test_cut_list_key_and_intermittent_weld(tmp_path):
    import make_sample
    s = make_sample.wm201_spec(str(tmp_path))
    s['welds'][2] = dict(s['welds'][2], length='4 x .75 (1.5)', field=True)
    SM.make_weldment(s, str(tmp_path / 'w.pdf'))
    text = ' '.join(' '.join(p.get_text() for p in fitz.open(str(tmp_path / 'w.pdf'))).split())
    for want in ('SEE CUT LIST', 'CUT LIST', 'MATERIAL / STOCK', 'LENGTH = LONG POINT TO LONG POINT',      # 93
                 'WELD SYMBOL KEY', 'ARROW SIDE', 'OTHER SIDE', 'INTERMITTENT: n x l (e), e = GAP',       # 94
                 '4 x .75 (1.5)'):                                                                       # 90
        assert want in text, want
    assert 'MAG' not in text and 'TIG' not in text                                                       # 94: the key names no process


def _cut_list(tmp_path, **more):
    """the weldment sample's sheet as drawn: (its cut list rows by item, y of the ITEM heading, y of the CUT LIST title, box, report)."""
    import json
    import make_sample
    import dwg
    s = dict(make_sample.wm201_spec(str(tmp_path)), **more)
    got = []
    real = dwg.render
    dwg_render = lambda sheets, *a, **k: (got.append(sheets[0]), real(sheets, *a, **k))[1]      # noqa: E731
    SM.render, keep = dwg_render, SM.render
    try:
        SM.make_weldment(s, str(tmp_path / 'w.pdf'))
    finally:
        SM.render = keep
    sh = got[0]
    rows = sh.anch['cut']
    x0, _, x1, _ = next(iter(rows.values()))
    box = next(t for t in sh.tables if abs(t[0] - x0) < .01 and abs(t[2] - x1) < .01)
    y_of = lambda word: next(t[2] for t in sh.items if t[0] == 'tx' and t[3] == word and x0 <= t[1] <= x1)      # noqa: E731
    return sh, rows, y_of('ITEM'), y_of('CUT LIST'), box, json.load(open(tmp_path / 'w.checks.json'))


def test_cut_list_reads_from_the_bottom_up(tmp_path):
    """DRAWING-RULES 93 (the owner, 2026-12-26, picked "Bottom to top, can be flipped"): headings at the bottom, item 1 just
    above them, like the parts list."""
    import bomcheck
    sh, rows, head, title, box, rep = _cut_list(tmp_path)
    ys = [rows[k][1] for k in sorted(rows, key=int)]
    assert abs(title - box[3]) < 4.6                             # the title row is the top row of the box, where it was
    assert len(ys) > 1 and ys == sorted(ys)                      # item 1 lowest, numbers go up
    assert head < ys[0] and title > ys[-1]                       # headings under item 1; the CUT LIST title stays on top of the box
    assert abs(ys[0] - head) < 4.6                               # item 1 sits right on the heading row
    assert rep['cut_list_reads'] == 'up' and rep['cut_list_order_problems'] == [] and rep['layout_overlaps'] == []
    assert bomcheck.cut_order_problems(sh, 'down')               # the check reads the sheet: this one does not read down
    sh.anch['cut']['1'], sh.anch['cut']['2'] = sh.anch['cut']['2'], sh.anch['cut']['1']
    assert any('comes after' in p['problem'] for p in bomcheck.cut_order_problems(sh, 'up'))      # a list out of order must fail


def test_one_drawing_can_turn_its_cut_list_around(tmp_path):
    """spec cut_list_reads 'down': headings on top, reading down, in the same box; anything else is refused."""
    import pytest
    (tmp_path / 'up').mkdir(); (tmp_path / 'down').mkdir()
    _, _, _, _, box_up, _ = _cut_list(tmp_path / 'up')
    sh, rows, head, title, box, rep = _cut_list(tmp_path / 'down', cut_list_reads='down')
    ys = [rows[k][1] for k in sorted(rows, key=int)]
    assert ys == sorted(ys, reverse=True) and title > head > ys[0]
    assert rep['cut_list_reads'] == 'down' and rep['cut_list_order_problems'] == []
    assert box == box_up                                         # the table does not move or change size
    assert abs(title - box[3]) < 4.6                             # and its title is on top either way
    with pytest.raises(ValueError, match='cut_list_reads'):
        _cut_list(tmp_path, cut_list_reads='sideways')


def test_the_tables_stand_in_the_parts_lists_place(tmp_path):
    """DRAWING-RULES 93a (the owner, 2027-01-01, U13: "U13a or where it fits"): the cut list against the right border a small gap above the
    title block, like the parts list; the weld table the same gap above it, or left of it when the picture needs the room."""
    import dwg
    right = dwg.PW - dwg.FRAME_M; title_top = dwg.title_block_rect()[3]
    sh, *_, box, rep = _cut_list(tmp_path, weld_table=True)
    assert abs(box[2] - right) < .01 and abs(box[1] - title_top - dwg.KEEP_GAP) < .01
    weld = next(t for t in sh.tables if t is not box and abs(t[2] - right) < .01 and t[1] > box[3] and abs(t[2] - t[0] - sum(SM.WELD_COLS)) < .01)
    assert abs(weld[1] - box[3] - dwg.KEEP_GAP - SM.TABLE_LINE) < .01
    assert rep['layout_overlaps'] == [] and rep['drafting_warnings'] == []
    many = SM.weldment_tables(14, 8)      # a long cut list: the weld table moves beside it, same bottom edge
    assert abs(many['weld'][0] + sum(SM.WELD_COLS) + dwg.KEEP_GAP - many['cut'][0]) < .01
    assert many['cut'][1] - 16 * 4.6 == many['weld'][1] - 10 * 4.6 and many['top'] < 155 and many['notes_w'] > 90
