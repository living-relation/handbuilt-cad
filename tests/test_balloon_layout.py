"""DRAWING-RULES 27c: a person picks where the balloons of a view stand and how far apart. The owner, 2027-01-02: "give the user a few pre
defined choices for balloon layout patterns such as frame, above, below, circle, tight, loose, and others you can determine now"."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'drawing'), str(ROOT / 'tests')]
pytest.importorskip('build123d')
import asm  # noqa: E402
import balloonlayout as BL  # noqa: E402
import balloonroom as BR  # noqa: E402
import dwg  # noqa: E402
import test_balloon_room as crowd  # noqa: E402

R = 4.0
BOX = (150.0, 100.0, 250.0, 170.0)      # a view on the page
PAGE = (10.0, 10.0, 420.0, 270.0)
TIPS = [(i + 1, np.array(p, float)) for i, p in enumerate([(160, 160), (185, 140), (200, 165), (225, 150), (240, 120), (210, 110), (165, 112)])]


def _arrange(words, items=TIPS, room=None, **kw):
    return BL.arrange(BL.read(words), items, BOX, 9, R, asm.BAL_GAP, room or BR.Room(PAGE), asm.balloon_lead, **kw)


def test_every_approved_choice_is_read_in_any_order():
    assert BL.PATTERNS == ('best fit', 'frame', 'circle', 'above', 'below', 'left', 'right', 'above and below', 'left and right')
    assert tuple(BL.SPACINGS) == ('tight', 'normal', 'loose')
    for p in BL.PATTERNS:
        for s in BL.SPACINGS:
            for words in (f'{p}, {s}', f'{s} {p}', f'{p.upper()}-{s}'): assert str(BL.read(words)) == f'{p}, {s}'
    assert str(BL.read('loose')) == 'best fit, loose' and str(BL.read('left_and_right')) == 'left and right, normal'
    assert BL.read(None).usual and BL.read('best fit').usual and not BL.read('tight').usual


@pytest.mark.parametrize('typed', ['square', 'above, wide', '', 'above left', {'iso': 'above'}, {'top': 'round'}])
def test_an_unknown_choice_or_view_is_refused_with_the_list(typed):
    with pytest.raises(ValueError, match='27c'): BL.load(typed)


def test_a_view_takes_its_own_choice_before_the_one_for_all():
    got = BL.load({'all': 'above', 'top': 'left, loose'})
    assert str(got['top']) == 'left, loose' and {str(w) for v, w in got.items() if v != 'top'} == {'above, normal'}
    assert all(w.usual for w in BL.load(None).values())


@pytest.mark.parametrize('pattern', BL.PATTERNS[1:])
def test_a_pattern_stands_on_its_sides_clear_and_bent(pattern):
    spots = {n: np.array([a + (x, y) for x in range(-8, 9, 2) for y in range(-8, 9, 2)]) for n, a in TIPS}      # a part has more than one clear spot
    out, left = _arrange(pattern, tips=spots, drop={n for n, _ in TIPS})
    assert len(left) <= 1 and sorted([n for n, *_ in out] + left) == [n for n, _ in TIPS]      # one whose leader still crosses may go to another view (27a)
    C = np.array([c for _, c, _ in out]); x0, y0, x1, y1 = BOX
    at = {'above': C[:, 1] > y1, 'below': C[:, 1] < y0, 'left': C[:, 0] < x0, 'right': C[:, 0] > x1}
    sides = BL.SIDES.get(pattern, tuple(at))
    assert np.any([at[s] for s in sides], axis=0).all()      # outside the view, as ISO 6433 asks, on the picked sides only
    assert all(at[s].any() for s in sides)
    d = np.hypot(*(C[:, None] - C[None]).transpose(2, 0, 1)); assert d[~np.eye(len(C), dtype=bool)].min() >= 2 * R + asm.BAL_GAP - 1e-6
    assert all(dwg.lead_problem(asm.balloon_lead(c, a, R)) is None for _, c, a in out)
    assert not BR.tangles(out, R, BR.Room(PAGE), asm.balloon_lead)
    if pattern in ('above', 'below'): assert np.ptp(C[:, 1]) < 1e-6 and sorted(np.round(np.diff(np.sort(C[:, 0])), 6))[:5] == [19.0] * (5 - len(left)) + [38.0] * len(left)      # one level row, evenly apart; one place stays empty where closing it would cross leaders
    if pattern in ('left', 'right'): assert np.ptp(C[:, 0]) < 1e-6 and np.ptp(np.diff(np.sort(C[:, 1]))) < 1e-6
    if pattern == 'circle':
        r = np.hypot(*(C - [(x0 + x1) / 2, (y0 + y1) / 2]).T); assert np.ptp(r) < 12      # a balloon may step along its row to bend its leader


def test_spacing_sets_how_far_apart_and_how_far_out():
    tight, normal, loose = (np.array([c for _, c, _ in _arrange(f'above, {s}')[0]]) for s in BL.SPACINGS)
    pitch = [np.diff(np.sort(c[:, 0])).min() for c in (tight, normal, loose)]; assert pitch == pytest.approx([16, 19, 24])
    assert tight[:, 1].min() < normal[:, 1].min() < loose[:, 1].min()


def test_a_short_side_takes_the_pattern_closer_and_no_room_says_so():
    room = BR.Room((BOX[0] - 12, 10, BOX[2] + 12, 200))      # narrow paper: seven at the loose pitch don't fit in one row
    out, left = _arrange('above, loose', room=room)
    assert left == [] and all(c[1] > BOX[3] for _, c, _ in out)
    assert _arrange('above', room=BR.Room(PAGE, boxes=[(10, 165, 420, 270)])) is None


def test_leaders_keep_off_other_parts_where_a_place_allows_it():
    wall = lambda n, P: np.array([5.0 * bool(n == 1 and p[-1][0] < 200) for p in np.asarray(P)])      # item 1's leader reads badly from the left half
    plain = dict((n, c) for n, c, _ in _arrange('above')[0]); kept = dict((n, c) for n, c, _ in _arrange('above', items=TIPS[:1] + TIPS[3:5], edges=wall)[0])
    assert plain[1][0] < 200 <= kept[1][0]


def test_leaders_worked_out_together_match_the_engine():
    rng = np.random.default_rng(3); A, q = rng.uniform(0, 60, (25, 2)), rng.uniform(0, 60, (30, 2)); P, no = BL._leads(A, q, R)
    for i, a in enumerate(A):
        for j, c in enumerate(q):
            w = asm.balloon_lead(c, a, R); assert np.allclose(P[i, j], w) and bool(no[i, j]) == (dwg.lead_problem(w) is not None)


def test_no_choice_never_runs_a_pattern(tmp_path, monkeypatch):
    monkeypatch.setattr(BL, 'arrange', lambda *a, **k: pytest.fail('a drawing with no choice is placed as before'))
    _, views = crowd._draw(crowd._crowd(4, 2, 34), tmp_path, monkeypatch)
    assert views and not any('layout' in v or 'layout_missed' in v for v in views.values())


def test_a_drawing_takes_a_choice_for_each_view_and_each_step(tmp_path, monkeypatch):
    spec = crowd._crowd(4, 2, 34); spec['asked_for'] = {'build_steps': 'DG'}; spec['balloon_layout'] = {'exploded': 'frame, loose', 'steps': 'above'}
    step = dict(no=1, title='PARTS', base=[1], move=[(2, (0, 0, 30)), (3, (0, 0, 30))], balloon_base=[1])
    spec['stage_sheets'] = [[step, dict(no=2, title='REST', base=[1, 2, 3], move=[(4, (0, 0, 30)), (5, (0, 0, 30))], balloon_layout='left')]]
    ck, views = crowd._draw(spec, tmp_path, monkeypatch)
    assert views['EXPLODED VIEW']['layout'] == 'frame, loose' and {v['layout'] for n, v in views.items() if 'STEP' in n.upper()} == {'above, normal', 'left, normal'}
    assert not ck['not_ballooned'] and not ck.get('leaders_not_bent') and not any(v['overlaps'] or v['crowded'] for v in views.values())
    spec['stage_sheets'][0][1]['balloon_layout'] = 'sideways'
    with pytest.raises(ValueError, match='27c'): crowd._draw(spec, tmp_path, monkeypatch)


def test_a_pattern_with_no_room_is_best_fit_and_is_named(tmp_path, monkeypatch, capsys):
    spec = crowd._crowd(4, 2, 34); spec['balloon_layout'] = 'circle'; monkeypatch.setattr(BL, 'arrange', lambda *a, **k: None)
    ck, views = crowd._draw(spec, tmp_path, monkeypatch)
    assert views['EXPLODED VIEW']['layout_missed'] == 'circle, normal' and not ck['not_ballooned']
    assert "no room for the balloon layout 'circle, normal'" in capsys.readouterr().out


def test_a_weldment_takes_a_choice(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / 'examples' / 'sheetmetal')); monkeypatch.setenv('DRAWING_INITIALS', 'DG')
    import make_sample
    import sheetmetal
    seen = []; real = BL.arrange; monkeypatch.setattr(BL, 'arrange', lambda *a, **k: seen.append((str(a[0]), real(*a, **k))) or seen[-1][1])
    spec = make_sample.wm201_spec(str(tmp_path)); spec['balloon_layout'] = 'above'
    for it in spec['items']: it.pop('balloon_off', None)
    sheetmetal.make_weldment(spec, str(tmp_path / 'w.pdf'))
    assert seen[0][0] == 'above, normal' and len(seen[0][1][0]) == len(spec['items'])
