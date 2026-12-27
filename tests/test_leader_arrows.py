"""Every annotation leader ends in one small closed filled arrowhead (DRAWING-RULES 108; the owner, 2026-12-22: "All item
balloon leaders note leaders and any other leader lines for annotations (not linear dimensions) ... must get a small
closed filled arrows"). Item balloons (assembly, label, install-step and weldment sheets), wire labels, notes and
callouts (hole, radius, diameter, chamfer, fillet), note flags, problem flags and weld symbol arrow lines all draw
their leader with Sheet.leader, which puts the same arrowhead as a dimension arrow on the tip. No dot, ring or bare end.

Every leader also leaves its feature at an angle and ends level at its text or balloon (DRAWING-RULES 108a; the owner,
2026-12-26: "All leaders (note, item, balloon, or dim) must come off the feature with a bent leader that finishes with a
horizonal line going to the text"). A drawing with a leader that doesn't is NOT READY."""
import ast
import glob
import json
import math
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DRAWING = os.path.join(HERE, "..", "drawing")
sys.path.insert(0, DRAWING)
sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
from build123d import Axis, Box, BuildPart, Cylinder, GridLocations, Hole, Location, Locations, export_step, fillet  # noqa: E402
import asm  # noqa: E402
import dwg  # noqa: E402
import gate  # noqa: E402
import noteflags  # noqa: E402
import part  # noqa: E402
import sheetmetal as SM  # noqa: E402


# ---------- what an arrowhead on a leader tip looks like ----------
def arrow_ok(sh, tip, frm):
    """True when a filled arrowhead of the one size (ARROW_L x ARROW_W) has its point on tip and points from frm."""
    tip = np.asarray(tip, float); d = tip - np.asarray(frm, float); d /= np.linalg.norm(d)
    for it in sh.items:
        if it[0] != 'tri' or np.linalg.norm(it[1][0] - tip) > 1e-6:
            continue
        t = it[1]; base = (t[1] + t[2]) / 2
        L = np.linalg.norm(t[0] - base); W = np.linalg.norm(t[1] - t[2])
        if abs(L - dwg.ARROW_L) < 1e-6 and abs(W - dwg.ARROW_W) < 1e-6 and np.dot((t[0] - base) / L, d) > 0.999:
            return True
    return False


def tip_dots(sh):
    """small rings (the old balloon-tip dot) at the end of a leader line: none may be left."""
    ends = [p for it in sh.items if it[0] == 'pl' and it[2] == 'dim' and len(it[1]) >= 2 for p in (it[1][0], it[1][-1])]
    out = []
    for it in sh.items:
        if it[0] != 'pl' or len(it[1]) < 8:
            continue
        p = it[1]; c = p.mean(axis=0)
        if np.linalg.norm(p - c, axis=1).max() < 0.8 and any(np.linalg.norm(e - c) < 0.8 for e in ends):
            out.append(c)
    return out


def leader_problems(sh):
    """every recorded leader without its arrowhead or without its bend and level end, plus any tip dot."""
    bad = [('no arrowhead', tuple(np.round(ld.tip, 2))) for ld in sh.leaders if not arrow_ok(sh, ld.tip, ld.frm)]
    bad += [(ld.name, dwg.lead_problem(ld.path)) for ld in sh.leaders if dwg.lead_problem(ld.path)]
    return bad + [('tip dot', tuple(np.round(c, 2))) for c in tip_dots(sh)]


def balloon_leaders(sh):
    """(item, tip, bend) of every line that leaves an item balloon's circle: found from the drawn lines alone, so a
    balloon leader drawn some other way than Sheet.leader is still found and checked."""
    out = []
    for num, lst in sh.anch['balloon'].items():
        for c, r in lst:
            c = np.asarray(c, float)
            for it in sh.items:
                if it[0] != 'pl' or it[2] != 'dim' or len(it[1]) not in (2, 3):
                    continue
                for p in (it[1], it[1][::-1]):
                    if abs(np.linalg.norm(p[-1] - c) - r) < 1e-6 and np.linalg.norm(p[0] - c) > r + 1e-6:
                        out.append((num, p[0], p[1]))
    return out


