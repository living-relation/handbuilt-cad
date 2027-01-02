"""Printed sizes (DRAWING-RULES 50a, 58; the owner, 2026-12-24): a dimension shows the model's own size, with the decimals the
engineer gave it. The drawing adds no decimals, no tolerance and no word on what goes in a hole; what the engineer types prints."""
import hashlib
import json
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


def _checks(tmp_path):
    return json.loads((tmp_path / 'a.checks.json').read_text())


def test_every_size_prints_the_models_own_number(tmp_path, monkeypatch):
    before = dict(dwg.PRINTED), set(dwg.PLAIN)
    t = _draw(tmp_path, monkeypatch, dims=[SLOT, ('ord', 'top', 'u', 'below', P(0, 0), [(P(20.04, 15.06), 'A'), (P(62.46, 40.12), 'B')]),
                                           ('htable', 'top', P(0, 0), [('A1', P(20.04, 15.06), 'SEE VIEW')], dict(at=(190, 266)))])
    assert {'17', '31.39', '100', '60', '20.04', '80.04', '15.06', '62.46', '40.12'} <= set(t)
    assert '2X ⌀6.02 THRU' in t and '⌀9.98 THRU' in t
    assert t.count('20.04') >= 2 and t.count('62.46') >= 2
    ck = _checks(tmp_path)
    assert ck['no_tolerance_row'] == ck['added_tolerances'] == []
    assert {'17', '31.39', '100', '60'} <= {x['size'] for x in ck['decimals_not_given']}         # a bare STEP: said, never filled
    assert dwg.TYPED == [] and (dwg.PRINTED, dwg.PLAIN) == before                                       # put back after the drawing


def test_a_hand_typed_point_goes_to_the_models_own(tmp_path, monkeypatch):
    """an agent's rounded point would print as if the model had that size."""
    t = _draw(tmp_path, monkeypatch, dims=[('ord', 'top', 'u', 'above', P(.02, 60), [(P(31.4, 60), 'END')])])
    assert '31.39' in t and not any('31.4 ' in x or x.endswith('31.4') for x in t)


def test_old_keys_do_nothing_and_say_so(tmp_path, monkeypatch, capsys):
    t = _draw(tmp_path, monkeypatch, tight_holes=[6.02], mm_places=3, inch_places=3)
    out = capsys.readouterr().out
    assert all(f"spec '{k}' is not used any more" in out for k in ('tight_holes', 'mm_places', 'inch_places'))
    assert '31.39' in t and '2X ⌀6.02 THRU' in t


@pytest.mark.parametrize('u, mm, want', [
    ('mm', 2.15, '2.15'), ('mm', 10, '10'), ('mm', 2.125, '2.125'), ('mm', 143.04698, '143.0'), ('mm', 143.05, '143.05'),
    ('mm', 12.3499, '12.3'), ('mm', 5.25 * 25.4, '133.35'), ('mm', 0.1875 * 25.4, '4.76'), ('mm', 25.4 / 3, '8.5'), ('mm', -.0001, '0.0'),
    ('in', 0.5 * 25.4, '0.5'), ('in', 25.4, '1'), ('in', 0, '0'), ('mm', 0, '0'), ('in', 0.201 * 25.4, '0.201'), ('in', 0.1875 * 25.4, '0.1875'), ('in', 25.4 / 64, '0.0156'),
    ('in', 25.4 * 3 / 32, '0.0938'), ('in', 25.4 * 9 / 32, '0.2813'), ('in', 5.41, '0.213'), ('in', 5, '0.20'), ('in', 1.23456 * 25.4, '1.23'), ('in', 25.4 / 3, '0.33')])
def test_dlen(u, mm, want):
    for noise in (0, 6e-7, -6e-7) if want not in ('0.0156', '0.0938', '0.2813', '0.1875', '2.125') else (0, 1e-8):       # what a CAD kernel leaves behind
        assert dwg.dlen(mm + noise, u=u) == want


@pytest.mark.parametrize('deg, want', [(90, '90°'), (22.5, '22.5°'), (82.25, '82.25°'), (37.4612, '37°'), (89.99999, '90°')])
def test_angles_print_the_models_own(deg, want):
    assert dwg.dang(deg) == want


