"""One tolerance block per part type (DRAWING-RULES 58, the owner 2026-12-22): the printed block is picked from the
process note's words, and sheet metal and weldment blocks never guess a unit when the model's unit was not read."""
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


@pytest.mark.parametrize('p', PRINTED)
@pytest.mark.parametrize('u', ['in', 'mm'])
def test_printing_words_pick_iso2768_c(p, u):
    assert dwg.process_kind(p) == 'printed' and dwg.iso2768_class(p) == 'c'
    t = dwg.tol_block(u, p)
    assert 'ISO 2768-c' in t and t == dwg.tol_block(u, 'printed')


@pytest.mark.parametrize('p', ['FFF', 'fdm', 'FDM PLA'])
@pytest.mark.parametrize('u', ['in', 'mm'])
def test_fdm_is_printed_with_its_own_shop_block(p, u):
    """the owner's I1 a (2026-12-22): FDM gets ±0.5% of size, not ISO 2768-c (DRAWING-RULES 58)."""
    assert dwg.process_kind(p) == 'printed'
    t = dwg.tol_block(u, p)
    assert 'FDM PRINT TOLERANCES' in t and 'ISO' not in t


@pytest.mark.parametrize('p', NOT_PRINTED)
@pytest.mark.parametrize('u', ['in', 'mm'])
def test_everything_else_gets_the_machined_block(p, u):
    assert dwg.process_kind(p) != 'printed' and dwg.iso2768_class(p) == 'm'
    assert dwg.tol_block(u, p) == dwg.tol_block(u, 'machined')
    if u == 'in':
        assert '.XXX  ±.005' in dwg.tol_block(u, p)
    else:
        assert 'ISO 2768-m' in dwg.tol_block(u, p)


def test_machining_words_mean_machined():
    for p in ('machined', 'CNC', 'Milled 6061', 'turned'):
        assert dwg.process_kind(p) == 'machined'
    assert dwg.process_kind('Purchased') == 'purchased'


def test_part_drawing_reads_the_process_note(tmp_path):
    """part.make_part uses the note's kind everywhere (tolerance block, thread callouts, reference dims)."""
    import json
    import part
    from build123d import Box, Cylinder, Location, export_step
    p = Box(40, 30, 8) - Cylinder(3, 8).moved(Location((10, 0, 0)))
    f = str(tmp_path / 'p.step'); export_step(p, f)
    part.make_part(dict(file=f, pn='T-500', title='MOUNT', material='PA12', process='PROCESS: MJF, PA12', process_confirmed=True),
                   str(tmp_path / 'p.pdf'))
    ck = json.load(open(tmp_path / 'p.checks.json'))
    assert ck['ok'] and 'ISO 2768-c' in ck['tol_block']


@pytest.mark.parametrize('fn', [lambda: SM.sheet_tol_block(None), lambda: SM.sheet_tol_block(None, 5.0, True, 'plasma'),
                                lambda: SM.weldment_tol_block(None)])
def test_unknown_units_print_no_length_rows_and_no_unit(fn):
    t = fn()
    assert t.startswith('UNITS NOT SET: SEE MODEL') and t.endswith('INTERPRET PER ASME Y14.5-2018')
    assert 'INCHES' not in t and 'MILLIMET' not in t and '±.' not in t and '±0' not in t
    assert dwg.tol_units(t) == set()


def test_sheet_metal_unknown_units_keeps_its_name_and_bend_angle():
    assert 'SHEET METAL TOLERANCES:' in SM.sheet_tol_block(None) and 'BEND ANGLES ±1°' in SM.sheet_tol_block(None)
    assert 'BEND ANGLES ±2°' in SM.sheet_tol_block(None, long_bends=True)
    assert 'ISO 13920-BF' in SM.weldment_tol_block(None)


def test_known_units_unchanged():
    assert SM.sheet_tol_block('in').startswith('DIMENSIONS ARE IN INCHES')
    assert SM.sheet_tol_block('mm').startswith('DIMENSIONS ARE IN MILLIMETERS')
    assert '39.37-78.74 ±.16' in SM.weldment_tol_block('in') and '1000-2000 ±4' in SM.weldment_tol_block('mm')


@pytest.mark.parametrize('p,cut', [('PROCESS: PLASMA CUT, A36', 'plasma'), ('laser', 'laser'), ('Laser cut 304', 'laser'),
                                   ('water jet', 'waterjet'), ('WATERJET', 'waterjet'), ('water-jet 6061', 'waterjet'),
                                   ('punched', 'punch'), ('PUNCH', 'punch')])