def one_leader(sh):
    assert len(sh.leaders) == 1, sh.leaders
    assert leader_problems(sh) == []
    return sh.leaders[0].tip, sh.leaders[0].frm


# ---------- each kind of leader, on a blank sheet ----------
def test_note_leader_has_the_arrowhead():
    sh = dwg.Sheet()
    dwg.leader(sh, (100, 100), (130, 120), '⌀6.6 THRU')
    tip, frm = one_leader(sh)
    assert np.allclose(tip, (100, 100)) and np.allclose(frm, (126, 120))       # points along the first leg, from the knee


def test_old_dot_and_arrow_switches_cannot_drop_the_arrowhead():
    sh = dwg.Sheet()
    dwg.leader(sh, (100, 100), (130, 120), 'R5.0', dot=True, arrow=False)
    one_leader(sh)


@pytest.mark.parametrize('num', [7, None])
def test_item_balloon_leader_has_the_arrowhead_not_a_dot(num):
    sh = dwg.Sheet()
    asm.balloon(sh, (150, 150), num, (120, 130))
    tip, frm = one_leader(sh)
    assert np.allclose(tip, (120, 130))
    r = 4.0 if num is not None else 0.0
    assert np.allclose(sh.leaders[0].path[-1], (150 - r, 150))      # ends level, on the circle's near side
    assert np.allclose(frm, (150 - r - dwg.LEAD_LEVEL, 150))


def test_wire_label_leader_has_the_arrowhead():
    sh = dwg.Sheet()
    v = dwg.View(Box(40, 30, 10), 'top', 1.0).place(200, 140)
    asm.column_labels(sh, v, [dict(num=None, anchor=np.array([205.0, 145.0]), text='BUS2-12 > PUMP')], (20, 20, 400, 260))
    one_leader(sh)


def test_weldment_balloon_leader_has_the_arrowhead_not_a_dot():
    sh = dwg.Sheet()
    SM._balloon(sh, 3, (150, 150), (130, 120))
    one_leader(sh)


def test_problem_flag_leader_has_the_arrowhead():
    sh = dwg.Sheet()
    SM.problem_flags(sh, lambda x, y: (100 + x, 100 + y), [dict(where=(5, 5), what='hole too close to bend B1')], 1.0)
    one_leader(sh)


def test_note_flag_leader_has_the_arrowhead():
    sh = dwg.Sheet()
    noteflags.draw_flag(sh, (100, 100), (115, 110), 2)
    one_leader(sh)


def test_weld_symbol_arrow_line_has_the_arrowhead():
    sh = dwg.Sheet()
    SM.weld_symbol(sh, (100, 100), (115, 112), size=('z', 3.0), units='mm')
    one_leader(sh)


def test_leader_arrowhead_is_the_dimension_arrow():
    """one size and style everywhere: a leader's arrowhead is the same closed filled triangle as a dimension arrow."""
    a, b = dwg.Sheet(), dwg.Sheet()
    dwg.dim_lin(a, (100, 100), (160, 100), 'h', 90, '60.0')
    dwg.leader(b, (100, 100), (130, 120), 'NOTE')
    da = [it[1] for it in a.items if it[0] == 'tri'][0]; db = [it[1] for it in b.items if it[0] == 'tri'][0]
    size = lambda t: (np.linalg.norm(t[0] - (t[1] + t[2]) / 2), np.linalg.norm(t[1] - t[2]))
    assert np.allclose(size(da), size(db)) and np.allclose(size(db), (dwg.ARROW_L, dwg.ARROW_W))


