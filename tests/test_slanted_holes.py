"""Holes that run at a slant: a view straight into them, the oval as the fallback, and never a silent miss (DRAWING-RULES 21c)."""
import json
import math
import os
import sys

import numpy as np
import pytest
from build123d import Box, Cone, Cylinder, Pos, Rot, export_step

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
sys.path.insert(0, os.path.dirname(__file__))
import part
import slant

A = 30                       # the strut's ends lean this much


def tool(d, big=0, cb=0, L=70):
    """a bore along Z with its mouth at z = 0: countersunk 90 deg to `big`, or counterbored `cb` deep."""
    b = Pos(0, 0, -L / 2) * Cylinder(d / 2, L + 1)
    if cb:
        return b.fuse(Pos(0, 0, 5 - cb) * Cylinder(big / 2, 10))
    if big:
        h = (big - d) / 2
        return b.fuse(Pos(0, 0, -h / 2) * Cone(d / 2, big / 2, h), Pos(0, 0, 5) * Cylinder(big / 2, 10))
    return b


def end(s):
    return Pos(s * 45, 0, 4) * Rot(0, s * A, 0)


def strut(csk=True):
    """a bar whose two ends bend down, two countersunk holes square to each end's top face (the reported part)."""
    p = Box(90, 24, 8).fuse(*[end(s) * Pos(s * 20, 0, -4) * Box(40, 24, 8) for s in (1, -1)]).clean()
    if csk:
        p = p.cut(*[end(s) * Pos(s * x, 0, 0) * tool(5.5, 11) for s in (1, -1) for x in (16, 28)])
    return p.cut(Cylinder(3, 40)).solids()[0]


def block(*tools):
    return Box(80, 40, 30).cut(*tools).solids()[0]


def ring(n):
    p = Cylinder(40, 30).cut(Cylinder(30, 40))
    return p.cut(*[Rot(0, 0, k * 360 / n + 15) * Rot(0, 90, 0) * Pos(0, 0, 35) * Cylinder(3, 20) for k in range(n)]).solids()[0]


def draw(tmp_path, solid, **kw):
    """(checks.json, all words on the sheets)"""
    import fitz
    export_step(solid, str(tmp_path / 'p.step')); out = str(tmp_path / 'p.pdf')
    spec = dict(file=str(tmp_path / 'p.step'), pn='P-1', title='STRUT', material='6061-T6', process='machined', process_confirmed=True,
                model_units='mm', units='mm', drawn='DG', notes=['3D MODEL DEFINES ALL FEATURES NOT DIMENSIONED.'], mode='draft')
    spec.update(kw); part.make_part(spec, out, None, None)
    with fitz.open(out) as d:
        return json.load(open(tmp_path / 'p.checks.json')), '\n'.join(p.get_text() for p in d)


def views(ck):
    return [(v['view'], v['callouts'], v['sheet']) for v in ck['slant_views']]


def problems(ck):
    return [(w['problem'], w['dim']) for w in ck['drafting_warnings'] if w['rule'] == '21c']


CSK = '2X ⌀5.5 THRU\n⌵ ⌀11.0 X 90°'


def test_the_reported_strut_gets_a_view_straight_into_each_end(tmp_path):
    ck, words = draw(tmp_path, strut())
    assert views(ck) == [('A', [CSK], 1), ('B', [CSK], 1)] and problems(ck) == [] and ck['layout_overlaps'] == []
    assert 'VIEW A' in words and 'VIEW B' in words
    c = ck['slant_views'][0]['direction']
    assert c == pytest.approx([-math.sin(math.radians(A)), 0, math.cos(math.radians(A))], abs=1e-3)


def test_a_part_with_straight_holes_only_is_left_alone(tmp_path):
    ck, words = draw(tmp_path, strut(csk=False))
    assert ck['slant_views'] == [] and problems(ck) == [] and 'VIEW A' not in words


def test_far_side_and_blind_depth_read_from_the_view(tmp_path):
    p = strut(csk=False).cut(end(1) * Pos(12, 0, -8) * Rot(180, 0, 0) * tool(5, 10, cb=3), end(1) * Pos(26, 0, 0) * tool(5, 10, cb=3),
                             end(-1) * Pos(-20, 0, 0) * Cylinder(1.65, 10)).solids()[0]
    ck, _ = draw(tmp_path, p, threads={3.3: ('M4X0.7', .7)}, thread_depth={3.3: 4})
    got = {t for _, c, _ in views(ck) for t in c}
    assert got == {'⌀5.0 THRU\n⌴ ⌀10.0 ↧3.0 FAR SIDE', '⌀5.0 THRU\n⌴ ⌀10.0 ↧3.0', 'M4X0.7-6H ↧4.0\n⌀3.3 ↧5.0'} and problems(ck) == []


