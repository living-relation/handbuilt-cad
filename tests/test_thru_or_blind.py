"""THRU only on holes that go all the way through: two blind holes facing each other are two holes, and any floor is a floor, however
thin (the owner, 2026-12-26: "Through means literally all the way through"). Where more of the part stands in line with a hole, the
callout says which walls it goes through (DRAWING-RULES 21a)."""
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
    assert callouts(bore(30, 8), bore(-30, left)) == ([('⌀8 ↧10', 2)] if left == 8 else [('⌀6 ↧10', 1), ('⌀8 ↧10', 1)])


def test_a_thin_wall_between_them_counts():
    assert callouts(bore(30, 8, 59), bore(-30, 8, 60)) == [('⌀8 ↧29.5', 1), ('⌀8 ↧30', 1)]


@pytest.mark.parametrize('floor', [1.0, .3, .05, .005])
def test_a_thin_floor_is_a_floor(floor):
    """1 mm of metal under an ⌀8 hole used to read as THRU (reported by Spark Robotic Projects too)."""
    for sign in (1, -1):
        (t, n), = callouts(bore(sign * 30, 8, 2 * (60 - floor)))
        assert n == 1 and 'THRU' not in t and t.startswith(f"⌀8 ↧{round(60 - floor, 3):g}")


@pytest.mark.parametrize('floor', [1.0, .3, .05])
def test_a_drill_point_that_ends_close_to_the_far_face(floor):
    h = 4 / math.tan(math.radians(59)); deep = 60 - floor - h
    tip = Pos(30 - deep - h / 2, 0, 0) * Rot(0, -90, 0) * Cone(4, 0, h)
    assert not any('THRU' in t for t, _ in callouts(bore(30, 8, 2 * deep).fuse(tip)))


def test_a_ball_end_is_a_floor():
    assert callouts(bore(30, 8, 40).fuse(Pos(10, 0, 0) * Sphere(4))) == [('⌀8 ↧20', 1)]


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
    assert callouts(bore(30, 8, 78), slit)[0][0] == '⌀8 THRU NEAR SIDE ONLY'                               # the block goes on behind the slot


def test_a_gap_of_air_keeps_one_through_hole():
    assert callouts(bore(0, 8, 80), Box(20, 60, 20)) == [('⌀8 THRU ALL', 1)]                       # a clevis: through both ears
    assert callouts(bore(0, 8, 80), Cylinder(9, 40)) == [('⌀18 THRU', 1), ('⌀8 THRU ALL', 1)]       # a wider cross bore


def test_a_solid_plate_between_two_drilled_plates_parts_them():
    s = [Pos(x, 0, 5) * Box(10, 60, 30) for x in (-12, 12)]
    assert callouts(bore(30, 8, 26), bore(-30, 8, 26), *s) == [('⌀8 THRU FAR SIDE ONLY', 1), ('⌀8 THRU NEAR SIDE ONLY', 1)]      # both read from +X here


U = Box(60, 40, 30).cut(Pos(0, 0, 5) * Box(40, 40, 30))        # a machined U-bracket: wings at x = -30 .. -20 and 20 .. 30


@pytest.mark.parametrize('tools, text', [
    ((bore(0, 8, 80),), '⌀8 THRU ALL'),                                          # through both wings
    ((bore(30, 8, 30),), '⌀8 THRU NEAR SIDE ONLY'),                              # the wing the right view looks at
    ((bore(-30, 8, 30),), '⌀8 THRU FAR SIDE ONLY'),                              # the other wing, were it called out from the right
    ((bore(30, 12, 30), bore(-30, 6, 30)), '⌀12 THRU NEAR SIDE ONLY\n⌀6 THRU FAR SIDE ONLY')])      # a wide hole, and a small one seen through it
def test_walls_in_line_with_a_hole_are_named(tools, text):
    """a plain THRU on a U-bracket would put the hole through both wings (the owner, 2026-12-26); reported by Spark Robotic Projects too."""
    s = U.cut(*tools).solids()[0]
    assert [t for _, t in part.hole_callouts(s, 'machined', dict(units='mm'))[0]] == [text]


def test_a_plain_plate_keeps_a_plain_thru():
    assert callouts(bore(0, 8, 80)) == [('⌀8 THRU', 1)]
    assert callouts(Cylinder(3, 60), Pos(0, 0, 14) * Cylinder(6, 4)) == [('⌀6 THRU\n⌴ ⌀12 ↧3', 1)]


def test_a_tapped_hole_names_its_walls_too():
    s = U.cut(bore(30, 3.3, 30)).solids()[0]
    assert [t for _, t in part.hole_callouts(s, 'machined', dict(units='mm', threads={3.3: 'M4X0.7'}))[0]] == ['M4X0.7 THRU NEAR SIDE ONLY']


