"""The formed sheets fix the length and place of every angled flat, and give no size twice (DRAWING-RULES 80)."""
import json
import math
import os
import random
import re
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
sys.path.insert(0, os.path.dirname(__file__))
import part
import sheetmetal as SM
import test_flat_hole_callouts as TF
import test_unfold as TU
import unfold as U

T, R = 2.0, 2.0


def profile(segs):
    """{name: (x, z)} of every point a size can go to on a bent strip, worked out from its lengths and angles alone."""
    x = z = a = 0.0; out = {}
    for i, s in enumerate(segs):
        d = np.array([math.cos(a), math.sin(a)]); n = np.array([-d[1], d[0]]); p = np.array([x, z])
        if i % 2 == 0:
            q = p + s * d
            for k, o in (('low', 0), ('top', T)):
                out[f'{i}{k}0'], out[f'{i}{k}1'] = p + o * n, q + o * n
            x, z = q
        else:
            g = 1 if s > 0 else -1; A = math.radians(s); rl = R + T if g > 0 else R; c = p + g * rl * n
            at = lambda r, b: c + g * r * np.array([math.sin(b), -math.cos(b)])
            for r in (R, R + T):
                out[f'{i}meet{r}'] = at(r / math.cos(A / 2), a + A / 2)
                for q in range(-8, 9):
                    if min(a, a + A) + 1e-3 < q * math.pi / 2 < max(a, a + A) - 1e-3:
                        out[f'{i}arc{r}{q}'] = at(r, q * math.pi / 2)
            a += A; x, z = at(rl, a)
    return out


def sizes_fix(segs, sizes):
    """how many of the lengths these sizes [('X' or 'Z', distance from the low side)] fix."""
    solid = lambda P: {k: p for k, p in P.items() if 'meet' not in k}
    P0 = profile(segs); lo = [min(solid(P0), key=lambda k: P0[k][i]) for i in (0, 1)]; rows = []
    J = []
    for j in range(0, len(segs), 2):
        s = list(segs); s[j] += 1e-3; J.append(profile(s))
    for k, v in sizes:
        i = 'XZ'.index(k); hit = [n for n, p in P0.items() if abs(p[i] - P0[lo[i]][i] - v) < 1e-3 and not ('arc' in n and int(n[-1]) % 2 == i)]      # an arc: only across its outermost point
        assert hit, (k, v)
        rows += [[((Q[n][i] - Q[lo[i]][i]) - (P0[n][i] - P0[lo[i]][i])) / 1e-3 for Q in J] for n in hit]
    return np.linalg.matrix_rank(np.array(rows), tol=1e-3) if rows else 0


def chains():
    rnd = random.Random(80); out = []
    while len(out) < 30:
        s = [round(rnd.uniform(25, 60), 2)]
        for _ in range(rnd.choice((1, 2, 2, 3, 3, 4))):
            s += [rnd.choice((30, 45, 60, 75, 90, 105, 120)) * rnd.choice((1, -1)), round(rnd.uniform(25, 60), 2)]
        from shapely.geometry import LineString
        P = profile(s); mid = [(P[f'{i}low{e}'] + P[f'{i}top{e}']) / 2 for i in range(0, len(s), 2) for e in (0, 1)]
        near = lambda i: any(1e-4 < b - a < .04 for q in [sorted(p[i] for p in P.values())] for a, b in zip(q, q[1:]))      # two places a hair apart print as one
        if LineString(mid).is_simple and not near(0) and not near(1) and all(LineString(mid[i:i + 2]).distance(LineString(mid[j:j + 2])) > 3 * T for i in range(0, len(mid), 2) for j in range(i + 4, len(mid), 2)):
            out.append(s)
    return out


@pytest.mark.parametrize('segs', chains(), ids=lambda s: ' '.join(f'{q:g}' for q in s))
def test_every_length_is_fixed_and_no_size_is_there_twice(segs):
    solid = TU.strip(segs, w=61, t=T, r=R); items, ang = SM.bent_sizes(solid); bb = solid.bounding_box(); lo = dict(X=bb.min.X, Z=bb.min.Z)
    have = [('X', bb.min.X), ('X', bb.max.X), ('Z', bb.min.Z), ('Z', bb.max.Z)]
    has = lambda k, x: any(k == a and abs(x - b) < .03 for a, b in have)
    for q in items:
        if not any(has(k, x) for k, x, _ in q['any']):
            have.append(q['any'][0][:2])
    more = [(q.k, q.x) for q in ang.plan(has)]; dist = lambda a: [(k, x - lo[k]) for k, x in a]
    assert sizes_fix(segs, dist(have + more)) == len(segs) // 2 + 1
    for q in more:
        assert sizes_fix(segs, dist(have + [o for o in more if o is not q])) < len(segs) // 2 + 1, q


