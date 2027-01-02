"""Holes no main view looks straight at: an auxiliary view square to the face, another sheet or a section when there is no room, never a size on an
oval, and never a silent miss (DRAWING-RULES 21c, 49)."""
import json
import math
import os
import re
import sys

import numpy as np
import pytest
from build123d import Box, Cone, Cylinder, Plane, Polyline, Pos, Rot, export_step, extrude, make_face

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
sys.path.insert(0, os.path.dirname(__file__))
import part
import auxview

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


def wedge():
    """a machined block, 110 x 50 x 60, with one end cut off at 45 deg."""
    sk = Polyline((0, 0), (110, 0), (110, 25), (75, 60), (0, 60), (0, 0))
    return extrude(Plane.XZ * make_face(sk), -50).solids()[0]


def on_face(s):
    return Pos(92.5, 25, 42.5) * Rot(0, 45, 0) * s


def at_mouth():
    """the middle of one countersunk hole's mouth on the strut's right end, on the drawing (the part stands on z = 0)."""
    x, y, z = (end(1) * Pos(16, 0, 0)).position
    return x, y, z - strut().bounding_box().min.Z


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
    return [(v['view'], v['callouts'], v['sheet']) for v in ck['aux_views']]


def problems(ck):
    return [(w['problem'], w['dim']) for w in ck['drafting_warnings'] if w['rule'] == '21c']


CSK = '2X ⌀5.5 THRU\n⌵ ⌀11 X 90°'


def test_the_reported_strut_gets_a_view_straight_into_each_end(tmp_path):
    ck, words = draw(tmp_path, strut())
    assert views(ck) == [('A', [CSK], 1), ('B', [CSK], 1)] and problems(ck) == [] and ck['layout_overlaps'] == []
    assert 'VIEW A-A (1:2)' in words and 'VIEW B-B (1:2)' in words and 'SEE SHEET' not in words
    c = ck['aux_views'][0]['direction']
    assert c == pytest.approx([-math.sin(math.radians(A)), 0, math.cos(math.radians(A))], abs=1e-3)


def test_a_part_with_straight_holes_only_is_left_alone(tmp_path):
    ck, words = draw(tmp_path, strut(csk=False))
    assert ck['aux_views'] == [] and problems(ck) == [] and 'VIEW A' not in words


def test_far_side_and_blind_depth_read_from_the_view(tmp_path):
    p = strut(csk=False).cut(end(1) * Pos(12, 0, -8) * Rot(180, 0, 0) * tool(5, 10, cb=3), end(1) * Pos(26, 0, 0) * tool(5, 10, cb=3),
                             end(-1) * Pos(-20, 0, 0) * Cylinder(1.65, 10)).solids()[0]
    ck, _ = draw(tmp_path, p, threads={3.3: ('M4X0.7', .7)}, thread_depth={3.3: 4})
    got = {t for _, c, _ in views(ck) for t in c}
    assert got == {'⌀5 THRU\n⌴ ⌀10 ↧3, FAR SIDE', '⌀5 THRU\n⌴ ⌀10 ↧3', 'M4X0.7 ↧4\n⌀3.3 ↧5'} and problems(ck) == []


def test_a_view_looks_from_the_side_the_steps_are_cut_from(tmp_path):
    """all counterbores on the underside: the view looks up at them, and nothing is on its far side."""
    p = strut(csk=False).cut(end(1) * Pos(20, 0, -8) * Rot(180, 0, 0) * tool(5, 10, cb=3)).solids()[0]
    ck, _ = draw(tmp_path, p)
    assert views(ck)[0][1] == ['⌀5 THRU\n⌴ ⌀10 ↧3'] and ck['aux_views'][0]['direction'][2] < 0


LEAN = Pos(20, 5, 15) * Rot(0, 30, 0)                     # drilled 30 deg off square into the top face, whose middle is (0, 0, 15)


