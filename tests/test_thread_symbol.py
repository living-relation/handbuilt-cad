"""The thread symbol (DRAWING-RULES 16b), child views (14), mesh and small bodies (16c) and the small scales (44a)."""
import math
import os
import sys

import numpy as np
import pytest
from build123d import (Align, Axis, Box, Compound, Cone, Cylinder, Helix, Location, Plane, Polygon, Pos, RegularPolygon, Rot, chamfer, export_step,
                       extrude, sweep)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import asm  # noqa: E402
import dwg  # noqa: E402
import part  # noqa: E402
import threads as TH  # noqa: E402

UP = (Align.CENTER, Align.CENTER, Align.MIN)


def _groove(r, p, turns_z, z0, out):
    """a V thread's cutter: from the root radius r outward (a stud) or inward (a hole)."""
    h = 0.61 * p; hx = Helix(p, turns_z, r).moved(Location((0, 0, z0))); s = 1 if out else -1
    prof = Plane(origin=hx @ 0, x_dir=(1, 0, 0), z_dir=hx % 0) * Polygon((0, -p * .07), (s * h * 1.6, -p * .55), (s * h * 1.6, p * .55), (0, p * .07), align=None)
    return sweep(prof, path=hx, is_frenet=True)


@pytest.fixture(scope='module')
def stud():
    """⌀10 x 20 with a modeled M10x1.5 thread 9 mm long and a chamfered tip at Z = 0."""
    b = Cylinder(5, 20, align=UP); b = chamfer(b.edges().sort_by(Axis.Z)[0], 1)
    return (b - _groove(5 - .915, 1.5, 9 + 1.5, -1.5, True)).solids()[0]


@pytest.fixture(scope='module')
def nut():
    """a block with a chamfered blind bore 24 deep from the top and a modeled thread 18 deep."""
    b = Box(24, 24, 30, align=UP) - Pos(0, 0, 6) * Cylinder(4.085, 24, align=UP) - Pos(0, 0, 28.6) * Cone(4.085, 5.485, 1.4, align=UP)
    s = (b - _groove(5, 1.5, 18 + 1.5, 12, False)).solids()[0]
    assert b.volume - s.volume > 100      # the kernel really cut the thread
    return s


@pytest.fixture(autouse=True)
def _fresh():
    TH.forget(); part._STEP_CACHE.clear(); dwg.REAL_FACETS[0] = False
    yield
    TH.forget(); dwg.REAL_FACETS[0] = False


def _styles(v):
    out = {}
    for p, sty in v.lines():
        out.setdefault(sty, []).append(np.asarray(p))
    return out


def test_a_modeled_thread_becomes_a_plain_cylinder(stud, nut):
    p, th, left = TH.plain(stud, 'S-1')
    assert left == [] and len(p.faces()) in (4, 5)         # tip, chamfer, thread, shank, end: not one tooth
    t = th[0]
    assert not t.internal and (round(2 * t.rmax, 2), round(2 * t.rmin, 2), round(t.pitch, 1)) == (10.0, 8.17, 1.5)
    assert t.z1 - t.z0 == pytest.approx(9.5, abs=1.0)
    assert p.volume == pytest.approx(math.pi * 25 * 20 - (math.pi * 25 - math.pi * (25 + 20 + 16) / 3), rel=1e-3)       # the chamfer is kept
    q, th, left = TH.plain(nut, 'N-1')
    assert left == [] and th[0].internal and q.volume == pytest.approx(15993.8, rel=1e-4)       # teeth gone, chamfer kept


def test_the_symbol_side_and_end(stud):
    p, _, _ = TH.plain(stud, 'S-1')
    side = dwg.View(p, 'front', 3.0); s = _styles(side)
    roots = [q for q in s['thin'] if abs(q[0][0] - q[-1][0]) < 1e-6]
    assert sorted(round(q[0][0], 3) for q in roots) == [-4.085, 4.085]
    end = [q for q in s['vis'] if np.ptp(q[:, 1]) < 1e-6 and q[0][1] == pytest.approx(TH.of(p)[0].z1, abs=.02)]
    assert any(np.ptp(q[:, 0]) == pytest.approx(10, abs=.05) for q in end)                                            # a thick line where the thread stops
    tip = _styles(dwg.View(p, 'bottom', 3.0)); arc = tip['thin'][0]
    assert len(tip['thin']) == 1 and np.linalg.norm(arc, axis=1) == pytest.approx(4.085, abs=.01)
    turn = np.unwrap(np.arctan2(arc[:, 1], arc[:, 0]))
    assert math.degrees(abs(turn[-1] - turn[0])) == pytest.approx(270, abs=2)
    assert not any((q > .1).all() for q in arc[3:-3])                                                                  # open in the upper right
    assert all(np.linalg.norm(q, axis=1).max() > 4.9 for q in tip['vis'])                                             # no chamfer circle beside it
    assert 'thin' not in _styles(dwg.View(p, 'top', 3.0))                                                             # the plain end shows no thread
    assert 'thin' not in _styles(dwg.View(p, 'iso', 3.0))


