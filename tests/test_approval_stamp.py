"""APPROVED BY and DATE are one stamp (the owner, 2026-12-24: "The person that approves it there's initials have to appear in
that block and that's the date that gets stamped. There is no date for drawn by we don't need it. Also the revlog should
already have that date"; DRAWING-RULES 43, 57): the date is the approval's, never the day the drawing was made; both boxes
are blank until the engineer approves, and the rev log row of the revision carries the same date."""
import datetime
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Box, export_step  # noqa: E402
import dwg  # noqa: E402
import part  # noqa: E402
import revs  # noqa: E402

TODAY = datetime.date.today().isoformat()
ROWS = revs.from_spec_revs([('A', 'Initial', '2026-12-01', 'DG'), ('B', 'Longer slot', '2026-12-20', 'DG')])


def _row(**kw):
    sh = dwg.Sheet()
    dwg.frame(sh, dict(dict(title='BRACKET', pn='HB-100', material='6061-T6', scale='1:1', source='b.step', rev='A',
                            company='ACME', drawn='DG', units='in'), **kw), 1, 1)
    return {c[0]: c[2] for c in sh.cells}


def test_date_box_is_blank_until_approved_and_never_todays_date():
    assert _row()['DATE'] == '' and _row()['APPROVED BY'] == ''
    assert _row(date='2026-12-20')['DATE'] == ''                      # a date with no approver is not an approval
    got = _row(approved='JS', date='2026-12-20')
    assert (got['APPROVED BY'], got['DATE'], got['DRAWN BY']) == ('JS', '2026-12-20', 'DG')
    assert TODAY not in _row(approved='JS').values()                 # nothing falls back to the day it was made


def test_not_approved_leaves_both_blank_and_says_so():
    a = dwg.approval_stamp(dict(pn='T'), ROWS, 'B')
    assert dict(a, problems=[]) == dict(approved=False, process=True, rev_held=True, by='', date='', revlog_date='2026-12-20', problems=[])
    assert len(a['problems']) == 1 and 'row B is dated 2026-12-20 but the drawing is not approved' in a['problems'][0]
    undated = revs.from_spec_revs([('A', 'Initial', '2026-12-01', 'DG'), ('B', 'Longer slot', '', 'DG')])      # an older row keeps its own date
    assert dwg.approval_stamp(dict(pn='T'), undated, 'B')['problems'] == [] and dwg.approval_stamp(dict(pn='T'), (), None)['problems'] == []
    a = dwg.approval_stamp(dict(pn='T', approved_date='2026-12-20'), ROWS, 'B')
    assert not a['approved'] and a['date'] == '' and "'approved'" in a['problems'][0]


def test_approval_date_comes_from_the_approval_then_the_rev_log_row():
    assert dwg.approval_stamp(dict(pn='T', approved='js'), ROWS, 'B') == \
        dict(approved=True, process=True, rev_held=False, by='JS', date='2026-12-20', revlog_date='2026-12-20', problems=[])
    assert dwg.approval_stamp(dict(pn='T', approved='JS'), ROWS, 'A')['date'] == '2026-12-01'
    assert dwg.approval_stamp(dict(pn='T', approved='JS', approval_dates={'B': '2026-12-20'}), ROWS, 'B')['problems'] == []
    a = dwg.approval_stamp(dict(pn='T', approved='JS', approved_date='2026-12-22'), ROWS, 'B')       # the row must follow the approval
    assert a['date'] == '2026-12-22' and a['revlog_date'] == '2026-12-20' and 'the row takes the approval date' in a['problems'][0]
    a = dwg.approval_stamp(dict(pn='T', approved='JS', approved_date='2026-12-22', approval_dates={'B': '2026-12-21'}), ROWS, 'B')
    assert any('sparkCAD' in p for p in a['problems'])
    assert dwg.approval_stamp(dict(pn='T', approved='JS', approved_date='2026-12-22'), (), None)['date'] == '2026-12-22'


def test_an_approval_with_no_date_stops_and_nothing_is_made_up():
    with pytest.raises(ValueError, match='no approval date'):
        dwg.approval_stamp(dict(pn='T', approved='JS'), (), None)
    with pytest.raises(ValueError, match='in the future'):
        dwg.approval_stamp(dict(pn='T', approved='JS', approved_date=(datetime.date.today() + datetime.timedelta(days=1)).isoformat()), ROWS, 'B')
    with pytest.raises(ValueError, match='not a date'):
        dwg.approval_stamp(dict(pn='T', approved='JS', approved_date='yesterday'), ROWS, 'B')
    with pytest.raises(ValueError, match='initials only'):
        dwg.approval_stamp(dict(pn='T', approved='Claude', approved_date='2026-12-20'), ROWS, 'B')


