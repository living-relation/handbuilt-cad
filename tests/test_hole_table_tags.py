"""Each hole table tag reads as its own feature's (DRAWING-RULES 52). On ST185-FB-101 rev AE the tags of one row of hex holes stood
past the trough's edge, by the slots there, and the drawing read READY; the part here has the same rows at the same distances."""
import json
import os
import sys

import numpy as np
import pytest
from shapely.geometry import LineString, Point, box

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "drawing"))
import dwg  # noqa: E402
import gate  # noqa: E402
import part  # noqa: E402
import partdims  # noqa: E402
import tabletags  # noqa: E402

XS = [-27, -9, 9, 27]
D_LOW, D_UP, SLOT_Y = -12.5, 0.0, 29.55      # the trough's two hex rows and the slots behind it, as far apart as on FB-101


@pytest.fixture(scope='module')
def step(tmp_path_factory):
    from build123d import Align, Box, BuildPart, BuildSketch, Locations, Mode, Plane, RegularPolygon, export_step, extrude
    up = (Align.CENTER, Align.CENTER, Align.MIN)
    with BuildPart() as b:
        Box(150, 110, 10, align=up)
        with Locations((0, -6.25, 5.65)):
            Box(110, 26.2, 10, align=up, mode=Mode.SUBTRACT)
        with Locations(*[(x, SLOT_Y, 0) for x in XS]):
            Box(14.8, 20, 10, align=up, mode=Mode.SUBTRACT)
        with BuildSketch(Plane.XY):
            with Locations(*[(x, y) for x in XS for y in (D_LOW, D_UP)]):
                RegularPolygon(4.4, 6, major_radius=False, rotation=30)
        extrude(amount=10, mode=Mode.SUBTRACT)
    f = str(tmp_path_factory.mktemp('tags') / 'trough.step')
    export_step(b.part, f)
    return f


def rows(up=(0, 0), first=8):
    """the slots B, the low hex row D1 .. and the upper one (D8 .. on the real part), its tags `up` page mm off their holes."""
    return ([(f'B{k + 1}', (x, SLOT_Y, 10), (0, 0)) for k, x in enumerate(XS)] + [(f'D{k + 1}', (x, D_LOW, 5.65), (0, 0)) for k, x in enumerate(XS)]
            + [(f'D{k + first}', (x, D_UP, 5.65), up) for k, x in enumerate(XS)])