def test_a_rounded_mouth_is_no_second_wall():
    from build123d import Axis, GeomType, fillet
    p = Box(40, 40, 20) - Cylinder(5, 20)
    p = fillet(p.edges().filter_by(GeomType.CIRCLE).sort_by(Axis.Z)[-1:], 2)
    (h,), _, _ = feat.analyze(p.solids()[0])
    assert h['through'] and len(h['walls']) == 1


def test_steps_on_both_ends_of_a_real_through_hole_stay_with_it():
    c = Pos(28.5, 0, 0) * Rot(0, 90, 0) * Cone(3, 6, 3)
    (t, n), = callouts(bore(0, 6, 80), bore(-30, 12, 10), c)
    assert n == 1 and t.startswith('⌀6 THRU') and '⌴ ⌀12' in t and '⌵ ⌀12' in t


def test_angled_blind_holes_across_a_round_part():
    p = Cylinder(40, 30).cut(*[Rot(0, 0, a) * Pos(39, 0, 0) * bore(0, 8, 22) for a in (20, 200)]).solids()[0]
    assert [h['through'] for _, hs in auxview.holes(p) for h in hs] == [False, False]


@pytest.mark.parametrize('skin', [.00015, .0005, .0009, .002, .005])
def test_metal_left_is_a_floor_however_thin_and_nothing_warns(skin):
    """under 0.001 mm used to print THRU, as a slip in the model. Metal is left, so the depth prints, and no warning comes with
    it (the owner, 2027-01-01: "no warning ever")."""
    s = Box(60, 40, 30).cut(bore(30, 8, 2 * (60 - skin))).solids()[0]; spec = dict(units='mm')
    (_, t), = part.hole_callouts(s, 'machined', spec)[0]
    assert 'THRU' not in t and t.startswith('⌀8 ↧')
    assert not spec['_hole_flags'] and not spec['_hole_unread'] and '_hole_thin' not in spec


def test_a_hair_of_metal_between_two_bores_is_a_wall():
    spec = dict(units='mm'); s = Box(60, 40, 30).cut(bore(30, 8, 60), bore(-30, 8, 60 - .0003)).solids()[0]
    got = part.hole_callouts(s, 'machined', spec)[0]
    assert all(t.startswith('⌀8 ↧') for _, t in got) and sum(map(len, got.values())) == 2


@pytest.mark.parametrize('process', ['machined', 'printed', 'FDM', 'sheet metal', 'laser cut', 'welded', 'molded'])
def test_the_hole_words_are_the_same_on_every_kind_of_part(process):
    """rule 21e (the owner, 2027-01-01: "Wording applies to all parts not just bent bracket"): a hole through both walls and one through
    the near wall only are named the same whatever the part is made by."""
    tube = Box(80, 60, 40) - Box(90, 50, 30)
    for tool, words in ((Cylinder(4, 80), 'THRU ALL'), (Pos(0, 0, 15) * Cylinder(4, 30), 'THRU NEAR SIDE ONLY')):
        spec = dict(units='mm')
        got = [t for _, t in part.hole_callouts((tube - tool).solids()[0], process, spec)[0]]
        assert got == ['⌀8 ' + words] and not spec['_hole_flags'] and not spec['_hole_unread']


def test_an_exit_through_two_faces_a_hair_apart():
    for step in (.00015, .3):
        half = Pos(15, 0, -15 - step / 2) * Box(30, 40, step)
        assert holes(Box(60, 40, 30).fuse(half).cut(Cylinder(3, 80))) == [(6, True)]


def test_facing_tapped_holes_keep_their_own_thread_and_depth():
    def tapped(*tools):
        s = Box(60, 40, 30).cut(*tools).solids()[0]
        spec = dict(units='mm', threads={3.3: ('M4X0.7', .7), 5.0: ('M6X1', 1.0)}, thread_depth={3.3: 8, 5.0: 9})
        return sorted((t, len(ii)) for (_, t), ii in part.hole_callouts(s, 'machined', spec)[0].items())
    assert tapped(bore(30, 3.3, 24), bore(-30, 3.3, 30)) == [('M4X0.7 ↧8\n⌀3.3 ↧12', 1), ('M4X0.7 ↧8\n⌀3.3 ↧15', 1)]
    assert tapped(bore(30, 3.3, 24), bore(-30, 5, 24)) == [('M4X0.7 ↧8\n⌀3.3 ↧12', 1), ('M6X1 ↧9\n⌀5 ↧12', 1)]
    assert tapped(bore(0, 3.3, 80)) == [('M4X0.7 THRU', 1)]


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
