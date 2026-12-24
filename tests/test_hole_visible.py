"""One leader per hole, and a callout only in a view that shows the hole (the owner, 2026-12-24; DRAWING-RULES 21d)."""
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


def test_two_equal_holes_facing_each_other_get_one_callout(tmp_path, monkeypatch):
    got, bad, words = run(tmp_path, monkeypatch, B.cut(along_x(40, 8, 20), along_x(-40, 8, 20)))
    assert got == [(1, 'right', '⌀8.0 ↧10.0 BOTH SIDES', 1)] and bad == [] and words.count('⌀8.0') == 1 and 'FROM' not in words


def test_a_different_hole_on_the_far_face_goes_in_the_view_that_shows_it(tmp_path, monkeypatch):
    got, bad, words = run(tmp_path, monkeypatch, B.cut(along_x(40, 8, 20), along_x(-40, 6, 20)))
    assert sorted(got) == [(1, 'left', '⌀6.0 ↧10.0', 1), (1, 'right', '⌀8.0 ↧10.0', 1)] and bad == [] and '1 OF 1' in words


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
    assert got == [(1, 'top', '⌀10.0 THRU', 1), (2, 'bottom', '⌀5.0 ↧12.0', 4)] and bad == [] and '4X ⌀5.0 ↧12.0' in words
    assert all(w in words for w in ('8.0', '32.0', '70.0'))                      # placed there too


def test_a_hole_inside_a_box_is_called_out_in_a_section(tmp_path, monkeypatch):
    p = Box(80, 60, 40).cut(Pos(0, 0, 5) * Box(60, 40, 40), Pos(-30, 0, 5) * Rot(0, 90, 0) * Cylinder(3, 12))
    got, bad, words = run(tmp_path, monkeypatch, p)
    assert got == [] and bad == [] and 'SECTION A-A' in words and words.count('⌀6.0 ↧6.0') == 1


def test_a_through_hole_covered_on_the_near_side_is_read_from_the_other(tmp_path, monkeypatch):
    p = B.cut(Pos(20, 0, 0) * Box(10, 30, 60), along_x(-20, 6, 80))               # it ends in a pocket, so the right view can't see it
    got, bad, _ = run(tmp_path, monkeypatch, p)
    assert (1, 'left', '⌀6.0 THRU', 1) in got and not any(v == 'right' for _, v, _, _ in got) and bad == []


def test_a_hole_nothing_can_show_is_listed(tmp_path, monkeypatch):
    import auxview
    monkeypatch.setattr(auxview, 'section_sheet', lambda *a: None)
    p = Box(80, 60, 40).cut(Pos(0, 0, 5) * Box(60, 40, 40), Pos(-30, 0, 5) * Rot(0, 90, 0) * Cylinder(3, 12))
    assert run(tmp_path, monkeypatch, p)[:2] == ([], ['hole_not_visible'])


def test_equal_counterbores_on_both_faces_are_said_once(tmp_path, monkeypatch):
    """they used to be read as one bore through the whole part: 30 mm deep, far side."""
    _, bad, words = run(tmp_path, monkeypatch, B.cut(Cylinder(3, 60), *[Pos(0, 0, s * 14) * Cylinder(6, 4) for s in (1, -1)]))
    assert '⌀12.0 ↧3.0 BOTH SIDES' in words and 'FAR SIDE' not in words and bad == []


def test_a_typed_size_on_a_hole_that_has_a_callout_is_a_second_leader(tmp_path, monkeypatch):
    p = B.cut(Cylinder(4, 60))
    assert run(tmp_path, monkeypatch, p, dims=[('note', 'top', (4, 0, 30), '⌀8 REAM', -20, 10)])[1] == ['two_leaders_on_a_hole']
    assert run(tmp_path, monkeypatch, p, dims=[('note', 'top', (4, 0, 30), '⌀8 REAM', -20, 10)], hole_text={('Z', 8.0): 'skip'})[1] == []
