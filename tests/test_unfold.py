"""The blank unfolded from the formed model (DRAWING-RULES 86a): size, bend lines, holes and bend directions against blanks
worked out by hand (BA = angle (R + K t)), what it refuses, and the drawing made with no flat pattern supplied."""
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
from build123d import (Align, Axis, Box, Circle, Compound, Cone, Cylinder, Edge, Face, Line, Plane, Polygon, Pos, Rot,  # noqa: E402
                       ThreePointArc, Vector, Wire, chamfer, export_step, extrude, fillet, import_step, make_face)
import geom as G  # noqa: E402
import sheetmetal as SM  # noqa: E402
import unfold as U  # noqa: E402

T, R, K = 1.5, 2.0, .4
UPZ = (Align.CENTER, Align.CENTER, Align.MIN)


def ba(deg, r=R, t=T, k=K):
    return math.radians(deg) * (r + k * t)


def strip(segs, w=40, t=T, r=R):
    """a strip bent along Y: segs = [length, angle, length, angle ...], a positive angle bends up. The first length lies
    on z = 0 and starts at x = 0."""
    x = z = a = 0.0; low, top = [], []
    for i, s in enumerate(segs):
        d = (math.cos(a), math.sin(a)); n = (-d[1], d[0])
        if i % 2 == 0:
            q = (x + s * d[0], z + s * d[1]); up = lambda p: (p[0] + t * n[0], p[1] + t * n[1])
            low.append([(x, z), q]); top.append([up((x, z)), up(q)]); x, z = q
        else:
            g = 1 if s > 0 else -1; A = math.radians(s); rl, ru = (r + t, r) if g > 0 else (r, r + t)
            c = (x + g * rl * n[0], z + g * rl * n[1]); P = lambda q, b: (c[0] + g * q * math.sin(b), c[1] - g * q * math.cos(b))
            low.append([P(rl, a + f * A) for f in (0, .5, 1)]); top.append([P(ru, a + f * A) for f in (0, .5, 1)])
            a += A; x, z = low[-1][-1]
    v = lambda p: (p[0], 0, p[1])
    e = [Edge.make_line(*map(v, c)) if len(c) == 2 else Edge.make_three_point_arc(*map(v, c)) for c in low + top]
    e += [Edge.make_line(v(low[i][i]), v(top[i][i])) for i in (0, -1)]
    return extrude(Face(Wire(e)), w, dir=(0, 1, 0))


def flange(p0, p1, h, deg=90, up=True):
    """a bend and a flange h long on the edge p0-p1 of a base plate (z 0 to T), outward to the right of p0 -> p1."""
    p0, p1 = Vector(*p0), Vector(*p1); x = (p1 - p0).normalized(); a = math.radians(deg)
    pl = Plane((p0.X, p0.Y, 0), x_dir=(x.Y, -x.X, 0), z_dir=(x.X, x.Y, 0)); s = pl.y_dir.Z * (1 if up else -1)
    cy = pl.y_dir.Z * (R + T if up else -R); P = lambda r, b: (r * math.sin(b), cy - s * r * math.cos(b))
    o, i = [P(R + T, f * a) for f in (0, .5, 1)], [P(R, f * a) for f in (1, .5, 0)]
    far = lambda p: (p[0] + h * math.cos(a), p[1] + s * h * math.sin(a))
    f = make_face([ThreePointArc(*o), Line(o[2], far(o[2])), Line(far(o[2]), far(i[0])), Line(far(i[0]), i[0]), ThreePointArc(*i), Line(i[2], o[0])])
    return extrude(pl * f, (p1 - p0).length, dir=pl.z_dir)


def tray():
    """a plate with an up flange that a notch cuts in two, a flange at 45 degrees in plan bent 60, and a down flange."""
    base = extrude(Polygon((0, 0), (120, 0), (120, 50), (90, 80), (0, 80), align=None), T)
    s = base + flange((0, 0), (120, 0), 25) + flange((120, 50), (90, 80), 20, 60) + flange((0, 80), (0, 4), 18, 90, False)
    s = s - Pos(60, -5, -1) * Box(12, 14, 60, align=UPZ)
    for x, y in ((20, 20), (20, 60), (80, 60)):
        s = s - Pos(x, y, 0) * Cylinder(3, 10)
    return s


