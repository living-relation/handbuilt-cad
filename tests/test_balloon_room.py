"""DRAWING-RULES 27a: a leader that crosses another annotation is avoided with longer leaders first, then by calling the item out in a
view with more room. The owner, 2026-12-26: "making the leaders longer so that they have more space or simply not calling out the
items in that view and doing it in another view where there is more room for more balloons"."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'drawing'))
build123d = pytest.importorskip('build123d')
from build123d import Align, Box, Cylinder, Pos  # noqa: E402

import asm  # noqa: E402
import balloonroom as BR  # noqa: E402
import dwg  # noqa: E402

R = 4.0
BOX = (100.0, 100.0, 160.0, 140.0)      # a view on the page
PAGE = (10.0, 10.0, 420.0, 270.0)
NO_EDGES = lambda num, paths: np.zeros(len(paths))


def _arrange(items, room, **kw):
    return BR.arrange(items, BOX, 9, R, asm.BAL_GAP, room, asm.balloon_lead, NO_EDGES, **kw)


def _crossed(out, room, fixed=()):
    return BR.tangles(out, R, room, asm.balloon_lead, fixed)


def test_longer_leaders_clear_a_crossing():
    usual = [(1, np.array([170., 150.]), np.array([120., 120.])), (2, np.array([170., 128.]), np.array([126., 136.])),
             (3, np.array([90., 150.]), np.array([140., 110.]))]
    room = BR.Room(PAGE)
    assert _crossed(usual, room)      # today's places cross
    out, left = _arrange([(n, a) for n, _, a in usual], room, usual=usual)
    assert left == [] and sorted(n for n, *_ in out) == [1, 2, 3] and not _crossed(out, room)
    for n, c, a in out:
        assert dwg.lead_problem(asm.balloon_lead(c, a, R)) is None      # still bent, with a level end (rule 108a)
        assert not (BOX[0] < c[0] < BOX[2] and BOX[1] < c[1] < BOX[3])      # outside the view, as SOLIDWORKS puts them


def test_leader_length_has_no_limit():
    """the owner, 2027-01-01: "however best fits. Sometimes you have to compromise". The square goes on growing to the edge of the paper."""
    got = list(BR.rings(BOX, 9, PAGE))
    assert got[:7] == list(BR.RINGS) and got == sorted(got) and got[-1] >= PAGE[2] - BOX[2] - 9 - BR.RING_MORE
    wall = [(80., 80., 180., 97.), (80., 143., 180., 220.), (30., 80., 97., 160.), (163., 80., 235., 160.)]      # nothing free within 42 mm more than usual
    room = BR.Room(PAGE, boxes=wall); items = [(1, np.array([120., 120.])), (2, np.array([140., 120.]))]
    assert all(not len(BR._square(BOX, 9 + m, R, room)) for m in BR.RINGS[:1])
    out, left = _arrange(items, room)
    assert left == [] and sorted(n for n, *_ in out) == [1, 2]


def test_places_that_do_not_cross_are_kept():
    usual = [(1, np.array([90., 150.]), np.array([120., 125.])), (2, np.array([170., 150.]), np.array([140., 125.]))]
    room = BR.Room(PAGE)
    assert not _crossed(usual, room)
    out, left = _arrange([(n, a) for n, _, a in usual], room, usual=usual)
    assert left == [] and all(np.allclose(c, u[1]) for (_, c, _), u in zip(out, usual))


def _fenced():
    """item 2's tip stands inside a ring of leaders that are there already: its own leader has to cross one."""
    t = np.array([130., 120.]); k = [t + 6 * np.array([np.cos(a), np.sin(a)]) for a in np.linspace(0.2, 0.2 + 2 * np.pi, 8)]
    return BR.Room(PAGE, leaders=[(*a, *b) for a, b in zip(k[:-1], k[1:])]), [(1, np.array([104., 104.])), (2, t)]


def test_what_still_crosses_goes_to_another_view_only_where_that_is_allowed():
    room, items = _fenced()
    out, left = _arrange(items, room, drop={1, 2})
    assert left == [2] and [n for n, *_ in out] == [1] and not _crossed(out, room)
    out, left = _arrange(items, room)      # nowhere else to go: it keeps its balloon, with the crossing
    assert left == [] and sorted(n for n, *_ in out) == [1, 2] and 2 in _crossed(out, room)


