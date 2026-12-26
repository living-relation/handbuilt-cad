"""The engineer adds zeros to any one dimension on the drawing, and nothing else (DRAWING-RULES 50c)."""
import os
import re
import sys

import pytest
from build123d import Axis, Box, Compound, Cylinder, Pos, chamfer, export_step, fillet

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'drawing')); sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'examples', 'sheetmetal'))
import asm  # noqa: E402
import dwg  # noqa: E402
import test_model_decimals as M  # noqa: E402
import typed  # noqa: E402

Refused = dwg.SizeNotTheModels


def _block(tmp_path):
    """100 x 60 x 20: two R5 corners, a 2 mm chamfer, two 6 mm holes and a counterbored blind 8 mm one, 12 deep."""
    p = Pos(50, 30, 10) * Box(100, 60, 20)
    p = fillet(p.edges().filter_by(Axis.Z).sort_by(Axis.X)[:2], 5)
    p = chamfer(p.faces().sort_by(Axis.Z)[-1].edges().sort_by(Axis.X)[-1], 2)
    for x in (20, 40):
        p -= Pos(x, 15, 10) * Cylinder(3, 40)
    p -= Pos(70, 35, 14) * Cylinder(4, 12); p -= Pos(70, 35, 18.5) * Cylinder(7, 3)
    f = str(tmp_path / 'b.step'); export_step(p, f)
    return f


def block(tmp_path, monkeypatch, rows=(), **kw):
    monkeypatch.setattr(M, '_plate', _block); kw.setdefault('dims', [])
    return M._draw(tmp_path, monkeypatch, add_zeros=list(rows), **kw)


def has(texts, number):
    """the printed texts with this very number in them, tolerance block left out."""
    return [t for t in texts if 'TOLERANCES' not in t and re.search(r'(?<![\d.])' + re.escape(number) + r'(?![\d.])', t)]


B = lambda x, y, z=20: (x - 50, y - 30, z)
TABLE = ('htable', 'top', B(0, 0), [('A1', B(20, 15), None, '⌀6.0 THRU'), ('A2', B(40, 15), None, '⌀6.0 THRU')], dict(at=(190, 266)))
ORD = ('ord', 'top', 'u', 'above', B(0, 60), [(B(70, 35), 'BORE')])
ANG = ('ang', 'front', (-50, -30, 0), (50, -30, 0), (-50, -30, 20), {'r': 10})
DETAIL = dict(label='C', parent='front', center=(48, -30, 18), radius=6, scale=2, at=(330, 120), dims=[('h', (48, -30, 20), (50, -30, 18), 'h', 12)])
LIN = dict(ordinates=False, dims=[('lin', 'top', B(20, 15), B(40, 15), 'h', 'below', {'name': 'PITCH'})])


# ---------------------------------------------------------------- every kind, one dimension at a time
@pytest.mark.parametrize('row, kw, text', [
    ({'size': '20.00', 'view': 'top', 'axis': 'X'}, {}, '20.00'),                       # the engine's own ordinates
    ({'size': '100.00', 'view': 'front'}, {}, '100.00'),                                 # an overall size
    ({'size': '60.00', 'view': 'right'}, dict(ordinates=False), '60.00'),                # the same, as a plain dimension
    ({'size': '70.00', 'name': 'BORE'}, dict(dims=[ORD]), '70.00 BORE'),
    ({'size': '40.00', 'name': 'A2'}, dict(dims=[TABLE]), '40.00'),                      # a hole table place
    ({'size': '20.00', 'name': 'PITCH'}, LIN, '20.00'),
    ({'size': '2.00', 'view': 'C'}, dict(details=[DETAIL]), '2.00'),                     # a detail's own dimension
    ('⌀6.00', {}, '2X ⌀6.00 THRU'), ('⌀14.00', {}, '⌀8 ↧12\n⌴ ⌀14.00 ↧3'), ('↧12.00', {}, '⌀8 ↧12.00\n⌴ ⌀14 ↧3'),
    ({'size': '⌀6.00', 'at': B(40, 15)}, {}, '⌀6.00 THRU'),                              # one hole of two
    ('R5.00', {}, '2X R5.00'), ({'size': '2.00', 'name': 'chamfer'}, {}, '2.00 X 45°'), ('45.0°', {}, '2 X 45.0°'),
    ({'size': '90.0°', 'view': 'front'}, dict(dims=[ANG]), '90.0°')])
