"""Slots and cut-outs in bent sheet metal are sized and placed on the flat pattern, like round holes (DRAWING-RULES 81a)."""
import json
import math
import re

import numpy as np
import pytest
from build123d import (Axis, Box, CenterArc, Circle, Cylinder, Ellipse, Face, Polyline, Pos, Rectangle, RectangleRounded, Rot, SlotArc, SlotOverall,
                       extrude, fillet, make_face)

import test_flat_hole_callouts as H
import cutouts as CO
import dwg
import part
import sheetmetal as SM
import unfold as U
from test_flat_hole_callouts import TT, angle, hole, sheets


def cut(x, y, sketch, a=0):
    return Pos(x, y, 0) * Rot(0, 0, a) * extrude(sketch, 20, both=True)


def in_flange(sketch, y=35, z=25, a=0):
    """through the flange that stands from x = 82 to 84; the sketch's X runs down the flange."""
    return Pos(83, y, z) * Rot(0, 90, 0) * Rot(0, 0, a) * extrude(sketch, 5, both=True)


def draw(tmp_path, *tools, **kw):
    """({callout text: how many}, the flat pattern's checks, the formed sheet's words, the flat pattern sheet's words)"""
    _, ck, _ = H.draw(tmp_path, angle(*tools), **kw)
    *formed, flat = sheets(tmp_path)
    return {c['text']: c['qty'] for c in ck['cutout_callouts']}, ck, ' '.join(formed), flat


def one(sketch, a=0, at=(0, 0)):
    """the Cut of one opening in a plate."""
    f = max((Pos(0, 0, -1) * extrude(Rectangle(200, 200), 1) - cut(*at, sketch, a)).faces().filter_by(Axis.Z), key=lambda q: q.center().Z)
    got = CO.of(f); assert len(got) == 1
    return got[0]


@pytest.fixture(autouse=True)
def _mm():
    SM.set_units('mm')


# --- what an opening is -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('sketch, a, text', [
    (SlotOverall(20, 6), 0, 'SLOT 6 X 14 CENTER TO CENTER THRU'),
    (SlotOverall(20, 6), 90, 'SLOT 6 X 14 CENTER TO CENTER THRU'),
    (SlotOverall(20, 6), 30, 'SLOT 6 X 14 CENTER TO CENTER THRU\n30° TO HORIZONTAL'),
    (SlotOverall(20, 6), 150, 'SLOT 6 X 14 CENTER TO CENTER THRU\n30° TO HORIZONTAL'),
    (SlotOverall(20.25, 6.15), 0, 'SLOT 6.15 X 14.1 CENTER TO CENTER THRU'),      # the model's own size (rule 50a)
])
def test_a_slot_is_one_callout_and_its_centre(sketch, a, text):
    """the way the engineer picks with spec slot_style 'center_to_center' (rule 53a)."""
    dwg.slot_style({'slot_style': 'center_to_center'}); c = one(sketch, a, (31, 17))
    assert c.text == text and [tuple(np.round(p, 6)) for p in c.at] == [(31, 17)] and not c.radii and not c.odd


@pytest.mark.parametrize('a, ends', [(0, [(24, 17), (38, 17)]), (90, [(31, 10), (31, 24)])])
def test_a_slot_is_its_end_radius_and_its_two_radius_centres(a, ends):
    """the default (rule 53): the way the owner circled as the correct one for locating a slot, 2026-12-26."""
    c = one(SlotOverall(20, 6), a, (31, 17))
    assert c.kind == 'slot' and c.text == '' and c.mark is None and sorted(tuple(np.round(p, 6)) for p in c.at) == ends and [round(r, 6) for r, _ in c.radii] == [3, 3]


def places(c):
    return [{round(float(p[i]), 2) for p in c.at if p[i] == p[i]} for i in (0, 1)]


