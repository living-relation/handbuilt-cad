"""Sheet metal and weldment drawings (DRAWING-RULES 74-97, the owner's template of 2026-12-21): gauge table, MATERIAL
line, tolerance blocks, bend math, stock sheets, flat-pattern checks, ISO 2553 system B weld sizes, and the sample
part (SM-101, formed sheet + FLAT PATTERN sheet) and weldment (WM-201) built end to end."""
import json
import math
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
import dwg  # noqa: E402
import sheetmetal as SM  # noqa: E402

IN = 25.4


def test_gauge_table_standard_stock_only():
    g = SM.gauge('steel_hr', 16)
    assert g['name'] == '16 GA' and g['t'] == pytest.approx(0.0598) and g['tol'] == .0045
    assert g['material'] == 'steel_hr'                        # the usual pick when Claude makes the model (owner, 2026-12-21)
    assert SM.gauge('mild steel', '10 GA')['t'] == pytest.approx(0.1345)
    assert SM.gauge('aluminum', '.063')['tol'] == .0035
    assert SM.gauge('5052', 0.063)['name'] == '.063'
    with pytest.raises(SM.GaugeError):
        SM.gauge('steel', '13 GA')
    with pytest.raises(SM.GaugeError):
        SM.gauge('titanium', '.063')
    assert SM.gauge('galvanized', 16)['t'] == pytest.approx(0.0635)
    assert SM.gauge('304', 16)['t'] == pytest.approx(0.0625) and SM.gauge('304', 16)['k'] == .45
    with pytest.raises(SM.GaugeError, match='seldom stocked'):
        SM.gauge('steel_hr', 20)
    assert SM.gauge('crs', 20)['tol'] == .0015 and SM.gauge('galv', 14)['tol'] == .006
    assert SM.stock_notes(SM.gauge('steel_hr', 16)) == [] == SM.stock_notes(SM.gauge('6061-T6', '.063'))
    assert 'steel_hr, steel_cr or galv' in SM.stock_notes(SM.gauge('steel', 16))[0]      # too vague for a stock tolerance
    assert SM.pick_gauge('steel', 1.5)['name'] == '16 GA'
    assert SM.pick_gauge('aluminum', 2.0)['name'] == '.080'


def test_material_prints_the_models_own_words():
    """rule 76 (the owner, 2026-12-24: "if it's not in the model don't draw it don't annotate it don't guess"): the words, the
    gauge and its stock tolerance; a standard only when the grade is named; plain steel gets no tolerance, because hot rolled,
    cold rolled and galvanized sheet differ."""
    line = lambda w, g='16 GA', u='in': SM.material_line(w, g, u)
    assert line('Steel') == '16 GA (0.060) STEEL' and line('Steel, Mild') == '16 GA (0.060) STEEL, MILD'
    assert line('Stainless Steel') == '16 GA (0.063 ±0.004) STAINLESS STEEL'
    assert line('Stainless Steel AISI 304') == '16 GA (0.063 ±0.004)\nSTAINLESS STEEL AISI 304, ASTM A240'
    assert line('316 Stainless') == '16 GA (0.063 ±0.004) 316 STAINLESS'                    # a grade whose standard was not read
    assert line('Aluminum', '.063') == 'ALUMINUM 0.063 ±0.0035' and line('5052', '.063') == 'AL 5052 0.063 ±0.0035\nASTM B209'
    assert line('7075-T6 Aluminum', '.063') == '7075-T6 ALUMINUM 0.063'                    # its tolerance table was not read
    assert line('Steel, Galvanized') == '16 GA (0.064 ±0.003) STEEL, GALVANIZED'
    assert line('ASTM A1011 CS Type B', u='mm') == '16 GA (1.52 ±0.11) ASTM A1011 CS TYPE B'      # a standard already said is not said twice
    assert SM.material_key('A1011 SS Grade 36') == 'steel_hr'                             # SS here is structural steel
    for w in ('Steel', 'Stainless Steel', 'Aluminum', 'Copper', 'galvanized', 'crs', 'hot rolled steel'):
        assert SM.read_material(w)['spec'] == '', w


