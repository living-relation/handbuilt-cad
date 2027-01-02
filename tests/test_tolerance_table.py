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
NOT_PRINTED = ['machined', 'CNC 6061-T6', 'milled', None, '', 'purchased', 'MJFX', 'PA120', 'SLAB',
               'FDMS', 'reprinted', 'blueprint', 'imprinted logo', 'SLSA', 'NYLON PA6']

# LOCKED. The owner, 2026-12-26: defaults by decimal places, whatever the part size, looser only where a process cannot
# hold them; each row has a named shop or engineering source (the table in DRAWING-DETAILS 58). This replaces the
# 2026-12-22 rule that every row is read from an ISO class. 3D prints have one block per print method, with a width and
# length (XY) row set and a height (Z) row set (DRAWING-RULES 58c).
# A value here changes ONLY with a named source and the owner's yes, in a DECISIONS.md line.
LOCKED_STD = {
    'CAD': (0.5, 0.25, 0.13), 'CUT .010': (1.0, 0.5, 0.25), 'PUNCH .015': (1.0, 0.5, 0.38),
    'NYLON Z': (1.0, 0.6, 0.42), 'BENT': (1.0, 0.5, 0.25), 'ROUGH': (2.0, 1.5, 0.76), 'LARGE WELDMENT': (5.0, 3.2, 1.6),
    'PRINT XY': (0.5, 0.4, 0.3), 'FDM XY': (1.0, 0.8, 0.5), 'SLA Z': (2.0, 0.8, 0.64), 'MJF': (0.5, 0.4, 0.3), 'LAYER Z': (2.0, 1.0, 0.89),
}
LOCKED_CLASS = {
    'generic': 'CAD', 'mill': 'CAD', 'turn': 'CAD', 'router': 'CAD', 'laser': 'CAD', 'co2_laser': 'CAD', 'punch': 'CAD',
    'pcb': 'CAD', 'waterjet': 'CUT .010', 'press_brake': 'BENT', 'welded_sheet': 'ROUGH', 'plasma': 'ROUGH', 'saw': 'CUT .010',
    'brake_die': 'CAD',
    'large_weldment': 'LARGE WELDMENT',
    'mjf': 'MJF', 'sls': 'PRINT XY', 'sla': 'PRINT XY', 'fdm': 'FDM XY', 'printed': 'FDM XY',
}
LOCKED_PRINT_Z = {'mjf': 'MJF', 'sls': 'LAYER Z', 'sla': 'SLA Z', 'fdm': 'LAYER Z', 'printed': 'LAYER Z'}
LOCKED_THICK = {'laser': (0.25, True, 'CUT .010'), 'co2_laser': (0.25, True, 'CUT .010'), 'punch': (0.13, False, 'PUNCH .015')}
# row -> inch (.X, .XX, .XXX) and mm (X, X.X, X.XX) as printed
PRINTED_ROWS = {
    'NYLON Z': (('.1', '.02', '.017'), ('1', '0.6', '0.42')),
    'CAD': (('.1', '.01', '.005'), ('0.5', '0.25', '0.13')),
    'CUT .010': (('.1', '.02', '.010'), ('1', '0.5', '0.25')), 'PUNCH .015': (('.1', '.02', '.015'), ('1', '0.5', '0.38')),
    'BENT': (('.1', '.02', '.010'), ('1', '0.5', '0.25')), 'ROUGH': (('.1', '.06', '.030'), ('2', '1.5', '0.76')),
    'LARGE WELDMENT': (('.2', '.13', '.063'), ('5', '3.2', '1.60')),
    'PRINT XY': (('.1', '.02', '.012'), ('0.5', '0.4', '0.30')), 'FDM XY': (('.1', '.03', '.020'), ('1', '0.8', '0.50')),
    'SLA Z': (('.1', '.03', '.025'), ('2', '0.8', '0.64')), 'MJF': (('.1', '.02', '.012'), ('0.5', '0.4', '0.30')),
    'LAYER Z': (('.1', '.04', '.035'), ('2', '1.0', '0.89')),
}
# what a block with one column prints: a 3D print with no build direction given prints its height (Z) rows
TABLE = {k: PRINTED_ROWS[LOCKED_PRINT_Z.get(k, c)] for k, c in LOCKED_CLASS.items()}
GENERIC_IN = ("DIMENSIONS ARE IN INCHES\nTOLERANCES:\n  .X    ±.1\n  .XX   ±.01\n  .XXX  ±.005\n  ANGLES ±1°\n"
              "INTERPRET PER ASME Y14.5-2018")
