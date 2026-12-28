"""One leader per hole, and a callout only in a view that shows the hole (the owner, 2026-12-24; DRAWING-RULES 21d). A hole on the
opposite face is never covered by the callout of the one in front of it, and a counterbore or countersink is called out where it is
seen (the owner, 2026-12-26: "Never dimension a hole that's on the opposite side or face that you can't even see")."""
import os
import sys

import pytest
from build123d import Box, Cylinder, Pos, Rot

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
sys.path.insert(0, os.path.dirname(__file__))
import part
from test_auxiliary_views import draw

B = Box(80, 40, 30)


def along_x(x, d, L, y=0, z=0):
    return Pos(x, y, z) * Rot(0, 90, 0) * Cylinder(d / 2, L)


def run(tmp_path, monkeypatch, solid, **kw):
    """[(sheet, view, callout, how many holes)], checks, words"""
    import draftcheck
    got = []; real = draftcheck.drawing

    def spy(spec, body, sheets, *a):                                                # the sheets as they go out
        for no, sh in enumerate(sheets, 1):
            for vn, t in dict.fromkeys((q[0], q[3]) for q in sh.hole_leaders):
                got.append((no, vn, t, sum((q[0], q[3]) == (vn, t) for q in sh.hole_leaders)))
        return real(spec, body, sheets, *a)
    with monkeypatch.context() as m:
        m.setattr(draftcheck, 'drawing', spy)
        ck, words = draw(tmp_path, solid.solids()[0], **kw)
    assert ck['layout_overlaps'] == []
    return got, [w['problem'] for w in ck['drafting_warnings'] if w['rule'] == '21d'], words


def test_two_equal_holes_facing_each_other_each_get_a_callout_in_their_own_view(tmp_path, monkeypatch):
    """they used to share one callout, `⌀8 ↧10 BOTH SIDES`, in the view that shows only one of them (reported by Spark Robotic Projects too)."""
    got, bad, words = run(tmp_path, monkeypatch, B.cut(along_x(40, 8, 20), along_x(-40, 8, 20)))
    assert sorted(got) == [(1, 'left', '⌀8 ↧10', 1), (1, 'right', '⌀8 ↧10', 1)] and bad == [] and 'BOTH SIDES' not in words and 'FROM' not in words


def test_a_count_covers_only_the_holes_its_view_shows(tmp_path, monkeypatch):
    """the owner, 2026-12-26: "Anytime you use a 2x or 3x on a dimension call out, everything that it's calling out has to be visible in
    that view normal to the screen". Five equal blind holes, two from above, two from below, one from the side: never one `5X`."""
    p = B.cut(*[Pos(x, 0, 10) * Cylinder(4, 10) for x in (-20, 20)], Pos(-20, 10, -10) * Cylinder(4, 10), Pos(20, -10, -10) * Cylinder(4, 10), along_x(40, 8, 20))
    got, bad, words = run(tmp_path, monkeypatch, p)
    assert sorted(got) == [(1, 'right', '⌀8 ↧10', 1), (1, 'top', '⌀8 ↧10', 2), (2, 'bottom', '⌀8 ↧10', 2)] and bad == []
    assert sorted(w for w in words.split('\n') if '⌀' in w) == ['2X ⌀8 ↧10', '2X ⌀8 ↧10', '⌀8 ↧10']


def test_a_through_hole_stepped_on_the_far_face_only_is_sized_from_the_face_shown_with_far_side(tmp_path, monkeypatch):
    """the owner, 2026-12-26 23:43 ET: "You may dimension or annotate a hole that goes all the way through starting from the opposite
    face shown as long as you dimension it the same way you would any other countersunk or counterboard hole by adding in the end from
    far face or from opposite something like that". It had moved to an added view of that face (same day, earlier)."""
    p = B.cut(Cylinder(3, 60), Pos(0, 0, -13) * Cylinder(6, 4))
    got, bad, words = run(tmp_path, monkeypatch, p)
    assert got == [(1, 'top', '⌀6 THRU', 1)] and bad == [] and '⌀12 ↧4, FAR SIDE' in words      # one sheet, no view added for it
    got, bad, words = run(tmp_path, monkeypatch, p, views=['front', 'top', 'right', 'bottom'])      # the sheet has the view of that face: sized there, where it is seen
    assert [q[1:] for q in got] == [('bottom', '⌀6 THRU', 1)] and bad == [] and '⌀12 ↧4' in words and 'FAR SIDE' not in words