def test_a_hole_drilled_at_an_angle_gets_its_place_angle_and_depth(tmp_path):
    """the owner, 2027-01-02: a view along the hole's centre line. Its depth is the one on that line, its place is where the line meets the face."""
    ck, words = draw(tmp_path, block(LEAN * Pos(0, 0, -5) * Cylinder(4, 30)), notes=[])
    assert views(ck)[0][1] == ['⌀8 ↧20 AT CENTERLINE'] and problems(ck) == [] and ck['layout_overlaps'] == []
    rows = words.split('\n')
    assert '60°' in words and '60' in rows and '25' in rows                        # 60 deg to the face; 40 + 20 and 20 + 5 from the corner
    assert ck['aux_views'][0]['direction'] == pytest.approx([.5, 0, math.sqrt(3) / 2], abs=1e-4)


def test_a_round_hole_prints_round_at_any_angle():
    """OCCT gives back a hole turned off X, Y and Z as 14 flat sides; it is drawn along the model's own circle."""
    import dwg
    (f, _), = auxview.holes(block(LEAN * Pos(0, 0, -5) * Cylinder(4, 30)))
    q, = [p for p in dwg.project(f.solid, 'top', defl=.01)[0] if len(p) > 2]
    c = (q.min(0) + q.max(0)) / 2; mids = (q[1:] + q[:-1]) / 2
    assert np.linalg.norm(np.vstack([q, mids]) - c, axis=1) == pytest.approx(4, abs=.02)


def test_a_view_letter_stands_clear_of_the_sizes(tmp_path):
    import fitz
    top = Box(110, 60, 40).cut(Pos(20, -8, 20) * Rot(0, 30, 0) * Pos(0, 0, -5) * Cylinder(4, 50)).solids()[0]
    draw(tmp_path, top, notes=[])
    with fitz.open(tmp_path / 'p.pdf') as d:
        words = [(fitz.Rect(w[:4]), w[4]) for w in d[0].get_text('words')]
    size, = [r for r, t in words if t == '75']; letters = [r for r, t in words if t == 'A' and 100 < r.x0 < 900]
    gap = lambda a, b: max(a.x0 - b.x1, b.x0 - a.x1, a.y0 - b.y1, b.y0 - a.y1) * 25.4 / 72
    assert len(letters) == 2 and all(gap(size, r) > 2.5 for r in letters)


def test_like_holes_at_an_angle_share_one_angle(tmp_path):
    ck, words = draw(tmp_path, block(*[p * LEAN * Pos(0, 0, -5) * Cylinder(4, 30) for p in (Pos(0, 0, 0), Pos(-35, -12, 0))]), notes=[])
    assert views(ck)[0][1] == ['2X ⌀8 ↧20 AT CENTERLINE'] and problems(ck) == [] and '2X 60°' in words.replace('×', 'X')


def test_a_counterbore_at_an_angle_is_as_deep_as_its_centre_line(tmp_path):
    ck, _ = draw(tmp_path, block(LEAN * Pos(0, 0, -5) * Cylinder(4, 30), LEAN * Pos(0, 0, 4) * Cylinder(7, 20)), notes=[])
    assert views(ck)[0][1] == ['⌀8 ↧20 AT CENTERLINE\n⌴ ⌀14 ↧6 AT CENTERLINE'] and problems(ck) == []


def test_a_through_hole_at_an_angle_has_no_depth(tmp_path):
    ck, words = draw(tmp_path, block(Rot(0, 25, 0) * Cylinder(4, 90)), notes=[])
    assert views(ck)[0][1] == ['⌀8 THRU'] and problems(ck) == [] and '65°' in words


def test_a_hole_at_an_angle_in_a_ramp_is_placed_and_its_angle_is_from_level(tmp_path):
    ck, words = draw(tmp_path, wedge().cut(on_face(Rot(0, 20, 0) * Pos(0, 0, -5) * Cylinder(3, 40))).solids()[0], notes=[])
    assert problems(ck) == [] and '25°' in words and {'92.5', '25'} <= set(words.split('\n'))


def test_a_mouth_over_two_faces_gives_no_depth(tmp_path):
    """the centre line meets no one face the whole mouth lies in, so no depth can be given: it is listed."""
    ck, _ = draw(tmp_path, block(Pos(38, 0, 15) * Rot(0, 30, 0) * Pos(0, 0, -5) * Cylinder(4, 30)))
    assert views(ck)[0][1] == ['⌀8'] and problems(ck) == [('angled_step_not_called_out', 'depth in the ⌀8 hole')]


