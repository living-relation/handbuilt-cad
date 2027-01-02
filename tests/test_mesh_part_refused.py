"""A scan or a mesh is never the part on a drawing: no drawing is made and the message says to rebuild it as a real model first
(DRAWING-RULES 16d; the owner, 2026-12-26: "There will never be a scanned body that is put on a drawing ... If you ever get
into the situation it should be flagged"). A real model with curves, splines or many small faces is drawn as before."""
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402
import part  # noqa: E402
from build123d import (Align, Box, Cylinder, Face, Polyline, Pos, RegularPolygon, Shell, Solid, Sphere, Spline, Wire,  # noqa: E402
                       Circle, Plane, Rot, export_step, extrude, fillet, loft, make_face)

MIN = (Align.CENTER, Align.CENTER, Align.MIN)


def _tri_solid(P, n, m):
    """a closed body of flat triangles over an n x m grid of points P(i, j), poles at j = 0 and j = m: what a scan saved as STEP is."""
    tri = []
    for i in range(n):
        for j in range(m):
            a, b, c, d = P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1)
            tri += ([(a, c, d)] if j == 0 else [(a, b, d)] if j == m - 1 else [(a, b, c), (a, c, d)])
    return Solid(Shell([Face(Wire(Polyline(*t, close=True).edges())) for t in tri]))


def _scan(n=24, m=14):
    """a lumpy scanned shape: a ball with a bulge, in triangles."""
    def P(i, j):
        u, v = 2 * math.pi * (i % n) / n, math.pi * j / m
        r = 20 * (1 + .15 * math.sin(v) ** 2 * math.cos(2 * u))
        return (r * math.sin(v) * math.cos(u), r * math.sin(v) * math.sin(u), .8 * r * math.cos(v))
    return _tri_solid(P, n, m)


def _spec(tmp_path, shape, **kw):
    f = str(tmp_path / 'p.step')
    export_step(shape, f)
    spec = dict(file=f, pn='T-16D', title='T', material='6061-T6 ALUMINUM', process='mill', process_confirmed=True, model_units='mm',
                drawn='TT', notes=['3D MODEL DEFINES THE REST.'])
    spec.update(kw)
    return spec


def test_a_scan_saved_as_step_gets_no_drawing(tmp_path):
    out = tmp_path / 't.pdf'
    with pytest.raises(dwg.MeshBody) as e:
        part.make_part(_spec(tmp_path, _scan()), str(out))
    msg = str(e.value)
    assert 'NO DRAWING MADE' in msg and 'scan or a mesh' in msg and 'rebuild it as a real model first' in msg and '16d' in msg
    assert not out.exists() and not (tmp_path / 't.checks.json').exists()      # nothing drawn, nothing dimensioned


@pytest.mark.parametrize('ext', ['stl', 'PLY', 'obj', '3mf'])
def test_a_scan_or_mesh_file_gets_no_drawing(tmp_path, ext):
    f = tmp_path / f'scan.{ext}'
    f.write_bytes(b'solid scan\nendsolid scan\n')
    spec = dict(file=str(f), pn='T-16D', title='T', material='PA12', drawn='TT')
    with pytest.raises(dwg.MeshBody, match='scan or mesh file'):
        part.make_part(spec, str(tmp_path / 't.pdf'))
    assert not (tmp_path / 't.pdf').exists()


def test_loose_scan_triangles_with_no_solid_get_no_drawing(tmp_path):
    P = lambda i, j: (i * 2.0, j * 2.0, .3 * math.sin(i) * math.cos(j))
    tris = [Face(Wire(Polyline(*t, close=True).edges())) for i in range(5) for j in range(5)
            for t in ((P(i, j), P(i + 1, j), P(i + 1, j + 1)), (P(i, j), P(i + 1, j + 1), P(i, j + 1)))]
    with pytest.raises(dwg.MeshBody):
        part.make_part(_spec(tmp_path, Shell(tris)), str(tmp_path / 't.pdf'))