def test_typed_decimals_bring_the_ending_zeros_back():
    row = dict(size_mm=2.15, decimals=3, unit='mm', kind='diameter')
    with dwg.printed_sizes([row]):
        assert dwg.dlen(2.15, u='mm', kind='diameter') == '2.150' and dwg.dlen(2.15, u='mm', kind='depth') == '2.15'
        assert dwg.dlen(2.16, u='mm', kind='diameter') == '2.16'
        assert dwg.PRINTED == {'2.150': 3, '2.15': 2, '2.16': 2} and dwg.PLAIN == {'2.15', '2.16'} and not dwg.TYPED_CLASH
    with dwg.printed_sizes([row, dict(row, decimals=2)]):       # typed both ways: the looser row, and the checks say so
        assert dwg.dlen(2.15, u='mm', kind='diameter') == '2.15' and dwg.TYPED_CLASH
    with dwg.printed_sizes([dict(size_mm=12.7, decimals=3, unit='in')]):
        assert dwg.dlen(12.7, u='in') == '0.500' and dwg.dlen(12.7, u='mm') == '12.70'
    with dwg.printed_sizes([dict(size_mm=10, decimals=0, unit='mm')]):
        assert dwg.dlen(10, u='mm') == '10' and not dwg.PLAIN    # typed as a plain 10: the source said so
    assert dwg.dlen(2.15, u='mm') == '2.15' and dwg.TYPED == []


# ---------------------------------------------------------------- the decimals the program shows (the owner, 2026-12-25)
SHOW = lambda n, **kw: dict(shown_decimals=dict(unit=kw.pop('unit', 'mm'), decimals=n, **kw))


@pytest.mark.parametrize('shows, u, mm, want', [
    (SHOW(2), 'mm', 10, '10.00'), (SHOW(2), 'mm', 2.15, '2.15'), (SHOW(1), 'mm', 2.15, '2.2'), (SHOW(3), 'mm', 143.04698, '143.047'), (SHOW(0), 'mm', 10, '10'),
    (SHOW(3, zeros=False), 'mm', 10, '10'), (SHOW(3, zeros=False), 'mm', 2.15, '2.15'), (SHOW(3, zeros=False, min=1), 'mm', 10, '10.0'), (SHOW(1, zeros=False, min=2), 'mm', 10, '10.0'),
    (SHOW(3, unit='in'), 'in', 25.4, '1.000'), (SHOW(2), 'in', 25.4, '1.000'), (SHOW(3, unit='in'), 'mm', 25.4, '25.40'), (SHOW(3, unit='in'), 'in', 0, '0.000')])
def test_the_programs_own_setting_is_printed(shows, u, mm, want):
    import typed
    with dwg.printed_sizes(shown=typed.shown(shows)):
        assert dwg.dlen(mm, u=u) == want and not dwg.PLAIN
        assert dict(dwg.SHOWN_LESS) == ({'2.2': '2.15'} if want == '2.2' else {})       # fewer than the model has: printed as shown, and said
        assert dwg.dlen(mm, u=u, worked_out=True) == dwg.dlen(mm, u=u, exact=False)      # bend math keeps its own decimals
    assert not dwg.SHOWN


def test_a_sizes_own_row_wins_over_the_setting_and_shown_over_typed():
    import typed
    row = dict(size_mm=2.15, decimals=3, unit='mm')
    with dwg.printed_sizes([row], shown=typed.shown(SHOW(2))):
        assert dwg.dlen(2.15, u='mm') == '2.150' and dwg.dlen(3, u='mm') == '3.00'
    with dwg.printed_sizes([dict(row, shown=2), dict(size_mm=10, shown=2, unit='mm')]):
        assert dwg.dlen(2.15, u='mm') == '2.15' and dict(dwg.SHOWN_LESS) == {'2.15': '2.150'} and dwg.dlen(10, u='mm') == '10.00' and not dwg.PLAIN
    with dwg.printed_sizes(shown=typed.shown(SHOW(2, angle=1))):
        assert dwg.dang(90) == '90.0°'