def test_a_view_on_an_added_sheet_is_as_large_as_fits(tmp_path):
    big = Box(440, 260, 80).cut(Pos(100, 30, 40) * Rot(0, 30, 0) * Pos(0, 0, -5) * Cylinder(4, 50)).solids()[0]
    ck, words = draw(tmp_path, big, notes=[])
    v, = ck['aux_views']
    assert (v['sheet'], v['scale']) == (2, '1:2') and problems(ck) == [] and '2 OF 2' in words


def full(monkeypatch):
    """sheet 1 has no room for an auxiliary view."""
    real = auxview._place
    monkeypatch.setattr(auxview, '_place', lambda sh, V, std, aux, spec, *a: spec.get('_aux_only') is not None and real(sh, V, std, aux, spec, *a))


def test_no_room_puts_the_view_on_its_own_sheet_and_both_ends_say_where_the_other_is(tmp_path, monkeypatch):
    """sheet 1 is full: the view goes alone on sheet 2, its viewing line stays on sheet 1, and each names the other's sheet and zone."""
    full(monkeypatch); at = {}; real = auxview._arrow
    monkeypatch.setattr(auxview, '_arrow', lambda sh, std, *a, **k: (at.update({a[3]: (next(iter(std.values())), a[5])}), real(sh, std, *a, **k))[1])
    ck, words = draw(tmp_path, strut(), notes=[])
    assert views(ck) == [('A', [CSK], 2), ('B', [CSK], 2)] and problems(ck) == [] and ck['layout_overlaps'] == []
    assert all(v['seen_from'] == 1 for v in ck['aux_views']) and words.count('2 OF 2') == 1 and words.count('⌀5.5 THRU') == 2
    import fitz
    with fitz.open(tmp_path / 'p.pdf') as d:
        one, two = (p.get_text() for p in d)
    assert two.count('SEE SHEET 1, ZONE ') == 2 and 'VIEW A-A' in two and 'SEE SHEET 2' not in two and 'VIEW A-A' not in one
    assert [at[k][1] in one for k in 'AB'] == [True, True] and one.split('\n').count('A') >= 2 + 2 and '30°' in one and '30°' not in two      # A: two arrows, two border edges


def test_a_zone_is_named_as_the_border_prints_it(tmp_path):
    import dwg
    draw(tmp_path, strut(csk=False))
    k = 72 / 25.4
    import fitz
    with fitz.open(tmp_path / 'p.pdf') as d:
        words = [(q[4], (q[0] + q[2]) / 2 / k, dwg.PH - (q[1] + q[3]) / 2 / k) for q in d[0].get_text('words')]
    cols = [(t, x) for t, x, y in words if t in '12345678' and y > dwg.PH - 9]; rows = [(t, y) for t, x, y in words if t in 'ABCD' and x < 9]
    assert len(cols) == 8 and len(rows) == 4 and all(dwg.zone(x, y) == r + c for c, x in cols for r, y in rows)


def test_a_view_asked_for_on_its_own_sheet_keeps_its_viewing_line_on_sheet_1(tmp_path):
    ck, words = draw(tmp_path, strut(), aux_views=False, extra_sheets=[dict(aux_views=True, hide_views=['front', 'top', 'right'])])
    assert [(v['view'], v['sheet'], v['seen_from']) for v in ck['aux_views']] == [('A', 2, 1), ('B', 2, 1)] and problems(ck) == []
    assert words.count('SEE SHEET 2, ZONE ') == 2 and words.count('SEE SHEET 1, ZONE ') == 2


