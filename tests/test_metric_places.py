"""Decimals per drawing (DRAWING-RULES 50a; the owner, 2026-12-24, G1 a, G2 a and G3 a): metric prints one place on every size, two
only for tight holes, so two sides of one slot never take different tolerances because one is a round number; inch weldments and
sheet metal two."""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Box, Cylinder, Pos, export_step  # noqa: E402
import dwg  # noqa: E402
import part  # noqa: E402

P = lambda x, y, z=10: (x - 50, y - 30, z)          # a point of the plate, as the engine centres it
SLOT = ('ord', 'top', 'u', 'above', P(0, 60), [(P(17, 60), ''), (P(31.39, 60), '')])
NUM = re.compile(r'(?<![\d.])\d+\.\d+')


def _plate(tmp_path):
    """a plate with a slot whose two sides are at 17 and 31.39, two 6.02 mm holes and one 9.98 mm bore."""
    p = Pos(50, 30, 5) * Box(100, 60, 10) - Pos((17 + 31.39) / 2, 55, 5) * Box(31.39 - 17, 10, 10)
    for x, y, r in ((20.04, 15.06, 3.01), (80.04, 15.06, 3.01), (62.46, 40.12, 4.99)):
        p -= Pos(x, y, 5) * Cylinder(r, 10)
    f = str(tmp_path / 'p.step'); export_step(p, f)
    return f


