"""Engraved or raised text (DRAWING-RULES 50d): the line under it and its place, and the callout with the letters, depth, font, size and color."""
import os
import sys

import matplotlib
import numpy as np
import pytest
from build123d import Align, Box, Pos, Rot, Text, export_step, extrude

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import dwg  # noqa: E402
import feat  # noqa: E402
import lettering  # noqa: E402
import part  # noqa: E402

BLOCK = Box(100, 60, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
BOX = ((-40, -10, 19), (40, 10, 21))
ROW = dict(text='SPARK', box=BOX, font='Arial', size=16)
FONT = os.path.join(matplotlib.get_data_path(), 'fonts', 'ttf', 'DejaVuSans.ttf')      # the same letters on every machine


def cut(text='SPARK', size=16, turn=0, depth=.5):
    return BLOCK - Pos(0, 0, 20 - depth) * Rot(0, 0, turn) * extrude(Text(text, font_size=size, font_path=FONT), depth + 1)


def raised():
    return (BLOCK + Pos(0, 0, 19.9) * extrude(Text('I', font_size=16, font_path=FONT), .9)).solids()[0]


@pytest.fixture
def draw(tmp_path, monkeypatch):
    """build a part drawing: (checks, [(view, axis, printed values)], printed words, thin lines as page points)."""
    def go(solid, row=None, step=None, **kw):
        f = step or str(tmp_path / 'p.step')
        if step is None: export_step(solid.solids()[0], f)
        ords, words, thin = [], [], []; ordinate, txt, line = part.ordinate, dwg.Sheet.txt, dwg.Sheet.line
        monkeypatch.setattr(part, 'ordinate', lambda sh, pts, axis, datum, at, values, *a, **k: (
            ords.append((axis, [str(x) for x in values], [np.array(p) for p in pts])), ordinate(sh, pts, axis, datum, at, values, *a, **k))[1])
        monkeypatch.setattr(dwg.Sheet, 'txt', lambda s, x, y, t, *a, **k: (words.append(str(t)), txt(s, x, y, t, *a, **k))[1])
        monkeypatch.setattr(dwg.Sheet, 'line', lambda s, a, b, sty='thin': (thin.append((np.array(a), np.array(b))), line(s, a, b, sty))[1])
        spec = dict(dict(file=f, pn='P-1', title='PLATE', material='6061', process='milled', process_confirmed=True, engraved=[row] if row else []), **kw)
        part.make_part(spec, str(tmp_path / 'p.pdf'))
        monkeypatch.undo(); monkeypatch.setenv('DRAWING_INITIALS', 'TP')
        return spec['_checks'], ords, words, thin
    yield go
    feat.TEXT[:] = []


def test_the_callout_and_the_line_under_the_text(draw):
    ck, ords, words, thin = draw(cut(), dict(ROW, color='white, RAL 9003', color_by='paint'))
    assert [w for w in words if w.startswith('TEXT "')] == ['TEXT "SPARK" 0.5 DEEP\nFONT: ARIAL, SIZE 16\nPAINT FILL: WHITE, RAL 9003']
    (t,) = ck['engraved_text']; (x0, y0), (x1, y1) = t['line_mm']
    assert t['view'] == 'top' and not t['raised'] and ck['engraved_text_problems'] == [] and ck['ready']
    assert y0 == y1 == pytest.approx(-5.54, abs=.01) and x0 < -24 and x1 > 24          # the feet of P, A, R and K; the S reaches a little lower
    x, y = (next(o for o in ords if o[0] == a and len(o[1]) == 2 and o[1][1] == v) for a, v in (('x', '25.4'), ('y', '24.5')))
    assert np.allclose(x[2][1], y[2][1])                                              # both sizes run to the same end of the line
    assert any(np.allclose(a, x[2][1]) and abs(a[1] - b[1]) < 1e-6 and b[0] - a[0] > 40 for a, b in thin)      # and the line is drawn from there
    assert ck['sizes_missing'] == [] and ck['radii_not_shown'] == [] and not [w for w in words if w.startswith('R') and w[1:2].isdigit()]


def test_raised_text(draw):
    ck, _, words, _ = draw(raised(), dict(ROW, text='I', color='BLACK, RAL 9005', color_by='paint'))
    assert [w for w in words if w.startswith('TEXT "')] == ['TEXT "I" 0.8 HIGH\nFONT: ARIAL, SIZE 16\nPAINT: BLACK, RAL 9005']
    assert ck['engraved_text'][0]['raised'] and [m['text'] for m in ck['sizes_missing']] == ['face at Z = 20 from the low side has no dimension']


def test_a_font_or_size_nobody_gave_is_left_out_and_never_holds_the_drawing(draw):
    """the owner, 2027-01-01: "No color required. How could font be missing?": a STEP file holds only the letters' outlines."""
    ck, _, words, _ = draw(cut(), dict(text='SPARK', box=BOX))
    assert [w for w in words if w.startswith('TEXT "')] == ['TEXT "SPARK" 0.5 DEEP']
    assert [p.split(' is not given')[0] for p in ck['engraved_text'][0]['unsaid']] == ['its font', 'its size'] and ck['engraved_text_problems'] == [] and ck['ready']
    assert lettering.missing(cut().solids()[0], dict(ROW, box=tuple(np.array(b, float) for b in BOX), color='WHITE'), _view(cut().solids()[0])) == []      # a color is the engineer's extra, in their own words


def test_no_ordinates_gives_plain_sizes_to_the_line(draw):
    ck, _, words, _ = draw(cut(), ROW, ordinates=False)
    assert '25.4' in words and '24.5' in words and ck['engraved_text_problems'] == []


def test_text_that_is_not_there_is_an_open_item(draw):
    ck, _, words, _ = draw(BLOCK, ROW)
    assert ck['engraved_text_problems'] == ['text "SPARK": no letter faces of the model lie in its box']
    assert not ck['ready'] and not [w for w in words if 'SPARK' in w]


def test_inches(draw):
    _, _, words, _ = draw(cut(), ROW, model_units='in')
    assert next(w for w in words if w.startswith('TEXT "')).split('\n')[1] == 'FONT: ARIAL, SIZE 0.6299'


def _view(solid): return dwg.View(solid, 'top', 1.0, name='top')


@pytest.mark.parametrize('text, turn, more, ends', [
    ('Spy ij-1', 0, {}, ((-28.8, -5.54), (28.38, -5.54))),                     # hanging letters and dashes do not move the line
    ('SPARK', 90, dict(up='-X'), ((5.54, -24.61), (5.54, 26))),              # reads up the view: the line is on its right
    ('SPARK', 0, dict(line=((-30, -5, 20), (30, -5, 20))), ((-30, -5), (30, -5)))])      # the engineer's own sketch line
def test_where_the_line_runs(text, turn, more, ends):
    s = cut(text, 16, turn).solids()[0]; row, = lettering.rows(dict(engraved=[dict(ROW, text=text, box=((-49, -29, 19), (49, 29, 21)), **more)]))
    assert np.allclose(lettering.line(s, row, _view(s)), ends, atol=.1) and lettering.missing(s, row, _view(s)) == []


@pytest.mark.parametrize('more, says', [
    (dict(size='36'), 'does not say its unit'), (dict(size=45), 'does not fit letters'), (dict(size='16 PT'), 'does not fit letters'),
    (dict(line=((-30, 8, 20), (30, 8, 20))), 'does not run along the foot')])
def test_what_does_not_add_up_is_said(more, says):
    s = cut().solids()[0]; row, = lettering.rows(dict(engraved=[dict(ROW, **more)])); got = lettering.missing(s, row, _view(s))
    assert len(got) == 1 and says in got[0]


def test_text_up_the_view_asks_which_way_it_reads():
    s = cut(turn=90).solids()[0]; row, = lettering.rows(dict(engraved=[dict(ROW, box=((-49, -29, 19), (49, 29, 21)))]))
    assert any("with 'up'" in w for w in lettering.missing(s, row, _view(s)))


def test_words():
    say = lambda depth='0.5', up=False, units='mm', **kw: lettering.words(dict(text='A', **kw), depth, up, units).split('\n')[1:]
    assert say(font='Arial Bold', size='24 pt') == ['FONT: ARIAL BOLD, SIZE 24 PT'] and say(size=16) == ['FONT SIZE 16'] and say() == []
    assert say(size=12.7, font='x', units='in') == ['FONT: X, SIZE 0.5']
    assert say(color='BLACK', color_by='laser') == ['LASER MARK: BLACK'] and say(color='white, RAL 9003', color_by='powder', up=True) == ['POWDER COAT: WHITE, RAL 9003']
    assert say(color=False) == []


def test_one_note_gives_the_depth_and_font_of_all_the_text(draw):
    """the owner, 2027-01-02: "a note on the drawing may specify depth and font for all machined text on the model"."""
    two = BLOCK - Pos(0, 15, 19.5) * extrude(Text('SPARK', font_size=12, font_path=FONT), 2) - Pos(0, -15, 19.5) * extrude(Text('OUT', font_size=12, font_path=FONT), 2)
    rows = [dict(text='SPARK', box=((-40, 5, 19), (40, 25, 21)), font='Arial', size=12), dict(text='OUT', box=((-40, -25, 19), (40, -5, 21)), font='Arial', size=12, color='BLACK')]
    said = lambda w: ([q for q in w if q.startswith('TEXT "')], [' '.join(q.split()[1:]) for q in w if 'ENGRAVED TEXT' in q])
    ck, _, w, _ = draw(two, engraved=rows, engraved_note=True)
    assert said(w) == (['TEXT "SPARK"', 'TEXT "OUT"\nCOLOR: BLACK'], ['ALL ENGRAVED TEXT: FONT ARIAL, SIZE 12, 0.5 DEEP.']) and ck['ready'] and len(ck['engraved_text']) == 2
    _, _, w, _ = draw(two, engraved=[rows[0], dict(rows[1], font='Courier')], engraved_note=dict(font='arial'))      # one that differs keeps its own callout
    assert said(w) == (['TEXT "SPARK"', 'TEXT "OUT" 0.5 DEEP\nFONT: COURIER, SIZE 12\nCOLOR: BLACK'], ['ENGRAVED TEXT, UNLESS OTHERWISE SPECIFIED: FONT ARIAL, SIZE 12, 0.5 DEEP.'])
    _, _, w, _ = draw(two, engraved=[rows[0], dict(rows[1], size=11)], engraved_note=True)      # two sizes: each says its own
    assert said(w) == (['TEXT "SPARK"\nFONT SIZE 12', 'TEXT "OUT"\nFONT SIZE 11\nCOLOR: BLACK'], ['ALL ENGRAVED TEXT: FONT ARIAL, 0.5 DEEP.'])
    with pytest.raises(ValueError, match='50d'): draw(two, engraved=rows, engraved_note=dict(depth=1))


@pytest.mark.parametrize('row', [dict(text='SPARK'), dict(ROW, sise=3), dict(ROW, up='X'), dict(ROW, color_by='dye'), dict(ROW, size=0), dict(ROW, line=((0, 0, 0), (0, 0, 0)))])
def test_a_wrong_row_stops_the_build(row):
    with pytest.raises(ValueError, match='50d'): lettering.rows(dict(engraved=[row]))


def test_a_bent_part_has_its_text_on_the_flat_pattern_too(tmp_path):
    """DRAWING-RULES 50d (the owner, 2027-01-01: "what do you mean no note on flat? Anything with engraved text gets it"): the letters are cut
    into the blank with their islands, called out and placed there; text in the other face is called out in the view of that face."""
    import test_flat_hole_callouts as T
    import unfold
    near = Pos(40, 35, 1.5) * extrude(Text('SPARK', font_size=12, font_path=FONT), 2)
    far = Pos(83.5, 35, 25) * Rot(0, 90, 0) * Rot(0, 0, 90) * extrude(Text('OUT 8', font_size=10, font_path=FONT), 2)
    solid = T.angle(T.hole(15, 10, 5), T.hole(15, 60, 5), near, far); rows = [dict(text='SPARK', box=((-27, -15, 1), (28, 15, 2.5)), font='Arial', size=12), dict(text='OUT 8', box=((41, -30, 10), (43, 30, 40)), size=10)]
    try:
        _, sm, words = T.draw(tmp_path, solid, engraved=rows)
    finally:
        feat.TEXT[:] = []
    assert [(t['text'], t['near'], t['callout']) for t in sm['engraved_text']] == [
        ('SPARK', True, 'TEXT "SPARK" 0.5 DEEP\nFONT: ARIAL, SIZE 12'), ('OUT 8', False, 'TEXT "OUT 8" 0.5 DEEP\nFONT SIZE 10')]
    assert sm['hole_callouts'] == [dict(text='⌀5.0 THRU', qty=2)] and sm['cutout_callouts'] == [] and sm['pockets'] == dict(near=0, far=0)      # no letter is sized as a pocket
    assert sm['other_face']['callouts'] == [dict(text='TEXT "OUT 8" 0.5 DEEP\nFONT SIZE 10', qty=1)] and sm['unfold']['warnings'] == []
    at = np.array([42., 35., 0.]); plain = unfold.unfold(T.angle(T.hole(15, 10, 5), T.hole(15, 60, 5)), .42).flat.volume
    got = unfold.unfold(solid, .42, [tuple(np.array(c) + at for c in r['box']) for r in rows])
    assert got.flat.volume == pytest.approx(plain - (T.angle(T.hole(15, 10, 5), T.hole(15, 60, 5)).volume - solid.volume), rel=2e-4) and sorted(got.texts) == [0, 1]


def _in_face(solid, face, text, up=0):
    """(the part with the text cut .5 deep into the middle of a face, reading along +Y, up mm up the face; the box round it as the drawing sees it)"""
    from build123d import Plane
    c, n = face.center(), face.normal_at(); pl = Plane(origin=c, x_dir=(0, 1, 0), z_dir=n)
    if pl.y_dir.Z < 0: pl = Plane(origin=c, x_dir=(0, -1, 0), z_dir=n)
    t = pl.location * Pos(0, up, -.5) * extrude(Text(text, font_size=12, font_path=FONT), 2)
    bb, q = t.bounding_box(), solid.bounding_box(); o = np.array([q.center().X, q.center().Y, q.min.Z])
    box = (tuple(np.array(tuple(bb.min)) - .3 - o), tuple(np.array(tuple(bb.max)) + .3 - o))
    return max((solid - t).solids(), key=lambda s: s.volume), pl, dict(text=text, box=box, font='Arial', size=12)


def _slanted(solid): return max((f for f in solid.faces() if f.normal_at().Z > .5 and abs(f.normal_at().X) > .1), key=lambda f: f.area)


def test_text_in_an_angled_flange_gets_a_view_square_to_it_and_its_own_depth_on_the_flat_pattern(tmp_path):
    import json
    import test_flat_hole_callouts as T
    import test_unfold as TU
    solid = TU.strip([80, 45, 50], w=70, t=2.0, r=2.0); solid, _, row = _in_face(solid, _slanted(solid), 'FLAP')
    try:
        _, sm, _ = T.draw(tmp_path, solid, engraved=[row])
    finally:
        feat.TEXT[:] = []
    ck = json.load(open(tmp_path / 'p.checks.json')); said = 'TEXT "FLAP" 0.5 DEEP\nFONT: ARIAL, SIZE 12'
    assert [(t['view'], t['callout']) for t in ck['engraved_text']] == [('A', said)] and ck['engraved_text_problems'] == []
    assert [t['callout'] for t in sm['engraved_text']] == [said] and sm['unfold']['warnings'] == []
    (v,) = ck['aux_views']; assert v['direction'] == pytest.approx([-.7071, 0, .7071], abs=1e-3) and v['callouts'] == [said]


@pytest.mark.parametrize('full', [False, True])
def test_text_and_a_hole_in_one_angled_face_share_a_view(draw, monkeypatch, full):
    import auxview
    from build123d import Cylinder
    solid = BLOCK - Pos(25, 0, 12) * Rot(0, 20, 0) * Box(200, 100, 50, align=(Align.CENTER, Align.CENTER, Align.MIN))
    solid, pl, row = _in_face(solid, _slanted(solid), 'RAMP', up=10); solid = solid - pl.location * Pos(0, -12, 0) * Cylinder(3, 12)
    if full:      # no room on sheet 1: the view goes on a sheet of its own
        real = auxview._place; monkeypatch.setattr(auxview, '_place', lambda sh, V, std, aux, spec, *a: spec.get('_aux_only') is not None and real(sh, V, std, aux, spec, *a))
    ck, *_ = draw(solid, row)
    (v,) = ck['aux_views']; assert sorted(v['callouts']) == ['TEXT "RAMP" 0.5 DEEP\nFONT: ARIAL, SIZE 12', '⌀6 ↧6'] and v['sheet'] == 1 + full
    assert [t['view'] for t in ck['engraved_text']] == ['A'] and ck['engraved_text_problems'] == [] and ck['ready']


def test_a_view_of_text_alone_is_marked_like_every_auxiliary_view(draw):
    """no hole in the face (the owner, 2027-01-02: "Use the same annotation and rules as aux projected view"): VIEW A-A, two arrows, the face's angle."""
    solid = BLOCK - Pos(25, 0, 12) * Rot(0, 20, 0) * Box(200, 100, 50, align=(Align.CENTER, Align.CENTER, Align.MIN))
    solid, _, row = _in_face(solid, _slanted(solid), 'RAMP')
    ck, _, words, _ = draw(solid, row)
    (v,) = ck['aux_views']; assert v['callouts'] == ['TEXT "RAMP" 0.5 DEEP\nFONT: ARIAL, SIZE 12'] and v['of'] == 'face' and ck['ready']
    assert any(w.startswith('VIEW A-A') for w in words) and words.count('A') == 4 and '20°' in words and not [w for w in ck['drafting_warnings'] if w['rule'] == '21c']      # two arrows, two border letters


def test_the_top_of_the_letters_in_an_angled_face():
    got = dict(n=np.array([-.6, 0, .8])); v = lettering.facing(got)
    assert np.allclose(v.u, [.8, 0, .6]) and np.allclose(lettering.facing(dict(n=np.array([.1, 0, .99499]))).u, [0, 1, 0])
    assert np.allclose(lettering._frame(dict(text='A', up='-X'), v)[1], [0, -1])
    with pytest.raises(ValueError): lettering._frame(dict(text='A', up='+Z'), lettering.facing(dict(n=np.array([.1, 0, .99499]))))
