"""THRU only on holes that go through: two blind holes facing each other are two holes, and a thin floor is a floor (DRAWING-RULES 21a)."""
import math
import os
import sys

import pytest
from build123d import Box, Cone, Cylinder, Pos, Rot, Sphere

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import feat
import part
import auxview


def bore(x, d, L=20):
    return Pos(x, 0, 0) * Rot(0, 90, 0) * Cylinder(d / 2, L)


def callouts(*tools, block=(60, 40, 30)):
    s = Box(*block).cut(*tools).solids()[0]
    return sorted((t, len(ii)) for (_, t), ii in part.hole_callouts(s, 'machined', dict(units='mm'))[0].items())


@pytest.mark.parametrize('left', [8, 6])
def test_blind_holes_from_both_ends_are_two_holes(left):
    """equal sizes read as one THRU hole, unequal ones as a THRU hole with a counterbore."""
    assert callouts(bore(30, 8), bore(-30, left)) == ([('⌀8.0 ↧10.0', 2)] if left == 8 else [('⌀6.0 ↧10.0', 1), ('⌀8.0 ↧10.0', 1)])


def test_a_thin_wall_between_them_counts():
    assert callouts(bore(30, 8, 59), bore(-30, 8, 60)) == [('⌀8.0 ↧29.5', 1), ('⌀8.0 ↧30.0', 1)]


@pytest.mark.parametrize('floor', [1.0, .3, .05, .005])
def test_a_thin_floor_is_a_floor(floor):
    """1 mm of metal under an ⌀8 hole used to read as THRU (reported by Spark Robotic Projects too)."""
    for sign in (1, -1):
        (t, n), = callouts(bore(sign * 30, 8, 2 * (60 - floor)))
        assert n == 1 and 'THRU' not in t and t.startswith(f"⌀8.0 ↧{60 - floor:.1f}")


@pytest.mark.parametrize('floor', [1.0, .3, .05])
def test_a_drill_point_that_ends_close_to_the_far_face(floor):
    h = 4 / math.tan(math.radians(59)); deep = 60 - floor - h
    tip = Pos(30 - deep - h / 2, 0, 0) * Rot(0, -90, 0) * Cone(4, 0, h)
    assert not any('THRU' in t for t, _ in callouts(bore(30, 8, 2 * deep).fuse(tip)))


def test_a_ball_end_is_a_floor():
    assert callouts(bore(30, 8, 40).fuse(Pos(10, 0, 0) * Sphere(4))) == [('⌀8.0 ↧20.0', 1)]


def holes(solid):
    return sorted((round(h['dia'], 1), h['through']) for h in feat.analyze(solid.solids()[0])[0])


def test_true_through_holes_stay_through():
    block = Box(60, 40, 30)
    lean = Pos(0, 0, 25) * Rot(0, 25, 0) * Box(120, 80, 20)
    assert holes(block.cut(lean, Cylinder(4, 80))) == [(8, True)]                                         # out of a slanted face
    assert holes(Rot(0, 90, 0) * Cylinder(20, 60).cut(Rot(0, 90, 0) * Cylinder(4, 80))) == [(8, True)]    # both ends in a round face
    for d in (8, 8.5, 12):                                                                                # into another hole, equal size too
        s = block.cut(Rot(90, 0, 0) * Cylinder(d / 2, 60), Pos(0, 0, 20) * Cylinder(4, 40))
        assert holes(s) == sorted([(8, True), (round(d, 1), True)])
    assert holes(Cylinder(30, 20).cut(Cylinder(20, 30), Pos(25, 0, 0) * Rot(0, 90, 0) * Cylinder(3, 20))) == [(6, True), (40, True)]
    slit = Pos(-10, 0, 0) * Box(2, 30, 60)                                                                # it ends in a narrow slot
    assert callouts(bore(30, 8, 78), slit)[0][0] == '⌀8.0 THRU'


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


def test_angled_blind_holes_across_a_round_part():
    p = Cylinder(40, 30).cut(*[Rot(0, 0, a) * Pos(39, 0, 0) * bore(0, 8, 22) for a in (20, 200)]).solids()[0]
    assert [h['through'] for _, hs in auxview.holes(p) for h in hs] == [False, False]


@pytest.mark.parametrize('skin, text', [(.00015, '⌀8.0 THRU'), (.0009, '⌀8.0 THRU'), (.002, '⌀8.0 ↧60.0'), (.005, '⌀8.0 ↧60.0')])
def test_a_slip_in_the_model_is_not_a_floor(skin, text):
    """two faces 0.00015 mm apart that should be one leave a skin over the exit (a flange at Spark Robotic Projects)."""
    assert callouts(bore(30, 8, 2 * (60 - skin))) == [(text, 1)]


def test_a_slip_between_two_bores_is_not_a_wall():
    assert callouts(bore(30, 8, 60), bore(-30, 8, 60 - .0003)) == [('⌀8.0 THRU', 1)]


def test_an_exit_through_two_faces_a_hair_apart():
    for step in (.00015, .3):
        half = Pos(15, 0, -15 - step / 2) * Box(30, 40, step)
        assert holes(Box(60, 40, 30).fuse(half).cut(Cylinder(3, 80))) == [(6, True)]


def test_facing_tapped_holes_keep_their_own_thread_and_depth():
    def tapped(*tools):
        s = Box(60, 40, 30).cut(*tools).solids()[0]
        spec = dict(units='mm', threads={3.3: ('M4X0.7', .7), 5.0: ('M6X1', 1.0)}, thread_depth={3.3: 8, 5.0: 9})
        return sorted((t, len(ii)) for (_, t), ii in part.hole_callouts(s, 'machined', spec)[0].items())
    assert tapped(bore(30, 3.3, 24), bore(-30, 3.3, 30)) == [('M4X0.7-6H ↧8.0\n⌀3.3 ↧12.0', 1), ('M4X0.7-6H ↧8.0\n⌀3.3 ↧15.0', 1)]
    assert tapped(bore(30, 3.3, 24), bore(-30, 5, 24)) == [('M4X0.7-6H ↧8.0\n⌀3.3 ↧12.0', 1), ('M6X1-6H ↧9.0\n⌀5.0 ↧12.0', 1)]
    assert tapped(bore(0, 3.3, 80)) == [('M4X0.7-6H THRU', 1)]


@pytest.mark.parametrize('core', [2, 6, 9, 9.8])
def test_a_ring_groove_is_open_and_blind(core):
    """a core stands in the middle of the bore: the line beside it starts in air (reported by Spark Robotic Projects)."""
    ring = Pos(0, 0, 6) * (Cylinder(10, 8) - Cylinder(core, 8))
    (h,), _, _ = feat.analyze((Cylinder(20, 20) - ring).solids()[0])
    assert h['open_hi'] and not h['open_lo'] and not h['through'] and round(h['len'], 3) == 8


def test_a_bore_filled_by_another_body_is_no_hole():
    """its wall has metal on both sides; filled half way it is a blind hole."""
    from build123d import Compound
    plate = (Box(40, 40, 20) - Cylinder(8, 30)).solids()[0]; plug = lambda z, L: Compound([plate, (Pos(0, 0, z) * Cylinder(8, L)).solids()[0]])
    assert feat.analyze(plug(0, 20))[0] == []
    (h,), _, _ = feat.analyze(plug(-5, 10))
    assert h['open_hi'] and not h['open_lo']