@pytest.mark.parametrize('segs, new', [
    ([90, 60, 50], set()),                              # the overall sizes and the angle fix it
    ([60, 90, 100, 60, 30], {'36.0'}),                  # the flange end's height was given, its other place was not
    ([60, 90, 100, 120, 30], {'32.0'}),                 # leaning back: the top of its bend is the overall height, so one is enough
    ([40, 60, 50, -60, 30], {'42.3'}),                  # an angled web: to the sharp corner of its first bend
    ([60, 120, 50, -120, 60], {'64.0'}),                # past square: to the outside of the bend itself
    ([25, 60, 40, -60, 60, -60, 40, 60, 25], {'27.3', '133.1'})])
def test_the_sheet_prints_what_is_missing_and_no_more(tmp_path, segs, new):
    TF.draw(tmp_path, TU.strip(segs, w=61, t=T, r=R), radii=False); bb = TU.strip(segs, w=61, t=T, r=R).bounding_box().size
    ck = json.load(open(tmp_path / 'p.checks.json')); import pymupdf
    with pymupdf.open(str(tmp_path / 'p.pdf')) as d:
        got = set(re.findall(r'(?<![\d.])\d+\.\d(?!\d)', d[0].get_text()))
    known = {f'{q:.1f}' for q in (bb.X, bb.Z, 61)} | {'0.0', '2.0', '0.5', '0.2', '0.3', '0.8', '1.2'} | ({'64.0'} if segs[1] == 90 else set())
    assert ck['sizes_missing'] == [] and got - known == new - known and new <= got


def missing(solid, given, ok=()):
    import types
    return SM.bent_missing(dict(pn='P', sizes_ok=list(ok)), solid, [types.SimpleNamespace(size_cover=given)])


def test_a_missing_size_is_a_warning_that_can_be_cleared():
    s = TU.strip([60, 90, 100, 60, 30], w=61, t=T, r=R); bb = s.bounding_box(); g = dict(X=[bb.min.X, bb.max.X], Z=[bb.min.Z, bb.max.Z])
    got = missing(s, g); assert [(q['axis'], q['from_low_side']) for q in got] == [('X', '36.0')] and 'angled flange' in got[0]['text']
    assert missing(s, dict(g, X=g['X'] + [got[0]['position_mm']])) == [] == missing(s, g, [('X', got[0]['position_mm'])])


def test_a_size_that_hardly_changes_with_the_length_does_not_fix_it():
    """a flange 4° off level: its height says almost nothing about its length."""
    s = TU.strip([20, 90, 40, -90, 40, 4, 40], w=61, t=T, r=R); ang = SM.bent_sizes(s)[1]; bb = s.bounding_box()
    c = next(q for q in ang.pts if q.kind == 'meet' and q.k == 'X' and len(q.row) == 2 and abs(q.x - 64) < 3)
    z = next(q for q in ang.pts if q.kind == 'end' and q.k == 'Z')
    assert [q.k for q in ang.plan(lambda k, x: (k, x) in ((c.k, c.x), (z.k, z.x)))] == ['X'] and bb.max.X > 0


def test_a_flange_on_a_slanted_bend_does_not_stop_the_drawing():
    from build123d import Pos, Rot
    s = Rot(0, 0, 25) * TU.strip([60, 60, 40], w=50, t=T, r=R)
    assert missing(s, dict(Z=[s.bounding_box().min.Z, s.bounding_box().max.Z])) == []        # its height is given
    assert len(missing(s, dict(Z=[0.]))) == 1
    s = Rot(20, 35, 25) * TU.strip([60, 60, 40], w=50, t=T, r=R); missing(s, {})


def test_an_angled_hat_from_a_step_file_unfolds(tmp_path):
    """the CAD kernel missed points by a cylinder's seam, and one bend was rolled the wrong way: 'would overlap itself'."""
    from build123d import export_step, import_step
    segs = [25, 60, 40, -60, 60, -60, 40, 60, 25]; export_step(TU.strip(segs, w=61, t=T, r=R), str(tmp_path / 'h.step'))
    got = U.unfold(import_step(str(tmp_path / 'h.step')), .42).flat.bounding_box().size
    assert got.X == pytest.approx(sum(segs[::2]) + 4 * math.radians(60) * (R + .42 * T), abs=1e-3)