def test_each_view_names_the_zone_its_own_arrows_stand_in(tmp_path):
    """a view from the left end and one from the right end of the part do not send the reader to the same zone."""
    import dwg
    import fitz
    draw(tmp_path, strut(), aux_views=False, extra_sheets=[dict(aux_views=True, hide_views=['front', 'top', 'right'])])
    k = 72 / 25.4
    with fitz.open(tmp_path / 'p.pdf') as d:
        one = [(w[4], (w[0] + w[2]) / 2 / k, dwg.PH - (w[1] + w[3]) / 2 / k) for w in d[0].get_text('words') if w[3] - w[1] > 14]
        two = [' '.join(q[4] for q in d[1].get_text('words') if abs(q[1] - w[1]) < 20 and abs(q[0] - w[0]) < 90) for w in d[1].get_text('words') if w[4] in ('A-A', 'B-B')]
    for name in 'AB':
        at = np.mean([(x, y) for t, x, y in one if t == name and 15 < x < dwg.PW - 15 and y > 90], axis=0)   # the two letters at the line, not the sheet size
        said = next(t for t in two if f'{name}-{name}' in t)
        assert f'SHEET 1, ZONE {dwg.zone(*at)}' in said


def test_no_clear_place_on_sheet_1_repeats_the_parent_view(tmp_path, monkeypatch):
    """the viewing line finds no clear place on sheet 1: nothing of it stays there, and the added sheet shows the parent view too."""
    full(monkeypatch); real = auxview._arrow
    monkeypatch.setattr(auxview, '_arrow', lambda *a, **k: real(*a, **k) and not a[7])
    ck, words = draw(tmp_path, strut(), notes=[])
    assert views(ck) == [('A', [CSK], 2), ('B', [CSK], 2)] and problems(ck) == [] and ', ZONE ' not in words and words.count('2 OF 2') == 1


def test_a_hole_no_view_can_show_gets_a_section(tmp_path):
    """a lug stands over the hole's face: the section runs along the hole and sizes it there."""
    lug = [on_face(Pos(0, 0, 14) * Box(40, 40, 6)), on_face(Pos(-20, 0, 8) * Box(6, 40, 18))]
    ck, words = draw(tmp_path, wedge().cut(on_face(Cylinder(3, 40))).fuse(*lug).solids()[0])
    assert ck['aux_views'] == [] and problems(ck) == [] and 'A-A' in words and words.count('⌀6 ↧20') == 1 and '2 OF 2' in words


def test_an_angled_face_is_drawn_square_with_its_holes_placed_and_its_angle_given(tmp_path):
    """the block with a 45 deg face: the view is lined up square off the face, at the sheet's scale, turned with it, and shows the whole part."""
    import dwg
    keep = {}; real = auxview._paste
    with pytest.MonkeyPatch.context() as m:
        m.setattr(auxview, '_paste', lambda sh, tmp, at: (keep.update(tmp=tmp, at=np.array(at), n=len(sh.items), sh=sh), real(sh, tmp, at)))
        ck, words = draw(tmp_path, wedge().cut(*[on_face(Pos(x, y, 0) * Cylinder(3, 60)) for x in (-12, 12) for y in (-12, 12)]).solids()[0], notes=[], scale=.5)
    v, = ck['aux_views']
    assert (v['of'], v['in_line'], v['scale'], v['callouts']) == ('face', True, '1:2', ['4X ⌀6 ↧30'])
    assert v['direction'] == pytest.approx([.7071, 0, 0.7071], abs=1e-4) and problems(ck) == [] and ck['layout_overlaps'] == []
    assert '45°' in words and '\nVIEW A-A\n' in words
    items = keep['tmp'].items
    got = sorted(it[3] for it in items if it[0] == 'tx' and re.fullmatch(r'(2X )?[\d.]+', it[3]))
    assert got == ['0', '0', '2X 12.7', '2X 13', '2X 36.7', '2X 37']           # 49.5 x 50 face, holes 24 apart: each place is shared by two holes (rule 62b)
    assert {round(it[7]) for it in items if it[0] == 'tx' and it[3] in got} == {45, -45} and all(it[7] == 0 for it in items if it[0] == 'tx' and it[3] not in got)
    edges = np.vstack([it[1] for it in items if it[0] == 'pl' and it[2] == 'vis'])
    w = edges @ np.array([[1, 1], [1, -1]]) / math.sqrt(2)
    assert sorted(np.ptp(w, axis=0)) == pytest.approx([25, .5 * (110 + 60) / math.sqrt(2)], abs=.05)      # every visible edge of the block, not the face alone, and no circle round it
    assert not any(it[0] == 'pl' and it[2] == 'ctr' and np.ptp(np.array(it[1]), axis=0).max() > 12 for it in items)


