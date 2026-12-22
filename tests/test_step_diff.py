"""tools/checks/step_diff.py (CAD-RULES 2): a moved notch, a changed label or a resized feature is a model change even when
the volume matches."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, '..', 'tools', 'checks', 'step_diff.py')
sys.path.insert(0, os.path.join(HERE, '..', 'tools', 'checks'))
import step_diff  # noqa: E402
from build123d import Box, Location, export_step  # noqa: E402


def _part(tmp_path, name, notch_x=10.0, notch=(4.0, 6.0)):
    p = Box(60, 30, 10) - Box(notch[0], notch[1], 4).moved(Location((notch_x, 15 - notch[1] / 2, 3)))
    f = str(tmp_path / name)
    export_step(p, f)
    return f


def test_same_part_is_same(tmp_path):
    a, b = _part(tmp_path, 'a.step'), _part(tmp_path, 'b.step')
    rep = step_diff.compare(a, b)
    assert not rep['changed'] and rep['same'] == rep['faces'][0] == rep['faces'][1]
    assert step_diff.main([a, b]) == 0


def test_notch_moved_1mm_is_listed_though_volume_matches(tmp_path, capsys):
    a, b = _part(tmp_path, 'a.step'), _part(tmp_path, 'b.step', notch_x=11.0)
    rep = step_diff.compare(a, b)
    assert rep['volume_mm3'][0] == pytest.approx(rep['volume_mm3'][1])
    assert rep['changed'] and rep['moved']
    assert sum(m['by'][0] == pytest.approx(1.0) for m in rep['moved']) == 4     # the notch's own four faces
    out = str(tmp_path / 'r.json')
    assert step_diff.main([a, b, '--json', out]) == 1
    assert 'moved or reshaped by (1.000, 0.000, 0.000)' in capsys.readouterr().out
    assert json.load(open(out))['changed'] is True


def test_resized_notch_shows_removed_and_added(tmp_path):
    a, b = _part(tmp_path, 'a.step'), _part(tmp_path, 'b.step', notch=(4.0, 8.0))
    rep = step_diff.compare(a, b)
    assert rep['changed'] and rep['removed'] and rep['added']


def test_unreadable_file_exits_2(tmp_path):
    a = _part(tmp_path, 'a.step')
    r = subprocess.run([sys.executable, TOOL, a, str(tmp_path / 'missing.step')], capture_output=True, text=True)
    assert r.returncode == 2 and 'STOP' in r.stderr
