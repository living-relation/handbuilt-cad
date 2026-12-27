"""A bend's inside radius is called out from the open side of the bend (DRAWING-RULES 54a). The owner, 2026-12-26: "The R2
annotation should be placed on the inside of the bend so the leader doesn't cross over the body"."""
import json, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'drawing'), HERE]
import part, dwg
import test_unfold as TU
from build123d import export_step


def _draw(tmp_path, segs):
    export_step(TU.strip(segs, w=70, t=2.0, r=2.0).solids()[0], str(tmp_path / 'b.step'))
    spec = dict(file=str(tmp_path / 'b.step'), pn='BR-1', title='BENT BRACKET', process_confirmed=True, model_units='mm', units='mm', drawn='DG',
                shown_decimals=dict(unit='mm', decimals=1, min=1, zeros=False), process='laser, press_brake',
                sheet_metal=dict(material='aluminum', nonstandard=dict(tol_in=.004), cut='laser', mode='draft'))
    got = []; real = part.place_leaders
    part.place_leaders = lambda sh, *a, **k: (got.append(sh), real(sh, *a, **k))[1]
    try: part.make_part(spec, str(tmp_path / 'b.pdf'), None, None)
    finally: part.place_leaders = real
    return got[0], json.load(open(tmp_path / 'b.checks.json'))


def test_inside_radius_sits_in_the_open_side_of_the_bend(tmp_path):
    """an L bracket, flange up at the right: the R2.0 text is up and left of the bend, and so is its whole leader."""
    sh, ck = _draw(tmp_path, [80, 90, 40])
    assert ck['radius_leaders_over_part'] == []
    ld = next(l for l in sh.leaders if l.name == 'R2.0')
    tip, end = np.asarray(ld.path[0]), np.asarray(ld.path[-1])
    assert end[0] < tip[0] and end[1] > tip[1], ld.path      # the open side of this bend is up and to the left
    assert all(q[0] < tip[0] and q[1] > tip[1] for q in ld.path[1:])      # the whole leader: left of the flange, above the base
    assert dwg.lead_problem(ld.path) is None      # still bent, with a level end (108a)


def test_outside_radius_stays_outside(tmp_path):
    sh, _ = _draw(tmp_path, [80, 90, 40])
    ld = next(l for l in sh.leaders if l.name == 'R4.0')
    assert ld.path[-1][0] > ld.path[0][0]      # right of the bend, away from the part