def test_a_picked_material_prints_its_standard():
    assert SM.material_line('steel_hr', '16 GA') == '16 GA (0.060 ±0.0045) HOT ROLLED STEEL\nASTM A1011'
    assert SM.material_line('steel_cr', '16 GA') == '16 GA (0.060 ±0.0025)\nCOLD ROLLED STEEL, ASTM A1008'      # too wide for one line
    assert SM.material_line('galv', '16 GA') == '16 GA (0.064 ±0.003) GALVANIZED STEEL\nASTM A653'
    assert SM.material_line('ss304', '16 GA') == '16 GA (0.063 ±0.004) SS 304\nASTM A240'
    assert SM.material_line('al5052', '.063') == 'AL 5052-H32 0.063 ±0.0035\nASTM B209'
    assert SM.material_line('al6061', '.063') == 'AL 6061-T6 0.063 ±0.0035\nASTM B209'
    for k in SM.MATERIAL_CHOICES:                                                         # never a finish, temper or type nobody named
        assert not any(w in SM.read_material(k)['words'] + SM.read_material(k)['spec'] for w in ('2B', 'TYPE B', 'G90'))


def test_plain_steel_prints_the_models_own_thickness():
    """no tolerance is printed, so the drawing may not print the gauge's nominal in place of the model's size."""
    g = SM.gauge_from_model('Steel', 1.5)
    assert g['name'] == '16 GA' and SM.material_line('Steel', g, 'mm') == '16 GA (1.50) STEEL'
    assert SM.gauge_from_model('Steel', 0.0359 * IN)['name'] == '20 GA'                    # only cold rolled comes this thin
    assert SM.material_line('Steel', SM.gauge_from_model('Steel', 2.3), 'mm') == '(2.30) STEEL'      # no gauge: the model's own size, alone


def test_sheet_tolerance_block_is_the_iso_block():
    """rules 58, 77 (the owner, 2026-12-22): the one simple block, cut process and press brake combined."""
    t = SM.sheet_tol_block('in', SM.gauge('steel', 16)['t_mm'])
    assert t == dwg.tol_block('in', 'laser, press_brake') and 'ISO 2768-c' in t and 'ANGLES ±1°' in t
    thick = SM.sheet_tol_block('in', SM.gauge('steel', 7)['t_mm'], long_bends=True)
    assert 'ISO 2768-c' in thick and 'ANGLES ±2°' in thick
    mm = SM.sheet_tol_block('mm', 1.5)
    assert mm.startswith('DIMENSIONS ARE IN MILLIMETERS') and 'ISO 2768-c' in mm
    dwg.check_tol(t, 'in'); dwg.check_tol(mm, 'mm')        # neither names the other sheet's units
    assert 'ISO 2768-v' in SM.sheet_tol_block('in', 1.5, cut='plasma')
    with pytest.raises(SM.SheetMetalQuestion) as q:
        SM.sheet_tol_block('in', 1.5, cut=None)
    assert q.value.key == 'cut' and 'laser' in q.value.choices


def test_gauge_and_material_come_from_the_model(capsys):
    assert SM.gauge_from_model('steel', 0.0598 * IN)['name'] == '16 GA'
    assert SM.gauge_from_model('steel', 0.062 * IN)['name'] == '16 GA'          # inside 16 GA's ±.005 band
    assert SM.material_line('steel', SM.gauge_from_model('steel', 0.090 * IN)) == '(0.090) STEEL'       # no gauge is that thick: drawn as it is
    assert [h['name'] for h in SM.match_gauge('aluminum', 0.0942 * IN)] == ['.090', '.100']   # the one real overlap: neither is named
    assert SM.gauge_from_model('aluminum', 0.0942 * IN).get('nonstandard') and SM.gauge_from_model('aluminum', 0.0942 * IN, '.090')['name'] == '.090'
    assert capsys.readouterr().out == ''
    g = SM.gauge_from_model('steel', 0.0747 * IN, '16 GA')                       # a named gauge that is not the model's loses to the model
    assert g['name'] == '14 GA' and g['t_printed_mm'] == .0747 * IN and "not the model's thickness" in capsys.readouterr().out
    with pytest.raises(SM.SheetMetalQuestion) as q:                            # no material in the model: user picks
        SM.material_key(None)
    assert q.value.key == 'material' and q.value.choices[0].startswith('steel_hr')
    spec = dict(units='in', sheet_metal=dict(material='steel', cut='laser', thickness_mm=.0598 * IN, radius=.120 * IN))
    SM.part_setup(spec)                                                        # the model's radius is drawn as modeled
    assert 'R0.12 INSIDE' in spec['notes'][1]
    ns = SM.nonstandard_row('steel', .090 * IN, .005)
    assert SM.material_line('steel', ns) == '(0.090 ±0.005) STEEL'


