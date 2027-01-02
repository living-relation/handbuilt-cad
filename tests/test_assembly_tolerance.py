"""Assemblies and sub-assemblies get no tolerances, their block refers to the component drawings (DRAWING-RULES 58e; the owner,
2027-01-02: "can't get tolerances because of stack up. Cables and diagrams do get their own tolerance blocks")."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Box, Pos  # noqa: E402
import asm  # noqa: E402
import dwg  # noqa: E402

BLOCK = "DIMENSIONS ARE IN {}\nTOLERANCES:\n  REFER TO COMPONENT DRAWINGS\nINTERPRET PER ASME Y14.5-2018"


@pytest.mark.parametrize('u,name', [('in', 'INCHES'), ('mm', 'MILLIMETERS')])
def test_an_assembly_and_an_assembled_board_refer_to_their_parts(u, name):
    for p in ('assembly', 'ASSEMBLY', 'pcb', 'PCBA'):
        assert dwg.tol_block(u, p) == BLOCK.format(name), p
    for p in ('harness', 'mill', 'welded_sheet', None):
        assert 'COMPONENT' not in dwg.tol_block(u, p), p


def _made(tmp_path, **kw):
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[Box(60, 40, 5)], process='mill'),
             dict(item=2, qty=1, pn='P-2', desc='COVER', shapes=[Pos(0, 0, 10) * Box(60, 40, 5)])]      # nobody says how it is made: not asked
    return asm.make_assembly(dict(dict(title='BOX', pn='T-58', items=items, units='mm', exploded=dict(base=[1], move=[(2, (0, 0, 40))])), **kw), str(tmp_path / 'a.pdf'))


def test_the_drawing_prints_it_and_asks_nothing(tmp_path):
    ck = _made(tmp_path, tol='DIMENSIONS ARE IN MILLIMETERS\nTOLERANCES:\n  X     ±3')
    assert ck['tol_block'] == BLOCK.format('MILLIMETERS') and ck['asm_tol_ignored'] is True
    assert not [i for i in ck['open_items'] if i['rule'].startswith('58')] and 'asm_process_missing' not in ck


def test_a_cable_keeps_its_own_block(tmp_path):
    assert _made(tmp_path, process='harness')['tol_block'] == dwg.tol_block('mm', 'harness')
    own = 'DIMENSIONS ARE IN MILLIMETERS\nTOLERANCES:\n  LENGTH +5'
    assert _made(tmp_path, process='wire harness', tol=own)['tol_block'] == own