LOCK_MSG = ("Tolerance block values are LOCKED (DRAWING-RULES 58). Change one only with a named source and the owner's yes: "
            "update the value here, in dwg and in the rules table together, with a DECISIONS.md line naming both.")


def test_values_are_locked():
    assert dwg.TOL_STD == LOCKED_STD, LOCK_MSG
    assert dwg.TOL_CLASS == LOCKED_CLASS and dwg.PRINT_Z == LOCKED_PRINT_Z, LOCK_MSG
    assert dwg.NYLON_KEYS == ('sls', 'printed') and dwg.PRINT_PERCENT == {'MJF': 0.3, 'PRINT XY': 0.3, 'FDM XY': 0.5}, LOCK_MSG
    assert dwg.THICK_CUT == LOCKED_THICK and dwg.SOFT_CLASS == 'CUT .010' and dwg.ANGLE_TOL == 1.0 and dwg.ANGLE_TOL_LONG == 2.0, LOCK_MSG
    rules = open(os.path.join(HERE, '..', 'drawing', 'DRAWING-DETAILS.md'), encoding='utf-8').read()
    for name, (i, m) in PRINTED_ROWS.items():   # the rules table shows the same row and the same values
        assert f"| {name} |" in rules and ' / '.join('±' + v for v in i) in rules and ' / '.join('±' + v for v in m) in rules, name


def rows(t):
    return [l.split('±')[1] for l in t.split('\n') if l.strip().startswith(('.X', 'X ', 'X.X'))]


def test_unnamed_and_machined_metal_get_the_generic_block():
    for p in ('generic', 'mill', 'machined', 'turned', None, '', 'purchased'):
        assert dwg.tol_block('in', p) == GENERIC_IN, p


@pytest.mark.parametrize('key', sorted(set(TABLE) - {'pcb'}))      # an assembled board refers to its parts (rule 58e)
def test_every_process_has_its_block(key):
    i, m = dwg.tol_block('in', key), dwg.tol_block('mm', key)
    assert rows(i) == list(TABLE[key][0]) and rows(m) == list(TABLE[key][1])
    for t in (i, m):
        lines = t.split('\n')
        assert lines[1] == 'TOLERANCES:' and len(rows(t)) == 3 and lines[-2] == '  ANGLES ±1°' and lines[-1] == 'INTERPRET PER ASME Y14.5-2018'
        assert 'ISO' not in t and "'" not in t and len(lines) <= 7 + (key == 'brake_die' or key in LOCKED_PRINT_Z)      # its ground-surfaces line (rule 58d)
    assert dwg.tol_units(i) == {'in'} and dwg.tol_units(m) == {'mm'}


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_shared_processes_combine_to_the_loosest_row(u):
    assert dwg.tol_block(u, 'PCBA', 'FR-4') == dwg.tol_block(u, 'pcb') == dwg.tol_block(u, 'assembly')   # an assembled board = any assembly
    lb = rows(dwg.tol_block(u, 'laser, press_brake'))
    assert lb == rows(dwg.tol_block(u, 'press_brake'))
    assert rows(dwg.tol_block(u, 'laser cut, press brake, welded sheet metal')) == rows(dwg.tol_block(u, 'welded_sheet'))
    assert rows(dwg.tol_block(u, 'plasma cut, large weldment')) == list(('.2', '.13', '.063') if u == 'in' else ('5', '3.2', '1.60'))
    assert rows(dwg.tol_block(u, 'laser cut, machined')) == rows(dwg.tol_block(u, 'laser')) == rows(dwg.tol_block(u, 'mill'))
    assert rows(dwg.tol_block(u, 'waterjet, press_brake')) == list(
        ('.1', '.02', '.010') if u == 'in' else ('1', '0.5', '0.25'))
    assert rows(dwg.tol_block(u, 'saw, drilled')) == rows(dwg.tol_block(u, 'saw, press_brake')) == rows(dwg.tol_block(u, 'press_brake'))   # bent bar is bent metal (the owner, 2027-01-01)