def test_a_blind_hole_on_a_face_no_view_shows_still_gets_its_own_view(tmp_path, monkeypatch):
    """it does not go through, so nothing of it is seen from the face shown (the owner, 2026-12-26 19:00 ET: "Never dimension a hole
    that's on the opposite side or face that you can't even see")."""
    got, bad, words = run(tmp_path, monkeypatch, B.cut(Pos(0, 0, -10) * Cylinder(4, 10)))
    assert got == [(2, 'bottom', '⌀8 ↧10', 1)] and bad == [] and 'FAR SIDE' not in words


def test_different_steps_on_both_faces_stay_one_callout_with_far_side(tmp_path, monkeypatch):
    got, bad, words = run(tmp_path, monkeypatch, B.cut(Cylinder(3, 60), Pos(0, 0, 14) * Cylinder(6, 4), Pos(0, 0, -13) * Cylinder(5, 4)))
    assert got == [(1, 'top', '⌀6 THRU', 1)] and bad == [] and '⌀12 ↧3\n' in words and '⌀10 ↧4, FAR SIDE' in words


def test_a_far_step_no_view_can_show_keeps_far_side(tmp_path, monkeypatch):
    """the inner face of a U-bracket's wing: the other wing stands in front of it, so the hole's own view says it."""
    u = Box(80, 40, 30).cut(Pos(0, 0, 5) * Box(60, 40, 30), along_x(40, 6, 30), along_x(31, 12, 4))
    got, bad, words = run(tmp_path, monkeypatch, u)
    assert got == [(1, 'right', '⌀6 THRU NEAR SIDE ONLY', 1)] and bad == [] and '⌀12 ↧3, FAR SIDE' in words


def test_a_hole_in_one_wing_of_a_u_bracket_says_so_in_the_view_of_that_wing(tmp_path, monkeypatch):
    """plain THRU, the same as the hole through both wings beside it (reported by Spark Robotic Projects too)."""
    u = Box(80, 40, 30).cut(Pos(0, 0, 5) * Box(60, 40, 30), along_x(0, 8, 100, y=-10), along_x(-40, 6, 30, y=10))
    got, bad, _ = run(tmp_path, monkeypatch, u)
    assert sorted(got) == [(1, 'left', '⌀6 THRU NEAR SIDE ONLY', 1), (1, 'right', '⌀8 THRU ALL', 1)] and bad == []


def test_a_different_hole_on_the_far_face_goes_in_the_view_that_shows_it(tmp_path, monkeypatch):
    got, bad, words = run(tmp_path, monkeypatch, B.cut(along_x(40, 8, 20), along_x(-40, 6, 20)))
    assert sorted(got) == [(1, 'left', '⌀6 ↧10', 1), (1, 'right', '⌀8 ↧10', 1)] and bad == [] and '1 OF 1' in words


@pytest.mark.parametrize('projection', ['third', 'first'])
def test_the_extra_view_lines_up_on_its_own_side(tmp_path, monkeypatch, projection):
    seen = {}; real = part.hole_views
    monkeypatch.setattr(part, 'hole_views', lambda V, *a: (seen.update({k: (v.cx, v.cy) for k, v in V.items()}), real(V, *a))[1])
    run(tmp_path, monkeypatch, B.cut(along_x(-40, 6, 20)), projection=projection)
    sign = 1 if projection == 'third' else -1
    assert (seen['front'][0] - seen['left'][0]) * sign > 0 and (seen['right'][0] - seen['front'][0]) * sign > 0 and seen['left'][1] == pytest.approx(seen['front'][1])


