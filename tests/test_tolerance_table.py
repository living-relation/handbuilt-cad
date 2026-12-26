"""One simple tolerance block for every process (DRAWING-RULES 58; the owner 2026-12-22: "I liked it better when we
just used this", "a block like this for each process, including shared processes, as well as general one for
assemblies ... pick and choose, or combine them"). .X / .XX / .XXX rows (mm: X.X / X.XX), whole-degree angles,
ASME Y14.5 only, no ISO tables."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402
import sheetmetal as SM  # noqa: E402

PRINTED = ['MJF', 'mjf', 'PROCESS: MJF, PA12', 'HP Multi Jet Fusion', 'multi-jet', 'multijet', 'SLS',
           'sla resin', '3D print', '3D printed', '3d printing', '3D-printed', 'PA12', 'pa 12', 'PA-12', 'printed',
           'Printed part']
NOT_PRINTED = ['machined', 'CNC 6061-T6', 'milled', None, '', 'assembly', 'purchased', 'MJFX', 'PA120', 'SLAB',
               'FDMS', 'reprinted', 'blueprint', 'imprinted logo', 'SLSA', 'NYLON PA6']

# LOCKED. 'CAD' = the owner's pick of 2026-12-25 (R1 a): machined metal and the general block start with the numbers CAD
# programs ship (.XX ±.01, .XXX ±.005; not a standard). The rest (the owner, 2026-12-22: every block "needs to come from a standard ... and they should never change unless
# there's a need to reference a different or tighter standard"). The values are the standards' own table values in mm
# (X = over 2000 up to 4000 mm, X.X = over 30 up to 120 mm, X.XX = over 6 up to 30 mm; ISO 13920: 2 up to 30 mm).
# A value here changes ONLY together with the standard it is read from, and with a DECISIONS.md line that names the
# new standard and the owner's yes.
LOCKED_STD = {
    'CAD': (2.0, 0.3, 0.13),
    'ISO 2768-m': (2.0, 0.3, 0.2), 'ISO 2768-c': (4.0, 0.8, 0.5), 'ISO 2768-v': (8.0, 1.5, 1.0),
    'ISO 13920-B': (6.0, 2.0, 1.0),
}
LOCKED_CLASS = {
    'generic': 'CAD', 'mill': 'CAD', 'turn': 'CAD', 'saw': 'CAD', 'router': 'ISO 2768-m', 'laser': 'ISO 2768-m',
    'co2_laser': 'ISO 2768-m', 'punch': 'ISO 2768-m', 'pcb': 'ISO 2768-m',
    'waterjet': 'ISO 2768-c', 'press_brake': 'ISO 2768-c', 'mjf': 'ISO 2768-c', 'sls': 'ISO 2768-c', 'sla': 'ISO 2768-c',
    'printed': 'ISO 2768-c', 'fdm': 'ISO 2768-v', 'plasma': 'ISO 2768-v', 'weldment': 'ISO 13920-B',
}
# standard -> inch (.X, .XX, .XXX) and mm (X, X.X, X.XX) as printed
PRINTED_ROWS = {
    'CAD': (('.1', '.01', '.005'), ('2', '0.3', '0.13')),
    'ISO 2768-m': (('.1', '.01', '.008'), ('2', '0.3', '0.20')), 'ISO 2768-c': (('.2', '.03', '.020'), ('4', '0.8', '0.50')),
    'ISO 2768-v': (('.3', '.06', '.039'), ('8', '1.5', '1.00')), 'ISO 13920-B': (('.2', '.08', '.039'), ('6', '2.0', '1.00')),
}
TABLE = {k: PRINTED_ROWS[c] for k, c in LOCKED_CLASS.items()}
GENERIC_IN = ("DIMENSIONS ARE IN INCHES\nTOLERANCES:\n  .X    ±.1\n  .XX   ±.01\n  .XXX  ±.005\n  ANGLES ±1°\n"
              "INTERPRET PER ASME Y14.5-2018")
LOCK_MSG = ("Tolerance block values are LOCKED to their standard (DRAWING-RULES 58). Change one only when a different "
            "standard is referenced: update the standard's name and table values together, here and in dwg, with a "
            "DECISIONS.md line naming the new standard and the owner's yes.")


def test_values_are_locked_to_their_standard():
    assert dwg.TOL_STD == LOCKED_STD, LOCK_MSG
    assert dwg.TOL_CLASS == LOCKED_CLASS, LOCK_MSG
    assert dwg.SOFT_CLASS == dwg.THICK_CUT_CLASS == 'ISO 2768-c' and dwg.ANGLE_TOL == 1.0 and dwg.ANGLE_TOL_LONG == 2.0, LOCK_MSG
    rules = open(os.path.join(HERE, '..', 'drawing', 'DRAWING-DETAILS.md'), encoding='utf-8').read()
    for name, (i, m) in PRINTED_ROWS.items():   # the rules table shows the same standard and the same values
        assert f"| {name} |" in rules and ' / '.join('±' + v for v in i) in rules and ' / '.join('±' + v for v in m) in rules, name


def rows(t):
    return [l.split('±')[1] for l in t.split('\n') if l.strip().startswith(('.X', 'X ', 'X.X'))]


def test_assemblies_and_machined_metal_get_the_generic_block():
    for p in ('assembly', 'generic', 'mill', 'machined', 'turned', None, '', 'purchased'):
        assert dwg.tol_block('in', p) == GENERIC_IN, p


@pytest.mark.parametrize('key', sorted(TABLE))
def test_every_process_has_its_block(key):
    i, m = dwg.tol_block('in', key), dwg.tol_block('mm', key)
    assert rows(i) == list(TABLE[key][0]) and rows(m) == list(TABLE[key][1])
    for t in (i, m):
        lines = t.split('\n')
        assert lines[1] == 'TOLERANCES:' and len(rows(t)) == 3 and lines[-2] == '  ANGLES ±1°' and lines[-1] == 'INTERPRET PER ASME Y14.5-2018'
        assert 'ISO' not in t and "'" not in t and len(lines) <= 7
    assert dwg.tol_units(i) == {'in'} and dwg.tol_units(m) == {'mm'}


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_shared_processes_combine_to_the_loosest_row(u):
    lb = rows(dwg.tol_block(u, 'laser, press_brake'))
    assert lb == rows(dwg.tol_block(u, 'press_brake'))
    assert rows(dwg.tol_block(u, 'laser cut, press brake, welded')) == rows(dwg.tol_block(u, 'weldment'))
    assert rows(dwg.tol_block(u, 'plasma cut, welded')) == list(('.3', '.08', '.039') if u == 'in' else ('8', '2.0', '1.00'))
    assert rows(dwg.tol_block(u, 'laser cut, machined')) == rows(dwg.tol_block(u, 'laser'))   # laser's .XXX ±.008 is looser
    assert rows(dwg.tol_block(u, 'waterjet, press_brake')) == list(
        ('.2', '.03', '.020') if u == 'in' else ('4', '0.8', '0.50'))


@pytest.mark.parametrize('p', PRINTED)
def test_printing_words_pick_the_printed_block(p):
    assert dwg.process_kind(p) == 'printed'
    for u in ('in', 'mm'):
        assert rows(dwg.tol_block(u, p)) == rows(dwg.tol_block(u, 'printed'))


@pytest.mark.parametrize('p', ['FFF', 'fdm', 'FDM PLA'])
def test_fdm_words(p):
    assert dwg.process_kind(p) == 'printed' and rows(dwg.tol_block('in', p)) == ['.3', '.06', '.039']


@pytest.mark.parametrize('p', NOT_PRINTED)
def test_everything_else_gets_the_generic_block(p):
    assert dwg.process_kind(p) != 'printed'
    for u in ('in', 'mm'):
        assert dwg.tol_block(u, p) == dwg.tol_block(u, 'generic')


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_machined_plastic_and_wood_are_looser(u):
    metal = dwg.tol_block(u, 'mill', '6061-T6')
    assert metal == dwg.tol_block(u, 'turn', 'STEEL 1018') == dwg.tol_block(u, 'generic')
    for m in ('DELRIN', 'Acetal (POM)', 'UHMW', 'Nylon 6/6', 'Polycarbonate', 'BIRCH PLYWOOD'):
        assert rows(dwg.tol_block(u, 'mill', m)) == list(TABLE['printed'][0 if u == 'in' else 1]), m


def test_tolerance_decimals_match_the_row_and_no_two_rows_share_a_value():
    """the owner, 2026-12-22: "If the number of places is one (X.X) the tolerance must be one place also ... Never mix
    them up. Never list 2 tolerances of the same range." Every process, every pair and triple, thin and thick."""
    import itertools
    keys = sorted(dwg.TOL_CLASS)
    for n in (1, 2, 3):
        for combo in itertools.combinations(keys, n):
            for t_mm in (None, 2.0, 6.0):
                for mat in (None, 'DELRIN'):
                    p = ', '.join(combo)
                    for i, m in zip(columns(dwg.tol_block('in', p, mat, t_mm)), columns(dwg.tol_block('mm', p, mat, t_mm))):
                        _rows_ok(p, i, m)


