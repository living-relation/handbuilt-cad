"""A mesh part inside an assembly is drawn as well as it can be or left out, and never holds the drawing (DRAWING-RULES 16g; the owner,
2027-01-01: "It's a part in an assembly it has to be there. Why would you hold it? Draw it as best as possible or simplify")."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'drawing'), str(ROOT / 'tests')]
pytest.importorskip('build123d')
from build123d import Align, Box, Compound, Pos  # noqa: E402

import asm  # noqa: E402
import gate  # noqa: E402
import meshparts  # noqa: E402
from test_mesh_part_refused import _scan  # noqa: E402

UP = (Align.CENTER, Align.CENTER, Align.MIN)


def _spec(mesh):
    return dict(pn='T-16G', title='BOX WITH A BOUGHT KNOB', units='mm', exploded=dict(move=[(2, (0, 0, 40))]), items=[
        dict(item=1, qty=1, pn='B-1', desc='BASE', mat='6061-T6', process='mill', shapes=[Box(90, 70, 10, align=UP)]),
        dict(item=2, qty=1, pn='K-1', desc='KNOB', mat='NYLON', process='purchased', shapes=[mesh])])


def _made(tmp_path, mesh):
    import fitz
    ck = asm.make_assembly(_spec(mesh), str(tmp_path / 'a.pdf'))
    return ck, '\n'.join(p.get_text() for p in fitz.open(str(tmp_path / 'a.pdf'))), json.load(open(tmp_path / 'a.checks.json'))


@pytest.mark.parametrize('loose', [False, True])
def test_a_mesh_part_is_drawn_ballooned_and_holds_nothing(tmp_path, loose):
    ball = Pos(0, 0, 30) * _scan(12, 8)
    ck, text, rep = _made(tmp_path, Compound(list(ball.faces())) if loose else ball)
    assert [(m['item'], m['how'].split(',')[0]) for m in rep['mesh_parts']] == [(2, 'drawn as its outline')]
    assert 'mesh_body_warnings' not in rep and ck['not_ballooned'] == [] and 'NOT SHOWN' not in text
    assert not [o for o in gate.found(rep) if 'mesh' in o['text'].lower() or o['rule'].startswith('16')]


def test_a_mesh_that_gives_no_lines_is_left_out_and_its_row_stays(tmp_path, monkeypatch):
    monkeypatch.setattr(meshparts, 'draws', lambda s: False)
    ck, text, rep = _made(tmp_path, Pos(0, 0, 30) * _scan(12, 8))
    assert 'left out' in rep['mesh_parts'][0]['how'] and 'KNOB' in text and '(NOT SHOWN)' in ' '.join(text.split())
    assert ck['not_ballooned'] == [] and not [o for o in gate.found(rep) if o['rule'].startswith(('16', '25', '26', '27'))]


def test_a_real_part_is_not_touched():
    items = _spec(Box(10, 10, 10))['items']
    assert meshparts.ready('X', items) == (items, []) and meshparts.ready('X', items)[0][1] is items[1]