@pytest.mark.parametrize('u', [0, 1])
def test_nylon_prints_take_the_shops_nylon_rows(u):
    """nylon by SLS holds what Xometry, Protolabs Network and Materialise publish; other print materials and methods keep their rows."""
    unit = ('in', 'mm')[u]; row = lambda n: list(PRINTED_ROWS[n][u])
    for p, m in (('sls', 'Nylon 12'), ('SLS, PA12', None), ('3D printed', 'PA-12'), ('sls, mill', 'PA12'), ('SLS', 'PA12-GF')):
        assert columns(dwg.tol_block(unit, p, m, build_dir=True)) == [row('PRINT XY'), row('NYLON Z')], (p, m)
        assert columns(dwg.tol_block(unit, p, m)) == [row('NYLON Z')], (p, m)
    for p, m, z in (('fdm', 'NYLON', 'LAYER Z'), ('sls', 'TPU', 'LAYER Z'), ('sla', 'RESIN', 'SLA Z'), ('mjf', 'PA12', 'MJF'), ('mjf', 'TPU', 'MJF')):
        assert rows(dwg.tol_block(unit, p, m)) == row(z), (p, m)


@pytest.mark.parametrize('note', ['weldment', 'laser cut, press brake, welded', 'WELDED', 'hand welded', 'plasma, weldment'])
def test_welded_without_the_kind_stops_and_asks_which(note):
    """weldments split in two (the owner's table, 2026-12-26); the program never guesses which one a part is."""
    for u in ('in', 'mm'):
        with pytest.raises(dwg.ProcessQuestion, match='welded sheet metal or a large weldment') as e:
            dwg.tol_block(u, note)
        assert [c.split(' ')[0] for c in e.value.choices] == ['welded_sheet', 'large_weldment']
    with pytest.raises(dwg.ProcessQuestion):
        SM.weldment_tol_block('in')
    assert not any(c.startswith('weldment ') for c in dwg.process_choices())


@pytest.mark.parametrize('note,key', [('welded_sheet', 'welded_sheet'), ('Welded sheet metal', 'welded_sheet'), ('sheet metal weldment', 'welded_sheet'),
                                      ('laser, press_brake, welded_sheet', 'welded_sheet'), ('large_weldment', 'large_weldment'),
                                      ('LARGE WELDMENT, A36', 'large_weldment'), ('saw, large weldment', 'large_weldment')])
def test_the_two_weldment_kinds_read_and_take_their_rows(note, key):
    assert key in dwg.process_keys(note) and 'weldment' not in dwg.process_keys(note) and dwg.process_kind(note) == 'welded'
    assert dwg.process_route(note) == 'welded'
    for u in (0, 1):
        assert rows(dwg.tol_block(('in', 'mm')[u], note)) == list(TABLE[key][u])
        assert SM.weldment_tol_block(('in', 'mm')[u], note) == dwg.tol_block(('in', 'mm')[u], note)


@pytest.mark.parametrize('p', PRINTED)
def test_printing_words_pick_a_print_block(p):
    assert dwg.process_kind(p) == 'printed'
    method = dwg.print_keys(p); mat = 'NYLON' if 'PA' in p.upper().replace('PART', '') else None
    assert len(method) == 1 and method[0] in LOCKED_PRINT_Z      # one method: a named one wins over the plain word 'printed'
    for u in ('in', 'mm'):
        assert rows(dwg.tol_block(u, p)) == rows(dwg.tol_block(u, method[0], mat))


@pytest.mark.parametrize('p', ['FFF', 'fdm', 'FDM PLA'])
def test_fdm_words(p):
    assert dwg.process_kind(p) == 'printed' and rows(dwg.tol_block('in', p)) == ['.1', '.04', '.035']


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_mjf_has_one_number_in_every_direction(u):
    """the owner, 2027-01-01: "3d mjf tolerances get b"; no columns with a build direction, and its percent line."""
    t = dwg.tol_block(u, 'mjf', 'PA12')
    assert t == dwg.tol_block(u, 'mjf', build_dir=True) and '  OR ±0.3% OF SIZE IF LARGER' in t.split('\n') and len(columns(t)) == 1
    assert '%' not in ''.join(dwg.tol_block(u, k) for k in ('mill', 'press_brake'))


