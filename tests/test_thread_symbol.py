"""The thread symbol (DRAWING-RULES 16b), child views (14), mesh and small bodies (16c) and the small scales (44a)."""
import math
import os
import sys

import numpy as np
import pytest
from build123d import (Align, Axis, Box, Compound, Cone, Cylinder, Face, GeomType, Helix, Line, Location, Plane, Polygon, Pos, RegularPolygon, Rot, Spline,
                       Wire, chamfer, export_step, extrude, revolve, sweep)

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


def _turned(r0, r1, z0, z1, spline_at):
    """a ring r0..r1, z0..z1 whose wall at the radius spline_at is a spline face, as in a maker's model: no cylinder there."""
    o = r1 if spline_at == r0 else r0; a = spline_at
    e = [Spline((a, 0, z0), (a, 0, (z0 + z1) / 2), (a, 0, z1)), Line((a, 0, z1), (o, 0, z1)), Line((o, 0, z1), (o, 0, z0)), Line((o, 0, z0), (a, 0, z0))]
    return revolve(Face(Wire(e)), axis=Axis.Z)


@pytest.fixture(scope='module')
def bush():
    """a bought terminal's thread, sizes only (M4: ⌀4.00 / 3.24, pitch 0.7, 2.5 long, a wall of 0.2 round it), every face of it a spline."""
    b = _turned(1.621, 2.2, 0, 2.5, 1.621) + Pos(0, 0, -1) * (Box(7, 7, 1, align=UP) - Cylinder(2.1, 1, align=UP))
    return max((b - _groove(2.0, 0.7, 2.5 + 1.4, -0.7, False)).solids(), key=lambda q: q.volume)


@pytest.fixture(scope='module')
def shell():
    """a connector's coupling thread, sizes only (⌀34.72 / 32.60, pitch 1.75, 9.4 long) on a thin shell under a flange, its crest a spline face."""
    b = _turned(15, 17.36, 0, 9.4, 17.36) + Pos(0, 0, 9.4) * (Cylinder(20, 6, align=UP) - Cylinder(15, 6, align=UP))
    return max((b - _groove(16.30, 1.75, 9.4 - 1, -1.75, True)).solids(), key=lambda q: q.volume)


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


def _plain_faces(p):
    return all(f.geom_type in (GeomType.PLANE, GeomType.CYLINDER, GeomType.CONE) for f in p.faces())


def test_a_makers_thread_of_spline_faces_becomes_plain(bush, shell):
    """threads in bought parts' models (reported by the custom-pdm project, 2026-12-26): no cylinder under the teeth, so the axis
    came from a fitted helix, a hair off the model's own flat ends, and the kernel lost the body."""
    for s, internal, major, minor, z0, z1 in ((bush, True, 4.0, 3.242, 0, 2.5), (shell, False, 34.72, 32.6, 0, 9.4)):
        before = [(f.geom_type, round(f.area, 6)) for f in s.faces()]
        t = TH.find(s)[0]
        assert abs(abs(t.a[2]) - 1) < 1e-12 and np.linalg.norm(t.o[:2]) < 1e-9          # the axis of the model's own end circles, not a fit
        p, th, left = TH.plain(s, 'BUY-1')
        assert left == [] and len(th) == 1 and _plain_faces(p)
        t = th[0]; r = t.row()
        assert r['internal'] is internal and abs(r['major'] - major) < 0.01 and abs(r['minor'] - minor) < 0.01
        assert sorted(np.round([abs(t.z0), abs(t.z1)], 3)) == [z0, z1]
        assert [(f.geom_type, round(f.area, 6)) for f in s.faces()] == before           # the maker's model itself is never changed
    moved = Pos(12, -5, 3) * Rot(30, 40, 50) * bush
    p, th, left = TH.plain(Compound(children=[Box(60, 40, 1.6), moved, Pos(-12, 5, 0) * Rot(0, 0, 90) * bush]), 'PCB')
    assert left == [] and len(th) == 2 and all(_plain_faces(q) for q in p.solids())


def test_the_second_way_gives_the_same_plain_solid(stud, nut, bush, shell):
    """fill first, then drill or turn: the way for the model whose teeth the first way can't cut out. Same body either way."""
    for s in (stud, nut, bush, shell):
        t = TH.find(s)[0]
        a, ta = TH._smooth(s, t, ways=('cut_first',)); b, tb = TH._smooth(s, t, ways=('fill_first',))
        assert b.is_valid and abs(a.volume - b.volume) < 1e-6 * a.volume and _plain_faces(b) and (ta.z0, ta.z1) == (tb.z0, tb.z1)
        assert not any(TH._near_helix(e, t) for e in b.edges())
    with pytest.raises(KeyError):
        TH._smooth(stud, TH.find(stud)[0], ways=('no such way',))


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