# ---------- the shape: off the feature at an angle, then level (108a) ----------
@pytest.mark.parametrize('path, words', [
    ([(100, 100), (130, 100)], 'no bend'),                           # the owner's picture: straight sideways into the hole
    ([(100, 100), (115, 100), (130, 100)], 'no bend'),               # a "bend" with no angle
    ([(100, 100), (120, 102), (130, 102)], 'no bend'),               # nearly level
    ([(100, 100), (130, 120)], 'no level part'),                     # one slanted line right to the text
    ([(100, 100), (120, 115), (130, 120)], 'no level part'),         # bent, but it ends slanted
    ([(100, 100), (130, 120), (130, 120)], 'no level part'),         # a level part of no length
    ([(100, 100), (129, 120), (130, 120)], 'too short'),
    ([(100, 100), (102, 102), (130, 102)], 'too short'),             # nothing left of the angled part but its arrowhead
    ([(100, 100), (100, 120), (110, 120)], 'upright'),
])
def test_a_leader_with_no_bend_or_no_level_end_is_not_ready(path, words):
    sh = dwg.Sheet(); sh.leader(path, name='⌀8 THRU')
    bad = dwg.size_checks([sh])['leaders_not_bent']
    assert len(bad) == 1 and words in bad[0]['problem'] and bad[0]['leader'] == '⌀8 THRU' and bad[0]['sheet'] == 1
    v = gate.add_verdict(dict(ok=True, leaders_not_bent=bad))
    assert v['ready'] is False and [i['rule'] for i in v['open_items']] == ['108a']


@pytest.mark.parametrize('path', [
    [(100, 100), (103, 112), (107, 112)],                            # the R12 leader the owner called correct: 76 degrees
    [(100, 100), (112, 112), (130, 112)],
    [(100, 100), (88, 90), (84, 90)],
])
def test_a_bent_leader_passes(path):
    sh = dwg.Sheet(); sh.leader(path)
    bad = dwg.size_checks([sh])['leaders_not_bent']
    assert bad == [] and gate.add_verdict(dict(ok=True, leaders_not_bent=bad))['ready'] is True


@pytest.mark.parametrize('side', [1, -1])
@pytest.mark.parametrize('dx, dy', [(30, 20), (60, 8), (14, 25), (25, -12)])
@pytest.mark.parametrize('r', [0.0, 3.0])
def test_bent_makes_a_good_leader_that_points_at_the_hole_centre(side, dx, dy, r):
    c = np.array([100.0, 100.0]); end = c + [side * dx, dy]
    tip, knee, stop = dwg.bent(c, end, side, r=r)
    assert dwg.lead_problem([tip, knee, stop]) is None
    assert np.allclose(stop, end) and abs(np.linalg.norm(tip - c) - r) < 1e-9        # its arrow is on the hole's edge
    a, b = knee - c, tip - knee
    assert abs(a[0] * b[1] - a[1] * b[0]) < 1e-6                                     # and in line with the centre


def test_text_level_with_its_feature_cannot_be_bent_and_is_reported():
    sh = dwg.Sheet(); dwg.leader(sh, (100, 100), (130, 100), '⌀8 THRU')
    assert [b['problem'][:7] for b in dwg.leaders_not_bent([sh])] == ['no bend']


def test_weld_symbol_reference_line_is_its_level_part():
    sh = dwg.Sheet(); SM.weld_symbol(sh, (100, 100), (115, 112), size=('z', 3.0), units='mm')
    assert len(sh.leaders[0].path) == 3 and dwg.lead_problem(sh.leaders[0].path) is None


def test_a_label_column_beside_its_parts_still_bends_every_leader():
    want = [200.0, 199.0, 198.0, 150.0, 149.5]; ys = asm._column_ys(want, [9.0] * 5, 20, 260)
    assert all(a - b >= 9.0 - 1e-6 for a, b in zip(ys, ys[1:]))
    assert all(abs(y - w) >= dwg.LEAD_LEG_MIN * 0.7 for y, w in zip(ys, want))


# ---------- whole drawings: every leader on every sheet ----------
@pytest.fixture
def capture(monkeypatch):
    got = []
    for mod in (part, asm, SM):
        real = mod.render

        def render(sheets, *a, _real=real, **k):
            got.extend(sheets)
            return _real(sheets, *a, **k)
        monkeypatch.setattr(mod, 'render', render)
    return got


