"""Round posts, outside diameters and the chamfer round their end are sized, each once (DRAWING-RULES 49a, 50b; the owner, 2026-12-30:
"what are these other features not annotated?")."""
import json
import math
import os
import sys

import pytest
from build123d import Align, Axis, Box, Cylinder, Pos, Rot, chamfer, export_step

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'drawing'))
import part  # noqa: E402
import posts  # noqa: E402

UP = (Align.CENTER, Align.CENTER, Align.MIN)


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAWING_INITIALS', 'TP')

    def go(body, **kw):
        step = str(tmp_path / 'p.step'); export_step(body.solids()[0], step); seen = []
        keep = part._part_sheet

        def spy(*a, **k):
            r = keep(*a, **k); seen.append(r); return r
        monkeypatch.setattr(part, '_part_sheet', spy)
        part.make_part(dict(dict(file=step, pn='P-1', title='SAMPLE', material='STEEL', process='turned, milled', process_confirmed=True), **kw), str(tmp_path / 'p.pdf'))
        words = [str(it[3]) for sh, *_ in seen for it in sh.items if it[0] == 'tx']
        return words, json.load(open(tmp_path / 'p.checks.json')), seen
    return go


def hub():
    b = Box(80, 50, 12, align=UP) + Pos(0, 0, 12) * Cylinder(15, 20, align=UP)
    return chamfer(b.edges().sort_by(Axis.Z)[-1], 1.5)


def callout_view(sh, V, words, r):
    """the view on whose circle (radius r, about the view's own middle) the leader of this callout ends."""
    for vn in ('top', 'bottom', 'right', 'left', 'front', 'back'):
        if vn not in V: continue
        v = V[vn]; x0, y0, x1, y1 = v.bbox(); c = ((x0 + x1) / 2, (y0 + y1) / 2)
        if any(str(it[3]) == words for it in sh.items if it[0] == 'tx') and any(
                abs(math.hypot(p[0] - c[0], p[1] - c[1]) - r * v.scale) < .2 and len(it[1]) in (2, 3) for it in sh.items if it[0] == 'pl' for p in (it[1][0], it[1][-1])):
            return vn
    return None


def shaft():
    s = Cylinder(20, 30, align=UP) + Pos(0, 0, 30) * Cylinder(12, 40, align=UP)
    return Rot(0, 90, 0) * chamfer(s.edges().sort_by(Axis.Z)[-1], 1)


def test_a_post_its_chamfer_and_both_its_ends_are_sized(make):
    words, ck, seen = make(hub())
    assert words.count('⌀30') == 1 and words.count('1.5 X 45°') == 1
    assert {'12', '32'} <= set(words) and ck['sizes_missing'] == []
    sh, V, *_ = seen[0]
    assert callout_view(sh, V, '⌀30', 15) == 'top'      # on the circle, never in a side view (the owner, 2027-01-01)


def test_the_place_where_a_chamfer_ends_is_no_size_of_its_own(make):
    words, *_ = make(hub())
    assert '26.5' not in words      # the left end of the top edge


def test_a_turned_shaft_says_its_largest_diameter_once(make):
    words, ck, _ = make(shaft())
    assert words.count('⌀40') == 1 and words.count('⌀24') == 1 and '40' not in words and '20' not in words
    assert {'0', '30', '70'} <= set(words) and ck['sizes_missing'] == [] and ck['drafting_warnings'] == []


def test_equal_posts_are_counted_and_placed(make):
    b = Box(100, 60, 8, align=UP)
    for x in (-35, 35):
        for y in (-20, 20): b += Pos(x, y, 8) * Cylinder(5, 12, align=UP)
    words, ck, _ = make(b)
    assert '4X ⌀10' in words and {'15', '85', '10', '50', '8', '20'} <= {w.split('X ')[-1] for w in words} and ck['sizes_missing'] == []


def test_a_post_down_in_a_pocket_is_sized_where_it_shows(make):
    b = Box(80, 60, 30, align=UP) - Pos(0, 0, 10) * Box(60, 40, 20, align=UP) + Pos(0, 0, 10) * Cylinder(8, 12, align=UP)
    words, ck, _ = make(b)
    assert '⌀16' in words and not any('outside diameter' in m['text'] for m in ck['sizes_missing'])


def test_a_size_the_engineer_typed_is_not_said_twice(make):
    words, *_ = make(hub(), dims=[('note', 'front', (15, 0, 20), '⌀30 h7', 20, 10)])
    assert '⌀30 h7' in words and '⌀30' not in words


def test_a_post_only_the_view_from_below_shows_gets_that_view(make):
    b = Box(80, 60, 30, align=UP) - Pos(0, 0, 10) * Box(60, 40, 20, align=UP) + Pos(0, 0, 10) * Cylinder(8, 12, align=UP)
    words, ck, seen = make(Rot(180, 0, 0) * b)      # open at the bottom
    assert '⌀16' in words and not any('outside diameter' in m['text'] for m in ck['sizes_missing'])
    assert any('bottom' in V and any(it[0] == 'tx' and it[3] == '⌀16' for it in sh.items) for sh, V, *_ in seen)


def neck():
    return Cylinder(20, 20, align=UP) + Pos(0, 0, 20) * Cylinder(12, 20, align=UP) + Pos(0, 0, 40) * Cylinder(20, 20, align=UP)


def test_two_lands_on_one_axis_are_one_circle_and_a_neck_no_end_view_shows_holds_the_drawing(make):
    words, ck, _ = make(neck())
    assert words.count('⌀40') == 1 and '2X ⌀40' not in words and '⌀24' not in words      # never in the side view instead
    assert [m['text'] for m in ck['sizes_missing'] if 'diameter' in m['text']] == ['⌀24 outside diameter has no dimension: no view shows its full circle; add a section across it']
    assert any('outside diameter' in i['text'] for i in ck['open_items'])


def test_a_section_across_the_neck_gives_its_diameter(make):
    words, ck, _ = make(neck(), section=dict(slot='top', origin=(0, 0, 30), label='A-A'))
    assert '⌀24' in words and not any('diameter' in m['text'] for m in ck['sizes_missing'])


def test_two_half_cylinders_are_one_post(monkeypatch):
    import numpy as np
    import feat
    half = dict(concave=False, kind='cyl', axis='Z', d=np.array([0, 0, 1.]), base=np.zeros(3), r=5.0, t0=0.0, t1=9.0, span=math.pi, face=None, half=None, ends=None)
    monkeypatch.setattr(feat, 'cyl_faces', lambda s: [dict(half), dict(half)])
    assert len(posts.posts(None)) == 1
    monkeypatch.setattr(feat, 'cyl_faces', lambda s: [dict(half)])
    assert posts.posts(None) == []      # a rounded edge is a radius (rule 54)
