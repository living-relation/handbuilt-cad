"""Counterbores and countersinks print from the end they are cut from, with the model's own diameter and angle whatever the angle
is, and one that cannot be printed is listed (DRAWING-RULES 21b; reported from SR Drawing, 2026-12-24; every angle: the owner,
2026-12-26, "Look up how solid works does it": its hole callout prints the hole's own countersink diameter and angle)."""
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Align, Box, Cylinder, Plane, Pos, Rot, Solid, export_step, import_step  # noqa: E402
import dwg  # noqa: E402
import part  # noqa: E402

MM = (Align.CENTER, Align.CENTER, Align.MIN)


@pytest.fixture(autouse=True)
def _metric():
    dwg.set_units('mm')
    yield
    dwg.set_units('in')


def plate(t):
    return Box(30, 30, t, align=MM)


def bore(d, z0, z1):
    return Pos(0, 0, z0) * Cylinder(d / 2, z1 - z0, align=MM)


def sink(big, d, deg, z, up=True):
    """a cone whose wide end is at z; up: it opens toward +Z."""
    return Solid.make_cone(big / 2, d / 2, (big - d) / 2 / math.tan(math.radians(deg / 2)), Plane((0, 0, z), z_dir=(0, 0, -1 if up else 1)))


def read(solid, **spec):
    """(the one callout's lines, what is listed as not called out)."""
    groups, _, _ = part.hole_callouts(solid.solids()[0], 'machined', spec)
    assert len(groups) <= 1, list(groups)
    return ([t for _, t in groups] or [''])[0].split('\n'), [(w, why) for _, w, why, _ in spec['_hole_unread']]


@pytest.mark.parametrize('deg', [45, 60, 82, 90, 100, 110, 120, 140, 150])
def test_every_countersink_angle_prints_on_both_sides(deg):
    base = plate(6) - bore(5, -1, 7)
    assert read(base - sink(9, 5, deg, 6)) == (['⌀5 THRU', f'⌵ ⌀9 X {deg}°'], [])
    assert read(base - sink(9, 5, deg, 0, up=False)) == (['⌀5 THRU', f'⌵ ⌀9 X {deg}°, FAR SIDE'], [])


def test_the_reported_hole_from_a_step_file(tmp_path):
    """2 mm plate, 5.0 hole, 9.0 x 100 degree countersink: 50.000000000000014 degrees a side."""
    f = str(tmp_path / 'p.step'); export_step(plate(2) - bore(5, -1, 3) - sink(9, 5, 100, 2), f)
    assert read(import_step(f))[0] == ['⌀5 THRU', '⌵ ⌀9 X 100°']


def test_both_sides():
    s = plate(8) - bore(5, -1, 9)
    assert read(s - sink(9, 5, 90, 8) - sink(8, 5, 100, 0, up=False))[0] == ['⌀5 THRU', '⌵ ⌀9 X 90°', '⌵ ⌀8 X 100°, FAR SIDE']
    assert read(s - bore(12, 6, 9) - bore(10, -1, 3))[0] == ['⌀5 THRU', '⌴ ⌀12 ↧2', '⌴ ⌀10 ↧3, FAR SIDE']   # was swapped
    assert read(s - bore(9, 5, 9) - sink(9, 5, 90, 0, up=False))[0] == ['⌀5 THRU', '⌴ ⌀9 ↧3', '⌵ ⌀9 X 90°, FAR SIDE']


def test_far_side_only_is_never_printed_as_near():
    s = plate(8) - bore(5, -1, 9)
    assert read(s - bore(9, -1, 2))[0] == ['⌀5 THRU', '⌴ ⌀9 ↧2, FAR SIDE']


def test_near_side_is_the_side_the_view_looks_at():
    s = plate(4) - bore(5, -1, 5) - sink(9, 5, 90, 4)                       # cut from its +Z face
    assert read(Rot(90, 0, 0) * s)[0][1] == '⌵ ⌀9 X 90°'                   # now the front face, which the front view shows
    assert read(Rot(-90, 0, 0) * s)[0][1] == '⌵ ⌀9 X 90°, FAR SIDE'         # the back face
    assert read(Rot(0, 90, 0) * s)[0][1] == '⌵ ⌀9 X 90°'                   # the +X face, right view
    assert read(Rot(0, -90, 0) * s)[0][1] == '⌵ ⌀9 X 90°, FAR SIDE'
    assert read(s, hole_view={'Z': 'bottom'})[0][1] == '⌵ ⌀9 X 90°, FAR SIDE'   # callouts moved to the bottom view