def columns(t):
    """each value column of a block's three rows: one, or two when machining has its own column (DRAWING-RULES 58b)."""
    cells = [[v.strip() for v in l.split('±')[1:]] for l in t.split('\n') if l.strip().startswith(('.X', 'X ', 'X.X'))]
    return [list(c) for c in zip(*cells)]


def _rows_ok(p, i, m):
    assert [len(v.split('.')[1]) for v in i] == [1, 2, 3], (p, i)
    assert '.' not in m[0] and [len(v.split('.')[1]) for v in m[1:]] == [1, 2], (p, m)
    assert float(i[0]) > float(i[1]) > float(i[2]) and float(m[0]) > float(m[1]) > float(m[2]), (p, i, m)
    for d, (a, b) in enumerate(zip(i, m)):   # the owner: mm and inch blocks allow the same per row
        assert abs(float(a) * 25.4 - float(b)) <= 1.3 * 10 ** -d, (p, a, b)   # inch = mm value rounded to the row


def test_thick_metal_cut_takes_the_coarse_class():
    assert rows(dwg.tol_block('in', 'laser', t_mm=6.0)) == ['.2', '.03', '.020']
    assert rows(dwg.tol_block('in', 'laser', t_mm=2.0)) == ['.1', '.01', '.008']
    assert rows(dwg.tol_block('in', 'router', t_mm=12.0)) == ['.1', '.01', '.008']   # an end mill: its class at any thickness


