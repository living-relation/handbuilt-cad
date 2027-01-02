"""Title block and tolerance block (DRAWING-RULES 43): units follow the model (blank and a warning when unreadable, never
assumed), the block names an ISO class with its numbers by size, angles ±1° (DRAWING-RULES 58); no surface-finish line; a spec 'tol' in other units than the sheet's is an error; SOURCE is the model file
name only; the top row is the company (logo picture or name), no project; DESCRIPTION without the part number; DRAWN BY,
no PROJECTION word, third angle by default and first on request, part number bold, one value size."""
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
                     rev='A', company='ACME', drawn='DG', units='in'), **kw)
    dwg.frame(sh, info, 1, 1)
    return sh


def test_inch_block():
    t = dwg.tol_block('in')
    assert dwg.DEFAULT_TOL == dwg.tol_block('in')
    assert t.startswith('DIMENSIONS ARE IN INCHES\nSIZES AND DISTANCES, CONVERTED FROM ISO 2768-m:')
    for row in ('0.020 TO 0.236 ±0.003', 'TO 4.724 ±0.011', 'ANGLES ±1°', 'TOLERANCING ISO 8015'):
        assert row in t
    assert 'SURFACE' not in t and '±0.5' not in t


def test_metric_block_is_the_iso_block():
    """DRAWING-RULES 43, 58 (the owner, 2027-01-02)."""
    m = dwg.tol_block('mm')
    assert m.split('\n') == ['DIMENSIONS ARE IN MILLIMETERS', 'SIZES AND DISTANCES, ISO 2768-m:', '  0.5 TO 6 ±0.1   TO 30 ±0.2   TO 120 ±0.3',
                              '  TO 400 ±0.5   TO 1000 ±0.8   TO 2000 ±1.2', '  TO 4000 ±2', 'ANGLES ±1°', 'TOLERANCING ISO 8015']
    assert dwg.tol_block('mm', 'machined') == m
    assert dwg.tol_block('in', 'machined') == dwg.tol_block('in')


def test_the_document_type_stands_left_of_the_source():
    """ISO 7200 asks for it (DRAWING-RULES 43); a drawing says part unless its template says otherwise."""
    vals, order = _row()
    assert vals['DOCUMENT TYPE'] == 'PART DRAWING' and order[order.index('DOCUMENT TYPE') + 1] == 'SOURCE'
    assert _row(doc_type='ASSEMBLY DRAWING')[0]['DOCUMENT TYPE'] == 'ASSEMBLY DRAWING'


def test_zones_run_from_the_top_left_and_each_side_has_its_centring_mark():
    """ISO 5457 (DRAWING-RULES 43)."""
    sh = _frame(); at = lambda w: [(it[1], it[2]) for it in _texts(sh) if it[3] == w and it[4] == 2.5]
    assert min(y for _, y in at('A')) > max(y for _, y in at('D')) and max(x for x, _ in at('1')) < min(x for x, _ in at('8'))
    marks = [it[1] for it in sh.items if it[0] == 'pl' and it[2] == 'border' and len(it[1]) == 2]
    for x, y in ((dwg.PW / 2, 5), (dwg.PW / 2, dwg.PH - 5), (5, dwg.PH / 2), (dwg.PW - 5, dwg.PH / 2)):
        assert any(abs(p - (x, y)).sum() < 1e-6 for m in marks for p in m), (x, y)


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


def _row(**kw):
    sh = _frame(**kw); return {c[0]: c[2] for c in sh.cells}, [c[0] for c in sh.cells]


def test_drawn_by_and_approved_by_hold_initials_only_and_one_date_box_follows(capsys):
    """The owner, 2026-12-24: only initials in DRAWN BY and APPROVED BY; one DATE box right of APPROVED BY."""
    vals, order = _row(approved='js', date='2026-12-24')
    assert vals['DRAWN BY'] == 'DG' and vals['APPROVED BY'] == 'JS' and vals['DATE'] == '2026-12-24'
    assert order.count('DATE') == 1 and order[order.index('APPROVED BY') + 1] == 'DATE' and order[order.index('DRAWN BY') + 1] == 'APPROVED BY'
    for dated in ('JS 2026-12-22', 'JS, 12/22/26', 'JS (2026-12-22)', 'js - 22.12.2026'):   # a date typed after the initials is dropped
        assert _row(approved=dated)[0]['APPROVED BY'] == 'JS', dated
        assert 'initials only' in capsys.readouterr().out
    assert _row(approved=None)[0]['APPROVED BY'] == '' and _row(approved='')[0]['APPROVED BY'] == ''   # blank until someone approves
    for bad in ('John Smith', 'JS / AB', 'Claude', 'J', 'JSMITH', '2026-12-22'):
        with pytest.raises(ValueError, match='initials only'): _frame(approved=bad)
    for bad in ('Dan G', 'DG 2026-12-22x', 'Claude', ''):
        if bad == '': continue
        with pytest.raises(ValueError, match='initials only'): _frame(drawn=bad)
    assert _row(drawn='DG 2026-12-22')[0]['DRAWN BY'] == 'DG'


