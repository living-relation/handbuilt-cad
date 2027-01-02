"""Every groove gets a section view (DRAWING-RULES 54d; the owner, 2027-01-02: "all grooves get a section view"): straight ones of any
bottom shape (round, flat, V, dovetail), open at the end or not, and rings (round a shaft, in a bore, in a face)."""
import math

import numpy as np
from build123d import GeomType, Plane, Vector, section as cut_by

import dwg
import feat
import troughs

# an agent's picks, what tells a groove from a step, a pocket or the gap of a bracket
LONG, CLOSED, DEEP, PART = 2.0, 5.0, 1.5, .5      # a straight one: this many times longer than wide (closed at both ends: a narrow one only) and than deep; no wider than this share of the part
RING, FACE = .5, .25      # a ring: no wider than this share of its diameter, round a shaft or in a bore; in a face
TINY = .05                # mm: shallower than this is no groove
SLOTS = (('front', 'top'), ('right', 'front'), ('top', 'front'))      # (the section, the view it is cut on)


def _unit(v): v = np.asarray(v, float); return v / np.linalg.norm(v)
def _np(p): return np.array(tuple(p), float)


class _Cut:
    """the outlines of the material in one plane, as points (a, b) along two directions in it."""

    def __init__(self, solid, o, a, b):
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        self.o, self.a, self.b = np.asarray(o, float), a, b; rings = []; polys = []
        for f in cut_by(solid, section_by=Plane(origin=tuple(o), x_dir=tuple(a), z_dir=tuple(np.cross(a, b)))).faces():
            loops = [self._loop(w) for w in (f.outer_wire(), *f.inner_wires())]; rings.append(loops[0]); polys.append(Polygon(loops[0], loops[1:]).buffer(0))
        self.rings, self.area = rings, unary_union(polys)

    def _loop(self, w):
        pts = []
        for e in w.order_edges():
            ts = (0, 1) if e.geom_type == GeomType.LINE else np.linspace(0, 1, 33)
            q = np.array([_np(e.position_at(t)) - self.o for t in ts]) @ np.array([self.a, self.b]).T
            if pts and np.linalg.norm(q[-1] - pts[-1]) < np.linalg.norm(q[0] - pts[-1]): q = q[::-1]
            elif not pts: first = q
            if len(pts) == len(first) and np.linalg.norm(q[0] - pts[-1]) > 1e-4: pts = pts[::-1]; q = q if np.linalg.norm(q[0] - pts[-1]) <= np.linalg.norm(q[-1] - pts[-1]) else q[::-1]
            pts += [p for p in q if not pts or np.linalg.norm(p - pts[-1]) > 1e-6]
        return np.array(pts[:-1] if np.linalg.norm(pts[0] - pts[-1]) < 1e-5 else pts)

    def solid_at(self, p):
        from shapely.geometry import Point
        return self.area.contains(Point(*p))

    def world(self, p): return self.o + p[0] * self.a + p[1] * self.b

    def lows(self, up):
        """every place where the outline dips, seen along `up`, and rises on both sides: dict(floor: its two ends, tops: where each side
        stops rising, depth, width: of the floor or the opening, the wider)."""
        up = np.asarray(up, float); side = np.array([-up[1], up[0]]); out = []
        for R in self.rings:
            n = len(R); h = R @ up; i = 0
            for i in range(n):
                if h[i - 1] <= h[i] + 1e-4: continue      # not the first point of a dip
                j = i
                while abs(h[(j + 1) % n] - h[i]) <= 1e-4 and j < i + n: j += 1
                if h[(j + 1) % n] <= h[i] + 1e-4: continue
                mid = (R[i] + R[j % n]) / 2
                if self.solid_at(mid + 1e-3 * up) or not self.solid_at(mid - 1e-3 * up): continue
                paths = []
                for at, step in ((i, -1), (j, 1)):
                    q = [R[at % n]]; k = at
                    while h[(k + step) % n] > h[k % n] + 1e-5 and abs(k - at) < n: k += step; q.append(R[k % n])
                    paths.append(np.array(q))
                tops = [q[-1] for q in paths]; top = min(t @ up for t in tops); depth = top - h[i]
                lip = [np.interp(top, q @ up, q @ side) for q in paths]      # where each side stands at the height of the lower one
                wide = max(abs(lip[0] - lip[1]), abs((R[i] - R[j % n]) @ side))
                seg = [b - a for q in paths for a, b in zip(q, q[1:])]; slant = any(np.linalg.norm(s) > .3 * depth and min(abs(s @ up), abs(s @ side)) > .01 * np.linalg.norm(s) for s in seg)
                if depth > TINY: out.append(dict(floor=(R[i], R[j % n]), tops=tops, depth=float(depth), width=float(wide), up=up, slant=slant, arc=_circle(np.concatenate([paths[0][::-1], paths[1]]))))
        return out