def test_a_rectangle_is_its_four_sides_and_one_radius():
    """the owner, 2026-12-24: "it should show dimension lines for all four sides and one radius dimension for the corners"."""
    c = one(RectangleRounded(12, 30, 2), at=(31, 17)); assert places(c) == [{25, 37}, {2, 32}] and [round(r, 3) for r, _ in c.radii] == [2] * 4
    assert not c.text and c.mark is None and not c.meet
    assert {(p, q) for p, q, _ in (tuple(np.round(a, 6)) for a in c.anchors(0))} == {(25, 4), (25, 30), (37, 4), (37, 30)}      # its lines run to the sides, not to the sharp corners
    sharp = one(Rectangle(12, 30)); assert places(sharp) == [{-6, 6}, {-15, 15}] and not sharp.radii and not sharp.text
    turned = one(RectangleRounded(12, 30, 2), 20); assert [len(k) for k in places(turned)] == [4, 4] and turned.sharp and len(turned.meet) == 8 and len(turned.radii) == 4


def test_an_odd_shape_is_its_corners_arcs_and_radii():
    ell = Polyline((-8, -6), (8, -6), (8, 0), (0, 0), (0, 8), (-8, 8), close=True)
    c = one(make_face(ell)); assert c.kind == 'shape' and places(c) == [{-8, 0, 8}, {-6, 0, 8}] and not c.radii and not c.text
    f = fillet(make_face(ell).vertices(), 1.5); c = one(f)                                       # rounded corners: placed as if sharp
    assert places(c) == [{-8, 0, 8}, {-6, 0, 8}] and [round(r, 3) for r, _ in c.radii] == [1.5] * 6 and not c.sharp


def test_a_corner_on_an_arc_is_not_given_twice():
    keyhole = one(Circle(5) + Pos(0, -8) * Rectangle(4, 12)); assert places(keyhole) == [{-2, 0, 2}, {-14, 0}] and [round(r, 3) for r, _ in keyhole.radii] == [5]
    dee = one(Circle(7) & Pos(0, -3) * Rectangle(20, 15)); assert places(dee) == [{0}, {0, 4.5}] and [round(r, 3) for r, _ in dee.radii] == [7]


def test_a_curved_slot_has_its_centres_and_three_radii():
    c = one(SlotArc(CenterArc((0, 0), 14, 20, 110), 4)); e = [14 * np.array([math.cos(math.radians(a)), math.sin(math.radians(a))]) for a in (20, 130)]
    assert places(c) == [{0, *(round(p[0], 2) for p in e)}, {0, *(round(p[1], 2) for p in e)}] and sorted(round(r, 3) for r, _ in c.radii) == [2, 2, 12, 16]


def test_unequal_corners_are_not_one_callout():
    r = Rectangle(12, 30); c = one(fillet(r.vertices()[:2], 2)); assert c.kind == 'shape' and len(c.radii) == 2 and places(c) == [{-6, 6}, {-15, 15}]


# --- on the drawing -----------------------------------------------------------------------------------------------------

def test_slots_and_cutouts_are_sized_and_placed_on_the_flat_pattern_only(tmp_path):
    got, ck, formed, flat = draw(tmp_path, cut(21, 18, SlotOverall(20, 6)), cut(21, 53, SlotOverall(20, 6)), cut(57, 36, RectangleRounded(12, 30, 2.5)), hole(8, 8, 5), slot_style='center_to_center')
    assert got == {'SLOT 6.0 X 14.0 CENTER TO CENTER THRU': 2, 'R2.5': 4} and ck['cutouts_not_sized'] == []
    assert '2X SLOT 6.0 X 14.0 CENTER TO CENTER THRU' in flat
    for place in ('21.0', '18.0', '53.0', '51.0', '63.0'):
        assert place in flat and place not in formed
    assert 'SLOT' not in formed and 'R3.0' not in formed and 'R2.5' not in formed
    assert 'HOLE AND CUTOUT SIZES AND LOCATIONS, FLAT PATTERN AND BEND TABLE' in formed
    assert 'HOLES AND CUTOUTS ARE SIZED AND PLACED HERE, BEFORE BENDING.' in flat and ' SLOTS ARE LOCATED BY THEIR CENTERS.' in flat and '4X R2.5' in flat and 'WIDE' not in flat and '36.0' not in flat
    assert not json.load(open(tmp_path / 'p.checks.json'))['drafting_warnings']