def test_the_samples_unfold_to_their_hand_made_blanks():
    for formed, (flat, bends), k in ((G.bracket(), G.flat()[::2], G.K), (G.copper_bar(), G.copper_flat(), G.CK)):
        r = U.unfold(formed, k)
        assert r.warnings == [] and r.flat.volume == pytest.approx(flat.volume, rel=1e-6)
        for a, b in ((r.flat, flat), (flat, r.flat)):
            d = a - b
            assert sum(s.volume for s in d.solids()) < 1e-3 if d else True       # the same blank, place for place
        for a, b in zip(r.bends, bends, strict=True):
            assert (a['id'], a['dir'], a['angle']) == (b['id'], b['dir'], b['angle'])
            assert a['p0'] == pytest.approx(b['p0'], abs=1e-4) and a['p1'] == pytest.approx(b['p1'], abs=1e-4)
    assert r.radius_mm == pytest.approx(G.CR) and r.t_mm == pytest.approx(G.CT)


@pytest.mark.parametrize('segs', [[80], [30, -90, 60, -90, 30], [40, 45, 20, -45, 40], [50, 180, 10], [60, 120, 30], [100, 15, 30],
                                  [20, 90, 25, -90, 60, -90, 25, 90, 20]])
def test_blank_length_is_the_flats_plus_the_bend_allowances(segs):
    r = U.unfold(strip(segs), K); b = r.flat.bounding_box().size
    want = sum(ba(abs(s)) if i % 2 else s for i, s in enumerate(segs))
    assert (b.X, b.Y, b.Z) == (pytest.approx(want, abs=1e-3), pytest.approx(40, abs=1e-3), pytest.approx(T, abs=1e-3))
    angles = segs[1::2]
    want = [(abs(a), 'UP' if a > 0 else 'DOWN') for a in angles]
    if segs[0] == 30:                                    # this U lies on its other leg, so it is seen from inside
        want = [(90, 'UP')] * 2
    assert [(x['angle'], x['dir']) for x in r.bends] == want
    assert len(r.flat.faces()) == 6                      # one clean rectangle: no seams left at the bends


def test_tray_with_a_notched_bend_and_a_slanted_flange():
    r = U.unfold(tray(), K)
    assert [(b['dir'], b['angle']) for b in r.bends] == [('DOWN', 90), ('UP', 90), ('UP', 60)]        # the notch splits no bend
    b1, b2, b3 = r.bends
    assert b1['p0'][0] == b1['p1'][0] == pytest.approx(18 + ba(90) / 2, abs=1e-4)
    assert b2['p1'][0] - b2['p0'][0] == pytest.approx(120, abs=1e-3) and b2['p0'][1] == pytest.approx(25 + ba(90) / 2, abs=1e-4)
    assert abs(b3['p1'][0] - b3['p0'][0]) == pytest.approx(30, abs=1e-3)
    holes = [w for w in max(r.flat.faces(), key=lambda f: f.center().Z).inner_wires()]
    assert len(holes) == 3 and all(w.edges()[0].geom_type.name == 'CIRCLE' and w.length == pytest.approx(6 * math.pi) for w in holes)


def test_a_turned_part_and_a_step_file_unfold_the_same(tmp_path):
    f = str(tmp_path / 'p.step'); export_step(strip([60, 90, 30]).rotate(Axis.Z, 30), f)
    r = U.unfold(import_step(f), K); b = r.bends[0]
    assert r.flat.volume == pytest.approx((90 + ba(90)) * 40 * T, rel=1e-5) and b['angle'] == 90
    assert math.dist(b['p0'], b['p1']) == pytest.approx(40, abs=1e-3)