def test_first_angle_puts_the_view_on_the_other_side(tmp_path):
    p = wedge().cut(on_face(Cylinder(3, 40))).solids()[0]; at = {}; real = auxview._in_line
    with pytest.MonkeyPatch.context() as m:
        m.setattr(auxview, '_in_line', lambda hit, hull, aux, first: at.setdefault(first, (real(hit, hull, aux, first), aux.parent.P(aux.world()), aux.n))[0])
        for k in ('third', 'first'):
            draw(tmp_path, p, projection=k, scale=.5)
    assert set(at) == {True, False}
    assert all(c is None or ((c - q) @ n > 0) != first for first, (c, q, n) in at.items())


def test_a_view_at_its_own_scale_says_so(tmp_path):
    ck, words = draw(tmp_path, wedge().cut(on_face(Cylinder(3, 40))).solids()[0], aux_scale=1.0, scale=.5)
    assert ck['aux_views'][0]['scale'] == '1:1' and '\nVIEW A-A (1:1)\n' in words


def test_no_size_goes_on_a_view_that_does_not_look_straight_at_it(tmp_path):
    import dwg
    for kw in (dict(dims=[('lin', 'iso', (0, 0, 0), (10, 0, 0), 'h', 'below', 'auto', {})]), dict(dims=[('note', 'iso', (0, 0, 0), '⌀6', 10, 10)]),
               dict(details=[dict(parent='iso', label='B', c=(0, 0, 0), r=5, at=(300, 100), scale=2, tags=[1])]), dict(hole_view={'Z': 'front'}),
               dict(extra_sheets=[dict(dims=[('note', 'iso', (0, 0, 0), 'X', 10, 10)])])):
        with pytest.raises(dwg.AngledView):
            draw(tmp_path, strut(), **kw)


def test_a_typed_size_on_the_oval_is_left_off(tmp_path):
    ck, words = draw(tmp_path, strut(), dims=[('note', 'top', at_mouth(), 'TYPED ⌀5.5', 20, 20)])
    assert ('angled_hole_on_oval', 'TYPED ⌀5.5') in problems(ck) and 'TYPED' not in words


def test_a_hole_no_sheet_calls_out_is_listed(tmp_path):
    ck, _ = draw(tmp_path, strut(), aux_views=False)
    assert problems(ck) == [('angled_hole_not_called_out', '4X ⌀5.5 that no main view looks straight at')]
    ck, _ = draw(tmp_path, strut(), aux_views=False, extra_sheets=[dict(aux_views=True)])
    assert problems(ck) == [] and {s for _, _, s in views(ck)} == {2}
    ck, _ = draw(tmp_path, strut(), hole_callouts=False, extra_sheets=[dict(hole_callouts=True)])       # they go where the callouts go
    assert problems(ck) == [] and {s for _, _, s in views(ck)} == {2}
    ck, _ = draw(tmp_path, strut(), hole_text={('ANGLED', 5.5): 'skip'})           # the user's own word
    assert problems(ck) == [] and views(ck) == []


def test_an_angled_cone_with_no_bore_is_listed(tmp_path):
    ck, _ = draw(tmp_path, block(Pos(0, 0, 13) * Rot(0, 25, 0) * Cone(0.5, 8, 14)))
    assert [p for p, _ in problems(ck)] == ['angled_hole_not_called_out'] and 'cone that no main view looks straight at' in problems(ck)[0][1]


def test_place_and_angle_need_a_dimension_or_the_model_note(tmp_path):
    ck, _ = draw(tmp_path, strut(), notes=[])
    assert problems(ck) == []                                                    # the view places the holes, the front view has the angles
    ck, _ = draw(tmp_path, ring(6), notes=[])                                    # a round side has no flat face to place them on
    assert problems(ck) == [('angled_hole_not_located', '3 hole(s) that no main view looks straight at')]


def test_letters_do_not_repeat_a_detail_or_section():
    assert auxview.used_labels([dict(details=[dict(label='A')]), dict(section=dict(label='B-B'))]) == {'A', 'B'}