@pytest.mark.parametrize('n', [6, 12, 20, 60])
def test_a_many_sided_solid_draws_every_edge(n):
    """a shape drawn with straight sides is that shape, however many it has (the owner, 2027-01-02: "it's whatever shape was drawn by
    the user"; DRAWING-RULES 16); a real cylinder still has no line on its side."""
    sides = lambda s, mode=None: {round(float(q[0][0]), 2) for q in dwg.View(s, 'front', 1.0, mode=mode).vis
                                  if np.ptp(np.asarray(q)[:, 0]) < 1e-6 and np.ptp(np.asarray(q)[:, 1]) > 5}
    post = extrude(RegularPolygon(20, n), 6).solids()[0]
    seen = {round(v.X, 2) for v in post.vertices() if v.Y < 1e-6}
    assert sides(post) == seen and len(seen) >= n // 2
    assert dwg.mesh_made(post) is None and dwg.mesh_warnings('X', [('item 1', [post])]) == []
    two = Compound([post, Pos(60, 0, 0) * _tri_ball()])      # a mesh beside it changes nothing for the post
    assert {x for x in sides(two) if x < 21} == seen
    assert sides(Cylinder(20, 6)) == {-20.0, 20.0}


def _upright(s, view, mode=None, hidden=False):
    """where the upright lines of a view stand, left to right."""
    v = dwg.View(s, view, 1.0, mode=mode)
    return {round(float(q[0][0]), 1) + 0. for q in (v.hid if hidden else v.vis) if np.ptp(np.asarray(q)[:, 0]) < 1e-6 and np.ptp(np.asarray(q)[:, 1]) > 5}


@pytest.mark.parametrize('n', [6, 12, 20])
@pytest.mark.parametrize('view', ['front', 'right', 'left', 'back'])
def test_every_side_view_has_every_edge_with_a_round_post_behind(n, view):
    """the line down the back of a round post (never drawn) lines up with an edge of the post in front of it, in the right view: that
    edge still shows (2027-01-02)."""
    post = extrude(RegularPolygon(20, n), 40).solids()[0]; rod = Pos(-60, 0, 0) * Cylinder(20, 40, align=(Align.CENTER, Align.CENTER, Align.MIN))
    two = Compound([post, rod.solids()[0]])
    x = {'front': lambda p: p.X, 'back': lambda p: -p.X, 'right': lambda p: p.Y, 'left': lambda p: -p.Y}[view]
    seen = {'front': lambda p: p.Y < 1e-6, 'back': lambda p: p.Y > -1e-6, 'right': lambda p: p.X > -1e-6, 'left': lambda p: p.X < 1e-6}[view]
    want = {round(x(p), 1) + 0. for p in post.vertices() if seen(p)}
    assert _upright(post, view) == want
    got = _upright(two, view)
    if view == 'left':
        assert got == {-20., 20.}                                          # the round post is in front: plain
        assert want - got <= _upright(two, view, 'hlv', True)              # its edges behind it are hidden lines
    else:
        assert got == want | {'front': {-80., -40.}, 'back': {40., 80.}, 'right': {-20., 20.}}[view]      # and the round post's own two sides
    assert 0. not in _upright(Compound([rod.solids()[0]]), 'right')        # a round post alone keeps its plain side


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


def test_an_assembly_drawing_shows_no_thread_lines_unless_turned_on(tmp_path, stud, monkeypatch):
    """as SolidWorks does it: cosmetic threads are off in every view of an assembly drawing until a person turns them on,
    for every view or for the views named (DRAWING-RULES 16e); a part drawing is unchanged."""
    base = Box(80, 80, 10).solids()[0]; pin = stud.moved(Location((0, 0, 5)))
    for n, s in (('BASE', base), ('PIN', pin)):
        s.label = n
    f = str(tmp_path / 'a.step'); export_step(Compound(label='TOP', children=[base, pin]), f)
    drawn = []; real = TH.symbol
    monkeypatch.setattr(TH, 'symbol', lambda v, scale=None: (drawn.append((str(v.view), len(real(v, scale)[0]))), real(v, scale))[1])

    def run(**kw):
        drawn.clear()
        items = [dict(item=1, qty=1, pn='B-1', desc='BASE', mat='6061', shapes=[base], primary=True), dict(item=2, qty=1, pn='P-1', desc='PIN', mat='303', shapes=[pin])]
        ck = asm.make_assembly(dict(title='TOP', pn='T-1', file=f, items=items, units='mm', exploded={'base': [1], 'move': [(2, (0, 0, 40))]}, **kw), str(tmp_path / 't.pdf'))
        assert [t['major'] for t in ck['threads']] == [10.0]      # found and swapped either way: only the lines are left off
        return {n for n, k in drawn if k}
    assert run() == set() and drawn
    assert {'front', 'right'} <= run(cosmetic_threads=True)
    assert run(cosmetic_threads=['front']) == {'front'}
    assert run(cosmetic_threads='right') == {'right'}
    TH.forget(); v = dwg.View(TH.plain(stud)[0], 'front', 2.0)
    assert TH.symbol(v)[0]      # a part drawing after an assembly: thread lines as before
