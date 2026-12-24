"""A part made by more than one process (DRAWING-RULES 58b; the owner, 2026-12-24: fit both tolerance blocks into one, two
drawings only when they can't fit). Machining that holds tighter than the first steps gets its own column; it applies only
to the dimensions the engineer marked MACH. Every value is rule 58's own."""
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


def _cols(block):
    """{row name: [values]} of a block's three rows."""
    return {ln.split()[0]: ln.split()[1:] for ln in block.split('\n')[2:5]}


@pytest.mark.parametrize('note,head,first,mach', [
    ('laser, press_brake, mill', 'CUT + BENT', 'ISO 2768-c', 'ISO 2768-m'),
    ('waterjet, mill', 'CUT', 'ISO 2768-c', 'ISO 2768-m'),
    ('plasma, press_brake, turn', 'CUT + BENT', 'ISO 2768-v', 'ISO 2768-m'),
    ('weldment, laser, press_brake, mill', 'WELDED', 'ISO 13920-B', 'ISO 2768-m'),
    ('mjf, mill', 'PRINTED', 'ISO 2768-c', 'ISO 2768-m'),
    ('fdm, machined', 'PRINTED', 'ISO 2768-v', 'ISO 2768-m')])
def test_tighter_machining_gets_its_own_column_with_rule_58_values_only(note, head, first, mach):
    s = dwg.tol_sets(note)
    assert s == dict(head=head, first=STD[first], mach=STD[mach])
    mm = dwg.tol_block('mm', note); inch = dwg.tol_block('in', note)
    for b in (mm, inch):
        lines = b.split('\n')
        assert len(lines) == 7 and lines[1].split() == ['TOLERANCES:', *head.split(), 'MACHINED', '(MACH)']      # same 7 lines as one set
        assert lines[5:] == ['  ANGLES ±1°', 'INTERPRET PER ASME Y14.5-2018']
        assert dwg.tol_text_h(lines) == dwg.tol_text_h(dwg.tol_block('in', 'mill').split('\n'))      # prints as large as one set
    a, b, c = STD[first]; x, y, z = STD[mach]
    assert _cols(mm) == {'X': [f'±{a:.0f}', f'±{x:.0f}'], 'X.X': [f'±{b:.1f}', f'±{y:.1f}'], 'X.XX': [f'±{c:.2f}', f'±{z:.2f}']}
    one = lambda n: _cols(dwg.tol_block('in', n))
    f_keys = ', '.join(k for k in dwg.process_keys(note) if k not in ('mill', 'turn'))
    assert _cols(inch) == {r: one(f_keys)[r] + one('mill')[r] for r in ('.X', '.XX', '.XXX')}      # each column is that step's own block


def test_columns_line_up_in_the_sheets_font():
    for u in ('in', 'mm'):
        ln = dwg.tol_block(u, 'laser, press_brake, mill').split('\n')[1:5]
        starts = lambda i: [dwg._tw(x[:x.index('±')] if i == 0 else x[:x.rindex('±')], 1.0) for x in ln[1:]]
        assert max(starts(0)) - min(starts(0)) < 0.45 and max(starts(1)) - min(starts(1)) < 0.45
        head1 = dwg._tw(ln[0][:ln[0].index('CUT')], 1.0); head2 = dwg._tw(ln[0][:ln[0].index('MACHINED')], 1.0)
        assert abs(head1 - starts(0)[0]) < 0.45 and abs(head2 - starts(1)[0]) < 0.45
        assert head1 - dwg._tw('TOLERANCES:', 1.0) > 1.0      # the column head never runs into TOLERANCES:


@pytest.mark.parametrize('note,material', [
    ('laser, mill', None), ('laser, press_brake', None), ('mill, turn', None), ('saw, mill', None), ('mill', None),
    ('mjf', None), ('weldment', None), ('assembly', None), ('mjf, mill', 'PA12 NYLON'), ('laser, press_brake, laser_engrave', None)])
def test_same_class_or_one_kind_of_step_keeps_the_one_set(note, material):
    assert dwg.tol_sets(note, material) is None
    b = dwg.tol_block('in', note, material)
    assert 'MACH' not in b and b.split('\n')[1] == 'TOLERANCES:' and b == dwg.tol_block('in', note, material, sets='shared')


