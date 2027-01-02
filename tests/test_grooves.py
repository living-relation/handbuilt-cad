"""Every groove gets a section view (DRAWING-RULES 54d)."""
import os
import sys

import pytest
from build123d import Axis, Box, Cone, Cylinder, Plane, Polygon, Pos, Rot, SlotOverall, Torus, extrude, fillet
from test_sizes_given import BLOCK, draw, groove, missing, words  # noqa: F401

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import grooves  # noqa: E402

SHAFT = Cylinder(15, 60)
FLAT = BLOCK - Pos(0, 7, 20) * Box(120, 6, 8)
VEE = BLOCK - Pos(0, 0, 20) * Rot(45, 0, 0) * Box(120, 10, 10)


@pytest.mark.parametrize('solid, kind, width, depth', [
    (FLAT, 'flat', 6, 4), (BLOCK - Pos(-20, 7, 20) * Box(80, 6, 8), 'flat', 6, 4), (BLOCK - Pos(0, 7, 20) * Box(60, 6, 8), 'flat', 6, 4),      # open at both ends, at one, at none
    (fillet(FLAT.edges().filter_by(Axis.X).group_by(Axis.Z)[1], 1), 'flat', 6, 4), (VEE, 'V', 14.14, 7.07), (BLOCK - groove(50), 'round', 2.6, 1.3),
    (BLOCK - Pos(0, 0, 20) * extrude(Plane.YZ * Polygon((-4, -5), (4, -5), (2.5, 0), (-2.5, 0), align=None), 60, both=True), 'flat', 8, 5),      # a dovetail is one groove
    (SHAFT - (Pos(0, 0, 10) * Cylinder(20, 3) - Pos(0, 0, 10) * Cylinder(13, 3)), 'ring', 3, 2), (SHAFT - Cylinder(8, 60) - Pos(0, 0, 5) * Cylinder(9.5, 2.5), 'ring', 2.5, 1.5),
    (SHAFT - (Pos(0, 0, 30) * Cylinder(11, 4) - Pos(0, 0, 30) * Cylinder(8, 4)), 'ring', 3, 2), (SHAFT - Pos(0, 0, 10) * Torus(15, 2), 'ring', 4, 2)])
def test_what_is_a_groove(solid, kind, width, depth):
    (g,) = grooves.find(solid.solids()[0]); assert (g['kind'], round(g['width'], 2), round(g['depth'], 2)) == (kind, width, depth)


@pytest.mark.parametrize('solid', [
    BLOCK, BLOCK - Pos(0, 7, 20) * Box(60, 16, 8), BLOCK - Pos(0, 30, 20) * Box(120, 20, 8), BLOCK - Pos(0, 0, 20) * Cylinder(5, 10), BLOCK - Pos(0, 0, 20) * extrude(SlotOverall(50, 6), 5, both=True),
    Box(40, 40, 40) - Pos(0, 0, 5) * Box(50, 30, 40), BLOCK - Pos(0, 30, 10) * Box(8, 16, 30), BLOCK - Cylinder(3, 99) - Pos(0, 0, 18) * Cylinder(6, 9), Box(60, 40, 5) + Pos(0, -17.5, 10) * Box(60, 5, 25)])
def test_what_is_not(solid):      # a pocket, a step, a hole, a slot with round ends, a bracket, a notch in an edge, a counterbore, an angle
    assert grooves.find(solid.solids()[0]) == []


def test_a_flat_groove_gets_its_path_in_the_view_that_looks_into_it_and_its_depth_in_the_section(words):
    ck, (one, two) = words(FLAT)
    assert {'34', '40'} <= set(one) and {'SECTION A-A', '16'} <= set(two) and not {'34', '40'} & set(two) and '16' not in one and missing(ck) == [] and ck['ready']


@pytest.mark.parametrize('solid, path, sheet', [
    (BLOCK - Pos(-20, 7, 20) * Box(80, 6, 8), {'34', '40', '70'}, 0), (BLOCK - Pos(0, 7, 20) * Box(60, 6, 8), {'34', '40', '20', '80'}, 0),      # it stops inside the part: at one end, at both
    (BLOCK - Pos(-20, 0, 20) * Rot(45, 0, 0) * Box(80, 10, 10), {'22.9', '30', '37.1', '70'}, 0), (BLOCK - groove(50), {'30', '93.5'}, 0),      # a V; a round one
    (BLOCK - Pos(0, 7, 0) * Box(60, 6, 8), {'34', '40', '20', '80'}, 1),      # in the back of the part: a view from there
    (SHAFT - Pos(0, 0, 30) * Torus(10, 2), {'⌀20'}, 0)])      # round in a face: the circle it runs on
def test_the_full_path_is_in_the_view_that_looks_into_the_groove(words, solid, path, sheet):
    ck, pages = words(solid); assert path <= set(pages[sheet]) and not any((path - {'20'}) & set(p) for i, p in enumerate(pages) if i != sheet) and missing(ck) == []


def test_one_section_cuts_all_it_can_and_a_size_is_given_once(words):
    ck, pages = words(FLAT - Pos(0, -12, 20) * Box(120, 4, 8), dims=[('ord', 'right', 'u', 'below', (50, -30, 0), [((50, 4, 20), ''), ((50, 10, 20), '')])])
    assert len(pages) == 2 and {'16', '20'} <= set(pages[0]) and pages[0].count('34') == 1 and '34' not in pages[1] and missing(ck) == []
    assert len(words(FLAT, section=dict(slot='right', origin=(0, 0, 10), label='A-A'))[1]) == 1      # the engineer's own section cuts it


def test_a_v_groove_called_out_in_the_end_view_gets_its_place_only(words):
    _, (one, two) = words(BLOCK - Pos(0, 0, 20) * Rot(45, 0, 0) * Box(120, 6, 6))
    assert '2X 4.2 X 45°' in one and '30' in one and '15.8' not in two
    _, (one, two) = words(VEE); assert {'22.9', '30', '37.1'} <= set(one) and '12.9' in two      # too wide for a chamfer's callout: all of it


def test_a_round_ring_gets_its_radius_and_a_v_ring_its_depth(words):
    _, (one, two) = words(SHAFT - Pos(0, 0, 10) * Torus(15, 2)); assert 'R2' in two and '40' in one and not {'R2'} & set(one) and '40' not in two
    vee = Pos(0, 0, 10) * Cylinder(20, 6) - Pos(0, 0, 8.5) * Cone(15, 12, 3) - Pos(0, 0, 11.5) * Cone(12, 15, 3)
    _, (one, two) = words(SHAFT - vee); assert {'37', '40', '43'} <= set(one) and '3' in two


def test_a_neck_gets_one_section_not_two(words):
    _, pages = words(SHAFT - (Pos(0, 0, 10) * Cylinder(20, 3) - Pos(0, 0, 10) * Cylinder(13, 3))); assert len(pages) == 2 and 'SECTION A-A' in pages[1]