def test_holes_from_below_get_a_sheet_when_sheet_1_would_shrink_too_much(tmp_path, monkeypatch):
    p = B.cut(Cylinder(5, 60), *[Pos(x, y, -15) * Cylinder(2.5, 24) for x in (-30, 30) for y in (-12, 12)])
    got, bad, words = run(tmp_path, monkeypatch, p)
    assert got == [(1, 'top', '⌀10 THRU', 1), (2, 'bottom', '⌀5 ↧12', 4)] and bad == [] and '4X ⌀5 ↧12' in words
    assert all(w in words for w in ('8', '32', '70'))                      # placed there too


def test_a_hole_inside_a_box_is_called_out_in_a_section(tmp_path, monkeypatch):
    p = Box(80, 60, 40).cut(Pos(0, 0, 5) * Box(60, 40, 40), Pos(-30, 0, 5) * Rot(0, 90, 0) * Cylinder(3, 12))
    got, bad, words = run(tmp_path, monkeypatch, p)
    assert got == [] and bad == [] and 'SECTION A-A' in words and words.count('⌀6 ↧6') == 1


def test_a_section_counts_only_the_holes_it_cuts_through(tmp_path, monkeypatch):
    """the owner, 2026-12-26: "Anytime you use a 2x or 3x on a dimension call out, everything that it's calling out has to be
    visible in that view normal to the screen". Three equal holes inside a tray: two lie in one cutting plane, the third does not."""
    hole = lambda y, z: Pos(-30, y, z) * Rot(0, 90, 0) * Cylinder(3, 12)
    p = Box(80, 60, 40).cut(Pos(0, 0, 5) * Box(60, 40, 40), hole(0, 5), hole(0, -5), hole(12, 5))
    got, bad, words = run(tmp_path, monkeypatch, p)
    assert got == [] and bad == [] and 'SECTION A-A' in words and 'SECTION B-B' in words
    assert words.count('2X ⌀6 ↧6') == 1 and words.count('⌀6 ↧6') == 2 and '3X' not in words
    lines = words.split('\n')                                               # each section places its holes: their heights, and where it cuts
    assert all(v in lines for v in ('15', '25', '30', '42'))


def test_the_leader_of_a_hole_in_a_section_ends_on_the_edge_its_text_is_on(tmp_path, monkeypatch):
    """never across the hole to its far edge: the hole is seen from the side, and either edge will do"""
    import numpy as np
    two, drawn = [], []; place, lead = part.place_leaders, part.leader

    def spy_place(sh, occ, pending, **k):
        two.extend((t, np.atleast_2d(tips)) for _, tips, t, _, _ in pending if len(np.atleast_2d(tips)) == 2)
        return place(sh, occ, pending, **k)

    def spy_lead(sh, c, at, t, **k):
        drawn.append((t, np.asarray(c, float), np.asarray(at, float)))
        return lead(sh, c, at, t, **k)
    monkeypatch.setattr(part, 'place_leaders', spy_place); monkeypatch.setattr(part, 'leader', spy_lead)
    hole = lambda y, z: Pos(-30, y, z) * Rot(0, 90, 0) * Cylinder(3, 12)
    draw(tmp_path, Box(80, 60, 40).cut(Pos(0, 0, 5) * Box(60, 40, 40), hole(0, 5), hole(0, -5), hole(12, 5)).solids()[0])
    assert len(two) >= 2
    for t, tips in two:
        c, at = next((c, at) for q, c, at in reversed(drawn) if q == t)
        near = min(tips, key=lambda q: np.linalg.norm(q - at))
        assert np.allclose(c, near), (t, c, at, tips)


