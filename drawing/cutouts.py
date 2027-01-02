"""Slots and cut-outs in a sheet metal blank: what each one is, and the words and places a shop needs to cut it
(DRAWING-RULES 81a). A round hole is not handled here (sheetmetal._flat_holes)."""
import math
import re

import numpy as np

import dwg
from dwg import dlen

TOL = 2e-3                                    # mm: the same point, line, centre or radius
SIZED = re.compile(r'(\bSLOT|\bCUT-?\s?OUT)[^\n]*\d|[\d.]\s*X\s*[\d.]', re.I)      # a typed note that sizes a cut-out


class Seg:
    """one side of a cut-out, walked from p to q: a line, an arc (centre c, radius r, sweep in radians, + is counterclockwise)
    or another curve."""
    def __init__(self, kind, p, q, mid=None, c=None, r=None, sweep=0.0, pts=()):
        self.kind, self.p, self.q, self.mid, self.c, self.r, self.sweep, self.pts = kind, p, q, mid, c, r, sweep, list(pts)

    def points(self):
        """points along it, its end left out."""
        if self.kind == 'curve':
            return self.pts[:-1]
        if self.kind == 'line':
            return [self.p]
        a = math.atan2(*(self.p - self.c)[::-1]); n = max(2, int(abs(self.sweep) / math.radians(2)))
        return [self.c + self.r * np.array([math.cos(t), math.sin(t)]) for t in (a + self.sweep * i / n for i in range(n))]

    def way(self, end):
        """the direction of travel at its start (0) or its end (1)."""
        if self.kind != 'arc':
            d = self.q - self.p
        else:
            w = (self.q if end else self.p) - self.c; d = np.array([-w[1], w[0]]) * np.sign(self.sweep)
        return d / max(np.linalg.norm(d), 1e-12)


def _turn(a, b):
    """the cross product of two flat vectors."""
    return a[0] * b[1] - a[1] * b[0]


def _xy(v):
    return np.array([v.X, v.Y], float)


def _segs(wire):
    """the sides of a wire in order; pieces of one line or one arc are joined."""
    todo = []
    for e in wire.edges():
        k = e.geom_type.name; p, m, q = (_xy(e.position_at(t)) for t in (0, .5, 1))
        if k == 'CIRCLE':
            c = _xy(e.arc_center); r = float(e.radius); a, b, d = (math.atan2(*(z - c)[::-1]) for z in (p, m, q))
            half = (b - a + math.pi) % (2 * math.pi) - math.pi      # to the middle: never more than half a turn
            todo.append(Seg('arc', p, q, m, c, r, 2 * half if abs(half) > 1e-9 else 2 * math.pi))
        else:
            todo.append(Seg('line' if k == 'LINE' else 'curve', p, q, m, pts=[] if k == 'LINE' else [_xy(e.position_at(i / 40)) for i in range(41)]))
    out = [todo.pop(0)]
    while todo:                                               # walk round it, whichever way each edge was made
        at = out[-1].q; i, back = min(((i, b) for i in range(len(todo)) for b in (0, 1)), key=lambda t: np.linalg.norm((todo[t[0]].q if t[1] else todo[t[0]].p) - at))
        s = todo.pop(i)
        if back:
            s.p, s.q, s.sweep, s.pts = s.q, s.p, -s.sweep, s.pts[::-1]
        out.append(s)

    def join(a, b):
        if a.kind == b.kind == 'line' and abs(_turn(a.way(1), b.q - a.p)) < TOL and a.way(1) @ b.way(0) > 0:
            return Seg('line', a.p, b.q, (a.p + b.q) / 2)
        if a.kind == b.kind == 'arc' and np.linalg.norm(a.c - b.c) < TOL and abs(a.r - b.r) < TOL and a.sweep * b.sweep > 0:
            t = math.atan2(*(a.p - a.c)[::-1]) + (a.sweep + b.sweep) / 2
            return Seg('arc', a.p, b.q, a.c + a.r * np.array([math.cos(t), math.sin(t)]), a.c, a.r, a.sweep + b.sweep)
    i = 0
    while len(out) > 1 and i < len(out):
        j = (i + 1) % len(out); s = join(out[i], out[j])
        if s:
            out[i] = s; del out[j]; i = max(0, i - 1 - (j < i))
        else:
            i += 1
    return out


