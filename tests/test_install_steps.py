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
        return asm.make_assembly(dict(dict(title='BOX', pn='T-20', items=_items(), units='mm', asked_for=dict(build_steps='TP'), stage_sheets=[stages]), **kw), out), None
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


def _screws(n=2, qty=None):
    """the tray (1) and one row of n pins (2), a solid each (screws in the report; a screw row needs an SR Fasteners number)."""
    shs = [Pos(10 + 20 * k, 10, 4) * Box(3, 3, 8, align=MIN) for k in range(n)]
    return [_items()[0], dict(item=2, qty=n if qty is None else qty, pn='P-2', desc='PIN', shapes=shs)], shs


def test_one_row_of_screws_may_go_in_at_two_steps(tmp_path):
    """the reported fault (PDU/PDM enclosures, 2026-12-26): two M3 screws of one row at step 1, the other two at step 2 was
    called fitted_again, and the gate made the drawing NOT READY. Rule 25a lets screws of one row move apart, each whole."""
    items, (a, b, c, d) = _screws(4)
    two = [dict(no=1, title='FIRST TWO', base=[1], custom=[(2, a, UP), (2, b, UP)]),
           dict(no=2, title='LAST TWO', base=[1, 2], custom=[(2, c, UP), (2, d, UP)])]
    assert steps.check([two], items) == ([dict(step=1, fitted=[1], new=[2], hidden=[]), dict(step=2, fitted=[1, 2], new=[2], hidden=[])], [])
    assert steps.check([two])[1] == []                                    # no BOM rows given: still not a problem
    import gate
    rep = asm.make_assembly(dict(title='BOX', pn='T-22', items=items, units='mm', asked_for=dict(build_steps='TP'), stage_sheets=[two]), str(tmp_path / 'a.pdf'))
    assert rep['step_problems'] == [] and not [i for i in gate.found(rep) if i.get('key') == 'step_problems' or i.get('rule') == '31a']


def test_the_same_screw_twice_or_more_screws_than_the_row_holds_is_still_listed():
    items, (a, b) = _screws(2)
    probs = lambda *sts: [(p['step'], p['problem'], p['items']) for p in steps.check([list(sts)], items)[1]]
    one = dict(no=1, base=[1], custom=[(2, a, UP)])
    assert probs(one, dict(no=2, base=[1, 2], custom=[(2, a, UP)])) == [(2, 'fitted_again', [2])]              # the same solid
    same_place = Pos(10, 10, 4) * Box(3, 3, 8, align=MIN)
    assert probs(one, dict(no=2, base=[1, 2], custom=[(2, same_place, UP)])) == [(2, 'fitted_again', [2])]     # a copy of it, same place
    assert probs(dict(no=1, base=[1], custom=[(2, a, UP), (2, a, UP)])) == [(1, 'fitted_again', [2])]          # twice in one step
    third = Pos(50, 10, 4) * Box(3, 3, 8, align=MIN)
    assert probs(one, dict(no=2, base=[1, 2], custom=[(2, b, UP), (2, third, UP)])) == [(2, 'more_than_qty', [2])]
    assert probs(dict(no=1, base=[1], move=[(2, UP)]), dict(no=2, base=[1, 2], custom=[(2, a, UP)])) == [(2, 'fitted_again', [2])]   # the row was fitted whole
    assert probs(one, dict(no=2, base=[1, 2], move=[(2, UP)])) == [(2, 'fitted_again', [2])]                   # the whole row after one copy
    assert probs(dict(no=1, base=[1], move=[(2, UP)], custom=[(2, a, UP)])) == [(1, 'fitted_again', [2])]
    # a qty that counts screws not modeled is the limit; a qty that can't be read leaves the modeled solids as the limit
    more, _ = _screws(2, qty=3); none, _ = _screws(2, qty='AR'); late = dict(no=2, base=[1, 2], custom=[(2, b, UP), (2, third, UP)])
    assert steps.check([[one, late]], more)[1] == [] and steps.check([[one, late]], none)[1][0]['problem'] == 'more_than_qty'
    # a new sequence counts from nothing again
    assert probs(one, dict(no=2, restart=True, base=[1], custom=[(2, a, UP)])) == []