def _draw(tmp_path, monkeypatch, **kw):
    f = str(tmp_path / 'p.step'); export_step(Box(60, 40, 8), f)
    got = []; real = part.render
    monkeypatch.setattr(part, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    spec = dict(dict(file=f, pn='T-3', title='PLATE', material='6061-T6 ALUMINUM', process='mill', process_confirmed=True, units='mm',
                     revs=[('A', 'Initial', '2026-12-01', 'DG')]), **kw)
    part.make_part(spec, str(tmp_path / 'a.pdf'))
    return {c[0]: c[2] for c in got[0].cells}, json.loads((tmp_path / 'a.checks.json').read_text())['approval']


def test_a_drawing_for_review_has_both_boxes_blank_and_the_checks_say_so(tmp_path, monkeypatch, capsys):
    cells, ap = _draw(tmp_path, monkeypatch, approval_process=True)
    assert cells['APPROVED BY'] == '' and cells['DATE'] == '' and cells['DRAWN BY'] == 'DG'
    assert cells['REV'] == '' and ap['rev_held'] is True                 # no letter in the REV box before the approval (57a)
    out = capsys.readouterr().out; assert ap['approved'] is False and 'not approved yet' in out and 'row A is dated 2026-12-01 but the drawing is not approved' in out
    _, ap = _draw(tmp_path, monkeypatch, approval_process=True, revs=[('A', 'Initial', '', 'DG')]); assert ap['problems'] == [] and 'is dated' not in capsys.readouterr().out
    cells, ap = _draw(tmp_path, monkeypatch, approval_process=True, approved='JS'); assert cells['REV'] == 'A' and ap['rev_held'] is False


def test_a_job_with_no_approval_step_prints_its_letter_at_once_and_is_not_held(tmp_path, monkeypatch, capsys):
    """the owner, 2026-12-26: "in cases where there is no actual approval process and it's just me, you can just put the rev on
    there as soon as it's generated"; "you can leave all that other formal stuff in the title block blank" (DRAWING-RULES 57a)."""
    import gate
    cells, ap = _draw(tmp_path, monkeypatch)
    assert cells['REV'] == 'A' and cells['APPROVED BY'] == '' and cells['DATE'] == ''
    assert ap['approved'] is False and ap['process'] is False and ap['rev_held'] is False and ap['problems'] == []
    out = capsys.readouterr().out; assert 'not approved' not in out and 'approval stamp' not in out
    assert not [i for i in gate.found(dict(approval=ap)) if i['key'] == 'approval']        # nothing holds it for an approval
    assert [i for i in gate.found(dict(approval=dict(ap, process=True))) if i['key'] == 'approval']
    cells, ap = _draw(tmp_path, monkeypatch, approved='JS'); assert (cells['REV'], cells['APPROVED BY'], cells['DATE']) == ('A', 'JS', '2026-12-01')


def test_which_jobs_have_an_approval_step(tmp_path):
    assert dwg.approval_process(dict(pn='T')) is False                                     # the normal case
    assert dwg.approval_process(dict(pn='T', approval_process=True)) is True
    assert dwg.approval_process(dict(pn='T', approval_dates={'A': '2026-12-01'})) is True  # approval records: a vault part
    assert dwg.approval_process(dict(pn='T', approval_dates={'A': '2026-12-01'}, approval_process=False)) is False
    log = tmp_path / 'T.REVLOG.md'; log.write_text('| Rev | Description | By | Date |\n|---|---|---|---|\n| A | Initial | DG | 01/12/26 |\n')
    assert dwg.approval_process(dict(pn='T'), str(log)) is False
    (tmp_path / 'T.APPROVALS.json').write_text('{"A": "2026-12-01"}')
    assert dwg.approval_process(dict(pn='T'), str(log)) is True


def test_an_approved_drawing_prints_initials_and_the_rev_log_rows_date(tmp_path, monkeypatch, capsys):
    cells, ap = _draw(tmp_path, monkeypatch, approved='JS')
    assert (cells['APPROVED BY'], cells['DATE']) == ('JS', '2026-12-01') and ap == dict(approved=True, process=False, rev_held=False, by='JS', date='2026-12-01',
                                                                                        revlog_date='2026-12-01', problems=[])
    assert 'not approved yet' not in capsys.readouterr().out
    cells, ap = _draw(tmp_path, monkeypatch, approved='JS', approved_date='2026-12-03')
    assert cells['DATE'] == '2026-12-03' and ap['problems'] and 'approval stamp' in capsys.readouterr().out