def test_the_sheet_never_prints_another_thickness_than_the_models():
    """rules 74, 76 (the owner, 2027-01-01: "It must not be possible for the drawing to show anything but the model as it's designed,
    accurately"): in every metal and at any thickness, named gauge or not, MATERIAL starts with the model's own size."""
    for mk in SM.MATERIAL_CHOICES:
        for t in (.5, .6, .7, .8, .9, 1, 1.2, 1.25, 1.5, 1.6, 2, 2.3, 2.5, 3, 3.2, 4, 5):
            for named in (None,) + tuple(q['name'] for q in SM.gauges(mk)[:1]):
                g = SM.gauge_from_model(mk, t, named); said = SM.material_line(mk, g, 'mm')
                assert f'{t:.2f}' in said and 'NONSTANDARD' not in said, (mk, t, named, said)
                if '±' in said:
                    assert abs(round(g['t_mm'], 2) - t) < .006                   # a stock tolerance only beside the size it belongs to


def test_a_real_gauge_converted_to_mm_still_matches():
    """rounding noise never turns a real gauge into 'fits none': every size, kept to 2 or more places in mm or 3 in inches."""
    for mk in SM.MATERIAL_CHOICES:
        for g in SM.gauges(mk):
            for t in (g['t_mm'], round(g['t_mm'], 3), round(g['t_mm'], 2), round(g['t'], 3) * IN):
                assert SM.gauge_from_model(mk, t)['name'] == g['name'], (mk, g['name'], t)
            for edge in (g['t'] - g['tol'], g['t'] + g['tol']):                 # the band's own edge, off by number noise
                assert g['name'] in [h['name'] for h in SM.match_gauge(mk, round(edge * IN, 3))]
                assert g['name'] in [h['name'] for h in SM.match_gauge(mk, edge * IN + math.copysign(1e-5, edge - g['t']))]


def test_weldment_tolerance_block_is_the_iso_block():
    t = SM.weldment_tol_block('in', 'welded_sheet')
    assert t == dwg.tol_block('in', 'welded_sheet') and 'ISO 13920-A' in t and "'" not in t
    assert 'ISO 13920-B' in SM.weldment_tol_block('in', 'large_weldment')
    dwg.check_tol(t, 'in'); dwg.check_tol(SM.weldment_tol_block('mm', 'large_weldment'), 'mm')
    with pytest.raises(dwg.ProcessQuestion):      # the kind is never guessed
        SM.weldment_tol_block('in', 'laser cut, welded')


def test_bend_math():
    t, r, k = 1.519, 1.930, 0.40
    ba = SM.bend_allowance(90, r, t, k)
    assert ba == pytest.approx(math.pi / 2 * (r + k * t))
    assert SM.bend_deduction(90, r, t, k) == pytest.approx(2 * (r + t) - ba)


def test_weld_size_letters():
    dwg.set_units('in')
    assert SM.weld_size(('z', 0.125 * IN)) == 'z0.125'
    with pytest.raises(SM.WeldSymbolError):
        SM.weld_size(('a', 3.0))              # throat on an inch sheet (rule 88)
    with pytest.raises(SM.WeldSymbolError):
        SM.weld_size('5')                     # no letter
    dwg.set_units('mm')
    assert SM.weld_size(('a', 3.0)) == 'a3'
    dwg.set_units('in')


def test_bend_note_takes_angles_from_the_model():
    dwg.set_units('in')                   # an inch drawing (each test starts with units not set)
    r = .071 * IN
    assert SM.bend_note(r, [dict(angle=90), dict(angle=90)]) == 'ALL BENDS 90°, R0.071 INSIDE UNLESS NOTED.'
    assert SM.bend_note(r, [dict(angle=45)]) == 'ALL BENDS 45°, R0.071 INSIDE UNLESS NOTED.'
    assert SM.bend_note(r, [dict(angle=90), dict(angle=135)]).startswith('BEND ANGLES PER BEND TABLE. ALL BENDS R0.071')
    spec = dict(units='in', sheet_metal=dict(material='steel', cut='laser', thickness_mm=.0598 * IN, bends=[dict(id='B1')]))
    with pytest.raises(SM.GaugeError, match='no angle'):
        SM.part_setup(spec)