def _cross_at(a, b):
    """where two straight sides would meet, or None."""
    d, e = a.way(1), b.way(0); k = _turn(d, e)
    return a.p + d * (_turn(b.p - a.p, e) / k) if abs(k) > 1e-3 else None


def _lean(d):
    """how far a direction leans from level, 0 to 90 degrees."""
    a = abs(math.degrees(math.atan2(d[1], d[0]))) % 180
    return min(a, 180 - a)


def _at_angle(a):
    return '' if min(a, 90 - a) < .005 else f"\n{dwg.dang(a)} TO HORIZONTAL"


def slot_text(r, g, end='THRU', exact=True):
    """a slot's callout (DRAWING-RULES 53a), sizes only, never the word SLOT (51): its width, the distance between its two radius centres (g: from one to the other, as the
    view shows it), THRU or its depth, and how far it leans. The 'overall' way (53a) gives the overall length and says so."""
    L, word = (np.linalg.norm(g) + 2 * r, 'OVERALL') if dwg.SLOT['style'] == 'overall' else (np.linalg.norm(g), 'CENTER TO CENTER')
    return f"{dlen(2 * r)} X {dlen(L, exact=exact)} {word} {end}" + _at_angle(_lean(g))


class Cut:
    """kind: 'slot' (round ends), 'rect', 'shape', or 'round' (a hole whose circle is in pieces).
    text: its callout with no count ('' when sizes alone say it all). name: tells one kind from another. at: the points ordinates locate it by (nan: that place is not needed). mark: its centre when that is where it is located.
    radii: [(radius, a point on the arc)] of the arcs called out on their own. sharp: a rounded corner of slanted sides is located as if sharp; meet: the lines that carry its two sides on to that corner. odd: it has a side no size can give."""
    def __init__(self, wire):
        from shapely.geometry import Polygon
        S = self.segs = _segs(wire); self.poly = Polygon([tuple(p) for s in S for p in s.points()]).buffer(0); self.mark = None; self.radii = []; self.arc_center = {}; self.at = []; self.centers = []; self.d = None; self.odd = self.sharp = False; self.meet = []; self.sizes = []; self.corner = None; self.ends = None; self.dims = None
        arcs = [s for s in S if s.kind == 'arc']; lines = [s for s in S if s.kind == 'line']
        if len(S) == 1 and arcs:
            self.kind = 'round'; self.d = 2 * S[0].r; self.mark = S[0].c; self.at = [self.mark]; self.text = self.name = f"⌀{dlen(self.d, kind='diameter')} THRU"
            return
        if (len(S) == 4 and len(arcs) == len(lines) == 2 and S[0].kind != S[1].kind and abs(arcs[0].r - arcs[1].r) < TOL
                and all(abs(abs(s.sweep) - math.pi) < 1e-3 for s in arcs) and arcs[0].sweep * arcs[1].sweep > 0):
            r = arcs[0].r; g = arcs[1].c - arcs[0].c; self.kind = 'slot'
            self.mark = (arcs[0].c + arcs[1].c) / 2; self.at = [self.mark]
            self.sizes = [2 * r, np.linalg.norm(g), np.linalg.norm(g) + 2 * r]      # between the centres; the engineer may type the overall length
            self.ends = [arcs[0].c, arcs[1].c]
            exact = not any(dwg.across(arcs[0].c, arcs[1].c)); self.text = self.name = slot_text(r, g, exact=exact)
            if dwg.SLOT['style'] == 'radius':                 # the default: the end radius and a place for each radius centre (rules 53, 81a)
                self.text = ''; self.mark = None; self.at = list(self.ends); self.radii = [(r, s.mid) for s in arcs]; self.centers = [(s.c, r) for s in arcs]      # `2X R3`: no THRU, a cut in sheet always goes through
            elif dwg.SLOT['style'] == 'separate' and '\n' not in self.text:      # two dimensions on the slot: (width, between the centres); a turned slot keeps the callout, which gives its angle
                self.text = ''; self.dims = (f"{dlen(2 * r)} THRU", dlen(np.linalg.norm(g), exact=exact))
            return
        corners, fillets = [], []                             # (point, radius: 0 = sharp)
        smooth = lambda a, b: a.way(1) @ b.way(0) > 1 - 1e-5
        for i, s in enumerate(S):
            a, b = S[i - 1], S[(i + 1) % len(S)]
            if s.kind == 'arc' and a.kind == b.kind == 'line' and smooth(a, s) and smooth(s, b) and abs(s.sweep) < math.radians(179) and (x := _cross_at(a, b)) is not None:
                corners.append((x, s.r)); fillets.append(s)
                if any(min(abs(q.way(1))) > 1e-6 for q in (a, b)):
                    self.sharp = True; self.meet += [(a.q, x), (b.p, x)]
        round_ = [s for s in arcs if s not in fillets]
        for a, b in zip(S, S[1:] + S[:1]):
            if a not in fillets and b not in fillets and not (smooth(a, b) and 'curve' not in (a.kind, b.kind)):
                p = a.q.copy()
                if (a in round_) != (b in round_) and (L := b if a in round_ else a).kind == 'line' and (free := next((i for i in (0, 1) if abs(L.way(1)[1 - i]) < 1e-6), None)) is not None:
                    p[free] = np.nan      # the arc and that side's own place say where it ends
                corners.append((p, 0.0))
        self.kind = 'shape'; self.odd = any(s.kind == 'curve' for s in S); self.name = f"SHAPE {self.poly.area:.1f} {self.poly.length:.1f}"
        if len(lines) == 4 and not round_ and all(min(abs(s.way(1))) < 1e-6 for s in lines):      # a square-cut one: what a typed size of it may be
            x0, y0, x1, y1 = self.poly.bounds; self.sizes = [x1 - x0, y1 - y0]
        self.corner = fillets[0].r if len({round(s.r, 3) for s in fillets}) == 1 and not round_ else None
        self.text = 'CUTOUT THRU, CURVED SIDE PER 3D MODEL' if self.odd else ''      # the ordinates and radii say the rest
        self.at = [p for p, _ in corners] + [s.c for s in round_]; self.radii = [(s.r, s.mid) for s in fillets + round_]; self.arc_center = {tuple(s.mid): s.c for s in fillets + round_}
        self.centers = [(s.c, s.r) for s in round_]
        if self.odd:                                          # at least how far it reaches
            x0, y0, x1, y1 = self.poly.bounds; self.at += [np.array([x0, y0]), np.array([x1, y1])]

    def anchors(self, k):
        """[(place across (k 0) or up (k 1), where on the other axis, is it a centre mark), ...]: the points its extension lines run
        to. A level or upright side gives both its ends, so the line meets the side itself, not the sharp corner it was cut from."""
        out = []; marks = [self.mark] if self.mark is not None else [c for c, _ in self.centers]; edge = [p for s in self.segs for p in (*s.points(), s.q)]
        for p in self.at:
            if p[k] != p[k]:
                continue
            side = [q for s in self.segs if s.kind == 'line' and abs(s.p[k] - s.q[k]) < TOL and abs(s.p[k] - p[k]) < TOL for q in (s.p, s.q)]
            if any(np.allclose(p, c) for c in marks):
                out.append((float(p[k]), float(p[1 - k]), True))
            elif side:
                out += [(float(p[k]), float(q[1 - k]), False) for q in side]
            elif self.odd or p[1 - k] != p[1 - k]:             # how far a curve reaches: the point of it that is there
                out.append((float(p[k]), float(min(edge, key=lambda q: abs(q[k] - p[k]))[1 - k]), False))
            else:
                out.append((float(p[k]), float(p[1 - k]), False))
        return out

    def tips(self):
        """the points on its edge where a callout's leader can end: up right of its middle, up left, down right, down left."""
        from shapely.geometry import LineString, Point
        c = self.mark if self.mark is not None else np.array(self.poly.representative_point().coords[0])
        far = 2 * math.hypot(*np.subtract(self.poly.bounds[2:], self.poly.bounds[:2]))
        out = []; w, h = np.subtract(self.poly.bounds[2:], self.poly.bounds[:2]); x, y = (w / 4, h / 2) if w >= h else (w / 2, h / 4)      # on its long side, off the corners
        for way in ((x, y), (-x, y), (x, -y), (-x, -y)):
            hit = self.poly.exterior.intersection(LineString([tuple(c), tuple(c + far * np.array(way) / math.hypot(x, y))]))
            out.append(np.array(min((g.coords[0] for g in getattr(hit, 'geoms', [hit])), key=lambda q: Point(q).distance(Point(tuple(c))))))
        return out

    def holds(self, p, reach=.05):
        from shapely.geometry import Point
        return self.poly.distance(Point(tuple(p))) <= reach