def _circle(q):
    """(centre, radius) when these points all lie on one circle, else None."""
    if len(q) < 9: return None
    M = np.column_stack([2 * q, np.ones(len(q))]); s = np.linalg.lstsq(M, (q ** 2).sum(1), rcond=None)[0]; r = math.sqrt(max(s[2] + s[0] ** 2 + s[1] ** 2, 0))
    return (s[:2], r) if np.abs(np.linalg.norm(q - s[:2], axis=1) - r).max() < 1e-3 * max(r, 1) else None


def _along(f, d):
    q = [_np(e.position_at(t)) @ d for e in f.edges() for t in (0, .25, .5, .75, 1)]; return min(q), max(q)


def _floors(solid):
    """what may be the bottom of a straight groove: dict(d: the way it runs, t: its two ends, p: a point of it, up: the way it opens, kind)."""
    out = []; letter = feat.in_text(solid); walls = {}
    for f in solid.faces():
        if f.geom_type != GeomType.PLANE or letter(f): continue
        lines = [e for e in f.edges() if e.geom_type == GeomType.LINE]
        for e in lines: walls.setdefault(tuple(sorted(tuple(np.round(_np(e.position_at(t)), 3)) for t in (0, 1))), []).append((e, f))
        if not lines: continue
        e = max(lines, key=lambda e: e.length); d = _unit(_np(e.position_at(1)) - _np(e.position_at(0))); up = _np(f.normal_at(f.center())); t = _along(f, d)
        s = _along(f, np.cross(d, up)); 
        if t[1] - t[0] >= LONG * (s[1] - s[0]):
            p = np.cross(d, up) * (s[0] + s[1]) / 2 + up * (_np(f.center()) @ up) + d * sum(t) / 2; out.append(dict(d=d, t=t, p=p, up=up, kind='flat'))
    for ee in walls.values():      # two slanted sides that meet at the bottom
        if len(ee) != 2: continue
        (e, f), (_, g) = ee; n, m = (_np(q.normal_at(q.center())) for q in (f, g)); up = n + m
        if not -.98 < n @ m < .98: continue
        up = _unit(up); p = _np(e.position_at(.5)); d = _unit(_np(e.position_at(1)) - _np(e.position_at(0)))
        if abs(n @ m) < 1e-6 and max(np.abs(up)) < 1 - 1e-6: continue      # the inside corner of a step, not a V
        out.append(dict(d=d, t=tuple(sorted(_np(e.position_at(k)) @ d for k in (0, 1))), p=p, up=up, kind='V'))
    for q in feat.open_bores(feat.analyze(solid)[1]):
        up = troughs.opening(q); r = min(q['segs'])
        for a, b in sorted({(round(a, 3), round(b, 3)) for ts in q['runs'].values() for a, b in ts}):
            out.append(dict(d=q['d'], t=(a, b), p=q['base'] - r * up + q['d'] * ((a + b) / 2 - (q['base'] - r * up) @ q['d']), up=up, kind='round', centre=q['base'], r=r))
    return out