@pytest.mark.parametrize('bad', [2, dict(decimals=2), dict(unit='mm'), dict(unit='mm', decimals='2'), dict(unit='mm', decimals=12), dict(unit='mm', decimals=2, places=1)])
def test_a_setting_that_can_not_be_read_is_said(bad):
    import typed
    with pytest.raises(ValueError, match='shown_decimals'):
        typed.shown(dict(pn='T', shown_decimals=bad))


def test_a_bare_step_adds_nothing_and_says_so(tmp_path, monkeypatch, capsys):
    """the owner: 'Your job isn't to guess or assume'. A plain size prints plain and is listed; so is one the block has no row for."""
    p = Box(4 * 25.4, 25.4, 12.7); f = str(tmp_path / 'i.step'); export_step(p, f); monkeypatch.setattr(f'{__name__}._plate', lambda _: f)
    t = _draw(tmp_path, monkeypatch, dims=(), model_units='in'); ck = _checks(tmp_path); sizes = lambda k: {x['size'] for x in ck[k]}
    assert {'4', '1', '0.5', '0'} <= set(t) and not {'4.00', '1.00', '0.50', '0.00'} & set(t)
    assert sizes('decimals_not_given') == {'4', '1', '0.5'} and sizes('no_tolerance_row') == set()      # ISO 2768 reads a size by how large it is, not by its decimals
    assert 'does not say how many decimals' in capsys.readouterr().out
    t = _draw(tmp_path, monkeypatch, dims=(), model_units='in', shown_decimals=dict(unit='in', decimals=2)); ck = _checks(tmp_path)
    assert {'4.00', '1.00', '0.50'} <= set(t) and sizes('decimals_not_given') == sizes('no_tolerance_row') == set()


def test_typed_sizes_file_beside_the_step(tmp_path, capsys):
    import typed
    f = tmp_path / 'p.step'; f.write_text('STEP'); rows = [dict(size_mm=2.15, decimals=3, unit='mm'), dict(size_mm=3)]
    doc = dict(typed_sizes=rows, step_sha256=hashlib.sha256(b'STEP').hexdigest())
    (tmp_path / 'p.bom.json').write_text(json.dumps(doc))
    assert typed.load(dict(file=str(f))) == rows[:1] and typed.load(dict(file=str(f), typed_sizes=[])) == []
    (tmp_path / 'p.bom.json').write_text(json.dumps(dict(doc, shown_decimals=dict(unit='mm', decimals=2))))
    assert typed.shown(dict(file=str(f))) == dict(unit='mm', decimals=2) and typed.shown(dict(file=str(f), shown_decimals={})) == {}
    f.write_text('A NEWER STEP')
    assert typed.load(dict(file=str(f), pn='T')) == [] and 'was not written with this p.step' in capsys.readouterr().out
    (tmp_path / 'p.bom.json').write_text('{')
    assert typed.load(dict(file=str(f), pn='T')) == [] and "can't be read" in capsys.readouterr().out


def test_a_size_finer_than_the_block_gets_no_tolerance_and_is_listed(tmp_path, monkeypatch, capsys):
    p = Box(50, 30, 5) - Pos(5, 5, 0) * Cylinder(2.125, 10); f = str(tmp_path / 'q.step'); export_step(p, f)
    monkeypatch.setattr(f'{__name__}._plate', lambda _: f)
    t = _draw(tmp_path, monkeypatch, dims=())
    assert '⌀4.25 THRU' in t and _checks(tmp_path)['no_tolerance_row'] == []
    export_step(Box(50, 30, 5) - Pos(5, 5, 0) * Cylinder(.45 / 2, 10), f)      # ISO 2768-1 starts at 0.5 mm
    t = _draw(tmp_path, monkeypatch, dims=())
    assert '⌀0.45 THRU' in t and not any(dwg.added_tolerance(x) for x in t if '⌀' in x)
    assert _checks(tmp_path)['no_tolerance_row'] == [dict(sheet=1, size='0.45')] and 'they have no tolerance' in capsys.readouterr().out


