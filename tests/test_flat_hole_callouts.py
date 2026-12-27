"""One hole, one callout: the flat pattern says what the formed part's sheets say about a hole (DRAWING-RULES 81)."""
import json
import os
import sys

import pytest
from build123d import Box, Cone, Cylinder, Pos, Rot, export_step

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'examples', 'sheetmetal'))
import part
import sheetmetal as SM
import test_unfold as TU
import unfold as U

TT = 2.0                                      # sheet thickness
FIT = '⌀8.0 +0.10/-0.00 THRU'


def angle(*tools):
    """a base plate 80 long with a flange 40 high bent up at its right end."""
    return TU.strip([80, 90, 40], w=70, t=TT, r=2.0).cut(*tools).solids()[0]


def hole(x, y, d):
    return Pos(x, y, 0) * Cylinder(d / 2, 20)


def in_flange(d, csk=0, inner=True):
    """a hole through the flange (it stands from x = 82 to 84), countersunk on its inner or its outer face."""
    t = Pos(83, 35, 25) * Rot(0, 90, 0) * Cylinder(d / 2, 10)
    if csk:
        h = (csk - d) / 2
        t = t.fuse(Pos(82 + h / 2 if inner else 84 - h / 2, 35, 25) * Rot(0, -90 if inner else 90, 0) * Cone(d / 2, csk / 2, h))
    return t


def draw(tmp_path, solid, sm=None, **kw):
    """(flat pattern callouts {text: how many holes}, checks.json, the flat pattern sheet's words). The model shows one decimal, so
    a size is told from a count."""
    import pymupdf
    export_step(solid, str(tmp_path / 'p.step')); out = str(tmp_path / 'p.pdf')
    spec = dict(file=str(tmp_path / 'p.step'), pn='P-1', title='ANGLE', process='laser, press_brake', process_confirmed=True, model_units='mm',
                units='mm', drawn='DG', shown_decimals=dict(unit='mm', decimals=1, min=1, zeros=False), sheet_metal=dict(material='aluminum', nonstandard=dict(tol_in=.004), cut='laser', mode='draft', **(sm or {})))
    spec.update(kw); part.make_part(spec, out, None, None)
    ck = json.load(open(tmp_path / 'p.checks.json'))
    with pymupdf.open(out) as d:
        words = [t for t in (p.get_text() for p in d) if 'FLAT PATTERN, OTHER FACE' not in t][-1]
        ck['sheet_metal']['other_face_words'] = next((t for t in (p.get_text() for p in d) if 'FLAT PATTERN, OTHER FACE' in t), None)
    return {c['text']: c['qty'] for c in ck['sheet_metal']['hole_callouts']}, ck['sheet_metal'], words


def test_a_holes_own_tolerance_is_on_the_flat_pattern_and_only_on_that_hole(tmp_path):
    """the reported case; the plain hole of the same size in the flange keeps its plain callout."""
    got, ck, words = draw(tmp_path, angle(hole(40, 35, 8), in_flange(8), hole(10, 10, 5), hole(10, 60, 5)), hole_text={('Z', 8.0): FIT})
    assert got == {FIT: 1, '⌀8.0 THRU': 1, '⌀5.0 THRU': 2} and ck['holes_see_sheet'] == []
    assert FIT in words and '2X ⌀5.0 THRU' in words


def test_threads_print_with_the_size_to_cut(tmp_path):
    got, _, _ = draw(tmp_path, angle(hole(40, 35, 3.3)), threads={3.3: ('M4X0.7', .7)})
    assert got == {'⌀3.3 THRU\nM4X0.7 THRU': 1}


CSK = '⌀3.4 THRU\n⌵ ⌀6.0 X 90°'


def test_a_countersink_on_the_face_the_blank_shows_is_sized_there(tmp_path):
    """the flange's inner face continues the base's top face, so it is the face the flat pattern shows."""
    got, ck, words = draw(tmp_path, angle(in_flange(3.4, 6, True)))
    assert got == {CSK: 1} and 'other_face_sheet' not in ck and ck['other_face_words'] is None and '⌀6.0 X 90°' in words


