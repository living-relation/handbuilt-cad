"""A note on how the parts go together prints only when a person asked for it (DRAWING-RULES 40d; the owner, 2027-01-02: "Drawings don't need
specific assembly notes like "bolt in head first" unless user asks for it ... Less is more")."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Box, Pos  # noqa: E402
import asked  # noqa: E402
import asm  # noqa: E402
import part  # noqa: E402

left = lambda note: part.trim_notes('T-1', [note], False)[0]


@pytest.mark.parametrize('note', ['BOLT IN HEAD FIRST.', 'ITEM 3: HEAD DOWN IN THE POCKET, NUT ON TOP.', 'INSTALL COVER BEFORE BRACKET.', 'FIT ITEM 4 LAST.',
                                  'PRESS BEARING IN FIRST.', 'ASSEMBLY SEQUENCE: 1, 3, 2.', 'ASSEMBLE IN THE ORDER SHOWN.', 'Install item 2 after item 5.'])
def test_it_is_left_off(note):
    assert left(note) == [] and part.trim_notes('T-1', [note], False)[1]


@pytest.mark.parametrize('note', ['TORQUE ALL SCREWS TO 5 N·m.', 'APPLY LOCTITE 243 TO ITEM 3.', 'INSTALL INSERTS AFTER PLATING.', 'PRESS IN PINS AFTER THE ANODIZE.', 'SEE FIRST ARTICLE REPORT.',
                                  'INSTALL PER FIRST ARTICLE.', 'M5 HEX HEAD SCREWS, 18-8 SS.', 'MASK THREADS BEFORE PAINTING.', 'BAG AND TAG WITH PART NUMBER.', 'PRESS FIT.', 'WELD PER AWS D1.1.'])
def test_a_shop_note_stays(note):
    assert left(note) == [note]


def test_only_its_own_step_goes():
    assert left('TORQUE SCREWS TO 5 N·m. INSTALL COVER BEFORE BRACKET.') == ['TORQUE SCREWS TO 5 N·m.']
    assert left('FIT ITEM 2 FIRST, TORQUE SCREWS TO 5 N·m.') == ['TORQUE SCREWS TO 5 N·m.']
    assert part.trim_notes('T-1', ['BOLT IN HEAD FIRST.'])[0] == ['BOLT IN HEAD FIRST.']      # asked for


def test_on_a_drawing(tmp_path, capsys):
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[Box(60, 40, 5)]), dict(item=2, qty=1, pn='P-2', desc='COVER', shapes=[Pos(0, 0, 10) * Box(60, 40, 5)])]
    spec = dict(title='BOX', pn='T-40', items=items, units='mm', exploded=dict(base=[1], move=[(2, (0, 0, 40))]), notes=['BOLT IN HEAD FIRST.', 'TORQUE SCREWS TO 5 N·m.'])
    make = lambda **k: asm.make_assembly(dict(spec, **k), str(tmp_path / 'a.pdf'))
    ck = make()
    assert ck['notes_refused'] == ['BOLT IN HEAD FIRST.'] and ck['asked_for'] == {} and 'NOTE: T-40' in capsys.readouterr().out
    assert not [i for i in ck['open_items'] if 'HEAD FIRST' in i['text']]
    ck = make(asked_for=dict(assembly_notes='TP'))
    assert ck['notes_refused'] == [] and ck['asked_for'] == {'assembly_notes': 'TP'}
    with pytest.raises(asked.NotAskedFor):
        make(asked_for=dict(assembly_notes='Claude'))