def test_a_view_looks_from_the_side_the_steps_are_cut_from(tmp_path):
    """all counterbores on the underside: the view looks up at them, and nothing is on its far side."""
    p = strut(csk=False).cut(end(1) * Pos(20, 0, -8) * Rot(180, 0, 0) * tool(5, 10, cb=3)).solids()[0]
    ck, _ = draw(tmp_path, p)
    assert views(ck)[0][1] == ['⌀5.0 THRU\n⌴ ⌀10.0 ↧3.0'] and ck['slant_views'][0]['direction'][2] < 0


def test_a_mouth_not_square_to_the_hole_gives_no_depth_or_width(tmp_path):
    lean = Pos(0, 0, 15) * Rot(0, 25, 0)
    ck, _ = draw(tmp_path, block(lean * Pos(0, 0, -8) * Cylinder(4, 28)))
    assert views(ck)[0][1] == ['⌀8.0'] and problems(ck) == [('slant_step_not_called_out', 'depth in the ⌀8.0 hole')]
    ck, _ = draw(tmp_path, block(lean * tool(6, 12, cb=3)))                       # the counterbore runs out of the face
    assert views(ck)[0][1] == ['⌀6.0 THRU'] and problems(ck) == [('slant_step_not_called_out', '⌀12.0 counterbore in the ⌀6.0 hole')]
    ck, _ = draw(tmp_path, block(Rot(0, 25, 0) * Cylinder(4, 90)))                # a plain through hole has neither
    assert views(ck)[0][1] == ['⌀8.0 THRU'] and problems(ck) == []


def test_no_room_puts_the_callout_on_the_oval_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(slant, '_spot', lambda *a: None)
    ck, words = draw(tmp_path, strut())
    assert views(ck) == [] and problems(ck) == [('slant_hole_on_oval', '4X ⌀5.5 THRU')]
    assert next(w for w in ck['drafting_warnings'] if w['rule'] == '21c')['view'] == 'top' and '4X ⌀5.5 THRU' in words
    ck, _ = draw(tmp_path, ring(6))                                               # the top view sees the ring's holes only edge-on
    assert next(w for w in ck['drafting_warnings'] if w['rule'] == '21c')['view'] == 'front'


def test_a_hole_no_sheet_calls_out_is_listed(tmp_path):
    ck, _ = draw(tmp_path, strut(), slant_views=False)
    assert problems(ck) == [('slant_hole_not_called_out', '4X ⌀5.5 at a slant')]
    ck, _ = draw(tmp_path, strut(), slant_views=False, extra_sheets=[dict(slant_views=True)])
    assert problems(ck) == [] and {s for _, _, s in views(ck)} == {2}
    ck, _ = draw(tmp_path, strut(), hole_callouts=False, extra_sheets=[dict(hole_callouts=True)])       # they go where the callouts go
    assert problems(ck) == [] and {s for _, _, s in views(ck)} == {2}
    ck, _ = draw(tmp_path, strut(), hole_text={('SLANT', 5.5): 'skip'})           # the user's own word
    assert problems(ck) == [] and views(ck) == []


def test_a_slanted_cone_with_no_bore_is_listed(tmp_path):
    ck, _ = draw(tmp_path, block(Pos(0, 0, 13) * Rot(0, 25, 0) * Cone(.5, 8, 14)))
    assert [p for p, _ in problems(ck)] == ['slant_hole_not_called_out'] and 'cone at a slant' in problems(ck)[0][1]


def test_place_and_angle_need_a_dimension_or_the_model_note(tmp_path):
    ck, _ = draw(tmp_path, strut(), notes=[])
    assert problems(ck) == [('slant_hole_not_located', '4 hole(s) at a slant')]


def test_letters_do_not_repeat_a_detail_or_section():
    assert slant.used_labels([dict(details=[dict(label='A')]), dict(section=dict(label='B-B'))]) == {'A', 'B'}


def test_holes_all_round_share_one_view_that_counts_them(tmp_path):
    ck, _ = draw(tmp_path, ring(16))
    assert views(ck) == [('A', ['8X ⌀6.0 THRU'], 1)] and problems(ck) == [] and ck['layout_overlaps'] == []
    ck, _ = draw(tmp_path, ring(6))
    assert [v for v, _, _ in views(ck)] == ['A', 'B', 'C'] and problems(ck) == []


def test_sheet_metal_holes_square_through_a_slanted_flange_stay_on_the_flat_pattern(tmp_path):
    import test_unfold as TU
    _, ck = TU._texts(tmp_path, TU.tray(), units='mm', model_units='mm')
    out = next(tmp_path.glob('*.checks.json')); ck = json.load(open(out))
    assert ck['slant_views'] == [] and problems(ck) == []


def test_the_view_block_keeps_the_mouth_and_the_whole_circle():
    p = ring(6); f, hs = slant.holes(p)[0]; i = [dict(c=h['base'], r=3.0, rmax=3.0) for h in hs]
    near = slant._near(f.solid, i, {}).bounding_box()
    assert near.size.X < 40 and near.max.Z == pytest.approx(f.solid.bounding_box().max.Z, abs=.05)


