"""A slot prints its end radius and a place for each radius centre, the way the owner circled as correct; the engineer may pick
another way for a drawing, and the way never depends on how the part is made (DRAWING-RULES 53, 53a; the owner, 2026-12-26)."""
import os
import sys

import numpy as np
import pytest
from build123d import SlotOverall

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import dwg  # noqa: E402
import test_flat_cutouts as F  # noqa: E402
from test_flat_hole_callouts import draw as draw_bent, sheets  # noqa: E402
from test_open_bores_text_balloons import BLOCK, draw  # noqa: E402, F401  (a fixture)
from test_slot_centers import said, slot  # noqa: E402

PLATE = BLOCK - slot(10, 5, 40, 12)      # one slot 12 wide, 28 between its radius centres, 40 overall, through


@pytest.mark.parametrize('style, want, x', [
    (None, ['2X R6'], ['0', '46', '74']),                           # the default: the end radius and a place for each radius centre
    ('center_to_center', ['12 X 28 CENTER TO CENTER THRU'], ['0', '60']),
    ('Centre to Centre', ['12 X 28 CENTER TO CENTER THRU'], ['0', '60']),
    ('overall', ['12 X 40 OVERALL THRU'], ['0', '60']),
    ('radius', ['2X R6'], ['0', '46', '74']),
    ('separate', [], ['0', '60']),                                  # two dimensions on the slot; these three place it by its middle
])
def test_a_machined_slot_in_each_style(draw, style, want, x):  # noqa: F811
    ck, got, words = draw(PLATE, **({'slot_style': style} if style else {}))
    assert said(words) == want and got['top', 'x'] == x and ck['drafting_warnings'] == [] and ck['ready']
    assert ('12 THRU' in words and '28' in words) == (style == 'separate')


def test_two_dimensions_give_a_blind_slots_depth(draw):  # noqa: F811
    ck, _, words = draw(BLOCK - slot(10, 5, 40, 12, z=14), slot_style='separate')
    assert '12 ↧6' in words and '28' in words and said(words) == [] and ck['sizes_missing'] == [] and ck['ready']


def test_a_blind_slots_depth_stands_beside_its_radius(draw):  # noqa: F811
    ck, got, words = draw(BLOCK - slot(10, 5, 40, 12, z=14) - slot(10, -15, 40, 12, z=14))
    assert said(words) == ['4X R6 ↧6'] and got['top', 'x'] == ['0', '2X 46', '2X 74'] and ck['sizes_missing'] == [] and ck['ready']      # two slots in line: each place counts both (62b)


def test_a_leaning_slot_keeps_its_callout_in_the_separate_style(draw):  # noqa: F811
    _, _, words = draw(BLOCK - slot(10, 5, 30, 8, a=35), slot_style='separate')
    assert '8 X 22 CENTER TO CENTER THRU' in ' '.join(words) and '35° TO HORIZONTAL' in ' '.join(words)


@pytest.mark.parametrize('style, how, marks', [(None, None, 2), (None, 'all', 2), ('radius', 'center', 2),      # the default places the two radius centres: those are marked, nothing else
                                               ('center_to_center', None, 3), ('overall', 'all', 3), ('center_to_center', 'ends', 2), ('center_to_center', 'center', 1), ('separate', 'centre', 1)])
def test_which_centres_are_marked(draw, monkeypatch, style, how, marks):  # noqa: F811
    got = []; real = dwg.slot_marks
    drawn = []; mark = dwg.centermark; monkeypatch.setattr(dwg, 'centermark', lambda sh, c, *a, **k: (drawn.append(tuple(np.round(c, 3))), mark(sh, c, *a, **k))[1])
    import part; monkeypatch.setattr(part, 'centermark', dwg.centermark)
    monkeypatch.setattr(dwg, 'slot_marks', lambda *a: (got.append(real(*a)), got[-1])[1])
    import part; monkeypatch.setattr(part, 'slot_marks', dwg.slot_marks)
    ck, _, _ = draw(PLATE, **({'slot_marks': how} if how else {}), **({'slot_style': style} if style else {})); assert [len(g) for g in got] == [marks] and ck['ready']
    assert len(set(drawn)) == marks      # and nothing else marks the centres left out