def straight(solid):
    """the straight grooves: the floors above with a side that rises on both hands. [dict(d, axis, t, up, p,
    depth, width, points: what places it, kind)]"""
    out = []; cuts = {}; bb = solid.bounding_box(); size = _np(bb.max) - _np(bb.min); ends = feat.slots(solid); found = []
    for c in _floors(solid):
        d, up, p = c['d'], c['up'], c['p']; L = c['t'][1] - c['t'][0]; mid = sum(c['t']) / 2; k = (tuple(np.round(np.abs(d), 4)), round(mid, 2)); side = np.cross(up, d)
        if k not in cuts:
            a = _unit(np.cross(d, (0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0))); cuts[k] = _Cut(solid, d * mid, a, np.cross(d, a))
        cut = cuts[k]; flat = lambda v: np.array([v @ cut.a, v @ cut.b])
        for q in cut.lows(flat(up)):
            s0, s1 = sorted(f @ flat(side) for f in q['floor'])
            if abs(q['floor'][0] @ flat(up) - p @ up) > .01 or not s0 - .01 <= p @ side <= s1 + .01: continue
            stop = [_inside(solid, p + d * (t - mid + s * .05) + up * min(.05, q['depth'] / 2)) for t, s in zip(c['t'], (-1, 1))]; thick = np.abs(d) @ size
            if L < (CLOSED if all(stop) else LONG) * q['width'] or L < DEEP * q['depth'] or q['width'] > PART * (np.abs(side) @ size): continue
            if not any(stop) and thick < .99 * min(np.abs(side) @ size, np.abs(up) @ size): continue      # right through the part's thinnest way: a notch in its edge
            if c['kind'] != 'round' and any(abs(abs(s['d'] @ up) - 1) < 1e-6 and all(abs((e - p) @ side) < .01 for e in s['ends']) for s in _with_d(ends)): continue      # a slot with round ends (53)
            ax = next((x for x, v in feat.AX.items() if abs(abs(v @ d) - 1) < 1e-6), None)
            if ax is None: continue
            slant = q['slant'] and c['kind'] != 'round'; pts = [c['centre'] + d * (mid - c['centre'] @ d)] if c['kind'] == 'round' else [cut.world(w) for w in (*q['floor'], *q['tops'])]
            found.append(dict(d=feat.AX[ax], axis=ax, t=c['t'] if feat.AX[ax] @ d > 0 else (-c['t'][1], -c['t'][0]), up=up, p=p, depth=q['depth'], width=q['width'], points=pts, kind=c['kind'], ring=False, slant=slant,
                              feet=[cut.world(w) for w in q['floor']]))
            break
    for g in sorted(found, key=lambda g: (g['kind'] == 'V', -g['width'])):      # the undercut sides of a T or a dovetail stand on its floor: one groove
        if not any(abs(g['d'] @ q['d']) > 1 - 1e-6 and any(np.linalg.norm(a - b - ((a - b) @ g['d']) * g['d']) < .01 for a in g['feet'] for b in q['feet']) and g['t'][0] < q['t'][1] and q['t'][0] < g['t'][1] for q in out): out.append(g)
    return out


def _with_d(slots): return [dict(s, d=feat.AX[s['axis']]) for s in slots]


def _inside(solid, p): return solid.is_inside(Vector(*p), 1e-4)


