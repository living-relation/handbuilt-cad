"""Title block and tolerance block (DRAWING-RULES 43): inches by default, inch tolerance rows match their decimals,
angles ±1°; metric sheets say ISO 2768-m (machined, assemblies) or -c (printed); no surface-finish line; a spec 'tol'
in other units than the sheet's is an error; SOURCE is the model file name only; DRAWN BY, no PROJECTION word,
part number bold, one value size."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402


def _texts(sh):
    return [it for it in sh.items if it[0] == 'tx']


def _frame(**kw):
    sh = dwg.Sheet()
    info = dict(dict(title='BRACKET', pn='HB-100', material='6061-T6', scale='1:1', source='bracket.step',
                     rev='A', project='PROJ', drawn='DG'), **kw)
    dwg.frame(sh, info, 1, 1)
    return sh


def test_inch_block_is_the_default():
    t = dwg.tol_block()
    assert dwg.DEFAULT_TOL == dwg.tol_block('in')
    assert t.startswith('DIMENSIONS ARE IN INCHES\nTOLERANCES:')
    for row in ('.X    ±.1', '.XX   ±.01', '.XXX  ±.005', 'ANGLES ±1°', 'INTERPRET PER ASME Y14.5-2018'):
        assert row in t
    assert 'SURFACE' not in t and '±0.5' not in t


def test_metric_block_is_iso_2768_by_process():
    """DRAWING-RULES 43: metric sheets cite ISO 2768-1 and print the class's rows (the owner, 2026-12-17)."""
    m = dwg.tol_block('mm')
    assert m.split('\n') == [
        'DIMENSIONS ARE IN MILLIMETERS',
        'GENERAL TOLERANCES ISO 2768-m:',
        '  0.5-3 ±0.1  >3-6 ±0.1  >6-30 ±0.2',
        '  >30-120 ±0.3  >120-400 ±0.5  >400-1000 ±0.8',
        "ANGLES: ≤10 ±1°  >10-50 ±30'  >50-120 ±20'",
        "  >120-400 ±10'  >400 ±5'",
        'RADII, CHAMFERS: 0.5-3 ±0.2  >3-6 ±0.5  >6 ±1.0',
        'INTERPRET PER ASME Y14.5-2018']
    assert dwg.tol_block('mm', 'machined') == m and dwg.tol_block('mm', 'assembly') == m
    c = dwg.tol_block('mm', 'printed')
    for row in ('GENERAL TOLERANCES ISO 2768-c:', '>6-30 ±0.5', '>120-400 ±1.2', '>400-1000 ±2.0', "≤10 ±1°30'",
                ">10-50 ±1°", ">400 ±10'", 'RADII, CHAMFERS: 0.5-3 ±0.4  >3-6 ±1.0  >6 ±2.0'):
        assert row in c
    for gone in ('X.X', '±0.05', '±0.005', 'SURFACE', 'Ra'):  # no decimal-place rows, no finish line
        assert gone not in m
    assert dwg.tol_block('in', 'printed') == dwg.tol_block('in')   # inch block does not depend on process


def test_metric_block_fits_its_box():
    sh = _frame(units='mm', process='printed')
    tol = [it for it in sh.items if it[0] == 'tx' and str(it[3]).startswith('DIMENSIONS ARE IN')][0]
    x0, y0, x1, y1 = dwg._text_box(tol)
    bx0, by0, bx1, by1 = dwg.tol_block_rect()
    assert bx0 <= x0 and x1 <= bx1 and by0 <= y0 and y1 <= by1


def test_approved_by_beside_drawn_by():
    """DRAWING-RULES 43: APPROVED BY is always there, blank unless the spec names an approver."""
    labels = [it[3] for it in _texts(_frame())]
    assert 'DRAWN BY' in labels and 'APPROVED BY' in labels
    assert 'JS' in [it[3] for it in _texts(_frame(approved='JS'))]


def test_tol_in_other_units_is_an_error():
    with pytest.raises(dwg.TolUnitsMismatch):
        dwg.check_tol(dwg.tol_block('mm'), 'in')
    with pytest.raises(dwg.TolUnitsMismatch):
        dwg.check_tol(dwg.tol_block('in'), 'mm')
    with pytest.raises(dwg.TolUnitsMismatch):
        dwg.check_tol('GENERAL TOLERANCES ISO 2768-f', 'in')
    with pytest.raises(dwg.TolUnitsMismatch):
        _frame(tol='DIMENSIONS ARE IN MILLIMETERS')          # inch sheet, mm block: never printed
    assert dwg.check_tol(dwg.tol_block('in'), 'in') == dwg.tol_block('in')
    assert dwg.check_tol('ALL DIMS ±.010', 'mm') == 'ALL DIMS ±.010'     # names no units: allowed
    assert dwg.check_tol(None, 'mm') is None