def test_an_engineers_own_tolerance_prints_on_any_dimension(tmp_path, monkeypatch):
    """rule 58: tighter or looser, as typed; the checks list it."""
    lin = ('lin', 'top', P(17, 60), P(31.39, 60), 'h', 'above', dict(suffix=' ±.5'))
    t = _draw(tmp_path, monkeypatch, dims=[lin], ordinates=False, hole_text={('Z', 6.0): '⌀6.02 +.05/-.00 THRU'})
    assert '14.39 ±.5' in t and '2X ⌀6.02 +.05/-.00 THRU' in t
    ck = _checks(tmp_path)
    assert {x['text'] for x in ck['added_tolerances']} == {'14.39 ±.5', '2X ⌀6.02 +.05/-.00 THRU'}
    ck = (_draw(tmp_path, monkeypatch, dims=[lin]), _checks(tmp_path))[1]          # on ordinates it has no place: said, never lost
    assert ck['dims_made_ordinate'][0]['not_printed'] == ' ±.5'


@pytest.mark.parametrize('text', ['⌀5.0 +0.08/0 THRU', '⌀5 0/+0.08 THRU', '⌀5 -0/+0.08', '⌀5 \u22120/+0.08', '⌀5 +0.08\n0', '⌀5 +0,08/0', '⌀5 +-0.1', '⌀5 +/-.1', '⌀5 ±.1',
                                  '⌀5 +.003/-.000', '⌀5 +.2 THRU', '⌀5 0/-0.1', '4X ⌀5.0/5.1 THRU', '⌀5.0-5.1', '⌀5.1 MAX', '⌀5 H7 THRU', '⌀5g6', '40.5 TOP ±0.25', '⌀5 TOL .1',
                                  '⌀5 +0.1 mm', '⌀5 +0.1 THRU', '14 +1', '14 ±1 A', '14 +0.1/0 W', 'TOP ±.25 W', 'SLOT +.1 A', '5 ±.1 V-GROOVE', '5 +.1 V GROOVE', '5 +.1 VIEW A', '12 V, ⌀5 +0.08/0 THRU', '+12 V PIN ⌀5 +0.1'])
def test_a_tolerance_is_seen_however_it_is_typed(text):
    """rule 58: ST185-FB-117 rev F went out as READY with '⌀5.0 +0.08/0 THRU' on it, because a zero with no sign was not looked for."""
    assert dwg.added_tolerance(text)


@pytest.mark.parametrize('text', ['⌀5.5 THRU', '4X ⌀5.5 X 90°', '⌀6 THRU\n⌴ ⌀12 ↧4 FAR SIDE', '⌀.201 THRU\n1/4-20 UNC-2B THRU', '⌀4.2 THRU\nM5X0.8-6H THRU', '⌀5 M6', '2X R5 ↧6', '.59 B3 LEFT',
                                  '2026-12-27', 'A1 - A24: ⌀3 THRU', '1.5/2.5', 'SCALE 1:2', 'ASTM B187/B187M-26a', '.02 MAX. TYP.', 'K = .44, ASSUMED', '3-2.5 HIGH',
                                  'K-FAN 86 > Switched +12 V plug DT06-12SA (glove box) 4', '+12V', 'PIN 4 +12 VDC', '+3.3V', '+12/-12 V', '±15 V SUPPLY', 'FUSED +10 A', '+/-12 V',
                                  '-40 TO +85 °C', 'BATT + 10 AWG', 'B+ 12 V', '-1.5 V'])
def test_what_is_no_tolerance_is_left_alone(text):
    assert not dwg.added_tolerance(text)


def test_an_unsigned_zero_holds_the_drawing_until_a_person_accepts_it(tmp_path, monkeypatch):
    t = _draw(tmp_path, monkeypatch, dims=(), hole_text={('Z', 6.0): '⌀6.02 +0.08/0 THRU'}); ck = _checks(tmp_path)
    line = 'tolerance beside a size: 2X ⌀6.02 +0.08/0 THRU (sheet 1)'
    assert '2X ⌀6.02 +0.08/0 THRU' in t and line in [i['text'] for i in ck['open_items']] and not ck['ready']
    _draw(tmp_path, monkeypatch, dims=(), hole_text={('Z', 6.0): '⌀6.02 +0.08/0 THRU'}, accepted=[dict(item=line, by='TP', why='fit')])
    assert line not in [i['text'] for i in _checks(tmp_path)['open_items']]


