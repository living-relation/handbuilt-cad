"""Sheet metal and weldment drawings (DRAWING-RULES 74-97, 99, the owner's template of 2026-12-21): gauge table, MATERIAL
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
    assert g['name'] == '16 GA' and g['t'] == pytest.approx(.0598) and g['tol'] == .0045
    assert g['material'] == 'steel_hr'                        # the usual pick when Claude makes the model (owner, 2026-12-21)
    assert g['v_die_mm'] == 12 and g['ri'] == pytest.approx(.071, abs=.001)
    assert SM.gauge('cold rolled', 16)['ri'] == pytest.approx(.076, abs=.001)
    assert g['min_flange'] == pytest.approx(4 * .0598, abs=.001)                 # universal 4t, no die-based limit
    assert SM.gauge('mild steel', '10 GA')['t'] == pytest.approx(.1345)
    assert SM.gauge('aluminum', '.063')['tol'] == .0035
    assert SM.gauge('5052', 0.063)['name'] == '.063'
    with pytest.raises(SM.GaugeError):
        SM.gauge('steel', '13 GA')
    with pytest.raises(SM.GaugeError):
        SM.gauge('titanium', '.063')
    assert SM.gauge('galvanized', 16)['t'] == pytest.approx(.0635)
    assert SM.gauge('304', 16)['t'] == pytest.approx(.0625) and SM.gauge('304', 16)['k'] == .45
    assert any('6061-T6' in w for w in SM.stock_warnings(SM.gauge('6061-T6', '.063')))
    with pytest.raises(SM.GaugeError, match='seldom stocked'):
        SM.gauge('steel_hr', 20)
    assert SM.gauge('crs', 20)['tol'] == .0015 and SM.gauge('galv', 14)['tol'] == .006
    assert SM.stock_warnings(SM.gauge('steel_hr', 16)) == []
    assert 'steel_hr, steel_cr or galv' in SM.stock_warnings(SM.gauge('steel', 16))[0]      # too vague for a stock tolerance
    assert SM.pick_gauge('steel', 1.5)['name'] == '16 GA'
    assert SM.pick_gauge('aluminum', 2.0)['name'] == '.080'


def test_material_prints_the_models_own_words():
    """rule 76 (the owner, 2026-12-24: "if it's not in the model don't draw it don't annotate it don't guess"): the words, the
    gauge and its stock tolerance; a standard only when the grade is named; plain steel gets no tolerance, because hot rolled,
    cold rolled and galvanized sheet differ."""
    line = lambda w, g='16 GA', u='in': SM.material_line(w, g, u)
    assert line('Steel') == '16 GA (.060) STEEL' and line('Steel, Mild') == '16 GA (.060) STEEL, MILD'
    assert line('Stainless Steel') == '16 GA (.063 ±.004) STAINLESS STEEL'
    assert line('Stainless Steel AISI 304') == '16 GA (.063 ±.004)\nSTAINLESS STEEL AISI 304, ASTM A240'
    assert line('316 Stainless') == '16 GA (.063 ±.004) 316 STAINLESS'                    # a grade whose standard was not read
    assert line('Aluminum', '.063') == 'ALUMINUM .063 ±.0035' and line('5052', '.063') == 'AL 5052 .063 ±.0035\nASTM B209'
    assert line('7075-T6 Aluminum', '.063') == '7075-T6 ALUMINUM .063'                    # its tolerance table was not read
    assert line('Steel, Galvanized') == '16 GA (.064 ±.003) STEEL, GALVANIZED'
    assert line('ASTM A1011 CS Type B', u='mm') == '16 GA (1.52 ±0.11) ASTM A1011 CS TYPE B'      # a standard already said is not said twice
    assert SM.material_key('A1011 SS Grade 36') == 'steel_hr'                             # SS here is structural steel
    for w in ('Steel', 'Stainless Steel', 'Aluminum', 'Copper', 'galvanized', 'crs', 'hot rolled steel'):
        assert SM.read_material(w)['spec'] == '', w


def test_a_picked_material_prints_its_standard():
    assert SM.material_line('steel_hr', '16 GA') == '16 GA (.060 ±.0045) HOT ROLLED STEEL\nASTM A1011'
    assert SM.material_line('steel_cr', '16 GA') == '16 GA (.060 ±.0025) COLD ROLLED STEEL\nASTM A1008'
    assert SM.material_line('galv', '16 GA') == '16 GA (.064 ±.003) GALVANIZED STEEL\nASTM A653'
    assert SM.material_line('ss304', '16 GA') == '16 GA (.063 ±.004) SS 304\nASTM A240'
    assert SM.material_line('al5052', '.063') == 'AL 5052-H32 .063 ±.0035\nASTM B209'
    assert SM.material_line('al6061', '.063') == 'AL 6061-T6 .063 ±.0035\nASTM B209'
    for k in SM.MATERIAL_CHOICES:                                                         # never a finish, temper or type nobody named
        assert not any(w in SM.read_material(k)['words'] + SM.read_material(k)['spec'] for w in ('2B', 'TYPE B', 'G90'))


def test_plain_steel_prints_the_models_own_thickness():
    """no tolerance is printed, so the drawing may not print the gauge's nominal in place of the model's size."""
    g = SM.gauge_from_model('Steel', 1.5)
    assert g['name'] == '16 GA' and SM.material_line('Steel', g, 'mm') == '16 GA (1.50) STEEL'
    assert SM.gauge_from_model('Steel', .0359 * IN)['name'] == '20 GA'                    # only cold rolled comes this thin
    with pytest.raises(SM.SheetMetalQuestion):
        SM.gauge_from_model('Steel', 2.3)


def test_sheet_tolerance_block_is_the_simple_block():
    """rules 58, 77 (the owner, 2026-12-22): the one simple block, cut process and press brake combined."""
    t = SM.sheet_tol_block('in', SM.gauge('steel', 16)['t_mm'])
    assert t == dwg.tol_block('in', 'laser, press_brake') and '.XXX  ±.010' in t and 'ANGLES ±1°' in t
    thick = SM.sheet_tol_block('in', SM.gauge('steel', 7)['t_mm'], long_bends=True)
    assert '.XXX  ±.010' in thick and 'ANGLES ±2°' in thick
    mm = SM.sheet_tol_block('mm', 1.5)
    assert mm.startswith('DIMENSIONS ARE IN MILLIMETERS') and 'X.XX  ±0.25' in mm
    dwg.check_tol(t, 'in'); dwg.check_tol(mm, 'mm')        # neither names the other sheet's units
    assert '.XX   ±.06' in SM.sheet_tol_block('in', 1.5, cut='plasma')
    with pytest.raises(SM.SheetMetalQuestion) as q:
        SM.sheet_tol_block('in', 1.5, cut=None)
    assert q.value.key == 'cut' and 'laser' in q.value.choices


def test_gauge_and_material_come_from_the_model():
    assert SM.gauge_from_model('steel', .0598 * IN)['name'] == '16 GA'
    assert SM.gauge_from_model('steel', .062 * IN)['name'] == '16 GA'          # inside 16 GA's ±.005 band
    with pytest.raises(SM.SheetMetalQuestion) as q:                            # an odd thickness: confirm or redo
        SM.gauge_from_model('steel', .090 * IN)
    assert q.value.key == 'gauge' and 'confirm the odd thickness (nonstandard)' in q.value.choices
    with pytest.raises(SM.SheetMetalQuestion):                                 # named gauge disagrees with the model
        SM.gauge_from_model('steel', .0747 * IN, '16 GA')
    assert [h['name'] for h in SM.match_gauge('aluminum', .0942 * IN)] == ['.090', '.100']   # the one real overlap
    with pytest.raises(SM.SheetMetalQuestion) as q:
        SM.gauge_from_model('aluminum', .0942 * IN)
    assert q.value.choices == ['.090', '.100']
    with pytest.raises(SM.SheetMetalQuestion) as q:                            # no material in the model: user picks
        SM.material_key(None)
    assert q.value.key == 'material' and q.value.choices[0].startswith('steel_hr')
    spec = dict(units='in', sheet_metal=dict(material='steel', cut='laser', thickness_mm=.0598 * IN, radius=.120 * IN))
    SM.part_setup(spec)                                                        # the model's radius is drawn as modeled,
    assert 'R.12 INSIDE' in spec['notes'][1] and spec['sheet_metal']['_problems'] == []   # never flagged (no tooling checks)
    assert SM.gauge('steel', 16)['min_flange'] == round(4 * .0598, 3)          # universal 4t, no die-based limit
    ns = SM.nonstandard_row('steel', .090 * IN, .005)
    assert SM.material_line('steel', ns) == '(.090 ±.005) STEEL, NONSTANDARD'
    assert SM.material_line('steel', SM.nonstandard_row('steel', .090 * IN)) == '(.090) STEEL, NONSTANDARD'      # no tolerance given


def test_a_matched_gauge_always_holds_the_model():
    """rule 74 (reported from SR Drawing, 2026-12-24): a 1.5 mm aluminum model matched .063 and printed 1.60 ±0.09, which
    does not hold 1.5 mm. A size matches only inside the tolerance the drawing prints."""
    assert SM.match_gauge('aluminum', 1.5) == [] and SM.match_gauge('al6061', 1.5) == []
    with pytest.raises(SM.SheetMetalQuestion, match=r'1\.50 mm') as q:
        SM.gauge_from_model('aluminum', 1.5)
    assert q.value.choices == ['redo the model at .063', 'redo the model at .050', 'confirm the odd thickness (nonstandard)']
    with pytest.raises(SM.SheetMetalQuestion) as q:                            # naming the gauge does not get round it
        SM.gauge_from_model('aluminum', 1.5, '.063')
    assert q.value.choices == ['redo the model at .063', 'confirm the odd thickness (nonstandard)']
    for mk in SM.MATERIAL_CHOICES:
        for t in (.5, .6, .7, .8, .9, 1, 1.2, 1.25, 1.5, 1.6, 2, 2.5, 3, 3.2, 4, 5):
            for g in SM.match_gauge(mk, t):
                nom, tol = round(g['t_mm'], 2), float(SM._tol_txt(g['tol'], 'mm'))      # as MATERIAL prints them
                assert nom - tol - 1e-9 <= t <= nom + tol + 1e-9, (mk, t, g['name'])


def test_a_real_gauge_converted_to_mm_still_matches():
    """rounding noise never turns a real gauge into 'fits none': every size, kept to 2 or more places in mm or 3 in inches."""
    for mk in SM.MATERIAL_CHOICES:
        for g in SM.gauges(mk):
            for t in (g['t_mm'], round(g['t_mm'], 3), round(g['t_mm'], 2), round(g['t'], 3) * IN):
                assert SM.gauge_from_model(mk, t)['name'] == g['name'], (mk, g['name'], t)
            for edge in (g['t'] - g['tol'], g['t'] + g['tol']):                 # the band's own edge, off by number noise
                assert g['name'] in [h['name'] for h in SM.match_gauge(mk, round(edge * IN, 3))]
                assert g['name'] in [h['name'] for h in SM.match_gauge(mk, edge * IN + math.copysign(1e-5, edge - g['t']))]


def test_weldment_tolerance_block_is_the_simple_block():
    t = SM.weldment_tol_block('in', 'welded_sheet')
    assert t == dwg.tol_block('in', 'welded_sheet') and '.XX   ±.06' in t and 'ISO' not in t and "'" not in t
    assert '.XX   ±.13' in SM.weldment_tol_block('in', 'large_weldment')
    dwg.check_tol(t, 'in'); dwg.check_tol(SM.weldment_tol_block('mm', 'large_weldment'), 'mm')
    with pytest.raises(dwg.ProcessQuestion):      # the kind is never guessed
        SM.weldment_tol_block('in', 'laser cut, welded')


def test_bend_math():
    t, r, k = 1.519, 1.930, 0.40
    ba = SM.bend_allowance(90, r, t, k)
    assert ba == pytest.approx(math.pi / 2 * (r + k * t))
    assert SM.bend_deduction(90, r, t, k) == pytest.approx(2 * (r + t) - ba)


def test_stock_sheet_fit():
    assert SM.stock_fit(6.8 * IN, 3.9 * IN) == '48 x 96'
    assert SM.stock_fit(50 * IN, 100 * IN) == '60 x 120'
    assert SM.stock_fit(70 * IN, 100 * IN) is None
    assert SM.stock_fit(1100, 2100, 'mm') == '1250 x 2500'


def test_weld_size_letters():
    dwg.set_units('in')
    assert SM.weld_size(('z', .125 * IN)) == 'z.125'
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
    assert SM.bend_note(r, [dict(angle=90), dict(angle=90)]) == 'ALL BENDS 90°, R.071 INSIDE UNLESS NOTED.'
    assert SM.bend_note(r, [dict(angle=45)]) == 'ALL BENDS 45°, R.071 INSIDE UNLESS NOTED.'
    assert SM.bend_note(r, [dict(angle=90), dict(angle=135)]).startswith('BEND ANGLES PER BEND TABLE. ALL BENDS R.071')
    spec = dict(units='in', sheet_metal=dict(material='steel', cut='laser', thickness_mm=.0598 * IN, bends=[dict(id='B1')]))
    with pytest.raises(SM.GaugeError, match='no angle'):
        SM.part_setup(spec)


def test_bend_style_by_units():
    assert SM.bend_style('in') == SM.bend_style('mm') == 'bend' and dwg.STY['bend'][1]      # dashed on every sheet (the owner, 2027-01-01: "Bend lines must be dashed")


def test_flat_problems_flags_hole_near_bend():
    from build123d import Rectangle, Circle, extrude
    g = SM.gauge('steel', 16)
    f = Rectangle(100, 60).translate((50, 30)) - Circle(2.5).translate((51.5, 30))
    flat = extrude(f, g['t_mm'])
    probs = SM.flat_problems(flat, [dict(id='B1', p0=(50, 0), p1=(50, 60))], g)
    assert any(p['what'] == 'hole too close to bend B1' for p in probs)
    ok = SM.flat_problems(extrude(Rectangle(100, 60).translate((50, 30)), g['t_mm']), [dict(id='B1', p0=(50, 0), p1=(50, 60))], g)
    assert ok == []


def test_sample_part_and_weldment(tmp_path):
    """the approved template: SM-101 (formed sheet + FLAT PATTERN sheet) and WM-201 build with ok check reports."""
    import make_sample
    make_sample.main(str(tmp_path))
    ck = json.load(open(tmp_path / 'SM-101.checks.json'))
    assert ck['ok'] and ck['sheets'] == 2
    sm = ck['sheet_metal']
    assert sm['gauge'] == '16 GA' and sm['stock_sheet'] == '48 x 96' and sm['limit_problems'] == []
    assert sm["mode"] == "standard" and sm["release_ok"] and sm["model_problems"] == []
    assert sm['material'] == 'steel_hr' and sm['cut'] == 'laser' and sm['stock_warnings'] == []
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


def test_relief_check_on_the_flat_pattern():
    """rule 86: a tab bend with flat material beside its ends needs a relief at least t + R wide past the bend zone."""
    import geom as G
    g = SM.gauge('steel', 16)
    good, _, bends = G.flat()
    assert [p for p in SM.flat_problems(good, bends, g) if 'relief' in p['what']] == []
    bad, _, bends = G.flat(reliefs=False)
    probs = [p['what'] for p in SM.flat_problems(bad, bends, g) if 'relief' in p['what']]
    assert probs == ['no bend relief at B3 left end', 'no bend relief at B3 right end']


def test_model_that_fails_checks_asks_then_draws_draft_or_override(tmp_path):
    """rule 99: a user's model that fails the checks is never fixed by the drawing; the user picks: fix the model
    (no drawing), a DRAFT marking what to fix, or an OVERRIDE drawn as modeled with no tolerances or standards."""
    import geom as G, make_sample, part
    from build123d import export_step
    f, _, bends = G.flat(reliefs=False); fl = str(tmp_path / 'bad-flat.step'); export_step(f, fl)

    def spec(mode):
        s = make_sample.sm101_spec(str(tmp_path)); s['sheet_metal'].update(flat=fl, bends=bends, mode=mode); return s
    with pytest.raises(SM.SheetMetalQuestion) as q:
        part.make_part(spec(None), str(tmp_path / 'q.pdf'))
    assert q.value.key == 'mode' and 'NO BEND RELIEF AT B3 LEFT END' in str(q.value)
    part.make_part(spec('draft'), str(tmp_path / 'd.pdf'))
    ck = json.load(open(tmp_path / 'd.checks.json')); sm = ck['sheet_metal']
    assert sm['mode'] == 'draft' and sm['draft'] and not sm['release_ok'] and len(sm['model_problems']) == 2
    assert ck['notes'][-1] == SM.DRAFT_NOTE and '.XXX' in ck['tol_block']
    part.make_part(spec('override'), str(tmp_path / 'o.pdf'))
    ck = json.load(open(tmp_path / 'o.checks.json')); sm = ck['sheet_metal']
    assert sm['mode'] == 'override' and not sm['draft'] and not sm['release_ok']
    assert ck['tol_block'] == dwg.NO_TOL_TEXT and ck['notes'][-1] == SM.OVERRIDE_NOTE
    assert not any('ASTM' in n or '±' in n for n in ck['notes'])
    g = SM.gauge('steel', 16)
    assert SM.material_line('steel_hr', SM.gauge('steel_hr', 16), 'in', tol=False) == '16 GA (.060) HOT ROLLED STEEL'
    with pytest.raises(ValueError):                                             # only draft or override
        part.make_part(spec('as-is'), str(tmp_path / 'x.pdf'))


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
    assert rows[0] == ['W1', 'FILLET', 'ARROW', 'z.08', 'FULL', '4', '135']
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
    assert spec['tol'] == dwg.tol_block('mm', 'saw, press_brake') and sm['_problems'] == [] and sm['_warnings'] == []
    assert 'grain' not in sm                                                      # never set by the program (rule 85)
    for missing in ('radius', 'k'):
        with pytest.raises(SM.GaugeError, match=missing):
            SM.part_setup(_bar(**{missing: None}))
    with pytest.raises(SM.SheetMetalQuestion) as q:                               # milled copper: from bar or sheet?
        SM.part_setup(_bar(cut='machined'))
    assert q.value.key == 'stock' and q.value.choices[0].startswith('bar') and q.value.choices[1] == 'sheet'
    assert SM.part_setup(_bar(cut='machined', stock='bar'))['bar']
    assert SM.part_setup(_bar(stock_width_mm=20))['width_mm'] == 20
    with pytest.raises(SM.SheetMetalQuestion) as q:                               # the blank does not fit the bar
        SM.part_setup(_bar(stock_width_mm=12))
    assert q.value.key == 'mode' and 'WIDER THAN THE 3.00 X 12.00 BAR' in str(q.value)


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


def test_a_narrow_slit_is_named_and_is_still_no_relief():
    """rule 86 (ST185 FB-117): a saw slit parts the metal beside a bend but is too narrow for a relief, even when it runs
    past the bend zone. The message names the slit and its width; it no longer says there is nothing there."""
    past_txt = 'MAKE IT AT LEAST 4.00 WIDE, RUNNING 0.51 PAST THE BEND ZONE'
    for past, got in ((0, '0.00'), (.6, '0.51')):
        with pytest.raises(SM.SheetMetalQuestion) as q:
            SM.part_setup(_bar(**_slit_bar(.5, past)))
        for end in ('BOTTOM', 'TOP'):
            assert f'SLIT AT B1 {end} END IS TOO NARROW FOR A BEND RELIEF (0.50 WIDE, {got} PAST THE BEND ZONE): {past_txt}' in str(q.value)
        assert 'NO BEND RELIEF' not in str(q.value)
    def reliefs(w, past):
        spec = _bar(mode='draft', **_slit_bar(w, past)); SM.part_setup(spec)
        return [p['what'] for p in spec['sheet_metal']['_problems'] if 'relief' in p['what']]
    assert reliefs(4, .6) == []                                                  # 4 wide and past the zone: a real relief
    assert reliefs(4, 0) == [f'bend relief at B1 {e} end too narrow or too short' for e in ('bottom', 'top')]


def test_hole_problem_says_edge_or_inside_corner():
    """rule 86: the distance is to the nearest outline point; at a slit's inside corner the message says so. Limits print
    unrounded in mm (2t of 3 mm is 6.00, not 5.99)."""
    with pytest.raises(SM.SheetMetalQuestion) as q:
        SM.part_setup(_bar(**_slit_bar(.5, 0)))
    assert 'HOLE TOO CLOSE TO THE INSIDE CORNER OF A SLIT OR NOTCH: 2.' in str(q.value) and 'CLOSE TO EDGE' not in str(q.value)
    assert 'HOLE TOO CLOSE TO BEND B1: 1.50 (MIN 6.00)' in str(q.value)
    from build123d import Rectangle, Circle, extrude
    f = extrude(Rectangle(60, 15) - Circle(2.5).translate((-25.5, 0)), 3)         # 2 mm of metal to a straight edge
    p, = SM.flat_problems(f, [], dict(SM.gauge('steel', '11 GA'), t=3 / IN, t_mm=3.0))
    assert SM.problem_text(p, 'mm') == 'HOLE TOO CLOSE TO EDGE: 2.00 (MIN 3.18)'
    assert SM.problem_text(p, 'in') == 'HOLE TOO CLOSE TO EDGE: .079 (MIN .125)'


def _accept_all(sm, **kw):
    return [dict(dict(check=SM.problem_text(p, 'mm'), where=p['where'], by='DG', date='2026-12-23', reason='fits the ECU'), **kw)
            for p in sm['_problems']]


def _fb117(**kw):
    """the five-problem bar as a draft spec, its problems found."""
    spec = _bar(**dict(_slit_bar(.5, 0), mode='draft', **kw)); SM.part_setup(spec); return spec['sheet_metal']


def test_only_problems_accepted_by_name_leave_the_stop_list():
    """rule 99 (the owner, 2026-12-23): each accepted problem is matched by its whole line and its place; the rest still stop."""
    acc = _accept_all(_fb117()); assert len(acc) == 5
    spec = _bar(accepted=acc, **_slit_bar(.5, 0)); SM.part_setup(spec); sm = spec['sheet_metal']      # no mode: a release drawing
    assert sm['_problems'] == [] and len(sm['_accepted']) == 5 and sm['_mode'] is None and sm['_unused'] == []
    assert spec['tol'] == dwg.tol_block('mm', 'saw, press_brake') and SM.DRAFT_NOTE not in spec['notes']
    with pytest.raises(SM.SheetMetalQuestion) as q:                               # one left out: it alone stops the drawing
        SM.part_setup(_bar(accepted=acc[:-1], **_slit_bar(.5, 0)))
    assert 'fails 1 sheet metal' in str(q.value) and 'HOLE TOO CLOSE TO BEND B2: 4.70 (MIN 6.00) at [56.7, 7.5]' in str(q.value)


def test_an_acceptance_does_not_follow_a_problem_that_changes():
    acc = _accept_all(_fb117())
    with pytest.raises(SM.SheetMetalQuestion) as q:                               # the slits now stop short, inside the zone
        SM.part_setup(_bar(accepted=acc, **_slit_bar(.5, -.4)))
    assert '(0.50 WIDE, ENDS 0.40 INSIDE THE BEND ZONE)' in str(q.value)
    moved = [dict(a, where=[a['where'][0] + 1, a['where'][1]]) for a in acc]       # the right words at another place
    with pytest.raises(SM.SheetMetalQuestion, match='fails 5'):
        SM.part_setup(_bar(accepted=moved, **_slit_bar(.5, 0)))
    good = _bar(accepted=acc); SM.part_setup(good)                                # a sound model: nothing accepted, all listed
    assert good['sheet_metal']['_accepted'] == [] and len(good['sheet_metal']['_unused']) == 5


def test_relief_that_is_too_small_prints_its_size():
    sm = _bar(**dict(_slit_bar(3, .6), mode='draft')); SM.part_setup(sm)
    got = [SM.problem_text(p, 'mm') for p in sm['sheet_metal']['_problems'] if 'relief' in p['what']]
    assert len(got) == 2 and all('(3.00 WIDE, 0.51 PAST THE BEND ZONE): MAKE IT AT LEAST 4.00 WIDE' in g for g in got)


def test_only_a_shape_limit_can_be_accepted():
    """a blank wider than its bar (rule 75) is not a shape limit: accepting it changes nothing."""
    a = [dict(check='FLAT BLANK IS WIDER THAN THE 3.00 x 12.00 BAR', where=[0, 0], by='DG', date='2026-12-23', reason='x')]
    with pytest.raises(SM.SheetMetalQuestion, match='WIDER THAN'):
        SM.part_setup(_bar(stock_width_mm=12, accepted=a))


@pytest.mark.parametrize('bad, why', [(dict(by=''), 'no by'), (dict(reason=''), 'no reason'), (dict(date='12/23/2026'), 'YYYY-MM-DD'),
                                      (dict(date='2099-01-01'), 'future'), (dict(by='CLAUDE'), 'initials'), (dict(where=[1]), 'where must be')])
def test_an_acceptance_needs_who_when_and_why(bad, why):
    with pytest.raises(ValueError, match=why):
        SM.part_setup(_bar(accepted=_accept_all(_fb117(), **bad), **_slit_bar(.5, 0)))


def test_release_and_draft_sheets_show_accepted_problems(tmp_path):
    import make_sample, part, fitz
    acc = _accept_all(_fb117())

    def build(name, **kw):
        s = make_sample.cb102_spec(str(tmp_path)); s.pop('dims'); s['sheet_metal'].update(_slit_bar(.5, 0), **kw)
        part.make_part(s, str(tmp_path / f'{name}.pdf'))
        ck = json.load(open(tmp_path / f'{name}.checks.json')); doc = fitz.open(str(tmp_path / f'{name}.pdf'))
        return ck, [' '.join(p.get_text().split()) for p in doc]
    ck, txt = build('release', accepted=acc); sm = ck['sheet_metal']
    assert ck['ok'] and ck['layout_overlaps'] == [] and sm['release_ok'] and sm['mode'] == 'standard' and sm['model_problems'] == []
    assert [(a['by'], a['date'], a['reason']) for a in sm['accepted']] == [('DG', '2026-12-23', 'fits the ECU')] * 5
    assert 'ACCEPTED AS DESIGNED:' in txt[1] and txt[1].count('ACCEPTED DG 2026-12-23') == 5
    assert 'DRAFT' not in ' '.join(txt) and 'MAKE IT' not in txt[1] and 'MODEL PROBLEMS' not in txt[1]
    ck, txt = build('mixed', accepted=acc[:3], mode='draft'); sm = ck['sheet_metal']                  # part accepted: still a draft
    assert not sm['release_ok'] and len(sm['model_problems']) == 2 and len(sm['accepted']) == 3 and ck['layout_overlaps'] == []
    assert 'DRAFT - NOT FOR FABRICATION' in txt[1] and 'MODEL PROBLEMS TO FIX BEFORE RELEASE:' in txt[1]
    assert txt[1].count('ACCEPTED DG 2026-12-23') == 3


def test_draft_with_five_problems_fits_the_sheet(tmp_path, monkeypatch):
    """rule 99 (ST185 FB-117): a long problem list goes beside the notes, not off the sheet, and each flag is readable:
    no two on one spot (one hole can have two problems) and none on a text."""
    import make_sample, part
    seen = {}; real = SM.problem_flags

    def flags(sh, P, probs, s):
        a = len(sh.items); real(sh, P, probs, s); seen.update(sh=sh, a=a, b=len(sh.items), n=len(probs))
    monkeypatch.setattr(SM, 'problem_flags', flags)
    s = make_sample.cb102_spec(str(tmp_path)); s.pop('dims'); s['sheet_metal'].update(_slit_bar(.5, 0), mode='draft')
    part.make_part(s, str(tmp_path / 'd.pdf'))
    ck = json.load(open(tmp_path / 'd.checks.json'))
    assert ck['layout_overlaps'] == [] and seen['n'] == 5 and len(ck['sheet_metal']['model_problems']) == 5
    tx = [(i, dwg._text_box(it)) for i, it in enumerate(seen['sh'].items) if it[0] == 'tx' and str(it[3]).strip()]
    mine = [(i, b) for i, b in tx if seen['a'] <= i < seen['b']]
    assert len(mine) == 5
    for i, b in mine:
        assert not [j for j, c in tx if j != i and b[0] < c[2] and c[0] < b[2] and b[1] < c[3] and c[1] < b[3]]


def test_bar_never_prints_a_sheet_spec():
    spec = _bar(material='steel', k=None); SM.part_setup(spec)
    assert spec['material'] == '3.00 x 15.00 STEEL\nFLAT BAR' and spec['sheet_metal']['_g']['k'] == .40
    assert any('no material spec' in w for w in spec['sheet_metal']['_warnings'])
    spec = _bar(material='steel', spec='ASTM A36'); SM.part_setup(spec)
    assert spec['material'].endswith('FLAT BAR, ASTM A36') and spec['sheet_metal']['_warnings'] == []


def test_copper_sheet_needs_the_user_to_confirm_its_thickness():
    with pytest.raises(SM.SheetMetalQuestion) as q:
        SM.part_setup(_bar(cut='laser', stock='sheet'))
    assert q.value.key == 'gauge'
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
    assert sm['stock'] == 'bar' and sm['bar_mm'] == [3.0, 15.0] and sm['stock_sheet'] is None and sm['release_ok']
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
    assert sm['_r'] is None and any('no inside radius was read for B1' in w for w in sm['_warnings'])
    assert 'K =' not in said and 'ASSUMED' not in said
    for gone in ('CUT FROM', 'ROLLING', 'OWN BEND', 'R.071'):
        assert gone not in said
    row = lambda g, r: [t[3] for t in _table_text(b, g, r)]
    said = row(sm['_g'], None); assert 'NOT READ' in said and said.count('-') == 2 and not {'K', '.40'} & set(said) and not any('ASSUMED' in t or 'K =' in t for t in said)
    given = dict(units='in', sheet_metal=dict(material='Steel', cut='laser', thickness_mm=.0598 * IN, bends=b, radius=1.5, k=.44)); SM.part_setup(given)
    said = given['notes'] + row(given['sheet_metal']['_g'], 1.5)
    assert not any(t in ('K', '.44') or 'K =' in t or 'ASSUMED' in t for t in said)


def _table_text(bends, g, r):
    sh = dwg.Sheet(); SM.bend_table(sh, 100, 200, bends, g, r)
    return [it for it in sh.items if it[0] == 'tx']
