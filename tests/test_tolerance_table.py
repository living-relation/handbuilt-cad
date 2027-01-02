"""One tolerance block, an ISO class with its own numbers by size (DRAWING-RULES 58; the owner, 2027-01-02: "All tolerance
blocks and drawing dimensions must conform to ISO standards"). Whole-degree angles, ISO 8015, no ASME line, no rows by decimals."""
import os
import re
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

# LOCKED, copied from the standards' own tables (ISO 2768-1:1989 table 1, kept by ISO 2768:2026; ISO 13920:2023 table 1; links in
# DRAWING-DETAILS 58). class: smallest size, then (up to and including, +/-) in mm.
# A value here changes ONLY with a source that was read and the owner's yes, in a DECISIONS.md line.
LOCKED_STD = {
    'ISO 2768-m': (0.5, ((6, 0.1), (30, 0.2), (120, 0.3), (400, 0.5), (1000, 0.8), (2000, 1.2), (4000, 2.0))),
    'ISO 2768-c': (0.5, ((3, 0.2), (6, 0.3), (30, 0.5), (120, 0.8), (400, 1.2), (1000, 2.0), (2000, 3.0), (4000, 4.0))),
    'ISO 2768-v': (3.0, ((6, 0.5), (30, 1.0), (120, 1.5), (400, 2.5), (1000, 4.0), (2000, 6.0), (4000, 8.0))),
    'ISO 13920-A': (2.0, ((400, 1.0), (1000, 2.0), (2000, 3.0), (4000, 4.0), (8000, 5.0))),
    'ISO 13920-B': (2.0, ((30, 1.0), (400, 2.0), (1000, 3.0), (2000, 4.0), (4000, 6.0), (8000, 8.0))),
}
M, C, V, WA, WB = LOCKED_STD
LOCKED_CLASS = {
    'generic': M, 'mill': M, 'turn': M, 'router': M, 'laser': M, 'co2_laser': M, 'punch': M, 'pcb': M, 'brake_die': M,
    'waterjet': C, 'press_brake': C, 'saw': C, 'plasma': V, 'welded_sheet': WA, 'large_weldment': WB,
    'mjf': C, 'sls': C, 'sla': C, 'fdm': C, 'printed': C,
}
LOCKED_PRINT_Z = {'mjf': C, 'sls': V, 'sla': V, 'fdm': V, 'printed': V}
LOCKED_THICK = {'laser': (0.25, True, C), 'co2_laser': (0.25, True, C), 'punch': (0.13, False, C)}
# the class a block with no build direction names: a 3D print's height class
ONE = {k: LOCKED_PRINT_Z.get(k, c) for k, c in LOCKED_CLASS.items()}
GENERIC_MM = ("DIMENSIONS ARE IN MILLIMETERS\nSIZES AND DISTANCES, ISO 2768-m:\n  0.5 TO 6 ±0.1   TO 30 ±0.2   TO 120 ±0.3\n"
              "  TO 400 ±0.5   TO 1000 ±0.8   TO 2000 ±1.2\n  TO 4000 ±2\nANGLES ±1°\nTOLERANCING ISO 8015")
GENERIC_IN = ("DIMENSIONS ARE IN INCHES\nSIZES AND DISTANCES, CONVERTED FROM ISO 2768-m:\n  0.020 TO 0.236 ±0.003   TO 1.181 ±0.007   TO 4.724 ±0.011\n"
              "  TO 15.748 ±0.019   TO 39.370 ±0.031   TO 78.740 ±0.047\n  TO 157.480 ±0.078\nANGLES ±1°\nTOLERANCING ISO 8015")
LOCK_MSG = ("Tolerance block values are LOCKED (DRAWING-RULES 58). Change one only with a source that was read and the owner's yes: "
            "update the value here, in dwg and in the rules table together, with a DECISIONS.md line naming both.")


def classes(t):
    """the ISO classes a block names, in order."""
    return re.findall(r'ISO (?:2768|13920)-\w', t)


def numbers(t):
    """[(up to, tolerance)] of every range the block prints."""
    return [(float(a), float(b)) for a, b in re.findall(r'TO ([\d.]+) ±([\d.]+)', t)]


def test_values_are_locked():
    assert dwg.TOL_STD == LOCKED_STD, LOCK_MSG
    assert dwg.TOL_CLASS == LOCKED_CLASS and dwg.PRINT_Z == LOCKED_PRINT_Z, LOCK_MSG
    assert dwg.THICK_CUT == LOCKED_THICK and dwg.WOOD_CLASS == C and dwg.ANGLE_TOL == 1.0 and dwg.ANGLE_TOL_LONG == 2.0, LOCK_MSG
    rules = open(os.path.join(HERE, '..', 'drawing', 'DRAWING-DETAILS.md'), encoding='utf-8').read()
    for name, (lo, bands) in LOCKED_STD.items():   # the rules table shows the same ranges and values
        assert f"| {name} | {lo:g} to " + '; '.join(f'{u:g}: {v:g}' for u, v in bands) + ' |' in rules, name


