"""Parts list rows (DRAWING-RULES 102), what takes a full letter (4, 5, 33) and the finish note (43)."""
import json
import os
import sys

import pytest
from build123d import Box, Location, export_step

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import asm  # noqa: E402
import bomcheck as BC  # noqa: E402
import dwg  # noqa: E402
import part  # noqa: E402
import revcompare as RC  # noqa: E402

R = lambda i, pn='P-%d', desc='BLOCK', **k: dict(item=i, qty=1, pn=pn % i if '%' in pn else pn, desc=desc, **k)


@pytest.mark.parametrize('v', ['', None, '  ', '-', '--', '?', 'TBD', 'tbd', 'N/A', 'None', 'TBA'])
def test_blank_and_placeholder_text(v):
    assert BC.blank(v)
    assert [p['problem'].split(' (')[0] for p in BC.problems([R(1, desc=v)])] == ['no description']
    assert [p['problem'].split(' (')[0] for p in BC.problems([dict(R(1), pn=v)])] == ['no part number']


@pytest.mark.parametrize('v', ['0', 'A', 'NA-100', '91292A112', 'NONE-SKID PAD'])
def test_real_text_is_not_blank(v):
    assert not BC.blank(v)


def test_every_bad_row_is_named():
    items = [R(1), dict(R(2), pn=''), R(3, desc='P-3'), R(4, pn='p-1 ', desc='BRACKET'), R(5, pn='P-1'), dict(R(6), pn='-', mfr='X9')]
    got = {p['item']: p['problem'] for p in BC.problems(items)}
    assert set(got) == {2, 3, 4, 5, 6}
    assert 'repeats the part number' in got[3]
    assert 'item 1' in got[4] and 'two different parts' in got[4]         # another description: two parts share a number
    assert 'add the quantities' in got[5]                                 # the same part listed twice
    assert "maker's number goes in PART NUMBER" in got[6]
    with pytest.raises(BC.BomError, match='item 2.*item 3.*item 4.*item 5'):
        BC.check('T-1', items)
    assert BC.check('T-1', [R(1), R(2)]) == []


def _log(tmp_path, *letters):
    p = tmp_path / 'T-1.REVLOG.md'
    p.write_text('| Rev | Description | By | Date |\n|---|---|---|---|\n' +
                 ''.join(f'| {x} | {"Initial" if x == "A" else "Changed"} | TP | 0{i + 1}/11/26 |\n' for i, x in enumerate(letters)))
    return str(p)


def _asm(tmp_path, items=None, letters='A', out=None, **k):
    items = items or [R(1, mat='6061-T6', shapes=[Box(80, 60, 4)], primary=True), R(2, mat='A36', shapes=[Box(20, 20, 20).moved(Location((0, 0, 12)))])]
    spec = dict(title='T-1 FRAME', pn='T-1', items=items, exploded=dict(base=[1], move=[(2, (0, 0, 60))]), units='mm', revlog=_log(tmp_path, *letters), **k)
    return asm.make_assembly(spec, str(out or tmp_path / 't.pdf'))


@pytest.mark.parametrize('bad, words', [(dict(pn=''), 'no part number'), (dict(desc=' '), 'no description'), (dict(pn='P-1'), 'same part number as item 1')])
def test_assembly_stops_on_a_bad_row(tmp_path, bad, words):
    items = [R(1, shapes=[Box(80, 60, 4)]), dict(R(2, desc='POST', shapes=[Box(9, 9, 9)]), **bad)]
    with pytest.raises(BC.BomError, match=words):
        _asm(tmp_path, items)
    assert not (tmp_path / 't.pdf').exists()


def test_a_drawing_needs_its_own_number_and_description(tmp_path):
    for k, words in ((dict(pn='T-1', title='T-1'), 'no description'), (dict(pn='', title='FRAME'), 'no part number')):
        with pytest.raises(BC.BomError, match=words):
            BC.check_own(k)
    f = str(tmp_path / 'b.step'); export_step(Box(40, 30, 10), f)
    with pytest.raises(BC.BomError, match='no description'):
        part.make_part(dict(file=f, pn='B-1', title='B-1', material='6061', process='milled', units='mm'), str(tmp_path / 'b.pdf'))


# ---------------------------------------------------------------- letters
def _rec(rev='C', bom=None, **k):
    d = dict(material='6061-T6', finish='', tolerances=['', [], ''], threads='', process='MILLED', welds=[], rev=rev)
    d.update(k)
    if bom is not None: d['bom'] = [dict(item=str(i), pn=p, qty=q, mat=m, mfr='') for i, p, q, m in bom]
    return d