def test_holes_all_round_share_one_view_that_counts_them(tmp_path):
    ck, _ = draw(tmp_path, ring(16))
    assert views(ck) == [('A', ['8X ⌀6 THRU ALL'], 1)] and problems(ck) == [] and ck['layout_overlaps'] == []      # each goes through both walls of the ring
    ck, _ = draw(tmp_path, ring(6))
    assert [v for v, _, _ in views(ck)] == ['A', 'B', 'C'] and problems(ck) == []


def test_sheet_metal_holes_square_through_an_angled_flange_stay_on_the_flat_pattern(tmp_path):
    import test_unfold as TU
    _, ck = TU._texts(tmp_path, TU.tray(), units='mm', model_units='mm')
    out = next(tmp_path.glob('*.checks.json')); ck = json.load(open(out))
    assert ck['aux_views'] == [] and problems(ck) == []


def test_the_view_shows_every_visible_edge_of_the_whole_part():
    """the same lines a projected view of the whole part has: the far end of the strut with its holes too (the owner, 2027-01-02)."""
    import dwg
    p = strut(); f, hs = auxview.holes(p)[0]; std = {'front': dwg.View(p, 'front', 1.0)}
    groups, *_ = auxview._callouts(f, hs, 'machined', {}); insts = [dict(i) for _, ii in groups for i in ii]
    for i in insts: i['frame'] = f
    aux = auxview._Aux(f, [(t, insts) for t, _ in groups], insts, std); tmp = aux.draw(1.0, 'A', 1.0, 1, True)
    length = lambda ls: sum(np.linalg.norm(np.diff(np.asarray(q)[:, :2], axis=0), axis=1).sum() for q in ls)
    whole = dwg.View(f.solid, 'top', 1.0, threads=[])
    assert length(it[1] for it in tmp.items if it[0] == 'pl' and it[2] == 'vis') == pytest.approx(length(whole.vis), rel=1e-3)
    # the words stand off the whole part, and the location lines leave on the side with no other holes in the way
    from shapely.affinity import affine_transform
    (a, b), (c, d) = aux.M; part_ = affine_transform(aux.body, [a, b, c, d, *(-aux.M @ aux.mid)])
    assert part_.area > 2 * aux.area.area and not any(dwg.text_shape(it).intersects(part_) for it in tmp.items if it[0] == 'tx')
    assert all(np.ptp(np.asarray(it[1]), axis=0).max() < 45 for it in tmp.items if it[0] == 'pl' and it[2] == 'dim')      # the bar is over 150 long


def test_the_label_of_a_view_is_nearer_its_own_view_than_any_other(tmp_path, monkeypatch):
    import dwg
    from shapely.geometry import LineString, box
    from shapely.ops import unary_union
    seen = []; real = auxview._place

    def spy(sh, V, *a):
        n = len(sh.items); ok = real(sh, V, *a); new = sh.items[n:]; label = next(dwg.text_shape(it) for it in new if it[0] == 'tx' and str(it[3]).startswith('VIEW '))
        own = unary_union([dwg.text_shape(it) for it in new if it[0] == 'tx' and not str(it[3]).startswith('VIEW ')] + [LineString(it[1]) for it in new if it[0] == 'pl'])
        seen.append((label.distance(own), min(label.distance(box(*v.bbox())) for v in V.values()))); return ok
    monkeypatch.setattr(auxview, '_place', spy); draw(tmp_path, strut())
    assert len(seen) == 2 and all(near < 9 and far >= auxview.LABEL_ROOM - .1 for near, far in seen)


def arrow(tmp_path, monkeypatch, solid, **kw):
    """[(what _arrow said, the nearest tip to a mouth, is there a centre line, lines or words under the letters, the new items, the parent views)]"""
    import dwg
    from shapely.geometry import box
    out = []; real = auxview._arrow

    def spy(sh, std, keep, mouths, d, label, *a):
        before = dwg.Sheet(); before.items = list(sh.items); n = len(sh.items)
        ok = real(sh, std, keep, mouths, d, label, *a); new = sh.items[n:]
        tips = [it[1] for it in new if it[0] == 'tri']; letters = [box(*dwg._text_box(it)) for it in new if it[0] == 'tx']
        gap = min(np.linalg.norm(v.P(p) - q) for v in std.values() for p, _ in mouths for t in tips for q in t)
        out.append((ok, gap, any(it[0] == 'pl' and it[2] == 'ctr' for it in new), sum(g.intersects(q) for g in part._obstacles(before) for q in letters), new, std))
        return ok
    monkeypatch.setattr(auxview, '_arrow', spy)
    ck, _ = draw(tmp_path, solid, **kw)
    return out, ck


