"""Centres of open round cuts and slot ends (DRAWING-RULES 50b, 65), views from below and behind (65), engraved text (50d) and
balloon leaders that run over another balloon (27)."""
import os
import sys

import numpy as np
import pytest
from build123d import Align, Box, Cylinder, Pos, SlotOverall, Text, export_step, extrude

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import asm  # noqa: E402
import dwg  # noqa: E402
import feat  # noqa: E402
import part  # noqa: E402

UP = (Align.CENTER, Align.CENTER, Align.MIN)
BLOCK = Box(100, 60, 20, align=UP)


@pytest.fixture
def draw(tmp_path, monkeypatch):
    """build a part drawing: (checks, {view: ordinate values}, all printed words)."""
    def go(solid, **kw):
        f = str(tmp_path / 'p.step'); export_step(solid.solids()[0], f); got = {}; words = []
        ordinate, txt = part.ordinate, dwg.Sheet.txt

        def spy(sh, pts, axis, datum, at, values, *a, **k):
            v = min((v for n, v in sh.anch['view'].items() if n != 'iso'), key=lambda v: np.hypot(*(np.mean(pts, 0) - (v.cx, v.cy))))
            got[v.name, axis] = [str(x) for x in values]
            return ordinate(sh, pts, axis, datum, at, values, *a, **k)
        monkeypatch.setattr(part, 'ordinate', spy)
        monkeypatch.setattr(dwg.Sheet, 'txt', lambda s, x, y, t, *a, **k: (words.append(str(t)), txt(s, x, y, t, *a, **k))[1])
        spec = dict(file=f, pn='P-1', title='PLATE', material='6061', process='milled', process_confirmed=True, units='mm', **kw)
        part.make_part(spec, str(tmp_path / 'p.pdf'))
        monkeypatch.undo(); monkeypatch.setenv('DRAWING_INITIALS', 'TP')
        return spec['_checks'], got, words
    yield go
    feat.TEXT[:] = []


def test_a_bore_open_to_one_side_gets_its_centre_both_ways(draw):
    ck, got, words = draw(BLOCK - Pos(-20, 25, 0) * Cylinder(12, 20, align=UP))
    assert '30' in got['top', 'x'] and '55' in got['top', 'y'] and 'R12' in words
    assert ck['sizes_missing'] == []


def test_a_slot_gets_the_centres_of_its_ends(draw):
    ck, got, words = draw(BLOCK - Pos(10, 5, 0) * extrude(SlotOverall(40, 12), 20))
    assert got['top', 'x'] == ['0', '46', '74'] and got['top', 'y'] == ['0', '35'] and '2X R6' in words
    assert ck['sizes_missing'] == []                                            # its sides follow from the centre line and R6


def test_an_open_bore_nobody_places_is_listed(draw):
    ck, _, _ = draw(BLOCK - Pos(-20, 25, 0) * Cylinder(12, 20, align=UP), hole_callouts=False)
    assert [(m['axis'], m['from_low_side']) for m in ck['sizes_missing'] if 'open bore' in m['text']] == [('X', '30'), ('Y', '55')]


def test_open_bores_are_told_from_slots_and_corners():
    arcs = lambda s: [round(min(r['segs']), 1) for r in feat.open_bores(feat.analyze(s.solids()[0])[1])]
    assert arcs(BLOCK - Pos(-20, 25, 0) * Cylinder(12, 20, align=UP)) == [12.0]
    assert arcs(BLOCK - Pos(10, 5, 0) * extrude(SlotOverall(40, 12), 20)) == []
    assert arcs(BLOCK - Pos(0, 30, 0) * extrude(SlotOverall(40, 12, rotation=90), 20)) == [6.0]      # a U cut from the edge
    from build123d import Axis, fillet
    assert arcs(fillet(BLOCK.edges().filter_by(Axis.Z), 5)) == []


def test_a_view_from_below_measures_from_the_same_edges_as_the_top_view(draw):
    s = BLOCK - Pos(20, -18, 0) * Cylinder(5, 8, align=UP)
    ck, got, _ = draw(s, views=['front', 'top', 'right', 'bottom'])
    assert got['bottom', 'x'] == ['0', '70'] and got['bottom', 'y'] == ['0', '12']      # 12 from the front edge, not 48 from the back one
    assert ck['ok']


@pytest.mark.parametrize('view, corner', [('front', ('umin', 'vmin')), ('top', ('umin', 'vmin')), ('right', ('umin', 'vmin')),
                                          ('back', ('umax', 'vmin')), ('left', ('umax', 'vmin')), ('bottom', ('umin', 'vmax'))])
def test_the_zero_corner_of_each_view(view, corner):
    v = dwg.View(BLOCK, view, 1.0)
    assert part.zero_corner(v) == pytest.approx([getattr(v, c) for c in corner])


def _marked(depth=.5):
    if depth > 0:
        return BLOCK - Pos(0, 0, 20 - depth) * extrude(Text('SPARK', font_size=16), depth + 1)
    return (BLOCK + Pos(0, 0, 19.9) * extrude(Text('I', font_size=16), .1 - depth)).solids()[0]


BOX = ((-40, -10, 19), (40, 10, 21))


@pytest.mark.parametrize('depth, word, note', [(.5, 'SPARK', 'TEXT "SPARK" 0.5 DEEP'), (-.8, 'I', 'TEXT "I" 0.8 HIGH')])
def test_engraved_text_is_one_note(draw, depth, word, note):
    ck, _, words = draw(_marked(depth), engraved=[dict(text=word, box=BOX)])
    assert [w for w in words if w.startswith('TEXT "')] == [note]
    assert [m['text'] for m in ck['sizes_missing']] == ([] if depth > 0 else ['face at Z = 20 from the low side has no dimension'])      # the plate under raised letters
    assert ck['radii_not_shown'] == [] and not [w for w in words if w.startswith('R') and w[1:2].isdigit()]
    assert [(t['view'], t['raised']) for t in ck['engraved_text']] == [('top', depth < 0)] and ck['engraved_text_problems'] == []


def test_engraved_text_that_is_not_there_is_an_open_item(draw):
    ck, _, words = draw(BLOCK, engraved=[dict(text='SPARK', box=BOX)])
    assert ck['engraved_text_problems'] == ['text "SPARK": no letter faces of the model lie in its box']
    assert not ck['ready'] and not [w for w in words if 'SPARK' in w]
    with pytest.raises(ValueError, match='50d'):
        draw(BLOCK, engraved=[dict(text='SPARK')])


def test_a_leader_over_another_balloon_is_cleared_or_counted():
    out = [(1, np.array([0., 40.]), np.array([0., 0.])), (2, np.array([0., 20.]), np.array([10., 0.]))]
    C, A = ([o[k] for o in out] for k in (1, 2))
    assert asm.over_balloons(C, A) == [(0, 1)]
    log = asm.BalloonLog(); log.view('V'); log.add(out, 4.0)
    assert log.cur['leaders_over'] == 1
    new = asm._clear_leaders(out, 4.0)
    assert [n[0] for n in new] == [1, 2] and asm.over_balloons([n[1] for n in new], A) == []
    assert np.linalg.norm(new[0][1] - new[1][1]) >= 8.5
    boxed = asm._clear_leaders(out, 4.0, (-4.5, 0, 4.5, 45))      # no room to step aside: they stay, and are counted
    log.view('W'); log.add(boxed, 4.0)
    assert log.cur['leaders_over'] == len(asm.over_balloons([n[1] for n in boxed], A))