def rings(solid):
    """the grooves that run all the way round an axis along X, Y or Z: the same entries, `t` the place of the axis."""
    out = []; lines = []
    for c in feat.cyl_faces(solid):
        if c['kind'] == 'cyl' and c['axis'] and not any(l[0] == c['axis'] and np.linalg.norm(l[2] - c['base']) < .01 for l in lines): lines.append((c['axis'], feat.AX[c['axis']], np.asarray(c['base'], float)))
    barren = set(); tori = any(f.geom_type == GeomType.TORUS for f in solid.faces())
    for ax, d, base in lines:
        kin = [q for q in feat.cyl_faces(solid) if q['axis'] == ax and np.linalg.norm(q['base'] - base) < .01]; look = (ax, tuple(sorted((q['kind'], q['concave'], round(float(q['r']), 2), round(float(q['t0']), 2), round(float(q['t1']), 2)) for q in kin)))
        if look in barren or (not tori and len({(q['kind'], round(float(q['r']), 2)) for q in kin}) < 2): continue      # a plain hole, or one like it that has none
        slot = next(s for s, _ in SLOTS if abs(dwg.basis(*dwg.VIEWDIR[s])[0] @ d) < 1e-6); c = dwg.basis(*dwg.VIEWDIR[slot])[0]; out_ = _unit(np.cross(c, d))
        base = base - (base @ d) * d; cut = _Cut(solid, base, d, out_)
        was = len(out); view = dwg.basis(*dwg.VIEWDIR[slot]); near = -out_ if sum(out_ @ w for w in view[1:]) > 0 else out_      # the side nearest 0,0
        for up in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            for q in cut.lows(up):
                a, b = q['floor']; lo, hi = sorted((a[1], b[1])); face = up[0] != 0; mid = (a + b) / 2
                if min(lo, *(t[1] for t in q['tops'])) < .3 or q['width'] > (FACE if face else RING) * 2 * mid[1]: continue      # on the axis itself: a hole
                side = np.array([-up[1], up[0]]); w = abs((a - b) @ side) / 2 + .02; h = np.asarray(up) * min(.02, q['depth'] / 2)
                walls = [t + .01 * np.sign((t - mid) @ side) * side - .01 * np.asarray(up) for t in q['tops']]
                turn = lambda p, k: base + p[0] * d + p[1] * (math.cos(k) * out_ + math.sin(k) * np.cross(d, out_))
                if not all(not _inside(solid, turn(mid + h, k)) and _inside(solid, turn(mid - h, k)) and all(_inside(solid, turn(t, k)) for t in walls) for k in np.arange(8) * math.pi / 4 + .1): continue
                out.append(dict(d=d, axis=ax, t=None, up=up[0] * d + up[1] * out_, p=cut.world(mid), base=base, depth=q['depth'], width=q['width'], kind='ring', ring=True, slant=q['slant'], arc=None, face=face, out=up[1] > 0, rim=[base + t[0] * d for t in q['tops']],
                                points=[base + w_[0] * d + w_[1] * near for w_ in ((q['arc'][0],) if q['arc'] else (a, b, *q['tops']) if q['slant'] else (a, b) if face else ())]))
                if q['arc']: out[-1].update(arc=(out[-1]['points'][0], float(q['arc'][1])), open=up[0] * d + up[1] * near, across=c)
        if len(out) == was: barren.add(look)
    return out


def find(solid): return straight(solid) + rings(solid)


def cut_by_plane(g, slot, origin):
    """does this section cut the groove square across?"""
    c = dwg.basis(*dwg.VIEWDIR[slot])[0]; o = np.asarray(origin, float)
    if g['ring']: return abs(c @ g['d']) < 1e-6 and abs((g['base'] - o) @ c) < .01
    return abs(abs(c @ g['d']) - 1) < 1e-6 and g['t'][0] < o @ g['d'] < g['t'][1]


def left(gs, sections):
    """the grooves none of these sections cuts."""
    return [g for g in gs if not any(s and cut_by_plane(g, s['slot'], s['origin']) for s in sections)]


def face(g, views):
    """the one of these views {name: View} that looks into a groove, or None: a ring round a shaft is seen from the side, one in a face
    square to it, and one in a bore by none."""
    if g['ring']: return next((k for k, v in views.items() if (v.c @ g['up'] > .999 if g['face'] else g['out'] and abs(v.c @ g['d']) < 1e-6)), None)
    k = max(views, key=lambda k: views[k].c @ g['up'], default=None)
    return k if k and views[k].c @ g['up'] > .7 and abs(views[k].c @ g['d']) < 1e-6 else None


def path(g, v, box):
    """where a groove runs, in the view `v` that looks into it: [(0 across or 1 up, point, is it an end)], its ends inside the part and
    every line along it that view draws (the centre of a round one). A ring in a face: ['circle' in place of 0 or 1], by its diameter.
    Flat-bottomed rings get theirs by rule 49a."""
    if g['ring']:
        if not (g['slant'] or g['arc']): return []
        i = 0 if abs(g['d'] @ v.r) > .5 else 1; seen = all(dwg.on_visible(v, v.P(q)) for q in g['rim'])
        if not g['face']: return [(i, q, False) for q in g['points'] if (seen if g['arc'] else dwg.on_visible(v, v.P(g['base'] + (q @ g['d']) * g['d'])))]
        return [('circle', q, False) for q in g['points'] if g['arc'] or dwg.on_visible(v, v.P(q))]
    i = 0 if abs(g['d'] @ v.r) > .5 else 1; k = int(np.argmax(np.abs(g['d']))); at = lambda q, t: q + (t - q @ g['d']) * g['d']; out = []
    for t in g['t']:
        q = at(g['p'], t)
        if min(abs(q[k] - b) for b in (box[0][k], box[1][k])) > .03 and dwg.on_visible(v, v.P(q)): out.append((i, q, True))
    ts = [g['t'][0] + f * (g['t'][1] - g['t'][0]) for f in (.5, .35, .65, .2, .8)]
    for n, q in enumerate(g['points'][:1] if g.get('told') else g['points']):
        if g['kind'] == 'round' or g.get('told') or any(dwg.on_visible(v, v.P(at(q, t))) for t in ts): out.append((1 - i, q, False))
    return out