def test_shared_rows_on_request_are_the_loosest_of_every_step():
    b = dwg.tol_block('in', 'laser, press_brake, mill', sets='shared')
    assert b == dwg.tol_block('in', 'laser, press_brake') and 'MACH' not in b
    assert dwg.tol_block('mm', 'laser, press_brake, mill', sets='two') == dwg.tol_block('mm', 'laser, press_brake, mill')
    with pytest.raises(ValueError, match='tol_sets'):
        dwg.tol_block('in', 'laser, mill', sets='three')


def test_sheet_metal_and_weldment_blocks_take_the_machined_column():
    t = SM.sheet_tol_block('in', 1.5, process='mill')
    assert t == dwg.tol_block('in', 'laser, press_brake, mill', t_mm=1.5) and 'MACHINED (MACH)' in t
    assert SM.sheet_tol_block('in', 1.5, process='mill', sets='shared') == SM.sheet_tol_block('in', 1.5)
    w = SM.weldment_tol_block('mm', 'mill')
    assert _cols(w)['X.XX'] == ['±1.00', '±0.20'] and SM.weldment_tol_block('mm', 'mill', 'shared') == SM.weldment_tol_block('mm')
    assert 'ANGLES ±2°' in SM.sheet_tol_block('in', 1.5, long_bends=True, process='mill')
    dwg.check_tol(t, 'in'); dwg.check_tol(w, 'mm')


def test_engraving_line_still_prints_under_two_sets():
    b = dwg.tol_block('in', 'laser, press_brake, mill, laser_engrave').split('\n')
    assert 'MACHINED (MACH)' in b[1] and b[-2].startswith('ENGRAVED MARKS') and len(b) == 8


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


def test_only_a_dimension_the_engineer_marked_prints_MACH(tmp_path, monkeypatch, capsys):
    t, ck = _draw(tmp_path, monkeypatch, dims=[LIN(mach=True)])
    assert '14.0 MACH' in t and sum('MACH' in x for x in t if 'TOLERANCES' not in x) == 1      # nothing else is marked: nothing guesses
    assert any('MACHINED (MACH)' in x for x in t)
    assert ck['two_tolerance_sets'] is True and [x['text'] for x in ck['mach_marked']] == ['14.0 MACH']
    assert 'no dimension is marked' not in capsys.readouterr().out


def test_two_sets_with_nothing_marked_is_a_warning_never_a_stop(tmp_path, monkeypatch, capsys):
    t, ck = _draw(tmp_path, monkeypatch, dims=[LIN()])
    assert ck['two_tolerance_sets'] is True and ck['mach_marked'] == [] and not any('MACH' in x for x in t if 'TOLERANCES' not in x)
    assert 'no dimension is marked MACH' in capsys.readouterr().out


def test_shared_rows_on_the_drawing_and_a_mark_with_one_set_is_said(tmp_path, monkeypatch, capsys):
    t, ck = _draw(tmp_path, monkeypatch, dims=[LIN(mach=True)], tol_sets='shared')
    assert ck['two_tolerance_sets'] is False and not any('MACHINED (MACH)' in x for x in t)
    assert 'the mark means nothing' in capsys.readouterr().out
    with pytest.raises(ValueError, match='tol_sets'):
        _draw(tmp_path, monkeypatch, dims=[LIN()], tol_sets='both')


def test_a_mark_typed_on_an_ordinate_counts_and_a_lin_made_ordinate_says_it_is_not_printed(tmp_path, monkeypatch, capsys):
    o = ('ord', 'top', 'u', 'above', P(0, 60), [(P(17, 60), 'MACH'), (P(31, 60), '')])
    t, ck = _draw(tmp_path, monkeypatch, dims=[o, LIN(mach=True)], ordinates=True)
    assert [x['text'] for x in ck['mach_marked']] == ['17.0 MACH'] and ck['dims_made_ordinate'][0]['not_printed'] == 'MACH'


def test_second_of_two_drawings_names_the_first(tmp_path, monkeypatch):
    t, _ = _draw(tmp_path, monkeypatch, dims=[LIN()], process='mill', made_from='T-2-FLAT')
    assert any('MADE FROM T-2-FLAT.' in x for x in t) and not any('MACH' in x.replace('MACHINED', '') for x in t if 'MADE' not in x)
    assert dwg.made_from_note(dict(notes=['MADE FROM T-2-FLAT.'], made_from='T-2-FLAT')) == ['MADE FROM T-2-FLAT.']
    assert dwg.made_from_note(dict(notes=['A'])) == ['A']