def test_corner_radii_stay_arcs_and_a_countersink_keeps_the_small_hole():
    s = strip([60, 90, 30]); c = [e for e in s.edges() if abs(e.length - T) < 1e-6 and abs(e.center().X) < 1e-6]
    r = U.unfold(fillet(c, 5), K); arcs = [e for e in r.flat.edges() if e.geom_type.name == 'CIRCLE']
    assert len(arcs) == 4 and all(a.radius == pytest.approx(5, abs=1e-3) for a in arcs) and r.warnings == []
    r = U.unfold(s - Pos(20, 20, 0) * Cylinder(2, 10) - Pos(20, 20, T - 1) * Cone(2, 4, 2, align=UPZ), K)
    hole, = max(r.flat.faces(), key=lambda f: f.center().Z).inner_wires()
    assert hole.length == pytest.approx(4 * math.pi, rel=1e-3) and r.warnings == []


def test_a_countersink_or_counterbore_is_no_mismatch_and_a_plain_pocket_is_carried():
    """a hole stepped on one face is how the part is meant: the blank keeps the small hole and the drawing sizes the step. It
    used to be listed as "one face is cut back more than the other", which held every bent part with a countersink (rule 111).
    A pocket with a flat floor and full metal round it is on the blank (rule 81b, tests/test_flat_pockets.py). Metal taken off
    one face any other way still is listed."""
    s = strip([60, 90, 30]); hole = Pos(20, 20, 0) * Cylinder(2, 10)
    assert U.unfold(s - hole - Pos(20, 20, T - .5) * Cylinder(4, 1), K).warnings == []                   # a counterbore
    assert U.unfold(s - hole - Pos(20, 20, .5) * Cone(4, 2, 1), K).warnings == []                        # a countersink on the other face
    r = U.unfold(s - Pos(20, 20, T - .5) * Cylinder(4, 1), K)                                             # a round pocket, no hole in it
    assert r.warnings == [] and r.flat.volume == pytest.approx(U.unfold(s, K).flat.volume - math.pi * 16, abs=.05)
    for cut in (hole + Pos(23, 20, T - .5) * Cylinder(4, 1),                                             # a pocket beside a hole, not round it
                Pos(20, 20, T - .5) * (Cylinder(5, 1) - Cylinder(3, 1))):                                # a ring groove round solid metal
        w = U.unfold(s - cut, K).warnings
        assert len(w) == 1 and 'cut back more than the other' in w[0], cut


def test_a_square_cut_across_a_bend_unfolds():
    r = U.unfold(strip([60, 90, 30]) - Pos(63.5, 20, 0) * Box(12, 8, 14), K)
    hole, = max(r.flat.faces(), key=lambda f: f.center().Z).inner_wires()
    b = hole.bounding_box()
    assert b.size.Y == pytest.approx(8, abs=1e-3) and b.min.X == pytest.approx(57.5, abs=1e-3)
    assert b.max.X == pytest.approx(60 + ba(90) + 7 - (R + T), abs=1e-3)


def _rounded():
    s = strip([60, 90, 30])
    return chamfer([e for e in s.edges() if e.geom_type.name == 'LINE' and abs(e.center().X) < 1e-6 and e.length > 20], .3)


REFUSED = [
    ('sharp corner', lambda: Box(60, 40, T, align=(Align.MIN,) * 3) + Box(T, 40, 30, align=(Align.MIN,) * 3), 'sharp corner'),
    ('machined block', lambda: Box(60, 40, 20) - Pos(0, 0, 5) * Cylinder(8, 20) - Pos(0, 0, 8) * Cylinder(12, 20), 'not reached'),      # a stepped bore: no pocket a blank carries (rule 81b)
    ('fused stud', lambda: strip([60, 90, 30]) + Pos(20, 20, T) * Cylinder(3, 12, align=UPZ), 'added feature'),
    ('round tube', lambda: fillet(Box(60, 40, 40).edges().filter_by(Axis.X), 4) - fillet(Box(60, 37, 37).edges().filter_by(Axis.X), 2.5), 'closes on itself'),
    ('slanted hole through a bend', lambda: strip([60, 90, 30]) - Pos(61, 20, 0) * Rot(0, -45, 0) * Cylinder(4, 30), 'cut through the bend'),
    ('edge breaks on both faces', _rounded, 'both faces'),
    ('standing up', lambda: strip([60, 90, 30]).rotate(Axis.X, 90), "spec 'rotate'"),
    ('two bodies', lambda: Compound(children=[Box(9, 9, 1), Pos(20, 0, 0) * Box(9, 9, 1)]), '2 solid bodies'),
]