def test_the_radius_way_marks_the_two_centres_it_places():
    dwg.slot_style({'slot_style': 'radius', 'slot_marks': 'center'}); pts = dwg.slot_marks(dwg.Sheet(), (50, 50), (78, 50), 6.0)
    assert [tuple(p) for p in pts] == [(50, 50), (78, 50)]


@pytest.mark.parametrize('spec', [{'slot_style': 'tangent'}, {'slot_marks': 'none'}, {'slot_style': 'machined'}])
def test_a_style_that_does_not_exist_stops_the_drawing(draw, spec):  # noqa: F811
    with pytest.raises(dwg.BadSlotStyle, match='53a'): draw(PLATE, **spec)


@pytest.mark.parametrize('process', ['milled', 'laser cut', 'waterjet'])
def test_the_style_never_depends_on_how_the_part_is_made(draw, process):  # noqa: F811
    """"The way that slots are dimensions doesn't change based on the way the part is made" (the owner, 2026-12-26)."""
    _, _, words = draw(PLATE, process=process); assert said(words) == ['2X R6']
    _, _, words = draw(PLATE, process=process, slot_style='center_to_center'); assert said(words) == ['12 X 28 CENTER TO CENTER THRU']


def test_a_typed_overall_length_that_says_so_is_not_listed(draw):  # noqa: F811
    ck, _, _ = draw(PLATE, dims=[('note', 'top', (30, 5, 20), 'SLOT 12 X 40 OVERALL THRU', 30, 30)])
    assert [w['problem'] for w in ck['drafting_warnings']] == [] and ck['ready']


@pytest.mark.parametrize('style, has, hasnt', [
    ('overall', ['6.0 × 20.0 OVERALL THRU'], ['CENTER TO CENTER']),
    (None, ['2× R3.0'], ['6.0 × 14', 'CENTER TO CENTER', 'LOCATED BY THEIR CENTERS']),      # the default, as on a machined part
    ('radius', ['2× R3.0'], ['6.0 × 14', 'CENTER TO CENTER']),
    ('center_to_center', ['6.0 × 14.0', 'CENTER TO CENTER', 'LOCATED BY THEIR CENTERS'], ['R3.0']),
    ('separate', ['6.0 THRU', '14.0'], ['6.0 × 14', 'CENTER TO CENTER']),
])
def test_a_flat_pattern_slot_in_each_style(tmp_path, style, has, hasnt):
    F.SM.set_units('mm'); _, ck, _ = draw_bent(tmp_path, F.angle(F.cut(20, 18, SlotOverall(20, 6))), **({'slot_style': style} if style else {})); *formed, flat = sheets(tmp_path)
    assert all(w in flat for w in has) and not any(w in flat for w in hasnt) and not ck.get('cutouts_not_sized')
    assert not any(w in ' '.join(formed) for w in has)      # sized on the flat pattern only (81a)


@pytest.mark.parametrize('lean', [0, 35, 90, 140])
def test_a_dimension_at_any_lean_measures_between_its_two_points(lean):
    sh = dwg.Sheet(); d = np.array([np.cos(np.radians(lean)), np.sin(np.radians(lean))]); a = np.array([100., 100.]); b = a + 30 * d
    (x0, y0, x1, y1), line = dwg.dim_aligned(sh, a, b, np.array([-d[1], d[0]]) * 9, '30')
    off = np.array([(x0 + x1) / 2, (y0 + y1) / 2]) - (a + b) / 2 - np.array([-d[1], d[0]]) * 9; up = np.array([-d[1], d[0]])
    assert abs(off @ d) < 1e-6 and 1.5 < abs(off @ up) < 4 and (off[1] > 0 or off[0] < 0)      # over the middle of the line, on its reading side
    assert dwg.dim_aligned(dwg.Sheet(), a, b, (0, 9), '30', draw=False)[1] != () and len(sh.items) > 4
