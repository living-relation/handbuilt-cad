"""Every ordinate's line runs to the feature it places (DRAWING-RULES 62a). The owner, 2026-12-24, on the sample panel: "Why do all of
these dimension lines go nowhere how am I supposed to tell what they are dimensioning?" It stops at the first one and its value counts the rest (62b). """
import os
import sys

import numpy as np
import pytest
from shapely.geometry import LineString, box as box_
from build123d import (Box, Circle, Cylinder, Polyline, Pos, Rectangle, RectangleRounded, SlotOverall, extrude, export_step, make_face)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import cutouts as CO
import dwg
import part
import sheetmetal as SM
from dwg import Sheet, View, beside, break_at_text, ext_runs, ordinate


@pytest.fixture(autouse=True)
def _mm():
    SM.set_units('mm')


def blank(*tools, outline=None):
    """a flat blank 200 x 100 with its bottom-left at 0,0, and openings cut out of it."""
    f = extrude(outline or Pos(100, 50) * Rectangle(200, 100), 1.5)
    for t in tools:
        f -= Pos(0, 0, -5) * extrude(t, 10)
    return f.solids()[0]


def plan(flat, bends=(), s=1.0):
    """({text: row} across, {text: row} up, the blank's drawn lines in mm from 0,0)"""
    V = View(flat, 'top', s); bb = flat.bounding_box(); got = SM.flat_ordinates(CO.top(flat), bb, list(bends), V, s)
    V.place(0, 0); o = V.P((bb.min.X, bb.min.Y, bb.max.Z))
    return [{r['text']: r for r in k} for k in got], [(p - o) / s for p in V.drawn_lines()]


HOLE = lambda x, y, d=5: Pos(x, y) * Circle(d / 2)


def test_every_line_starts_on_its_feature():
    ell = Pos(150, 30) * make_face(Polyline((-14, -10), (14, -10), (14, 0), (0, 0), (0, 12), (-14, 12), close=True))
    tools = HOLE(10, 10), HOLE(10, 90), Pos(40, 70) * SlotOverall(24, 7), Pos(90, 60) * RectangleRounded(36, 40, 3), ell
    (X, Y), lines = plan(blank(*tools)); P = np.vstack(lines); centres = [(10, 10), (10, 90), (31.5, 70), (48.5, 70)]      # a slot: its two radius centres (rule 53)
    assert set(X) == {'0', '10', '31.5', '48.5', '72', '108', '136', '150', '164', '200'}
    assert set(Y) == {'0', '10', '90', '70', '40', '80', '20', '30', '42', '100'}
    for k, rows in enumerate((X, Y)):
        for r in rows.values():
            at = np.array([r['v'], r['q']] if k == 0 else [r['q'], r['v']])
            assert min(np.linalg.norm(np.array(c) - at) for c in centres) < 1e-6 if r['centre'] else np.linalg.norm(P - at, axis=1).min() < 1e-6, r


def test_a_line_stops_at_the_first_feature_and_its_value_counts_the_rest():
    """the owner, 2026-12-26: "Stop the extension line at the first primary feature you're marking. If there's another one further
    down that it applies to, add Xn for the total number of features that dim applies to ... Don't connect them with the line."
    The count goes first, as SolidWorks prints it (the owner, the same night)."""
    (X, Y), _ = plan(blank(*(HOLE(x, y) for x in (10, 150) for y in (10, 90)), Pos(80, 50) * SlotOverall(30, 8), HOLE(69, 80)))      # the slot's radius centres: X 69 and 91 (rule 53)
    assert X['10']['q'] == pytest.approx(10) and X['150']['q'] == pytest.approx(10) and Y['10']['q'] == pytest.approx(10) and all(r['centre'] for r in (X['10'], Y['90']))
    assert [X[t]['n'] for t in ('0', '10', '150', '200')] == [1, 2, 2, 1] and Y['90']['n'] == 2
    assert Y['50']['n'] == 1 and X['91']['n'] == 1 and X['69']['n'] == 2 and X['69']['q'] == pytest.approx(80 if X['69']['far'] else 50)      # a slot is one feature, its two radius centres at one height too; a slot and a hole on one line are two
    assert dwg.counted(2, '60') == '2X 60' and dwg.counted(1, '60') == '60' and dwg.counted(4, '⌀5 THRU') == '4X ⌀5 THRU'


def test_a_far_side_line_stops_at_the_first_feature_from_that_side():
    (X, Y), _ = plan(blank(HOLE(100, 20), HOLE(100, 90), HOLE(100, 96), Pos(100, 8) * Rectangle(60, 8), Pos(100, 50) * Rectangle(60, 30)))
    assert X['100']['far'] == 1 and X['100']['q'] == pytest.approx(96) and X['100']['n'] == 3      # the three holes; the cut-outs are placed by their sides