def test_a_slot_reads_on_the_flat_pattern_as_on_a_machined_part(tmp_path):
    """its end radius and a place for each radius centre, no callout and no place for its middle (rules 53, 81a; the owner, 2026-12-26)."""
    got, ck, formed, flat = draw(tmp_path, cut(21, 18, SlotOverall(20, 6)), cut(21, 53, SlotOverall(20, 6)), cut(57, 36, RectangleRounded(12, 30, 2.5)), hole(8, 8, 5))
    assert got == {'R3.0': 4, 'R2.5': 4} and ck['cutouts_not_sized'] == [] and '4X R3.0' in flat and '4X R2.5' in flat
    for place in ('14.0', '28.0', '18.0', '53.0', '51.0', '63.0'):      # each slot's two radius centres, and the window's sides
        assert place in flat
    assert '21.0' in flat.replace('121.0', '') and all(w not in flat for w in ('SLOT 6', 'CENTER TO CENTER', 'LOCATED BY THEIR CENTERS', 'R3.0 THRU'))      # 21: the window's low side, not a slot's middle
    assert 'SLOT' not in formed and 'R3.0' not in formed and not json.load(open(tmp_path / 'p.checks.json'))['drafting_warnings']


def test_a_part_with_no_cutouts_reads_as_before(tmp_path):
    got, _, formed, flat = draw(tmp_path, hole(8, 8, 5))
    assert got == {} and 'CUTOUT' not in formed + flat and 'SLOT' not in flat


def test_only_slots_no_holes(tmp_path):
    _, _, formed, flat = draw(tmp_path, cut(40, 35, SlotOverall(20, 6)))
    assert '3. CUTOUT SIZES AND LOCATIONS, FLAT' in formed and ' CUTOUTS ARE SIZED AND PLACED HERE' in flat and 'HOLE' not in formed


def test_a_slot_in_the_flange_and_a_window_across_the_bend(tmp_path):
    solid_tools = (in_flange(SlotOverall(14, 5)), Pos(82, 60, 4) * Box(20, 8, 12))
    got, _, formed, flat = draw(tmp_path, *solid_tools, slot_style='center_to_center'); assert got['SLOT 5.0 X 9.0 CENTER TO CENTER THRU'] == 1 and len(got) == 1
    assert '56.0' in flat and '64.0' in flat and 'R2.5' not in formed


def test_an_opening_whose_side_is_no_arc_is_a_warning(tmp_path, capsys):
    got, ck, _, flat = draw(tmp_path, cut(40, 35, Ellipse(8, 4)))
    assert got == {'CUTOUT THRU, CURVED SIDE PER 3D MODEL': 1} and ck['cutouts_not_sized'] == ['at X 40.0, Y 35.0']
    assert 'is no arc' in capsys.readouterr().out and all(q in flat for q in ('32.0', '48.0', '31.0', '39.0'))         # how far it reaches


def test_equal_radii_of_odd_shapes_are_counted_together(tmp_path):
    f = fillet(make_face(Polyline((-8, -6), (8, -6), (8, 0), (0, 0), (0, 8), (-8, 8), close=True)).vertices(), 1.5)
    got, _, formed, flat = draw(tmp_path, cut(30, 25, f)); assert got == {'R1.5': 6} and '6X R1.5' in flat and 'R1.5' not in formed


def test_a_wide_blank_keeps_its_ordinates_inside_the_frame(tmp_path):
    """a blank about 200 long and 100 or more high stopped the drawing: its left ordinates ran over the border."""
    solid = H.TU.strip([150, 90, 45], w=100, t=TT, r=2.0).cut(cut(30, 50, SlotOverall(24, 7))).solids()[0]
    _, ck, _ = H.draw(tmp_path, solid, slot_style='center_to_center'); assert ck['cutout_callouts'] == [{'text': 'SLOT 7.0 X 17.0 CENTER TO CENTER THRU', 'qty': 1}]
    _, ck, _ = H.draw(tmp_path, solid); assert ck['cutout_callouts'] == [{'text': 'R3.5', 'qty': 2}]