def test_a_countersink_on_the_other_face_is_sized_in_a_view_of_that_face(tmp_path):
    """the owner, 2026-12-26: "You have to have another view to show the other hole and dimension it separately." No FAR SIDE
    note: the flat pattern places the hole, and a second view of the blank, from its other face, sizes it with its countersink."""
    got, ck, words = draw(tmp_path, angle(in_flange(3.4, 6, False), hole(20, 15, 5), hole(20, 55, 5)))
    other = ck['other_face_words']
    assert got == {CSK: 1, '⌀5.0 THRU': 2} and ck['other_face_sheet'] == 3
    assert 'FAR SIDE' not in words + other and '⌀3.4' not in words and '2X ⌀5.0 THRU' in words
    assert '⌀3.4 THRU' in other and '⌀6.0 X 90°' in other and '⌀5.0' not in other           # only what is cut from that face
    assert 'SHEET 2' in other and '3 OF 3' in other.replace('\n', ' ')
    assert 'SIZED ON SHEET 3, FROM THE OTHER FACE' in ' '.join(words.split())


def test_equal_countersinks_on_the_two_faces_are_counted_face_by_face(tmp_path):
    """a count covers only the holes its own view shows (DRAWING-RULES 54): two on this face, one on the other."""
    from build123d import Location
    low, high = Location((0, -20, 0)), Location((0, 20, 0))
    got, ck, words = draw(tmp_path, angle(in_flange(3.4, 6, True), in_flange(3.4, 6, True).moved(low), in_flange(3.4, 6, False).moved(high)))
    assert ck['hole_callouts'] == [dict(text=CSK, qty=2), dict(text=CSK, qty=1)]
    assert '2X ⌀3.4 THRU' in words and '2X' not in ck['other_face_words']


def test_the_rim_of_a_countersink_is_drawn_in_the_view_that_sizes_it(tmp_path, monkeypatch):
    """the unfolded blank is a plain sheet with holes: the rim is drawn where the countersink is sized, and only there."""
    import dwg
    from build123d import Location
    seen = []; real = dwg.Sheet.circle
    monkeypatch.setattr(dwg.Sheet, 'circle', lambda self, c, r, sty='thin', n=72: (seen.append((id(self), round(float(r), 2))), real(self, c, r, sty, n))[1])
    _, ck, _ = draw(tmp_path, angle(in_flange(3.4, 6, False), in_flange(3.4, 6, True).moved(Location((0, -20, 0)))))
    a, b = (float(q) for q in ck['flat_scale'].split(':'))
    rims = [sheet for sheet, r in seen if r == round(3.0 * a / b, 2)]
    assert len(rims) == 2 and len(set(rims)) == 2                                          # one on each sheet


def test_a_supplied_blank_of_the_other_face_swaps_the_sides(tmp_path):
    solid = angle(in_flange(3.4, 6), hole(20, 15, 5)); flat, bends = TU._other_face(U.unfold(solid, .42))
    got, ck, _ = draw(tmp_path, solid, sm=dict(flat=flat, bends=bends))
    assert ck['side'] == 'opposite' and got == {CSK: 1, '⌀5.0 THRU': 1} and ck['other_face_sheet'] == 3
    assert '⌀6.0 X 90°' in ck['other_face_words'] and 'FAR SIDE' not in ck['other_face_words']


def test_a_supplied_blank_never_guesses_which_of_two_equal_holes_is_countersunk_from_the_other_face(tmp_path):
    from build123d import Location
    solid = angle(in_flange(3.4, 6, False), in_flange(3.4, 6, True).moved(Location((0, -20, 0)))); r = U.unfold(solid, .42)
    got, ck, _ = draw(tmp_path, solid, sm=dict(flat=r.flat, bends=r.bends))
    assert got == {'⌀3.4 THRU, SEE SHEET 1': 2} and ck['holes_see_sheet'] == ['3.4'] and 'other_face_sheet' not in ck