def test_a_hole_a_section_sizes_but_does_not_place_holds_the_drawing(tmp_path, monkeypatch):
    import auxview
    real = auxview.section_sheet
    monkeypatch.setattr(auxview, 'section_sheet', lambda *a: dict(real(*a), ord_at=[]))
    p = Box(80, 60, 40).cut(Pos(0, 0, 5) * Box(60, 40, 40), Pos(-30, 12, 5) * Rot(0, 90, 0) * Cylinder(3, 12))
    ck, _ = draw(tmp_path, p.solids()[0])
    assert [m['text'].split(' has')[0] for m in ck['sizes_missing'] if 'hole' in m['text']] == [
        'centre of the hole ⌀6 ↧6 at Y = 42 from the low side', 'centre of the hole ⌀6 ↧6 at Z = 25 from the low side']


def test_a_through_hole_covered_on_the_near_side_is_read_from_the_other(tmp_path, monkeypatch):
    p = B.cut(Pos(20, 0, 0) * Box(10, 30, 60), along_x(-20, 6, 80))               # it ends in a pocket, so the right view can't see it
    got, bad, _ = run(tmp_path, monkeypatch, p)
    assert (1, 'left', '⌀6 THRU NEAR SIDE ONLY', 1) in got and not any(v == 'right' for _, v, _, _ in got) and bad == []      # the block goes on behind the pocket


def test_a_hole_nothing_can_show_is_listed(tmp_path, monkeypatch):
    import auxview
    monkeypatch.setattr(auxview, 'section_sheet', lambda *a: None)
    p = Box(80, 60, 40).cut(Pos(0, 0, 5) * Box(60, 40, 40), Pos(-30, 0, 5) * Rot(0, 90, 0) * Cylinder(3, 12))
    assert run(tmp_path, monkeypatch, p)[:2] == ([], ['hole_not_visible'])


def test_equal_counterbores_on_both_faces_are_said_once(tmp_path, monkeypatch):
    """they used to be read as one bore through the whole part: 30 mm deep, far side."""
    _, bad, words = run(tmp_path, monkeypatch, B.cut(Cylinder(3, 60), *[Pos(0, 0, s * 14) * Cylinder(6, 4) for s in (1, -1)]))
    assert '⌀12 ↧3 BOTH SIDES' in words and 'FAR SIDE' not in words and bad == []


def test_a_typed_size_on_a_hole_that_has_a_callout_is_a_second_leader(tmp_path, monkeypatch):
    p = B.cut(Cylinder(4, 60))
    assert run(tmp_path, monkeypatch, p, dims=[('note', 'top', (4, 0, 30), '⌀8 REAM', -20, 10)])[1] == ['two_leaders_on_a_hole']
    assert run(tmp_path, monkeypatch, p, dims=[('note', 'top', (4, 0, 30), '⌀8 REAM', -20, 10)], hole_text={('Z', 8.0): 'skip'})[1] == []


def facing_holes(wall, d=6.0, off=0.0):
    """a 20 thick block with a blind hole from above and one from below, `wall` mm of stock between their bottoms."""
    L = (20 - wall) / 2
    return Box(60, 40, 20).cut(Pos(0, 0, 10 - L / 2) * Cylinder(d / 2, L), Pos(off, 0, -10 + L / 2) * Cylinder(d / 2, L))


def test_the_wall_between_two_facing_holes_gets_a_section_and_a_detail_when_the_engineer_asks(tmp_path, monkeypatch):
    """the owner, 2026-12-26: "If there is a very thin wall between both of the bottoms of the holes it is probably a good idea to
    make a detailed view of a section view showing both holes making it clear that it is not a through hole". Asked how thin,
    2026-12-28: "Doesn't matter. It's up to the engineer". So the engineer asks (spec 'wall_section'). Each hole keeps its own
    callout in its own view; the section and its detail carry no sizes."""
    got, bad, words = run(tmp_path, monkeypatch, facing_holes(.5), wall_section=True)
    assert sorted(got) == [(1, 'top', '⌀6 ↧9.75', 1), (2, 'bottom', '⌀6 ↧9.75', 1)] and bad == []
    assert 'SECTION A-A' in words and 'DETAIL B' in words and 'SCALE 5:1' in words