def test_cutting_words_mean_a_cut_part(p, cut):
    assert dwg.process_kind(p) == 'cut' and dwg.cut_process(p) == cut
    for not_cut in ('machined', 'MJF', 'lasered logo', 'plasmatron'):
        assert dwg.cut_process(not_cut) is None


@pytest.mark.parametrize('u', ['in', 'mm', None])
def test_cut_only_block_is_the_sheet_metal_block_without_bend_rows(u):
    t = SM.sheet_tol_block(u, 3.0, cut='plasma', bends=False)
    assert 'BEND' not in t and 'ACROSS 3' not in t
    if u is None:
        assert t.startswith('UNITS NOT SET') and 'CUT FEATURES' not in t
    else:
        full = SM.sheet_tol_block(u, 3.0, cut='plasma')
        cut_row = [l for l in full.split('\n') if 'CUT FEATURES (PLASMA)' in l]
        assert cut_row and cut_row[0] in t.split('\n')
        assert [l for l in full.split('\n') if 'BEND' not in l and 'ACROSS' not in l] == t.split('\n')


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_plasma_cut_plate_drawing_gets_the_plasma_row(tmp_path, u):
    """the owner's S5 a: a flat part only cut shows the tolerance of how it was cut, not ±.005 machining rows."""
    import json
    import part
    from build123d import Box, Cylinder, Location, export_step
    p = Box(150, 100, 6.35) - Cylinder(8, 6.35).moved(Location((40, 20, 0)))
    f = str(tmp_path / 'plate.step'); export_step(p, f)
    part.make_part(dict(file=f, model_units=u, pn='T-600', title='PLATE', material='A36 STEEL',
                        process='PROCESS: PLASMA CUT, A36', process_confirmed=True), str(tmp_path / 'pl.pdf'))
    ck = json.load(open(tmp_path / 'pl.checks.json'))
    assert ck['ok'] and ck['process_kind'] == 'cut'
    assert 'CUT FEATURES (PLASMA)' in ck['tol_block'] and 'BEND' not in ck['tol_block']
    assert ('±.030' if u == 'in' else '±0.8') in ck['tol_block']            # 6.35 mm plate: over .13, plasma row
    assert '.XXX' not in ck['tol_block'] and 'ISO 2768' not in ck['tol_block']


ALSO_MACHINED_OR_TUBE = ['PROCESS: LASER CUT, CNC MACHINED', 'CNC MACHINED, LASER ENGRAVED', 'PROCESS: TUBE LASER CUT',
                         'laser cut tubing', 'Plasma cut, milled', 'waterjet, turned']


@pytest.mark.parametrize('p', ALSO_MACHINED_OR_TUBE)
@pytest.mark.parametrize('u', ['in', 'mm'])
def test_cut_note_that_also_machines_or_names_a_tube_gets_the_machined_block(p, u):
    """2026-12-22 (SR Drawing fix): the cut block is only for a flat part that is only cut."""
    assert dwg.cut_process(p) is None and dwg.process_kind(p) == 'machined'
    assert dwg.tol_block(u, dwg.process_kind(p)) == dwg.tol_block(u, 'machined')


def test_printing_words_still_win_over_cut_and_machined():
    assert dwg.process_kind('MJF PA12, CNC machined, laser engraved') == 'printed'


def test_tube_laser_part_drawing_gets_the_machined_block(tmp_path):
    import json
    import part
    from build123d import Box, Cylinder, Location, export_step
    p = Box(150, 100, 6.35) - Cylinder(8, 6.35).moved(Location((40, 20, 0)))
    f = str(tmp_path / 'tube.step'); export_step(p, f)
    part.make_part(dict(file=f, model_units='in', pn='T-601', title='PLATE', material='A36 STEEL',
                        process='PROCESS: LASER CUT, CNC MACHINED', process_confirmed=True), str(tmp_path / 'tu.pdf'))
    ck = json.load(open(tmp_path / 'tu.checks.json'))
    assert ck['ok'] and ck['process_kind'] == 'machined'
    assert '.XXX  ±.005' in ck['tol_block'] and 'CUT FEATURES' not in ck['tol_block']


@pytest.mark.parametrize('p,cut', [('CNC PLASMA CUT, A36', 'plasma'), ('cnc laser cut', 'laser'), ('CNC-waterjet', 'waterjet'),
                                   ('CNC punched', 'punch')])
def test_cnc_right_before_a_cutting_word_is_still_a_cut(p, cut):
    """a CNC cutting table is a cut process; only CNC used apart from a cutting word means machined."""
    assert dwg.process_kind(p) == 'cut' and dwg.cut_process(p) == cut
    assert dwg.cut_process('CNC PLASMA CUT, CNC MACHINED') is None