@pytest.mark.parametrize('make, why', [r[1:] for r in REFUSED], ids=[r[0] for r in REFUSED])
def test_a_part_that_cannot_be_unfolded_says_why(make, why):
    with pytest.raises(U.UnfoldError, match=why):
        U.unfold(make(), K)


def _spec(tmp_path, solid, **sm):
    f = str(tmp_path / 'part.step'); export_step(solid, f)
    return dict(file=f, pn='SM-1', title='T', units='in', model_units='in', process='laser, press_brake', process_confirmed=True, auto_align=False,
                sheet_metal=dict(dict(material='steel', cut='laser'), **sm))


def test_a_bracket_without_reliefs_is_drawn_like_any_other(tmp_path):
    """rule 86: the drawing never judges the model's shape. A supplied flat with reliefs the model has not got is not the model's, so the
    model's own blank is drawn."""
    sp = _spec(tmp_path, G.bracket(reliefs=False)); SM.part_setup(sp)
    assert sp['sheet_metal']['_unfold']['source'] == 'model' and len(sp['sheet_metal']['bends']) == 3
    flat, _, bends = G.flat(); own = sp['sheet_metal']['flat']
    sp = _spec(tmp_path, G.bracket(reliefs=False), flat=flat, bends=bends); SM.part_setup(sp); uf = sp['sheet_metal']['_unfold']
    assert uf['source'] == 'model' and uf['differences'] == [] and 'the cut outline or a hole size is not the same' in uf['not_used']
    assert sp['sheet_metal']['flat'].volume == pytest.approx(own.volume)


def test_blank_comes_from_the_model_or_the_supplied_flat(tmp_path):
    sp = _spec(tmp_path, G.bracket()); g = SM.part_setup(sp); sm = sp['sheet_metal']
    assert g['name'] == '16 GA' and sm['_unfold']['source'] == 'model' and len(sm['bends']) == 3 and sm['radius'] == pytest.approx(G.R, abs=1e-3)
    sm['k'] = .5; SM.part_setup(sp)                                             # run again with another K: unfolded again
    assert sm['flat'].bounding_box().size.X > G.XT + .1 and sm['_unfold']['source'] == 'model'
    flat, _, bends = G.flat()
    sp = _spec(tmp_path, G.bracket(), flat=flat, bends=bends); SM.part_setup(sp)
    assert sp['sheet_metal']['_unfold'] == dict(source='supplied', checked_against_model=True, reason=None, warnings=[], differences=[])
    sp = _spec(tmp_path, G.bracket(), flat=flat, bends=bends[:2], k=.5); SM.part_setup(sp)
    uf = sp['sheet_metal']['_unfold']; d = ' | '.join(uf['not_used'])               # not the model's blank: the model's own is drawn
    assert 'the model unfolds to' in d and 'bends 2X 90° UP, the model has 3X 90° UP' in d
    assert uf['source'] == 'model' and uf['differences'] == [] and len(sp['sheet_metal']['bends']) == 3
    sp = _spec(tmp_path, G.bracket(), flat=Pos(0, 0, 0) * flat, bends=bends, radius=5.0); SM.part_setup(sp)      # nor is a wrong radius
    assert sp['sheet_metal']['_unfold']['source'] == 'model' and 'bend radii' in sp['sheet_metal']['_unfold']['not_used'][0]
    with pytest.raises(SM.GaugeError, match='without its flat pattern'):
        SM.part_setup(_spec(tmp_path, G.bracket(), bends=bends))