@pytest.mark.parametrize('wall, process', [(.05, 'CNC machined'), (.5, 'CNC machined'), (.5, '3D printed, MJF PA12'), (6.0, 'CNC machined')])
def test_no_wall_is_thin_enough_to_get_a_section_unasked(tmp_path, wall, process):
    """nothing here judges how thin a wall is, however the part is made: without 'wall_section' no section and no detail are added,
    and with it every pair of facing blind holes gets them, whatever stock is between them."""
    ck, words = draw(tmp_path, facing_holes(wall).solids()[0], process=process)
    assert 'wall_sections' not in ck and 'thin_walls' not in ck and 'DETAIL' not in words and 'SECTION' not in words
    ck, words = draw(tmp_path, facing_holes(wall).solids()[0], process=process, wall_section=True)
    assert ck['wall_sections'] == [dict(axis='Z', wall_mm=wall, section='A-A', detail='B', sheet=3)] and 'DETAIL B' in words


def test_a_wall_section_asked_for_on_a_part_with_no_facing_holes_is_said(tmp_path, capsys):
    ck, words = draw(tmp_path, Box(60, 40, 20).cut(Pos(0, 0, 5) * Cylinder(3, 10)).solids()[0], wall_section=True)
    assert 'wall_sections' not in ck and 'SECTION' not in words and "'wall_section' is set" in capsys.readouterr().out


def test_holes_that_are_not_bottom_to_bottom_are_no_thin_wall():
    import feat
    pair = lambda s: feat.facing(feat.analyze(s.solids()[0])[0])
    assert len(pair(facing_holes(.5))) == 1 and abs(pair(facing_holes(.5))[0][2] - .5) < 1e-6
    assert pair(facing_holes(.5, off=8)) == []                                      # side by side: they do not line up
    assert pair(Box(60, 40, 20).cut(Cylinder(3, 20))) == []                         # one through hole
    assert pair(Box(60, 40, 20).cut(Pos(0, 0, 5) * Cylinder(3, 10), Pos(20, 0, 5) * Cylinder(3, 10))) == []      # two from one face


def test_a_typed_size_that_runs_to_a_point_where_its_view_draws_no_line_is_a_warning_and_never_holds_the_drawing(tmp_path, capsys):
    """a tray closed all round: its floor, 5 above the bottom, is behind the front wall in the front view. The typed size still
    prints as ordinate lines, and the check report lists the hidden end. An engineer typed it, so nothing is held."""
    import gate
    tray = Box(80, 50, 30).cut(Pos(0, 0, 2.5) * Box(70, 40, 25)).solids()[0]
    ck, _ = draw(tmp_path, tray, dims=[('lin', 'front', (-35, -25, 0), (-35, -25, 5), 'v', -1)])
    assert [(w['view'], w['sheet']) for w in ck['typed_hidden_warnings'] if w['point'][2] == 5] == [('front', 1)]
    assert len(ck['typed_hidden_warnings']) == 1
    assert 'runs to a point where the front view draws no line' in capsys.readouterr().out
    assert not [i for i in gate.found(ck) if 'typed' in str(i).lower() and 'hides' in str(i)] and 'typed_hidden_warnings' in gate.NOT_GATED
    ck, _ = draw(tmp_path, tray, dims=[('lin', 'front', (-40, -25, 0), (-40, -25, 30), 'v', -1)])           # both ends on the outline
    assert ck['typed_hidden_warnings'] == []
    ck, _ = draw(tmp_path, tray, dims=[('lin', 'front', (-35, -25, 0), (-35, -25, 5), 'v', -1, dict(clear_ok=True))])
    assert ck['typed_hidden_warnings'] == []