def test_bend_style_by_units():
    assert SM.bend_style('in') == SM.bend_style('mm') == 'bend' and dwg.STY['bend'][1]      # dashed on every sheet (the owner, 2027-01-01: "Bend lines must be dashed")


def test_sample_part_and_weldment(tmp_path):
    """the approved template: SM-101 (formed sheet + FLAT PATTERN sheet) and WM-201 build with ok check reports."""
    import make_sample
    make_sample.main(str(tmp_path))
    ck = json.load(open(tmp_path / 'SM-101.checks.json'))
    assert ck['ok'] and ck['sheets'] == 2
    sm = ck['sheet_metal']
    assert sm['gauge'] == '16 GA' and sm['radius_not_read'] == []
    assert sm['material'] == 'steel_hr' and sm['cut'] == 'laser' and sm['stock_notes'] == []
    assert sm['bends'] == ['B1', 'B2', 'B3'] and sm['bend_line_style'] == 'dashed'
    assert ck['tol_block'] == dwg.tol_block('in', 'laser, press_brake')
    assert ck['approval']['approved'] is False and not ck['approval']['revlog_date']      # not approved: no date anywhere (rule 57)
    wk = json.load(open(tmp_path / 'WM-201.checks.json'))
    assert wk['ok'] and wk['weld_system'] == 'ISO 2553:2019 system B' and wk['welds'] == 3
    assert wk['not_ballooned_items'] == [] and wk['layout_overlaps'] == []
    assert [r[0] for r in wk['cut_list']] == ['1', '2', '3', '4'] and wk['cut_list'][2][5:] == ['45°', '45°']
    assert wk['tol_block'] == dwg.tol_block('in', 'laser cut, welded_sheet')


def test_a_formed_size_typed_to_the_mold_line_is_not_warned(tmp_path, capsys):
    """the bent bar's LOWER LEG runs to the sharp point of the bend's outside corner, where rule 79 wants it. No line is drawn there
    (the corner is round), and it used to be listed as a typed size that runs to a point where its view draws no line."""
    import make_sample, part
    part.make_part(make_sample.cb102_spec(str(tmp_path)), str(tmp_path / 'CB-102.pdf'))
    assert json.load(open(tmp_path / 'CB-102.checks.json'))['typed_hidden_warnings'] == [] and 'draws no line' not in capsys.readouterr().out


JUDGING = ('DRAFT', 'OVERRIDE', 'ACCEPTED', 'MODEL PROBLEMS', 'MAKE IT', 'TOO CLOSE', 'TOO NARROW', 'NONSTANDARD', 'NO BEND RELIEF', 'MIN ', 'STOCK SHEET')


@pytest.mark.parametrize('old', [{}, dict(mode='draft'), dict(mode='override', accepted=[dict(check='X', where=[0, 0], by='DG', date='2026-12-23', reason='x')])])
def test_a_model_is_drawn_as_it_is_and_never_judged(tmp_path, capsys, old):
    """rule 86 (the owner, 2027-01-01: "The drawing only must accurately show the model", "No warnings"): a bracket whose tab bends with no
    reliefs, with a hole 1 mm from a bend, drawn from the model alone. Nothing on the sheet, in the report or in the printed lines says what is
    wrong with it, and an old spec's mode or accepted list changes nothing."""
    import geom as G, make_sample, part, fitz
    from build123d import Cylinder, Pos, export_step
    s = make_sample.sm101_spec(str(tmp_path)); bb = G.bracket(reliefs=False).bounding_box()
    export_step(G.bracket(reliefs=False) - Pos(bb.min.X + G.T + G.R + 3.5, (bb.min.Y + bb.max.Y) / 2, 0) * Cylinder(2.5, 9), s['file'])
    s['sheet_metal'].update(old)
    part.make_part(s, str(tmp_path / 'a.pdf')); said = capsys.readouterr().out
    ck = json.load(open(tmp_path / 'a.checks.json')); txt = ' '.join(p.get_text() for p in fitz.open(str(tmp_path / 'a.pdf')))
    assert ck['layout_overlaps'] == [] and ck['tol_block'] == dwg.tol_block('in', 'laser, press_brake') and ck['sheet_metal']['unfold']['source'] == 'model'
    for w in JUDGING:
        assert w not in txt.upper(), w
    assert not {'model_problems', 'limit_problems', 'accepted', 'mode', 'draft', 'stock_warnings', 'stock_sheet'} & set(ck['sheet_metal'])
    assert ('is not used any more' in said) == bool(old) and 'relief' not in said and 'too close' not in said


