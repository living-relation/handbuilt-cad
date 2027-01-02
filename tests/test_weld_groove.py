"""Groove angle and root gap print on the weld symbol itself, never in the weld table (DRAWING-RULES 90a, 103): the gap
inside the symbol, the angle beyond its open end, and neither touches the symbol or other text."""
import itertools
import json
import os
import sys

import pytest
from shapely.geometry import LineString

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'drawing'), os.path.join(HERE, '..', 'examples', 'sheetmetal')]
import dwg  # noqa: E402
import sheetmetal as SM  # noqa: E402

IN = 25.4
S = (100.0, 100.0)        # where the reference line starts
CLEAR = 0.4               # mm of paper between a number and a line or another number
VALUES = [dict(angle=60), dict(gap=2.0), dict(angle=60, gap=2.0), dict(angle=37.5, gap=1.6)]
EXTRAS = [dict(), dict(size=('s', 6.0), length='4 x 20 (30)', contour='flat', field=True, all_around=True, tail='W12', tail_box=True)]


def _draw(units='mm', **kw):
    dwg.set_units(units)
    sh = dwg.Sheet()
    SM.weld_symbol(sh, (90, 88), S, units=units, **kw)
    texts = [it for it in sh.items if it[0] == 'tx']
    lines = [LineString(it[1]) for it in sh.items if it[0] == 'pl' and len(it[1]) > 1]
    return sh, texts, lines


def _letters(it):
    return dwg.text_shape(it, .3 * it[4], 0)        # the letters themselves, without the line spacing round them


def _cases():
    for kind, side, vals, extra, units in itertools.product(('square', 'V', 'bevel'), ('arrow', 'other', 'both'), VALUES, EXTRAS, ('mm', 'in')):
        if kind == 'square' and 'angle' in vals:
            vals = dict(gap=vals.get('gap', 2.0))
        if units == 'in':
            extra = {k: v for k, v in extra.items() if k != 'size'}       # an inch sheet takes fillet leg sizes only (rule 88)
        yield kind, side, vals, extra, units


@pytest.mark.parametrize('kind,side,vals,extra,units', list(_cases()))
def test_numbers_sit_on_the_symbol_and_touch_nothing(kind, side, vals, extra, units):
    sh, texts, lines = _draw(units, kind=kind, side=side, **vals, **extra)
    gap = SM._weld_len(vals['gap'], units) if 'gap' in vals else None
    ang = f"{vals['angle']:g}°" if 'angle' in vals else None
    gaps = [t for t in texts if gap and t[3] == gap and t[4] == SM.GROOVE_GAP_H]
    angs = [t for t in texts if ang and t[3] == ang]
    sides = {'arrow': [-1], 'other': [1], 'both': [-1, 1]}[side]
    assert len(gaps) == (1 if gap else 0)                 # the root gap once, on one side of the reference line
    assert len(angs) == (len(sides) if ang else 0)        # the angle on each side that is welded
    xs = [x for ln in lines[1:] for x, y in ln.coords if abs(y - S[1]) > 2.5 and abs(x - 114) < 12]      # the symbol's own open ends
    top = max(abs(y - S[1]) for ln in lines for x, y in ln.coords if abs(x - (min(xs) + max(xs)) / 2) < 10 and abs(y - S[1]) < 12 and x > S[0] + 4)
    for t in gaps:                                        # inside the symbol: between its lines, between the reference line and its open end
        b = _letters(t).bounds
        assert min(xs) < b[0] and b[2] < max(xs) and (t[2] - S[1]) * sides[-1] > 0
        assert max(abs(b[1] - S[1]), abs(b[3] - S[1])) <= top + 1e-6 and min(abs(b[1] - S[1]), abs(b[3] - S[1])) >= CLEAR
    for t in angs:                                        # outside it: beyond the open end (and the flush contour line)
        b = _letters(t).bounds
        assert min(abs(b[1] - S[1]), abs(b[3] - S[1])) >= top + CLEAR
    shapes = [(t[3], _letters(t)) for t in texts]
    for name, g in shapes:
        near = min(ln.distance(g) for ln in lines)
        assert near >= CLEAR - 1e-6 or name == 'W12', f"{name} is {near:.2f} mm from a line"       # the tail number stands in its own box
    for (a, ga), (b, gb) in itertools.combinations(shapes, 2):
        assert ga.distance(gb) >= CLEAR - 1e-6, f"{a} and {b} are {ga.distance(gb):.2f} mm apart"