def test_unnamed_and_machined_metal_get_the_generic_block():
    for p in ('generic', 'mill', 'machined', 'turned', None, '', 'purchased'):
        assert dwg.tol_block('in', p) == GENERIC_IN and dwg.tol_block('mm', p) == GENERIC_MM, p


@pytest.mark.parametrize('key', sorted(set(ONE) - {'pcb'}))      # an assembled board refers to its parts (rule 58e)
def test_every_process_prints_its_class_and_the_classs_own_numbers(key):
    i, m = dwg.tol_block('in', key), dwg.tol_block('mm', key)
    want = [b for b in LOCKED_STD[ONE[key]][1] if key not in LOCKED_PRINT_Z or b[0] <= 1000]      # a print's block ends at 1 m
    assert classes(i) == classes(m) == [ONE[key]] and numbers(m) == want
    for (a, b), (c, d) in zip(numbers(i), want):       # inches: the same limits converted, never looser
        assert 0 <= c - a * 25.4 + 1e-9 < .0255 and 0 <= d - b * 25.4 + 1e-9 < .0255
    assert len(numbers(i)) == len(want)
    for t in (i, m):
        lines = t.split('\n')
        assert lines[-2:] == ['ANGLES ±1°', 'TOLERANCING ISO 8015'] and 'ASME' not in t and '.X' not in t and "'" not in t
    assert dwg.tol_units(i) == {'in'} and dwg.tol_units(m) == {'mm'}


@pytest.mark.parametrize('note,cls', [('laser, press_brake', C), ('laser cut, press brake, welded sheet metal', WA), ('plasma cut, large weldment', WB),
                                      ('laser cut, machined', M), ('waterjet, press_brake', C), ('plasma, press_brake', V), ('saw, drilled', C), ('saw, press_brake', C)])
def test_shared_processes_take_the_loosest_class(note, cls):
    for u in ('in', 'mm'):
        assert classes(dwg.tol_block(u, note)) == [cls]
        assert dwg.tol_block(u, 'PCBA', 'FR-4') == dwg.tol_block(u, 'pcb') == dwg.tol_block(u, 'assembly')   # an assembled board = any assembly


def test_the_size_picks_its_tolerance_not_its_decimals():
    """a size the class's ranges do not cover has none, and only that one is listed (DRAWING-RULES 50a)."""
    for size, k, yes in ((0.5, 'mm', 1), (0.4, 'mm', 0), (20, 'mm', 1), (20.125, 'mm', 1), (4000, 'mm', 1), (4001, 'mm', 0), (0.0625, 'in', 1), (0.01, 'in', 0), (3, 'in', 1)):
        assert dwg.class_covers(dwg.tol_block(k, 'mill'), size, k) is bool(yes), (size, k)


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
def test_the_two_weldment_kinds_read_and_take_their_class(note, key):
    assert key in dwg.process_keys(note) and 'weldment' not in dwg.process_keys(note) and dwg.process_kind(note) == 'welded'
    assert dwg.process_route(note) == 'welded'
    for u in (0, 1):
        assert classes(dwg.tol_block(('in', 'mm')[u], note)) == [ONE[key]]
        assert SM.weldment_tol_block(('in', 'mm')[u], note) == dwg.tol_block(('in', 'mm')[u], note)


@pytest.mark.parametrize('p', PRINTED)
def test_printing_words_pick_a_print_block(p):
    assert dwg.process_kind(p) == 'printed'
    method = dwg.print_keys(p)
    assert len(method) == 1 and method[0] in LOCKED_PRINT_Z      # one method: a named one wins over the plain word 'printed'
    for u in ('in', 'mm'):
        assert dwg.tol_block(u, p) == dwg.tol_block(u, method[0])


@pytest.mark.parametrize('p', ['FFF', 'fdm', 'FDM PLA'])
def test_fdm_words(p):
    assert dwg.process_kind(p) == 'printed' and classes(dwg.tol_block('in', p)) == [V]


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_mjf_has_one_class_in_every_direction(u):
    """the owner, 2027-01-01: "3d mjf tolerances get b": one number every way, also with a build direction."""
    t = dwg.tol_block(u, 'mjf', 'PA12')
    assert t == dwg.tol_block(u, 'mjf', build_dir=True) and classes(t) == [C] and '%' not in t


@pytest.mark.parametrize('key', sorted(set(LOCKED_PRINT_Z) - {'mjf'}))
@pytest.mark.parametrize('u', ['in', 'mm'])
def test_a_print_with_its_build_direction_has_an_xy_and_a_z_class(key, u):
    """DRAWING-RULES 58c: width and length (XY) and height (Z) hold differently."""
    t = dwg.tol_block(u, key, build_dir=True); lines = t.split('\n')
    assert classes(t) == [C, V] and all(f'{a}, {"CONVERTED FROM " if u == "in" else ""}{c}:' in lines for a, c in (('WIDTH AND LENGTH (XY)', C), ('HEIGHT (Z)', V)))
    assert lines[-1] == 'ANGLES ±1°   TOLERANCING ISO 8015' and dwg.tol_units(t) == {u}
    assert classes(dwg.tol_block(u, key)) == [V]      # no build direction: the height class, right for any size


