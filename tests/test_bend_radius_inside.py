"""Bent sheet metal: a bend's radius gets no leader on the folded views; the note and the bend table give the inside radius. A bend
that differs from the note gets its inside radius, called out from the open side of the bend. Never an outside radius
(DRAWING-RULES 54a). The owner, 2026-12-27: "for bench sheet metal Parts you don't typically dimension both radii"."""
import json, os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'drawing'), HERE]
import part, dwg
import test_unfold as TU
from build123d import export_step


def _draw(tmp_path, segs, **sm):
    export_step(TU.strip(segs, w=70, t=2.0, r=2.0).solids()[0], str(tmp_path / 'b.step'))
    spec = dict(file=str(tmp_path / 'b.step'), pn='BR-1', title='BENT BRACKET', process_confirmed=True, model_units='mm', units='mm', drawn='DG',
                shown_decimals=dict(unit='mm', decimals=1, min=1, zeros=False), process='laser, press_brake',
                sheet_metal=dict(material='aluminum', nonstandard=dict(tol_in=.004), cut='laser', mode='draft', **sm))
    got = []; real = part.place_leaders
    part.place_leaders = lambda sh, *a, **k: (got.append(sh), real(sh, *a, **k))[1]
    try: part.make_part(spec, str(tmp_path / 'b.pdf'), None, None)
    finally: part.place_leaders = real
    return got[0], json.load(open(tmp_path / 'b.checks.json')), spec


def test_a_bend_the_note_covers_gets_no_radius_leader(tmp_path):
    sh, ck, spec = _draw(tmp_path, [80, 90, 40])
    assert not [l.name for l in sh.leaders if l.name.lstrip('0123456789X ').startswith('R')]      # neither R2.0 nor R4.0
    assert any('R2.0 INSIDE' in n for n in spec['notes'])      # the note still says it
    assert ck['radii_not_shown'] == [] and ck['radius_leaders_over_part'] == []


def test_a_bend_that_differs_from_the_note_gets_its_inside_radius_inside_the_bend(tmp_path, monkeypatch):
    """the note says R3.0, the model's bend is R2.0: R2.0 is called out, up and left of this bend (its open side), with its whole
    leader there; the outside radius R4.0 never is."""
    sh = _odd(tmp_path, monkeypatch)
    names = [l.name for l in sh.leaders]
    assert 'R2.0' in names and 'R4.0' not in names
    ld = next(l for l in sh.leaders if l.name == 'R2.0'); tip = np.asarray(ld.path[0])
    assert all(q[0] < tip[0] and q[1] > tip[1] for q in ld.path[1:])      # left of the flange, above the base
    assert dwg.lead_problem(ld.path) is None      # still bent, with a level end (108a)


def _odd(tmp_path, monkeypatch):
    real_sheet = part._part_sheet

    def sheet(sp, *a, **k):      # the note's radius differs from the model's bend
        sp['sheet_metal']['_r'] = 3.0
        return real_sheet(sp, *a, **k)
    monkeypatch.setattr(part, '_part_sheet', sheet)
    return _draw(tmp_path, [80, 90, 40])[0]