def test_a_model_that_cannot_be_unfolded_falls_back_to_the_supplied_flat(tmp_path, capsys):
    import part
    bad = G.bracket() + Pos(50, 40, G.T) * Cylinder(4, 12, align=UPZ)           # a stud fused to the sheet
    with pytest.raises(SM.GaugeError, match='could not be unfolded.*supply its flat pattern'):
        SM.part_setup(_spec(tmp_path, bad))
    flat, _, bends = G.flat()
    part.make_part(_spec(tmp_path, bad, flat=flat, bends=bends), str(tmp_path / 'f.pdf'))
    uf = json.load(open(tmp_path / 'f.checks.json'))['sheet_metal']['unfold']
    assert uf['source'] == 'supplied' and not uf['checked_against_model'] and 'added feature' in uf['reason']
    assert 'supplied flat pattern was used and not checked' in capsys.readouterr().out


def test_drawing_with_no_flat_supplied(tmp_path):
    """bend table, slanted bend placed by both ends, and no false chamfer callout on the slanted flange's cut edges."""
    import fitz
    import part
    part.make_part(_spec(tmp_path, tray(), nonstandard=dict(tol_in=.005)), str(tmp_path / 't.pdf'))
    ck = json.load(open(tmp_path / 't.checks.json')); sm = ck['sheet_metal']
    assert ck['sheets'] == 2 and ck['layout_overlaps'] == [] and sm['bends'] == ['B1', 'B2', 'B3'] and sm['unfold']['source'] == 'model'
    p1, p2 = (p.get_text() for p in fitz.open(str(tmp_path / 't.pdf')))
    assert 'X 45°' not in p1 and 'BEND TABLE' in p2 and '3X ⌀.24 THRU' in p2 and '60°' in p2
    assert ck['chamfers'] == []


def test_a_hem_has_no_bend_deduction(tmp_path):
    import dwg
    dwg.set_units('mm'); sh = dwg.Sheet(); g = dict(SM.gauge('steel', 16))
    SM.bend_table(sh, 20, 100, [dict(id='B1', angle=180), dict(id='B2', angle=90)], g, 1.8)
    txt = [str(it[3]) for it in sh.items if it[0] == 'tx']
    assert '-' in txt and not any(len(t) > 12 and t.replace('.', '').isdigit() for t in txt)


# ---------------------------------------------------------------- the flat pattern sheet's six points from SR Drawing (2026-12-24)
def _texts(tmp_path, solid, pages=(1,), **spec):
    import fitz
    import part
    sm = spec.pop('sheet_metal', {})
    sp = dict(_spec(tmp_path, solid, **dict(dict(nonstandard=dict(tol_in=.005)), **sm)), **spec)
    part.make_part(sp, str(tmp_path / 't.pdf'))
    d = fitz.open(str(tmp_path / 't.pdf')); ck = json.load(open(tmp_path / 't.checks.json'))
    assert ck['layout_overlaps'] == []
    return [' '.join(d[p].get_text().split()) for p in pages], ck['sheet_metal']


def _other_face(r, q=0):
    """the unfolded blank as a CAD program shows it from the other face, turned q quarter turns: UP and DOWN swap."""
    f = r.flat.rotate(Axis.Y, 180).rotate(Axis.Z, 90 * q)

    def m(p):
        x, y = -p[0], p[1]
        for _ in range(q):
            x, y = -y, x
        return x, y
    lo = f.bounding_box().min
    return (Pos(-lo.X, -lo.Y, -lo.Z) * f,
            [dict(b, p0=(m(b['p0'])[0] - lo.X, m(b['p0'])[1] - lo.Y), p1=(m(b['p1'])[0] - lo.X, m(b['p1'])[1] - lo.Y),
                  dir='DOWN' if b['dir'] == 'UP' else 'UP') for b in r.bends])


