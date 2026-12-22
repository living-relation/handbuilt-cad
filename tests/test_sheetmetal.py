"""Sheet metal and weldment drawings (DRAWING-RULES 74-97, 99, the owner's template of 2026-12-21): gauge table, MATERIAL
line, tolerance blocks, bend math, stock sheets, flat-pattern checks, ISO 2553 system B weld sizes, and the sample
part (SM-101, formed sheet + FLAT PATTERN sheet) and weldment (WM-201) built end to end."""
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
import dwg  # noqa: E402
import sheetmetal as SM  # noqa: E402

IN = 25.4


def test_gauge_table_standard_stock_only():
    g = SM.gauge('steel', 16)
    assert g['name'] == '16 GA' and g['t'] == pytest.approx(.0598) and g['tol'] == .0045
    assert g['material'] == 'steel_hr'                        # mild steel defaults to hot rolled (owner, 2026-12-21)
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
        SM.gauge('steel', 20)
    assert SM.gauge('crs', 20)['tol'] == .0015 and SM.gauge('galv', 14)['tol'] == .006
    assert SM.stock_warnings(SM.gauge('steel', 16)) == []
    assert SM.pick_gauge('steel', 1.5)['name'] == '16 GA'
    assert SM.pick_gauge('aluminum', 2.0)['name'] == '.080'


def test_material_line_two_lines_with_stock_tolerance():
    assert SM.material_line('steel', '16 GA') == '16 GA (.060 ±.0045) STEEL\nHR, ASTM A1011 CS TYPE B'
    assert SM.material_line('crs', '16 GA') == '16 GA (.060 ±.0025) STEEL\nCR, ASTM A1008 CS TYPE B'
    assert SM.material_line('stainless', '16 GA').startswith('16 GA (.063 ±.004) SS 304\nASTM A240')
    assert SM.material_line('aluminum', '.063') == 'AL 5052-H32 .063 ±.0035\nASTM B209'
    assert SM.material_line('steel', '16 GA', 'mm').startswith('16 GA (1.52 ±0.11) STEEL')


def test_sheet_tolerance_block_follows_thickness_and_units():
    t = SM.sheet_tol_block('in', SM.gauge('steel', 16)['t_mm'])
    assert 'CUT FEATURES (LASER)' in t and '±.005' in t and '±.015' in t and '±.030' in t and 'BEND ANGLES ±1°' in t
    assert '.X ' not in t and t.endswith('INTERPRET PER ASME Y14.5-2018')
    thick = SM.sheet_tol_block('in', SM.gauge('steel', 7)['t_mm'], long_bends=True)
    assert '±.040' in thick and 'BEND ANGLES ±2°' in thick and 'T > .13' in thick
    mm = SM.sheet_tol_block('mm', 1.5)
    assert mm.startswith('DIMENSIONS ARE IN MILLIMETERS') and '±0.13' in mm and '±0.8' in mm
    dwg.check_tol(t, 'in'); dwg.check_tol(mm, 'mm')        # neither names the other sheet's units
    assert 'CUT FEATURES (PLASMA)' in SM.sheet_tol_block('in', 1.5, cut='plasma') and '±.030' in SM.sheet_tol_block('in', 1.5, cut='plasma')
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
    old = SM.MODEL_SLOP_IN; SM.MODEL_SLOP_IN = .002                            # a loose model: fits two sizes
    try:
        assert [h['name'] for h in SM.match_gauge('crs', .0269 * IN)] == ['24 GA', '22 GA']
        with pytest.raises(SM.SheetMetalQuestion) as q:
            SM.gauge_from_model('crs', .0269 * IN)
        assert set(q.value.choices) == {'24 GA', '22 GA'}
    finally:
        SM.MODEL_SLOP_IN = old
    with pytest.raises(SM.SheetMetalQuestion) as q:                            # no material in the model: user picks
        SM.material_key(None)
    assert q.value.key == 'material' and q.value.choices[0].startswith('steel_hr')
    spec = dict(units='in', sheet_metal=dict(material='steel', cut='laser', thickness_mm=.0598 * IN, radius=.120 * IN))
    SM.part_setup(spec)                                                        # the model's radius is drawn as modeled,
    assert 'R.120 INSIDE' in spec['notes'][1] and spec['sheet_metal']['_problems'] == []   # never flagged (no tooling checks)
    assert SM.gauge('steel', 16)['min_flange'] == round(4 * .0598, 3)          # universal 4t, no die-based limit
    ns = SM.nonstandard_row('steel', .090 * IN, .005)
    assert SM.material_line('steel', ns) == '(.090 ±.005) STEEL, NONSTANDARD\nHR, ASTM A1011 CS TYPE B'