def arrow(tmp_path, monkeypatch, solid, **kw):
    """[(what _arrow said, how far the tip is from the nearest mouth, is there a centre line, lines or words under the letter)]"""
    import dwg
    from shapely.geometry import box
    out = []; real = slant._arrow

    def spy(sh, std, keep, mouths, d, label):
        before = dwg.Sheet(); before.items = list(sh.items); n = len(sh.items)
        ok = real(sh, std, keep, mouths, d, label); new = sh.items[n:]
        tip = next(it for it in new if it[0] == 'tri')[1]; letter = box(*dwg._text_box(next(it for it in new if it[0] == 'tx')))
        gap = min(np.linalg.norm(v.P(p) - q) for v in std.values() for p, _ in mouths for q in tip)
        out.append((ok, gap, any(it[0] == 'pl' and it[2] == 'ctr' for it in new), sum(g.intersects(letter) for g in part._obstacles(before))))
        return ok
    monkeypatch.setattr(slant, '_arrow', spy)
    ck, _ = draw(tmp_path, solid, **kw)
    return out, ck


def test_the_arrow_uses_whichever_hole_has_room(tmp_path, monkeypatch):
    """the strut's first hole on the left is under the 26.9 ordinate line; its arrow used to float 18 mm off the part."""
    got, ck = arrow(tmp_path, monkeypatch, strut())
    assert got == [(True, pytest.approx(1.5, abs=.01), False, 0)] * 2 and problems(ck) == []


def test_a_far_arrow_is_tied_to_its_hole_by_a_centre_line(tmp_path, monkeypatch):
    """holes in the floor of a deep pocket: the letter stays off the part, so the arrow can't be near them."""
    p = Box(110, 60, 70).cut(Pos(0, 0, 15) * Box(80, 40, 40), *[Pos(x, 0, -5) * Rot(0, 25, 0) * Cylinder(3, 120) for x in (-15, 10)]).solids()[0]
    got, ck = arrow(tmp_path, monkeypatch, p)
    (ok, gap, centre, under), = got
    assert ok and gap > slant.FAR_TIP and centre and under == 0 and problems(ck) == []


def test_a_letter_with_no_clear_place_is_listed(tmp_path, monkeypatch):
    """lines everywhere: the arrow stays near a hole and the checks say its letter is on a line."""
    from shapely.geometry import LineString
    real, lines = slant._arrow, part._obstacles

    def crowded(*a):
        with monkeypatch.context() as m:
            m.setattr(part, '_obstacles', lambda sh: lines(sh) + [LineString([(0, y), (500, y)]) for y in range(0, 300, 2)])
            return real(*a)
    monkeypatch.setattr(slant, '_arrow', crowded)
    got, ck = arrow(tmp_path, monkeypatch, strut())
    assert problems(ck) == [('slant_arrow_not_clear', 'VIEW A'), ('slant_arrow_not_clear', 'VIEW B')] and all(g[1] < slant.FAR_TIP for g in got)


def test_the_arrow_of_a_shared_view_points_at_a_hole_seen_on_the_near_side(tmp_path, monkeypatch):
    """six holes leaning into a round side share one view; the first one is behind the front view, so its arrow would point at nothing."""
    p = Cylinder(40, 40).cut(*[Rot(0, 0, k * 60 + 15) * Pos(40, 0, 0) * Rot(0, 60, 0) * Cylinder(3, 40) for k in range(6)]).solids()[0]
    real = slant._arrow; seen = []

    def spy(sh, std, keep, mouths, d, label):
        seen.append(any(slant._whole(v, rim) for v in slant._lean(std, d) for _, rim in mouths)); return real(sh, std, keep, mouths, d, label)
    monkeypatch.setattr(slant, '_arrow', spy)
    ck, _ = draw(tmp_path, p, auto_align=False)
    assert [c for _, c, _ in views(ck)] == [['6X ⌀6.0']] and seen == [True]


def test_the_arrow_goes_to_the_opening_of_a_blind_hole_in_a_round_side(tmp_path, monkeypatch):
    """its only round edge is at the floor; the opening is a saddle."""
    p = Cylinder(40, 30).cut(*[Rot(0, 0, k * 360 / 7 + 15) * Rot(0, 90, 0) * Pos(0, 0, 39) * Cylinder(4, 22) for k in range(7)]).solids()[0]
    real = slant._arrow; ends = []

    def spy(sh, std, keep, mouths, d, label):
        ends.extend(np.linalg.norm(m[:2]) for m, _ in mouths); return real(sh, std, keep, mouths, d, label)
    monkeypatch.setattr(slant, '_arrow', spy)
    ck, _ = draw(tmp_path, p, auto_align=False)
    assert ends and all(r > 39 for r in ends) and [c for _, c, _ in views(ck)] == [['7X ⌀8.0']]          # the floor is at 28