def of(face):
    """the slots and cut-outs in a blank's face: every opening that is not one full circle."""
    with dwg.placed(view='flat pattern', name='cutout'):
        return [Cut(w) for w in face.inner_wires() if not (len(w.edges()) == 1 and w.edges()[0].geom_type.name == 'CIRCLE')]


def top(flat):
    return max(flat.faces(), key=lambda f: (round(f.center().Z, 4), f.area))      # not the island in a letter


def bottom(flat):
    return min(flat.faces(), key=lambda f: (round(f.center().Z, 4), -f.area))


class Told:
    """the cut-outs the flat pattern sheet sizes, seen from the formed part: its sheets don't repeat their sizes (rule 81a)."""
    def __init__(self, places, cuts, t):
        self.places, self.cuts, self.t = places, cuts, t

    def find(self, p, n=None, reach=.05):
        """the cut-out this model point is in or on the edge of, or None. n: only on sheets square to it."""
        from shapely.geometry import Point
        p = np.asarray(p, float)
        for f, place, area, lo in self.places:
            if (n is not None and abs(abs(np.dot(f.n, n)) - 1) > 1e-6) or abs(np.dot(p - f.o, f.n)) > self.t + .05:
                continue
            q = place(p)[0]
            if area.distance(Point(tuple(q))) <= reach and (c := next((c for c in self.cuts if c.holds(q - lo, reach)), None)):
                return c
        return None

    def arc(self, face, axis):
        """is this round face (feat radius record) a corner or an end of one of them?"""
        return any(self.find(np.array(tuple(f.position_at(.5, .5))), axis) for f in face.get('faces') or [])