def test_weldment_tolerance_block_iso13920_bf():
    t = SM.weldment_tol_block('in')
    assert 'ISO 13920-BF' in t and '.08-1.18 ±.04' in t and "±45'" in t
    dwg.check_tol(t, 'in')
    m = SM.weldment_tol_block('mm')
    assert '2-30 ±1' in m and '1000-2000 ±4' in m
    dwg.check_tol(m, 'mm')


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
    assert SM.weld_size(('a', 3.0)) == 'a3.0'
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
    assert SM.bend_style('in') == 'phantom' and SM.bend_style('mm') == 'thin'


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
    assert sm['bends'] == ['B1', 'B2', 'B3'] and sm['bend_line_style'] == 'phantom'
    assert 'SHEET METAL TOLERANCES (T ≤ .13):' in ck['tol_block']
    wk = json.load(open(tmp_path / 'WM-201.checks.json'))
    assert wk['ok'] and wk['weld_system'] == 'ISO 2553:2019 system B' and wk['welds'] == 3
    assert wk['not_ballooned_items'] == [] and wk['layout_overlaps'] == []
    assert [r[0] for r in wk['cut_list']] == ['1', '2', '3', '4'] and wk['cut_list'][2][5:] == ['45°', '45°']
    assert 'ISO 13920-BF' in wk['tol_block']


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
    f, _, _ = G.flat(reliefs=False); fl = str(tmp_path / 'bad-flat.step'); export_step(f, fl)

    def spec(mode):
        s = make_sample.sm101_spec(str(tmp_path)); s['sheet_metal'].update(flat=fl, mode=mode); return s
    with pytest.raises(SM.SheetMetalQuestion) as q:
        part.make_part(spec(None), str(tmp_path / 'q.pdf'))
    assert q.value.key == 'mode' and 'NO BEND RELIEF AT B3 LEFT END' in str(q.value)
    part.make_part(spec('draft'), str(tmp_path / 'd.pdf'))
    ck = json.load(open(tmp_path / 'd.checks.json')); sm = ck['sheet_metal']
    assert sm['mode'] == 'draft' and sm['draft'] and not sm['release_ok'] and len(sm['model_problems']) == 2
    assert ck['notes'][-1] == SM.DRAFT_NOTE and 'SHEET METAL TOLERANCES' in ck['tol_block']
    part.make_part(spec('override'), str(tmp_path / 'o.pdf'))
    ck = json.load(open(tmp_path / 'o.checks.json')); sm = ck['sheet_metal']
    assert sm['mode'] == 'override' and not sm['draft'] and not sm['release_ok']
    assert ck['tol_block'] == dwg.NO_TOL_TEXT and ck['notes'][-1] == SM.OVERRIDE_NOTE
    assert not any('ASTM' in n or '±' in n for n in ck['notes'])
    g = SM.gauge('steel', 16)
    assert SM.override_material_line(g, 'in') == '16 GA (.060) STEEL'
    with pytest.raises(ValueError):                                             # only draft or override
        part.make_part(spec('as-is'), str(tmp_path / 'x.pdf'))


def test_user_typing_edits_and_adds_to_generated_notes():
    """the owner: users may add notes and references, and edit or drop generated ones, by typing."""
    gen = ['A.', 'B.', 'C.']
    assert SM.edit_notes(gen, {2: 'B EDITED.', '3': ''}, ['SEE SPEC 12.']) == ['A.', 'B EDITED.', 'SEE SPEC 12.']
    with pytest.raises(ValueError):
        SM.edit_notes(gen, {7: 'X'})
    spec = dict(units='in', notes_add=['REF: CUSTOMER PRINT 4411.'], notes_edit={4: ''},
                sheet_metal=dict(material='steel', cut='laser', thickness_mm=.0598 * IN))
    SM.part_setup(spec)
    assert spec['notes'][-1] == 'REF: CUSTOMER PRINT 4411.' and len(spec['notes']) == 4


def test_weld_table_numbers_and_merges_identical_welds(tmp_path):
    """rule 103: W1, W2 ... in the symbol tails; identical welds share a row and add their places; groove angle and
    root gap only in the table; the table touches no block."""
    import make_sample
    z = ('z', .08 * IN)
    welds = [dict(kind='fillet', size=z, places=2), dict(kind='V', angle=60, gap=1.6), dict(kind='fillet', size=z, places=2),
             dict(kind='fillet', side='both', size=z)]
    dwg.set_units('in'); nums, rows = SM.weld_rows(welds, '135', 'in')
    assert nums == ['W1', 'W2', 'W1', 'W3']
    assert rows[0][:7] == ['W1', 'FILLET', 'ARROW', 'z.080', 'FULL', '4', '135']
    assert rows[1][7:] == ['60°', '.063'] and rows[2][2] == 'BOTH'
    s = make_sample.wm201_spec(str(tmp_path))
    s['welds'][1] = dict(s['welds'][1], kind='V', angle=60, gap=1.6)
    with pytest.raises(SM.WeldSymbolError):                                    # angle and gap need the weld table
        SM.make_weldment(dict(s), str(tmp_path / 'x.pdf'))
    s['weld_table'] = True
    SM.make_weldment(s, str(tmp_path / 'w.pdf'))
    ck = json.load(open(tmp_path / 'w.checks.json'))
    assert ck['ok'] and ck['layout_overlaps'] == [] and ck['weld_numbers'] == ['W1', 'W2', 'W3']
    assert ck['weld_table'][1][7:] == ['60°', '.063']