def test_the_flat_pattern_prints_the_count_on_the_value(tmp_path):
    flat = blank(*(HOLE(x, y) for x in (10, 150) for y in (10, 90)))
    sh = Sheet(); SM.flat_pattern_sheet(sh, flat, [], '16 GA', 1.5, dict(pn='P-1', title='PLATE', material='CRS', drawn='DG'), 1, 1, {})
    words = [str(it[3]) for it in sh.items if it[0] == 'tx']; assert {'2X 10', '2X 150', '2X 90', '0', '200', '100'} <= set(words) and '10' not in words


def test_a_place_goes_on_the_far_side_only_when_its_line_is_clearer_there():
    (X, Y), _ = plan(blank(HOLE(185, 60), Pos(90, 60) * Rectangle(40, 60), HOLE(20, 30), HOLE(90, 96, 3)))
    assert Y['60']['far'] == 1 and Y['30']['far'] == 0 and X['20']['far'] == 0 and X['90']['far'] == 1
    assert not any(r['far'] for q in (X, Y) for t, r in q.items() if t in ('0', '200', '100'))       # the 0 lines and the overall sizes stay by the 0,0 corner


def test_every_place_reads_below_or_left_however_far_its_line_runs():
    """the owner, 2027-01-01, on a flat pattern whose hole near the right edge read on the right and whose bend line read on top:
    "All position dims should be on the same side of the view where possible"."""
    bend = dict(id='B1', p0=(120., 0.), p1=(120., 100.)), dict(id='B2', p0=(0., 70.), p1=(200., 70.))
    (X, Y), _ = plan(blank(HOLE(185, 60), HOLE(20, 30), HOLE(150, 95)), bend)
    assert not any(r['far'] for q in (X, Y) for r in q.values())
    assert Y['60']['q'] == pytest.approx(185) and X['150']['q'] == pytest.approx(95)      # each line still runs to its hole
    assert X['120']['q'] == pytest.approx(0) and Y['70']['q'] == pytest.approx(0)       # a bend line's place starts at its near end


def test_a_bend_line_is_dashed_its_place_below_and_its_tag_at_the_other_end():
    """the owner, 2027-01-01: "Bend lines must be dashed", and a bend line's place reads with every other place."""
    flat = blank(HOLE(20, 30)); bends = [dict(id='B1', p0=(120., 0.), p1=(120., 100.), angle=90, dir='up'), dict(id='B2', p0=(0., 70.), p1=(200., 70.), angle=90, dir='up')]
    for units in ('mm', 'in'):
        SM.set_units(units); sh = Sheet()
        got = SM.flat_pattern_sheet(sh, flat, bends, SM.gauge('steel', 16), 1.5, dict(pn='P-1', title='PLATE', material='CRS', drawn='DG'), 1, 1, {})
        x0, y0, x1, y1 = got['view'].bbox()
        dashed = [it for it in sh.items if it[0] == 'pl' and it[2] == 'bend']; assert len(dashed) == 2 and dwg.STY['bend'][1] and got['bend_line_style'] == 'dashed'
        tx = {str(it[3]): it for it in sh.items if it[0] == 'tx'}; f = 25.4 if units == 'in' else 1.
        place = lambda v: next(it for t, it in tx.items() if t.replace('.', '', 1).isdigit() and abs(float(t) * f - v) < .2)      # the value alone, no name (rule 51)
        assert place(120)[2] < y0 and place(70)[1] < x0                       # its place: below, and on the left
        assert tx['B1'][2] > y1 and tx['B2'][1] > x1                               # its tag: at the top end, and at the right end
        assert any('BEND LINES ARE BEND CENTER LINES (THIN DASHED)' in t for t in tx) or any('THIN DASHED' in str(n) for n in got.get('notes', []))
    SM.set_units('mm')