def test_two_angles_on_a_weld_on_both_sides():
    sh, texts, lines = _draw(kind='V', side='both', angle=60, other_angle=90, gap=2.0)
    by = {t[3]: t for t in texts}
    assert by['60°'][2] < S[1] < by['90°'][2] and by['2'][2] > S[1]      # arrow side below the line (system B), the gap on the other side


def test_a_weld_without_them_is_drawn_as_before():
    """the lines and texts of every kind of symbol that carries no angle and no gap, as they were before rule 90a."""
    sh, texts, lines = _draw(kind='V', side='both', size=('s', 6.0), contour='flat')
    pts = sorted(tuple(round(float(v), 3) for p in it[1] for v in p) for it in sh.items if it[0] == 'pl' and len(it[1]) == 3)
    assert pts == [(112.13, 96.6, 114.0, 100.0, 115.87, 96.6), (112.13, 103.4, 114.0, 100.0, 115.87, 103.4)]
    assert sorted((t[3], round(float(t[1]), 2), round(float(t[2]), 2)) for t in texts) == [('s6', 111.3, 98.3), ('s6', 111.3, 101.7)]
    sh, texts, lines = _draw(kind='square', side='arrow')
    assert sorted(round(float(it[1][0][0]), 2) for it in sh.items if it[0] == 'pl' and len(it[1]) == 2 and it[1][0][0] == it[1][1][0]) == [113.2, 114.8]


def test_what_has_no_groove_is_refused():
    with pytest.raises(SM.WeldSymbolError, match='fillet'):
        _draw(kind='fillet', size=('z', 3.0), angle=60)
    with pytest.raises(SM.WeldSymbolError, match='fillet'):
        _draw(kind='fillet', size=('z', 3.0), gap=2.0)
    with pytest.raises(SM.WeldSymbolError, match='square'):
        _draw(kind='square', angle=60)
    with pytest.raises(SM.WeldSymbolError, match='other_angle'):
        _draw(kind='V', side='arrow', angle=60, other_angle=90)


def test_weld_table_has_no_angle_or_gap_column(tmp_path):
    import make_sample
    dwg.set_units('in')
    welds = [dict(kind='V', angle=60, gap=1.6), dict(kind='V', angle=45, gap=1.6), dict(kind='V', angle=60, gap=1.6)]
    nums, rows = SM.weld_rows(welds, None, 'in')
    assert nums == ['W1', 'W2', 'W1'] and all(len(r) == 7 for r in rows)      # another angle is another weld, though the table shows neither
    assert not any('60' in c or '.063' in c for r in rows for c in r)
    s = make_sample.wm201_spec(str(tmp_path))
    s['welds'][1] = dict(s['welds'][1], kind='V', angle=60, gap=1.6)
    s['welds'][1]['ref'] = (40, 34)                                            # clear of the symbol below it
    SM.make_weldment(dict(s), str(tmp_path / 'plain.pdf'))                     # no weld table needed for them any more
    s['weld_table'] = True
    SM.make_weldment(s, str(tmp_path / 'w.pdf'))
    import fitz
    for name in ('plain', 'w'):
        ck = json.load(open(tmp_path / f'{name}.checks.json'))
        assert ck['ok'] and ck['layout_overlaps'] == [] and ck['drafting_warnings'] == []
        words = fitz.open(str(tmp_path / f'{name}.pdf'))[0].get_text()
        assert '60°' in words and '.063' in words and 'ROOT GAP' not in words and 'GROOVE ANGLE' not in words
    assert all(len(r) == 7 for r in json.load(open(tmp_path / 'w.checks.json'))['weld_table'])