def test_a_supplied_blank_never_guesses_between_two_callouts(tmp_path, capsys):
    solid = angle(hole(40, 35, 8), in_flange(8), hole(10, 10, 5)); r = U.unfold(solid, .42)
    got, ck, _ = draw(tmp_path, solid, sm=dict(flat=r.flat, bends=r.bends), hole_text={('Z', 8.0): FIT})
    assert got == {'⌀8.0 THRU, SEE SHEET 1': 2, '⌀5.0 THRU': 1} and ck['holes_see_sheet'] == ['8.0']
    assert 'could not be told apart' in capsys.readouterr().out
    got, ck, _ = draw(tmp_path, angle(hole(40, 35, 8)), sm=dict(flat=U.unfold(angle(hole(40, 35, 8)), .42).flat, bends=r.bends), hole_text={('Z', 8.0): FIT})
    assert got == {FIT: 1} and ck['holes_see_sheet'] == []


def test_a_note_put_on_a_hole_by_hand_counts_too(tmp_path):
    solid = angle(hole(10, 10, 5), hole(10, 60, 5), hole(60, 10, 5)); lone = '⌀5.0 ±0.05 THRU'
    c = lambda x, y: (x - 42, y - 35, TT)                                          # the engine centres the part in X and Y
    note = lambda t: dict(hole_callouts=False, auto_align=False, dims=[('note', 'top', c(10, 10), t, 30, 30)])
    assert draw(tmp_path, solid, **note(lone))[0] == {lone: 1, '⌀5.0 THRU': 2}
    assert draw(tmp_path, solid, **note('3X ' + lone))[0] == {lone: 3}
    assert draw(tmp_path, solid, **note('2X ' + lone))[0] == {'⌀5.0 THRU, SEE SHEET 1': 3}          # which two is not said
    table = [('htable', 'top', c(0, 0), [('A1', c(10, 60)), ('B1', c(10, 10)), ('B2', c(60, 10))],
              dict(at=(270, 180), size_of={'A': lone, 'B': '⌀5.0 THRU'}))]
    assert draw(tmp_path, solid, hole_callouts=False, auto_align=False, dims=table)[0] == {lone: 1, '⌀5.0 THRU': 2}


def test_a_hole_in_a_slanted_flange_takes_its_own_words(tmp_path):
    base = TU.strip([60, 45, 40], w=50, t=TT, r=2.0); import math
    x = 60 + 4 * math.sin(math.pi / 4) + 20 * math.cos(math.pi / 4); z = 4 * (1 - math.cos(math.pi / 4)) + 20 * math.sin(math.pi / 4)
    solid = base.cut(Pos(x, 25, z) * Rot(0, -45, 0) * Cylinder(3, 12), hole(20, 25, 6)).solids()[0]
    got, _, _ = draw(tmp_path, solid, hole_text={('ANGLED', 6.0): '⌀6.0 ±0.05 THRU'})
    assert got == {'⌀6.0 ±0.05 THRU': 1, '⌀6.0 THRU': 1}


def test_a_callout_left_off_the_formed_part_still_sizes_the_blank(tmp_path):
    assert draw(tmp_path, angle(hole(40, 35, 8)), hole_text={('Z', 8.0): 'skip'})[0] == {'⌀8.0 THRU': 1}


def test_a_long_callout_stays_off_holes_bend_lines_and_other_callouts():
    from shapely.geometry import Point, box
    import numpy as np
    pts = [np.array([60., 60.])]; holes = [(pts[0], 4.), (np.array([80., 75.]), 4.)]; other = box(60, 100, 120, 130)
    tip, off = SM._callout_spot(pts, 4., FIT, (12, 12), (20, 20, 140, 100), [((130, 20), (130, 100))], holes, taken=[other])
    t = SM._callout_box(tip, off, FIT, 2.5)
    assert not t.intersects(other) and t.bounds[2] < 130 and all(Point(*c).distance(t) > r for c, r in holes)


# --- holes are sized and placed on the flat pattern only (rule 81) -------------------------------------------------------