def test_close_places_of_a_flat_pattern_are_jogged_well_apart():
    """with every place on the same two sides, places a millimetre or two apart bunch (found on the sheet metal sample: 3, 2.94 and
    2.8392 stood line on line). The owner, 2027-01-01, on their first jogs: "Use additional jog in the jogged dim lines": the
    values of such a group stand 2.5 text heights apart, centred on where they belong, each line with two bends and a straight
    end at its value; a value with room stays in line."""
    flat = blank(HOLE(20, 50, 1), HOLE(60, 51.5, 1), HOLE(100, 54, 1), HOLE(140, 20, 1)); sh = Sheet()
    got = SM.flat_pattern_sheet(sh, flat, [], SM.gauge('steel', 16), 1.5, dict(pn='P-1', title='PLATE', material='CRS', drawn='DG'), 1, 1, dict(flat_scale=1.0))
    near, apart = SM.VALUE_JOG; assert near >= 1.6 and apart >= 2.5
    tx = {str(it[3]): it for it in sh.items if it[0] == 'tx'}; ys = [tx[t][2] for t in ('50', '51.5', '54')]; y0 = got['view'].bbox()[1]
    assert ys[1] - ys[0] == pytest.approx(2.4 * apart) and ys[2] - ys[1] == pytest.approx(2.4 * apart)
    assert sum(ys) / 3 == pytest.approx(y0 + (50 + 51.5 + 54) / 3, abs=.01)                  # centred: the lowest goes down, the highest up
    assert tx['20'][2] == pytest.approx(y0 + 20, abs=.01)                                    # room enough: in line, no jog
    ends = lambda y: [it[1] for it in sh.ord_runs if it[0] == 'pl' and abs(it[1][-1][1] - y) < 1e-6 and it[1][-1][0] < tx['50'][1] + 1]
    for y in ys:                                                                             # straight, slope, straight end
        (q,) = ends(y); assert len(q) == 4 and q[0][1] == q[1][1] and q[2][1] == q[3][1] == y and abs(q[2][1] - q[1][1]) <= abs(q[2][0] - q[1][0]) + 1e-6
    (q,) = ends(tx['20'][2]); assert len({round(z[1], 6) for z in q}) == 1
    assert dwg.spread([0, 1, 2, 30], 3.84, 6) == pytest.approx([0, 6, 12, 30])              # the 0 at the datum never goes below its place


def test_close_places_stand_apart_on_every_view():
    """the owner, 2027-01-02, an arrow from the spread values of a flat pattern to a crowded "3 / 2.94 / 2.8392"."""
    want = dwg.spread([50, 51.5, 54, 90], 2.5 * 1.6, 2.5 * 2.5); assert want[3] == 90 and min(np.diff(want[:3])) == pytest.approx(6.25)
    sh = Sheet(); put = ordinate(sh, [(20, y) for y in (50, 51.5, 54, 90)], 'y', None, 10, ['a', 'b', 'c', 'd'], h=2.5); assert put == pytest.approx(want)
    import partdims
    sh = Sheet(); partdims.ord_group(sh, lambda p: np.array(p[:2], float), lambda p: np.array(p[:2], float), (20, 0, 60, 100), 'v', 'left', (20, 0, 0), [((20, y, 0), '') for y in (50, 51.5, 54, 90)], {})
    assert [it[2] for it in sh.items if it[0] == 'tx'] == pytest.approx(dwg.spread([0, 50, 51.5, 54, 90], 2.5 * 1.6, 2.5 * 2.5))
    assert all(it[1][:, 0].max() <= 19.5 and it[1][1][0] <= 20 for it in sh.items if it[0] == 'pl')      # no slope reaches into the view


def test_a_notch_is_reached_not_the_edge_under_it():
    out = make_face(Polyline((0, 0), (200, 0), (200, 100), (120, 100), (120, 80), (100, 80), (100, 100), (0, 100), close=True))
    (X, Y), _ = plan(blank(outline=out)); assert X['100']['q'] == pytest.approx(80) and X['100']['far'] == 0 and Y['80']['q'] >= 100      # from below, like every place


def test_a_line_never_lies_on_an_edge():
    edge = [np.array([[5., 10.], [5., 30.]]), np.array([[0., 40.], [10., 40.]])]
    assert beside(edge, 0, 5, .3) == [(10, 30)]                                   # the level edge only crosses it
    assert ext_runs(edge, 0, 5, 50, 0) == [(50, 31), (9, 0)] and ext_runs(edge, 0, 5, 0, 50) == [(0, 9), (31, 50)]
    assert ext_runs(edge, 0, 5, 30, 0) == [(9, 0)] and ext_runs([], 0, 5, 30, 0) == [(30, 0)]


def test_a_line_starts_on_a_centre_and_off_an_edge():
    sh = Sheet(); ordinate(sh, [(10, 50), (30, 50)], 'x', None, 0, ['10', '30'], centers={0})
    a, b = [it[1] for it in sh.items if it[0] == 'pl']; assert tuple(a[0]) == (10, 50) and tuple(b[0]) == (30, 50 - dwg.EXT_GAP) and a[-1][1] == .5


def test_a_line_stops_at_words_in_its_way():
    sh = Sheet(); ordinate(sh, [(10, 50)], 'x', None, 0, ['10'], centers={0}); sh.txt(10, 25, 'SLOT', h=2.5); sh.line((0, 25), (20, 25), 'vis'); break_at_text(sh)
    mine = [it[1] for it in sh.items if it[0] == 'pl' and it[2] == 'dim']; assert len(mine) == 2 and min(p[:, 1].min() for p in mine) == .5 and not any(p[:, 1].min() < 25 < p[:, 1].max() for p in mine)
    assert sh.items[3][2] == 'vis' and len(sh.items) == 5                          # the others keep their place in the list (the frame is found by it)


