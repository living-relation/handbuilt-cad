"""A tolerance block for every process (DRAWING-RULES 58, the owner 2026-12-22): the process note's keys and words
pick the block (values: tests/test_tolerance_table.py)."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402
import sheetmetal as SM  # noqa: E402

KEYS = ['mill', 'turn', 'router', 'plasma', 'laser', 'co2_laser', 'laser_engrave', 'waterjet', 'punch', 'press_brake', 'brake_die',
        'welded_sheet', 'large_weldment', 'weldment', 'fdm', 'mjf', 'sls', 'sla', 'printed', 'pcb', 'harness', 'saw', 'generic']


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
    ('laser engraved', ['laser_engrave'], 'generic'), ('SAW TO LENGTH, DRILL', ['saw'], 'machined'),
    ('saw, press_brake', ['saw', 'press_brake'], 'bent'), ('sawtooth', [], 'sawtooth'), ('Purchased', [], 'purchased'), (None, [], '')])
def test_notes_read_their_processes(note, keys, kind):
    assert dwg.process_keys(note) == keys and dwg.process_kind(note) == kind


def test_cut_process_skips_engraving_and_reads_new_cuts():
    assert dwg.cut_process('laser engraved') is None
    assert dwg.cut_process('CO2 laser') == 'co2_laser' and dwg.cut_process('CNC router') == 'router'
    assert dwg.cut_process('plasma') == 'plasma'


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
