"""Clinch hardware (PEM and the like) on the flat pattern sheet, DRAWING-RULES 86b. The part numbers and sizes here are made up:
the engine keeps no hardware table, every number comes with the entry and names the maker's page it was read from."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
import part as P  # noqa: E402
import sheetmetal as SM  # noqa: E402

IN = 25.4
NUT = dict(pn='XN-10', desc='self-clinching nut, 10-32', hole=.201 * IN, hole_tol=(.003 * IN, 0), side='far', min_t=.040 * IN,
           min_edge=.28 * IN, source='maker data sheet XN, page 3')
STUD = dict(pn='XS-4', desc='self-clinching stud, 1/4-20 x .50', hole=.266 * IN, hole_tol=(.003 * IN, 0), side='near', min_t=.040 * IN,
            min_edge=.40 * IN, source='maker data sheet XS, page 5')


def plate(*holes, t=.0598 * IN, w=100, h=60):
    """a flat blank, corner at 0,0, with (x, y, diameter) holes"""
    from build123d import Box, Cylinder, Pos
    s = Pos(w / 2, h / 2, t / 2) * Box(w, h, t)
    for x, y, d in holes:
        s = s - Pos(x, y, t / 2) * Cylinder(d / 2, 3 * t)
    return s.solids()[0]


def rows(entries, flat):
    return SM.hardware_rows(dict(hardware=entries), flat)


def problems(entries, flat, units='in'):
    out = SM.hardware_problems(rows(entries, flat), flat, SM.gauge('steel', 16), units)
    return [SM.problem_text(p, units) for p in out]


def test_holes_are_found_by_size_and_tagged():
    f = plate((20, 20, .201 * IN), (20, 40, .203 * IN), (60, 30, .266 * IN), (80, 30, 9))
    n, s = rows([NUT, STUD], f)
    assert (n['tag'], sorted(n['pts'])) == ('H1', [pytest.approx((20, 20)), pytest.approx((20, 40))])
    assert (s['tag'], len(s['pts']), s['side']) == ('H2', 1, 'NEAR')
    assert problems([NUT, STUD], f) == []


@pytest.mark.parametrize('key', SM.HARDWARE_KEYS)
def test_a_missing_number_or_source_stops(key):
    """nothing is filled in from memory: the maker's page has to be read"""
    with pytest.raises(SM.GaugeError, match=f'no {key}: read them from the maker'):
        rows([{k: v for k, v in NUT.items() if k != key}], plate((20, 20, .201 * IN)))


def test_the_makers_limits_are_checked():
    f = plate((6, 20, .201 * IN), (40, 30, .201 * IN))
    assert problems([NUT], f) == ['HOLE CENTER FOR XN-10 TOO CLOSE TO EDGE: .236 (MIN .280)']
    assert problems([dict(NUT, min_t=.09 * IN)], plate((40, 30, .201 * IN))) == ['SHEET IS TOO THIN FOR XN-10: .060 (MIN .090)']
    assert problems([NUT], plate((40, 30, 9))) == ['NO ⌀.201 +.003/-.000 HOLE FOR XN-10']
    assert problems([dict(NUT, at=[(40, 30)])], plate((40, 30, .22 * IN))) == \
        ['HOLE FOR XN-10 IS ⌀.220, THE HARDWARE NEEDS ⌀.201 +.003/-.000']
    assert problems([dict(NUT, hole=5.0, hole_tol=(.08, 0), min_edge=7.2)], plate((6, 20, 5.0)), 'mm') == \
        ['HOLE CENTER FOR XN-10 TOO CLOSE TO EDGE: 6.00 (MIN 7.20)']


def test_two_parts_with_one_hole_size_need_their_places():
    f = plate((20, 20, .201 * IN), (60, 20, .201 * IN)); b = dict(NUT, pn='XB-10', side='near')
    with pytest.raises(SM.GaugeError, match="both fit the hole"):
        rows([NUT, b], f)
    n, s = rows([dict(NUT, at=[(20, 20)]), dict(b, at=[(60, 20)])], f)
    assert [len(n['pts']), len(s['pts'])] == [1, 1]
    assert SM.hardware_callout([n, s], .201 * IN, 'in') == '⌀.201 THRU, SEE FLAT PATTERN'      # sheet 1 can't tell them apart
    assert SM.hardware_callout(rows([NUT], f), .201 * IN, 'in') == '⌀.201 +.003/-.000 THRU, H1'
    assert SM.hardware_callout([n], 9, 'in') is None
    with pytest.raises(SM.GaugeError, match='no round hole at'):
        rows([dict(NUT, at=[(33, 33)])], f)
    with pytest.raises(SM.GaugeError, match="'near' or 'far'"):
        rows([dict(NUT, side='top')], f)


def test_hole_size_is_printed_as_the_maker_gives_it():
    r = dict(hole=.1875 * IN, hole_tol=(.003 * IN, 0))
    assert SM.hole_size(r, 'in') == '⌀.1875 +.003/-.000'
    assert SM.hole_size(dict(hole=7.2, hole_tol=(.08, 0)), 'mm') == '⌀7.2 +0.08/-0.00'


def test_a_makers_limit_cannot_be_accepted_as_designed():
    """rule 99: only our own shape limits can be accepted by name; a nut too near an edge fails in the press"""
    f = plate((6, 20, .201 * IN)); ps = SM.hardware_problems(rows([NUT], f), f, SM.gauge('steel', 16), 'in')
    ok = dict(check=SM.problem_text(ps[0], 'in'), where=ps[0]['where'], by='DG', date='2026-12-23', reason='test')
    left, taken, unused = SM.split_accepted(dict(accepted=[ok]), ps, 'in')
    assert len(left) == 1 and not taken and len(unused) == 1


def test_the_sheets_name_the_hardware(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAWING_INITIALS', 'DG')
    import make_sample as M
    sp = M.sm101_spec(str(tmp_path)); sp.pop('hole_callouts')
    sp['sheet_metal']['hardware'] = [NUT, STUD]
    out = tmp_path / 'SM-101.pdf'
    P.make_part(sp, str(out))
    ck = json.loads((tmp_path / 'SM-101.checks.json').read_text())
    hw = ck['sheet_metal']['hardware']
    assert [(h['tag'], h['pn'], h['qty'], h['side']) for h in hw] == [('H1', 'XN-10', 4, 'FAR'), ('H2', 'XS-4', 4, 'NEAR')]
    assert hw[0]['source'] == NUT['source'] and ck['sheet_metal']['release_ok']
    import pymupdf
    s1, s2 = (' '.join(pg.get_text().split()) for pg in pymupdf.open(out))
    assert 'CLINCH HARDWARE' in s2 and 'XN-10' in s2 and '4X ⌀.201 +.003/-.000 THRU, H1' in s2
    assert 'CLINCH HARDWARE (H1, H2) ON THE FLAT PATTERN SHEET' in s1
    assert 'HOLE SIZES AND LOCATIONS, FLAT PATTERN' in s1 and '⌀' not in s1 and 'XN-10' not in s1      # the holes are sized on the flat pattern only (rule 81)
