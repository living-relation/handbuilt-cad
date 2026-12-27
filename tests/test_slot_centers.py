"""A slot is its end radius and a place for each of its two radius centres, the way the owner circled as correct (DRAWING-RULES 53;
2026-12-26). The callout of its width by the distance between its radius centres, placed by its middle, is a way the engineer
may pick (53a, CC below)."""
import os
import re
import sys

import numpy as np
import pytest
from build123d import Axis, Box, Pos, Rot, SlotOverall, extrude, fillet

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import cutouts as CO  # noqa: E402
import dwg  # noqa: E402
import feat  # noqa: E402
import test_flat_cutouts as F  # noqa: E402
import unfold as U  # noqa: E402
from test_flat_hole_callouts import draw as draw_bent, sheets  # noqa: E402
from test_open_bores_text_balloons import BLOCK, UP, draw  # noqa: E402, F401  (a fixture)


def slot(x, y, length, width, z=0, h=20, a=0):
    return Pos(x, y, z) * Rot(0, 0, a) * extrude(SlotOverall(length, width), h)


CC = dict(slot_style='center_to_center')


def said(words):
    return sorted(w for w in words if w.startswith('SLOT') or re.match(r'\dX SLOT|(\dX )?R\d', w))


def test_a_slots_radius_is_counted_apart_from_equal_corners(draw):  # noqa: F811
    """the owner, 2026-12-27, on a plate with four R5 corners and an R5 slot: "Apart, as pictured" (the card said beside it: "4X R5 at
    the corners, 2X R5 at the slot."). The slot is its own feature: never one 6X, and no INSIDE or OUTSIDE word to tell them apart."""
    _, _, words = draw(fillet(BLOCK.edges().filter_by(Axis.Z), 6) - slot(10, 5, 40, 12))
    assert said(words) == ['2X R6', '4X R6']


@pytest.mark.parametrize('tools, want', [
    ([slot(10, 5, 40, 12)], ['SLOT 12 X 28 CENTER TO CENTER THRU']),
    ([slot(-20, 15, 30, 8), slot(-20, -15, 30, 8)], ['2X SLOT 8 X 22 CENTER TO CENTER THRU']),
    ([slot(10, 5, 40, 12, z=14)], ['SLOT 12 X 28 CENTER TO CENTER ↧6']),
    ([slot(0, 0, 24, 8, a=90), slot(0, 0, 28, 12, z=12, a=90)], ['SLOT 12 X 16 CENTER TO CENTER ↧8', 'SLOT 8 X 16 CENTER TO CENTER THRU']),
    ([slot(0, 0, 24, 8, z=6, a=90), slot(0, 0, 28, 12, z=12, a=90)], ['SLOT 12 X 16 CENTER TO CENTER ↧8', 'SLOT 8 X 16 CENTER TO CENTER ↧14']),      # both depths from the top face
])
def test_a_machined_slot_is_one_callout_with_no_radius_and_no_overall_length(draw, tools, want):  # noqa: F811
    s = BLOCK
    for t in tools: s = s - t
    ck, _, words = draw(s, **CC); assert said(words) == want and ck['sizes_missing'] == [] and ck['drafting_warnings'] == []


@pytest.mark.parametrize('tools, want, x', [
    ([slot(10, 5, 40, 12)], ['2X R6'], ['0', '46', '74']),
    ([slot(-20, 15, 30, 8), slot(-20, -15, 30, 8)], ['4X R4'], ['0', '2X 19', '2X 41']),      # two slots in line: each place counts both (rule 62b)
    ([slot(10, 5, 40, 12, z=14)], ['2X R6 ↧6'], ['0', '46', '74']),      # a blind slot: its depth beside the radius
    ([slot(0, 0, 24, 8, a=90), slot(0, 0, 28, 12, z=12, a=90)], ['2X R4', '2X R6 ↧8'], ['0', '50']),
])
def test_a_machined_slot_is_its_end_radius_and_a_place_for_each_radius_centre(draw, tools, want, x):  # noqa: F811
    """the default: no callout of its width and length, no place for its middle (the owner, 2026-12-26)."""
    s = BLOCK
    for t in tools: s = s - t
    ck, got, words = draw(s); assert said(words) == want and got['top', 'x'] == x and ck['sizes_missing'] == [] and ck['drafting_warnings'] == [] and ck['ready']


def test_a_leaning_slot_is_placed_by_its_two_radius_centres(draw):  # noqa: F811
    ck, got, words = draw(BLOCK - slot(10, 5, 30, 8, a=35)); assert said(words) == ['2X R4'] and 'TO HORIZONTAL' not in ' '.join(words) and ck['ready']
    assert got['top', 'x'] == ['0', '51.0', '69.0'] and got['top', 'y'] == ['0', '28.7', '41.3']


def test_a_leaning_slot_says_how_far(draw):  # noqa: F811
    _, got, words = draw(BLOCK - slot(10, 5, 30, 8, a=35), **CC); assert 'SLOT 8 X 22 CENTER TO CENTER THRU' in ' '.join(words) and '35° TO HORIZONTAL' in ' '.join(words)
    assert got['top', 'x'] == ['0', '60'] and got['top', 'y'] == ['0', '35']