def test_a_hole_says_nothing_about_what_goes_in_it(tmp_path, monkeypatch):
    """rule 86b: M4, M5 and M6 tap drill sizes, a press-in nut's hole: each is a hole of its size."""
    p = Box(120, 40, 3)
    for i, d in enumerate((3.3, 4.2, 5.0, 5.41, 6.8)):
        p -= Pos(-40 + 20 * i, 0, 0) * Cylinder(d / 2, 10)
    f = str(tmp_path / 'h.step'); export_step(p, f); monkeypatch.setattr(f'{__name__}._plate', lambda _: f)
    t = _draw(tmp_path, monkeypatch, dims=())
    assert sorted(x for x in t if '⌀' in x) == [f'⌀{d} THRU' for d in ('3.3', '4.2', '5', '5.41', '6.8')]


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


def test_inch_weldment(tmp_path, monkeypatch):
    """rules 50a, 88: sizes and cut lengths as modeled; a weld leg or root gap given in mm keeps 3 places."""
    t = _weldment(tmp_path, monkeypatch, 'in')
    assert {'6', '5'} <= set(t) and not {'6.0', '6.00', '6.000'} & set(t)
    three = [x for x in t if re.fullmatch(r'\d*\.\d{3}', x)]
    assert three == ['0.063'], three                                              # the root gap only
    assert 'z0.125' in t and 'z0.13' not in t and '3 x 1 (2)' in t
    assert any('ISO 13920-A' in x for x in t)


def test_metric_weldment(tmp_path, monkeypatch):
    t = _weldment(tmp_path, monkeypatch, 'mm')
    assert '152.4' in t and 'z3.175' in t and '1.6' in t


def _sheet_metal(tmp_path, units, **kw):
    """the printed words of the sample bracket's two sheets, with the engine's own hole callouts and ordinates on sheet 1."""
    sys.path.insert(0, os.path.join(HERE, '..', 'examples', 'sheetmetal'))
    import fitz
    import make_sample
    s = make_sample.sm101_spec(str(tmp_path)); s.update(model_units=units, hole_callouts=True, ordinates=True, **kw)
    part.make_part(s, str(tmp_path / 's.pdf'))
    return [p.get_text() for p in fitz.open(str(tmp_path / 's.pdf'))]


@pytest.mark.parametrize('units, blank, holes, table', [
    ('in', ('6.78', '3.89'), ('4× ⌀0.201 THRU', '4× ⌀0.266 THRU', '⌀0.375 THRU'), ('R0.071', '0.149', '0.113')),
    ('mm', ('172.1', '98.7'), ('⌀9.525 THRU',), ('R1.80', '3.79', '2.86'))])
def test_sheet_metal_prints_like_the_other_drawings(tmp_path, units, blank, holes, table):
    """a blank unfolded here prints the normal decimals across a bend; the bend allowance and deduction are worked out here: 3 places in inches, 2 in mm."""
    s1, s2 = _sheet_metal(tmp_path, units)
    assert all(b in s2.split('\n') for b in blank) and 'BLANK' not in s2 and all(h in s2 for h in holes) and '⌀' not in s1, s2        # the holes are sized on the flat pattern only (rule 81)
    assert all(t in s2.split('\n') for t in table) and f'ALL BENDS 90°, {table[0]} INSIDE' in s1.replace('\n', ' ')


def test_press_in_hardware_is_not_drawn_on_a_part(tmp_path, capsys):
    """rule 86b: an old spec's hardware list prints nothing and stops nothing."""
    import make_sample
    s = make_sample.sm101_spec(str(tmp_path)); s['sheet_metal']['hardware'] = [dict(pn='XN-10', desc='nut', hole=5.1, hole_tol=(.08, 0))]
    part.make_part(s, str(tmp_path / 's.pdf'))
    import fitz
    t = ' '.join(p.get_text() for p in fitz.open(str(tmp_path / 's.pdf')))
    assert not any(w in t for w in ('XN-10', 'HARDWARE', '+0.08', 'H1')) and "'hardware' is not used any more" in capsys.readouterr().out