def test_the_viewing_line_has_two_arrows_that_point_the_way_the_view_looks(tmp_path, monkeypatch):
    """as SOLIDWORKS draws it (the owner, 2027-01-02): a line along the face, past both its ends, an arrow at each end, the letter beside each."""
    got, ck = arrow(tmp_path, monkeypatch, strut()); assert len(got) == 2 and problems(ck) == []
    for (ok, gap, centre, under, new, std), v, lab in zip(got, ck['aux_views'], 'AB'):
        assert ok and under == 0 and not centre and [it[3] for it in new if it[0] == 'tx'] == [lab, lab] and all(it[7] == 0 for it in new if it[0] == 'tx')
        (a, b), = [np.array(it[1]) for it in new if it[0] == 'pl' and it[2] == 'view']; legs = [np.array(it[1]) for it in new if it[0] == 'pl' and it[2] == 'thin']
        look = -np.array(v['direction'])[[0, 2]]; look /= np.linalg.norm(look)              # the front view shows X and Z
        assert abs((b - a) @ look) < .01 and np.linalg.norm(b - a) > 40                    # the face is 40 long, at 1:1
        assert sum(it[0] == 'tri' for it in new) == 2 and len(legs) == 2 and all((q[1] - q[0]) @ look / np.linalg.norm(q[1] - q[0]) == pytest.approx(1, abs=1e-4) for q in legs)
        assert all(min(np.linalg.norm(q[0] - p) for p in (a, b)) < 1e-6 for q in legs)


def test_an_arrow_that_cannot_come_near_is_listed(tmp_path, monkeypatch):
    """holes in the floor of a deep pocket: the letter stays off the part, so the arrow can't be near them. No line ties them: no CAD guide draws one."""
    p = Box(110, 60, 70).cut(Pos(0, 0, 15) * Box(80, 40, 40), *[Pos(x, 0, -5) * Rot(0, 25, 0) * Cylinder(3, 120) for x in (-15, 10)]).solids()[0]
    got, ck = arrow(tmp_path, monkeypatch, p)
    (ok, gap, centre, under, *_), = got
    assert not ok and gap > auxview.FAR_TIP and not centre and under == 0 and problems(ck) == [('aux_arrow_not_clear', 'VIEW A')]


def test_a_letter_with_no_clear_place_is_listed(tmp_path, monkeypatch):
    """lines everywhere: the arrow stays near a hole and the checks say its letter is on a line."""
    from shapely.geometry import LineString
    real, lines = auxview._arrow, part._obstacles

    def crowded(*a):
        with monkeypatch.context() as m:
            m.setattr(part, '_obstacles', lambda sh: lines(sh) + [LineString([(0, y), (500, y)]) for y in range(0, 300, 2)])
            return real(*a)
    monkeypatch.setattr(auxview, '_arrow', crowded)
    got, ck = arrow(tmp_path, monkeypatch, strut())
    assert problems(ck) == [('aux_arrow_not_clear', 'VIEW A'), ('aux_arrow_not_clear', 'VIEW B')] and all(g[1] < auxview.FAR_TIP for g in got)


def test_the_arrow_of_a_shared_view_points_at_a_hole_seen_on_the_near_side(tmp_path, monkeypatch):
    """six holes leaning into a round side share one view; the first one is behind the front view, so its arrow would point at nothing."""
    p = Cylinder(40, 40).cut(*[Rot(0, 0, k * 60 + 15) * Pos(40, 0, 0) * Rot(0, 60, 0) * Cylinder(3, 40) for k in range(6)]).solids()[0]
    real = auxview._arrow; seen = []

    def spy(sh, std, keep, mouths, d, label, *a):
        seen.append(any(auxview._whole(v, rim) for v in auxview._lean(std, d) for _, rim in mouths)); return real(sh, std, keep, mouths, d, label, *a)
    monkeypatch.setattr(auxview, '_arrow', spy)
    ck, _ = draw(tmp_path, p, auto_align=False)
    assert [c for _, c, _ in views(ck)] == [['6X ⌀6 ↧20 AT CENTERLINE']] and seen == [True]