@pytest.mark.parametrize('key', sorted(set(LOCKED_PRINT_Z) - {'mjf'}))
@pytest.mark.parametrize('u', [0, 1])
def test_a_print_with_its_build_direction_has_xy_and_z_columns(key, u):
    """DRAWING-RULES 58c: width and length (XY) and height (Z) hold differently; each print method has its own two sets."""
    unit = ('in', 'mm')[u]
    t = dwg.tol_block(unit, key, build_dir=True); lines = t.split('\n')
    assert lines[1].split() == ['TOLERANCES:', 'XY', 'Z'] and len(lines) == 8 and lines[-2] == '  ANGLES ±1°'
    assert lines[-3] == f"  OR ±{0.5 if key in ('fdm', 'printed') else 0.3}% OF SIZE IF LARGER"
    xy, z = columns(t)
    assert xy == list(PRINTED_ROWS[LOCKED_CLASS[key]][u]) and z == list(PRINTED_ROWS[LOCKED_PRINT_Z[key]][u])
    assert all(float(a) <= float(b) for a, b in zip(xy, z))                      # height is never tighter than width and length
    assert columns(dwg.tol_block(unit, key)) == [z]                              # no build direction: one column, the height rows
    assert dwg.tol_units(t) == {unit} and 'ISO 2768' not in t
    from dwg import _tw
    x = [_tw(l.split('±')[0] + '±' + l.split('±')[1].rstrip(), 1.0) for l in lines[2:5]]      # the Z column starts at one place
    assert max(x) - min(x) < 3.0


def test_only_a_print_gets_two_columns_and_other_steps_loosen_both():
    assert dwg.tol_block('in', 'mill', build_dir=True) == dwg.tol_block('in', 'mill')
    assert dwg.tol_block('in', 'laser, press_brake', build_dir=True) == dwg.tol_block('in', 'laser, press_brake')
    xy, z = columns(dwg.tol_block('in', 'sls, mill', build_dir=True))            # printed, then machined: the looser of each row
    assert xy == ['.1', '.02', '.012'] and z == ['.1', '.04', '.035']
    xy, z = columns(dwg.tol_block('in', 'sla, welded_sheet', build_dir=True))
    assert xy == ['.1', '.06', '.030'] and z == ['.1', '.06', '.030']


@pytest.mark.parametrize('given,vec', [('+Z', (0, 0, 1)), ('z', (0, 0, 1)), ('-Y', (0, -1, 0)), (' x ', (1, 0, 0))])
def test_build_direction_is_a_model_axis_the_engineer_gives(given, vec):
    assert tuple(dwg.build_direction(dict(build_direction=given))) == vec
    assert dwg.build_direction({}) is None and dwg.build_direction(dict(build_direction='')) is None
    with pytest.raises(ValueError, match='model axis'):
        dwg.build_direction(dict(pn='T-1', build_direction='up'))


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
        assert rows(dwg.tol_block(u, 'mill', m)) == list(PRINTED_ROWS['CUT .010'][0 if u == 'in' else 1]), m


def test_tolerance_decimals_match_the_row_and_no_two_rows_share_a_value():
    """the owner, 2026-12-22: "If the number of places is one (X.X) the tolerance must be one place also ... Never mix
    them up. Never list 2 tolerances of the same range." Every process, every pair and triple, thin and thick."""
    import itertools
    keys = sorted(dwg.TOL_CLASS)
    for n in (1, 2, 3):
        for combo in itertools.combinations(keys, n):
            for t_mm in (None, 2.0, 6.0, 6.35):
                for mat in (None, 'DELRIN'):
                    p = ', '.join(combo)
                    for i, m in zip(columns(dwg.tol_block('in', p, mat, t_mm)), columns(dwg.tol_block('mm', p, mat, t_mm))):
                        _rows_ok(p, i, m)


def columns(t):
    """each value column of a block's three rows: always one (DRAWING-RULES 58b)."""
    cells = [[v.strip() for v in l.split('±')[1:]] for l in t.split('\n') if l.strip().startswith(('.X', 'X ', 'X.X'))]
    return [list(c) for c in zip(*cells)]


