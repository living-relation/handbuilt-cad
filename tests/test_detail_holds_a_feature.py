"""A detail is for a feature too small to read in its view, and a snap ring groove is no counterbore (DRAWING-RULES 21b, 49, 68)."""
import os
import sys

import pytest
from build123d import Align, Cylinder, Pos
from test_sizes_given import BLOCK, draw, missing, words  # noqa: F401

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
UP = (Align.CENTER, Align.CENTER, Align.MIN)
HOUSING = BLOCK - Cylinder(8, 20, align=UP) - Pos(0, 0, 6) * Cylinder(15, 14, align=UP) - Pos(0, 0, 15) * Cylinder(16.25, 1.85, align=UP)
CUT = dict(slot='right', origin=(0, 0, 10), label='A-A')
GROOVE = dict(parent='right', center=(0, 15.6, 16.9), radius=4.5, scale=5, label='B', min_pg_r=4)
SIZES = [('width', (0, 16.25, 15), (0, 16.25, 16.85), 'v', 26), ('from the face', (0, 16.25, 16.85), (0, 15, 20), 'v', 40)]


@pytest.mark.parametrize('center, empty', [((0, 0, 20), True), ((0, 0, 10), True), ((50, 0, 20), False)])      # on a plain edge, on a bare face, on a corner
def test_a_detail_with_nothing_small_in_it_is_an_open_item(words, center, empty):
    ck, _ = words(BLOCK, details=[dict(parent='front', center=center, radius=6, scale=2, label='B', at=(330, 210))])
    assert ck['details_empty'] == ([dict(detail='B', view='front', sheet=1)] if empty else []) and ck['ready'] is not empty


def test_a_snap_ring_groove_is_sized_once_in_its_detail(words):
    ck, (one,) = words(HOUSING, section=CUT, details=[dict(GROOVE, dims=SIZES)])
    assert any('⌀30 ↧14' in w for w in one) and [w for w in one if '32.5' in w] == ['⌀32.5']      # on the section, never '⌴ ⌀32.5'
    assert one.count('1.85') == one.count('3.15') == 1 and not {'15', '16.85'} & set(one) and ck['details_empty'] == [] and missing(ck) == [] and ck['ready']


def test_without_sizes_in_the_detail_the_section_places_the_groove(words):
    _, (one,) = words(HOUSING, section=CUT, details=[GROOVE]); assert {'15', '16.85', '⌀32.5'} <= set(one)


def test_no_hatch_behind_the_letter_of_a_detail(words, monkeypatch):
    import dwg
    import part
    got = []; real = dwg.render
    monkeypatch.setattr(dwg, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1]); monkeypatch.setattr(part, 'render', dwg.render, raising=False)
    words(HOUSING, section=CUT, details=[GROOVE]); sh = got[0]
    (x, y), = [(i[1], i[2]) for i in sh.items if i[0] == 'tx' and i[3] == 'B' and i[4] == 4.5]
    assert any(i[0] == 'ha' for i in sh.items) and not part.on_hatch(sh, part.letter_box((x, y)).buffer(-.01))