def test_a_leader_over_a_number_counts_more_than_one_over_a_leader():
    over = [(1, np.array([140., 160.]), np.array([100., 100.])), (2, np.array([116., 130.]), np.array([112., 105.]))]
    assert _crossed(over, BR.Room(PAGE))[1][2] == 3.0
    cross = [(1, np.array([170., 150.]), np.array([120., 120.])), (2, np.array([170., 128.]), np.array([126., 136.]))]
    assert _crossed(cross, BR.Room(PAGE))[1][2] == 1.0


def _facing():
    """balloon 1 stands left of its tip and balloon 2 right of its own, side by side with both tips under the gap: their level ends
    meet between them."""
    return [(1, np.array([200., 200.]), np.array([203., 190.])), (2, np.array([200. + 2 * R + 2 * dwg.LEAD_LEVEL, 200.]), np.array([213., 190.]))]


def _level_gap(out):
    a, b = (asm.balloon_lead(c, t, R) for _, c, t in sorted(out, key=lambda o: o[1][0]))
    return b[1][0] - a[1][0]      # from the knee of the left one to the knee of the right one


def test_level_ends_that_face_each_other_count_and_get_a_gap():
    out = _facing(); room = BR.Room(PAGE)
    assert _level_gap(out) < BR.FACE and all(dwg.lead_problem(asm.balloon_lead(c, t, R)) is None for _, c, t in out)
    assert BR.tangles(out, R, room, asm.balloon_lead, touch=True)[1][2] == 1.0      # as bad as a crossing
    apart = BR._apart(out, R, asm.BAL_GAP, room, asm.balloon_lead, ())
    assert _level_gap(apart) >= BR.FACE and not BR.tangles(apart, R, room, asm.balloon_lead, touch=True)
    assert all(dwg.lead_problem(asm.balloon_lead(c, t, R)) is None for _, c, t in apart)      # still bent (rule 108a)
    far = [(1, out[0][1] - (8, 0), out[0][2]), out[1]]      # enough between them already: nothing moves
    assert _level_gap(far) >= BR.FACE and all(np.allclose(a[1], b[1]) for a, b in zip(BR._apart(far, R, asm.BAL_GAP, room, asm.balloon_lead, ()), far))


def test_leaders_that_touch_send_a_view_to_the_placer_like_a_crossing():
    """the usual places are left only for a crossing, and a leader that lies on another is one now."""
    out = [(1, np.array([200., 200.]), np.array([225., 170.])), (2, np.array([213.5, 200.]), np.array([195., 170.]))]      # level ends lie on each other
    assert _crossed(out, BR.Room(PAGE))[1][2] == 1.0
    side = [(1, np.array([200., 200.]), np.array([225., 170.])), (2, np.array([240., 200.]), np.array([265., 170.]))]      # two that run side by side
    assert not _crossed(side, BR.Room(PAGE))


def test_an_item_left_out_that_no_view_takes_comes_back_once():
    class View:
        def bbox(self): return BOX
    room, items = _fenced(); sh = dwg.Sheet(); log = asm.BalloonLog(); log.view('V')
    out = asm.place_balloons(sh, View(), items, None, margin=9, bounds=PAGE, log=log, room=room, drop={1, 2})
    assert [n for n, *_ in out] == [1] and log.held and log.ballooned == {1} and not sh.leaders      # waits for the other views
    asm._second_views(log, [], [dict(item=1, shapes=[object()]), dict(item=2, shapes=[object()])], [], 6)
    assert log.ballooned == {1, 2} and log.held == [] and log.cur['placed'] == 2
    assert sorted(ld.name for ld in sh.leaders) == ['balloon 1', 'balloon 2'] and sorted(sh.anch['balloon']) == [1, 2]


# -- whole drawings ----------------------------------------------------------------------------------------------------------------

Z = (Align.CENTER, Align.CENTER, Align.MIN)


