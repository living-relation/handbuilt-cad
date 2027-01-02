"""A curved edge drawn as many short flats (a scan-fitted or imported outline) is not a row of chamfers: it gets no callouts and
is listed under 'faceted_edges' in <pdf>.checks.json, while real chamfers on the same part keep theirs (DRAWING-RULES 19). Text
printed over other text is a drafting warning (DRAWING-RULES 13a, 109). Seen on a scan-fitted flange, 2026-12-23: over 300
facets, 70 leaders in one view."""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import draftcheck  # noqa: E402
import feat  # noqa: E402
import part  # noqa: E402
from build123d import (Align, Axis, Box, Cylinder, Polyline, Pos, chamfer, export_step, extrude, fillet, make_face)  # noqa: E402

MIN = (Align.CENTER, Align.CENTER, Align.MIN)


def _outline(n=120, a=22.0, b=9.0):
    """a bean-shaped freeform outline as n short flats, most of them about 0.5 to 1 mm."""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n + 0.013
        r = 1 + 0.18 * math.cos(3 * t)
        pts.append((a * r * math.cos(t), b * r * math.sin(t)))
    return make_face(Polyline(*pts, close=True))


def _plate(size=1.5):
    """100 x 60 x 8, four real corner chamfers, a faceted freeform pocket through it."""
    p = chamfer(Box(100, 60, 8, align=MIN).edges().filter_by(Axis.Z), size)
    return (p - extrude(_outline(), 8)).solids()[0]


def test_facets_are_not_chamfers():
    fac = []
    ch = feat.chamfers(_plate(), facets=fac)
    assert len(ch) == 4 and all(abs(v - 1.5) < 1e-3 for c in ch for v in c['legs'].values())
    assert len(fac) > 60


def test_facets_on_an_outside_edge_and_a_coarse_curve():
    fac = []
    assert feat.chamfers(extrude(_outline(), 8).solids()[0], facets=fac) == [] and len(fac) > 60
    fac = []
    assert feat.chamfers(extrude(_outline(n=40), 12).solids()[0], facets=fac) == [] and len(fac) > 15


def test_real_chamfers_stay():
    b = Box(40, 30, 10, align=MIN)
    assert len(feat.chamfers(chamfer(b.edges().filter_by(Axis.Z), 1.0).solids()[0])) == 4
    assert len(feat.chamfers(chamfer(b.edges().group_by(Axis.Z)[-1], 1.0).solids()[0])) == 4            # a top rim
    assert len(feat.chamfers(chamfer(b.edges().filter_by(Axis.Z), 4.0, 0.9).solids()[0])) == 4         # shallow: 13 degrees at one side
    one = chamfer(b.edges().filter_by(Axis.Z)[0], 3.0)
    e = [x for x in one.edges().filter_by(Axis.Z)]
    corner = min(e, key=lambda x: (x.center() - one.faces().filter_by(lambda f: abs(f.normal_at().X) > .3 and abs(f.normal_at().Y) > .3)[0].center()).length)
    assert len(feat.chamfers(chamfer(corner, 0.8).solids()[0])) == 2                                     # a double chamfer
    r = fillet(b.edges().filter_by(Axis.Z)[0], 3)
    assert feat.chamfers(r.solids()[0]) == []


def _draw(tmp_path, s, **kw):
    f = str(tmp_path / 'p.step')
    export_step(s, f)
    spec = dict(file=f, pn='T-19', title='T', material='6061-T6 ALUMINUM', process='mill', process_confirmed=True, model_units='mm',
                drawn='TT', notes=['3D MODEL DEFINES THE REST.'])
    spec.update(kw)
    part.make_part(spec, str(tmp_path / 't.pdf'))
    return json.load(open(tmp_path / 't.checks.json'))


def test_drawing_calls_out_only_the_real_chamfers(tmp_path):
    ck = _draw(tmp_path, _plate())
    assert [(c['text'], c['count'], c['view']) for c in ck['chamfers']] == [('1.5 X 45°', 4, 'top')]
    assert [(r['view'], r['sheet']) for r in ck['faceted_edges']] == [('top', 1)] and ck['faceted_edges'][0]['facets'] > 60
    assert not [w for w in ck['drafting_warnings'] if w['problem'] == 'text_overlap']


def test_chamfer_too_small_to_print_gets_no_leader(tmp_path):
    ck = _draw(tmp_path, chamfer(Box(60, 40, 8, align=MIN).edges().filter_by(Axis.Z), 0.1).solids()[0], model_units='in')
    assert ck['chamfers'] == [dict(view='top', text='0.00 X 45°', count=4, shown=False, why='too small to print', sheet=1)]


def test_text_over_text_is_listed(tmp_path):
    s = (Box(100, 60, 8, align=MIN) - Pos(20, 0, 0) * Cylinder(4, 8, align=MIN)).solids()[0]
    kw = dict(hole_callouts=False, overall=False, scale=1.0)
    two = [('note', 'top', (20, 0, 8), '⌀8.0 THRU', 45, 30), ('note', 'top', (50, 20, 8), 'EDGE A', 16, 11)]
    w = [w for w in _draw(tmp_path, s, dims=two, **kw)['drafting_warnings'] if w['problem'] == 'text_overlap']
    assert len(w) == 1 and w[0]['rule'] == '13a' and w[0]['count'] == 1 and '⌀8.0 THRU' in w[0]['dim'] and 'EDGE A' in w[0]['dim']
    apart = [two[0], ('note', 'top', (50, 20, 8), 'EDGE A', 16, -20)]
    assert not [w for w in _draw(tmp_path, s, dims=apart, **kw)['drafting_warnings'] if w['problem'] == 'text_overlap']
    assert not [w for w in _draw(tmp_path, s, dims=two, drafting_ok=['text_overlap'], **kw)['drafting_warnings'] if w['problem'] == 'text_overlap']


def test_line_through_text_is_listed(tmp_path):
    s = (Box(100, 60, 8, align=MIN) - Pos(20, 0, 0) * Cylinder(4, 8, align=MIN)).solids()[0]
    kw = dict(hole_callouts=False, overall=False, scale=1.0)
    over = lambda dims: [w for w in _draw(tmp_path, s, dims=dims, **kw)['drafting_warnings'] if w['problem'] == 'line_over_text']
    w = over([('note', 'top', (20, 0, 8), '⌀8.0 THRU', 27, 10)])                 # sits across the plate's right edge
    assert len(w) == 1 and w[0]['rule'] == '13a' and w[0]['items'] == ['⌀8.0 THRU']
    assert over([('note', 'top', (20, 0, 8), '⌀8.0 THRU', 45, 10)]) == []
