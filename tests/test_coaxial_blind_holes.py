"""Two blind holes drilled toward each other are two holes, never one through hole (DRAWING-RULES 21a)."""
import os
import sys

import pytest
from build123d import Box, Cone, Cylinder, Pos, Rot

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import feat
import part
import slant


def bore(x, d, L=20):
    return Pos(x, 0, 0) * Rot(0, 90, 0) * Cylinder(d / 2, L)


def callouts(*tools, block=(60, 40, 30)):
    s = Box(*block).cut(*tools).solids()[0]
    return sorted((t, len(ii)) for (_, t), ii in part.hole_callouts(s, 'machined', dict(units='mm'))[0].items())


@pytest.mark.parametrize('left', [8, 6])
def test_blind_holes_from_both_ends_are_two_holes(left):
    """equal sizes read as one THRU hole, unequal ones as a THRU hole with a counterbore."""
    assert callouts(bore(30, 8), bore(-30, left)) == sorted([('⌀8.0 ↧10.0', 1), (f'⌀{left}.0 ↧10.0\n(FROM -X SIDE)', 1)])


def test_a_thin_wall_between_them_counts():
    assert callouts(bore(30, 8, 59), bore(-30, 8, 60)) == [('⌀8.0 ↧29.5', 1), ('⌀8.0 ↧30.0\n(FROM -X SIDE)', 1)]


def test_a_thin_floor_is_a_floor():
    """1 mm of metal under an ⌀8 hole used to read as THRU."""
    assert callouts(bore(30, 8, 118)) == [('⌀8.0 ↧59.0', 1)]


def test_a_gap_of_air_keeps_one_through_hole():
    assert callouts(bore(0, 8, 80), Box(20, 60, 20)) == [('⌀8.0 THRU', 1)]                       # a clevis
    assert callouts(bore(0, 8, 80), Cylinder(9, 40)) == [('⌀18.0 THRU', 1), ('⌀8.0 THRU', 1)]       # a wider cross bore


def test_a_solid_plate_between_two_drilled_plates_parts_them():
    s = [Pos(x, 0, 5) * Box(10, 60, 30) for x in (-12, 12)]
    assert callouts(bore(30, 8, 26), bore(-30, 8, 26), *s) == [('⌀8.0 THRU', 2)]


def test_steps_on_both_ends_of_a_real_through_hole_stay_with_it():
    c = Pos(28.5, 0, 0) * Rot(0, 90, 0) * Cone(3, 6, 3)
    (t, n), = callouts(bore(0, 6, 80), bore(-30, 12, 10), c)
    assert n == 1 and t.startswith('⌀6.0 THRU') and '⌴ ⌀12.0' in t and '⌵ ⌀12.0' in t


def test_slanted_blind_holes_across_a_round_part():
    p = Cylinder(40, 30).cut(*[Rot(0, 0, a) * Pos(39, 0, 0) * bore(0, 8, 22) for a in (20, 200)]).solids()[0]
    assert [h['through'] for _, hs in slant.holes(p) for h in hs] == [False, False]
