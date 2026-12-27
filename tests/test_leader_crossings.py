"""DRAWING-RULES 27a: a leader over another annotation is a warning, never an open item (the owner, 2026-12-26: "it can't be a blocker")."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'drawing'))
build123d = pytest.importorskip('build123d')

import asm  # noqa: E402
import draftcheck  # noqa: E402
import dwg  # noqa: E402
import gate  # noqa: E402


def _sheet():
    """balloon 1's leader runs over balloon 2 and its leader, and a note's leader runs over the text EDGE."""
    sh = dwg.Sheet()
    asm.balloon(sh, (140, 160), 1, (100, 100)); asm.balloon(sh, (116, 130), 2, (112, 105))
    dwg.leader(sh, (200, 100), (230, 130), 'NOTE'); sh.txt(212, 112, 'EDGE')
    return sh


def test_each_crossing_is_listed_once():
    got = {(c['leader'], c['over']) for c in dwg.leader_crossings([_sheet()])}
    assert got == {('balloon 1', 'balloon 2'), ('balloon 1', 'leader of balloon 2'), ('NOTE', 'text EDGE')}


def test_leaders_that_run_clear_list_nothing():
    sh = dwg.Sheet()
    asm.balloon(sh, (80, 130), 1, (100, 100)); asm.balloon(sh, (140, 130), 2, (112, 100)); dwg.leader(sh, (200, 100), (230, 130), 'NOTE')
    assert dwg.leader_crossings([sh]) == []


def test_leaders_that_touch_or_lie_on_each_other_count_like_a_crossing():
    """two balloons side by side whose level ends meet in the middle read as one line that joins the balloons."""
    sh = dwg.Sheet()
    asm.balloon(sh, (100, 150), 1, (125, 130)); asm.balloon(sh, (113.5, 150), 2, (95, 130))      # level ends lie on each other
    a, b = asm.balloon_lead((100, 150), (125, 130)), asm.balloon_lead((113.5, 150), (95, 130))
    assert abs(a[1][1] - b[1][1]) < 1e-9 and a[1][0] > b[1][0]      # one height, and each runs past the other's end
    assert [(c['leader'], c['over']) for c in dwg.leader_crossings([sh])] == [('balloon 1', 'leader of balloon 2')]
    log = asm.BalloonLog(); log.view('V'); log.add([(1, np.array([100., 150.]), np.array([125., 130.])), (2, np.array([113.5, 150.]), np.array([95., 130.]))], 4.0)
    assert log.cur['crossings'] == 1      # the count of the view says the same
    p = np.array([[100., 100.], [120., 130.], [124., 130.]])
    assert dwg.leaders_meet(p, [[104., 106.], [120., 130.], [130., 130.]])      # one lies on the other
    assert not dwg.leaders_meet(p, p + (2, -2))      # side by side with paper between them
    assert not dwg.leaders_meet(p, [[100., 100.], [80., 130.], [76., 130.]])      # two leaders from one tip meet there on purpose
    assert dwg.leaders_meet(p, [[130., 100.], [100., 120.], [96., 120.]])      # a plain crossing


def test_only_a_leader_over_a_text_is_let_through():
    sh = _sheet()
    assert [w for w in draftcheck.text_overlaps(sh) if w['problem'] == 'line_over_text'] == []
    sh.line((205, 112), (220, 112))      # the part, or an extension line
    assert [w['dim'] for w in draftcheck.text_overlaps(sh) if w['problem'] == 'line_over_text'] == ['EDGE']


def test_a_crossing_does_not_stop_the_drawing(tmp_path, capsys):
    log = asm.BalloonLog(); log.view('V')
    log.add([(1, np.array([140., 160.]), np.array([100., 100.])), (2, np.array([116., 130.]), np.array([112., 105.]))], 4.0)
    assert log.cur['leaders_over'] == 1 and log.cur['crossings'] == 1
    pdf = tmp_path / 'x.pdf'; pdf.write_bytes(b'%PDF-1.4 ' + gate.CREATOR.encode())
    ck = dwg.write_checks(str(pdf), 'P-1', log, extra=dict(leader_crossings=dwg.leader_crossings([_sheet()])))
    said = capsys.readouterr().out
    assert ck['ok'] and ck['ready'] and ck['release_ready'] and not ck['open_items'] and gate.check_pdf(str(pdf), release=True) == []
    assert 'DRAWING READY: P-1' in said and 'warning, not an open item: leaders cross another annotation in 3 place(s)' in said and 'balloon 1 over balloon 2' in said
    assert len(json.loads((tmp_path / 'x.checks.json').read_text())['leader_crossings']) == 3
