"""Title block and tolerance block (DRAWING-RULES 43): inches by default, tolerance rows match their decimals,
angles ±1°, no surface-finish line, DRAWN BY, no PROJECTION word, part number bold, one value size."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402


def _texts(sh):
    return [it for it in sh.items if it[0] == 'tx']


def _frame(**kw):
    sh = dwg.Sheet()
    info = dict(title='BRACKET', pn='HB-100', material='6061-T6', scale='1:1', source='bracket.step',
                rev='A', project='PROJ', drawn='DG', **kw)
    dwg.frame(sh, info, 1, 1)
    return sh


def test_inch_block_is_the_default():
    t = dwg.tol_block()
    assert dwg.DEFAULT_TOL == dwg.tol_block('in')
    assert t.startswith('DIMENSIONS ARE IN INCHES\nTOLERANCES:')
    for row in ('.X    ±.1', '.XX   ±.01', '.XXX  ±.005', 'ANGLES ±1°', 'INTERPRET PER ASME Y14.5-2018'):
        assert row in t
    assert 'SURFACE' not in t and '±0.5' not in t


def test_metric_block_has_no_whole_number_row():
    t = dwg.tol_block('mm')
    assert t.startswith('DIMENSIONS ARE IN MILLIMETERS')
    for row in ('X.X   ±0.2', 'X.XX  ±0.05', 'X.XXX ±0.005', 'ANGLES ±1°'):
        assert row in t
    assert '\n  X ' not in t and 'SURFACE' not in t


def test_title_block_labels_units_and_bold():
    txt = _texts(_frame())
    vals = {t[3]: t for t in txt}
    assert 'DRAWN BY' in vals and 'DRAWN' not in vals
    assert not any('PROJECTION' in t[3] for t in txt) and '3RD ANGLE' in vals
    assert vals['inches'][4] == dwg.VALUE_H                   # UNITS box reads "inches"
    assert vals['HB-100'][8] is True                          # part number always bold
    assert vals['bracket.step'][4] < dwg.VALUE_H              # source file name smaller
    tol = [t for t in txt if t[3].startswith('DIMENSIONS ARE IN')]
    assert tol and tol[0][3] == dwg.tol_block('in')
    for v in ('1:1', 'DG', '6061-T6', 'PROJ', '1 OF 1'):      # one standard value size
        assert vals[v][4] == dwg.VALUE_H, v


def test_metric_title_block_says_mm():
    vals = {t[3]: t for t in _texts(_frame(units='mm'))}
    assert 'mm' in vals and 'inches' not in vals
    assert any(k.startswith('DIMENSIONS ARE IN MILLIMETERS') for k in vals)


def test_dlen_converts_mm_values():
    assert dwg.dlen(25.4, u='in') == '1.000'
    assert dwg.dlen(6.35, u='in') == '.250'
    assert dwg.dlen(50, u='mm') == '50.0'                    # never a whole number: no whole-number tolerance row
    assert dwg.dlen(12.5, u='mm') == '12.5'
    assert dwg.dlen(3.3, 2, u='mm') == '3.3'
    assert dwg.units_key(None) == 'in' and dwg.units_key('millimeters') == 'mm'