def test_assembly_balloons_and_labels_all_end_in_arrowheads(tmp_path, capture):
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    cover = fillet(Box(80, 60, 20).edges().filter_by(Axis.Z), 4).moved(Location((0, 0, 14)))
    cover = cover - Box(74, 54, 18).moved(Location((0, 0, 13)))
    scr = [Cylinder(1.5, 10).moved(Location((x, y, 26))) for x in (-34, 34) for y in (-24, 24)]
    relay = Box(12, 12, 12).moved(Location((20, 10, 10)))
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base], primary=True),
             dict(item=2, qty=1, pn='P-2', desc='COVER', shapes=[cover], primary=True),
             dict(item=3, qty=4, pn='SSH-M3-0.5 x 10 ZN', desc='SCREW, SOCKET HEAD M3 X 10', shapes=scr),
             dict(item=4, qty=1, pn='K', desc='RELAY', shapes=[relay])]
    spec = dict(title='T', pn='T-400', items=items, units='mm', exploded=dict(move=[(3, (0, 0, 30)), (2, (0, 0, 20))]),
                label_views=[dict(view='top', hide=[2, 3], labels=[dict(item=4, index=0, text='K1 FUEL PUMP RELAY')],
                                  wires=[dict(at=(30, -20, 4), text='RELAY 87 - PUMP +12 V')])])
    asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    assert json.load(open(tmp_path / 't.checks.json'))['ok']
    n_balloons = n_found = 0
    for sh in capture:
        assert leader_problems(sh) == []
        found = balloon_leaders(sh)
        n_balloons += sum(len(v) for v in sh.anch['balloon'].values()); n_found += len(found)
        for num, tip, start in found:
            assert arrow_ok(sh, tip, start), f"item {num} balloon leader ends without the arrowhead"
    assert n_balloons >= 5 and n_found == n_balloons                # every balloon has its one leader, each checked
    assert sum(len(sh.leaders) for sh in capture) >= n_balloons + 1  # + the wire label


def _bracket(tmp_path):
    with BuildPart() as bp:
        Box(100, 60, 12)
        fillet(bp.edges().filter_by(Axis.Z), 8)
        with Locations((0, 0, 6)):
            with GridLocations(70, 36, 2, 2):
                Hole(4)
    f = str(tmp_path / 'b.step'); export_step(bp.part, f)
    return f


def _circles(sh):
    """(centre, radius) of every circle drawn on the sheet, whole or in arcs."""
    out = []
    for it in sh.items:
        if it[0] == 'pl' and len(it[1]) >= 5:
            p = np.asarray(it[1], float); k, *_ = np.linalg.lstsq(np.c_[2 * p, np.ones(len(p))], (p ** 2).sum(axis=1), rcond=None)
            q = math.sqrt(max(k[2] + k[0] ** 2 + k[1] ** 2, 0))
            if q < 50 and np.abs(np.linalg.norm(p - k[:2], axis=1) - q).max() < 0.02:
                out.append((k[:2], q))
    return out


def test_part_callouts_notes_and_flags_all_end_in_arrowheads(tmp_path, capture):
    spec = dict(file=_bracket(tmp_path), pn='T-401', title='T-401 BRACKET', material='6061-T6', process='machined',
                process_confirmed=True, notes=['ANODIZE CLEAR.', 'MARK P/N.'],
                note_flags=[dict(note=2, view='front', at=(0, -30, 12))],
                dims=[('note', 'top', (20, 30, 12), 'MARK HERE', 18, 14)])
    part.make_part(spec, str(tmp_path / 'p.pdf'))
    ck = json.load(open(tmp_path / 'p.checks.json'))
    assert ck['ok'] and ck['note_flag_problems'] == []
    sh = capture[0]
    assert leader_problems(sh) == []
    texts = [str(it[3]) for it in sh.items if it[0] == 'tx']
    assert '4X ⌀8 THRU' in texts and '4X R8' in texts                # the hole and radius callouts are there
    assert ck['leaders_not_bent'] == []
    hole = next(ld for ld in sh.leaders if ld.name == '4X ⌀8 THRU')
    d = (hole.tip - hole.frm) / np.linalg.norm(hole.tip - hole.frm)
    assert any(np.linalg.norm(hole.tip + d * q - c) < 0.05 for c, q in _circles(sh))  # aimed at the hole's centre
    assert len(sh.leaders) >= 4                                     # hole callout, radius callout, the note, the flag


