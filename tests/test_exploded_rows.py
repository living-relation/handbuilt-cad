"""Exploded views on assembly drawings (DRAWING-RULES 25a, 25b, 25c) and sub-assemblies on the BOM (102b). The owner, 2026-12-26: "Do
not explode components that are not listed individually on the BOM". The master lists the pump sub-assembly as one row, so a view
that pulls its bracket out is refused; the sub-assembly's own drawing, whose BOM lists the bracket, may."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Align, Box, Compound, Cylinder, Pos, Rotation  # noqa: E402
import asm  # noqa: E402
import explode  # noqa: E402
import part  # noqa: E402

MIN = (Align.MIN, Align.MIN, Align.MIN)
UP = (0, 0, 40)


def _pump(x=0):
    """a sub-assembly of a bracket, a motor and two equal pins."""
    return [Pos(x + 10, 10, 4) * Box(30, 30, 3, align=MIN), Pos(x + 25, 25, 7) * Cylinder(8, 20, align=(Align.CENTER, Align.CENTER, Align.MIN)),
            Pos(x + 14, 14, 7) * Cylinder(1.5, 6, align=(Align.CENTER, Align.CENTER, Align.MIN)),
            Pos(x + 36, 36, 7) * Cylinder(1.5, 6, align=(Align.CENTER, Align.CENTER, Align.MIN))]


def _master():
    base = Box(100, 50, 4, align=MIN)
    scr = [Pos(x, y, 4) * Cylinder(2, 5, align=(Align.CENTER, Align.CENTER, Align.MIN)) for x in (60, 90) for y in (10, 40)]
    return [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base]), dict(item=2, qty=1, pn='A-2', desc='PUMP ASSEMBLY', shapes=_pump()),
            dict(item=3, qty=4, pn='P-3', desc='PIN', shapes=scr)]


def _make(tmp_path, items, **kw):
    out = str(tmp_path / 'a.pdf')
    try:
        return asm.make_assembly(dict(dict(title='SKID', pn='T-25', items=items, units='mm'), **kw), out), None
    except explode.ExplodedRowError as e:
        return json.loads((tmp_path / 'a.checks.json').read_text()), e


def test_a_master_that_moves_whole_rows_passes(tmp_path):
    its = _master()
    rep, err = _make(tmp_path, its, exploded=dict(move=[(2, UP), (3, UP)]), asked_for=dict(build_steps='TP'), stage_sheets=[[dict(no=1, title='SET THE PUMP', base=[1], move=[(2, UP)])]])
    assert err is None and rep['ok'] and rep['explode_problems'] == []


@pytest.mark.parametrize('where', ['exploded', 'stage_sheets'])
def test_a_master_that_takes_a_sub_assembly_apart_is_refused(tmp_path, where):
    its = _master(); br, *rest = its[1]['shapes']
    st = dict(no=1, title='BUILD THE PUMP', base=[1], custom=[(2, br, (0, 0, 20))] + [(2, s, UP) for s in rest])
    rep, err = _make(tmp_path, its, asked_for=dict(build_steps='TP'), **{where: st if where == 'exploded' else [[st]]})
    assert err is not None and 'item 2' in str(err) and 'its own drawing' in str(err)
    assert not rep['ok'] and {(p['item'], p['problem']) for p in rep['explode_problems']} == {(2, 'split')}
    assert os.path.isfile(tmp_path / 'a.pdf')      # the sheets are still written, to look at what is wrong


def test_the_sub_assembly_drawing_explodes_its_own_rows(tmp_path):
    b, m, p1, p2 = _pump()
    its = [dict(item=1, qty=1, pn='P-21', desc='BRACKET', shapes=[b]), dict(item=2, qty=1, pn='P-22', desc='MOTOR', shapes=[m]),
           dict(item=3, qty=2, pn='P-23', desc='PIN', shapes=[p1, p2])]
    rep, err = _make(tmp_path, its, exploded=dict(move=[(2, UP), (3, (0, 0, 20))]))
    assert err is None and rep['ok'] and rep['explode_problems'] == []


def _probs(its, custom):
    return [(p['item'], p['problem']) for p in explode.check(its, [('V', dict(custom=custom))])]


def test_copies_of_a_row_may_move_apart_but_not_pieces_of_a_copy():
    its = _master(); s = its[2]['shapes']
    assert _probs(its, [(3, s[0], UP), (3, s[1], UP), (3, s[2], (30, 0, 0)), (3, s[3], (30, 0, 0))]) == []       # one of four pins
    two = [dict(item=1, qty=2, desc='PUMP ASSEMBLY', shapes=_pump() + _pump(50))]
    a, b = two[0]['shapes'][:4], two[0]['shapes'][4:]
    assert _probs(two, [(1, x, UP) for x in a] + [(1, x, (0, 0, -40)) for x in b]) == []                         # each pump whole
    assert _probs(two, [(1, Compound(a), UP)]) == []                                                             # given as one shape
    assert _probs(two, [(1, a[0], UP)]) == [(1, 'split')] and _probs(two, [(1, a[2], UP), (1, a[3], UP)]) == [(1, 'split')]
    one = [dict(item=1, qty=1, desc='PIN PAIR', shapes=_pump()[2:])]
    assert _probs(one, [(1, one[0]['shapes'][0], UP)]) == [(1, 'split')]                                         # equal solids, one copy
    assert _probs([dict(its[1], qty='A/R')], [(2, its[1]['shapes'][0], UP)]) == [(2, 'split')]


def test_a_shape_that_is_not_in_the_row_and_an_item_with_no_row():
    its = _master()
    assert _probs(its, [(3, its[1]['shapes'][0], UP)]) == [(3, 'not_in_row')]
    with pytest.raises(explode.ExplodedRowError, match='does not list'):
        explode.check(its, [('EXPLODED VIEW', dict(move=[('2.1', UP)]))])


def test_a_row_gets_one_dotted_line_per_copy():
    its = _master()
    assert len(asm.exploded_shapes(its, dict(move=[(2, UP)]))[2]) == 1 and len(asm.exploded_shapes(its, dict(move=[(3, UP)]))[2]) == 4
    assert len(explode.line_shapes(dict(qty=2, shapes=_pump() + _pump(50)))) == 2


def test_a_copy_that_moves_is_not_drawn_in_its_place_too():
    its = _master(); s = its[2]['shapes']
    shs, moving, _ = asm.exploded_shapes(its, dict(base=[1, 3], custom=[(3, s[0], UP)]))
    assert len(moving) == 1 and len(shs) == 5 and not any(x is s[0] for x in shs)      # base, three pins in place, one moved


def test_install_steps_on_a_part_drawing_follow_the_same_rule(tmp_path):
    its = _master(); from build123d import export_step
    f = str(tmp_path / 'b.step'); export_step(its[0]['shapes'][0], f)
    st = [dict(no=1, title='FIT THE BRACKET', base=[1], custom=[(2, its[1]['shapes'][0], UP)])]
    with pytest.raises(explode.ExplodedRowError, match='item 2'):
        part.make_part(dict(file=f, pn='P-1', title='BASE', material='6061', process='mill', process_confirmed=True, model_units='mm',
                            stage_items=its, asked_for=dict(build_steps='TP'), stage_sheets=[st]), str(tmp_path / 'b.pdf'))
    assert not json.loads((tmp_path / 'b.checks.json').read_text())['ok']


# ---- how parts move (DRAWING-RULES 25b)
def _screw(x=0, up=True, set_=False):
    """a socket head screw along Z, head on top (or below), 12 long."""
    s = Pos(x, 0, 0) * Cylinder(2, 12) if set_ else Pos(x, 0, 0) * Cylinder(2, 12) + Pos(x, 0, 8 if up else -8) * Cylinder(3.5, 4)
    return s


def _move(it, vec, *others):
    items = [it] + [dict(item=k + 90, qty=1, desc='COVER', shapes=[Pos(0, 50, 0) * Box(5, 5, 5)]) for k in range(len(others))]
    return [(p['item'], p['problem']) for p in explode.check(items, [('V', dict(move=[(it['item'], vec)] + [(k + 90, v) for k, v in enumerate(others)]))])]


def _row(shape, desc='PART', **kw):
    return dict(dict(item=1, qty=1, pn='P-1', desc=desc, shapes=[shape]), **kw)


def test_a_part_never_moves_on_a_diagonal_but_may_take_straight_steps():
    box = _row(Box(10, 10, 10))
    assert _move(box, (30, 20, 40)) == [(1, 'diagonal')] and _move(box, (30, 0, 40)) == [(1, 'diagonal')]
    assert _move(box, (0, 0, 40)) == [] and _move(box, [(0, 0, 40), (30, 0, 0)]) == []
    tilted = _row(Rotation(0, 30, 0) * Box(10, 10, 10))          # a part on a slanted face installs square to that face
    assert _move(tilted, (20, 0, 20 * 3 ** .5)) == [] and _move(tilted, (20, 0, 20)) == [(1, 'diagonal')]


def test_a_screw_backs_out_along_its_axis_head_first():
    scr = lambda **k: _row(_screw(**k), desc='Socket Head Screw, M4 x 0.7')
    assert _move(scr(), (0, 0, 30)) == [] and _move(scr(up=False), (0, 0, -30)) == []
    assert _move(scr(), (0, 0, -30)) == [(1, 'wrong_way')] and _move(scr(up=False), (0, 0, 30)) == [(1, 'wrong_way')]
    assert _move(scr(), (30, 0, 0)) == [(1, 'not_along_axis')]
    assert _move(scr(), [(0, 0, 30), (30, 0, 0)]) == [] and _move(scr(), [(30, 0, 0), (0, 0, 30)]) == [(1, 'not_along_axis')]
    assert _move(scr(), (30, 0, 0), (30, 0, 0)) == [(1, 'not_along_axis')]      # a cover elsewhere on the same path does not hold it
    assert _move(scr(set_=True), (0, 0, -30)) == []              # no head: either end
    nut = _row(Box(7, 7, 3) - Cylinder(2, 3), desc='Hex Nut, M4 x 0.7')
    assert _move(nut, (0, 0, -30)) == [] and _move(nut, (0, 30, 0)) == [(1, 'not_along_axis')]


SCREW = 'Socket Head Screw, M4 x 0.7'


def _plate(z0, z1, size=20):
    """a plate with a clearance hole for the screw of _screw() (its shank is z -6 to 6, its head above that)."""
    return Pos(0, 0, (z0 + z1) / 2) * (Box(size, size, z1 - z0) - Cylinder(2.2, 50))


def _with(vec, parts, base=(), up=True, **kw):
    """problems of item 1, a screw that takes the same path as `parts`, with `base` left in place."""
    its = [_row(_screw(up=up), desc=SCREW, **kw)] + [dict(item=k + 2, qty=1, desc='PLATE', shapes=[p]) for k, p in enumerate([*parts, *base])]
    n = len(parts)
    st = dict(move=[(k + 1, vec) for k in range(n + 1)], base=[k + 2 for k in range(n, n + len(base))])
    return [(p['item'], p['problem']) for p in explode.check(its, [('V', st)])]


def test_a_screw_that_moves_with_another_part_is_checked_when_something_else_holds_it():
    cover, under, lug = _plate(3, 6), _plate(-4, 3), _plate(-5, -4)
    assert _with((30, 0, 0), [cover]) == [] and _with((0, 0, -30), [cover]) == []          # fitted in its cover before this step
    assert _with((0, 0, 30), [cover], [under]) == []                                       # backs out with its cover
    assert _with((30, 0, 0), [cover], [under]) == [(1, 'not_along_axis')]                  # sideways out of the part under it
    assert _with((0, 0, -30), [lug], [under]) == [(1, 'wrong_way')]                        # the head would go through that part
    slot = under - Pos(10, 0, 0) * Box(20, 4.4, 50)
    assert _with((-30, 0, 0), [cover], [slot]) == []                                       # an open slot lets it out sideways


def test_every_copy_of_a_screw_is_checked():
    a, b = _screw(), _screw(x=40, up=False)          # the second one has its head below
    row = dict(item=1, qty=2, pn='P-1', desc=SCREW, shapes=[a, b])
    got = explode.check([row], [('V', dict(move=[(1, (0, 0, 30))]))])
    assert [(p['problem'], [w[0] for w in p['where']]) for p in got] == [('wrong_way', [40.0])]
    assert 'Copies at' not in explode.WHY['wrong_way'] and explode.report('T-1', got)['explode_problems'][0]['rule'] == '25b'
    each = lambda u, v: [p['problem'] for p in explode.check([row], [('V', dict(custom=[(1, a, u), (1, b, v)]))])]
    assert each(UP, (0, 0, -40)) == [] and each(UP, UP) == ['wrong_way'] and each((0, 0, -40), UP) == ['wrong_way'] * 2
    lying = Pos(40, 0, 0) * Rotation(0, 90, 0) * _screw()
    row = dict(row, shapes=[a, lying])
    assert [p['problem'] for p in explode.check([row], [('V', dict(move=[(1, UP)]))])] == ['not_along_axis']


def test_a_bolt_dropped_in_head_first_backs_out_point_first_when_its_row_says_why():
    why = dict(head_first='head sits in the pocket, nut on top')
    down, up = (0, 0, -30), (0, 0, 30)
    assert _with(up, [], up=False) == [(1, 'wrong_way')] and _with(up, [], up=False, **why) == []
    assert _with(down, [], up=False, **why) == [(1, 'wrong_way_head_first')]
    assert _with(up, [], up=False, head_first=True) == _with(up, [], up=False, head_first=' ') == [(1, 'wrong_way')]       # no reason given
    row = _row(_screw(), desc=SCREW, **why)
    assert explode.report('T-1', [], items=[row, _row(Box(1, 1, 1), **why)])['head_first_screws'] == [dict(item=1, why=why['head_first'])]


def _seated(vec, blocks, base=True, **kw):
    """seated_screw_problems of a screw with its head below (z -10), drawn in place in step 1."""
    its = [_row(_screw(up=False), desc=SCREW, **kw)] + [dict(item=k + 2, qty=1, desc='DECK', shapes=[b]) for k, b in enumerate(blocks)]
    rest = [k + 2 for k in range(len(blocks))]
    st = dict(no=1, base=rest + [1]) if base else dict(no=1, base=rest, custom=[(1, its[0]['shapes'][0], vec)])
    return [p['problem'] for p in explode.seated(its, [('STEP 1', st), ('STEP 2', dict(no=2, base=rest + [1]))])]


@pytest.mark.parametrize('base', [True, False])
def test_a_bolt_drawn_in_place_needs_a_way_in(base):
    """ST185-FB-100B: three stud bolts dropped in head first were drawn seated, so nothing looked at their direction."""
    pocket = Pos(0, 0, -10) * Box(30, 30, 12) - Pos(0, 0, -5) * Cylinder(3.8, 10)            # closed under the head (z -10), open above
    why = dict(head_first='head sits in the pocket, nut on top')
    assert _seated((0, 0, 0), [pocket], base) == ['no_way_in_head_side'] and _seated((0, 0, 0), [pocket], base, **why) == []
    deck = _plate(-6, 3)                                                                     # a plain hole, head below it
    assert _seated((0, 0, 0), [deck], base) == [] and _seated((0, 0, 0), [deck], base, **why) == ['no_way_in_point_side']
    assert _seated((0, 0, 0), [pocket, deck], base, **why) == ['no_way_in_point_side']       # boxed in on both sides
    assert _seated((0, 0, 0), [Pos(0, 0, -40) * Box(30, 30, 4)], base) == []                 # far enough away to get it in


def test_a_bolt_that_a_view_pulls_out_is_checked_there_only():
    pocket = Pos(0, 0, -10) * Box(30, 30, 12) - Pos(0, 0, -5) * Cylinder(3.8, 10)
    its = [_row(_screw(up=False), desc=SCREW), dict(item=2, qty=1, desc='DECK', shapes=[pocket])]
    st = ('STEP 1', dict(no=1, base=[1, 2]))
    assert explode.seated(its, [('EXPLODED VIEW', dict(base=[2], move=[(1, UP)])), st]) == []
    assert explode.seated(its, [('EXPLODED VIEW', dict(base=[1, 2]))]) == []                 # not an install step
    two = [dict(its[0], qty=2, shapes=[_screw(up=False), _screw(x=60)]), its[1]]
    got = explode.seated(two, [st])
    assert [(p['item'], p['view'], [w[0] for w in p['where']]) for p in got] == [(1, 'STEP 1', [0.0])]
    import gate
    i, = gate.found(explode.report('T-1', [], items=two, vs=[st]))
    assert i['rule'] == '25b' and 'head_first' in i['fix'] and 'item 1' in i['text']


def _mixed(at=None, vec=(0, 0, 75), why='head down in the pocket'):
    """a row of three bolts: one seated head down in a closed pocket, two flange bolts that step 2 pulls out. (refused, held)"""
    pocket = Pos(20, 0, -10) * Box(30, 30, 12) - Pos(20, 0, -5) * Cylinder(3.8, 10)
    s = [_screw(x=20, up=False), _screw(x=84.5), _screw(x=168.5)]
    row = dict(item=1, qty=3, pn='P-1', desc=SCREW, shapes=s)
    if at is not None:
        row['head_first'] = dict(why=why, at=at) if at != 'row' else why
    its = [row, dict(item=2, qty=1, desc='DECK', shapes=[pocket])]
    vs = [('STEP 1', dict(no=1, base=[2], custom=[(1, s[0], (0, 0, 0))])), ('STEP 2', dict(no=2, base=[2, 1], custom=[(1, x, vec) for x in s[1:]]))]
    rep = explode.report('T-1', explode.check(its, vs), items=its, vs=vs)
    return [p['problem'] for p in rep['explode_problems']], [p['problem'] for p in rep['seated_screw_problems']]


def test_one_row_may_hold_bolts_that_go_in_both_ways():
    """ST185-FB-100B item 15: one bolt head down in a hex pocket, two flange bolts pulled out on their head side."""
    assert _mixed() == ([], ['no_way_in_head_side'])
    assert _mixed('row') == (['wrong_way_head_first'], [])                                   # in words alone it is for the whole row
    assert _mixed([(20, 0)]) == _mixed((20, 0)) == _mixed([[20.3, 0, -2]]) == ([], [])
    assert _mixed([(20, 0)], vec=(0, 0, -75)) == (['wrong_way'], [])                         # a flange bolt moved point first
    assert _mixed([(20, 0), (84.5, 0)]) == (['wrong_way_head_first'], [])
    assert _mixed([(30, 0)]) == ([], ['no_way_in_head_side', 'head_first_at_no_copy'])       # a place with no bolt
    assert _mixed([]) == _mixed([(20, 0)], why=' ') == ([], ['no_way_in_head_side'])         # no place, or no reason


def test_a_turned_part_is_refused():
    b = Box(30, 10, 4); turned = Rotation(0, 0, 90) * b
    assert [(p['item'], p['problem']) for p in explode.check([_row(b)], [('V', dict(custom=[(1, turned, UP)]))])] == [(1, 'turned')]
    assert explode.check([_row(b)], [('V', dict(custom=[(1, b, UP)]))]) == []


def _lines(items, move):
    import dwg
    shs, _, pairs = asm.exploded_shapes(items, dict(base=[], move=move))
    v = dwg.View(Compound(shs), 'front', 1.0); v.place(200, 140); sh = dwg.Sheet(); n0 = len(sh.items)
    asm.explode_lines(sh, v, pairs)
    return len(sh.items) - n0


def test_a_path_with_a_corner_has_two_lines_and_lines_on_top_of_each_other_are_one():
    b = _row(Box(10, 10, 10))
    assert _lines([b], [(1, [(0, 0, 40), (60, 0, 0)])]) == 2
    stack = [_row(Pos(0, 0, 5 * k) * Box(10, 10, 4), item=k) for k in (1, 2, 3)]
    assert _lines(stack, [(1, (0, 0, 20)), (2, (0, 0, 40)), (3, (0, 0, 60))]) == 1
    side = [_row(Pos(30 * k, 0, 0) * Box(10, 10, 4), item=k) for k in (1, 2, 3)]
    assert _lines(side, [(k, (0, 0, 40)) for k in (1, 2, 3)]) == 3


# ---- every assembly has an exploded view (25c), a sub-assembly is one BOM row (102b)
def test_an_assembly_with_no_exploded_view_is_refused(tmp_path):
    rep, err = _make(tmp_path, _master())
    assert err is not None and 'no exploded view' in str(err) and not rep['ok'] and os.path.isfile(tmp_path / 'a.pdf')
    assert explode.need_view(_master()[:1], []) == []                                 # one modeled row: nothing to pull apart
    assert explode.need_view(_master(), [('STEP 1', dict(base=[1, 2]))]) != []        # a step that moves nothing is not one


def _step(tmp_path, sub):
    from build123d import export_step
    base, pump = _master()[0]['shapes'][0], _pump()
    kids = [Compound(label='PUMP', children=pump)] if sub else pump
    f = str(tmp_path / 'm.step'); export_step(Compound(label='SKID', children=[base] + kids), f)
    return f


def _loose():
    b, m, p1, p2 = _pump(); base = _master()[0]
    return [base] + [dict(item=k, qty=len(s), pn=f'P-2{k}', desc=d, shapes=s) for k, d, s in ((2, 'BRACKET', [b]), (3, 'MOTOR', [m]), (4, 'PIN', [p1, p2]))]


def test_a_sub_assembly_listed_as_loose_rows_is_refused(tmp_path):
    f = _step(tmp_path, True); out = str(tmp_path / 'a.pdf'); ex = dict(move=[(k, UP) for k in (2, 3, 4)])
    with pytest.raises(explode.BomRowError, match='PUMP'):
        asm.make_assembly(dict(title='SKID', pn='T-25', items=_loose(), units='mm', file=f, exploded=ex), out)
    rep = json.loads((tmp_path / 'a.checks.json').read_text())
    assert not rep['ok'] and rep['bom_tree'] == 'checked'
    assert rep['bom_row_problems'] == [dict(problem='sub_assembly_as_loose_rows', sub_assembly='PUMP', items=[2, 3, 4])]
    assert explode.bom_rows(_master(), f) == dict(bom_row_problems=[], bom_tree='checked')


def test_a_flat_model_or_no_model_says_what_was_checked(tmp_path):
    assert explode.bom_rows(_loose(), _step(tmp_path, False)) == dict(bom_row_problems=[], bom_tree='the assembly STEP has no sub-assemblies')
    assert explode.bom_rows(_loose())['bom_tree'].startswith('not checked')
    far = [dict(_loose()[0], shapes=[Pos(500, 0, 0) * Box(1, 1, 1)])]
    assert 'not found among' in explode.bom_rows(far, _step(tmp_path, True))['bom_tree']
    assert explode.bom_rows([dict(item='2.1', desc='BRACKET')])['bom_row_problems'] == [dict(problem='indented_row', item='2.1', sub_assembly='item 2')]


def test_the_gate_names_the_rule_and_the_fix_of_each_problem():
    """an open item sends the reader to the right rule, not always to 25a (DRAWING-RULES 111)."""
    import gate
    assert set(explode.FIX) == set(explode.WHY)
    rep = explode.report('T-1', [dict(view='EXPLODED', item=2, problem='diagonal'), dict(view=None, item=None, problem='no_exploded_view')])
    got = [(i['rule'], i['fix']) for i in gate.found(rep)]
    assert got == [('25b', explode.FIX['diagonal']), ('25c', explode.FIX['no_exploded_view'])]