def test_flat_pattern_sheet_of_a_slanted_flange(tmp_path):
    """rules 50a, 81, 83: 0,0 off the metal gets no words: none at the corner, none under the title, no sheet note (the owner,
    2027-01-01: "Remove the text notes"); bend ordinates are values alone (51), a slanted
    line by both of its ends; its angle is a reference; sizes print as modeled."""
    (t,), ck = _texts(tmp_path, tray(), units='mm', model_units='mm')
    for want in ('20.0', '27.0', '113.0',
                 '143.0', '110.0', '80.0', 'B3 LINE RUNS (45°) FROM HORIZONTAL', '3X ⌀6 THRU', 'R2',
                 'FORMED DIMENSIONS ON SHEET 1 GOVERN'):
        assert want in t, want
    assert not any(w in t for w in ('B3 LEFT', 'B3 RIGHT', '20.0 B1', '(OFF PART)', 'SAME SIDE', 'BLANK 1', 'OFF THE PART', 'ZERO ON METAL'))
    assert ck['origin_on_part'] is False and ck['side'] == 'same' and ck['formed_sheets'] == [1]


def test_a_corner_on_the_metal_needs_no_note(tmp_path):
    (t,), ck = _texts(tmp_path, strip([60, 90, 30]))
    assert ck['origin_on_part'] is True and 'OFF PART' not in t and 'ZERO ON METAL' not in t and 'FROM HORIZONTAL' not in t


def test_the_note_names_every_sheet_with_formed_sizes(tmp_path):
    (t,), ck = _texts(tmp_path, tray(), pages=(2,), extra_sheets=[dict(
        views=['front', 'top', 'right'], dims=[('lin', 'front', (0, 0, 0), (50, 0, 0), 'h', 'below', dict(name='LEG'))])])
    assert 'FORMED DIMENSIONS ON SHEETS 1 AND 2 GOVERN' in t and ck['formed_sheets'] == [1, 2]
    assert SM.sheets_text([1, 2, 4]) == 'SHEETS 1, 2 AND 4' and SM.sheets_text([3]) == 'SHEET 3'


def test_a_flat_pattern_of_the_other_face_says_so(tmp_path):
    flat, bends = _other_face(U.unfold(tray(), SM.gauge('steel', 16)['k']))
    (t,), ck = _texts(tmp_path, tray(), sheet_metal=dict(flat=flat, bends=bends))
    assert 'OPPOSITE SIDE' not in t and ck['side'] == 'opposite' and ck['unfold']['differences'] == []
    wrong = [dict(b, dir='DOWN' if b['dir'] == 'UP' else 'UP') for b in bends]  # UP and DOWN left as on the top view: the wrong hand
    sp = _spec(tmp_path, tray(), flat=flat, bends=wrong, nonstandard=dict(tol_in=.005)); SM.part_setup(sp)
    assert any('seen from the side the flat pattern shows' in d for d in sp['sheet_metal']['_unfold']['not_used'])


@pytest.mark.parametrize('solid, other', [(tray, 'opposite'), (lambda: strip([30, 90, 60, 90, 30]), 'opposite'),
                                          (lambda: strip([30, 90, 60, -90, 30]), 'same')])
def test_flat_side_is_told_at_every_quarter_turn(solid, other):
    """a Z strip is the same blank from both faces, so either title is true."""
    r = U.unfold(solid(), K); top = lambda s: max(s.faces(), key=lambda f: f.center().Z)
    assert SM.flat_side(top(r.flat), r.bends, top(r.flat), r.bends) == 'same'
    for q in range(4):
        f, b = _other_face(r, q)
        assert SM.flat_side(top(f), b, top(r.flat), r.bends) == other


