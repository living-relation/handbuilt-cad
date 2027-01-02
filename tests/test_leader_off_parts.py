"""A balloon's leader in an exploded view keeps off the other parts where a free place exists; where none does it is a note (DRAWING-RULES
24a; the owner picked it 2027-01-01)."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'drawing'), str(ROOT / 'tests')]
pytest.importorskip('build123d')
from shapely.geometry import box  # noqa: E402

import asm  # noqa: E402
import balloonroom as BR  # noqa: E402
import gate  # noqa: E402
import offparts  # noqa: E402

PAGE = (10., 10., 420., 270.); R = 4.0


class View:
    def bbox(self): return (100., 100., 160., 140.)


def _settle(out, area, tips):
    return offparts.settle(out, View(), area, tips, R, 9, asm.BAL_GAP, BR.Room(PAGE), asm.balloon_lead)


def _parts(o, areas):
    return int(offparts.over([asm.balloon_lead(o[1], o[2], R)], areas)[0][0])


def test_a_leader_over_another_part_moves_to_a_free_place():
    tip = np.array([130., 120.]); start = [(1, np.array([176., 150.]), tip)]
    wall = box(138., 104., 158., 136.)      # a part between the tip and its balloon
    assert _parts(start[0], [wall]) == 1
    out, left = _settle(start, {1: [wall]}, {1: [tip]})
    assert left == {} and _parts(out[0], [wall]) == 0 and np.allclose(out[0][2], tip)
    assert asm.lead_problem(asm.balloon_lead(out[0][1], tip, R)) is None


def test_one_with_no_free_place_stays_and_is_noted():
    tip = np.array([130., 120.]); start = [(1, np.array([176., 150.]), tip)]
    ring = box(101., 101., 159., 139.).difference(box(127., 117., 133., 123.))
    out, left = _settle(start, {1: [ring]}, {1: [tip]})
    assert out[0] is start[0] and left == {1: 1}


def test_a_clear_leader_is_left_alone():
    start = [(1, np.array([176., 150.]), np.array([150., 125.])), (2, np.array([90., 150.]), np.array([110., 125.]))]
    out, left = _settle(start, {1: [box(101., 101., 120., 110.)], 2: []}, {})
    assert left == {} and all(o is s for o, s in zip(out, start))


def test_an_exploded_view_has_no_leader_over_a_part(tmp_path, monkeypatch):
    """the crowded plate of rule 27a: what is left over another part is a note and holds nothing."""
    from test_balloon_room import _crowd
    monkeypatch.setenv('DRAWING_INITIALS', 'DG'); got = []; real = offparts.settle
    monkeypatch.setattr(offparts, 'settle', lambda out, v, area, *a, **k: (got.append((out, area)), real(out, v, area, *a, **k))[1])
    ck = asm.make_assembly(_crowd(9, 3, 30), str(tmp_path / 'a.pdf'))
    (before, area), = got
    was = sum(_parts(o, area[o[0]]) for o in before)
    assert sum(q['parts'] for q in ck['leaders_over_parts']) < was and ck['not_ballooned'] == [] and ck['leader_crossings'] == []
    assert not [o for o in gate.found(ck) if o['key'] == 'leaders_over_parts']
