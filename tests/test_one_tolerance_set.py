"""A part made by more than one process has one set of tolerances, each row the looser of its processes (DRAWING-RULES 58b; the
owner's pick, 2026-12-26: "One set, the looser of the two"). No MACHINED column and no MACH mark; a tighter size carries the
engineer's own tolerance. Every value is rule 58's own."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Box, Cylinder, Pos, export_step  # noqa: E402
import dwg  # noqa: E402
import part  # noqa: E402
import sheetmetal as SM  # noqa: E402

P = lambda x, y, z=10: (x - 50, y - 30, z)
STD = dwg.TOL_STD


@pytest.mark.parametrize('note,looser', [
    ('laser, press_brake, mill', 'BENT'), ('waterjet, mill', 'CUT .010'), ('plasma, press_brake, turn', 'ROUGH'),
    ('welded_sheet, laser, press_brake, mill', 'ROUGH'), ('large_weldment, laser, press_brake, mill', 'LARGE WELDMENT'),
    ('mjf, mill', 'MJF Z'), ('fdm, machined', 'LAYER Z'),
    ('laser, mill', 'CAD'), ('laser cut, cnc machined', 'CAD')])
def test_a_part_made_two_ways_has_one_set_the_looser_of_the_two(note, looser):
    a, b, c = STD[looser]
    pct = [f"  OR ±{0.5 if 'fdm' in note else 0.3}% OF SIZE IF LARGER"] if looser.endswith(' Z') else []      # a 3D print's own line (58c)
    assert dwg.tol_block('mm', note).split('\n') == ['DIMENSIONS ARE IN MILLIMETERS', 'TOLERANCES:', f'  X     ±{a:g}', f'  X.X   ±{b if b == 0.25 else format(b, ".1f")}',
                                                     f'  X.XX  ±{c:.2f}', *pct, '  ANGLES ±1°', 'INTERPRET PER ASME Y14.5-2018']
    first = ', '.join(k for k in dwg.process_keys(note) if k not in ('mill', 'turn'))
    assert dwg.tol_block('in', note) == dwg.tol_block('in', first)      # the first steps are the looser ones: machining changes nothing


def test_sheet_metal_and_weldment_blocks_do_not_change_when_the_part_is_also_machined():
    for u in ('in', 'mm'):
        assert SM.sheet_tol_block(u, 1.5, process='mill') == SM.sheet_tol_block(u, 1.5)
        assert SM.weldment_tol_block(u, 'welded_sheet, mill') == SM.weldment_tol_block(u, 'welded_sheet')


def _draw(tmp_path, monkeypatch, **kw):
    p = Pos(50, 30, 5) * Box(100, 60, 10) - Pos(24, 55, 5) * Box(14, 10, 10) - Pos(62, 30, 5) * Cylinder(5, 10)
    f = str(tmp_path / 'p.step'); export_step(p, f)
    got = []; real = part.render
    monkeypatch.setattr(part, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    spec = dict(dict(file=f, pn='T-2', title='PLATE', material='A36 STEEL', process='waterjet, mill', process_confirmed=True,
                     units='mm', drawn='TT', ordinates=False), **kw)
    part.make_part(spec, str(tmp_path / 'a.pdf'))
    return [str(it[3]) for it in got[0].items if it[0] == 'tx'], json.loads((tmp_path / 'a.checks.json').read_text())


LIN = lambda **o: ('lin', 'top', P(17, 60), P(31, 60), 'h', 'above', o)


def test_the_drawing_has_one_set_and_no_mark_and_prints_the_engineers_own_tolerance(tmp_path, monkeypatch):
    t, ck = _draw(tmp_path, monkeypatch, dims=[LIN(suffix=' ±0.05')])
    assert '14 ±0.05' in t and not any('MACH' in x for x in t) and any(dwg.tol_block('mm', 'waterjet') in x for x in t)
    assert [x['text'] for x in ck['added_tolerances']] == ['14 ±0.05']


@pytest.mark.parametrize('kw', [dict(dims=[LIN(mach=True)]), dict(dims=[LIN()], tol_sets='two'), dict(extra_sheets=[dict(views=['top'], dims=[LIN(mach=True)])])])
def test_a_spec_that_still_asks_for_the_machined_column_stops(tmp_path, monkeypatch, kw):
    with pytest.raises(ValueError, match='one set of tolerances'):      # never a tight size that quietly takes the looser row
        _draw(tmp_path, monkeypatch, **kw)


def test_second_of_two_drawings_names_the_first(tmp_path, monkeypatch):
    t, _ = _draw(tmp_path, monkeypatch, dims=[LIN()], process='mill', made_from='T-2-FLAT')
    assert any('MADE FROM T-2-FLAT.' in x for x in t)
    assert dwg.made_from_note(dict(notes=['MADE FROM T-2-FLAT.'], made_from='T-2-FLAT')) == ['MADE FROM T-2-FLAT.']
    assert dwg.made_from_note(dict(notes=['A'])) == ['A']