def _draw(tmp_path, monkeypatch, dims=(SLOT,), **kw):
    got = []; real = part.render
    monkeypatch.setattr(part, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    spec = dict(file=_plate(tmp_path), pn='T-1', title='PLATE', material='6061-T6 ALUMINUM', process='machined', process_confirmed=True,
                units='mm', drawn='TT', dims=list(dims), **kw)
    part.make_part(spec, str(tmp_path / 'a.pdf'))
    return [str(it[3]) for it in got[0].items if it[0] == 'tx']


def _sizes(t):
    """the printed ordinates and hole sizes (the tolerance block and title block are words around a number)."""
    return [x for x in t if NUM.fullmatch(x)] + [m for x in t if '⌀' in x for m in NUM.findall(x)]


def test_every_size_prints_one_place(tmp_path, monkeypatch):
    t = _draw(tmp_path, monkeypatch)
    assert {'17.0', '31.4', '100.0', '60.0'} <= set(t) and '31.39' not in t
    assert all(len(x.split('.')[1]) == 1 for x in _sizes(t)), _sizes(t)
    assert '2X ⌀6.0 THRU' in t and '⌀10.0 THRU' in t
    assert (dwg.INCH_PLACES, dwg.MM_PLACES) == (3, None)                        # put back after the drawing


def test_tight_holes_print_two(tmp_path, monkeypatch):
    t = _draw(tmp_path, monkeypatch, tight_holes=[6.02])
    assert '2X ⌀6.02 THRU' in t and '⌀10.0 THRU' in t                             # size
    assert {'20.04', '80.04', '15.06', '62.5', '40.1', '17.0', '31.4'} <= set(t)  # and location, of the tight ones only


def test_named_ordinates_and_hole_tables_know_a_tight_hole(tmp_path, monkeypatch):
    """rule 50a covers the locations of a tight hole wherever they are printed; along its own axis it places nothing."""
    top = [(P(20.04, 15.06), 'A'), (P(62.46, 40.12), 'B')]
    dims = [('ord', 'top', 'u', 'below', P(0, 0), top), ('ord', 'front', 'v', 'left', P(0, 0, 0), [(P(0, 0), 'TOP')]),
            ('htable', 'top', P(0, 0), [('A1', top[0][0], '⌀6.02'), ('B1', top[1][0], '⌀10.0')], dict(at=(300, 200)))]
    t = _draw(tmp_path, monkeypatch, tight_holes=[6.02], dims=dims)
    assert any(x in ('A 20.04', '20.04 A') for x in t) and any(x in ('B 62.5', '62.5 B') for x in t)
    assert any(x in ('TOP 10.0', '10.0 TOP') for x in t)
    assert {'20.04', '15.06', '62.5', '40.1'} <= set(t)


def test_mm_places_changes_it(tmp_path, monkeypatch):
    t = _draw(tmp_path, monkeypatch, mm_places=2)
    assert {'17.00', '31.39'} <= set(t)


@pytest.mark.parametrize('mm, tight, want', [(1, False, '31.4'), (1, True, '31.39'), (2, False, '31.39'), (2, True, '31.39'), (None, False, '31.39')])
def test_dlen(mm, tight, want):
    with dwg.places(3, mm):
        assert dwg.dlen(31.39, u='mm', tight=tight) == want
        assert dwg.dlen(-0.001, u='mm') == {1: '0.0', 2: '0.00', None: '0.0'}[mm]
    assert dwg.MM_PLACES is None


def _weldment(tmp_path, monkeypatch, units, **kw):
    """the sample weldment's printed texts and cut list, with a weld table that has a 1/8 in leg and a 1.6 mm gap."""
    sys.path.insert(0, os.path.join(HERE, '..', 'examples', 'sheetmetal'))
    import make_sample
    import sheetmetal as SM
    got = []; real = SM.render
    monkeypatch.setattr(SM, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    s = make_sample.wm201_spec(str(tmp_path)); s.update(model_units=units, weld_table=True, **kw)
    s['welds'][0]['size'] = ('z', 3.175); s['welds'][1].update(kind='V', angle=60, gap=1.6)
    SM.make_weldment(s, str(tmp_path / 'w.pdf'))
    return [str(it[3]) for it in got[0].items if it[0] == 'tx']


def test_inch_weldment_prints_two_places(tmp_path, monkeypatch):
    """rule 50a (the owner, 2026-12-24, G2 a): 2 places on every size and cut length; weld legs and root gaps keep 3."""
    t = _weldment(tmp_path, monkeypatch, 'in')
    assert {'6.00', '5.00'} <= set(t) and '6.000' not in t
    three = [x for x in t if re.fullmatch(r'\d*\.\d{3}', x)]
    assert three == ['.063'], three                                              # the root gap only
    assert 'z.125' in t and 'z.13' not in t and '3 x 1.00 (2.00)' in t
    assert any('.XX' in x and '±.08' in x for x in t)
    assert (dwg.INCH_PLACES, dwg.MM_PLACES) == (3, None)


def test_inch_places_changes_a_weldment(tmp_path, monkeypatch):
    assert '6.000' in _weldment(tmp_path, monkeypatch, 'in', inch_places=3)


def test_metric_weldment_stays_at_one_place(tmp_path, monkeypatch):
    t = _weldment(tmp_path, monkeypatch, 'mm')
    assert '152.4' in t and 'z3.2' in t and '1.6' in t


def _sheet_metal(tmp_path, units, **kw):
    """the printed words of the sample bracket's two sheets, with the engine's own hole callouts and ordinates on sheet 1."""
    sys.path.insert(0, os.path.join(HERE, '..', 'examples', 'sheetmetal'))
    import fitz
    import make_sample
    s = make_sample.sm101_spec(str(tmp_path)); s.update(model_units=units, hole_callouts=True, ordinates=True, **kw)
    s['sheet_metal'].pop('details')
    part.make_part(s, str(tmp_path / 's.pdf'))
    return [p.get_text() for p in fitz.open(str(tmp_path / 's.pdf'))]


@pytest.mark.parametrize('units, blank, holes, table, fine', [
    ('in', 'BLANK 6.78 x 3.89', '4X ⌀.20 THRU', ('R.071', '.149', '.113'), 3), ('mm', 'BLANK 172.1 x 98.7', '4X ⌀5.1 THRU', ('R1.80', '3.79', '2.86'), 2)])
def test_sheet_metal_prints_like_the_other_drawings(tmp_path, units, blank, holes, table, fine):
    """rule 50a (the owner, 2026-12-24, G3 a): 2 places in inches and 1 in mm on both sheets; only the bend table keeps one more."""
    s1, s2 = _sheet_metal(tmp_path, units)
    assert blank in s2 and holes in s2 and '⌀' not in s1, s2        # the holes are sized on the flat pattern only (rule 81)
    assert all(t in s2.split('\n') for t in table) and f'ALL BENDS 90°, {table[0]} INSIDE' in s1.replace('\n', ' ')
    more = [x for x in s2.split('\n') if re.fullmatch(r'R?\d*\.\d{%d,}' % fine, x) and x != '.40']      # .40: the K
    assert set(more) == set(table), more
    sizes = [x for x in s1.split('\n') if re.fullmatch(r'\d*\.\d+', x)]
    assert sizes and all(len(x.split('.')[1]) == fine - 1 for x in sizes), sizes


def test_tight_holes_of_a_sheet_metal_part(tmp_path):
    """one more place on their size and locations, on the flat pattern, the one sheet that sizes them (rule 81)."""
    s1, s2 = _sheet_metal(tmp_path, 'in', tight_holes=[.375 * 25.4])
    assert '⌀.375 THRU' in s2 and '⌀.27 THRU' in s2 and '⌀' not in s1
    rows = s2.split('\n')
    assert '3.388' in rows and '3.488' in rows and '3.39' not in rows and '.50' in rows


def test_inch_places_puts_three_back_on_sheet_metal(tmp_path):
    assert 'BLANK 6.775 x 3.888' in _sheet_metal(tmp_path, 'in', inch_places=3)[1]


def test_two_flat_pattern_locations_that_print_alike_are_one_line():
    import sheetmetal as SM
    dwg.set_units('in')
    with dwg.places(2, 1):
        assert SM._printed([0.0, 25.4, 25.5, 50.8], []) == ([0.0, 25.4, 50.8], ['.00', '1.00', '2.00'])
        assert SM._printed([0.0, 25.4, 25.5], [25.5])[1] == ['.00', '1.00', '1.004']        # a tight hole keeps its own


# ---------------------------------------------------------------- rounded once, from the model's own value (Spark Robotic report, 2026-12-24)
@pytest.mark.parametrize('u, mm, tight, want', [
    ('mm', 143.047, False, '143.0'), ('mm', 143.0499, False, '143.0'), ('mm', 143.05, False, '143.1'), ('mm', 12.3499, False, '12.3'),
    ('mm', 6.0449, True, '6.04'), ('mm', 6.045, True, '6.05'), ('mm', 12.25, False, '12.3'), ('mm', 12.35, False, '12.4'),
    ('in', 1.2349 * 25.4, False, '1.23'), ('in', 1.235 * 25.4, False, '1.24'), ('in', 1.23449 * 25.4, True, '1.234'),
    ('in', .125 * 25.4, False, '.13'), ('in', .625 * 25.4, False, '.63'), ('in', 6.774995 * 25.4, False, '6.77')])
def test_a_size_is_rounded_once_and_a_half_goes_up(u, mm, tight, want):
    with dwg.places(2, 1):
        for noise in (0, 6e-7, -6e-7):                                            # what a CAD kernel leaves behind
            assert dwg.dlen(mm + noise, u=u, tight=tight) == want


def test_flat_pattern_values_are_not_rounded_before_they_print():
    """143.047 went to 143.05 and then to 143.1; every value of the flat pattern now reaches the printer as it is."""
    import sheetmetal as SM
    b = [dict(id='B3', p0=(113.047, 110.0), p1=(143.047, 80.0)), dict(id='B1', p0=(20.0449, 0.0), p1=(20.0449, 50.0))]
    x, _ = SM.bend_ordinates(b)
    with dwg.places(2, 1):
        assert [(dwg.dlen(v, u='mm'), n) for v, n in x] == [('20.0', 'B1'), ('113.0', 'B3 LEFT'), ('143.0', 'B3 RIGHT')]


def _blank(units):
    """texts of a flat pattern sheet drawn straight from a blank whose sizes all sit just under a half."""
    import sheetmetal as SM
    k = 25.4 if units == 'in' else 1.0
    n = (3.2349, 2.2349, .7349, .2349) if units == 'in' else (100.047, 60.047, 20.047, 6.047)
    W, H, at, d = (q * k for q in n)
    f = Pos(W / 2, H / 2, .75) * Box(W, H, 1.5) - Pos(at, at, .75) * Cylinder(d / 2, 5)
    f -= Pos(W - at / 2, H - at / 2, .75) * Box(at, at, 5)                        # a notch, so an inside corner prints too
    sh = dwg.Sheet(); dwg.set_units(units); g = dict(SM.gauge('steel', 16))
    bends = [dict(id='B1', angle=90.0, dir='UP', p0=(W / 2 + .001, 0.0), p1=(W / 2 + .001, H))]
    with dwg.places(2, 1):
        SM.flat_pattern_sheet(sh, f, bends, g, 1.80496, dict(pn='T', title='T'), 2, 2, {'_flat_side': 'same'}, units)
    return [str(it[3]) for it in sh.items if it[0] == 'tx']


@pytest.mark.parametrize('units, want, wrong', [
    ('mm', ('BLANK 100.0 x 60.0', '⌀6.0 THRU', '20.0', '80.0', '40.0', 'R1.80'), ('100.1', '60.1', '20.1', '6.1')),
    ('in', ('BLANK 3.23 x 2.23', '⌀.23 THRU', '.73', '2.50', '1.50', 'R.071'), ('3.24', '2.24', '.74', '.24'))])
def test_a_blank_just_under_a_half(units, want, wrong):
    t = _blank(units); s = ' | '.join(t)
    assert all(w in s for w in want), s
    assert not any(re.search(r'(?<![\d.])' + re.escape(w) + r'(?!\d)', s) for w in wrong), s


@pytest.mark.parametrize('units', ['mm', 'in'])
def test_a_machined_plate_just_under_a_half(tmp_path, monkeypatch, units):
    """the engine's own ordinates, hole callout and corner radius, tight hole and not."""
    from build123d import Axis, fillet
    k = 25.4 if units == 'in' else 1.0
    n = dict(mm=(100, 60, 20.047, 30.047, 6.0499, 5.0499), **{'in': (4, 3, .7349, 1.2349, .2349, .2349)})[units]
    W, H, x, y, d, r = (q * k for q in n)
    p = Pos(W / 2, H / 2, 5) * Box(W, H, 10); p = fillet(p.edges().filter_by(Axis.Z).sort_by(Axis.X)[-1:], r)
    p -= Pos(x, y, 5) * Cylinder(d / 2, 20)
    f = str(tmp_path / 'p.step'); export_step(p, f); got = {}
    for tight in (False, True):
        real = part.render; sheets = []
        monkeypatch.setattr(part, 'render', lambda s, *a, **kw: (sheets.extend(s), real(s, *a, **kw))[1])
        part.make_part(dict(file=f, pn='T-1', title='PLATE', material='6061-T6 ALUMINUM', process='machined', process_confirmed=True,
                            model_units=units, units=units, drawn='TT', ordinates=True, tight_holes=[d] if tight else []), str(tmp_path / 'a.pdf'))
        monkeypatch.setattr(part, 'render', real)
        got[tight] = [str(it[3]) for it in sheets[0].items if it[0] == 'tx']
    want = dict(mm=(('20.0', '30.0', '⌀6.0 THRU', 'R5.0'), ('20.05', '30.05', '⌀6.05 THRU', 'R5.0')),
                **{'in': (('.73', '1.23', '⌀.23 THRU', 'R.23'), ('.735', '1.235', '⌀.235 THRU', 'R.23'))})[units]
    for w, t in zip(want, (got[False], got[True])):
        assert all(any(q == x or x.startswith(q + ' ') for x in t) for q in w), (w, t)