def test_steps_on_one_side_stay_on_that_side():
    s = plate(12) - bore(5, -1, 13) - bore(9, 6, 13)
    assert read(s - bore(12, 10, 13))[0] == ['⌀5 THRU', '⌴ ⌀9 ↧6', '⌴ ⌀12 ↧2']
    assert read(s - sink(11, 9, 90, 12))[0] == ['⌀5 THRU', '⌴ ⌀9 ↧6', '⌵ ⌀11 X 90°']
    assert read(plate(8) - bore(5, -1, 9) - bore(12, 5, 9) - sink(9, 5, 90, 5))[0] == ['⌀5 THRU', '⌴ ⌀12 ↧3', '⌵ ⌀9 X 90°']


def test_drill_points_are_no_countersinks():
    blind = plate(12) - bore(5, 4, 13)
    for deg in (118, 135):
        tip = sink(5, .001, deg, 4)
        assert read(blind - tip) == (['⌀5 ↧8'], [])
        assert read(blind - tip - sink(9, 5, 90, 12)) == (['⌀5 ↧8', '⌵ ⌀9 X 90°'], [])
        step = plate(12) - bore(5, -1, 13) - bore(10, 6, 13) - sink(10, 5, deg, 6)      # a wider drill's floor
        assert read(step) == (['⌀5 THRU', '⌴ ⌀10 ↧6'], [])


@pytest.mark.parametrize('up', [True, False])
def test_a_narrow_cone_prints_its_own_angle_too(up):
    """6 degrees was listed as a taper and left off the drawing; the model's own diameter and angle print, whatever the angle."""
    s = Cylinder(15, 20, align=MM) - bore(10, -1, 21) - sink(12, 10, 6, 20 if up else 0, up=up)
    assert read(s) == (['⌀10 THRU', '⌵ ⌀12 X 6°' + ('' if up else ', FAR SIDE')], [])


@pytest.mark.parametrize('cut, what, why', [
    (sink(5.5, 5, 90, 12), '⌀5.5 X 90° cone', 'broken edge'),
    (bore(9, 4, 6), '⌀9 bore', 'it is inside the hole, not at either end'),
    (bore(9, 4, 6) + bore(7, 6, 13), '⌀9 bore', 'an undercut: the bore above it is narrower'),
    (bore(9, 6, 13) + sink(9, 5, 90, 6), '⌀9 X 90° cone', 'it is the floor of a wider bore')])
def test_what_cannot_be_read_is_listed(cut, what, why):
    lines, unread = read(plate(12) - bore(5, -1, 13) - cut)
    assert unread == [(f'{what} in the ⌀5 hole', why)] and not any('⌵' in x or 'FAR' in x for x in lines)


def test_a_cone_with_no_bore_is_listed():
    assert read(plate(2) - sink(9, 5, 90, 2)) == ([''], [('⌀9 X 90° cone', 'it has no straight bore')])


def test_the_users_own_words_settle_it():
    s = plate(12) - bore(5, -1, 13) - sink(9, 5, 140, 12)
    assert read(s, hole_text={('Z', 5.0): '⌀5 THRU, SEE NOTE 3'}) == (['⌀5 THRU, SEE NOTE 3'], [])
    s = plate(12) - bore(5, -1, 13) - sink(5.5, 5, 90, 12)
    assert read(s, break_edges='BREAK ALL EDGES .25') == (['⌀5 THRU'], [])


def test_the_drawing_warns(tmp_path, capsys):
    f = str(tmp_path / 'p.step'); export_step(plate(12) - bore(5, -1, 13) - bore(9, 4, 6), f)
    spec = dict(file=f, pn='T-1', title='PLATE', material='6061-T6 ALUMINUM', process='machined', process_confirmed=True, units='mm', drawn='TT')
    part.make_part(dict(spec), str(tmp_path / 'b.pdf'))      # a section gives the groove's diameter (DRAWING-RULES 49a), so nothing is missing
    assert not any(w['problem'] == 'hole_step_not_called_out' for w in json.load(open(tmp_path / 'b.checks.json'))['drafting_warnings'])
    capsys.readouterr()
    part.make_part(dict(spec, outsides=False), str(tmp_path / 'a.pdf'))      # no such section asked for: listed
    w = [w for w in json.load(open(tmp_path / 'a.checks.json'))['drafting_warnings'] if w['problem'] == 'hole_step_not_called_out']
    assert len(w) == 1 and w[0]['view'] == 'top' and '⌀9 bore' in w[0]['dim'] and w[0]['sheet'] == 1
    assert 'hole_step_not_called_out' in capsys.readouterr().out