def test_unknown_units_print_angles_only():
    for t in (dwg.tol_block(None, 'mill'), SM.sheet_tol_block(None), SM.sheet_tol_block(None, 5.0, True, 'plasma'),
              SM.weldment_tol_block(None)):
        assert t.startswith('UNITS NOT SET: SEE MODEL') and t.endswith('INTERPRET PER ASME Y14.5-2018')
        assert 'INCHES' not in t and 'MILLIMET' not in t and '.X' not in t and 'ANGLES ±' in t
        assert dwg.tol_units(t) == set()
    assert 'ANGLES ±2°' in SM.sheet_tol_block(None, long_bends=True)


def test_sheet_and_weldment_blocks_are_the_same_simple_block():
    assert SM.sheet_tol_block('in', 1.5, cut='laser') == dwg.tol_block('in', 'laser, press_brake')
    assert SM.sheet_tol_block('in', 1.5, cut='laser', bends=False) == dwg.tol_block('in', 'laser')
    assert SM.weldment_tol_block('mm') == dwg.tol_block('mm', 'weldment')
    with pytest.raises(SM.SheetMetalQuestion):
        SM.sheet_tol_block('in', cut='torch')


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_engraving_adds_one_line_before_the_asme_line(u):
    t = dwg.tol_block(u, 'mill, laser engraved', '304')
    assert t.split('\n')[-2].startswith('ENGRAVED MARKS: POSITION ±') and t.count('ENGRAVED') == 1
    assert 'ENGRAVED' not in dwg.tol_block(u, 'mill', '304')
    assert 'ENGRAVED' not in dwg.tol_block(None, 'laser engraved')


def test_harness_block_is_short():
    i, m = dwg.tol_block('in', 'harness'), dwg.tol_block('mm', 'harness')
    assert 'TO 12 +1' in i and 'OVER 300 +5%' in i and 'HALF THE LENGTH TOLERANCE' in i
    assert 'TO 300 +25' in m and 'OVER 7500 +5%' in m
    for t in (i, m):
        assert len(t.split('\n')) <= 6 and 'ANGLE' not in t and 'IPC' not in t and 'ISO' not in t
    assert dwg.tol_units(i) == {'in'} and dwg.tol_units(m) == {'mm'}


@pytest.mark.parametrize('p,cut', [('PROCESS: PLASMA CUT, A36', 'plasma'), ('laser', 'laser'), ('Laser cut 304', 'laser'),
                                   ('water jet', 'waterjet'), ('WATERJET', 'waterjet'), ('water-jet 6061', 'waterjet'),
                                   ('punched', 'punch'), ('PUNCH', 'punch'), ('CNC PLASMA CUT, A36', 'plasma')])
def test_cutting_words_mean_a_cut_part(p, cut):
    assert dwg.process_kind(p) == 'cut' and dwg.cut_process(p) == cut
    for not_cut in ('machined', 'MJF', 'lasered logo', 'plasmatron'):
        assert dwg.cut_process(not_cut) is None


def test_printing_words_still_win_over_cut_and_machined():
    assert dwg.process_kind('MJF PA12, CNC machined, laser engraved') == 'printed'


def _plate(tmp_path, u, process, pn):
    import json
    import part
    from build123d import Box, Cylinder, Location, export_step
    p = Box(150, 100, 6.35) - Cylinder(8, 6.35).moved(Location((40, 20, 0)))
    f = str(tmp_path / f'{pn}.step'); export_step(p, f)
    part.make_part(dict(file=f, model_units=u, pn=pn, title='PLATE', material='A36 STEEL', process=process,
                        process_confirmed=True), str(tmp_path / f'{pn}.pdf'))
    return json.load(open(tmp_path / f'{pn}.checks.json'))


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_plasma_cut_plate_drawing(tmp_path, u):
    ck = _plate(tmp_path, u, 'PROCESS: PLASMA CUT, A36', 'T-600')
    assert ck['ok'] and ck['process_kind'] == 'cut' and ck['tol_block'] == dwg.tol_block(u, 'plasma')


def test_printed_part_drawing(tmp_path):
    import json
    import part
    from build123d import Box, Cylinder, Location, export_step
    p = Box(40, 30, 8) - Cylinder(3, 8).moved(Location((10, 0, 0)))
    f = str(tmp_path / 'p.step'); export_step(p, f)
    part.make_part(dict(file=f, pn='T-500', title='MOUNT', material='PA12', process='PROCESS: MJF, PA12', process_confirmed=True),
                   str(tmp_path / 'p.pdf'))
    ck = json.load(open(tmp_path / 'p.checks.json'))
    assert ck['ok'] and ck['tol_block'] in (dwg.tol_block('in', 'mjf'), dwg.tol_block('mm', 'mjf'))