def test_differences_name_what_changed():
    a = _rec(bom=[(1, 'P-1', '1', 'A36'), (2, 'P-2', '4', 'ZN'), (3, 'P-3', '1', ''), (4, 'P-4', '1', '')])
    b = _rec(material='7075', bom=[(1, 'p-1', '1', 'a36 '), (2, 'P-2', '6', '18-8'), (3, 'P-9', '1', ''), (5, 'P-5', '1', '')])
    got = {(d.get('item'), d['what']) for d in RC.differences(a, b)}
    assert got == {(None, 'material'), ('2', 'quantity'), ('2', 'material or finish'), ('3', 'part number'), ('5', 'part number'), (None, 'part removed')}
    assert RC.differences(a, dict(a, rev='D')) == []
    assert RC.differences({'rev': 'A'}, a) == []                          # an old record without the field: not compared, not guessed


def _run(tmp_path, new, old=None, rev='C.01', **spec):
    if old: (tmp_path / 'x.checks.json').write_text(json.dumps(dict(pn='T-1', rev_record=old)))
    return RC.report(str(tmp_path / 'x.pdf'), dict(dict(pn='T-1', material='6061-T6', process='milled'), **spec), rev, items=new)


@pytest.mark.parametrize('spec, what', [(dict(material='7075'), 'material'), (dict(finish='anodize'), 'finish'), (dict(process='cast'), 'process'),
                                        (dict(threads={5: 'M6x1'}), 'threads'), (dict(welds=[dict(kind='fillet', size=('z', 5))]), 'welds')])
def test_a_clerical_rev_with_a_real_change_is_refused(tmp_path, spec, what):
    ck = _run(tmp_path, None, _rec(), **spec)
    assert [d['what'] for d in ck['rev_changes']] == [what]
    assert 'takes the next full letter, D' in ck['rev_change_problems'][0]
    with pytest.raises(RC.RevLetterError, match='since rev C'):
        RC.raise_if_problems('T-1', ck)
    ok = _run(tmp_path, None, _rec(), rev='D', **spec)
    assert ok['rev_changes'] and ok['rev_change_problems'] == []


def test_a_tolerance_change_takes_a_letter(tmp_path):
    old = RC.record(dict(pn='T-1', material='6061-T6', process='milled'), 'C', '.XX ±.01', [dict(text='10 ±0.1')])
    ck = _run(tmp_path, None, old)
    assert [d['what'] for d in ck['rev_changes']] == ['tolerances']


def test_layout_and_wording_stay_clerical(tmp_path):
    ck = _run(tmp_path, None, _rec(), notes=['NEW WORDING'], scale=2)
    assert ck['rev_changes'] == ck['rev_change_problems'] == [] and ck['rev_previous']['record']['rev'] == 'C'


def test_a_color_is_accepted_only_with_a_reason(tmp_path):
    ck = _run(tmp_path, None, _rec(finish='BLACK'), finish='red', rev_same_ok=[dict(what='finish', why='color only')])
    assert ck['rev_change_problems'] == [] and ck['rev_changes_accepted'][0]['why'] == 'color only'
    with pytest.raises(RC.RevLetterError, match='why'):
        _run(tmp_path, None, _rec(finish='BLACK'), finish='red', rev_same_ok=[dict(what='finish')])


def test_a_changed_row_needs_its_triangle(tmp_path):
    old = _rec(material='', bom=[(1, 'P-1', '1', ''), (2, 'P-2', '4', '')]); new = [R(1), dict(R(2), qty=6)]
    ck = _run(tmp_path, new, old, rev='D', process='milled')
    assert ck['rev_change_problems'] and 'item 2 quantity' in ck['rev_change_problems'][0]
    assert _run(tmp_path, new, old, rev='D', rev_marks=[dict(rev='C', bom=2)])['rev_change_problems']      # an older letter's triangle does not count
    assert _run(tmp_path, new, old, rev='D', rev_marks=[dict(rev='D', bom=2)])['rev_change_problems'] == []


