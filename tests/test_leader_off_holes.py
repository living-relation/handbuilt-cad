"""A hole's leader stays 1.5 mm clear of every other hole (DRAWING-RULES 27b; the owner picked it 2027-01-01), on a part sheet and on a flat
pattern; where no place does, the report lists it and the drawing is made."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'drawing'))
pytest.importorskip('build123d')
from shapely.geometry import LineString, Point  # noqa: E402

import dwg  # noqa: E402
import part  # noqa: E402
import sheetmetal as SM  # noqa: E402


class View:
    vis = hid = ()
    def __init__(s, b): s.b = b
    def bbox(s): return s.b
    def uv2pg(s, x): return x


def _sheet(holes, view):
    sh = dwg.Sheet(); occ = part.Occ(); occ.add(view.b)
    sh.hole_leaders = [('top', np.array(c, float), r, t) for c, r, t in holes]
    return sh, occ


def _gap(path, c, r):
    return LineString(path).distance(Point(*c)) - r


def test_a_leader_goes_round_the_hole_beside_its_own():
    v = View((100., 100., 180., 160.)); holes = [((110., 130.), 2., '⌀4'), ((97., 137.), 4., '⌀8'), ((123., 137.), 4., '⌀8'), ((97., 123.), 4., '⌀8')]
    sh, occ = _sheet(holes, v)
    part.place_leaders(sh, occ, [(v, holes[0][0], '⌀4 THRU', False, (np.array(holes[0][0]), 2.))])
    path, = [ld.path for ld in sh.leaders]
    assert all(_gap(path, c, r) >= dwg.HOLE_GAP - .01 for c, r, _ in holes[1:])
    assert dwg.leader_crossings([sh]) == []


def test_the_report_lists_a_leader_over_or_beside_another_hole():
    def found(y):
        sh, _ = _sheet([((110., 130.), 2., '⌀4'), ((130., y), 5., '⌀10')], View((100., 100., 180., 160.)))
        sh.leader([(112., 130.), (150., 130.), (156., 130.)], name='⌀4 THRU')
        return [q['over'] for q in dwg.leader_crossings([sh])]
    assert found(130.) == found(136.) == ['hole ⌀10'] and found(136.6) == []      # through it; 1 mm off its edge; 1.6 mm off


def test_a_flat_pattern_leader_keeps_the_same_room():
    edge = [[(20, 20), (200, 20), (200, 160), (20, 160), (20, 20)]]; p = np.array([110., 90.])
    usual = SM._callout_lead(p, (30, 16), 3.)
    at = usual.interpolate(.6, normalized=True); n = np.array([-16., 30.]) / np.hypot(16, 30)
    other = np.array([at.x, at.y]) + n * 4.8      # its edge 0.8 mm from the usual leader
    q = [(p, 3.), (other, 4.)]
    tip, off = SM._callout_spot([p], 3., '⌀6 THRU', (30, 16), (20, 20, 200, 160), [], q, outline=edge)
    assert SM._callout_lead(tip, off, 3.).distance(Point(*other)) >= 4 + dwg.HOLE_GAP - .01