def _crowd(n, cols, pitch, pn='T-27A'):
    """a plate with n small parts standing on it, all lifted off in the exploded view."""
    rows = -(-n // cols); w, d = cols * pitch + 20, rows * pitch + 20
    items = [dict(item=1, qty=1, pn=f'{pn}-01', desc='BASE PLATE', mat='6061-T6', shapes=[Box(w, d, 6, align=Z)])]
    for k in range(n):
        x = (k % cols - (cols - 1) / 2) * pitch; y = (k // cols - (rows - 1) / 2) * pitch; h = 8 + (k * 7) % 17
        s = Cylinder(4 + k % 3, h, align=Z) if k % 2 else Box(9 + k % 4, 8 + k % 3, h, align=Z)
        items.append(dict(item=k + 2, qty=1, pn=f'{pn}-{k + 2:02d}', desc=f'PART {k + 1}', mat='6061-T6', shapes=[Pos(x, y, 6) * s]))
    return dict(title='CROWDED PLATE', pn=pn, units='mm', items=items, exploded=dict(move=[(i, (0, 0, 25)) for i in range(2, n + 2)]))


def _draw(spec, tmp, monkeypatch):
    monkeypatch.setenv('DRAWING_INITIALS', 'DG')
    ck = asm.make_assembly(spec, str(tmp / 'a.pdf'))
    return ck, {v['view']: v for v in ck['balloon_views']}


def test_a_crowded_view_leaves_items_to_a_view_with_more_room(tmp_path, monkeypatch):
    spec = _crowd(30, 6, 16); ck, views = _draw(spec, tmp_path, monkeypatch)
    assert ck['leader_crossings'] == [] and ck['not_ballooned'] == []
    assert len(views) > 1 and views['EXPLODED VIEW']['placed'] < 31      # some went to a front, top or right view
    assert sum(v['placed'] for v in views.values()) == 31      # every item of the parts list has one balloon, no more
    assert all(v['crossings'] == 0 and v['leaders_over'] == 0 and v['overlaps'] == 0 for v in views.values())


def test_a_view_whose_balloons_the_spec_lists_keeps_them_all(tmp_path, monkeypatch):
    spec = _crowd(25, 5, 22); spec.update(iso_balloons=dict(exploded=list(range(2, 27))), exploded={**spec['exploded'], 'scale': '1:2.5'})
    ck, views = _draw(spec, tmp_path, monkeypatch)
    assert views['EXPLODED VIEW']['placed'] == 25 and ck['not_ballooned'] == []
    assert views['EXPLODED VIEW']['crossings'] <= 1 and views['EXPLODED VIEW']['leaders_over'] == 0      # 12 with the usual places; touching leaders count too
    assert len(ck['leader_crossings']) == views['EXPLODED VIEW']['crossings']      # the report and the view count the same way


def test_an_item_no_other_view_shows_keeps_its_balloon(tmp_path, monkeypatch):
    spec = _crowd(20, 5, 18); w, d = 5 * 18 + 20, 4 * 18 + 20      # 20 parts under a cover: only the exploded view shows them
    spec['items'].append(dict(item=22, qty=1, pn='T-27A-22', desc='COVER', mat='6061-T6', shapes=[Pos(0, 0, 6) * (Box(w, d, 40, align=Z) - Box(w - 6, d - 6, 37, align=Z))]))
    spec['exploded'] = dict(move=[(i, (0, 0, 70)) for i in range(2, 22)] + [(22, (0, 0, 150))])
    ck, views = _draw(spec, tmp_path, monkeypatch)
    assert ck['not_ballooned'] == [] and views['EXPLODED VIEW']['placed'] == 22 and len(views) == 1
    assert views['EXPLODED VIEW']['crossings'] <= 1      # one crossing before the leaders got more room


def test_a_view_with_no_crossing_is_drawn_as_before(tmp_path, monkeypatch):
    def never(*a, **k): raise AssertionError('the usual places cross nothing: they must stay')
    monkeypatch.setattr(BR, 'arrange', never)
    ck, views = _draw(_crowd(6, 3, 22), tmp_path, monkeypatch)
    assert ck['leader_crossings'] == [] and views['EXPLODED VIEW']['placed'] == 7