def test_a_thread_in_a_section_and_from_outside(nut):
    q, _, _ = TH.plain(nut, 'N-1')
    assert 'thin' not in _styles(dwg.View(q, 'front', 3.0))                                  # inside the block: hidden, not drawn
    hid = _styles(dwg.View(q, 'front', 3.0, mode='hlv'))
    assert sum(abs(p[0][0]) == pytest.approx(5, abs=.01) and np.ptp(p[:, 0]) < 1e-6 for p in hid['hid']) >= 2       # dashed when hidden lines show
    sec = _styles(dwg.section_view(q, 'front', (0, 0, 0), 3.0, 'section'))
    assert sorted(round(float(p[0][0]), 1) for p in sec['thin']) == [-5.0, 5.0]
    assert any(np.ptp(p[:, 1]) < 1e-6 and np.ptp(p[:, 0]) == pytest.approx(10, abs=.05) for p in sec['vis'])
    assert len(_styles(dwg.View(q, 'top', 3.0))['thin']) == 1
    assert 'thin' not in _styles(dwg.View(q, 'bottom', 3.0))                                 # a blind hole from behind


def test_moved_and_turned_copies_keep_their_thread(stud):
    p, _, _ = TH.plain(stud, 'S-1')
    two = Compound([p.moved(Location((40, 0, 0))), p.rotate(Axis.Y, 90)])
    got = TH.of(two)
    assert len(got) == 2 and got[0].o[0] == pytest.approx(40, abs=1e-3) and abs(got[1].a[0]) == pytest.approx(1, abs=1e-6)


def test_lines_are_never_closer_than_two_thick_lines(stud):
    p, _, _ = TH.plain(stud, 'S-1')
    v = dwg.View(p, 'front', .5)
    x = max(abs(q[0][0]) for q in _styles(v)['thin'])
    assert (5 - x) * .5 == pytest.approx(TH.MIN_GAP, abs=.01)
    assert 'thin' not in _styles(dwg.View(p, 'front', .2))                                   # no room for two lines: a plain cylinder


def test_what_is_no_thread():
    ring = Cylinder(5, 20) - (Cylinder(6, 2) - Cylinder(4, 2))
    assert TH.find(ring.solids()[0]) == []                                                   # a groove
    coil = sweep(Plane(origin=(6, 0, 0), x_dir=(1, 0, 0), z_dir=(0, 1, 0)) * Polygon((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5)), path=Helix(3, 9, 6), is_frenet=True)
    assert TH.find(coil.solids()[0]) == []                                                   # a spring


@pytest.mark.parametrize('name, mm', [('M4x0.7', 4), ('M10X1.5-6H', 10), ('1/4-20 UNC', 6.35), ('1 1/2-6', 38.1), ('#10-32', 4.826), ('10-32 UNF-2B', 4.826),
                                      ('.250-28', 6.35), ('PIPE', None)])
def test_major_diameter_from_the_name(name, mm):
    assert TH.major_mm(name) == (None if mm is None else pytest.approx(mm, abs=1e-6))


def _plate(tmp_path):
    b = Box(60, 40, 12, align=UP) - Pos(-15, 0, 0) * Cylinder(4.25, 12, align=UP) - Pos(15, 0, 4) * Cylinder(3, 8, align=UP)
    f = str(tmp_path / 'p.step'); export_step(b.solids()[0], f)
    return dict(file=f, pn='P-1', title='PLATE', material='6061', process='milled', process_confirmed=True, units='mm')


def test_a_given_thread_on_a_plain_bore(tmp_path):
    part.make_part(spec := dict(_plate(tmp_path), threads={8.5: 'M10x1.5'}), str(tmp_path / 'p.pdf'))
    ck = spec['_checks']
    assert [(t['major'], t['modeled']) for t in ck['threads']] == [(10.0, False)] and ck['thread_warnings'] == []
    s = part._load_solid(spec1 := dict(spec)); part.thread_bores(s, spec1)
    assert len(_styles(dwg.View(s, 'top', 1.0))['thin']) == 1                                # the other bore was given none


# ---------------------------------------------------------------- child views follow the front view
def test_projected_views_take_the_front_views_mode(tmp_path):
    spec = dict(_plate(tmp_path), view_modes={'top': 'hlv', 'iso': 'shaded'})
    part.make_part(spec, str(tmp_path / 'p.pdf'))
    ck = spec['_checks']
    assert ck['view_modes'] == {'front': 'hlr', 'top': 'hlr', 'right': 'hlr', 'iso': 'shaded'}
    assert ck['view_follow_warnings'] == [dict(sheet=1, view='top', asked='hlv', drawn='hlr')]
    spec = dict(_plate(tmp_path), view_modes={'front': 'hlv', 'top': 'hlv'}, section=dict(slot='right', origin=(15, 0, 0), label='A-A'))
    part.make_part(spec, str(tmp_path / 'p.pdf'))
    ck = spec['_checks']
    assert ck['view_modes']['right'] == ck['view_modes']['top'] == 'hlv' and ck['view_follow_warnings'] == []