@pytest.mark.parametrize('dy, ready', [(0, False), (14, True)])
def test_a_drawing_with_a_straight_leader_is_not_ready_until_it_bends(tmp_path, dy, ready):
    """the same drawing twice: a typed note level with its feature gives a straight leader; higher up it bends."""
    spec = dict(file=_bracket(tmp_path), pn='T-402', title='T-402 BRACKET', material='6061-T6', process='machined',
                process_confirmed=True, dims=[('note', 'top', (50, 0, 6), 'MARK HERE', 30, dy)])
    part.make_part(spec, str(tmp_path / 'p.pdf'))
    ck = json.load(open(tmp_path / 'p.checks.json'))
    assert [b['leader'] for b in ck['leaders_not_bent']] == ([] if ready else ['MARK HERE'])
    assert ck['ready'] is ready, ck['open_items']
    assert any(i['rule'] == '108a' for i in ck['open_items']) is (not ready)


def test_weldment_balloons_and_weld_arrows_all_end_in_arrowheads(tmp_path, capture):
    import make_sample
    SM.make_weldment(make_sample.wm201_spec(str(tmp_path)), str(tmp_path / 'w.pdf'))
    ck = json.load(open(tmp_path / 'w.checks.json'))
    assert ck['ok'] and ck['not_ballooned_items'] == []
    sh = capture[0]
    assert leader_problems(sh) == []
    assert len(sh.leaders) >= ck['welds'] + len(ck['cut_list'])     # one per weld symbol, one per item balloon


# ---------- no leader can skip the shared arrowhead ----------
# Arrowheads and filled triangles that are NOT annotation leaders: dimension and angle arrows, section view arrows,
# hole table origin arrows, the grain arrow, a 3D print's build direction arrow, the weld field flag. Anything else must draw its leader with Sheet.leader.
NOT_LEADERS = {('dwg.py', 'Sheet.arrow', 'tri'): 1, ('dwg.py', 'Sheet.leader', 'arrow'): 1, ('dwg.py', 'dim_lin', 'arrow'): 4, ('dwg.py', 'dim_aligned', 'arrow'): 4,
               ('part.py', '_part_sheet', 'arrow'): 1, ('partdims.py', 'ang', 'arrow'): 1, ('auxview.py', '_arrow', 'arrow'): 1,
               ('partdims.py', 'htable', 'arrow'): 1, ('sheetmetal.py', 'grain_arrow', 'arrow'): 2, ('part.py', 'build_mark', 'arrow'): 2,
               ('sheetmetal.py', 'weld_symbol', 'tri'): 1}


def test_every_other_arrowhead_is_a_known_non_leader():
    found = {}
    for f in sorted(glob.glob(os.path.join(DRAWING, '*.py'))):
        stack = []

        class V(ast.NodeVisitor):
            def visit_FunctionDef(s, n):
                stack.append(n.name); s.generic_visit(n); stack.pop()
            visit_ClassDef = visit_FunctionDef

            def visit_Call(s, n):
                if isinstance(n.func, ast.Attribute) and n.func.attr in ('arrow', 'tri'):
                    k = (os.path.basename(f), '.'.join(stack), n.func.attr); found[k] = found.get(k, 0) + 1
                s.generic_visit(n)
        V().visit(ast.parse(open(f, encoding='utf-8').read()))
    extra = {k: v for k, v in found.items() if NOT_LEADERS.get(k, 0) < v}
    assert extra == {}, ("an arrowhead or triangle drawn outside the known non-leader spots: draw an annotation leader "
                         f"with Sheet.leader so it gets the one arrowhead (DRAWING-RULES 108): {extra}")