def test_two_flat_pattern_locations_that_print_alike_are_one_line():
    import sheetmetal as SM
    dwg.set_units('in')
    import cutouts
    from build123d import Box, Cylinder, Pos
    f = (Pos(38.1, 25.4, 0) * Box(76.2, 50.8, 1) - Pos(25.4, 10, 0) * Cylinder(2, 5) - Pos(25.4 + 1e-6, 40, 0) * Cylinder(2, 5)).solids()[0]
    across, _ = SM.flat_ordinates(cutouts.top(f), f.bounding_box(), [], dwg.View(f, 'top', 1.0), 1.0)
    assert [r['text'] for r in across] == ['0', '1', '3']


# ---------------------------------------------------------------- rounded once, from the model's own value (Spark Robotic report, 2026-12-24)
def test_flat_pattern_values_are_not_rounded_before_they_print():
    """143.0469 went to 143.05 and then to 143.1; every value of the flat pattern now reaches the printer as it is."""
    import sheetmetal as SM
    b = [dict(id='B3', p0=(113.0469, 110.0), p1=(143.0469, 80.0)), dict(id='B1', p0=(20.0449, 0.0), p1=(20.0449, 50.0))]
    x, _ = SM.bend_ordinates(b)
    assert [(dwg.dlen(v, u='mm'), n) for v, n in x] == [('20.0', 'B1'), ('113.0', 'B3 LEFT'), ('143.0', 'B3 RIGHT')]


def _blank(units):
    """texts of a flat pattern sheet drawn straight from a blank whose sizes all sit just under a half."""
    import sheetmetal as SM
    k = 25.4 if units == 'in' else 1.0
    n = (3.23493, 2.23493, 0.73493, 0.23493) if units == 'in' else (100.0469, 60.0469, 20.0469, 6.0469)
    W, H, at, d = (q * k for q in n)
    f = Pos(W / 2, H / 2, .75) * Box(W, H, 1.5) - Pos(at, at, .75) * Cylinder(d / 2, 5)
    f -= Pos(W - at / 2, H - at / 2, .75) * Box(at, at, 5)                        # a notch, so an inside corner prints too
    sh = dwg.Sheet(); dwg.set_units(units); g = dict(SM.gauge('steel', 16))
    bends = [dict(id='B1', angle=90.0, dir='UP', p0=(W / 2 + .001, 0.0), p1=(W / 2 + .001, H))]
    SM.flat_pattern_sheet(sh, f, bends, g, 1.80496, dict(pn='T', title='T'), 2, 2, {'_flat_side': 'same'}, units)
    return [str(it[3]) for it in sh.items if it[0] == 'tx']


@pytest.mark.parametrize('units, want, wrong', [
    ('mm', ('| 100.0 |', '| 60.0 |', '⌀6.0 THRU', '20.0', '80 |', '40 |', 'R1.80'), ('100.1', '60.1', '20.1', '6.1')),
    ('in', ('| 3.23 |', '| 2.23 |', '⌀0.23 THRU', '0.73', '2.5 |', '1.5 |', 'R0.071'), ('3.24', '2.24', '0.74', '0.24'))])
def test_a_blank_just_under_a_half(units, want, wrong):
    t = _blank(units); s = ' | '.join(t)
    assert all(w in s for w in want), s
    assert not any(re.search(r'(?<![\d.])' + re.escape(w) + r'(?!\d)', s) for w in wrong), s


