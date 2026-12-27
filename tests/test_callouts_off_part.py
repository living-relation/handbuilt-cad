"""DRAWING-RULES 108b: a callout's words never stand on the part (the owner, 2026-12-26: "it has to be off of the part off to the side").
They go off the view's outline, on the nearest clear side, the leader running out to them; no room off the view is a warning, never an open item."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'drawing'))
build123d = pytest.importorskip('build123d')
from build123d import Align, Box, Cylinder, Pos, SlotOverall, export_step, extrude  # noqa: E402

import dwg  # noqa: E402
import gate  # noqa: E402
import part  # noqa: E402
import sheetmetal as SM  # noqa: E402
import test_flat_hole_callouts as H  # noqa: E402
from test_flat_cutouts import cut  # noqa: E402

BLANK = (40., 80., 200., 180.)
RING = [(40, 80), (200, 80), (200, 180), (40, 180)]; EDGE = list(zip(RING, RING[1:] + RING[:1]))


def spot(p, txt='⌀6.0 THRU', r=3., bends=(), **kw):
    """where a flat pattern callout of the hole at p goes off the blank: (its words' box, its leader)."""
    p = np.array(p, float); got = SM._callout_spot([p], r, txt, (12, 10), BLANK, list(bends), [(p, r)], outline=EDGE, outside=True, floor=68., **kw)
    return got and (SM._callout_box(*got, txt, 2.5), SM._callout_lead(*got, r))


@pytest.mark.parametrize('p, side', [((190, 130), 'right'), ((50, 130), 'left'), ((120, 172), 'above'), ((120, 88), 'below')])
def test_flat_pattern_words_go_off_the_blank_on_the_nearest_side(p, side):
    t, lead = spot(p); x0, y0, x1, y1 = t.bounds
    assert not box(*BLANK).intersects(t) and dwg.lead_problem(lead.coords) is None
    assert dict(right=x0 > BLANK[2], left=x1 < BLANK[0], above=y0 > BLANK[3], below=y1 < BLANK[1])[side]


def test_a_hole_in_the_middle_of_the_blank_is_called_out_off_it_too():
    t, lead = spot((120, 130))
    assert not box(*BLANK).intersects(t) and lead.length > 40


def test_flat_pattern_words_keep_off_what_already_stands_beside_the_blank():
    there = box(202, 100, 240, 160)                                              # a table right of the blank
    t, lead = spot((190, 130), taken=[there])
    assert not box(*BLANK).intersects(t) and not there.intersects(t) and not there.intersects(lead)


def test_a_bend_line_or_an_ordinate_line_in_the_way_costs_a_longer_leader():
    near, _ = spot((190, 130)); fold = [((196, 80), (196, 180))]                 # a bend line between the hole and the right edge
    far, lead = spot((190, 130), bends=fold)
    assert near.bounds[0] > BLANK[2] and not box(*BLANK).intersects(far)
    run = [((190, 130), (190, 180))]                                             # the hole's own ordinate line, up to the top edge
    t, lead = SM._callout_spot([np.array([190., 172.])], 3., 'R4', (12, 10), BLANK, [], [], outline=EDGE, outside=True, soft=run + [((170, 172), (170, 180)), ((180, 172), (180, 180))])
    from shapely.geometry import LineString
    assert not any(LineString(q).intersects(SM._callout_lead(t, lead, 3.)) for q in run)


def test_no_room_off_the_blank_is_none():
    walls = [box(0, 0, 40, 300), box(200, 0, 440, 300), box(0, 180, 440, 300), box(0, 0, 440, 80)]      # every side is taken
    assert spot((120, 130), taken=walls) is None


def leaders(monkeypatch, mod):
    """every callout the module draws: (where its words start, its words)."""
    got = []; real = mod.leader

    def spy(sh, tip, txtpos, text, *a, **k):
        got.append((np.asarray(txtpos, float), text)); return real(sh, tip, txtpos, text, *a, **k)
    monkeypatch.setattr(mod, 'leader', spy); return got


def test_every_flat_pattern_callout_stands_off_the_blank(tmp_path, monkeypatch):
    got = leaders(monkeypatch, SM); views = []; real = SM.flat_pattern_sheet

    def flat(*a, **k):
        ck = real(*a, **k); views.append(ck['view'].bbox()); return ck
    monkeypatch.setattr(SM, 'flat_pattern_sheet', flat)
    H.draw(tmp_path, H.angle(cut(30, 40, SlotOverall(26, 8)), H.hole(60, 18, 6), H.hole(20, 60, 4), H.hole(70, 60, 4)))
    x0, y0, x1, y1 = views[0]; said = {t for _, t in got}
    assert {'2X R4.0', '⌀6.0 THRU', '2X ⌀4.0 THRU'} <= said
    assert all(not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1) for p, _ in got)
    assert json.load(open(tmp_path / 'p.checks.json'))['callouts_on_part'] == []