def test_only_a_print_gets_two_classes_and_other_steps_loosen_both():
    assert dwg.tol_block('in', 'mill', build_dir=True) == dwg.tol_block('in', 'mill')
    assert dwg.tol_block('in', 'laser, press_brake', build_dir=True) == dwg.tol_block('in', 'laser, press_brake')
    assert classes(dwg.tol_block('in', 'sls, mill', build_dir=True)) == [C, V]            # printed, then machined
    assert classes(dwg.tol_block('in', 'sls, plasma', build_dir=True)) == [V, V]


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
def test_machined_wood_is_looser(u):
    metal = dwg.tol_block(u, 'mill', '6061-T6')
    assert metal == dwg.tol_block(u, 'turn', 'STEEL 1018') == dwg.tol_block(u, 'generic') == dwg.tol_block(u, 'mill', 'DELRIN')
    assert classes(dwg.tol_block(u, 'mill', 'BIRCH PLYWOOD')) == [C]


def test_laser_changes_at_a_quarter_inch_and_punch_over_13():
    cls = lambda k, t=None: classes(dwg.tol_block('in', k, t_mm=t))[0]
    for k in ('laser', 'co2_laser'):
        assert cls(k) == cls(k, 2.0) == cls(k, 6.0) == M and cls(k, 6.35) == cls(k, 12.7) == C   # 1/4 itself is the thicker class
    assert cls('punch', 0.13 * 25.4) == M and cls('punch', 3.5) == C
    for k, c in (('router', M), ('waterjet', C), ('plasma', V)):   # the same at any thickness
        assert cls(k, 1.0) == cls(k, 25.0) == c, k


def test_unknown_units_print_angles_only():
    for t in (dwg.tol_block(None, 'mill'), SM.sheet_tol_block(None), SM.sheet_tol_block(None, 5.0, True, 'plasma'),
              SM.weldment_tol_block(None)):
        assert t.startswith('UNITS NOT SET: SEE MODEL') and t.endswith('TOLERANCING ISO 8015') and not classes(t)
        assert 'INCHES' not in t and 'MILLIMET' not in t and '.X' not in t and 'ANGLES ±' in t
        assert dwg.tol_units(t) == set()
    assert 'ANGLES ±2°' in SM.sheet_tol_block(None, long_bends=True)


def test_sheet_and_weldment_blocks_are_the_same_block():
    assert SM.sheet_tol_block('in', 1.5, cut='laser') == dwg.tol_block('in', 'laser, press_brake')
    assert SM.sheet_tol_block('in', 1.5, cut='laser', bends=False) == dwg.tol_block('in', 'laser')
    assert SM.weldment_tol_block('mm', 'large_weldment') == dwg.tol_block('mm', 'large_weldment')
    with pytest.raises(SM.SheetMetalQuestion):
        SM.sheet_tol_block('in', cut='torch')


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_engraving_adds_one_line_before_the_iso_line(u):
    t = dwg.tol_block(u, 'mill, laser engraved', '304')
    assert t.split('\n')[-2].startswith('ENGRAVED MARKS: POSITION ±') and t.count('ENGRAVED') == 1
    assert 'ENGRAVED' not in dwg.tol_block(u, 'mill', '304')
    assert 'ENGRAVED' not in dwg.tol_block(None, 'laser engraved')


def test_harness_block_is_short():
    i, m = dwg.tol_block('in', 'harness'), dwg.tol_block('mm', 'harness')
    assert 'TO 12 +1' in i and 'OVER 300 +5%' in i and 'HALF THE LENGTH TOLERANCE' in i
    assert 'TO 300 +25' in m and 'OVER 7500 +5%' in m
    for t in (i, m):
        assert len(t.split('\n')) <= 6 and 'ANGLE' not in t and 'IPC' not in t and not classes(t)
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
    """the block gets an XY and a Z class and sheet 1 an arrow marked Z with BUILD DIRECTION, beside a view that sees it side on."""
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


@pytest.mark.parametrize('cls', list(dwg.TOL_STD))
def test_no_inch_number_is_looser_than_iso(cls):
    """the limits are converted, never rounded looser, and every 3-decimal inch size falls in the row its millimeters belong in."""
    lo, bands = dwg.TOL_STD[cls]; text = ' '.join(dwg.class_rows(cls, 'in')); start = float(text.split()[0])
    rows = [(float(a), float(b)) for a, b in re.findall(r'TO ([\d.]+) ±([\d.]+)', text)]
    assert len(rows) == len(bands) and start * 25.4 >= lo
    for (up, tol), (mm_up, mm_tol) in zip(rows, bands):
        assert mm_tol - .0254 < tol * 25.4 <= mm_tol + 1e-9 and up * 25.4 <= mm_up + 1e-9 < (up + .001) * 25.4