@pytest.mark.parametrize('units', ['mm', 'in'])
def test_a_machined_plate_just_under_a_half(tmp_path, monkeypatch, units):
    """the engine's own ordinates, hole callout and corner radius: worked-out sizes, rounded once to the normal places."""
    from build123d import Axis, fillet
    k = 25.4 if units == 'in' else 1.0
    n = dict(mm=(100, 60, 20.0469, 30.0469, 6.04993, 5.04993), **{'in': (4, 3, .73493, 1.23493, .23493, .23493)})[units]
    W, H, x, y, d, r = (q * k for q in n)
    p = Pos(W / 2, H / 2, 5) * Box(W, H, 10); p = fillet(p.edges().filter_by(Axis.Z).sort_by(Axis.X)[-1:], r)
    p -= Pos(x, y, 5) * Cylinder(d / 2, 20)
    f = str(tmp_path / 'p.step'); export_step(p, f); real = part.render; sheets = []
    monkeypatch.setattr(part, 'render', lambda s, *a, **kw: (sheets.extend(s), real(s, *a, **kw))[1])
    part.make_part(dict(file=f, pn='T-1', title='PLATE', material='6061-T6 ALUMINUM', process='machined', process_confirmed=True,
                        model_units=units, units=units, drawn='TT', ordinates=True), str(tmp_path / 'a.pdf'))
    t = [str(it[3]) for it in sheets[0].items if it[0] == 'tx']
    want = dict(mm=('20.0', '30.0', '⌀6.0 THRU', 'R5.0'), **{'in': ('0.73', '1.23', '⌀0.23 THRU', 'R0.23')})[units]
    assert all(any(q == x or x.startswith(q + ' ') for x in t) for q in want), (want, t)


# ---------------------------------------------------------------- a blank's sizes across a bend are worked out, not modeled
def _flat_words(tmp_path, units, **sm):
    """the words of the sample bracket's flat pattern."""
    import fitz
    import make_sample
    s = make_sample.sm101_spec(str(tmp_path)); s.update(model_units=units, add_zeros=sm.pop('add_zeros', [])); s['sheet_metal'].update(sm)
    part.make_part(s, str(tmp_path / 's.pdf'))
    return [re.sub(r'^\d+[X×] (?=[\d.]+$)', '', w) for w in fitz.open(str(tmp_path / 's.pdf'))[1].get_text().split('\n')]      # a place two holes share prints its count first (rule 62b)


def test_a_size_across_a_bend_prints_the_normal_decimals(tmp_path):
    """its number comes from the bend allowance and so from K, here an assumed one: 2.1375 was luck, not the model (rule 50a)."""
    t = _flat_words(tmp_path, 'in')
    assert {'2.14', '2.25', '2.39', '3.39', '4.64', '6.28', '6.78', '3.49', '3.89'} <= set(t), t          # across a bend
    assert {'0.5', '0.75', '2', '3', '2.8392'} <= set(t), t                               # beside it: the model's own
    assert not [w for w in t if re.search(r'[1-9]\.\d{3,}', w) and w != '2.8392'], t


def test_a_supplied_blank_keeps_its_own_numbers(tmp_path):
    import geom
    import unfold
    r = unfold.unfold(geom.bracket(), .4)
    t = _flat_words(tmp_path, 'in', flat=r.flat, bends=r.bends)
    assert {'2.1375', '3.8875', '6.775'} <= set(t) and not any('BLANK' in w for w in t), t


def test_decimals_added_across_a_bend_are_the_blanks_own(tmp_path):
    t = _flat_words(tmp_path, 'in', add_zeros=[{'size': '2.138', 'axis': 'X'}])
    assert '2.138' in t and '4.64' in t


def test_a_part_number_in_the_bom_is_no_tolerance():
    """ST185-FB-100L: the row of ST185-FB-115/-116 was held as 115 with a tolerance. A tolerance in the row's other words still is one."""
    import asm
    sh = dwg.Sheet()
    its = [dict(item=1, qty=1, pn='ST185-FB-115/-116', desc='STRIPS', mfr='X-20/-21', mat=''), dict(item=2, qty=1, pn='P-2', desc='PIN ⌀5 ±.1', mat='')]
    asm.bom_table(sh, its, 400, 250)
    words = [str(it[3]) for it in sh.items if it[0] == 'tx']
    assert any('/-116' in w for w in words) and [x['text'] for x in dwg.size_checks([sh])['added_tolerances']] == ['PIN ⌀5 ±.1 (NOT SHOWN)']
    sh.txt(50, 50, '5 0/-.1')
    assert len(dwg.size_checks([sh])['added_tolerances']) == 2