def test_source_is_file_name_only():
    assert dwg.source_name('C:\\jobs\\st185\\bracket rev B.step') == 'bracket rev B.step'
    assert dwg.source_name('/srv/jobs/job/bracket.STEP') == 'bracket.STEP'
    assert dwg.source_name('') == '' and dwg.source_name(None) == ''
    for bad in ('bracket.step from Fusion', 'Fusion model', 'see PDM'):
        with pytest.raises(dwg.BadSource):
            dwg.source_name(bad)
    vals = {t[3] for t in _texts(_frame(source='/x/y/bracket.step'))}
    assert 'bracket.step' in vals and '/x/y/bracket.step' not in vals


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
    assert dwg.tol_block('mm') in vals
    vals = {t[3] for t in _texts(_frame(units='mm', process='printed'))}
    assert dwg.tol_block('mm', 'printed') in vals


def test_dlen_converts_mm_values():
    assert dwg.dlen(25.4, u='in') == '1.000'
    assert dwg.dlen(6.35, u='in') == '.250'
    assert dwg.dlen(50, u='mm') == '50.0'                    # at least one decimal
    assert dwg.dlen(12.5, u='mm') == '12.5'
    assert dwg.dlen(3.3, 2, u='mm') == '3.3'
    assert dwg.units_key(None) == 'in' and dwg.units_key('millimeters') == 'mm'


# ---- sheets 2+: one continuation strip (DRAWING-RULES 98, the owner 2026-12-21 option B) ----

def _later(**kw):
    sh = dwg.Sheet()
    info = dict(dict(title='BRACKET', pn='HB-100', material='6061-T6', scale='1:2', source='bracket.step',
                     rev='B', project='PROJ', drawn='DG', approved='XY', date='2026-12-21'), **kw)
    dwg.frame(sh, info, 2, 3)
    return sh


def test_later_sheet_strip_has_the_asme_minimum_plus_rev_and_units():
    vals = [it[3] for it in _texts(_later())]
    for label in ('PART / DWG NO.', 'REV', 'SIZE', 'SCALE', 'UNITS', 'SHEET', 'COMPANY / PROJECT',
                  'UNLESS OTHERWISE SPECIFIED'):
        assert label in vals
    for v in ('HB-100', 'B', '1:2', 'PROJ', '2 OF 3', 'TOLERANCES + NOTES: SEE SHEET 1', dwg.units_label(None)):
        assert v in vals


def test_later_sheet_drops_sheet_one_only_boxes():
    vals = [it[3] for it in _texts(_later())]
    for gone in ('TITLE', 'BRACKET', 'MATERIAL', '6061-T6', 'SOURCE', 'bracket.step', '3RD ANGLE', 'DATE',
                 '2026-12-21', 'DRAWN BY', 'APPROVED BY', 'UNLESS OTHERWISE SPECIFIED:'):
        assert gone not in vals
    assert not any(str(v).startswith('DIMENSIONS ARE IN') for v in vals)   # no tolerance rows


def test_later_sheet_strip_is_thin_and_spans_both_blocks():
    x0, y0, x1, y1 = dwg.cont_block_rect()
    assert y1 - y0 == dwg.CONT_H == 10.0
    assert x1 - x0 == dwg.TB_W + dwg.TOL_W == sum(w for _, w in dwg.CONT_COLS)
    assert (x0, y0) == (dwg.tol_block_rect()[0], dwg.FRAME_M) and x1 == dwg.title_block_rect()[2]
    sh = _later()
    assert sh.keepout == [('title block', dwg.cont_block_rect())]
    assert dwg.view_floor(2) == dwg.FRAME_M + 14 and dwg.view_floor(1) == dwg.FRAME_M + dwg.TB_H + 4
    # every strip text stays inside the strip
    for it in _texts(sh):
        if dwg.FRAME_M <= it[2] < 30 and x0 < it[1] < x1:
            assert y0 <= it[2] <= y1


def test_sheet_one_keeps_the_full_block():
    sh = _frame()
    vals = [it[3] for it in _texts(sh)]
    for label in ('TITLE', 'MATERIAL', 'SOURCE', '3RD ANGLE', 'DRAWN BY', 'APPROVED BY', 'UNLESS OTHERWISE SPECIFIED:'):
        assert label in vals
    assert [n for n, _ in sh.keepout] == ['title block', 'tolerance block']