def _rows_ok(p, i, m):
    assert [len(v.split('.')[1]) for v in i] == [1, 2, 3], (p, i)
    own = {(0, '0.5'), (1, '0.25')}      # the owner's own mm numbers (2026-12-28), the one exception to the decimals
    assert all((d, v) in own or len(v.partition('.')[2]) == d for d, v in enumerate(m)), (p, m)
    assert float(i[0]) > float(i[1]) > float(i[2]) and float(m[0]) > float(m[1]) > float(m[2]), (p, i, m)
    assert i[0] in ('.1', '.2')                # never ±0; a whole mm is tighter than a one-decimal inch
    for d, (a, b) in list(enumerate(zip(i, m)))[1:]:   # the owner: mm and inch blocks allow the same per row
        assert abs(float(a) * 25.4 - float(b)) <= 1.3 * 10 ** -d, (p, a, b)   # inch = mm value rounded to the row


def test_laser_changes_at_a_quarter_inch_and_punch_over_13():
    thin, cut10, punch15 = ['.1', '.01', '.005'], ['.1', '.02', '.010'], ['.1', '.02', '.015']
    for k in ('laser', 'co2_laser'):
        assert rows(dwg.tol_block('in', k)) == rows(dwg.tol_block('in', k, t_mm=2.0)) == rows(dwg.tol_block('in', k, t_mm=6.0)) == thin
        assert rows(dwg.tol_block('in', k, t_mm=6.35)) == rows(dwg.tol_block('in', k, t_mm=12.7)) == cut10   # 1/4 itself is the thicker block
    assert rows(dwg.tol_block('in', 'punch', t_mm=0.13 * 25.4)) == thin and rows(dwg.tol_block('in', 'punch', t_mm=3.5)) == punch15
    assert rows(dwg.tol_block('mm', 'punch', t_mm=3.5)) == ['1', '0.5', '0.38']
    for k, r in (('router', thin), ('waterjet', cut10), ('plasma', ['.1', '.06', '.030'])):   # the same at any thickness
        assert rows(dwg.tol_block('in', k, t_mm=1.0)) == rows(dwg.tol_block('in', k, t_mm=25.0)) == r, k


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
    assert SM.weldment_tol_block('mm', 'large_weldment') == dwg.tol_block('mm', 'large_weldment')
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
    assert ck['ok'] and ck['tol_block'] in (dwg.tol_block('in', 'mjf', 'PA12'), dwg.tol_block('mm', 'mjf', 'PA12')) and ck['build_direction'] is None


def test_printed_part_drawing_with_build_direction(tmp_path, monkeypatch):
    """the block gets XY and Z columns and sheet 1 an arrow marked Z with BUILD DIRECTION, beside a view that sees it side on."""
    import json
    import part
    from build123d import Box, Cylinder, Location, export_step
    p = Box(40, 30, 8) - Cylinder(3, 8).moved(Location((10, 0, 0)))
    f = str(tmp_path / 'p.step'); export_step(p, f)
    got = []; real = part.render
    monkeypatch.setattr(part, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    spec = dict(file=f, pn='T-501', title='MOUNT', material='PA12', process='PROCESS: SLS, PA12', process_confirmed=True)
    part.make_part(dict(spec, build_direction='+Z'), str(tmp_path / 'p.pdf'))
    ck = json.load(open(tmp_path / 'p.checks.json'))
    assert ck['ok'] and ck['build_direction'] == dict(axis='+Z', view='front')
    assert ck['tol_block'] in (dwg.tol_block('in', 'sls', 'PA12', build_dir=True), dwg.tol_block('mm', 'sls', 'PA12', build_dir=True))
    texts = [str(it[3]) for it in got[0].items if it[0] == 'tx']
    assert 'Z' in texts and 'BUILD\nDIRECTION' in texts and ck['layout_overlaps'] == []
    assert not any('BUILD' in str(it[3]) for sh in got[1:] for it in sh.items if it[0] == 'tx')      # sheet 1 only
    got.clear()                                                                   # the engineer's own block: nothing of ours is added
    part.make_part(dict(spec, build_direction='+Z', tol=dwg.tol_block('mm', 'generic'), units='mm'), str(tmp_path / 'q.pdf'))
    assert not any('BUILD' in str(it[3]) for it in got[0].items if it[0] == 'tx')
    got.clear()                                                                   # MJF: the same in every direction, no arrow
    part.make_part(dict(spec, build_direction='+Z', process='PROCESS: MJF, PA12'), str(tmp_path / 'm.pdf'))
    assert not any('BUILD' in str(it[3]) for it in got[0].items if it[0] == 'tx')
    with pytest.raises(ValueError, match='model axis'):
        part.make_part(dict(spec, build_direction='sideways'), str(tmp_path / 'r.pdf'))