def draw(tmp_path, monkeypatch, step, rs, dims=(), **o):
    """(sheet, checks report) of the part with that table at 1:2."""
    got, real = [], part.render
    monkeypatch.setattr(part, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    out = str(tmp_path / 'o.pdf')
    size = {'A': '⌀4 THRU', 'B': 'SLOT 14.8 X 20 THRU', 'D': 'HEX 8.8 A/F THRU'}
    part.make_part(dict(file=step, pn='T-300', title='BASE', material='PA12', process='mjf', process_confirmed=True, units='mm', scale=.5, hole_callouts=False,
                        dims=[*dims, ('htable', 'top', (-75, -55, 10), rs, {'at': (230, 262), 'size_of': size, 'tag_h': 1.8, **o})]), out)
    return got[0], json.load(open(out.replace('.pdf', '.checks.json')))


def tags(sh):
    t = sh.tables[0]
    return {it[3]: it for it in sh.items if it[0] == 'tx' and it[3][:1] in 'BD' and it[3][1:].isdigit() and not box(*t).contains(Point(it[1], it[2]))}


def asked(sh, r):
    return np.array(sh.anch['view']['top'].P(r[1])) + r[2]


def test_tags_typed_by_the_slots_go_into_their_own_hexes(tmp_path, monkeypatch, step):
    rs = rows((0, 7.4))
    sh, ck = draw(tmp_path, monkeypatch, step, rs)
    got = tags(sh)
    for r in rs:      # every tag in its own feature, and the ones that read right exactly where they were asked for
        at = np.array(got[r[0]][1:3])
        assert np.allclose(at, sh.anch['view']['top'].P(r[1]), atol=.05), r[0]
    assert ck['htable_tags_off'] == []
    assert sorted((m['tag'], m['done']) for m in ck['htable_tags_moved']) == [(f'D{k}', 'moved to its feature') for k in (10, 11, 8, 9)]
    assert len({it[4] for it in got.values()}) == 1 and tabletags.MIN_H <= got['D8'][4] <= 1.8      # one letter height in a table


def test_the_check_finds_them_whoever_drew_them(tmp_path, monkeypatch, step):
    """the fault as it was: the tags drawn where the spec says. The sheet itself is read, so a project's own table is checked too."""
    monkeypatch.setattr(tabletags, 'settle', lambda sh, v, rs, h, typed=None: (h, [(*(v.P(np.asarray(p, float)) + np.asarray(o, float)), None) for _, p, o in rs], []))
    _, ck = draw(tmp_path, monkeypatch, step, rows((0, 7.4)))
    assert [(x['tag'], x['view']) for x in ck['htable_tags_off']] == [(f'D{k}', 'top') for k in (8, 9, 10, 11)]
    items = [i for i in gate.found(ck) if i['key'] == 'htable_tags_off']
    assert len(items) == 4 and items[0]['rule'] == '52' and items[0]['when'] == gate.REVIEW and not ck['ready']


def test_tags_that_read_right_stay_where_they_were_asked_for(tmp_path, monkeypatch, step):
    rs = [(t, p, (0, -6.8) if t[0] == 'B' else (0, -3.9) if p[1] == D_LOW else (0, 0)) for t, p, _ in rows(first=5)]
    sh, ck = draw(tmp_path, monkeypatch, step, rs)
    got = tags(sh)
    assert all(np.allclose(got[r[0]][1:3], asked(sh, r)) and got[r[0]][4] == 1.8 for r in rs)
    assert ck['htable_tags_off'] == [] and ck['htable_tags_moved'] == []


def test_no_room_in_or_beside_the_feature_gives_a_leader(tmp_path, monkeypatch, step):
    """letters too large for the hexes: the tag is led to its own hex, the arrow on the outline, clear of every other feature, of its
    own letters and of every line."""
    rs = [r if r[0] == 'D109' else (*r[:2], (0, 0)) for r in rows((0, 7.4), first=108)]
    sh, ck = draw(tmp_path, monkeypatch, step, rs, tag_h=3.5)
    assert {(m['tag'], m['done']) for m in ck['htable_tags_moved'] if len(m['tag']) == 4} == {('D109', 'leader added')}
    assert ck['htable_tags_off'] == [] and ck['leaders_not_bent'] == []
    v, got = sh.anch['view']['top'], tags(sh)
    for r in (rs[-3],):
        ld = next(q for q in sh.leaders if q.name == r[0])
        assert 2.0 < np.linalg.norm(ld.tip - v.P(r[1])) < 2.7
        assert not LineString(ld.path).intersects(dwg.text_shape(got[r[0]], 0, 0))


def test_a_tag_with_no_place_at_all_is_an_open_item(tmp_path, monkeypatch, step):
    _, ck = draw(tmp_path, monkeypatch, step, rows((0, 7.4), first=108), tag_h=3.5)
    assert 'D110' in [x['tag'] for x in ck['htable_tags_off']] and not ck['ready']


def test_a_tag_beside_its_own_feature_stays(step):
    """the real places on ST185-FB-101 rev AE.01 (page mm): F1 under its slot, slot B1 nearer but only off its corner; N5 under its
    groove, another groove close below. D8 as it was on rev AE, 4 mm over its hex and under slot B8, is still misread."""
    f1, b1 = box(120.35, 178.65, 123.35, 179.75), box(125.05, 163.9, 131.45, 173.9)
    assert tabletags.misread(box(120.87, 174.3, 122.83, 175.7), f1, ([b1], [])) is None
    n5, inside = box(351.99, 192.47, 358.49, 193.78), box(351.99, 188.22, 358.49, 189.53)
    assert tabletags.misread(box(353.53, 189.03, 356.97, 191.03), n5, ([], [inside])) is None
    d8, b8 = box(126.05, 187.38, 130.45, 192.46), box(125.05, 199.7, 131.45, 209.7)
    assert tabletags.misread(box(126.8, 196.42, 129.7, 198.22), d8, ([b8], []))


def test_a_moved_tag_keeps_off_leaders_and_arrowheads(tmp_path, monkeypatch, step):
    """a note's arrow ends in the hex D9 would go into: D9 finds another place, clear of every line as wide as it prints."""
    at = (-9, D_UP, 5.65)
    sh, ck = draw(tmp_path, monkeypatch, step, rows((0, 7.4)), dims=[('note', 'top', at, 'A NOTE', 40, 45)])
    got, v = tags(sh), sh.anch['view']['top']
    assert np.linalg.norm(np.array(got['D9'][1:3]) - v.P(at)) > .5
    drawn = tabletags.ink(sh, v)
    assert all(not drawn.intersects(tabletags._letters(got[f'D{k}'])) for k in (8, 9, 10, 11))
    assert ck['htable_tags_off'] == []
    x, y = got['D8'][1:3]      # a line drawn through a moved tag afterwards is an open item; through one that was not moved it is not this check's
    recs = [dict(kind='htable', view='top', name=r[0], points=[r[1]]) for r in rows()]
    sh.line((x - 3, y), (x + 3, y), 'dim')
    sh.line((got['D1'][1] - 3, got['D1'][2]), (got['D1'][1] + 1, got['D1'][2]), 'dim')
    off = tabletags.check(sh, sh.anch['view'], recs)
    assert [q['tag'] for q in off] == ['D8'] and 'line' in off[0]['problem']


def test_a_tag_with_its_own_leader_is_left_alone(tmp_path, monkeypatch, step):
    """FB-101 F10: a tag far from its feature with a leader the engineer typed."""
    at = (27, D_UP, 5.65)
    far = [('D1', at, (24.0, 8.0))]
    sh, ck = draw(tmp_path, monkeypatch, step, far, dims=[('note', 'top', at, '', 21.0, 8.0)])
    assert np.allclose(tags(sh)['D1'][1:3], asked(sh, far[0])) and ck['htable_tags_off'] == [] and ck['htable_tags_moved'] == []
    sh, ck = draw(tmp_path, monkeypatch, step, far)
    assert [m['tag'] for m in ck['htable_tags_moved']] == ['D1'] and ck['htable_tags_off'] == []


def test_a_tag_nobody_placed_keeps_off_the_edge_of_its_hole(tmp_path, monkeypatch, step):
    """the usual place, 2.6 mm up, crosses the edge of a hex this size: the engine's own place moves, a typed one stays (the text
    check reports it)."""
    at = {f'D{k}': r[1] for k, r in enumerate(rows()[8:], 8)}
    rs = [(t, p, None) for t, p in at.items()]
    sh, ck = draw(tmp_path, monkeypatch, step, rs)
    got, drawn = tags(sh), tabletags.ink(sh, sh.anch['view']['top'])
    assert all(not drawn.intersects(tabletags._letters(got[t])) for t in at)
    assert ck['htable_tags_off'] == [] and {m['tag'] for m in ck['htable_tags_moved']} == set(at)
    typed = [(t, p, (0, 2.6)) for t, p in at.items()]
    sh, ck = draw(tmp_path, monkeypatch, step, typed)
    assert all(np.allclose(tags(sh)[r[0]][1:3], asked(sh, r)) for r in typed) and ck['htable_tags_moved'] == []
    sh, ck = draw(tmp_path, monkeypatch, step, rs, tag_off=(0, 2.6))
    assert ck['htable_tags_moved'] == []
