"""A tolerance block for every process (DRAWING-RULES 58, the owner 2026-12-22): the process note's keys and words
pick the block, material changes it only where practice differs, shop rows name no standard."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402
import sheetmetal as SM  # noqa: E402

KEYS = ['mill', 'turn', 'router', 'plasma', 'laser', 'co2_laser', 'laser_engrave', 'waterjet', 'punch', 'press_brake',
        'weldment', 'fdm', 'mjf', 'sls', 'sla', 'printed', 'pcb', 'harness', 'generic']


def test_every_key_is_listed_and_reads_itself():
    assert set(KEYS) == set(dwg.PROCESSES)
    for k in KEYS:
        assert dwg.process_keys(k) == [k], k


@pytest.mark.parametrize('note,keys,kind', [
    ('CNC router 5052', ['router'], 'cut'), ('routed acrylic', ['router'], 'cut'),
    ('CO2 laser acrylic', ['co2_laser'], 'cut'), ('fiber laser cut 304', ['laser'], 'cut'),
    ('laser engraved 6061, machined', ['laser_engrave', 'mill'], 'machined'),
    ('printed circuit board', ['pcb'], 'pcb'), ('FR4', ['pcb'], 'pcb'), ('PCBA', ['pcb'], 'pcb'),
    ('cable assembly', ['harness'], 'harness'), ('wire harness', ['harness'], 'harness'),
    ('laser, press_brake', ['laser', 'press_brake'], 'bent'), ('plasma cut, press brake, welded',
                                                              ['plasma', 'press_brake', 'weldment'], 'welded'),
    ('PROCESS: MJF, PA12', ['mjf', 'printed'], 'printed'), ('5-axis', ['mill'], 'machined'),
    ('multi-axis CNC', ['mill'], 'machined'), ('turned on a lathe', ['turn'], 'machined'),
    ('HP Multi Jet Fusion', ['mjf'], 'printed'), ('assembly', ['generic'], 'generic'),
    ('laser engraved', ['laser_engrave'], 'generic'), ('Purchased', [], 'purchased'), (None, [], '')])
def test_notes_read_their_processes(note, keys, kind):
    assert dwg.process_keys(note) == keys and dwg.process_kind(note) == kind


def test_cut_process_skips_engraving_and_reads_new_cuts():
    assert dwg.cut_process('laser engraved') is None
    assert dwg.cut_process('CO2 laser') == 'co2_laser' and dwg.cut_process('CNC router') == 'router'
    assert dwg.cut_process('plasma') == 'plasma'


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_machined_metal_unchanged_plastic_and_wood_coarser(u):
    metal = dwg.tol_block(u, 'mill', '6061-T6')
    assert metal == dwg.tol_block(u, 'machined') == dwg.tol_block(u, 'turn', 'STEEL 1018')
    for m in ('DELRIN', 'Acetal (POM)', 'UHMW', 'Nylon 6/6', 'Polycarbonate', 'BIRCH PLYWOOD'):
        t = dwg.tol_block(u, 'mill', m)
        assert 'ISO 2768-c' in t, m
    assert dwg.material_kind('6061-T6') == 'metal' and dwg.material_kind(None) is None


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_printed_blocks(u):
    for p in ('mjf', 'sls', 'sla', '3D printed', 'PA12'):
        assert 'ISO 2768-c' in dwg.tol_block(u, p)
    f = dwg.tol_block(u, 'fdm')
    assert 'FDM PRINT TOLERANCES' in f and '±0.5% OF SIZE' in f and 'ISO' not in f
    assert ('NOT LESS THAN ±.020' if u == 'in' else 'NOT LESS THAN ±0.5') in f


def test_pcb_block():
    i, m = dwg.tol_block('in', 'pcb'), dwg.tol_block('mm', 'pcb')
    for t, vals in ((i, ('±.008', '±.020', '±.003', '±10%')), (m, ('±0.2', '±0.5', '±0.08', '±10%'))):
        assert t.startswith('DIMENSIONS ARE IN') and 'PCB TOLERANCES' in t and 'ISO' not in t and 'IPC' not in t
        for v in vals:
            assert v in t


def test_harness_block_has_only_length_and_position():
    i, m = dwg.tol_block('in', 'harness'), dwg.tol_block('mm', 'harness')
    assert 'TO 12 +1.00/-0' in i and 'OVER 300 +5%/-0' in i and 'TO 12 ±.50' in i
    assert 'TO 300 +25/-0' in m and 'OVER 7500 +5%/-0' in m and 'TO 300 ±13' in m
    for t in (i, m):
        assert 'ANGLE' not in t and 'IPC' not in t and 'ISO' not in t
    assert dwg.tol_units(i) == {'in'} and dwg.tol_units(m) == {'mm'}


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_engraving_adds_one_line_before_the_asme_line(u):
    t = dwg.tol_block(u, 'mill, laser engraved', '304')
    assert t.split('\n')[-2].startswith('ENGRAVED MARKS: POSITION ±') and t.endswith('INTERPRET PER ASME Y14.5-2018')
    assert t.count('ENGRAVED') == 1
    assert 'ENGRAVED' not in dwg.tol_block(u, 'mill', '304')
    assert 'ENGRAVED' not in dwg.tol_block(None, 'laser engraved')


def test_router_and_co2_cut_rows():
    r = SM.sheet_tol_block('in', 12.0, cut='router', bends=False)
    assert 'CUT PART TOLERANCES' in r and 'CUT FEATURES (ROUTER)      ±.005' in r   # no thickness floor for a router
    c = SM.sheet_tol_block('in', 2.0, cut='co2_laser', bends=False)
    assert 'CUT FEATURES (CO2 LASER)   ±.005' in c
    assert '±.015' in SM.sheet_tol_block('in', 6.0, cut='co2_laser', bends=False)
    assert SM.sheet_tol_block('in', 2.0, cut='laser', bends=False).split('\n')[1].startswith('SHEET METAL TOLERANCES')


def test_assemblies_get_the_generic_block():
    for u in ('in', 'mm'):
        assert dwg.tol_block(u, 'assembly') == dwg.tol_block(u, 'generic') == dwg.tol_block(u, 'machined')


@pytest.mark.parametrize('note,kind,cut', [('CNC PLASMA CUT', 'cut', 'plasma'), ('CNC laser', 'cut', 'laser'),
                                           ('CNC-waterjet', 'cut', 'waterjet'), ('CNC router', 'cut', 'router'),
                                           ('laser cut, machined', 'machined', None), ('plasma cut tube', 'machined', None),
                                           ('laser, CNC milled', 'machined', None),
                                           ('plasma cut, press brake', 'bent', 'plasma')])
def test_cut_plus_machining_or_tube_is_machined(note, kind, cut):
    assert dwg.process_kind(note) == kind and dwg.cut_process(note) == cut