def test_a_slot_in_a_side_is_called_out_in_the_view_that_faces_it(draw):  # noqa: F811
    side = BLOCK - Pos(50, 0, 10) * Rot(0, 90, 0) * Rot(0, 0, 90) * extrude(SlotOverall(24, 6), -8)
    ck, got, words = draw(side); assert said(words) == ['2X R3 ↧8'] and got['right', 'x'][1:3] == ['21', '39'] and ck['sizes_missing'] == []
    ck, got, words = draw(side, **CC); assert said(words) == ['SLOT 6 X 18 CENTER TO CENTER ↧8'] and got['right', 'x'][1] == '30' and ck['sizes_missing'] == []


def test_the_engineers_own_words_take_its_place(draw):  # noqa: F811
    s = BLOCK - slot(10, 5, 40, 12)
    mine = dict(dims=[('note', 'top', (30, 5, 20), 'SLOT 12.0 +0.2/-0.0 X 28 CENTER TO CENTER THRU', 30, 30)])
    _, got, words = draw(s, **mine); assert said(words) == ['SLOT 12.0 +0.2/-0.0 X 28 CENTER TO CENTER THRU'] and got['top', 'x'] == ['0', '46', '74']      # no radius beside them
    _, got, words = draw(s, **mine, **CC); assert said(words) == ['SLOT 12.0 +0.2/-0.0 X 28 CENTER TO CENTER THRU'] and got['top', 'x'] == ['0', '60']


def test_the_radius_way_when_the_engineer_words_the_radius(draw):  # noqa: F811
    """"Or you can call out the radius and the distance between the radius centers"."""
    _, got, words = draw(BLOCK - slot(10, 5, 40, 12), radius_text={6.0: 'R6 FULL'}); assert said(words) == ['2X R6 FULL'] and got['top', 'x'] == ['0', '46', '74']


def test_places_of_both_radius_centres_are_not_said_again(draw):  # noqa: F811
    ords = [('ord', 'top', 'u', 'above', (-50, -30, 20), [((-4, 5, 20), 'SLOT CTR 1'), ((24, 5, 20), 'SLOT CTR 2')], {'origin_name': 'END'}),
            ('ord', 'top', 'v', 'left', (-50, -30, 20), [((-4, 5, 20), 'SLOT CTR')], {'origin_name': 'EDGE'})]
    assert [w for w in said(draw(BLOCK - slot(10, 5, 40, 12), dims=ords)[2]) if 'CTR' not in w] == ['2X R6']
    assert [w for w in said(draw(BLOCK - slot(10, 5, 40, 12), dims=ords, **CC)[2]) if 'CTR' not in w] == ['SLOT 12 WIDE THRU']


def test_an_overall_length_typed_on_a_slot_is_listed(draw):  # noqa: F811
    ck, _, _ = draw(BLOCK - slot(10, 5, 40, 12), dims=[('note', 'top', (30, 5, 20), 'SLOT 12 X 40 THRU', 30, 30)])
    assert [w['problem'] for w in ck['drafting_warnings']] == ['slot_overall'] and not ck['ready']


def test_what_a_slot_is():
    one = lambda s: feat.slots(s.solids()[0])
    q, = one(BLOCK - slot(10, 5, 40, 12, h=5)); assert not q['through'] and not q['open_hi'] and q['depth'] == pytest.approx(5)      # cut from below
    assert one(BLOCK - Pos(0, 30, 0) * extrude(SlotOverall(40, 12, rotation=90), 20)) == []      # open at the edge: a notch
    assert one(BLOCK - Box(20, 8, 20, align=UP)) == []


@pytest.mark.parametrize('gap', [1.5, 3, 8, 40])
def test_a_slots_marks_never_touch(gap):
    dwg.slot_style(CC); sh = dwg.Sheet(); dwg.slot_marks(sh, (50, 50), (50 + gap, 50), 6.0)
    level = sorted((it[1][0][0], it[1][1][0]) for it in sh.items if it[0] == 'pl' and it[1][0][1] == it[1][1][1])
    assert len(level) == 3 and all(b > a for a, b in level) and all(q[0] > p[1] for p, q in zip(level, level[1:]))
    assert [round((a + b) / 2, 6) for a, b in level] == [50, 50 + gap / 2, 50 + gap]


def test_a_bent_part_keeps_its_slots_on_the_flat_pattern(tmp_path):
    """"it should always be on the flat pattern", also when a supplied blank can't be matched to the model."""
    F.SM.set_units('mm'); solid = F.angle(F.cut(20, 18, SlotOverall(20, 6))); r = U.unfold(solid, .42)
    for told in (True, False):
        with pytest.MonkeyPatch.context() as m:
            if not told: m.setattr(CO, 'told', lambda sm, flat: None)
            _, ck, _ = draw_bent(tmp_path, solid, sm=dict(flat=r.flat, bends=r.bends)); *formed, flat = sheets(tmp_path)
        assert '2X R3.0' in ' '.join(flat.split()) and 'SLOT' not in ' '.join(formed) and 'R3.0' not in ' '.join(formed)


def test_the_flat_pattern_marks_the_slots_radius_centres(monkeypatch, tmp_path):
    F.SM.set_units('mm'); got = []; real = dwg.slot_marks
    monkeypatch.setattr(dwg, 'slot_marks', lambda sh, a, b, r: (got.append(np.linalg.norm(np.subtract(b, a))), real(sh, a, b, r)))
    _, ck, _ = draw_bent(tmp_path, F.angle(F.cut(20, 18, SlotOverall(20, 6)))); s = eval(ck['flat_scale'].replace(':', '/')); assert got == [pytest.approx(14 * s, abs=1e-3)]
