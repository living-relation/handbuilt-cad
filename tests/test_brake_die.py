"""A press brake punch or die, the tooling itself, has its own tolerance block (DRAWING-RULES 58d)."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'drawing'), os.path.join(HERE, 'look')]
import dwg  # noqa: E402
import gate  # noqa: E402

LINE = {'in': '  GROUND SURFACES ±.0008', 'mm': '  GROUND SURFACES ±0.02'}


@pytest.mark.parametrize('note', ['brake_die', 'press brake die', 'PRESS BRAKE PUNCH, 4140, milled and ground', 'press_brake_punch', 'Press-brake tooling', 'brake_die, mill'])
def test_a_punch_or_die_is_a_machined_part_with_one_more_line(note):
    assert dwg.is_brake_die(note) and dwg.process_kind(note) == dwg.process_route(note) == 'machined'
    assert not {'punch', 'press_brake'} & set(dwg.process_keys(note))
    dwg.check_process(dict(pn='T-1', process=note, process_confirmed=True), 'part', 'A')
    for u in ('in', 'mm'):
        lines = dwg.tol_block(u, note).split('\n')
        assert lines.pop(-3) == LINE[u] and '\n'.join(lines) == dwg.tol_block(u, 'mill')      # the machined rows, so a change there is followed
    assert 'GROUND' not in dwg.tol_block(None, note)


@pytest.mark.parametrize('note,route', [('press_brake', 'bent'), ('laser, press_brake', 'bent'), ('laser, press brake, punch', 'bent'), ('laser cut, bent in press brake die V12', 'bent'),
                                        ('press brake die, welded_sheet', 'welded'), ('punch', 'cut'), ('mill', 'machined')])
def test_a_part_made_on_a_press_brake_keeps_its_block(note, route):
    assert dwg.process_route(note) == route and not dwg.is_brake_die(note)
    assert 'GROUND' not in dwg.tol_block('in', note) and dwg.die_notes_missing(note, []) == []


def test_a_laser_cut_die_keeps_the_cut_template():
    assert dwg.process_route('laser, press brake die') == 'cut' and dwg.is_brake_die('laser, press brake die')
    assert LINE['in'] in dwg.tol_block('in', 'laser, press brake die')


def test_what_the_notes_leave_out_is_said_and_never_filled_in():
    assert dwg.die_notes_missing('brake_die', []) == ['its hardness', 'which surfaces are ground', 'its largest load']
    assert dwg.die_notes_missing('brake_die', ['GRIND V FACES.', '52 HRC MIN.', 'MAX LOAD 20 TONS/FT.']) == []
    assert dwg.die_notes_missing('brake_die', ['GRIND V FACES.', '52 HRC MIN.']) == ['its largest load']


def test_the_sample_die_drawing(tmp_path, monkeypatch, capsys):
    import samples
    monkeypatch.setenv('DRAWING_INITIALS', 'TP')
    samples.brake_die(str(tmp_path))
    ck = json.load(open(tmp_path / 'brake_die.checks.json'))
    assert ck['ok'] and ck['tol_block'] == dwg.tol_block('in', 'brake_die') and ck['die_notes_missing'] == []
    assert 'DRAWING READY' in capsys.readouterr().out
    said = '\n'.join(gate.verdict(dict(ck, die_notes_missing=['its hardness']), 'brake_die.pdf'))
    assert said.startswith('DRAWING READY') and 'do not say its hardness' in said      # a warning, never an open item
