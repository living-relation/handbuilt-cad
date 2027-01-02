"""Blind holes and pockets of a bent part on its flat pattern (DRAWING-RULES 81b): the blank carries each in the face it is cut
from; one in the face the flat pattern shows is sized there with its depth; one in the other face is sized in a view of that
face, beside the flat pattern or on a sheet with room, or where the engineer puts it (the owner, 2026-12-29)."""
import json
import os
import sys

import pytest
from build123d import Box, Cone, Cylinder, Pos, Rot, fillet, Axis

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'examples', 'sheetmetal'))
import gate
import sheetmetal as SM
import test_flat_hole_callouts as T
import unfold as U

H = [T.hole(x, y, 5) for x in (20, 60) for y in (15, 55)]
CUT = dict(outer=Pos(83.5, 35, 25) * Rot(0, 90, 0) * Cylinder(4, 1.0),      # the flange stands from x = 82 to 84: in its outer face, which the flat pattern does not show
           inner=Pos(82.5, 35, 25) * Rot(0, 90, 0) * Cylinder(4, 1.0),
           under=Pos(40, 35, .5) * Cylinder(4, 1.0), above=Pos(40, 35, 1.5) * Cylinder(4, 1.0), rect=Pos(40, 35, 1.6) * Box(20, 10, .8))
POCKET = '⌀8.0 ↧1.0'


def texts(tmp_path):
    """the words of every sheet, each as one line."""
    import pymupdf
    with pymupdf.open(str(tmp_path / 'p.pdf')) as d:
        return [' '.join(p.get_text().split()) for p in d]


@pytest.mark.parametrize('name, near, depth', [('outer', False, 1.0), ('inner', True, 1.0), ('under', False, 1.0), ('above', True, 1.0), ('rect', True, .8)])
def test_the_blank_carries_a_pocket_in_the_face_it_is_cut_from(name, near, depth):
    r = U.unfold(T.angle(CUT[name], *H), .42); pk = SM.pockets(r.flat); plain = U.unfold(T.angle(*H), .42).flat
    assert r.warnings == [] and [(q['near'], round(q['depth'], 3), q['round']) for q in pk] == [(near, depth, name != 'rect')]
    assert r.flat.volume == pytest.approx(plain.volume - CUT[name].volume, abs=.05)


def test_a_hole_that_goes_through_is_no_pocket_stepped_or_not():
    assert SM.pockets(U.unfold(T.angle(T.in_flange(3.4, 6, False), *H), .42).flat) == []


def test_a_pocket_with_no_flat_floor_has_no_depth_and_holds_the_drawing():
    blank = (Pos(0, 0, 1) * Box(60, 40, 2)).cut(Pos(0, 0, 1.5) * Cone(0, 4, 1)).solids()[0]
    assert [(q['near'], q['depth']) for q in SM.pockets(blank)] == [(True, None)]
    assert gate.SHEET_METAL['pockets_not_sized'][0] == '81b' and {'other_face', 'pockets'} <= set(gate.NOT_GATED)
    assert [i['key'] for i in gate.found(dict(sheet_metal=dict(pockets_not_sized=['at X 30.0, Y 20.0'])))] == ['pockets_not_sized']


def test_a_blind_hole_in_the_shown_face_is_sized_on_the_flat_pattern_with_its_depth_and_nowhere_else(tmp_path):
    got, ck, _ = T.draw(tmp_path, T.angle(CUT['inner'], *H)); formed, flat = texts(tmp_path)
    assert got == {'⌀5.0 THRU': 4, POCKET: 1} and ck['pockets'] == {'near': 1, 'far': 0} and ck['other_face'] is None and ck['pockets_not_sized'] == []
    assert POCKET in flat and 'OTHER FACE' not in flat and '↧' not in formed and '⌀8.0 THRU' not in flat


def test_one_in_the_other_face_gets_a_view_of_that_face_on_a_sheet_of_its_own_when_the_flat_pattern_sheet_has_no_room(tmp_path):
    got, ck, _ = T.draw(tmp_path, T.angle(CUT['outer'], *H), dict(flat_scale=1.5)); formed, flat, other = texts(tmp_path); of = ck['other_face']
    assert got == {'⌀5.0 THRU': 4} and of['sheet'] == 3 and of['own'] and of['callouts'] == [dict(text=POCKET, qty=1)] and of['not_sized'] == []
    assert '↧' not in formed and '↧' not in flat and '1 FEATURE CUT FROM THE OTHER FACE IS SIZED ON SHEET 3.' in flat
    assert all(w in other for w in ('FLAT PATTERN, OTHER FACE', '(BLANK TURNED OVER, LEFT TO RIGHT)', POCKET, '105.5', '35.0', 'ALL OTHER SIZES: SHEET 2.', '3 OF 3'))
    assert '1 OF 3' in formed and '2 OF 3' in flat and 'THRU' not in other      # it sizes only what is cut from that face


def test_it_stands_in_line_beside_the_flat_pattern_when_both_fit_and_the_bend_table_makes_room(tmp_path):
    import pymupdf
    got, ck, _ = T.draw(tmp_path, T.angle(CUT['outer'], *H), dict(flat_scale=1.0)); formed, flat = texts(tmp_path); of = ck['other_face']
    assert of['sheet'] == 2 and 'own' not in of and all(w in flat for w in ('FLAT PATTERN, OTHER FACE', POCKET, '105.5', '4× ⌀5.0 THRU', 'BEND TABLE')) and 'CUT FROM THE OTHER FACE' not in flat
    assert ck['layout_overlaps'] == [] if 'layout_overlaps' in ck else True
    with pymupdf.open(str(tmp_path / 'p.pdf')) as d:
        at = {w: d[1].search_for(w)[0] for w in ('FLAT PATTERN', 'BLANK TURNED OVER', 'BEND TABLE')}
    assert at['BLANK TURNED OVER'].x0 > at['FLAT PATTERN'].x1 and at['BEND TABLE'].y0 > at['BLANK TURNED OVER'].y1 + 100      # right of it; the table went under it


