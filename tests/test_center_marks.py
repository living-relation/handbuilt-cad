"""Center marks are small crosses that stay inside their circle (DRAWING-RULES 15, the owner 2026-12-21), plus the
three gaps closed with them: no per-view tangent switch (rule 16a), first-angle weldments (rule 46) and all five rows
of the inch weldment tolerance block (rule 92)."""
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
import dwg  # noqa: E402
import part  # noqa: E402
import sheetmetal as SM  # noqa: E402
from build123d import Box, Cylinder, Location, export_step  # noqa: E402


def test_arm_is_inside_and_capped():
    assert dwg.centermark_arm(20) == 2.5            # large hole: capped at 2.5 mm
    assert dwg.centermark_arm(1.5) == pytest.approx(0.9)   # 3 mm hole at 1:1: 0.6 x r
    for r in (0.3, 1.0, 1.5, 4.0, 4.2, 50):
        assert dwg.centermark_arm(r) < r


def test_mark_is_a_thin_solid_cross_inside_the_circle():
    sh = dwg.Sheet()
    dwg.centermark(sh, (100, 100), 1.5)
    lines = [it for it in sh.items if it[0] == 'pl']
    assert len(lines) == 2 and {it[2] for it in lines} == {'thin'}   # thin solid, not dash-dot 'ctr'
    pts = np.vstack([it[1] for it in lines])
    assert np.linalg.norm(pts - [100, 100], axis=1).max() < 1.5


def _holes_part(tmp_path):
    p = Box(120, 80, 10)
    p = p - Cylinder(25, 10).moved(Location((-25, 0, 0)))          # large hole
    p = p - Cylinder(1.5, 10).moved(Location((35, 25, 0)))         # 3 mm hole
    p = p - Box(20, 6, 10).moved(Location((35, -20, 0)))           # slot: two 180 deg arcs
    for x in (25, 45):
        p = p - Cylinder(3, 10).moved(Location((x, -20, 0)))
    f = str(tmp_path / 'holes.step')
    export_step(p, f)
    return f


def test_no_center_mark_reaches_its_circle_on_a_drawn_part(tmp_path, monkeypatch):
    marks = []
    real = part.centermark

    def spy(sh, c, r, arc=False):
        n = len(sh.items)
        real(sh, c, r, arc=arc)
        marks.append((np.asarray(c, float), r, arc, sh.items[n:]))
    monkeypatch.setattr(part, 'centermark', spy)
    part.make_part(dict(file=_holes_part(tmp_path), pn='T-400', title='HOLES', material='6061-T6', process='machined', process_confirmed=True),
                   str(tmp_path / 'h.pdf'))
    assert json.load(open(tmp_path / 'h.checks.json'))['ok']
    assert marks
    seen = set()
    for c, r, arc, items in marks:
        pts = np.vstack([it[1] for it in items])
        assert {it[2] for it in items} == {'thin'}
        assert np.linalg.norm(pts - c, axis=1).max() < r                 # never reaches the circle
        assert np.linalg.norm(pts - c, axis=1).max() <= 2.5 + 1e-9
        seen.add('arc' if arc else ('large' if r > 5 else 'small' if r < 2 else 'mid'))
    assert {'large', 'small', 'arc'} <= seen


def test_no_switch_turns_tangent_edges_off():
    from build123d import fillet, Axis
    s = fillet(Box(40, 30, 10).edges().filter_by(Axis.Z), 5)
    with pytest.raises(TypeError):
        dwg.View(s, 'front', 1.0, tangent=False)
    with pytest.raises(TypeError):
        dwg.project(s, 'front', tangent=False)
    assert dwg.View(s, 'front', 1.0).tan


def test_inch_weldment_tolerance_block_has_all_five_rows():
    t = SM.weldment_tol_block('in')
    for row in ('.08-1.18 ±.04', '1.18-4.72 ±.08', '4.72-15.75 ±.08', '15.75-39.37 ±.12', '39.37-78.74 ±.16'):
        assert row in t
    dwg.check_tol(t, 'in')
    m = SM.weldment_tol_block('mm')
    for row in ('2-30 ±1', '30-120 ±2', '120-400 ±2', '400-1000 ±3', '1000-2000 ±4'):
        assert row in m


def test_weldment_first_angle(tmp_path, monkeypatch):
    import make_sample
    got = []
    real = SM.render
    monkeypatch.setattr(SM, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    views = {}
    realV = SM.View

    class V(realV):
        def place(s, cx, cy):
            views[s.view] = (cx, cy)
            return super().place(cx, cy)
    monkeypatch.setattr(SM, 'View', V)
    sp = make_sample.wm201_spec(str(tmp_path)); sp['projection'] = 'first'
    SM.make_weldment(sp, str(tmp_path / 'w.pdf'))
    ck = json.load(open(tmp_path / 'w.checks.json'))
    assert ck['ok'] and ck['projection'] == 'first' and ck['layout_overlaps'] == []
    fx, fy = views['front']
    assert views['top'][1] < fy and abs(views['top'][0] - fx) < 1e-6      # top view below the front
    assert views['right'][0] < fx and abs(views['right'][1] - fy) < 1e-6  # right view to its left
    assert '1ST ANGLE' in [str(it[3]) for it in got[0].items if it[0] == 'tx']
