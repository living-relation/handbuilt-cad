"""Sketch fitter: a noisy closed outline -> the fewest true lines and arcs within tolerance.

Plan "Auto-sketch and starter script", step 2. Outlines are made here from known shapes with
scan-like noise; checks are relations (every point within tolerance, pieces join, radii near
truth), not fixed coordinates.
"""
import math

import numpy as np
import pytest

from fairsolid import sketch_fit
from fairsolid.sketch_fit import OutlineError, fit_outline

TOL = 0.1
NOISE = 0.02
STEP = 0.25


def _sample_line(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = max(2, int(np.linalg.norm(b - a) / STEP))
    t = np.linspace(0, 1, n, endpoint=False)
    return a + np.outer(t, b - a)


def _sample_arc(c, r, a0, a1):
    n = max(3, int(abs(a1 - a0) * r / STEP))
    t = np.linspace(a0, a1, n, endpoint=False)
    return np.column_stack([c[0] + r * np.cos(t), c[1] + r * np.sin(t)])


def _noisy(pts, seed=1, shift=0):
    rng = np.random.default_rng(seed)
    pts = np.roll(pts, shift, axis=0)
    return pts + rng.normal(0, NOISE, pts.shape)


def rounded_rect(w=60.0, h=40.0, r=5.0, cx=3.0, cy=-2.0):
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    parts = [
        _sample_line((x0 + r, y0), (x1 - r, y0)),
        _sample_arc((x1 - r, y0 + r), r, -math.pi / 2, 0),
        _sample_line((x1, y0 + r), (x1, y1 - r)),
        _sample_arc((x1 - r, y1 - r), r, 0, math.pi / 2),
        _sample_line((x1 - r, y1), (x0 + r, y1)),
        _sample_arc((x0 + r, y1 - r), r, math.pi / 2, math.pi),
        _sample_line((x0, y1 - r), (x0, y0 + r)),
        _sample_arc((x0 + r, y0 + r), r, math.pi, 1.5 * math.pi),
    ]
    return np.vstack(parts)


def slot(length=40.0, r=6.0):
    return np.vstack([
        _sample_line((0, -r), (length, -r)),
        _sample_arc((length, 0), r, -math.pi / 2, math.pi / 2),
        _sample_line((length, r), (0, r)),
        _sample_arc((0, 0), r, math.pi / 2, 1.5 * math.pi),
    ])


def d_shape(r=10.0, flat=6.0):
    a = math.acos(flat / r)
    return np.vstack([
        _sample_arc((0, 0), r, a, 2 * math.pi - a),
        _sample_line((flat, -r * math.sin(a)), (flat, r * math.sin(a))),
    ])


def square(s=20.0):
    return np.vstack([_sample_line((0, 0), (s, 0)), _sample_line((s, 0), (s, s)),
                      _sample_line((s, s), (0, s)), _sample_line((0, s), (0, 0))])


def circle(c=(5.0, 7.0), r=8.0):
    return _sample_arc(c, r, 0, 2 * math.pi)


def _counts(out):
    kinds = [s.kind for s in out.segments]
    return kinds.count("line"), kinds.count("arc")


def _joined(out):
    segs = out.segments
    return all(np.allclose(segs[i].end, segs[(i + 1) % len(segs)].start, atol=1e-9)
               for i in range(len(segs)))


# -- shapes ----------------------------------------------------------------------

@pytest.mark.parametrize("shift", [0, 37, 150])
def test_rounded_rectangle_is_four_lines_four_arcs(shift):
    pts = _noisy(rounded_rect(), shift=shift)
    out = fit_outline(pts, TOL)
    assert _counts(out) == (4, 4)
    assert out.max_deviation <= TOL
    assert _joined(out)
    for s in out.segments:
        if s.kind == "arc":
            assert abs(s.radius - 5.0) <= TOL


def test_rounded_rectangle_lines_snap_square_to_axes():
    out = fit_outline(_noisy(rounded_rect()), TOL)
    for s in out.segments:
        if s.kind == "line":
            d = np.asarray(s.end) - np.asarray(s.start)
            assert min(abs(d[0]), abs(d[1])) == 0.0


def test_rounded_rectangle_corners_are_tangent():
    out = fit_outline(_noisy(rounded_rect()), TOL)
    assert all(out.tangent)
    assert len(out.tangent) == len(out.segments)


def test_rounded_rectangle_equal_radii_become_one_value():
    out = fit_outline(_noisy(rounded_rect()), TOL)
    radii = {round(s.radius, 9) for s in out.segments if s.kind == "arc"}
    assert len(radii) == 1


def test_slot_is_two_lines_two_arcs():
    out = fit_outline(_noisy(slot()), TOL)
    assert _counts(out) == (2, 2)
    assert out.max_deviation <= TOL and _joined(out)


def test_d_shape_is_one_arc_one_line():
    out = fit_outline(_noisy(d_shape()), TOL)
    assert _counts(out) == (1, 1)
    arc = next(s for s in out.segments if s.kind == "arc")
    assert abs(arc.radius - 10.0) <= TOL
    assert out.max_deviation <= TOL and _joined(out)


def test_square_is_four_lines_with_sharp_corners():
    out = fit_outline(_noisy(square()), TOL)
    assert _counts(out) == (4, 0)
    assert not any(out.tangent)
    corners = sorted(tuple(np.round(s.start, 6)) for s in out.segments)
    assert all(abs(c) <= TOL or abs(c - 20.0) <= TOL for p in corners for c in p)


def test_full_circle_is_one_circle():
    out = fit_outline(_noisy(circle()), TOL)
    assert out.circle is not None and out.segments == []
    cx, cy, r = out.circle
    assert math.hypot(cx - 5.0, cy - 7.0) <= TOL and abs(r - 8.0) <= TOL


def test_circle_snaps_onto_a_measured_hole():
    measured = (5.0004, 6.9997, 8.0)
    out = fit_outline(_noisy(circle()), TOL, known_circles=[measured, (50.0, 50.0, 3.0)])
    assert out.circle == pytest.approx(measured)
    assert out.circle_source == 0


def test_far_known_circle_is_not_used():
    out = fit_outline(_noisy(circle()), TOL, known_circles=[(6.0, 7.0, 8.0)])
    assert out.circle_source is None


def test_far_fewer_pieces_than_points():
    pts = _noisy(rounded_rect())
    out = fit_outline(pts, TOL)
    assert len(out.segments) * 20 < len(pts)


def test_same_input_same_sketch():
    pts = _noisy(rounded_rect())
    assert fit_outline(pts, TOL).to_dict() == fit_outline(pts.copy(), TOL).to_dict()


def test_to_dict_is_plain_json():
    import json
    d = fit_outline(_noisy(slot()), TOL).to_dict()
    assert json.loads(json.dumps(d)) == d
    assert {s["kind"] for s in d["segments"]} == {"line", "arc"}


def test_tighter_tolerance_never_gives_fewer_pieces():
    pts = _noisy(rounded_rect(), seed=5)
    loose = fit_outline(pts, 0.2)
    tight = fit_outline(pts, 0.08)
    assert len(tight.segments) >= len(loose.segments)
    assert tight.max_deviation <= 0.08


# -- bad input: refuse ---------------------------------------------------------------

@pytest.mark.parametrize("pts", [
    np.zeros((0, 2)),
    np.array([[0, 0], [1, 0], [0, 1]], float),
    np.full((50, 2), np.nan),
    np.column_stack([np.linspace(0, 1, 50), np.full(50, np.inf)]),
    np.zeros((50, 3)),
    np.zeros((50, 2)),
])
def test_bad_points_are_refused(pts):
    with pytest.raises(OutlineError):
        fit_outline(pts, TOL)


@pytest.mark.parametrize("tol", [0.0, -1.0, math.nan, math.inf])
def test_bad_tolerance_is_refused(tol):
    with pytest.raises(OutlineError):
        fit_outline(_noisy(square()), tol)


def test_too_many_points_is_refused(monkeypatch):
    monkeypatch.setattr(sketch_fit, "MAX_POINTS", 100)
    with pytest.raises(OutlineError, match="points"):
        fit_outline(_noisy(square()), TOL)


def test_bad_known_circles_are_refused():
    with pytest.raises(OutlineError):
        fit_outline(_noisy(circle()), TOL, known_circles=[(0.0, 0.0, -1.0)])
    with pytest.raises(OutlineError):
        fit_outline(_noisy(circle()), TOL, known_circles=[(math.nan, 0.0, 1.0)])


def _rounded_square(edge_r=0.8, s=30.0):
    return rounded_rect(w=s, h=s, r=edge_r, cx=0.0, cy=0.0)


def test_small_scan_rounded_corners_are_sharpened_when_asked():
    pts = _noisy(_rounded_square())
    kept = fit_outline(pts, TOL)
    sharp = fit_outline(pts, TOL, sharpen_mm=1.5)
    assert len(kept.segments) > 4
    assert _counts(sharp) == (4, 0)
    assert len(sharp.sharpened) == len(kept.segments) - 4
    assert all(c["max_mm"] > TOL for c in sharp.sharpened)
    assert sharp.max_deviation <= TOL and _joined(sharp)
    for s in sharp.segments:
        assert all(abs(abs(v) - 15.0) <= TOL for v in s.start)


def test_real_rounds_are_never_sharpened():
    out = fit_outline(_noisy(rounded_rect()), TOL, sharpen_mm=1.5)
    assert _counts(out) == (4, 4) and out.sharpened == []


# -- a sketch CAD can always make a face of -------------------------------------------

def _bowtie():
    S = sketch_fit.Segment
    pts = [(0.0, 0.0), (10.0, 10.0), (10.0, 0.0), (0.0, 10.0)]
    return [S("line", pts[i], pts[(i + 1) % 4]) for i in range(4)]


def test_a_crossing_sketch_is_not_simple():
    S = sketch_fit.Segment
    square = [S("line", a, b) for a, b in [((0, 0), (5, 0)), ((5, 0), (5, 5)), ((5, 5), (0, 5)), ((0, 5), (0, 0))]]
    assert sketch_fit._is_simple(square)
    assert not sketch_fit._is_simple(_bowtie())


def _always_crossing(monkeypatch):
    calls = {"n": 0}

    def crossing(prims, tol):
        calls["n"] += 1
        segs = _bowtie()
        return segs, [False] * len(segs), 0.0
    monkeypatch.setattr(sketch_fit, "_build", crossing)
    return calls


def test_a_fit_that_crosses_itself_is_redrawn_as_plain_lines(monkeypatch):
    pts = _noisy(rounded_rect())
    calls = _always_crossing(monkeypatch)
    out = fit_outline(pts, TOL, sharpen_mm=1.5)
    assert calls["n"] == 2
    assert out.fallback == "lines"
    assert all(s.kind == "line" for s in out.segments)
    assert sketch_fit._is_simple(out.segments)
    assert out.max_deviation <= 2 * TOL
    assert out.to_dict()["fallback"] == "lines"


def test_a_clean_fit_needs_no_fallback():
    out = fit_outline(_noisy(rounded_rect()), TOL)
    assert out.fallback is None and sketch_fit._is_simple(out.segments)
