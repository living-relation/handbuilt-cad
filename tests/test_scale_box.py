"""The SCALE box prints the scale its sheet is drawn at, never words (the owner 2026-12-25, DRAWING-RULES 44a): "It must show
the scale used by that sheet. Any views that differ from the sheet scale setting must have the view scale on the view label"."""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Align, Box, Pos  # noqa: E402
import asm  # noqa: E402
import dwg  # noqa: E402

MIN = (Align.MIN, Align.MIN, Align.MIN)
RATIO = re.compile(r'^\d+(\.\d+)?:\d+(\.\d+)?$')
UP = (0, 0, 30)


def _items(n=4):
    tray = Box(80, 60, 4, align=MIN); board = Pos(10, 10, 4) * Box(60, 40, 2, align=MIN)
    conn = Pos(20, 20, 6) * Box(12, 10, 8, align=MIN); lid = Pos(0, 0, 14) * Box(80, 60, 3, align=MIN)
    it = [dict(item=i, qty=1, pn=f'P-{i}', desc=d, shapes=[s]) for i, d, s in
          ((1, 'TRAY', tray), (2, 'BOARD', board), (3, 'CONNECTOR', conn), (4, 'LID', lid))]
    return it + [dict(item=i, qty=2, pn=f'HW-{i:03d}', desc=f'HARDWARE ITEM {i}, A LONGER TEXT TO WRAP TWO LINES', mat='STEEL') for i in range(5, n + 1)]


STEPS = [dict(no=1, title='SET THE BOARD', base=[1], move=[(2, UP)]), dict(no=2, title='FIT THE CONNECTOR', base=[1, 2], move=[(3, UP)]),
         dict(no=3, title='CLOSE THE LID', base=[1, 2, 3], move=[(4, UP)])]


def _sheets(tmp_path, monkeypatch, **spec):
    got = []; real = asm.render
    monkeypatch.setattr(asm, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    rep = asm.make_assembly(dict(dict(title='BOX', pn='T-30', items=_items(), units='mm', exploded=dict(move=[(4, UP)])), **spec), str(tmp_path / 'a.pdf'))
    return rep, got


def _scale_box(sh):
    return next(c[2] for c in sh.cells if c[0] == 'SCALE')


def _texts(sh):
    return [str(it[3]) for it in sh.items if it[0] == 'tx']


@pytest.mark.parametrize('bad', ['AS SHOWN', 'as shown', 'AS NOTED', 'NONE', 'NTS', 'NOT TO SCALE', '-', '', None, 'SEE VIEWS', '1 : 2 APPROX'])
def test_words_in_the_scale_box_stop_the_drawing(bad):
    for sheet_no in (1, 2):
        with pytest.raises(ValueError, match='SCALE'):
            dwg.frame(dwg.Sheet(), dict(title='T', pn='P', drawn='DG', scale=bad), sheet_no, 2)


@pytest.mark.parametrize('good', ['1:1', '1:2', '2:1', '1:2.5', '1.5:1', '1:12.5'] + [dwg.scale_str(s) for s in dwg.STD_SCALES])
def test_a_real_scale_prints(good):
    sh = dwg.Sheet(); dwg.frame(sh, dict(title='T', pn='P', drawn='DG', scale=good), 2, 2)
    assert _scale_box(sh) == good


def test_step_sheets_use_one_standard_scale_and_say_it(tmp_path, monkeypatch):
    rep, sheets = _sheets(tmp_path, monkeypatch, asked_for=dict(build_steps='TP'), stage_sheets=[STEPS])
    step = sheets[-1]; box = _scale_box(step); tx = _texts(step)
    assert RATIO.match(box) and box in [dwg.scale_str(s) for s in dwg.STD_SCALES]
    assert not any('NOT TO SCALE' in t or 'AS SHOWN' in t for sh in sheets for t in _texts(sh))
    assert not any(t.startswith('SCALE ') or '\nSCALE ' in t for t in tx)          # every step is at the sheet scale: no label needed
    assert all(RATIO.match(_scale_box(sh)) for sh in sheets) and rep['ok']


def test_a_step_at_its_own_scale_prints_it_under_its_view(tmp_path, monkeypatch):
    rep, sheets = _sheets(tmp_path, monkeypatch, asked_for=dict(build_steps='TP'), stage_sheets=[[STEPS[0], dict(STEPS[1], scale=0.25), STEPS[2]]])
    tx = _texts(sheets[-1]); box = _scale_box(sheets[-1])
    assert box != '1:4' and [t for t in tx if 'SCALE ' in t] == ['SCALE 1:4']


def test_a_scale_label_stands_right_under_its_view(tmp_path, monkeypatch):
    """rule 44a (the owner picked it 2027-01-01): centered, a few mm under the lowest line, with no balloon between or on it."""
    drawn = []; real = dwg.View.draw
    monkeypatch.setattr(dwg.View, 'draw', lambda v, sh, *a, **k: (drawn.append((sh, v)), real(v, sh, *a, **k))[1])
    rep, sheets = _sheets(tmp_path, monkeypatch, scale='1:2', iso_scale='1:5', exploded=dict(move=[(4, UP)], scale='1:4', label='TAKEN APART'), asked_for=dict(build_steps='TP'), stage_sheets=[[STEPS[0], dict(STEPS[1], scale=0.25), STEPS[2]]])
    seen = 0
    for sh in sheets:
        boxes = [v.bbox() for s, v in drawn if s is sh]; balls = [b for at in sh.anch['balloon'].values() for b in at]
        for it, label in [(it, str(it[3])) for it in sh.items if it[0] == 'tx' and (str(it[3]).startswith('SCALE ') or it[3] == 'TAKEN APART')]:
            x, y, h = it[1], it[2], it[4]; seen += 1
            over = min(b[1] - y for b in boxes if abs((b[0] + b[2]) / 2 - x) < .01 and b[1] > y)
            assert asm.UNDER - .01 <= over <= asm.UNDER + 3.2 * 1.6 + .01, (label, over)
            assert not any(c[1] + r > y - h * 1.6 and c[1] - r < y and abs(c[0] - x) < 12 + r for c, r in balls), label
    assert seen == 4


def test_trimetric_only_sheet_1_prints_its_real_scale(tmp_path, monkeypatch):
    rep, sheets = _sheets(tmp_path, monkeypatch, items=_items(60), ortho_sheet='bom')
    iso = sheets[0].anch['view']['iso']
    assert _scale_box(sheets[0]) == dwg.scale_str(iso.scale) and iso.scale in dwg.STD_SCALES
    assert _scale_box(sheets[1]) == rep['ortho_scale']                          # the size views' sheet prints their scale
    assert all(RATIO.match(_scale_box(sh)) for sh in sheets)
    assert [_scale_box(sh) for sh in sheets[2:]] == [_scale_box(sheets[0])] * len(sheets[2:])     # tables only: the drawing's own scale


def test_a_trimetric_off_the_sheet_scale_is_labelled(tmp_path, monkeypatch):
    rep, sheets = _sheets(tmp_path, monkeypatch)
    sh = sheets[0]; iso = sh.anch['view']['iso']; box = _scale_box(sh)
    assert iso.scale in dwg.STD_SCALES or dwg.scale_str(iso.scale) == box
    labelled = f"SCALE {dwg.scale_str(iso.scale)}" in _texts(sh)
    assert labelled == (dwg.scale_str(iso.scale) != box)