def test_screws_fitted_earlier_may_not_vanish_when_the_row_gets_more():
    """step 2 fits the second screw but leaves the row out of `base`: the first screw is not drawn, so it has vanished."""
    items, (a, b) = _screws(2)
    one = dict(no=1, base=[1], custom=[(2, a, UP)])
    assert steps.check([[one, dict(no=2, base=[1], custom=[(2, b, UP)])]], items)[1] == [dict(step=2, problem='vanished', items=[2])]
    assert steps.check([[one, dict(no=2, base=[1], custom=[(2, b, UP)], hide=[2])]], items)[1] == []
    assert steps.check([[one, dict(no=2, base=[1], custom=[(2, b, UP)], hide='rest')]], items)[1] == []


def test_part_drawings_with_install_steps_get_the_same_check(tmp_path):
    from build123d import export_step
    f = str(tmp_path / 'p.step'); export_step(Box(80, 60, 4, align=MIN), f)
    spec = dict(file=f, pn='T-21', title='TRAY', material='6061-T6 ALUMINUM', process='mill', process_confirmed=True, units='mm',
                revs=[('A', 'Initial', '2026-12-01', 'DG')], stage_items=_items())
    part.make_part(dict(spec, asked_for=dict(build_steps='TP'), stage_sheets=[GOOD]), str(tmp_path / 'p.pdf'))
    assert json.loads((tmp_path / 'p.checks.json').read_text())['step_problems'] == []
    with pytest.raises(steps.StepOrderError, match='step 2'):
        part.make_part(dict(spec, asked_for=dict(build_steps='TP'), stage_sheets=[[GOOD[0], dict(GOOD[1], base=[1])]]), str(tmp_path / 'p.pdf'))


def test_assembly_reports_carry_the_entries_the_skill_reads(tmp_path):
    rep, _ = _make(tmp_path, GOOD)
    assert rep['drafting_warnings'] == [] and rep['sizes_missing'] == [] and rep['unclear_dims'] == [] and rep['repeated_views'] == {}
    rep, _ = _make(tmp_path, GOOD, label_views=[dict(view='top', title='LABELS')])
    assert rep['repeated_views'] == {'top': [1, rep['sheets'] - 1]}
    import draftcheck
    sh = asm.Sheet(); sh.txt(100, 100, 'FIRST NOTE', h=3); sh.txt(101, 100.5, 'SECOND NOTE', h=3)
    assert [w['problem'] for w in asm._asm_draft(dict(pn='T'), [sh], [], 1)['drafting_warnings']] == ['text_overlap']
    assert asm._asm_draft(dict(pn='T'), [], [], None)['sizes_missing'][0]['size'] == 'X' and draftcheck.failed(ValueError('x'))['problem'] == 'check_failed'


@pytest.mark.parametrize('who', [None, {}, dict(build_steps=''), dict(build_steps='CLAUDE')])
def test_build_steps_are_drawn_only_when_somebody_asks(tmp_path, who):
    """rule 40b (the owner, 2027-01-01: "You don't do this kind of thing unless asked. You show the models. You show exploded views")."""
    import asked
    with pytest.raises(asked.NotAskedFor, match='build step sheets'):
        asm.make_assembly(dict(title='BOX', pn='T-24', items=_items(), units='mm', stage_sheets=[GOOD], asked_for=who), str(tmp_path / 'a.pdf'))
    assert not (tmp_path / 'a.pdf').exists()


def test_an_assembly_shows_the_model_and_exploded_views_by_default(tmp_path):
    rep = asm.make_assembly(dict(title='BOX', pn='T-25', items=_items(), units='mm', exploded=dict(move=[(3, (0, 0, 40))])), str(tmp_path / 'a.pdf'))
    assert rep['sheets'] == 1 and rep['asked_for'] == {} and [v['view'] for v in rep['balloon_views']][0] == 'EXPLODED VIEW'