def test_zeros_go_on_one_dimension(tmp_path, monkeypatch, row, kw, text):
    before = block(tmp_path, monkeypatch, **kw); after = block(tmp_path, monkeypatch, [row], **kw)
    assert text in after and text not in before
    size = row if isinstance(row, str) else row['size']
    assert len(has(after, size.strip('⌀R↧°'))) == 1, after                              # that one and no other


def test_without_words_every_equal_size_of_that_kind_gets_them(tmp_path, monkeypatch):
    t = block(tmp_path, monkeypatch, ['20.00', '⌀6.00'])
    assert len(has(t, '20.00')) == 2 and not has(t, '20')                             # across the top view, and the height
    assert '2X ⌀6.00 THRU' in t


@pytest.mark.parametrize('row, text', [
    ('⌀.2010', '⌀.2010 THRU'), ('R.0710', 'R.0710'), ({'size': '3.888', 'name': 'blank'}, 'BLANK 6.78 x 3.888'),
    ({'size': '3.000', 'axis': 'Y', 'view': 'flat pattern'}, ' 3.000 '), ({'size': '90.0°', 'view': 'bend table'}, 'ALL BENDS 90.0°')])
def test_a_flat_pattern(tmp_path, row, text):
    t = ' '.join(M._sheet_metal(tmp_path, 'in', add_zeros=[row])).replace('\n', ' ')
    assert text in t, t


def test_a_weldment_and_its_cut_list(tmp_path, monkeypatch):
    t = M._weldment(tmp_path, monkeypatch, 'in', add_zeros=[{'size': '6.000', 'view': 'front'}])
    assert '6.000' in t
    with pytest.raises(Refused, match="the model's size is 6, not 6.1"):
        s = dict(dims=[('h', 'front', (-76.2, 0, 0), (76.2, 0, 0), -14, '6.1')]); M._weldment(tmp_path, monkeypatch, 'in', **s)


def test_an_assembly(tmp_path):
    f = str(tmp_path / 'a.step'); export_step(Compound(children=[Box(40, 30, 20)]), f)
    s = Box(40, 30, 20)
    spec = dict(pn='A-1', title='ASSY', units='mm', drawn='TT', items=[dict(item=1, qty=1, pn='P-1', desc='BLOCK', shapes=[s])], add_zeros=[{'size': '40.00', 'view': 'front'}])
    got = []; real = asm.render
    try:
        asm.render = lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1]
        asm.make_assembly(spec, str(tmp_path / 'a.pdf'))
    finally:
        asm.render = real
    assert '(40.00)' in [str(it[3]) for sh in got for it in sh.items if it[0] == 'tx']


# ---------------------------------------------------------------- the tolerance row follows the decimals
def test_the_tolerance_row_is_the_printed_decimals(tmp_path, monkeypatch):
    block(tmp_path, monkeypatch, ['⌀6.00']); assert M._checks(tmp_path)['no_tolerance_row'] == []
    block(tmp_path, monkeypatch, ['⌀6.000']); assert M._checks(tmp_path)['no_tolerance_row'] == [dict(sheet=1, size='6.000')]


# ---------------------------------------------------------------- nothing but zeros
@pytest.mark.parametrize('row, why', [
    ('⌀6.01', "model's size is ⌀6"), ('⌀5.9', "model's size is ⌀6"), ('⌀33.00', 'no dimension'),
    ({'size': '⌀6.00', 'at': B(70, 35)}, 'where the request says'), ({'size': '20.00', 'view': 'back'}, 'where the request says')])
def test_a_request_that_is_not_the_models_size_makes_no_drawing(tmp_path, monkeypatch, row, why):
    with pytest.raises(Refused, match=why):
        block(tmp_path, monkeypatch, [row])
    assert not (tmp_path / 'a.pdf').exists()


def test_a_zero_the_model_shows_is_never_taken_away(tmp_path, monkeypatch):
    with pytest.raises(Refused, match="can't be taken away"):
        block(tmp_path, monkeypatch, ['⌀6'], shown_decimals=dict(unit='mm', decimals=1))


@pytest.mark.parametrize('row', [{'size': 6.0}, 6.0, '6.0 mm', {'size': '6.00', 'sheet': 2}])
def test_a_request_that_can_not_be_read_is_said(tmp_path, monkeypatch, row):
    with pytest.raises(ValueError, match='write the size in quotes'):
        block(tmp_path, monkeypatch, [row])


def test_a_worked_out_size_never_gets_a_false_zero():
    dwg.set_units('mm'); x = 143.04698
    for text, want in (('143.05', '143.05'), ('143.047', '143.047'), ('143.00', '143.0'), ('143.050', '143.0')):
        with dwg.printed_sizes((), typed.added(dict(add_zeros=[text]))):
            assert dwg.dlen(x) == want
    assert dwg.dlen(x) == '143.0' and not dwg.ADDED


