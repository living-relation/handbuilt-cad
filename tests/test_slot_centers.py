"""A slot is sized by the distance between its two radius centres, never by its overall length, and a bent part's slots are on the flat
pattern only (DRAWING-RULES 53, 81a; the owner, 2026-12-26)."""
import os
import sys

import numpy as np
import pytest
from build123d import Pos, Rot, SlotOverall, extrude

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import cutouts as CO  # noqa: E402
import dwg  # noqa: E402
import test_flat_cutouts as F  # noqa: E402
import unfold as U  # noqa: E402
from test_flat_hole_callouts import draw as draw_bent, sheets  # noqa: E402
from test_open_bores_text_balloons import BLOCK, draw  # noqa: E402, F401  (a fixture)


def slot(x, y, length, width, z=0, h=20, a=0):
    return Pos(x, y, z) * Rot(0, 0, a) * extrude(SlotOverall(length, width), h)


def test_an_overall_length_typed_on_a_slot_is_listed(draw):  # noqa: F811
    ck, _, _ = draw(BLOCK - slot(10, 5, 40, 12), dims=[('note', 'top', (30, 5, 20), 'SLOT 12 X 40 THRU', 30, 30)])
    assert 'slot_overall' in [w['problem'] for w in ck['drafting_warnings']] and not ck['ready']
    ck, _, _ = draw(BLOCK - slot(10, 5, 40, 12), dims=[('note', 'top', (30, 5, 20), 'SLOT 12 X 28 CENTER TO CENTER THRU', 30, 30)])
    assert 'slot_overall' not in [w['problem'] for w in ck['drafting_warnings']]


@pytest.mark.parametrize('gap', [1.5, 3, 8, 40])
def test_a_slots_marks_never_touch(gap):
    sh = dwg.Sheet(); dwg.slot_marks(sh, (50, 50), (50 + gap, 50), 6.0)
    level = sorted((it[1][0][0], it[1][1][0]) for it in sh.items if it[0] == 'pl' and it[1][0][1] == it[1][1][1])
    assert len(level) == 3 and all(b > a for a, b in level) and all(q[0] > p[1] for p, q in zip(level, level[1:]))
    assert [round((a + b) / 2, 6) for a, b in level] == [50, 50 + gap / 2, 50 + gap]


def test_a_bent_part_keeps_its_slots_on_the_flat_pattern(tmp_path):
    """"it should always be on the flat pattern", also when a supplied blank can't be matched to the model."""
    F.SM.set_units('mm'); solid = F.angle(F.cut(20, 18, SlotOverall(20, 6))); r = U.unfold(solid, .42)
    for told in (True, False):
        with pytest.MonkeyPatch.context() as m:
            if not told: m.setattr(CO, 'told', lambda sm, flat: None)
            _, ck, _ = draw_bent(tmp_path, solid, sm=dict(flat=r.flat, bends=r.bends)); *formed, flat = sheets(tmp_path)
        assert 'SLOT 6.0 X 14.0' in ' '.join(flat.split()) and 'SLOT' not in ' '.join(formed) and 'R3.0' not in ' '.join(formed)


def test_the_flat_pattern_marks_both_radius_centres_and_the_middle(monkeypatch, tmp_path):
    F.SM.set_units('mm'); got = []; real = dwg.slot_marks
    monkeypatch.setattr(dwg, 'slot_marks', lambda sh, a, b, r: (got.append(np.linalg.norm(np.subtract(b, a))), real(sh, a, b, r)))
    _, ck, _ = draw_bent(tmp_path, F.angle(F.cut(20, 18, SlotOverall(20, 6)))); s = eval(ck['flat_scale'].replace(':', '/')); assert got == [pytest.approx(14 * s, abs=1e-3)]