def test_user_typing_edits_and_adds_to_generated_notes():
    """the owner: users may add notes and references, and edit or drop generated ones, by typing."""
    gen = ['A.', 'B.', 'C.']
    assert SM.edit_notes(gen, {2: 'B EDITED.', '3': ''}, ['SEE SPEC 12.']) == ['A.', 'B EDITED.', 'SEE SPEC 12.']
    with pytest.raises(ValueError):
        SM.edit_notes(gen, {7: 'X'})
    spec = dict(units='in', notes_add=['REF: CUSTOMER PRINT 4411.'], notes_edit={3: ''},
                sheet_metal=dict(material='steel', cut='laser', thickness_mm=.0598 * IN))
    SM.part_setup(spec)
    assert spec['notes'][-1] == 'REF: CUSTOMER PRINT 4411.' and len(spec['notes']) == 3


def test_weld_table_numbers_and_merges_identical_welds(tmp_path):
    """rule 103: W1, W2 ... in the symbol tails; identical welds share a row and add their places; the table touches no
    block. Groove angle and root gap are on the symbol (rule 90a, tests/test_weld_groove.py)."""
    import make_sample
    z = ('z', .08 * IN)
    welds = [dict(kind='fillet', size=z, places=2), dict(kind='V', angle=60, gap=1.6), dict(kind='fillet', size=z, places=2),
             dict(kind='fillet', side='both', size=z)]
    dwg.set_units('in'); nums, rows = SM.weld_rows(welds, '135', 'in')
    assert nums == ['W1', 'W2', 'W1', 'W3']
    assert rows[0] == ['W1', 'FILLET', 'ARROW', 'z0.08', 'FULL', '4', '135']
    assert rows[1][:3] == ['W2', 'SINGLE V', 'ARROW'] and rows[2][2] == 'BOTH'
    s = make_sample.wm201_spec(str(tmp_path))
    s['welds'][1] = dict(s['welds'][1], kind='V', angle=60, gap=1.6)
    s['weld_table'] = True
    SM.make_weldment(s, str(tmp_path / 'w.pdf'))
    ck = json.load(open(tmp_path / 'w.checks.json'))
    assert ck['ok'] and ck['layout_overlaps'] == [] and ck['weld_numbers'] == ['W1', 'W2', 'W3']
    assert ck['weld_table'][1] == ['W2', 'SINGLE V, ALL AROUND', 'ARROW', '-', 'FULL', '2', '-']


def _bar(**kw):
    import geom as G
    flat, bends = G.copper_flat()
    sm = dict(material='c110', cut='saw', flat=flat, bends=bends, radius=G.CR, k=G.CK)
    sm.update(kw)
    return dict(units='mm', sheet_metal={k: v for k, v in sm.items() if v is not None})


def test_copper_bar_takes_its_size_from_the_model():
    """a part bent from flat bar, sawn and drilled (rules 75-78): no gauge, no sheet, no invented copper values."""
    spec = _bar(); g = SM.part_setup(spec); sm = spec['sheet_metal']
    assert g['bar'] and sm['_stock'] == 'bar' and (g['t_mm'], g['width_mm']) == (pytest.approx(3), pytest.approx(15))
    assert spec['material'] == '3.00 x 15.00 COPPER C110\nFLAT BAR, UNS C11000, ASTM B187'
    assert '±' not in spec['material'] and 'SHEET' not in spec['notes'][0]       # no stock tolerance: none was read
    assert spec['tol'] == dwg.tol_block('mm', 'saw, press_brake') and sm['_stock_notes'] == []
    assert 'grain' not in sm                                                      # never set by the program (rule 85)
    for missing, key in (('radius', '_radius_unread'), ('k', '_k_problem')):     # still drawn: '-' in the bend table, never a made-up value
        sp = _bar(**{missing: None}); g = SM.part_setup(sp)
        assert sp['sheet_metal'][key] and '-' in [t[3] for t in _table_text(sp['sheet_metal']['bends'], g, sp['sheet_metal']['_r'])]
    with pytest.raises(SM.SheetMetalQuestion) as q:                               # milled copper: from bar or sheet?
        SM.part_setup(_bar(cut='machined'))
    assert q.value.key == 'stock' and q.value.choices[0].startswith('bar') and q.value.choices[1] == 'sheet'
    assert SM.part_setup(_bar(cut='machined', stock='bar'))['bar']
    assert SM.part_setup(_bar(stock_width_mm=20))['width_mm'] == pytest.approx(15)      # the blank's own width, never a typed one