def test_a_callout_keeps_clear_of_a_location_value_with_its_count(tmp_path, monkeypatch):
    """a location value prints with its count in front (`2X 60.0`, rule 62b): the room kept for it is as long as it prints, so no
    callout is set over its far end."""
    import re

    import pymupdf
    from shapely.ops import unary_union
    rooms = []; real = SM._callout_spot

    def spy(*a, **k):
        if k.get('outside'):
            rooms.append(unary_union(list(k['taken'])))
        return real(*a, **k)
    monkeypatch.setattr(SM, '_callout_spot', spy)
    H.draw(tmp_path, H.angle(cut(30, 40, SlotOverall(26, 8)), H.hole(60, 18, 6), H.hole(20, 60, 4), H.hole(70, 60, 4)))
    with pymupdf.open(tmp_path / 'p.pdf') as d:
        w = d[-1].get_text('words'); k = 25.4 / 72; ph = d[-1].rect.height * k
    counted = [box(min(a[0], b[0]) * k, ph - max(a[3], b[3]) * k, max(a[2], b[2]) * k, ph - min(a[1], b[1]) * k) for a, b in zip(w, w[1:]) if re.fullmatch(r'\dX', a[4]) and re.fullmatch(r'[\d.]+', b[4])]
    assert rooms and counted and all(q.buffer(-.4).within(r) for q in counted for r in rooms)


def test_every_machined_part_callout_stands_off_its_view(tmp_path, monkeypatch):
    up = (Align.CENTER, Align.CENTER, Align.MIN); got = leaders(monkeypatch, part); sheets = []; real = part.place_leaders
    monkeypatch.setattr(part, 'place_leaders', lambda sh, *a, **k: (sheets.append(sh), real(sh, *a, **k))[1])
    p = Box(120, 70, 16, align=up) - Pos(20, 10, 0) * extrude(SlotOverall(36, 10), 16)
    for x in (-40, 48):
        for y in (-25, 25):
            p -= Pos(x, y, 0) * Cylinder(2.5, 16, align=up)
    export_step(p.solids()[0], str(tmp_path / 'p.step'))
    part.make_part(dict(file=str(tmp_path / 'p.step'), pn='P-1', title='PLATE', material='6061-T6', process='milled', process_confirmed=True, units='mm', drawn='DG'), str(tmp_path / 'p.pdf'))
    boxes = [v.bbox() for sh in sheets for v in sh.anch['view'].values()]; said = {t for _, t in got}
    assert {'2X R5', '4X ⌀5 THRU'} <= said and boxes
    assert all(not (b[0] <= q[0] <= b[2] and b[1] <= q[1] <= b[3]) for q, _ in got for b in boxes)
    assert json.load(open(tmp_path / 'p.checks.json'))['callouts_on_part'] == []


def test_a_bends_inside_radius_stands_inside_the_bend_on_purpose(tmp_path, monkeypatch):
    """rule 54a sets a bend's inside radius in the open side of the bend, inside the view's outline: that is no callout left on the part."""
    import test_bend_radius_inside as BR
    sh = BR._odd(tmp_path, monkeypatch)
    assert 'R2.0' in [ld.name for ld in sh.leaders] and sh.on_part == []
    assert json.load(open(tmp_path / 'b.checks.json'))['callouts_on_part'] == []


def test_words_that_find_no_room_off_the_view_are_listed(tmp_path, capsys):
    class V:
        def bbox(self):
            return (20., 70., 420., 270.)                                        # one view fills the sheet
    sh = dwg.Sheet(); occ = part.Occ(); occ.add(V().bbox())
    part.place_leaders(sh, occ, [(V(), np.array([200., 150.]), '⌀6 THRU', True, None)])
    assert sh.on_part == ['⌀6 THRU'] and dwg.lead_problem(sh.leaders[0].path) is None
    ck = dwg.size_checks([sh]); assert ck['callouts_on_part'] == [dict(sheet=1, text='⌀6 THRU')]
    pdf = tmp_path / 'x.pdf'; pdf.write_bytes(b'%PDF-1.4 ' + gate.CREATOR.encode())
    ck = dwg.write_checks(str(pdf), 'P-1', None, extra=dict(callouts_on_part=ck['callouts_on_part']))      # a warning, never an open item
    said = capsys.readouterr().out
    assert ck['ok'] and ck['ready'] and not ck['open_items'] and 'DRAWING READY: P-1' in said
    assert 'warning, not an open item: 1 callout(s) found no room off the part and stand on it (rule 108b): sheet 1: ⌀6 THRU' in said