def told(sm, flat):
    """Told for a part whose model was unfolded, else None (then the formed sheets keep what they had)."""
    r = sm.get('_model')
    if r is None:
        return None
    bb = r.flat.bounding_box(); face = top(r.flat); mine = of(face.translate((-bb.min.X, -bb.min.Y, 0)))
    if flat is not sm.get('_unfolded'):                       # a supplied blank: only the kinds it has too
        have = [c.name for c in of(top(flat))]
        mine = [c for c in mine if c.name in have]
    return Told(r._places, mine, r.t_mm)


def _check(c, text):
    """the sizes typed for this cut-out must be the model's own: zeros may be added, nothing else (DRAWING-RULES 50c)."""
    size = re.split(r'\s+(?:WIDE\s+)?X\s+', re.sub(r'^.*?(SLOT|CUT-?\s?OUT)\s*', '', text.split('\n')[0], flags=re.I), flags=re.I)
    bad = [w for q in size if len(size) == 2 and c.sizes and (w := dwg.typed_differs(q, c.sizes))]
    for w in bad:
        dwg.note_wrong(text, w, ' or '.join(dlen(v) for v in c.sizes))
    if c.corner and (w := dwg.typed_differs(text, [c.corner], 'R')):
        dwg.note_wrong(text, 'R' + w, 'R' + dlen(c.corner, kind='radius'))


def typed(cuts, notes, own=True):
    """the words the user typed on a cut-out of the formed part, moved to the flat pattern: {id(cut): text}, and the notes that
    could not be moved: their count fits neither one nor all of its kind, or (not own: a supplied blank) nobody can tell which one it is."""
    out, left = {}, []
    for q in notes:
        c = cuts.find(q['at']) if cuts and SIZED.search(q['text']) else None
        if c is None:
            continue
        m = re.match(r'(\d+)X\s+(?=\D|[\d.]+\s*X)', q['text']); n = int(m.group(1)) if m else 1; alike = [k for k in cuts.cuts if k.name == c.name]
        if n not in (1, len(alike)) or (not own and n != len(alike)):
            left.append(q); continue
        _check(c, q['text'])
        for k in alike if n > 1 else [c]:
            out[id(k)] = q['text'][m.end():] if m else q['text']
    return out, left