# --- what the engineer typed --------------------------------------------------------------------------------------------

def test_words_typed_on_a_slot_move_to_the_flat_pattern(tmp_path):
    tools = cut(20, 18, SlotOverall(20, 6)), cut(20, 53, SlotOverall(20, 6)); mine = 'SLOT 6.0 +0.2/-0.0 X 20.0 THRU'
    note = lambda t: dict(auto_align=False, dims=[('note', 'top', (20 - 42, 18 - 35, TT), t, 30, 30)])                # the engine centres the part
    got, _, formed, flat = draw(tmp_path, *tools, **note(mine)); assert got == {mine: 1, 'R3.0': 2} and mine not in formed      # the other slot keeps its end radius
    got, _, formed, flat = draw(tmp_path, *tools, slot_style='center_to_center', **note(mine)); assert got == {mine: 1, 'SLOT 6.0 X 14.0 CENTER TO CENTER THRU': 1} and mine not in formed
    got, _, formed, _ = draw(tmp_path, *tools, **note('2X ' + mine)); assert got == {mine: 2} and 'SLOT' not in formed      # the engineer's words size both: no radius beside them


def test_a_count_that_fits_no_group_stays_where_it_was_typed(tmp_path, capsys):
    tools = [cut(x, 35, SlotOverall(20, 6), 90) for x in (15, 35, 55)]; t = '2X SLOT 6.0 X 20.0 THRU'
    got, _, formed, _ = draw(tmp_path, *tools, auto_align=False, dims=[('note', 'top', (15 - 42, 0, TT), t, 30, 30)], slot_style='center_to_center')
    assert got == {'SLOT 6.0 X 14.0 CENTER TO CENTER THRU': 3} and t in formed and 'does not say which' in capsys.readouterr().out


def test_another_note_on_a_slot_stays_on_the_formed_view(tmp_path):
    _, _, formed, _ = draw(tmp_path, cut(20, 35, SlotOverall(20, 6)), auto_align=False, dims=[('note', 'top', (20 - 42, 0, TT), 'KEEP CLEAR OF PAINT', 30, 30)])
    assert 'KEEP CLEAR OF PAINT' in formed


def test_a_supplied_blank_is_sized_too(tmp_path):
    solid = angle(cut(20, 18, SlotOverall(20, 6)), cut(57, 36, RectangleRounded(12, 30, 2.5))); r = U.unfold(solid, .42)
    _, ck, _ = H.draw(tmp_path, solid, sm=dict(flat=r.flat, bends=r.bends)); assert {c['text'] for c in ck['cutout_callouts']} == {'R3.0', 'R2.5'}
    _, ck, _ = H.draw(tmp_path, solid, sm=dict(flat=r.flat, bends=r.bends), slot_style='center_to_center')
    assert {c['text'] for c in ck['cutout_callouts']} == {'SLOT 6.0 X 14.0 CENTER TO CENTER THRU', 'R2.5'} and 'R2.5' not in sheets(tmp_path)[0]


# --- where the words go -------------------------------------------------------------------------------------------------

def test_a_leader_keeps_off_the_openings():
    from shapely.geometry import box
    q = box(50, 40, 90, 60); tips = [np.array(p, float) for p in ((80, 60), (60, 60), (80, 40), (60, 40))]; t = 'SLOT 6.0 X 14.0 CENTER TO CENTER THRU'
    tip, off = SM._callout_spot(tips, 0, t, (14, 12), (20, 20, 200, 160), [], [], openings=[q])
    lead = SM._callout_lead(tip, off, 0); assert not q.buffer(-.1).intersects(lead) and not SM._callout_box(tip, off, t, 2.5).intersects(q)
    wall = [box(20, 63, 200, 160), box(20, 20, 200, 37), box(95, 20, 200, 160), box(20, 20, 45, 160)]
    assert SM._callout_spot(tips, 0, t, (14, 12), (20, 20, 200, 160), [], [], openings=[q, *wall], clear_only=True) is None
