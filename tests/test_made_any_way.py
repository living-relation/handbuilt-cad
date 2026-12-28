"""A part is dimensioned the same however it is made: a 3D printed part and a part of any other process get every hole, slot
and radius with its place, like a machined one (DRAWING-RULES 50e; the owner, 2026-12-26, and his yes on the picture, 2026-12-28).
A purchased part keeps its lighter sheet."""
import os
import re
import sys

import pytest
from build123d import Cylinder, Pos

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
from test_open_bores_text_balloons import BLOCK, UP, draw  # noqa: E402, F401  (a fixture)
from test_slot_centers import slot  # noqa: E402

PART = BLOCK - slot(10, 5, 40, 12) - Pos(-40, -20, 0) * Cylinder(1, 20, align=UP) - Pos(30, -20, 0) * Cylinder(4, 20, align=UP) - Pos(50, 20, 0) * Cylinder(6, 20, align=UP)
CALLOUT = re.compile(r'SLOT|⌀|^(\dX )?R\d')


def sheet(draw, **kw):  # noqa: F811
    ck, got, words = draw(PART, **kw)
    return sorted(w for w in words if CALLOUT.search(w)), got, [w for w in words if re.fullmatch(r'\(\d+(\.\d+)?\)', w)], ck


@pytest.mark.parametrize('process, material', [('MJF, PA12', 'PA12'), ('FDM', 'PETG'), ('investment cast', 'A356'), ('injection molded', 'ABS')])
def test_any_made_part_reads_like_a_machined_one(draw, process, material):  # noqa: F811
    """"SolidWorks doesn't change the dimension styles or types because of how the part is processed" (the owner, 2026-12-26)."""
    want = sheet(draw, process='milled')[:3]; got = sheet(draw, process=process, material=material)
    assert got[:3] == want and got[3]['ready']
    calls, places, parens = want
    assert '2X R6' in calls and '⌀2 THRU' in calls and 'R6' in calls      # the slot's end radius (rule 53), the small hole and the open round cut
    assert len(places['top', 'x']) >= 5 and parens == []      # a place for each, and no size in parentheses


def test_a_purchased_part_keeps_its_lighter_sheet(draw):  # noqa: F811
    calls, places, parens, _ = sheet(draw, process='purchased')
    assert not any('SLOT' in c for c in calls) and '⌀2 THRU' not in calls and ('top', 'x') not in places and parens


def test_the_engineer_can_still_mark_one_size_as_reference(draw):  # noqa: F811
    _, _, words = draw(PART, process='MJF, PA12', material='PA12', ordinates=False, dims=[('lin', 'top', (-50, -30, 20), (50, -30, 20), 'h', 'below', {'text': '(100)'})])
    assert '(100)' in words