def _real_models():
    plate = Box(100, 60, 8, align=MIN)
    holes = plate - [Pos(x, y, 0) * Cylinder(2, 8, align=MIN) for x in range(-40, 41, 10) for y in (-20, 0, 20)]
    filleted = fillet(Box(60, 40, 20).edges(), 3)
    pts = [(30 * math.cos(t) * (1 + .2 * math.cos(3 * t)), 18 * math.sin(t) * (1 + .2 * math.cos(3 * t))) for t in (2 * math.pi * k / 12 for k in range(12))]
    spline = extrude(make_face(Spline(*pts, periodic=True)), 10)
    lofted = loft([Plane.XY * Circle(20), Plane.XY.offset(15) * Rot(0, 0, 20) * make_face(Spline(*pts, periodic=True)), Plane.XY.offset(30) * Circle(8)])
    fins = Box(80, 40, 4, align=MIN) + [Pos(x, 0, 4) * Box(.8, 40, 6, align=MIN) for x in range(-38, 39, 2)]      # many small flat faces
    freeform = Box(100, 60, 8, align=MIN) - extrude(make_face(Polyline(*[(22 * (1 + .18 * math.cos(3 * t)) * math.cos(t), 9 * (1 + .18 * math.cos(3 * t)) * math.sin(t))
                                                                      for t in (2 * math.pi * k / 120 + .013 for k in range(120))], close=True)), 8)
    return dict(sphere=Sphere(20), holes=holes, filleted=filleted, spline=spline, lofted=lofted, fins=fins,
                polygon_outline=freeform, disc_of_20_flats=extrude(RegularPolygon(20, 20), 6), box=Box(40, 40, 40))


@pytest.mark.parametrize('name', sorted(_real_models()))
def test_a_real_model_is_not_taken_for_a_scan(name):
    s = _real_models()[name]
    for q in s.solids():
        assert not dwg.scan_like(q)
    dwg.refuse_mesh('X', s)


def _d20():
    """a twenty-sided die: every face a flat triangle, and every one of them designed."""
    g = (1 + 5 ** .5) / 2
    v = [(-1, g, 0), (1, g, 0), (-1, -g, 0), (1, -g, 0), (0, -1, g), (0, 1, g), (0, -1, -g), (0, 1, -g), (g, 0, -1), (g, 0, 1), (-g, 0, -1), (-g, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
         (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    return Solid(Shell([Face(Wire(Polyline(*[tuple(10 * c for c in v[k]) for k in t], close=True).edges())) for t in f]))


def test_designed_flat_triangles_are_not_a_scan():
    d = _d20()
    assert dwg.mesh_made(d) is None and dwg.outline_solids(d) == {} and dwg.mesh_warnings('X', [('this part', [d])]) == []      # a real solid: all its lines, no note, no hold
    assert len(dwg.View(d, 'iso', 1.0).drawn_lines()) >= 15
    dwg.refuse_mesh('X', d)


def _hook_strip():
    """a strip with 14 arms, each with the same 0.9 x 3.0 slope at its tip, all cut from one flat top face."""
    s = Box(172, 30, 4, align=MIN)
    slope = extrude(Plane.YZ * make_face(Polyline((0, 0), (-3, 0), (0, -.9), close=True)), 3, both=True)
    for i in range(14):
        x = (i - 6.5) * 12
        s = s + Pos(x, 18, 0) * Box(6, 10, 4, align=MIN) - Pos(x, 23, 4) * slope
    return s.solids()[0]


def test_many_equal_slopes_are_no_mesh():
    """14 equal slopes off one face (ST185-FB-101, 2026-12-27) keep their lines and give no mesh warning (DRAWING-RULES 16c)."""
    assert dwg.mesh_made(_hook_strip()) is None


def test_a_pyramid_of_many_sides_is_not_a_scan():
    """a cone drawn with straight sides: flat triangles, but every side was drawn and all of them meet at the tip."""
    n = 16
    ring = [(20 * math.cos(2 * math.pi * k / n), 20 * math.sin(2 * math.pi * k / n), 0) for k in range(n)]
    tri = [Face(Wire(Polyline(ring[k], ring[(k + 1) % n], (0, 0, 60), close=True).edges())) for k in range(n)]
    s = Solid(Shell([Face(Wire(Polyline(*ring, close=True).edges()))] + tri))
    assert not dwg.scan_like(s)
    dwg.refuse_mesh('X', s)


def test_real_facets_lets_a_design_of_flats_through(tmp_path):
    s = _scan()
    assert dwg.scan_like(s)
    dwg.REAL_FACETS[0] = True
    try:
        assert not dwg.scan_like(s)
        dwg.refuse_mesh('X', s)
    finally:
        dwg.REAL_FACETS[0] = False


def test_a_real_part_is_still_drawn_and_dimensioned(tmp_path):
    plate = Box(100, 60, 8, align=MIN) - Pos(20, 10, 0) * Cylinder(4, 8, align=MIN)
    part.make_part(_spec(tmp_path, plate), str(tmp_path / 't.pdf'))
    assert (tmp_path / 't.pdf').exists()