def test_every_template_sends_its_initials_through_the_one_bottom_row():
    """part, assembly, sheet metal and weldment drawings: none prints a DRAWN BY / APPROVED BY / DATE value of its own."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'drawing')
    for f in ('part.py', 'asm.py', 'sheetmetal.py'):
        src = open(os.path.join(d, f), encoding='utf-8').read()
        assert 'frame(sh' in src and "'APPROVED BY'" not in src and "'DRAWN BY'" not in src, f
    sh = dwg.Sheet(); dwg.frame(sh, dict(title='T', pn='P', drawn='DG', approved='JS', scale='1:1'), 2, 3)   # later sheets: no initials or date at all
    assert not {'DRAWN BY', 'APPROVED BY', 'DATE'} & {c[0] for c in sh.cells}


def test_tol_in_other_units_is_an_error():
    with pytest.raises(dwg.TolUnitsMismatch):
        dwg.check_tol(dwg.tol_block('mm'), 'in')
    with pytest.raises(dwg.TolUnitsMismatch):
        dwg.check_tol(dwg.tol_block('in'), 'mm')
    with pytest.raises(dwg.TolUnitsMismatch):
        dwg.check_tol('GENERAL TOLERANCES ISO 2768-f', 'in')
    with pytest.raises(dwg.TolUnitsMismatch):
        _frame(tol='DIMENSIONS ARE IN MILLIMETERS')          # inch sheet, mm block: never printed
    dwg.set_units(None)
    assert dwg.check_tol(dwg.tol_block('mm'), None) == dwg.tol_block('mm')   # units not known: nothing to compare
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
    for v in ('1:1', 'DG', '6061-T6', 'ACME', '1 OF 1'):      # one standard value size
        assert vals[v][4] == dwg.VALUE_H, v


def test_metric_title_block_says_mm():
    vals = {t[3]: t for t in _texts(_frame(units='mm'))}
    assert 'mm' in vals and 'inches' not in vals
    assert dwg.tol_block('mm') in vals
    vals = {t[3] for t in _texts(_frame(units='mm', process='printed'))}
    assert dwg.tol_block('mm', 'printed') in vals


def test_dlen_converts_mm_values():
    assert dwg.dlen(25.4, u='in') == '1'
    assert dwg.dlen(6.35, u='in') == '0.25' and dwg.dlen(4.7625, u='in') == '0.1875'      # a zero before the point (rule 50a)
    assert dwg.dlen(50, u='mm') == '50'                      # as modeled, no zero added
    assert dwg.dlen(12.5, u='mm') == '12.5'
    assert dwg.dlen(3.3, u='mm') == '3.3'
    assert dwg.units_key(None) is None and dwg.units_key('millimeters') == 'mm' and dwg.units_key('inch') == 'in'


# ---- sheets 2+: one continuation strip (DRAWING-RULES 98, the owner 2026-12-21 option B) ----

def _later(**kw):
    sh = dwg.Sheet()
    info = dict(dict(title='BRACKET', pn='HB-100', material='6061-T6', scale='1:2', source='bracket.step',
                     rev='B', company='ACME', drawn='DG', approved='XY', date='2026-12-21', units='in'), **kw)
    dwg.frame(sh, info, 2, 3)
    return sh


def test_later_sheet_strip_has_the_asme_minimum_plus_rev_and_units():
    vals = [it[3] for it in _texts(_later())]
    for label in ('PART / DWG NO.', 'REV', 'SIZE', 'SCALE', 'UNITS', 'SHEET', 'COMPANY',
                  'UNLESS OTHERWISE SPECIFIED'):
        assert label in vals
    assert 'COMPANY / PROJECT' not in vals and 'PROJECT' not in vals
    for v in ('HB-100', 'B', '1:2', 'ACME', '2 OF 3', 'TOLERANCES + NOTES: SEE SHEET 1', 'inches'):
        assert v in vals


def test_later_sheet_drops_sheet_one_only_boxes():
    vals = [it[3] for it in _texts(_later())]
    for gone in ('DESCRIPTION', 'BRACKET', 'MATERIAL', '6061-T6', 'SOURCE', 'bracket.step', '3RD ANGLE', 'DATE',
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
    for label in ('DESCRIPTION', 'MATERIAL', 'SOURCE', '3RD ANGLE', 'DRAWN BY', 'APPROVED BY', 'UNLESS OTHERWISE SPECIFIED:'):
        assert label in vals
    assert 'TITLE' not in vals
    assert [n for n, _ in sh.keepout] == ['title block', 'tolerance block']


# ---- the owner's template, 2026-12-21: company row, DESCRIPTION, units from the model, projection ----

def test_top_row_is_the_company_full_width_no_project():
    sh = _frame()
    vals = {t[3]: t for t in _texts(sh)}
    assert 'COMPANY' in vals and 'ACME' in vals and vals['ACME'][8] is True
    assert not any('PROJECT' in str(t[3]) for t in _texts(sh))
    x0, _, x1, _ = dwg.title_block_rect()
    assert abs(vals['ACME'][1] - (x0 + x1) / 2) < 1e-6          # centred across the whole block


def test_logo_picture_replaces_the_name(tmp_path):
    import numpy as np
    import matplotlib.pyplot as plt
    p = tmp_path / 'logo.png'
    plt.imsave(p, np.zeros((20, 80, 3)))
    sh = _frame(logo=str(p))
    imgs = [it for it in sh.items if it[0] == 'img']
    assert len(imgs) == 1 and imgs[0][1] == str(p)
    assert 'ACME' not in [t[3] for t in _texts(sh)]
    x0, y0, x1, y1 = dwg.title_block_rect()
    assert x0 <= imgs[0][2] < imgs[0][4] <= x1 and y1 - 10 <= imgs[0][3] < imgs[0][5] <= y1
    later = dwg.Sheet()
    dwg.frame(later, dict(title='T', pn='P', material='-', scale='1:1', source='a.step', rev='A', drawn='DG', logo=str(p),
                          units='in'), 2, 2)
    assert [it for it in later.items if it[0] == 'img']                # the strip shows it too
    out = tmp_path / 'logo.pdf'
    dwg.render([sh], str(out))
    assert out.stat().st_size > 1000
    # a missing picture falls back to the name, never an empty row
    assert 'ACME' in [t[3] for t in _texts(_frame(logo=str(tmp_path / 'nope.png')))]


def test_description_never_repeats_the_part_number():
    assert dwg.description_of('FH-200 Filament Holder Assembly', 'FH-200') == 'Filament Holder Assembly'
    assert dwg.description_of('Bracket (HB-100)', 'HB-100') == 'Bracket'
    assert dwg.description_of('HB-100 - Bracket', 'HB-100') == 'Bracket'
    assert dwg.description_of('Mount for HB-1000', 'HB-100') == 'Mount for HB-1000'   # another number stays
    assert dwg.description_of('Bracket', None) == 'Bracket'
    vals = [t[3] for t in _texts(_frame(title='HB-100 BRACKET'))]
    assert 'BRACKET' in vals and 'HB-100 BRACKET' not in vals


def test_units_follow_the_model(tmp_path):
    inch = tmp_path / 'a.step'
    inch.write_text("#1=( CONVERSION_BASED_UNIT('INCH',#2) LENGTH_UNIT() NAMED_UNIT(#3) );\n"
                    "#4=( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );")
    mm = tmp_path / 'b.step'
    mm.write_text("#14=( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );\n#15=( NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.) );")
    none = tmp_path / 'c.step'
    none.write_text("#15=( NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.) );")
    assert dwg.step_units(str(inch)) == 'in' and dwg.step_units(str(mm)) == 'mm'
    assert dwg.step_units(str(none)) is None and dwg.step_units(str(tmp_path / 'missing.step')) is None
    assert dwg.resolve_units({}, str(inch))[:2] == ('in', 'step')
    u, src, warn = dwg.resolve_units({'units': 'mm'}, str(inch))     # the model wins, with a warning
    assert (u, src) == ('in', 'step') and warn
    assert dwg.resolve_units({'model_units': 'mm'}, str(inch))[:2] == ('mm', 'model_units')   # Fusion's design unit
    assert dwg.resolve_units({'units': 'mm'}, str(none))[:2] == ('mm', 'spec')
    u, src, warn = dwg.resolve_units({}, str(none))                    # never assumed
    assert u is None and src is None and 'could not be read' in warn[0]


def test_unknown_units_leave_the_box_blank():
    try:
        dwg.set_units(None)
        sh = _frame(units=None)
        vals = [t[3] for t in _texts(sh)]
        assert 'inches' not in vals and 'mm' not in vals
        tol = dwg.tol_block(None)
        assert 'DIMENSIONS ARE IN' not in tol and '.XXX' not in tol and '2768' not in tol and 'ANGLES ±1°' in tol
        assert dwg.units_label(None) == '' and dwg.dlen(50) == '50'    # math falls back to mm
    finally:
        dwg.set_units('in')


def test_projection_symbol_third_default_first_on_request():
    third = [t[3] for t in _texts(_frame())]
    assert '3RD ANGLE' in third and '1ST ANGLE' not in third
    first_sh = _frame(projection='first')
    first = [t[3] for t in _texts(first_sh)]
    assert '1ST ANGLE' in first and '3RD ANGLE' not in first
    def circle_x(sh):   # the end view (two circles) is right of the cone in third angle, left of it in first
        cs = [it[1] for it in sh.items if it[0] == 'pl' and len(it[1]) > 40]
        return min(c[:, 0].mean() for c in cs[-2:])
    def cone_x(sh):
        return [it[1] for it in sh.items if it[0] == 'pl' and len(it[1]) == 4 and it[3]][-1][:, 0].mean()
    assert circle_x(_frame()) > cone_x(_frame()) and circle_x(first_sh) < cone_x(first_sh)
    with pytest.raises(dwg.BadProjection):
        _frame(projection='second')


def test_inch_printed_block_fits_and_names_inches():
    t = dwg.tol_block('in', 'printed')
    assert t.startswith('DIMENSIONS ARE IN INCHES') and 'ISO 2768-v' in t and t != dwg.tol_block('in', 'machined')
    assert dwg.check_tol(t, 'in') == t
    with pytest.raises(dwg.TolUnitsMismatch):
        dwg.check_tol(t, 'mm')
    with pytest.raises(dwg.TolUnitsMismatch):
        dwg.check_tol('DIMENSIONS ARE IN INCHES\nGENERAL TOLERANCES ISO 2768-m (IN INCHES)\n 0.5-3 ±0.1 MM', 'in')
    sh = _frame(units='in', process='printed')
    tol = [it for it in sh.items if it[0] == 'tx' and str(it[3]).startswith('DIMENSIONS ARE IN')][0]
    assert tol[3] == t
    x0, y0, x1, y1 = dwg._text_box(tol)
    bx0, by0, bx1, by1 = dwg.tol_block_rect()
    assert bx0 <= x0 and x1 <= bx1 and by0 <= y0 and y1 <= by1


def test_company_false_leaves_the_box_blank():
    """company=False: the COMPANY label stays, no name and no placeholder is printed, on sheet 1 and later sheets."""
    vals = [t[3] for t in _texts(_frame(company=False))]
    assert vals.count('COMPANY') == 1 and 'False' not in vals and 'ACME' not in vals
    vals2 = [t[3] for t in _texts(_later(company=False))]
    assert vals2.count('COMPANY') == 1 and 'False' not in vals2


def _material_text(sh):
    return [it for it in _texts(sh) if it[1] > 0 and it[3] not in ('MATERIAL',)
            and abs(it[1] - (dwg.title_block_rect()[0] + 110 + (dwg.TB_W - 110) / 2)) < 1e-6]


def test_long_material_wraps_before_it_shrinks():
    """DRAWING-RULES 43: a long one-line MATERIAL wraps at a space to two lines (2.2 mm) instead of shrinking to
    about 1.4 mm on one line (SR Tools BACKLOG, 2026-12-22)."""
    long = 'HP 3D HR CB PA 12 (with HP Jet Fusion 580 Color 3D Printer)'
    txt, h = dwg.material_value(long, dwg.TB_W - 110)
    assert txt.count('\n') == 1 and txt.replace('\n', ' ') == long
    assert h == pytest.approx(dwg.MAT2_H)
    (it,) = _material_text(_frame(material=long))
    assert it[3] == txt and it[4] == pytest.approx(dwg.MAT2_H)
    # a short name stays on one line at the standard size; a user's own two lines keep their break
    assert dwg.material_value('6061-T6', dwg.TB_W - 110) == ('6061-T6', dwg.VALUE_H)
    two = '16 GA (.060 ±.0045) STEEL\nHR, ASTM A1011 CS TYPE B'
    assert dwg.material_value(two, dwg.TB_W - 110) == (two, dwg.MAT2_H)
    # a value just too long for the standard size but fine a little smaller keeps one line (bigger than 2.2 mm)
    mid = 'ALUMINUM 6061-T6511 BAR STOCK'
    t, h = dwg.material_value(mid, dwg.TB_W - 110)
    assert '\n' not in t and dwg.MAT2_H < h < dwg.VALUE_H
    # one long word cannot wrap: it shrinks as before
    t, h = dwg.material_value('X' * 60, dwg.TB_W - 110)
    assert t == 'X' * 60 and h < dwg.MAT2_H


def test_projection_box_is_across_the_bottom_of_the_tolerance_block():
    """DRAWING-RULES 43, 46 (the owner, 2026-12-22): an 8 mm box across the full tolerance block width, level with the
    SOURCE row, holds the symbol and 3RD ANGLE at the value size; DOCUMENT TYPE and SOURCE fill the row together."""
    sh = _frame()
    tx0, ty0, tx1, _ = dwg.tol_block_rect()
    boxes = [it[1] for it in sh.items if it[0] == 'pl' and it[3] and len(it[1]) == 4]
    assert any(abs(b[:, 0].min() - tx0) < 1e-6 and abs(b[:, 0].max() - tx1) < 1e-6 and abs(b[:, 1].min() - ty0) < 1e-6
               and abs(b[:, 1].max() - ty0 - dwg.PROJ_H) < 1e-6 for b in boxes)
    ang = [it for it in _texts(sh) if it[3] == '3RD ANGLE'][0]
    assert tx0 < ang[1] < tx1 and ty0 < ang[2] < ty0 + dwg.PROJ_H and ang[4] == dwg.VALUE_H
    x0, y0, x1, _ = dwg.title_block_rect()
    assert any(abs(b[:, 0].min() - x0 - dwg.DOC_W) < 1e-6 and abs(b[:, 0].max() - x1) < 1e-6 and abs(b[:, 1].max() - y0 - 8) < 1e-6
               for b in boxes)   # SOURCE: from the DOCUMENT TYPE box to the title block's right side


def test_bottom_row_order_and_widths_match_sr_drawing():
    """DRAWING-RULES 43 (the owner, 2026-12-22): SCALE, UNITS, SIZE, SHEET, DRAWN BY, APPROVED BY, DATE last."""
    sh = _frame()
    want = [('SCALE', 26), ('UNITS', 20), ('SIZE', 20), ('SHEET', 26), ('DRAWN BY', 25), ('APPROVED BY', 34), ('DATE', 27)]
    assert sum(w for _, w in want) == dwg.TB_W
    labs = {it[3]: it[1] for it in _texts(sh) if it[3] in dict(want)}
    x = dwg.title_block_rect()[0]
    for lab, w in want:
        assert abs(labs[lab] - (x + 1)) < 1e-6, lab
        x += w
    size = next(c for c in sh.cells if c[0] == 'SIZE')
    assert size[2] == 'B' and size[3] == dwg.VALUE_H   # just B at the standard size (the owner, 2026-12-23)


@pytest.mark.parametrize('units', ['in', 'mm'])
def test_every_tolerance_block_prints_clear_of_the_projection_box(units):
    """DRAWING-RULES 46 (the owner, 2026-12-22): the tolerance rows keep above the projection box."""
    for p in [k for k in dwg.PROCESSES if k != 'weldment'] + [None]:   # welded with no kind has no block: it is asked
        sh = _frame(units=units, process=p)
        tol = [it for it in sh.items if it[0] == 'tx' and str(it[3]).startswith('DIMENSIONS ARE IN')][0]
        x0, y0, x1, y1 = dwg._text_box(tol)
        bx0, by0, bx1, by1 = dwg.tol_block_rect()
        assert bx0 <= x0 and x1 <= bx1 and y0 >= by0 + dwg.PROJ_H, p