def plan(gs):
    """the one section that cuts the most of these grooves: (slot, the view it is cut on, a point of its plane, [grooves])."""
    best = None
    for g in gs:
        for slot, up in [(s, u) for s, u in SLOTS if abs(dwg.basis(*dwg.VIEWDIR[s])[0] @ g['d']) < 1e-6] if g['ring'] else [troughs.SECTION[g['axis']]]:
            at = g['p'] if not g['ring'] else g['base'] + (g['p'] @ g['d']) * g['d']; hit = [q for q in gs if cut_by_plane(q, slot, at)]
            if best is None or len(hit) > len(best[3]): best = (slot, up, at, hit)
    return best


def sheet(slot, up, at, label):
    return dict(section=dict(slot=slot, origin=tuple(float(x) for x in at), label=f'{label}-{label}'), hide_views=[k for k in ('front', 'top', 'right') if k not in (slot, up)], dims=[], aux_views=False, chamfers=False)


def places(gs, slot, missing, given, noted):
    """[(slot, 0 across or 1 up, point)]: what places the grooves in this section and no dimension gives yet. missing: the flat faces and
    centres still without one; given: {axis: the places the drawing has}; noted(g): the engineer typed a note on it, and that note is what sizes it."""
    _, r, u = dwg.basis(*dwg.VIEWDIR[slot]); out = []; seen = []
    for g in gs:
        for p in [] if noted(g) else g['points']:
            for k, a in enumerate('XYZ'):
                i = next((i for i, w in enumerate((r, u)) if abs(w[k]) > .999), None); v = float(p[k])
                if i is None or any(a == b and abs(v - q) < .03 for b, q in seen) or any(abs(v - q) < .03 for q in given.get(a, [])): continue
                if g.get('told') and (abs(g['up'][k]) > .5 or np.linalg.norm(p - g['points'][0]) > .01): continue      # its depth and sides are given: the bottom line's place only
                if g['ring'] and not g['slant'] and not g['arc'] and abs(g['d'][k]) < .5: continue      # its two diameters are called out on their circles (49a)
                if any(a == b and abs(v - q) < .03 for b, q in missing) or g['slant'] or g['ring']: seen.append((a, v)); out.append((slot, i, tuple(float(x) for x in p)))
    return out


def radii(gs, typed):
    """{radius: [(groove, centre)]} of the round rings, for a callout in the section: no view shows their arc (54c has the straight ones)."""
    out = {}
    for g in gs:
        if g['ring'] and g['arc'] and not any(abs(g['arc'][1] - r) < .005 for r in typed): out.setdefault(round(g['arc'][1], 3), []).append((dict(d=g['across'], open=g['open'], r=g['arc'][1]), g['arc'][0]))
    return out


def details(gs, slot, scale, letters, beside, said=()):
    """an enlarged view of each size of groove that is under 2 mm on paper (rule 54b), two at the most."""
    out = []; sizes = set()
    for g in gs:
        k = (round(g['width'], 2), round(g['depth'], 2)); small = min(k)
        if small * scale >= dwg.RADIUS_CLEAR or k in sizes or len(out) == min(2, len(letters)): continue
        sizes.add(k); q = (said or {}).get(round(g['arc'][1], 3)) if g['ring'] and g['arc'] else None; mid = q[0][1] if q else g['p'] + g['up'] * g['depth'] / 2; R = .5 * math.hypot(*k) * 1.5; n = len(out); sc = dwg.pick_scale(22 / R); rd = R * sc; at = (beside[2] + rd + 30, beside[3] + 15 - n * (2 * rd + 20))
        room = at[0] + rd + 30 < dwg.PW - 12 and at[1] - rd - 18 > dwg.view_floor(2) and at[1] + rd < dwg.PH - 14
        out.append(dict(parent=slot, label=letters[n], center=tuple(float(x) for x in mid), radius=R, scale=sc, min_pg_r=3.0, **({'radii': q} if q else {}), **({'at': at} if room else {})))
    return out