def test_one_letter_a_day_where_nobody_approves(tmp_path, _run=_run):
    """the owner, 2026-12-26: "we can make it so we can only create one letter revision per day or per session" (DRAWING-RULES 4a)."""
    import datetime
    day = datetime.date.today().isoformat(); old = dict(_rec(), rev='C')
    (tmp_path / 'filed.checks.json').write_text(json.dumps(dict(pn='T-1', rev_record=old))); old = None
    ap = dict(approved=False, process=False, revlog_date=day); _run0 = _run
    _run = lambda *a, **k: _run0(*a, previous_checks=str(tmp_path / 'filed.checks.json'), **k)
    ck = _run(tmp_path, None, old, rev='C', material='7075', _approval=ap)                    # letter C was made today: it takes the change
    assert ck['rev_change_problems'] == [] and 'one letter a day' in ck['rev_changes_accepted'][0]['why']
    assert _run(tmp_path, None, old, rev='C', material='7075', _approval=dict(ap, revlog_date='2026-12-01'))['rev_change_problems']   # an older letter is closed
    assert _run(tmp_path, None, old, rev='C', material='7075', _approval=dict(ap, process=True))['rev_change_problems']               # a job with an approval step
    assert _run(tmp_path, None, old, rev='C.01', material='7075', _approval=ap)['rev_change_problems']                                 # never under a decimal


def test_the_last_issue_is_found(tmp_path):
    spec = dict(pn='T-1', material='6061-T6')
    put = lambda p, **d: (p.parent.mkdir(parents=True, exist_ok=True), p.write_text(json.dumps(dict(dict(pn='T-1'), **d))))
    out = tmp_path / 'job' / 'revD' / 'drawings' / 't.pdf'
    assert RC.previous(str(out), spec, 'D') is None
    put(tmp_path / 'job' / 'revB' / 'drawings' / 'old.checks.json', rev_record=_rec('B'))
    put(tmp_path / 'job' / 'revC.01' / 't.checks.json', rev_record=_rec('C.01'))
    put(tmp_path / 'job' / 'revE' / 't.checks.json', rev_record=_rec('E'))                              # newer than this drawing
    put(tmp_path / 'job' / 'revC.02' / 'z.checks.json', pn='Z-9', rev_record=_rec('C.02'))              # another part
    out.parent.mkdir(parents=True)
    assert RC.previous(str(out), spec, 'D')['record']['rev'] == 'C.01'
    # a rebuild of D keeps comparing with C.01, and a refused report never becomes the issue to compare with
    put(out.parent / 't.checks.json', rev_record=_rec('D', material='BAD'), rev_previous=dict(record=_rec('C.02'), file='f'), rev_change_problems=['x'])
    assert RC.previous(str(out), spec, 'D')['record']['rev'] == 'C.02'
    assert RC.previous(str(out), spec, 'D.01')['record']['rev'] == 'C.02'
    with pytest.raises(RC.RevLetterError, match='no revision record'):
        RC.previous(str(out), dict(spec, previous_checks=str(tmp_path / 'none.json')), 'D')


def test_assembly_rev_by_rev(tmp_path):
    box = lambda q: [R(1, mat='6061-T6', shapes=[Box(80, 60, 4)], primary=True), dict(R(2, mat='A36', shapes=[Box(20, 20, 20).moved(Location((0, 0, 12)))]), qty=q)]
    a = _asm(tmp_path, box(1))
    assert a['ok'] and a['rev_previous'] is None and a['rev_record']['bom'][1]['qty'] == '1'
    with pytest.raises(RC.RevLetterError, match="item 2 quantity '1' -> '2'.*next full letter, B"):
        _asm(tmp_path, box(2), rev='A.01')
    assert json.load(open(tmp_path / 't.checks.json'))['ok'] is False
    b = _asm(tmp_path, box(2), 'AB', rev_marks=[dict(rev='B', bom=2)])
    assert b['ok'] and b['rev_previous']['record']['rev'] == 'A' and [d['what'] for d in b['rev_changes']] == ['quantity']


# ---------------------------------------------------------------- finish
def test_the_finish_is_a_note():
    f = lambda **k: dwg.finish_note(dict(pn='T-1', asked_for=dict(finish='TP'), **k))
    assert f(notes=['ONE']) == ['ONE']
    assert f(notes=['ONE'], finish='clear anodize, type II.') == ['ONE', 'FINISH: clear anodize, type II.']
    assert f(notes=['FINISH: CLEAR ANODIZE, TYPE II'], finish='clear anodize') == ['FINISH: CLEAR ANODIZE, TYPE II']
    with pytest.raises(ValueError, match='one of them is wrong'):
        f(notes=['FINISH: BLACK OXIDE'], finish='clear anodize')
    assert RC.finish_of({}, ['1', 'Finish - black oxide']) == 'black oxide'
