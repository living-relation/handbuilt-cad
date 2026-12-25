"""Install steps must add up (DRAWING-RULES 31a; custom-pdm report 2026-12-25: an enclosure package passed with parts that
vanished between steps and a lid that could not be fitted, and its balloon and overlap lists were empty). Each step is
compared with what the steps before it fitted; a part that vanishes with no word on the sheet is refused. Assembly check
reports also carry the entries the drawing skill reads on part drawings."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Align, Box, Pos  # noqa: E402
import asm  # noqa: E402
import part  # noqa: E402
import steps  # noqa: E402

MIN = (Align.MIN, Align.MIN, Align.MIN)


def _items():
    """a tray (1), a board in it (2), a connector on the board (3) and a lid (4)."""
    tray = Box(80, 60, 4, align=MIN); board = Pos(10, 10, 4) * Box(60, 40, 2, align=MIN)
    conn = Pos(20, 20, 6) * Box(12, 10, 8, align=MIN); lid = Pos(0, 0, 14) * Box(80, 60, 3, align=MIN)
    return [dict(item=i, qty=1, pn=f'P-{i}', desc=d, shapes=[s]) for i, d, s in
            ((1, 'TRAY', tray), (2, 'BOARD', board), (3, 'CONNECTOR', conn), (4, 'LID', lid))]


UP = (0, 0, 30)
GOOD = [dict(no=1, title='SET THE BOARD', base=[1], move=[(2, UP)]),
        dict(no=2, title='FIT THE CONNECTOR', base=[1, 2], move=[(3, UP)]),
        dict(no=3, title='CLOSE THE LID', base=[1, 2, 3], move=[(4, UP)])]


def _make(tmp_path, stages, **kw):
    out = str(tmp_path / 'a.pdf')
    try:
        return asm.make_assembly(dict(dict(title='BOX', pn='T-20', items=_items(), units='mm', stage_sheets=[stages]), **kw), out), None
    except steps.StepOrderError as e:
        return json.loads((tmp_path / 'a.checks.json').read_text()), e


def _texts(tmp_path, monkeypatch, stages):
    got = []; real = asm.render
    monkeypatch.setattr(asm, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    rep, err = _make(tmp_path, stages)
    return rep, err, [str(it[3]) for sh in got for it in sh.items if it[0] == 'tx']


def test_steps_that_add_up_pass_and_each_step_states_its_parts(tmp_path):
    rep, err = _make(tmp_path, GOOD)
    assert err is None and rep['ok'] and rep['step_problems'] == []
    assert rep['step_parts'] == [dict(step=1, fitted=[1], new=[2], hidden=[]), dict(step=2, fitted=[1, 2], new=[3], hidden=[]),
                                 dict(step=3, fitted=[1, 2, 3], new=[4], hidden=[])]


def test_a_part_that_vanishes_between_steps_is_refused(tmp_path):
    """the reported fault: the board fitted in step 1 is gone in step 2, so the connector floats."""
    bad = [GOOD[0], dict(GOOD[1], base=[1]), GOOD[2]]
    rep, err = _make(tmp_path, bad)
    assert err is not None and 'step 2' in str(err) and '[2]' in str(err) and "'hide'" in str(err)
    assert dict(step=2, problem='vanished', items=[2]) in rep['step_problems']
    assert os.path.isfile(tmp_path / 'a.pdf')          # the sheets are still written, to look at what is wrong


def test_a_part_shown_in_place_that_no_step_fitted_is_refused(tmp_path):
    rep, err = _make(tmp_path, [GOOD[0], dict(GOOD[1], base=[1, 2, 4])])
    assert err is not None and rep['step_problems'] == [dict(step=2, problem='not_fitted_yet', items=[4])]


def test_a_part_left_out_on_purpose_is_named_on_the_sheet(tmp_path, monkeypatch):
    stages = [GOOD[0], GOOD[1], dict(GOOD[2], base=[1, 3], hide=[2])]
    rep, err, tx = _texts(tmp_path, monkeypatch, stages)
    assert err is None and rep['step_problems'] == [] and rep['step_parts'][2] == dict(step=3, fitted=[1, 3], new=[4], hidden=[2])
    assert 'NOT SHOWN: ITEM 2' in tx
    stages = [GOOD[0], GOOD[1], dict(GOOD[2], base=[1], hide='rest', note='SNAP DOWN.')]
    rep, err, tx = _texts(tmp_path, monkeypatch, stages)
    assert err is None and rep['step_parts'][2]['hidden'] == [2, 3] and 'SNAP DOWN.\nOTHER FITTED PARTS NOT SHOWN' in tx


def test_a_sub_assembly_built_apart_starts_its_own_sequence():
    two = [dict(no=1, base=[1], move=[(2, UP)]), dict(no=2, restart=True, base=[3], move=[(4, UP)])]
    assert steps.check([two])[1] == []
    assert steps.check([[two[0], dict(two[1], restart=False)]])[1] == [dict(step=2, problem='vanished', items=[1, 2]),
                                                                       dict(step=2, problem='not_fitted_yet', items=[3])]
    assert steps.check([[two[0]], [dict(two[1], restart=False)]])[1][0]['problem'] == 'vanished'      # sheets do not reset it


def test_listed_only_problems_do_not_stop_the_drawing(tmp_path):
    rep, err = _make(tmp_path, [GOOD[0], dict(GOOD[1], move=[(3, UP), (2, UP)], base=[1]), dict(GOOD[2], hide=[9])])
    assert err is None and [(p['step'], p['problem'], p['items']) for p in rep['step_problems']] == \
        [(2, 'fitted_again', [2]), (3, 'hidden_not_fitted', [9])]
    with pytest.raises(ValueError, match="'hide'"):
        steps.check([[GOOD[0], dict(GOOD[1], hide='all')]])
    assert steps.check(None) == ([], []) and steps.hidden_line(GOOD[0]) is None


def test_part_drawings_with_install_steps_get_the_same_check(tmp_path):
    from build123d import export_step
    f = str(tmp_path / 'p.step'); export_step(Box(80, 60, 4, align=MIN), f)
    spec = dict(file=f, pn='T-21', title='TRAY', material='6061-T6 ALUMINUM', process='mill', process_confirmed=True, units='mm',
                revs=[('A', 'Initial', '2026-12-01', 'DG')], stage_items=_items())
    part.make_part(dict(spec, stage_sheets=[GOOD]), str(tmp_path / 'p.pdf'))
    assert json.loads((tmp_path / 'p.checks.json').read_text())['step_problems'] == []
    with pytest.raises(steps.StepOrderError, match='step 2'):
        part.make_part(dict(spec, stage_sheets=[[GOOD[0], dict(GOOD[1], base=[1])]]), str(tmp_path / 'p.pdf'))


def test_assembly_reports_carry_the_entries_the_skill_reads(tmp_path):
    rep, _ = _make(tmp_path, GOOD)
    assert rep['drafting_warnings'] == [] and rep['sizes_missing'] == [] and rep['unclear_dims'] == [] and rep['repeated_views'] == {}
    rep, _ = _make(tmp_path, GOOD, label_views=[dict(view='top', title='LABELS')])
    assert rep['repeated_views'] == {'top': [1, rep['sheets'] - 1]}
    import draftcheck
    sh = asm.Sheet(); sh.txt(100, 100, 'FIRST NOTE', h=3); sh.txt(101, 100.5, 'SECOND NOTE', h=3)
    assert [w['problem'] for w in asm._asm_draft(dict(pn='T'), [sh], [], 1)['drafting_warnings']] == ['text_overlap']
    assert asm._asm_draft(dict(pn='T'), [], [], None)['sizes_missing'][0]['size'] == 'X' and draftcheck.failed(ValueError('x'))['problem'] == 'check_failed'
