"""Metric decimals (DRAWING-RULES 50a; the owner, 2026-12-24, G1 a): one place on every size, two only for tight holes, so two
sides of one slot never take different tolerances because one of them is a round number."""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Box, Cylinder, Pos, export_step  # noqa: E402
import dwg  # noqa: E402
import part  # noqa: E402

P = lambda x, y, z=10: (x - 50, y - 30, z)          # a point of the plate, as the engine centres it
SLOT = ('ord', 'top', 'u', 'above', P(0, 60), [(P(17, 60), ''), (P(31.39, 60), '')])
NUM = re.compile(r'(?<![\d.])\d+\.\d+')


def _plate(tmp_path):
    """a plate with a slot whose two sides are at 17 and 31.39, two 6.02 mm holes and one 9.98 mm bore."""
    p = Pos(50, 30, 5) * Box(100, 60, 10) - Pos((17 + 31.39) / 2, 55, 5) * Box(31.39 - 17, 10, 10)
    for x, y, r in ((20.04, 15.06, 3.01), (80.04, 15.06, 3.01), (62.46, 40.12, 4.99)):
        p -= Pos(x, y, 5) * Cylinder(r, 10)
    f = str(tmp_path / 'p.step'); export_step(p, f)
    return f


def _draw(tmp_path, monkeypatch, dims=(SLOT,), **kw):
    got = []; real = part.render
    monkeypatch.setattr(part, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    spec = dict(file=_plate(tmp_path), pn='T-1', title='PLATE', material='6061-T6 ALUMINUM', process='machined', process_confirmed=True,
                units='mm', drawn='TT', dims=list(dims), **kw)
    part.make_part(spec, str(tmp_path / 'a.pdf'))
    return [str(it[3]) for it in got[0].items if it[0] == 'tx']


def _sizes(t):
    """the printed ordinates and hole sizes (the tolerance block and title block are words around a number)."""
    return [x for x in t if NUM.fullmatch(x)] + [m for x in t if '⌀' in x for m in NUM.findall(x)]


def test_every_size_prints_one_place(tmp_path, monkeypatch):
    t = _draw(tmp_path, monkeypatch)
    assert {'17.0', '31.4', '100.0', '60.0'} <= set(t) and '31.39' not in t
    assert all(len(x.split('.')[1]) == 1 for x in _sizes(t)), _sizes(t)
    assert '2X ⌀6.0 THRU' in t and '⌀10.0 THRU' in t
    assert (dwg.INCH_PLACES, dwg.MM_PLACES) == (3, None)                        # put back after the drawing


def test_tight_holes_print_two(tmp_path, monkeypatch):
    t = _draw(tmp_path, monkeypatch, tight_holes=[6.02])
    assert '2X ⌀6.02 THRU' in t and '⌀10.0 THRU' in t                             # size
    assert {'20.04', '80.04', '15.06', '62.5', '40.1', '17.0', '31.4'} <= set(t)  # and location, of the tight ones only


def test_named_ordinates_and_hole_tables_know_a_tight_hole(tmp_path, monkeypatch):
    """rule 50a covers the locations of a tight hole wherever they are printed; along its own axis it places nothing."""
    top = [(P(20.04, 15.06), 'A'), (P(62.46, 40.12), 'B')]
    dims = [('ord', 'top', 'u', 'below', P(0, 0), top), ('ord', 'front', 'v', 'left', P(0, 0, 0), [(P(0, 0), 'TOP')]),
            ('htable', 'top', P(0, 0), [('A1', top[0][0], '⌀6.02'), ('B1', top[1][0], '⌀10.0')], dict(at=(300, 200)))]
    t = _draw(tmp_path, monkeypatch, tight_holes=[6.02], dims=dims)
    assert any(x in ('A 20.04', '20.04 A') for x in t) and any(x in ('B 62.5', '62.5 B') for x in t)
    assert any(x in ('TOP 10.0', '10.0 TOP') for x in t)
    assert {'20.04', '15.06', '62.5', '40.1'} <= set(t)


def test_mm_places_changes_it(tmp_path, monkeypatch):
    t = _draw(tmp_path, monkeypatch, mm_places=2)
    assert {'17.00', '31.39'} <= set(t)


@pytest.mark.parametrize('mm, tight, want', [(1, False, '31.4'), (1, True, '31.39'), (2, False, '31.39'), (2, True, '31.39'), (None, False, '31.39')])
def test_dlen(mm, tight, want):
    with dwg.places(3, mm):
        assert dwg.dlen(31.39, u='mm', tight=tight) == want
        assert dwg.dlen(-0.001, u='mm') == {1: '0.0', 2: '0.00', None: '0.0'}[mm]
    assert dwg.MM_PLACES is None
