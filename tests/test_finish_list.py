"""The finish note: picked from the finish list, only when the engineer asks (DRAWING-RULES 43a; the owner, 2027-01-01: "optional, chosen from
the finish list, requested by the engineer, never auto applied")."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / 'drawing'))
import asked  # noqa: E402
import dwg  # noqa: E402
import finishes as F  # noqa: E402
import textcheck  # noqa: E402

BY = dict(asked_for=dict(finish='TP'))


def full(pick, optional=True):
    return dict(pick=pick, **{n: (opts or (eg or 'TYPED WORDS',))[0] for n, need, opts, eg in F.details(pick) if need or optional})


@pytest.mark.parametrize('pick', F.WORDINGS)
def test_every_wording_on_the_list_prints(pick):
    for optional in (True, False):
        t = F.text(full(pick, optional))
        assert t and not re.search(r'[<>{}~|]', t) and ', ,' not in t and not t.endswith(',')
    for n, need, *_ in F.details(pick):      # a detail the list leaves to the engineer is asked for, never filled in
        less = {k: v for k, v in full(pick).items() if k != n}
        if need:
            with pytest.raises(F.FinishError, match=n):
                F.text(less)
        else:
            assert F.text(less)


def test_the_example_of_the_list_reads_as_written():
    f = dict(pick='Powder Coat MIL-PRF-24712', type='TYPE III', **{'class': 'CLASS 3'}, color='RAL 5015 BLUE', keep_free='threaded holes')
    assert F.text(f) == 'POWDER COAT PER MIL-PRF-24712, TYPE III, CLASS 3, COLOR RAL 5015 BLUE, KEEP THREADED HOLES FREE OF FINISH'
    assert dwg.finish_note(dict(BY, pn='A', notes=['ONE'], finish=f))[1] == 'FINISH: ' + F.text(f) + '.'
    assert F.text(dict(pick='passivate astm a967', extra='SEAL AFTER')) == 'PASSIVATE PER ASTM A967, SEAL AFTER'


def test_no_finish_prints_unless_the_engineer_asked():
    assert dwg.finish_note(dict(pn='A', material='STEEL', notes=['ONE'])) == ['ONE']
    for who in (None, dict(finish='CLAUDE'), dict(finish='')):
        for f in (dict(pick='electropolish'), 'clear anodize'):
            with pytest.raises(asked.NotAskedFor, match='43a'):
                dwg.finish_note(dict(pn='A', finish=f, asked_for=who))


def test_a_pick_off_the_list_and_an_unknown_detail_stop():
    with pytest.raises(F.FinishError, match='not on the finish list'):
        F.text(dict(pick='gold leaf'))
    with pytest.raises(F.FinishError, match='has no detail colour'):
        F.text(dict(pick='electropolish', colour='RED'))


def test_standards_of_the_list_are_not_standards_nobody_read():
    spec = dict(BY, pn='A', finish=dict(pick='electropolish'))
    assert not textcheck.standards_not_read(spec)
    assert not textcheck.standards_not_read(dict(spec, notes=dwg.finish_note(spec)))
    assert textcheck.standards_not_read(dict(spec, notes=['WELD PER AWS D9.1']))