@pytest.mark.parametrize('kw, bad', [
    (dict(hole_text={('Z', 6.0): '⌀6.1 THRU'}), '⌀6.1'), (dict(hole_text={('Z', 8.0): '⌀8.0 ↧12.0\n⌴ ⌀14.5 ↧3.0'}), '⌀14.5'),
    (dict(hole_text={('Z', 8.0): '⌀8.0 ↧11.5'}), '↧11.5'), (dict(radius_text={5.0: 'R4.5'}), 'R4.5'),
    (dict(dims=[(*TABLE[:3], [('A1', B(20, 15), None, '⌀6.5 THRU')], TABLE[4])]), '⌀6.5'),
    (dict(dims=[('note', 'top', B(20, 15), '⌀7.0 THRU', -20, 10)]), '⌀7.0'),
    (dict(dims=[(*ANG[:5], {'text': '89.5°'})]), '89.5°'), (dict(details=[dict(DETAIL, dims=[(*DETAIL['dims'][0], '2.1')])]), '2.1'),
    (dict(ordinates=False, dims=[(*LIN['dims'][0][:6], {'text': '20.05'})]), '20.05')])
def test_a_typed_size_that_changes_the_models_makes_no_drawing(tmp_path, monkeypatch, kw, bad):
    with pytest.raises(Refused, match=re.escape(f'not {bad}')):
        block(tmp_path, monkeypatch, **kw)


# ---------------------------------------------------------------- the engineer's own words still print
def test_typed_tolerances_notes_and_zeros_print(tmp_path, monkeypatch):
    t = block(tmp_path, monkeypatch, hole_text={('Z', 6.0): '⌀6.000 +.012/-.000 THRU, REAM', ('Z', 8.0): 'M10X1.5 ↧9.0, 4X ON ⌀50.0 B.C.'},
              radius_text={5.0: 'R5.00 ±.05'}, ordinates=False, dims=[(*LIN['dims'][0][:6], {'text': '20.05/19.95'})])
    assert {'2X ⌀6.000 +.012/-.000 THRU, REAM', '2X R5.00 ±.05', '20.05/19.95'} <= set(t)


@pytest.mark.parametrize('text, sizes, sign, bad', [
    ('2.15', [2.15], '', None), ('2.150', [2.15], '', None), ('2.2', [2.15], '', '2.2'), ('2.1', [2.15], '', '2.1'), ('10', [10], '', None),
    ('4X 10.00 ±.05', [10], '', None), ('4X M5', [10], '', None), ('1.5 X 45°', [1.5], '', None), ('10.2 MAX', [10], '', None), ('9.8 MAX', [10], '', '9.8'),
    ('⌀9.98/10.02', [10], '⌀', None), ('⌀10.02/10.04', [10], '⌀', '10.02'), ('70.711', [70.7107], '', None), ('70.710', [70.7107], '', '70.710'),
    ('22.62°', [22.6199], '°', None), ('22.5° TYP', [22.6199], '°', '22.5')])
def test_what_counts_as_the_models_own(text, sizes, sign, bad):
    dwg.set_units('mm'); assert dwg.typed_differs(text, sizes, sign) == bad


def test_inch_words_and_fractions():
    dwg.set_units('in')
    try:
        ok = lambda t, mm: dwg.typed_differs(t, [mm]) is None
        assert ok('.500', 12.7) and ok('0.50', 12.7) and ok('3/16', 4.7625) and ok('1 1/2 REF', 38.1) and ok('.1875', 4.7625)
        assert not ok('.19', 4.7625) and not ok('1/4', 4.7625) and not ok('.501', 12.7)
    finally:
        dwg.set_units('mm')


def test_a_cutouts_typed_words():
    import cutouts
    c = cutouts.Cut.__new__(cutouts.Cut); c.sizes = [6.5, 20.0, 13.5]; c.corner = None; dwg.set_units('mm')
    with dwg.printed_sizes():
        for t in ('SLOT 6.50 X 20.0 THRU', '2X SLOT 6.5 ±.1 X 13.5 CTRS', 'SLOT, SEE NOTE 2'):
            cutouts._check(c, t)
        assert not dwg.WRONG
        cutouts._check(c, 'SLOT 6.6 X 20.0 THRU'); assert list(dwg.WRONG) == [('SLOT 6.6 X 20.0 THRU', '6.6')]