def _slit_bar(w, past):
    """63.9 x 15 x 3 bar: its 7 mm tongue bends at B1 between two slots w wide that start `past` before B1's zone; the
    strips beside the tongue stay flat with the holed end, or are gone when w is their whole 4 mm."""
    from build123d import Rectangle, Circle, extrude, Align
    lo = (Align.MIN, Align.MIN); ba = math.pi / 2 * (1 + .33 * 3); x0 = 12.31 - ba / 2 - past; n = 25 - x0
    f = Rectangle(63.9, 15, align=lo) - Circle(2.75).translate((6.5, 7.5)) - Circle(2.5).translate((56.7, 7.5))
    f = f - Rectangle(n, w, align=lo).translate((x0, 4 - w)) - Rectangle(n, w, align=lo).translate((x0, 11))
    for y in (0, 11):
        f = f - Rectangle(.5, 4, align=lo).translate((24.5, y))       # the strips' free ends
    return dict(flat=extrude(f, 3), radius=1.0, k=.33,
                bends=[dict(id='B1', p0=(12.31, 4), p1=(12.31, 11), dir='UP', angle=90),
                       dict(id='B2', p0=(47.94, 0), p1=(47.94, 15), dir='UP', angle=90)])


def test_bar_never_prints_a_sheet_spec():
    spec = _bar(material='steel', k=None); SM.part_setup(spec)
    assert spec['material'] == '3.00 x 15.00 STEEL\nFLAT BAR' and spec['sheet_metal']['_g']['k'] == .40
    assert any('no material spec' in w for w in spec['sheet_metal']['_stock_notes'])
    spec = _bar(material='steel', spec='ASTM A36'); SM.part_setup(spec)
    assert spec['material'].endswith('FLAT BAR, ASTM A36') and spec['sheet_metal']['_stock_notes'] == []


def test_copper_sheet_prints_the_models_thickness():
    spec = _bar(cut='laser', stock='sheet'); SM.part_setup(spec)
    assert spec['material'] == '(3.00) COPPER C110\nUNS C11000, ASTM B152'
    spec = _bar(cut='laser', stock='sheet', nonstandard=dict(tol_in=.005)); SM.part_setup(spec)
    assert spec['material'] == '(3.00 ±0.13) COPPER C110\nUNS C11000, ASTM B152'
    with pytest.raises(SM.GaugeError, match='no gauge table'):
        SM.gauge('copper', '16 GA')


def test_every_cut_choice_has_a_tolerance_block():
    for c in SM.CUT_PROCESSES:
        assert dwg.process_keys(c), c
    assert SM.sheet_tol_block('mm', 3.0, cut='machined', bends=False) == dwg.tol_block('mm', 'mill')
    assert SM.sheet_tol_block('mm', 3.0, cut='saw', bends=False) == dwg.tol_block('mm', 'saw') != dwg.tol_block('mm', 'mill')


def test_copper_bar_drawing(tmp_path):
    import make_sample, part
    part.make_part(make_sample.cb102_spec(str(tmp_path)), str(tmp_path / 'CB-102.pdf'))
    ck = json.load(open(tmp_path / 'CB-102.checks.json')); sm = ck['sheet_metal']
    assert ck['ok'] and ck['sheets'] == 2 and ck['layout_overlaps'] == [] and ck['naming_warnings'] == []
    assert sm['stock'] == 'bar' and sm['bar_mm'] == [3.0, 15.0]
    assert sm['bends'] == ['B1', 'B2'] and sm['cut'] == 'saw' and ck['process_route'] == 'bent'
    import fitz
    pages = [p.get_text() for p in fitz.open(str(tmp_path / 'CB-102.pdf'))]
    assert '\n40\n' in pages[0] and '39.96' not in pages[0]     # the overall height, not a point on the corner arc
    assert 'BEND TABLE' in pages[1] and 'FLAT PATTERN' in pages[1] and '89.4' in pages[1] and '89.38' not in pages[1]


