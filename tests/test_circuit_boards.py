"""A circuit board in an assembly drawing is a plain board with its few main parts (DRAWING-RULES 16f)."""
import json
import os
import sys

import pytest
from build123d import Align, Box, Compound, Cylinder, Pos, Rot, export_step, import_step

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'drawing'))
import boards

UP = (Align.CENTER, Align.CENTER, Align.MIN)


def pcb(names=True, tilt=None, notch=False, extra=()):
    """a 100 x 60 x 1.6 board: 4 screw holes, a via, 40 small parts, a tall part, a chip, a plug at the edge and one in the middle."""
    b = Box(100, 60, 1.6, align=UP)
    for x in (-45, 45):
        for y in (-25, 25):
            b -= Pos(x, y, 0) * Cylinder(1.6, 1.6, align=UP)
    b -= Pos(0, 20, 0) * Cylinder(0.3, 1.6, align=UP)
    if notch:
        b -= Pos(25, 15, 0) * Box(50, 30, 1.6, align=UP)
    parts = [('PCB', b.solids()[0])]
    parts += [(f'R{i}', Pos(-38 + 4 * (i % 20), -14 - 4 * (i // 20), 1.6) * Box(1.6, 0.8, 0.5, align=UP)) for i in range(40)]
    parts += [('K1', Pos(-20, 5, 1.6) * Box(15, 15, 16, align=UP)), ('U1', Pos(10, 0, 1.6) * Box(10, 10, 1.4, align=UP)),
              ('PLUG', Pos(48, -10, 1.6) * Box(9, 10, 6, align=UP)), ('J7', Pos(-20, 20, 1.6) * Box(12, 5, 8, align=UP)), *extra]
    kids = []
    for n, s in parts:
        k = Compound(children=[s])
        if names:
            k.label = n
        kids.append(k)
    c = Compound(children=kids)
    return c.moved(tilt) if tilt else c


def row(**k):
    return dict(dict(item=2, qty=1, pn='P-2', desc='CONTROL PCB, ASSEMBLED', shapes=[pcb()]), **k)


def simple(*rows, **spec):
    return boards.swapped(dict(spec, items=list(rows)))


def names(rep):
    return sorted(p['name'] for p in rep['main_parts'])


def test_plain_board_with_its_main_parts():
    it = row(); out, (rep,) = simple(it)
    assert names(rep) == ['J7', 'K1', 'PLUG'] and rep['left_out'] == 41
    assert rep['drawn'] == 'rectangle' and rep['holes'] == 4      # the via is not a screw hole
    sols = out['items'][0]['shapes'][0].solids()
    assert len(sols) == 4
    assert tuple(max(sols, key=lambda s: s.bounding_box().size.X).bounding_box().size) == pytest.approx((100, 60, 1.6))
    assert len(it['shapes'][0].solids()) == 45 and len(it['shapes'][0].children) == 45      # the model is not touched


def test_without_names_the_place_and_height_tell():
    _, (rep,) = simple(row(shapes=[pcb(names=False)]))
    assert sorted(p['why'] for p in rep['main_parts']) == ["at the board's edge", 'sets the height']


def test_a_flat_list_of_solids_reads_the_same():
    _, (rep,) = simple(row(shapes=list(pcb().solids())))
    assert len(rep['main_parts']) == 2 and rep['left_out'] == 42


def test_moved_and_turned_board_keeps_its_names_and_place():
    at = Pos(30, 40, 50) * Rot(90, 0, 25); it = row(shapes=[pcb(tilt=at)]); out, (rep,) = simple(it)
    assert names(rep) == ['J7', 'K1', 'PLUG'] and rep['holes'] == 4
    a, b = (s.bounding_box() for s in (it['shapes'][0], out['items'][0]['shapes'][0]))
    assert tuple(a.min) == pytest.approx(tuple(b.min), abs=1e-3) and tuple(a.max) == pytest.approx(tuple(b.max), abs=1e-3)


def test_a_part_that_touches_another_part_shows_and_a_pad_does_not_count():
    lug = dict(item=3, qty=1, pn='P-3', desc='HEAT SINK', shapes=[Pos(10, 0, 3) * Box(8, 8, 5, align=UP)])
    assert 'U1' in names(simple(row(), lug)[1][0])
    chips = [(f'Q{i}', Pos(20 + 7 * (i % 3), 7 + 7 * (i // 3), 1.6) * Box(6, 6, 1.4, align=UP)) for i in range(6)]
    pad = dict(item=3, qty=1, pn='P-3', desc='GAP PAD', shapes=[Pos(27, 10.5, 3) * Box(22, 15, 1, align=UP)])
    assert names(simple(row(shapes=[pcb(extra=chips)]), pad)[1][0]) == ['J7', 'K1', 'PLUG']


def test_a_board_that_is_no_rectangle_keeps_its_outline():
    out, (rep,) = simple(row(shapes=[pcb(notch=True)]))
    assert rep['drawn'] == 'own outline'
    b = max(out['items'][0]['shapes'][0].solids(), key=lambda s: s.bounding_box().size.X)
    assert b.volume == pytest.approx((100 * 60 - 50 * 30) * 1.6, rel=0.01)
    assert tuple(b.bounding_box().min)[2] == pytest.approx(0, abs=1e-6)


def test_two_copies_show_the_same_parts_and_a_view_that_moves_one_moves_the_simple_one():
    a, b = pcb(), pcb(tilt=Pos(0, 0, 40)); lug = dict(item=3, qty=1, pn='P-3', desc='CLIP', shapes=[Pos(10, 0, 43) * Box(8, 8, 5, align=UP)])
    out, (rep,) = simple(row(qty=2, shapes=[a, b]), lug, exploded=dict(custom=[(2, b, (0, 0, 30))]))
    s = out['items'][0]['shapes']
    assert len(s) == 2 and len(s[0].solids()) == len(s[1].solids()) == 5 and 'U1' in names(rep)
    assert out['exploded']['custom'][0][1] is s[1]


def test_the_engineer_picks():
    box = dict(item=1, qty=1, pn='P-1', desc='BOX', shapes=[Pos(0, 0, -5) * (Box(130, 90, 50, align=UP) - Pos(0, 0, 2) * Box(120, 80, 46, align=UP))])
    assert names(simple(row(pcb_show=['U1', (-20, 20, 5)]), box)[1][0]) == ['J7', 'U1']
    assert simple(row(pcb_show=[]), box)[1][0]['main_parts'] == []
    with pytest.raises(ValueError, match='U9'):
        simple(row(pcb_show=['U9']))
    spec = dict(items=[row(pcb=False)])
    assert boards.swapped(spec) == (spec, [])
    assert simple(row(desc='CONTROLLER', pcb=True))[1][0]['left_out'] == 41


def test_what_sets_the_overall_size_stays():
    small = [('C9', Pos(0, 30.4, 1.6) * Box(1.6, 0.8, 0.5, align=UP))]
    out, (rep,) = simple(row(shapes=[pcb(extra=small)]))
    assert 'C9' in names(rep)


@pytest.mark.parametrize('it', [dict(desc='PCB STANDOFF', shapes=[Cylinder(3, 10), Pos(20, 0, 0) * Cylinder(3, 10)]), dict(desc='BRACKET'),
                                dict(desc='PCB, BARE', shapes=[Box(100, 60, 1.6)])])
def test_other_rows_are_left_alone(it):
    spec = dict(items=[row(**it)])
    assert boards.swapped(spec) == (spec, [])


def test_the_drawing_says_what_it_left_out(tmp_path, monkeypatch):
    import asm
    monkeypatch.setenv('DRAWING_INITIALS', 'TP')
    step = tmp_path / 'b.step'; export_step(pcb(), str(step)); board = import_step(str(step)).moved(Pos(0, 0, 8))
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', mat='6061-T6', shapes=[Box(120, 80, 8, align=UP)]), row(mat='FR-4', shapes=[board])]
    pdf = str(tmp_path / 'a.pdf')
    asm.make_assembly(dict(title='T', pn='T-1', units='mm', items=items, exploded=dict(move=[(2, (0, 0, 40))])), pdf)
    ck = json.load(open(os.path.splitext(pdf)[0] + '.checks.json'))
    (rep,) = ck['circuit_boards']
    assert rep['item'] == 2 and names(rep) == ['J7', 'K1', 'PLUG'] and rep['left_out'] == 41
    assert not ck['explode_problems'] and not ck['not_ballooned']
