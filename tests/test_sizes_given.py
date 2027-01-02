"""Sizes a drawing gives without an ordinate: in a hole table's SIZE column (DRAWING-RULES 50b, 52) or by the note that the 3D
model gives the rest (64); grooves in line are no hole (21d); `hole_callouts: False` says which radii it leaves out (54)."""
import json
import math
import os
import sys

import pytest
from build123d import Align, Axis, Box, Cylinder, Pos, RegularPolygon, Rot, export_step, extrude, fillet

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import draftcheck  # noqa: E402
import feat  # noqa: E402
import part  # noqa: E402

BLOCK = Box(100, 60, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
PLACES = [(-30, -15), (-5, -15), (20, 10)]
HEXES = BLOCK
for _p in PLACES:
    HEXES -= Pos(*_p, 15) * extrude(RegularPolygon(6.9, 6, major_radius=False), 5)
ROUNDED = fillet(BLOCK.edges().filter_by(Axis.Z), 5)
REST = 'FEATURES WITHOUT A DIMENSION ARE DEFINED BY THE 3D MODEL: CHECK THEM BY 3D SCAN.'


@pytest.fixture
def draw(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAWING_INITIALS', 'TP')

    def go(solid, **kw):
        f = str(tmp_path / 'p.step'); export_step(solid.solids()[0], f)
        part.make_part({**dict(file=f, pn='P-1', title='PLATE', material='6061', process='milled', process_confirmed=True, units='mm'), **kw}, str(tmp_path / 'p.pdf'))
        return json.load(open(tmp_path / 'p.checks.json'))
    return go


def table(size):
    return [('htable', 'top', (-50, -30, 20), [(f'E{i}', (*p, 20), None, size) for i, p in enumerate(PLACES, 1)], {'at': (20, 265)})]


def missing(ck):
    return [(m['axis'], m['from_low_side']) for m in ck['sizes_missing']]


FLATS = [('Y', v) for v in ('8.1', '21.9', '33.1', '46.9')]


@pytest.mark.parametrize('size, left', [
    ('HEX 13.8 A/F ↧5', []),
    ('HEX 13.8 A/F THRU', [('Z', '15')]),       # no depth said: the floor is still open
    ('HEX 12.8 A/F ↧5', FLATS),                 # another size is not these flats
    ('HEX 13.8 A/F ↧4', [('Z', '15')]),
])
def test_a_size_in_a_hole_table_counts(draw, size, left):
    assert missing(draw(HEXES, dims=table(size))) == left


def test_a_stand_in_for_the_table_keeps_its_sizes():
    rec = part._dim_records([('htable', 'top', (0, 0, 0), [('E1', (1, 2, 3))], {'size_of': {'E': 'HEX 13.8 A/F THRU'}})], 'htable')
    assert rec[0]['size'] == 'HEX 13.8 A/F THRU'


def test_the_note_leaves_the_rest_to_the_model(draw):
    ck = draw(HEXES, notes=[REST])
    assert ck['sizes_missing'] == [] and len(ck['not_printed']) == 5 and ck['ready']
    ck = draw(HEXES)
    assert missing(ck) == FLATS + [('Z', '15')] and ck['not_printed'] == [] and not ck['ready']


@pytest.mark.parametrize('note, gives', [
    (REST, True), ('3D MODEL DEFINES THE REST.', True), ('3D MODEL DEFINES ALL FEATURES NOT DIMENSIONED.', True),
    ('THE 3D MODEL DEFINES EVERY OTHER FEATURE.', True), ('POCKETS NOT DIMENSIONED HERE: MACHINE PER 3D MODEL (STEP).', True),
    ('ITEMS MARKED (NOT SHOWN) ARE NOT IN THE 3D MODEL.', False), ('PRINT FROM THE 3D MODEL.', False), ('SEE MODEL NUMBER 12 FOR THE REST.', False),
])
def test_which_notes_say_so(note, gives):
    assert draftcheck.model_gives_rest(dict(notes=[note])) is gives
    assert draftcheck.model_gives_rest(dict(extra_sheets=[dict(notes=[note])])) is gives


def groove(x):
    return Pos(x, 0, 20) * Rot(0, 90, 0) * Cylinder(1.3, 13)


def test_grooves_in_line_are_no_hole():
    for s in (BLOCK - groove(-20) - groove(20), BLOCK - groove(0) - Pos(0, 0, 20) * Box(3, 20, 6)):      # two in line; one cut in two
        holes, radii, _ = feat.analyze(s.solids()[0])
        assert holes == [] and [round(r['span'], 3) for r in radii] == [round(math.pi, 3)]


def test_a_hole_cut_in_two_by_a_slot_is_still_a_hole():
    bore = BLOCK - Pos(0, 0, 10) * Rot(0, 90, 0) * Cylinder(3, 100) - Pos(0, 0, 10) * Box(20, 40, 20)
    (h,), radii, _ = feat.analyze(bore.solids()[0])
    assert h['through'] and len(h['walls']) == 2 and radii == []


def test_grooves_add_no_sheet_and_stay_listed(draw):
    ck = draw(BLOCK - groove(-20) - groove(20))
    assert ck['radii_not_shown'] and ('Y', '30') in missing(ck) and not ck['ready'] and not ck.get('aux_views')


def test_a_groove_radius_typed_on_the_drawing_is_given(draw):
    ck = draw(BLOCK - groove(-20) - groove(20), dims=[('note', 'top', (-20, 0, 18.7), 'R1.3 X 13 LONG, 2 PLACES', 20, 20)])
    assert ck['radii_not_shown'] == []


def test_radii_left_out_with_the_hole_callouts_are_recorded_and_hold_nothing(draw):
    ck = draw(ROUNDED, hole_callouts=False)
    assert [(r['radius'], r['count']) for r in ck['not_printed']] == [('5', 4)] and ck['ready'] and ck['drafting_warnings'] == []
    for kw in (dict(dims=[('note', 'top', (48.5, 28.5, 20), '4X R5', 20, 10)]), dict(skip_radii=[5.0]), dict(radii=False),
               dict(extra_sheets=[dict(hole_callouts=True)])):
        assert draw(ROUNDED, hole_callouts=False, **kw)['not_printed'] == [], kw
