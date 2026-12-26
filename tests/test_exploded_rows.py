"""An exploded view moves BOM rows, never pieces of one (DRAWING-RULES 25a; the owner, 2026-12-26: "Do not explode components
that are not listed individually on the BOM"). The master lists the pump sub-assembly as one row, so a view that pulls its
bracket out is refused; the sub-assembly's own drawing, whose BOM lists the bracket, may."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Align, Box, Compound, Cylinder, Pos  # noqa: E402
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
    rep, err = _make(tmp_path, its, exploded=dict(move=[(2, UP), (3, UP)]), stage_sheets=[[dict(no=1, title='SET THE PUMP', base=[1], move=[(2, UP)])]])
    assert err is None and rep['ok'] and rep['explode_problems'] == []


@pytest.mark.parametrize('where', ['exploded', 'stage_sheets'])
def test_a_master_that_takes_a_sub_assembly_apart_is_refused(tmp_path, where):
    its = _master(); br, *rest = its[1]['shapes']
    st = dict(no=1, title='BUILD THE PUMP', base=[1], custom=[(2, br, (0, 0, 20))] + [(2, s, UP) for s in rest])
    rep, err = _make(tmp_path, its, **{where: st if where == 'exploded' else [[st]]})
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
                            stage_items=its, stage_sheets=[st]), str(tmp_path / 'b.pdf'))
    assert not json.loads((tmp_path / 'b.checks.json').read_text())['ok']