def test_the_arrow_goes_to_the_opening_of_a_blind_hole_in_a_round_side(tmp_path, monkeypatch):
    """its only round edge is at the floor; the opening is a saddle."""
    p = Cylinder(40, 30).cut(*[Rot(0, 0, k * 360 / 7 + 15) * Rot(0, 90, 0) * Pos(0, 0, 39) * Cylinder(4, 22) for k in range(7)]).solids()[0]
    real = auxview._arrow; ends = []

    def spy(sh, std, keep, mouths, d, label, *a):
        ends.extend(np.linalg.norm(m[:2]) for m, _ in mouths); return real(sh, std, keep, mouths, d, label, *a)
    monkeypatch.setattr(auxview, '_arrow', spy)
    ck, _ = draw(tmp_path, p, auto_align=False)
    assert ends and all(r > 39 for r in ends) and [c for _, c, _ in views(ck)] == [['7X ⌀8 ↧12']]          # the floor is at 28


def test_an_angle_between_edges_that_lean_off_the_view_is_listed(tmp_path):
    """the block's 45 deg end seen from the right: its edges are not parallel to that view, so an angle there is not the real one."""
    p = wedge(); z = p.bounding_box().min.Z
    legs = lambda view: [('ang', view, (110, 0, 25 - z), (75, 0, 60 - z), (110, 0, 0), {})]
    names = lambda ck: [u['problem'] for u in ck['unclear_dims']]
    ck, _ = draw(tmp_path, p, dims=legs('front'))
    assert 'angle_not_true' not in names(ck)
    ck, _ = draw(tmp_path, p, dims=[('ang', 'right', (110, 0, 25 - z), (75, 50, 60 - z), (110, 50, 25 - z), {})])
    assert 'angle_not_true' in names(ck)


def test_a_weldment_takes_no_size_or_weld_symbol_on_its_trimetric(tmp_path):
    import dwg
    import sheetmetal
    base = dict(pn='W-1', title='FRAME', units='mm', model_units='mm', material='steel', items=[])
    for kw in (dict(dims=[('h', 'iso', (0, 0, 0), (10, 0, 0), 10)]), dict(welds=[dict(view='iso', at=(0, 0, 0), ref=(10, 10), kind='fillet', size=('z', 3))])):
        with pytest.raises(dwg.AngledView):
            sheetmetal.make_weldment(dict(base, **kw), str(tmp_path / 'w.pdf'))


def test_the_place_where_an_angled_face_starts_is_given_once(tmp_path):
    """its angle alone does not place it: one ordinate to the end that sits on the part's outer edge."""
    sk = Polyline((0, 0), (110, 0), (110, 25), (75, 60), (0, 60), (0, 0)); p = extrude(Plane.XZ * make_face(sk), -50)
    p = p.cut(Pos(92.5, 25, 42.5) * Rot(0, 45, 0) * Cylinder(4, 40)).solids()[0]
    rows = draw(tmp_path, p)[1].split('\n')
    assert rows.count('75') == 1 and '35' not in rows
    c = lambda x, z: (x - 55, 0, z)                      # the engine centres the part in X and Y
    typed = draw(tmp_path, p, dims=[('lin', 'front', c(110, 0), c(110, 25), 'v', 'right')])[1].split('\n')
    assert '25' in typed and '75' not in typed       # the other end already gives it


def test_a_ring_groove_is_called_out_where_it_is_cut(tmp_path):
    p = (Cylinder(20, 20) - Pos(0, 0, 6) * (Cylinder(10, 8) - Cylinder(6, 8))).solids()[0]
    ck, words = draw(tmp_path, p)
    assert '⌀20 ↧8' in words and not [q for q in ck['drafting_warnings'] if 'hole' in q['problem']]