def test_flat_side_is_named_when_it_cannot_be_checked(tmp_path):
    solid = Box(60, 40, 1.5) + Pos(0, 0, 10) * Box(1.5, 40, 20)                  # sharp corners: it does not unfold
    flat = Box(60, 40, 1.5)
    sp = _spec(tmp_path, solid, flat=flat, bends=[], nonstandard=dict(tol_in=.005)); SM.part_setup(sp)
    assert any("flat_side" in w for w in sp['sheet_metal']['_unfold']['warnings']) and sp['sheet_metal']['_flat_side'] is None
    sp['sheet_metal']['flat_side'] = 'opposite'; SM.part_setup(sp)
    assert sp['sheet_metal']['_flat_side'] == 'opposite' and not any("flat_side" in w for w in sp['sheet_metal']['_unfold']['warnings'])
    sp['sheet_metal']['flat_side'] = 'back'
    with pytest.raises(ValueError, match='flat_side'):
        SM.part_setup(sp)


def _sharp_l():
    """an L with a sharp corner, which does not unfold, and the flat somebody supplies for it."""
    solid = Pos(30, 20, .75) * Box(60, 40, 1.5) + Pos(.75, 20, 15) * Box(1.5, 40, 30)
    return solid, Pos(44, 20, .75) * Box(88, 40, 1.5) - Pos(60, 20, 0) * Cylinder(2.65, 10)


def test_an_unknown_side_is_never_printed_as_known(tmp_path):
    """rules 80, 83: nobody can tell which side the supplied flat shows, so the title names none and the tables give no
    bend direction; flat_side brings both back."""
    solid, flat = _sharp_l()
    kw = dict(flat=flat, bends=[dict(id='B1', p0=(28, 0), p1=(28, 40), dir='UP', angle=90)])
    (t,), ck = _texts(tmp_path, solid, sheet_metal=dict(kw))
    for no in ('TOP VIEW', 'TOWARD VIEWER', 'UP', 'DOWN', 'NEAR', 'FAR'):
        assert f' {no} ' not in f" {t.replace(',', ' ').replace('.', ' ')} ", no
    for want in ('DIRECTIONS NOT CONFIRMED. BEND AS SHOWN ON SHEET 1.', 
                 'THE SIDE OF THE PART SHOWN HERE IS NOT CONFIRMED; THE FORMED VIEWS ON SHEET 1 GOVERN.'):
        assert want in t, want
    assert ck['side'] == 'unknown' and any('flat_side' in w for w in ck['unfold']['warnings'])
    (t,), ck = _texts(tmp_path, solid, sheet_metal=dict(kw, flat_side='opposite'))
    assert 'OPPOSITE SIDE' not in t and 'B1 UP 90°' in t and 'NOT CONFIRMED' not in t
    assert ck['side'] == 'opposite' and ck['unfold']['warnings'] == []


def test_a_bend_with_no_direction_prints_none(tmp_path):
    """it used to print UP."""
    assert SM.direction_lines([dict(id='B1', dir='UP'), dict(id='B2')]) == [
        'UP = TOWARD VIEWER.', '- = NOT CONFIRMED. BEND AS SHOWN ON SHEET 1.']
    assert SM.direction_lines([]) == SM.direction_lines([dict(id='B1', dir='DOWN')]) == ['UP = TOWARD VIEWER.']
    solid, flat = _sharp_l()
    sp = _spec(tmp_path, solid, flat=flat, bends=[dict(id='B1', p0=(28, 0), p1=(28, 40), angle=90)], flat_side='same', nonstandard=dict(tol_in=.005))
    SM.part_setup(sp)
    assert any('no direction was given for B1' in w for w in sp['sheet_metal']['_unfold']['warnings'])


def test_directions_right_from_either_side_are_no_difference_while_the_side_is_unknown(tmp_path):
    """the flat is much wider than the model, so its side can't be told."""
    s = strip([30, 90, 60]); r = U.unfold(s, K); b = r.flat.bounding_box().size
    flat = Pos(b.X / 2, 40, .75) * Box(b.X, 80, 1.5)
    for d in ('UP', 'DOWN'):
        sp = _spec(tmp_path, s, flat=flat, bends=[dict(r.bends[0], dir=d)], nonstandard=dict(tol_in=.005)); SM.part_setup(sp)
        sm = sp['sheet_metal']
        assert sm['_flat_side'] is None and not any('bends' in x for x in sm['_unfold']['differences'])