def test_a_callout_moves_before_a_line_is_broken():
    """the words fit beside the lines on three lines, over the slot's own side, with the leader bent back to it."""
    runs = [((x, 100), (x, 0)) for x in (90, 139, 152, 175)] + [((60, 36), (60, 0)), ((74, 24), (74, 0)), ((0, 24), (74, 24)), ((0, 14), (60, 14)), ((0, 10), (140, 10)), ((120, 30), (200, 30)), ((120, 30), (120, 0))]; box = (0, 0, 200, 100); slot = [np.array([117.6, 32.4])]
    one = 'SLOT 7 X 28 OVERALL THRU\n45° TO HORIZONTAL'; three = one.replace(' OVERALL', '\nOVERALL')
    edge = [((0, 0), (200, 0)), ((200, 0), (200, 100)), ((200, 100), (0, 100)), ((0, 100), (0, 0))]; walls = [box_(54, 48, 90, 88)]
    find = lambda t, **kw: SM._callout_spot(slot, 0, t, (14, 12), box, [], [], soft=runs, outline=edge, openings=walls, taken=[box_(-60, -60, 300, 160).difference(box_(*box)), box_(0, 0, 103, 46)], clear_only=True, **kw)      # no room off the part, nor below the square cutout
    assert find(one) is None and find(three) is None and find(one, back=True) is None
    tip, off = find(three, back=True); words = SM._callout_box(tip, off, three, 2.5); lead = SM._callout_lead(tip, off, 0)
    assert len(off) == 3 and not any(LineString(q).intersects(words) for q in runs) and words.within(box_(90, 45, 139, 100)) and not lead.intersects(walls[0])
    assert SM._side((3, 4)) == 1 and SM._side((-3, 4)) == -1 and SM._side((-3, 4, 1)) == 1


def test_a_bends_tag_sits_between_two_lines_not_on_one():
    assert SM._clear_place(5, [0, 10], 2) == 5 and SM._clear_place(9.5, [0, 10], 2) == 8 and SM._clear_place(1, [0, 3.8, 20], 2) == pytest.approx(1.9) and SM._clear_place(1, [0, 3, 20], 2) == -2


def test_a_machined_plate_shows_both_holes_on_a_line(tmp_path, monkeypatch):
    b = Box(120, 70, 20)
    for x in (-45, 45):
        for y in (-20, 20):
            b -= Pos(x, y, 0) * Cylinder(4, 40)
    export_step(b.solids()[0], str(tmp_path / 'p.step')); got = []
    monkeypatch.setattr(part, 'ordinate', lambda sh, pts, axis, base, at, vals, **kw: (got.append((axis, np.array(pts), vals, kw)), ordinate(sh, pts, axis, base, at, vals, **kw))[1])
    part.make_part(dict(file=str(tmp_path / 'p.step'), pn='P-1', title='BLOCK', process='cnc_mill', process_confirmed=True, model_units='mm', material='6061-T6', drawn='DG'), str(tmp_path / 'p.pdf'))
    across = next(g for g in got if g[0] == 'x' and '2X 15' in g[2]); i, j = across[2].index('2X 15'), across[2].index('0')
    s = (across[1][i][0] - across[1][j][0]) / 15; assert (across[1][i][1] - across[1][j][1]) / s == pytest.approx(15) and i in across[3]['centers'] and j not in across[3]['centers']      # it stops at the first hole
    assert {'0', '2X 15', '2X 105'} <= set(across[2]) and {'0', '2X 15', '2X 55'} <= set(next(g for g in got if g[0] == 'y' and '2X 55' in g[2])[2])


def test_a_slot_on_a_machined_plate_is_one_feature(tmp_path, monkeypatch):
    b = Box(120, 70, 20) - Pos(0, 10, 0) * extrude(SlotOverall(36, 10), 20, both=True) - Pos(-45, 10, 0) * Cylinder(4, 40)
    export_step(b.solids()[0], str(tmp_path / 'p.step')); got = []
    monkeypatch.setattr(part, 'ordinate', lambda sh, pts, axis, base, at, vals, **kw: (got.append((axis, vals)), ordinate(sh, pts, axis, base, at, vals, **kw))[1])
    part.make_part(dict(file=str(tmp_path / 'p.step'), pn='P-1', title='BLOCK', process='cnc_mill', process_confirmed=True, model_units='mm', material='6061-T6', drawn='DG'), str(tmp_path / 'p.pdf'))
    up = next(v for a, v in got if a == 'y' and any('45' in t for t in v)); assert '2X 45' in up      # the hole and the slot; never 3X for the slot's two radius centres
    assert not any(t.startswith(('2X', '3X')) for a, v in got if a == 'x' for t in v)