# ---------------------------------------------------------------- mesh and small bodies
def _tri_ball():
    """a ball of flat triangles, as an STL import leaves it."""
    from build123d import Face, Polyline, Shell, Solid, Wire
    n, m, r = 10, 6, 10
    P = lambda i, j: (r * math.sin(math.pi * j / m) * math.cos(2 * math.pi * i / n), r * math.sin(math.pi * j / m) * math.sin(2 * math.pi * i / n), r * math.cos(math.pi * j / m))
    tri = []
    for i in range(n):
        for j in range(m):
            a, b, c, d = P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1)
            tri += ([(a, c, d)] if j == 0 else [(a, b, d)] if j == m - 1 else [(a, b, c), (a, c, d)])
    return Solid(Shell([Face(Wire(Polyline(*t, close=True).edges())) for t in tri]))


def test_a_mesh_draws_its_outline_only():
    ball = _tri_ball()
    assert dwg.mesh_made(ball) == 'mesh'
    v = dwg.View(ball, 'iso', 1.0)
    near = [q for q in v.vis if np.linalg.norm(np.asarray(q).mean(0)) < 8]
    assert v.vis and near == [] and v.tan == []
    assert [w['kind'] for w in dwg.mesh_warnings('X', [('item 1', [ball])])] == ['mesh']


def test_a_curve_cut_into_flats_draws_clean():
    disc = extrude(RegularPolygon(20, 20), 6).solids()[0]
    assert dwg.mesh_made(disc) == 'facets'
    v = dwg.View(disc, 'front', 1.0)
    assert not [q for q in v.vis if np.ptp(np.asarray(q)[:, 0]) < 1e-6 and abs(q[0][0]) < 19]
    dwg.REAL_FACETS[0] = True
    assert dwg.mesh_made(disc) is None and [q for q in dwg.View(disc, 'front', 1.0).vis if np.ptp(np.asarray(q)[:, 0]) < 1e-6 and abs(q[0][0]) < 19]


@pytest.mark.parametrize('n', [6, 8, 10])
def test_a_real_polygon_keeps_its_edges(n):
    assert dwg.mesh_made(extrude(RegularPolygon(20, n), 6).solids()[0]) is None


def test_a_very_small_part_is_an_outline():
    nub = (Box(4, 4, 2) + Pos(0, 0, 1.5) * Box(2, 2, 1)).solids()[0].moved(Location((0, 0, 6)))
    big = Compound([Box(400, 200, 10).solids()[0], nub]); small = Compound([Box(100, 60, 10).solids()[0], nub])
    inner = lambda c: [q for q in dwg.View(c, 'top', 1.0).vis if np.abs(np.asarray(q)).max() < 1.5]
    assert list(dwg.outline_solids(big).values()) == ['small'] and dwg.outline_solids(small) == {}
    assert inner(small) and not inner(big)
    assert dwg.outline_solids(nub) == {}                                                   # a part on its own sheet is never small


def test_big_assemblies_get_a_standard_scale(tmp_path):
    items = [dict(item=1, qty=1, pn='BM-1', desc='BEAM', mat='A36', shapes=[Box(12000, 200, 200)], primary=True),
             dict(item=2, qty=1, pn='LG-1', desc='LEG', mat='A36', shapes=[Pos(0, 0, -1600) * Box(200, 200, 3000)])]
    ck = asm.make_assembly(dict(title='GANTRY', pn='G-1', items=items, units='mm', exploded={'base': [1], 'move': [(2, (0, 0, -1500))]}), str(tmp_path / 'g.pdf'))
    assert ck['ok'] and ck['ortho_scale'] == '1:100' and ck['threads'] == []


def test_a_threaded_part_is_still_found_in_the_assembly_step(tmp_path, stud):
    """the parts list check compares with the STEP, so it sees the parts as they are modeled, teeth and all (DRAWING-RULES 102b)."""
    base = Box(80, 80, 10).solids()[0]; block = Pos(0, 0, 20) * Box(20, 20, 20).solids()[0]; pin = stud.moved(Location((0, 0, 31)))
    for n, s in (('BASE', base), ('BLOCK', block), ('PIN', pin)):
        s.label = n
    f = str(tmp_path / 'a.step')
    export_step(Compound(label='TOP', children=[base, Compound(label='SUB', children=[block, pin])]), f)
    items = [dict(item=1, qty=1, pn='B-1', desc='BASE', mat='6061', shapes=[base], primary=True), dict(item=2, qty=1, pn='S-1', desc='SUB', mat='', shapes=[block, pin])]
    ck = asm.make_assembly(dict(title='TOP', pn='T-1', file=f, items=items, units='mm', exploded={'base': [1], 'move': [(2, (0, 0, 40))]}), str(tmp_path / 't.pdf'))
    assert ck['bom_tree'] == 'checked' and ck['bom_row_problems'] == [] and [t['major'] for t in ck['threads']] == [10.0]
