"""A dimension is its size alone, never the name of what it measures; a radius is called out where it can be seen, with a center mark
(DRAWING-RULES 51, 54b; the owner, 2026-12-30)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'drawing'), str(ROOT / 'tests' / 'look')]
import dwg
import part
import partdims
import samples


@pytest.fixture
def sheets(monkeypatch):
    got = []; real = part._part_sheet
    def spy(sp, no, *a, **k):
        r = real(sp, no, *a, **k); got.append((no, r[0], r[1])); return r
    monkeypatch.setattr(part, '_part_sheet', spy)
    return lambda: {no: (sh, V) for no, sh, V in got}      # the last one drawn of each sheet


def texts(sh): return [str(it[3]) for it in sh.items if it[0] == 'tx']


def crosses(sh, c, tol=.05):
    """thin lines whose middle is at c: a center mark is two."""
    return [it for it in sh.items if it[0] == 'pl' and len(it[1]) == 2 and abs((it[1][0][0] + it[1][1][0]) / 2 - c[0]) < tol and abs((it[1][0][1] + it[1][1][1]) / 2 - c[1]) < tol]


@pytest.mark.parametrize('name, said', [('TOP FACE', ''), ('SLOT LEFT', ''), ('', ''), (None, ''), ('B1', ''), ('±.001', '±.001'), ('BORE ±.001', '±.001'), ('+.002/-.000', '+.002/-.000'),
                                        ('WALL-2', ''), ('END - A', '')])
def test_only_a_tolerance_prints_beside_an_ordinate(name, said):
    assert partdims.beside_value(name) == said


def test_the_die_drawing(tmp_path, sheets):
    samples.brake_die(str(tmp_path)); s = sheets(); (one, V1), (two, V2) = s[1], s[2]
    dims = [t for t in texts(two) if any(c.isdigit() for c in t)]
    assert not [t for sh in (one, two) for t in texts(sh) if t.endswith(('LEFT', 'RIGHT', 'BOTTOM', 'BODY')) or 'TOP FACE ' in t or 'SEATING FACE ' in t]
    assert '3.044' in dims and '2.924' in dims                                     # where the V meets the slot, and the slot's floor
    assert '2X R0.060' in dims and '2X R0.060' not in texts(one)                     # called out where the end profile is large
    v = V2['right']; c = [v.P((12 * 25.4, y * 25.4, 3.44 * 25.4)) for y in (-.5262, .5262)]
    marks = [len(crosses(two, q, .3)) for q in c]
    assert sorted(marks) == [0, 2]                                                 # the radius its leader points to, and only that one
    x0, y0, *_ = v.bbox(); step = v.P((12 * 25.4, -25.4, 12.7))
    start = [max(it[1][:, 1]) if hasattr(it[1], 'shape') else max(p[1] for p in it[1]) for it in two.items if it[0] == 'pl' and it[2] == 'dim' and abs(it[1][0][0] - x0) < .01 and abs(it[1][1][0] - x0) < .01]
    assert start and abs(max(start) - (step[1] - dwg.EXT_GAP)) < .05               # the 0 line runs up to the corner it stands for
    ck = json.loads((tmp_path / 'brake_die.checks.json').read_text(encoding='utf-8'))
    assert ck['drafting_warnings'] == [] and ck['unclear_dims'] == [] and ck['radii_not_shown'] == []


def test_a_radius_that_reads_well_stays_and_gets_its_mark(tmp_path, sheets):
    samples.inch_block(str(tmp_path)); one, V = sheets()[1]
    assert '4X R0.25' in texts(one); v = V['top']
    assert sum(len(crosses(one, v.P((x * 1.25 * 25.4, y * .75 * 25.4, 12.7)))) for x in (-1, 1) for y in (-1, 1)) == 2


def test_a_typed_size_that_names_its_feature_is_listed(tmp_path):
    from build123d import Box, export_step
    export_step(Box(60, 40, 10), str(tmp_path / 'b.step'))
    spec = dict(file=str(tmp_path / 'b.step'), pn='N-1', title='BLOCK', material='6061-T6', process='milled', process_confirmed=True, units='mm', model_units='mm', ordinates=False)
    def listed(text):
        part.make_part(dict(spec, dims=[('lin', 'top', (-30, -20, 5), (30, -20, 5), 'h', 'above', {'text': text})]), str(tmp_path / 'b.pdf'))
        return [w['word'] for w in json.loads((tmp_path / 'b.checks.json').read_text(encoding='utf-8'))['drafting_warnings'] if w['problem'] == 'names_feature']
    assert listed('60 TOP FACE') == ['TOP'] and listed('60 ±0.1') == []