def test_hole_callout_keeps_off_the_bend_line():
    pts = [np.array([54.0, 160.0]), np.array([184.0, 160.0])]; box = (30.0, 145.0, 208.0, 175.0)
    bend = [((85.0, 145.0), (85.0, 175.0))]; holes = [(p, 8.4) for p in pts]
    tip, off = SM._callout_spot(pts, 8.4, '2X ⌀8.4 THRU', (12, 10), box, bend, holes)
    x = tip[0] + off[0]; w = dwg._tw('2X ⌀8.4 THRU', 2.5)
    lo, hi = (x, x + w) if off[0] > 0 else (x - w, x)
    assert not lo < 85 < hi and tip[1] + off[1] > 175
    assert SM._callout_spot(pts, 8.4, '2X ⌀8.4 THRU', (12, 10), box, [], holes) == (pts[0], (12, 10))


def test_weldment_prints_no_process_or_quality_until_given():
    """rules 89, 91: both are the engineer's. Without them the notes, the table and the key name neither."""
    dwg.set_units('in'); welds = [dict(kind='fillet', size=('z', .125 * IN), places=2)]
    said = ' '.join(SM.weld_notes())
    assert not any(w in said for w in ('4063', '135', 'MAG', 'QUALITY', '5817', 'PIECE DRAWING', 'BOLTED'))
    assert SM.weld_rows(welds, units='in')[1][0][6] == '-'
    given = ' '.join(SM.weld_notes(['135', '141', '135'], 'ISO 5817-C'))
    assert 'PROCESS NUMBERS PER ISO 4063 (135 = MAG, 141 = TIG). WELD QUALITY ISO 5817-C.' in given
    assert '4063' not in ' '.join(SM.weld_notes(['GMAW']))                       # not an ISO 4063 number


def test_weldment_draws_without_a_material(tmp_path):
    import make_sample
    tails = {}
    for name, more in (('plain', {}), ('given', dict(weld_process='135', weld_quality='ISO 5817-C'))):
        s = dict(make_sample.wm201_spec(str(tmp_path)), **more); SM.make_weldment(s, str(tmp_path / f'{name}.pdf'))
        import fitz
        tails[name] = '\n'.join(p.get_text() for p in fitz.open(str(tmp_path / f'{name}.pdf')))
    assert '\n135' not in tails['plain'] and '4063' not in tails['plain'] and 'QUALITY' not in tails['plain'] and '2 PL' in tails['plain']
    assert '135 2 PL' in tails['given'] and 'WELD QUALITY ISO 5817-C' in tails['given']


def test_no_radius_no_number_and_no_k_on_the_drawing():
    """rules 78, 83b: a radius nobody read is not made up; K is an engineering value and is nowhere on the drawing, wherever it is from."""
    dwg.set_units('in'); b = [dict(id='B1', angle=90, p0=(0, 0), p1=(0, 9), dir='UP')]
    assert SM.bend_note(None, b) == 'ALL BENDS 90°. INSIDE RADIUS NOT READ FROM THE MODEL.'
    assert SM.bend_note(None, [dict(b[0], r=1.0)]) == 'ALL BENDS 90°. INSIDE RADII PER BEND TABLE.'
    spec = dict(units='in', sheet_metal=dict(material='Steel', cut='laser', thickness_mm=.0598 * IN, bends=b))
    SM.part_setup(spec); sm = spec['sheet_metal']; said = ' '.join(spec['notes'])
    assert sm['_r'] is None and any('no inside radius was read for B1' in w for w in sm['_radius_unread'])
    assert 'K =' not in said and 'ASSUMED' not in said
    for gone in ('CUT FROM', 'ROLLING', 'OWN BEND', 'R0.071'):
        assert gone not in said
    row = lambda g, r: [t[3] for t in _table_text(b, g, r)]
    said = row(sm['_g'], None); assert 'NOT READ' in said and said.count('-') == 2 and not {'K', '0.40'} & set(said) and not any('ASSUMED' in t or 'K =' in t for t in said)
    given = dict(units='in', sheet_metal=dict(material='Steel', cut='laser', thickness_mm=.0598 * IN, bends=b, radius=1.5, k=.44)); SM.part_setup(given)
    said = given['notes'] + row(given['sheet_metal']['_g'], 1.5)
    assert not any(t in ('K', '0.44') or 'K =' in t or 'ASSUMED' in t for t in said)


def _table_text(bends, g, r):
    sh = dwg.Sheet(); SM.bend_table(sh, 100, 200, bends, g, r)
    return [it for it in sh.items if it[0] == 'tx']