def sheets(tmp_path):
    import pymupdf
    with pymupdf.open(tmp_path / 'p.pdf') as d:
        return [' '.join(pg.get_text().split()) for pg in d]


def slanted(d, *more):
    """a base 60 long with a flange 40 high at 45 deg, and a hole in the middle of that flange."""
    import math
    a = math.radians(45); x = 60 + 4 * math.sin(a) + 20 * math.cos(a); z = 4 * (1 - math.cos(a)) + 20 * math.sin(a)
    return TU.strip([60, 45, 40], w=50, t=TT, r=2.0).cut(Pos(x, 25, z) * Rot(0, -45, 0) * Cylinder(d / 2, 12), *more).solids()[0]


def test_the_formed_sheets_carry_no_hole_sizes_or_places(tmp_path):
    draw(tmp_path, angle(hole(31, 27, 8), in_flange(5), hole(10, 12, 3.3)), threads={3.3: ('M4X0.7', .7)}, hole_text={('Z', 8.0): FIT})
    formed, flat = sheets(tmp_path)
    assert '⌀' not in formed and 'M4' not in formed
    for place in ('31.0', '27.0', '12.0'):
        assert place in flat and place not in formed
    assert 'HOLE SIZES AND LOCATIONS, FLAT PATTERN AND BEND TABLE' in formed and 'HOLES ARE SIZED AND PLACED HERE, BEFORE BENDING.' in flat
    ck = json.load(open(tmp_path / 'p.checks.json'))
    assert not ck['drafting_warnings'] and not ck['aux_views']


def test_an_angled_flange_needs_no_auxiliary_view(tmp_path):
    """its holes are cut while the sheet is flat."""
    got, _, _ = draw(tmp_path, slanted(6)); ck = json.load(open(tmp_path / 'p.checks.json'))
    assert got == {'⌀6.0 THRU': 1} and not ck['aux_views'] and 'VIEW A' not in sheets(tmp_path)[0]
    assert not [w for w in ck['drafting_warnings'] if 'hole' in str(w)]


@pytest.mark.parametrize('by', ['size', 'point'])
def test_a_hole_made_after_bending_is_on_the_formed_part_not_in_the_blank(tmp_path, by):
    solid = angle(hole(31, 27, 8), hole(10, 12, 5))
    given = 8.0 if by == 'size' else (31 - 42, 27 - 35, 0)          # the engine centres the part
    got, _, _ = draw(tmp_path, solid, sm=dict(after_bend=[given])); formed, flat = sheets(tmp_path)
    assert got == {'⌀5.0 THRU': 1} and '⌀8.0' not in flat and '31.0' not in flat
    assert '⌀8.0 THRU AFTER BENDING' in formed and '31.0' in formed and '⌀5.0' not in formed
    assert '1 HOLE MADE AFTER BENDING IS NOT IN THIS BLANK; SEE SHEET 1.' in flat


def test_a_hole_made_after_bending_in_an_angled_flange_gets_the_auxiliary_view(tmp_path):
    got, _, _ = draw(tmp_path, slanted(6, hole(20, 25, 5)), sm=dict(after_bend=[6.0])); ck = json.load(open(tmp_path / 'p.checks.json'))
    assert got == {'⌀5.0 THRU': 1} and [a['callouts'] for a in ck['aux_views']] == [['⌀6.0 THRU\nAFTER BENDING']]


def test_after_bend_names_a_real_hole(tmp_path):
    with pytest.raises(SM.GaugeError, match='no hole at 9'):
        draw(tmp_path, angle(hole(40, 35, 8)), sm=dict(after_bend=[9.0]))


def test_holes_a_supplied_blank_cannot_tell_apart_stay_on_the_formed_part(tmp_path):
    solid = angle(hole(31, 27, 8), in_flange(8), hole(10, 12, 5)); r = U.unfold(solid, .42)
    draw(tmp_path, solid, sm=dict(flat=r.flat, bends=r.bends), hole_text={('Z', 8.0): FIT}); formed, flat = sheets(tmp_path)
    assert FIT in formed and '31.0' in formed and '⌀5.0' not in formed and '⌀5.0 THRU' in flat


