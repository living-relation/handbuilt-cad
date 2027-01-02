"""An assembly's tolerance block is never tighter than a part in it (DRAWING-RULES 58e; the owner, 2027-01-01)."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402


def row(process=None, n=1, **k):
    return dict(item=n, qty=1, pn=f'P-{n}', desc='PLATE', process=process, **k)


def rows(t):
    return [l.split('±')[1] for l in t.split('\n') if l.strip().startswith(('.X', 'X ', 'X.X'))]


@pytest.mark.parametrize('u', ['in', 'mm'])
@pytest.mark.parametrize('key', sorted(dwg.TOL_CLASS))
@pytest.mark.parametrize('mat', [None, 'PA12', '6061-T6'])
def test_no_part_is_looser_than_its_assembly(u, key, mat):
    asm = rows(dwg.tol_block(u, 'assembly', items=[row('mill'), row(key, 2, mat=mat)]))
    for t in (None, 50.0):
        part = rows(dwg.tol_block(u, key, mat, t_mm=t))
        assert all(float(a) >= float(p) for a, p in zip(asm, part)), (key, asm, part)


def test_the_loosest_part_sets_each_row():
    b = lambda *ps: dwg.tol_block('mm', 'assembly', items=[row(p, i) for i, p in enumerate(ps, 1)])
    assert b('mill', 'turn') == dwg.tol_block('mm', 'mill')
    assert b('mill', 'laser, press_brake') == b('mill', 'saw, press_brake') == dwg.tol_block('mm', 'press_brake')
    assert b('mill', 'press_brake', 'welded_sheet') == dwg.tol_block('mm', 'welded_sheet')
    assert b(['mill', 'large_weldment']) == dwg.tol_block('mm', 'large_weldment')      # a sub-assembly names every process in it
    assert 'ANGLES ±2°' in dwg.tol_block('mm', 'assembly', items=[row('press_brake', long_bends=True)])


def test_bought_parts_and_fasteners_set_nothing():
    items = [row('mill'), dict(item=2, pn='SHCS-M5', desc='SCREW, M5', qty=4), row(None, 3, mfr='ABC-1'), row(None, 4, mat='PURCHASED'), row('harness', 5)]
    assert dwg.tol_block('in', 'assembly', items=items) == dwg.tol_block('in', 'mill') and dwg.asm_unknown(items) == []


def test_a_part_with_no_process_counts_as_bent_and_is_listed():
    items = [row('mill'), row(None, 2, mat='6061-T6'), row(None, 3, mat='PA12, MJF')]
    assert dwg.asm_unknown(items) == [dict(item=2, pn='P-2')]
    assert dwg.tol_block('mm', 'assembly', items=items[:2]) == dwg.tol_block('mm', 'press_brake')
    assert dwg.asm_part(items[2]) == ('PA12, MJF', 'PA12, MJF')


def test_an_mjf_part_brings_its_percent_line():
    t = dwg.tol_block('mm', 'assembly', items=[row('mill'), row('mjf', 2)])
    assert 'OR ±0.3% OF SIZE IF LARGER' in t and rows(t) == ['0.5', '0.4', '0.30']


def test_welded_without_the_kind_asks():
    with pytest.raises(dwg.ProcessQuestion):
        dwg.tol_block('mm', 'assembly', items=[row('weldment')])


def test_a_parts_own_block_counts_as_it_is():
    """the engineer's own block on a part is what that part holds, tighter or looser than its process row."""
    own = 'DIMENSIONS ARE IN MILLIMETERS\nTOLERANCES:\n  X     ±0.5\n  X.X   ±0.25\n  X.XX  ±0.15\n  ANGLES ±1°'
    b = lambda *i: dwg.asm_rows(list(i))
    assert dwg.own_rows(own) == (0.5, 0.25, 0.15)
    assert b(row('mill'), row('saw, press_brake', 2, tol=own)) == (0.5, 0.25, 0.15) and dwg.asm_unknown([row(None, tol=own)]) == []
    assert b(row('mill'), row('mill', 2, tol=own.replace('±0.15', '±0.9'))) == (0.5, 0.25, 0.9)
    assert dwg.own_rows(dwg.tol_block('in', 'mill')) == pytest.approx((.254, .254, .127))
    with pytest.raises(ValueError, match='no readable rows'):
        dwg.own_rows('SEE NOTE 3')


OWN = 'DIMENSIONS ARE IN MILLIMETERS\nTOLERANCES:\n  X     ±3\n  X.X   ±2\n  X.XX  ±1'


@pytest.mark.parametrize('k', [dict(process='ASSEMBLY'), dict(process='sub-assembly, see own drawing'), dict(mat='ASSEMBLY'), dict()])
def test_a_sub_assembly_nobody_gave_a_process_is_listed(k):
    items = [row('mill'), row(**{'process': None, 'n': 2, **k})]
    assert dwg.asm_unknown(items) == [dict(item=2, pn='P-2')]
    assert dwg.tol_block('mm', 'assembly', items=items) == dwg.tol_block('mm', 'press_brake')
    items[1]['tol'] = OWN      # the block on its own drawing
    assert dwg.asm_unknown(items) == [] and dwg.asm_rows(items) == (3.0, 2.0, 1.0)


def test_a_row_that_says_generic_or_purchased_is_taken_at_its_word():
    assert dwg.asm_part(row('generic')) == ('generic', None)
    assert dwg.asm_part(row('purchased')) is None and dwg.asm_part(row('bought')) is None
    assert dwg.asm_part(row('milled from a purchased bar'))[0] and dwg.asm_part(row(None, mat='ROBOTS'))[0] is None


def test_the_percent_line_comes_from_a_parts_own_block_when_it_has_one():
    pct = lambda *i: [l.strip() for l in dwg.tol_block('mm', 'assembly', items=list(i)).split('\n') if '%' in l]
    assert pct(row('mjf', tol=OWN)) == []
    assert pct(row('mjf', tol=OWN + '\n  OR ±0.5% OF SIZE IF LARGER')) == ['OR ±0.5% OF SIZE IF LARGER']
    assert pct(row('mjf', tol=OWN), row('sla', 2)) == ['OR ±0.3% OF SIZE IF LARGER']