def test_a_formed_view_from_below_is_not_added_for_a_blind_hole_under_the_base(tmp_path):
    got, ck, _ = T.draw(tmp_path, T.angle(CUT['under'], *H), dict(flat_scale=1.0)); formed, flat = texts(tmp_path)
    assert '↧' not in formed and ck['other_face']['callouts'] == [dict(text=POCKET, qty=1)] and '40.0' in flat and '35.0' in flat


def test_the_engineer_decides_where_the_view_goes(tmp_path):
    solid = T.angle(CUT['outer'], *H)
    _, ck, _ = T.draw(tmp_path, solid, dict(flat_scale=1.0, other_face_sheet='own'))
    assert ck['other_face']['sheet'] == 3 and ck['other_face']['own'] and len(texts(tmp_path)) == 3
    _, ck, _ = T.draw(tmp_path, solid, dict(flat_scale=1.0, other_face_at=(300, 150)))
    assert ck['other_face']['sheet'] == 2 and ck['other_face']['at'] == [300.0, 150.0] and len(texts(tmp_path)) == 2
    _, ck, _ = T.draw(tmp_path, solid, dict(flat_scale=.5, other_face_sheet=1, other_face_at=(215, 105))); s = texts(tmp_path)
    assert ck['other_face']['sheet'] == 1 and len(s) == 2 and 'FLAT PATTERN, OTHER FACE' in s[0] and 'LEFT TO RIGHT) (1:2)' in s[0] and 'FLAT PATTERN, OTHER FACE' not in s[1] and 'CUT FROM THE OTHER FACE IS SIZED ON SHEET 1.' in s[1]


def test_a_sheet_named_with_no_place_gets_a_warning_and_the_view_its_own_sheet(tmp_path, capsys):
    _, ck, _ = T.draw(tmp_path, T.angle(CUT['outer'], *H), dict(other_face_sheet=1))
    assert ck['other_face']['sheet'] == 3 and "needs 'other_face_at'" in capsys.readouterr().out


def test_round_and_square_pockets_of_the_other_face_share_one_view_and_one_origin(tmp_path):
    solid = T.angle(CUT['outer'], CUT['under'], Pos(60, 35, .4) * Box(12, 10, .8), *H)
    _, ck, _ = T.draw(tmp_path, solid, dict(flat_scale=1.0)); flat = texts(tmp_path)[1]
    assert ck['other_face']['callouts'] == [dict(text=POCKET, qty=2), dict(text='↧0.8', qty=1)] and ck['pockets'] == {'near': 0, 'far': 3}
    assert all(w in flat for w in ('2× ' + POCKET, '2× 35.0', '105.5', '40.0', '54.0', '66.0', '30.0'))


def test_a_square_pocket_in_the_shown_face_is_placed_by_its_sides_and_gives_its_depth(tmp_path):
    got, ck, flat = T.draw(tmp_path, T.angle(CUT['rect'], *H))
    assert got == {'⌀5.0 THRU': 4} and ck['cutout_callouts'] == [dict(text='↧0.8', qty=1)] and all(w in flat for w in ('30.0', '50.0', '40.0', '↧0.8')) and 'THRU, CURVED' not in flat


def test_a_rounded_pockets_depth_goes_with_its_radius(tmp_path):
    box = Pos(40, 35, 1.6) * Box(20, 10, .8); box = fillet(box.edges().filter_by(Axis.Z), 2)
    got, ck, flat = T.draw(tmp_path, T.angle(box, *H))
    assert ck['cutout_callouts'] == [dict(text='R2.0 ↧0.8', qty=4)] and '4× R2.0 ↧0.8' in flat


def test_the_words_typed_for_a_blind_hole_go_with_it_to_the_view_of_its_face(tmp_path):
    own = '⌀8.0 +0.10/-0.00 ↧1.0'
    _, ck, _ = T.draw(tmp_path, T.angle(CUT['outer'], *H), dict(flat_scale=1.0), hole_text={('X', 8.0): own})
    assert ck['other_face']['callouts'] == [dict(text=own, qty=1)] and own in texts(tmp_path)[1]


def test_a_blind_hole_made_after_bending_stays_on_the_formed_part(tmp_path):
    got, ck, _ = T.draw(tmp_path, T.angle(CUT['outer'], *H), dict(after_bend=[8.0])); formed, flat = texts(tmp_path)
    assert POCKET in formed and ck['other_face'] is None and ck['pockets'] == {'near': 0, 'far': 0} and '↧' not in flat


def test_a_supplied_blank_with_the_pocket_is_read_the_same_way(tmp_path):
    solid = T.angle(CUT['inner'], *H); r = U.unfold(solid, .42)
    got, ck, _ = T.draw(tmp_path, solid, dict(flat=r.flat, bends=r.bends)); formed, flat = texts(tmp_path)
    assert got == {'⌀5.0 THRU': 4, POCKET: 1} and '↧' not in formed and ck['unfold'].get('not_used') is None