def test_a_size_typed_on_a_formed_view_moves_to_the_flat_pattern(tmp_path):
    lone = '⌀5.0 ±0.05 THRU'
    draw(tmp_path, angle(hole(10, 12, 5)), hole_callouts=False, auto_align=False, dims=[('note', 'top', (10 - 42, 12 - 35, TT), lone, 30, 30)])
    formed, flat = sheets(tmp_path)
    assert lone in flat and '⌀' not in formed


def test_one_drill_through_two_flanges_is_two_holes_in_the_blank(tmp_path):
    got, ck, _ = draw(tmp_path, TU.strip([40, 90, 50, 90, 40], w=60, t=TT, r=2.0).cut(Pos(20, 25, 0) * Cylinder(3, 200)).solids()[0])
    assert got == {'⌀6.0 THRU': 2} and ck['holes_see_sheet'] == []


def test_callout_text_keeps_off_the_blanks_edge_and_leaders_do_not_cross():
    import numpy as np
    box_, ring = (20, 20, 140, 100), [(20, 20), (140, 20), (140, 100), (20, 100)]; edge = list(zip(ring, ring[1:] + ring[:1]))
    p = np.array([125., 60.]); tip, off = SM._callout_spot([p], 3., '⌀6.0 THRU', (12, 10), box_, [], [(p, 3.)], outline=edge)
    from shapely.geometry import LineString
    t = SM._callout_box(tip, off, '⌀6.0 THRU', 2.5); assert not any(LineString(e).intersects(t) for e in edge)
    first = SM._callout_lead(tip, off, 3.); q = np.array([110., 60.])
    tip2, off2 = SM._callout_spot([q], 3., '⌀5.0 THRU', (40, 45), box_, [], [(p, 3.), (q, 3.)], outline=edge, leads=[list(first.coords)], taken=[t])
    assert not SM._callout_lead(tip2, off2, 3.).intersects(first)


# --- the formed part's sheets give every bent size (rule 80) ------------------------------------------------------------

@pytest.mark.parametrize('segs, want', [
    ([40, 90, 35, -90, 30], {'43.0', '44.0', '76.0'}),                                   # a zee: its web too
    ([25, 90, 30, -90, 50, -90, 30, 90, 25], {'38.0', '27.0', '85.0', '112.0'}),         # a hat: both webs, on their outside
    ([15, 90, 40, 90, 60, 90, 25], {'48.0', '68.0', '19.0', '49.0'}),                    # a channel with two unequal ends
    ([90, 60, 50], {'46.3', '118.5'})])                                                  # an angled flange: no second corner of its end
def test_every_bent_flange_gets_its_reach_and_place(tmp_path, segs, want):
    draw(tmp_path, TU.strip(segs, w=61, t=TT, r=2.0), radii=False)
    import re
    ck = json.load(open(tmp_path / 'p.checks.json')); got = set(re.findall(r'(?<![\d.])\d+\.\d(?!\d)', sheets(tmp_path)[0]))
    assert ck['sizes_missing'] == [] and got - {'0.0', '61.0', '0.8', '1.5', '14.5', '2.0'} == want       # not the width, the tolerance row, a scale, Y14.5, the bend radius


def test_a_missing_bent_height_is_a_warning(tmp_path, monkeypatch):
    """the sample bracket's back tab had none (found by the coordinator)."""
    monkeypatch.setenv('DRAWING_INITIALS', 'DG')
    import make_sample as M
    for dims, n in ((None, 0), ([], 1)):
        sp = M.sm101_spec(str(tmp_path)); sp.update({} if dims is None else dict(dims=dims))
        part.make_part(sp, str(tmp_path / 'p.pdf')); got = json.load(open(tmp_path / 'p.checks.json'))['sizes_missing']
        assert len(got) == n and all('bent flange at Z = 1 ' in q['text'] for q in got)
