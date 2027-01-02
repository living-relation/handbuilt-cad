"""Unfold a formed sheet metal solid into its blank and bend list (DRAWING-RULES 86a).

    r = unfold(solid, k)      # r.flat (build123d Solid, bottom-left at 0,0, thickness along +Z), r.bends, r.t_mm, ...

The solid must be placed as its drawing shows it: the blank is seen from the same side as the top view. How it works:
  1. Thickness: a ray from every flat face through the metal; the thickness most of the area has is the sheet's.
  2. From the largest flat face that looks up, walk over every smooth (tangent) joint: flat face, bend, flat face ...
     A bend is a cylinder with a second cylinder on the same axis one thickness away. The walk is done twice, on the
     top skin and on the bottom skin of the sheet.
  3. Each face is laid flat at the neutral fibre: a bend of angle A takes A (R + K t), the bend allowance of the bend
     table. Lines stay lines and circles stay circles, so the blank dimensions like any drawn part.
  4. Checks: the two skins must give the same outline, the blank must not overlap itself, and the metal the skins
     cover must be the solid's whole volume. Anything else raises UnfoldError with the reason; the blank is then never
     guessed, and the drawing needs a supplied flat pattern.
"""
import math
from collections import Counter

import numpy as np

TOL = 0.01              # mm: thickness and coaxial match, and how closely two walks must agree
SMOOTH = math.cos(math.radians(1.0))        # normals this close: a tangent joint
WIDE = 0.1              # mm: the two skins' outlines may differ by a sliver up to this wide
VOLUME = 0.003          # share of the solid's volume the unfold may miss (small edge breaks, shallow marks)


class UnfoldError(ValueError):
    """the formed model cannot be unfolded reliably; the message says why and where."""


class Unfolded:
    """flat: the blank; bends: [{'id', 'p0', 'p1', 'dir', 'angle', 'r'}] (mm, blank XY); radius_mm: the inside radius
    most bends have; warnings: what the user should know about the blank; at(p, n): where a formed point lands on it;
    across(p, q): is the size between them worked out from a bend."""
    def __init__(self, flat, bends, t_mm, radius_mm, warnings, places=(), moves=(), texts=None):
        self.flat = flat; self.bends = bends; self.t_mm = t_mm; self.radius_mm = radius_mm; self.warnings = warnings
        self._places = places; self._moves = moves
        self.texts = texts or {}      # {which text box: dict(near: cut from the face the blank shows, polys: its letters on the blank, to: formed point -> blank XY)}

    def at(self, p, n):
        """the blank XY of a point p on a flat face of the side the blank shows, square to n; None when p is not on that side."""
        from shapely.geometry import Point
        for f, place, area, lo in self._places:
            if abs(abs(np.dot(f.n, n)) - 1) < 1e-6 and abs(np.dot(p - f.o, f.n)) < TOL:
                q = place(p)[0]
                if area.contains(Point(q)):
                    return tuple(map(float, q - lo))
        return None


    def across(self, p, q=(0, 0)):
        """(across, up): does the place of blank point p from q (0,0: the bottom-left corner) depend on a bend's allowance, so on
        the K factor? Then it is worked out here, and no size of the model (DRAWING-RULES 50a)."""
        from shapely.geometry import Point
        def move(p):
            at = Point(float(p[0]), float(p[1])); return min(self._moves, key=lambda m: (round(m[0].distance(at), 2), m[2]))[1]
        d = move(p) - (move(q) if any(q) else 0)      # nan: inside a bend
        return tuple(bool(not abs(x) < 1e-6) for x in d)


def _v(p):
    return np.array([p.X, p.Y, p.Z], float)


def _at(p):
    return '(' + ', '.join(f'{x:.1f}' for x in p) + ')'


class _Face:
    """what the walk needs to know about one face of the solid."""
    def __init__(self, f):
        self.f = f; self.kind = f.geom_type.name; self.edges = f.edges(); self.t = None
        if self.kind == 'PLANE':
            self.n = _v(f.normal_at(None)); self.o = _v(f.position_at(.5, .5))
        elif self.kind == 'CYLINDER':
            from OCP.BRepAdaptor import BRepAdaptor_Surface
            c = BRepAdaptor_Surface(f.wrapped).Cylinder(); a = c.Axis()
            self.c = np.array([a.Location().X(), a.Location().Y(), a.Location().Z()])
            self.d = np.array([a.Direction().X(), a.Direction().Y(), a.Direction().Z()]); self.r = c.Radius()
            q = _v(f.position_at(.5, .5)); self.concave = float(np.dot(self.normal(q), self._out(q))) < 0

    def _out(self, p):
        w = p - self.c; w = w - np.dot(w, self.d) * self.d
        return w / np.linalg.norm(w)

    def normal(self, p):
        """outward normal of the solid at a point of the face."""
        from build123d import Vector
        return self.n if self.kind == 'PLANE' else _v(self.f.normal_at(Vector(*p)))

    def same_cylinder(self, g):
        return (g.kind == self.kind == 'CYLINDER' and self.coaxial(g) and abs(self.r - g.r) < TOL and self.concave == g.concave)

    def coaxial(self, g):
        w = g.c - self.c
        return abs(abs(np.dot(self.d, g.d)) - 1) < 1e-6 and np.linalg.norm(w - np.dot(w, self.d) * self.d) < TOL


# ---------------------------------------------------------------- where a face lands on the blank
class _Flat:
    """a flat face's place on the blank: p -> o2 + M (p - o3)."""
    def __init__(self, o3, o2, M):
        self.o3, self.o2, self.M = o3, o2, M

    def __call__(self, p):
        return self.o2 + self.M @ (p - self.o3), self.M


class _Bend:
    """a bend's place on the blank: entered at o3 (o2 on the blank) going along a3, tangent to the cylinder."""
    def __init__(self, face, ri, o3, o2, a3, d2, a2, rn):
        self.face, self.ri, self.o3, self.o2, self.a3, self.d2, self.a2, self.rn = face, ri, o3, o2, a3, d2, a2, rn
        self.w = face._out(o3)

    def angle(self, p):
        """how far round the bend a point is from the line it was entered on (radians, 0 at that line)."""
        q = self.face._out(p); a = math.atan2(float(np.dot(q, self.a3)), float(np.dot(q, self.w)))
        return a if a > -.2 else a + 2 * math.pi

    def __call__(self, p):
        th = self.angle(p); d3 = self.face.d
        across = math.cos(th) * self.a3 - math.sin(th) * self.w          # the tangent, th further round
        return (self.o2 + float(np.dot(p - self.o3, d3)) * self.d2 + th * self.rn * self.a2,
                np.outer(self.d2, d3) + np.outer(self.a2, across))


def _thickness(faces, solid):
    """sets .t of every flat face (the metal behind its middle) and returns the sheet's: the one most of the area has."""
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
    ray = IntCurvesFace_ShapeIntersector(); ray.Load(solid.wrapped, 1e-6); area = []
    for g in faces:
        if g.kind != 'PLANE':
            continue
        got = []
        for p in _spots(g):                               # a pocket in the other skin may lie behind any one point
            ray.PerformNearest(gp_Lin(gp_Pnt(*p), gp_Dir(*(-g.n))), 1e-4, 1e6)
            if ray.IsDone() and ray.NbPnt():
                got.append(ray.WParameter(1))
        if got:                                           # the reading most points give, the middle one's where they tie
            n = Counter(round(v, 3) for v in got); g.t = max(got, key=lambda v: (n[round(v, 3)], v is got[0])); area.append((g.t, g.f.area))
    if not area:
        raise UnfoldError('the model has no flat faces')
    best = max(area, key=lambda a: sum(s for t, s in area if abs(t - a[0]) < TOL))[0]
    same = [(t, s) for t, s in area if abs(t - best) < TOL]
    return sum(t * s for t, s in same) / sum(s for _, s in same)


def thickness(solid):
    """the sheet's thickness in mm of a model, also of one that can't be unfolded; None when it has no flat faces."""
    try:
        return _thickness([_Face(f) for f in solid.faces()], solid)
    except UnfoldError:
        return None


def _inside(g):
    """a point well inside a flat face (never in one of its holes)."""
    return _spots(g)[0]


def _spots(g):
    """points well inside a flat face (never in one of its holes): the first is its most central one, the rest are spread over it."""
    from shapely.geometry import Point, Polygon
    x = np.cross(g.n, [1, 0, 0] if abs(g.n[0]) < .9 else [0, 1, 0]); x /= np.linalg.norm(x); y = np.cross(g.n, x)
    M = np.array([x, y]); ring = lambda w: [tuple(M @ (_v(p) - g.o)) for p in w.positions([i / 60 for i in range(60)])]
    try:
        poly = Polygon(ring(g.f.outer_wire()), [ring(w) for w in g.f.inner_wires()]).buffer(0); q = poly.representative_point()
        x0, y0, x1, y1 = poly.bounds; core = poly.buffer(-min(x1 - x0, y1 - y0) / 20)
        more = [(x0 + (x1 - x0) * a, y0 + (y1 - y0) * b) for a in (.13, .37, .61, .87) for b in (.17, .41, .67, .89)]
        return [g.o + u * x + v * y for u, v in [(q.x, q.y)] + [m for m in more if core.contains(Point(m))][:8]]
    except Exception:                                    # a face too thin to sample: its middle will do
        return [_v(g.f.center())]


# ---------------------------------------------------------------- the walk over one skin
def _walk(start, place, faces, near, t, k):
    """{face index: place} for every face joined smoothly to the start face, and [(point, face index)] where a flat face
    ends on something not square to it (a chamfer, a rounded edge, a slanted cut, a countersink)."""
    got = {start: place}; todo = [start]; slant = []
    while todo:
        i = todo.pop(0); f, pf = faces[i], got[i]
        for e in f.edges:
            q = _v(e.position_at(.5)); nf = f.normal(q)
            for j in near[e]:
                if j == i:
                    continue
                g = faces[j]
                c = float(np.dot(nf, g.normal(q)))
                if c < SMOOTH:
                    if abs(c) > .02 and f.kind == 'PLANE':
                        slant.append((pf(q)[0], j))
                    continue
                pg = _enter(f, pf, g, e, q, faces, t, k)
                if pg is None:                           # a small round on the edge of the sheet
                    slant.append((pf(q)[0], j)); continue
                if j not in got:
                    got[j] = pg; todo.append(j)
                elif np.linalg.norm(got[j](q)[0] - pg(q)[0]) > 10 * TOL:
                    raise UnfoldError(f'the sheet closes on itself near {_at(q)} (a tube or a welded box): it has no single blank')
    return got, slant


def _enter(f, pf, g, e, q, faces, t, k):
    """where face g lands, entered from face f over their smooth joint e; None when g is only a rounded edge."""
    q2, M = pf(q)
    if g.kind == 'PLANE':
        return _Flat(q, q2, M)
    if g.kind == 'CYLINDER':
        if f.same_cylinder(g):
            return pf
        pair = [h.r for h in faces if h.kind == 'CYLINDER' and h is not g and g.coaxial(h) and h.concave != g.concave
                and abs(abs(h.r - g.r) - t) < TOL and (h.r > g.r) == g.concave]
        if pair:
            a, b = _v(e.position_at(0)), _v(e.position_at(1)); run = b - a
            if e.geom_type.name != 'LINE' or np.linalg.norm(np.cross(run / np.linalg.norm(run), g.d)) > 1e-3:
                raise UnfoldError(f'the bend near {_at(q)} does not start on a straight line')
            d2 = M @ g.d; a3 = np.cross(g.normal(q), g.d); a3 /= np.linalg.norm(a3)
            if _side(g, a, b, a3) < 0:
                a3 = -a3
            ri = g.r if g.concave else g.r - t
            return _Bend(g, ri, q, q2, a3, d2, M @ a3, ri + k * t)
        if g.r < .99 * t:
            return None
        raise UnfoldError(f'the curved face near {_at(q)} is not a bend of even thickness')
    if g.kind in ('TORUS', 'SPHERE'):
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        s = BRepAdaptor_Surface(g.f.wrapped); r = s.Torus().MinorRadius() if g.kind == 'TORUS' else s.Sphere().Radius()
        if r < .99 * t:
            return None
    raise UnfoldError(f'the sheet is formed near {_at(q)} (a {g.kind.lower()} surface: an emboss, louver, extruded hole or '
                      'cone), and only straight bends can be unfolded')


def _side(g, a, b, a3):
    """+1 when face g lies on the a3 side of the line a-b on its cylinder, -1 on the other side."""
    from build123d import Vector
    vote = 0; h = min(.02, .05 / g.r)                    # a small step round the bend
    for s in (.1, .3, .5, .7, .9):
        p = a + s * (b - a); w = g._out(p); c = p - g.r * w
        for sg in (1, -1):
            vote += sg * bool(g.f.is_inside(Vector(*(c + g.r * (math.cos(h) * w + sg * math.sin(h) * a3))), 1e-4))
    # the CAD kernel can miss points next to a cylinder's own seam (a bend from a STEP file); the middle of the face tells then
    return vote or float(np.sign(g._out(_v(g.f.position_at(.5, .5))) @ a3))


# ---------------------------------------------------------------- laying a face flat
def _curve(e, place):
    """one edge laid flat: (build123d edge maker, sampled points). Lines and circles stay exact."""
    n = 2 if e.geom_type.name == 'LINE' and isinstance(place, _Flat) else max(9, min(400, int(e.length / .1) + 1))
    p = np.array([place(_v(q))[0] for q in e.positions([i / (n - 1) for i in range(n)])])
    run = p[-1] - p[0]; L = np.linalg.norm(run)
    if L > 1e-7 and np.abs((p - p[0]) @ np.array([-run[1], run[0]]) / L).max() < 2e-3:
        return 'line', p[[0, -1]], None
    c = _circle(p)
    if c is not None:
        return ('circle' if L < 1e-5 else 'arc'), p, c
    return 'spline', p, None


def _circle(p):
    """(centre x, y, radius) when the points lie on one circle, else None."""
    A = np.c_[2 * p, np.ones(len(p))]; x, *_ = np.linalg.lstsq(A, (p ** 2).sum(1), rcond=None)
    r2 = x[2] + x[0] ** 2 + x[1] ** 2
    if r2 <= 0 or r2 > 1e8:
        return None
    r = math.sqrt(r2)
    return (x[0], x[1], r) if np.abs(np.hypot(p[:, 0] - x[0], p[:, 1] - x[1]) - r).max() < 2e-3 else None


def _lay(g, place):
    """(build123d Face on the blank, shapely Polygon) of one face."""
    import build123d as b3
    from shapely.geometry import Polygon
    wires, rings = [], []
    for w in [g.f.outer_wire()] + list(g.f.inner_wires()):
        left = [_curve(e, place) for e in w.edges()]
        chain = [left.pop(0)]
        while left:                                      # end to end, whatever the edges' order and direction
            end = chain[-1][1][-1]
            i, flip = min(((i, fl) for i in range(len(left)) for fl in (0, 1)),
                          key=lambda c: np.linalg.norm(left[c[0]][1][-c[1]] - end))
            kind, p, c = left.pop(i); p = p[::-1] if flip else p
            if np.linalg.norm(p[0] - end) > 1e-2:
                if len(chain) == 1 and not chain[0][0].endswith('!'):       # the first edge may point the other way
                    k0, p0, c0 = chain[0]; chain[0] = (k0 + '!', p0[::-1], c0); left.insert(i, (kind, p, c)); continue
                raise UnfoldError(f'the outline of the face near {_at(_v(g.f.center()))} does not close')
            chain.append((kind, p, c))
        edges, ring = [], []
        for i, (kind, p, c) in enumerate(chain):
            p = p.copy(); p[0] = chain[i - 1][1][-1] if len(chain) > 1 else p[0]
            P = lambda q: (float(q[0]), float(q[1]), 0.0)
            kind = kind.rstrip('!')
            if kind == 'line':
                edges.append(b3.Edge.make_line(P(p[0]), P(p[-1])))
            elif kind == 'circle':
                edges.append(b3.Edge.make_circle(c[2], b3.Plane((c[0], c[1], 0))))
            elif kind == 'arc':
                edges.append(b3.Edge.make_three_point_arc(P(p[0]), P(p[len(p) // 2]), P(p[-1])))
            else:
                edges.append(b3.Edge.make_spline([P(q) for q in p[::max(1, len(p) // 24)][:-1]] + [P(p[-1])]))
            ring += [tuple(q) for q in p[:-1]]
        wires.append(b3.Wire(edges)); rings.append(ring)
    f = b3.Face(wires[0], wires[1:])
    if f.normal_at(None).Z < 0:
        f = -f
    return f, Polygon(rings[0], rings[1:]).buffer(0)


def _wide(region, w=WIDE):
    """the parts of a region wider than w (slivers from rounding drop out)."""
    r = region.buffer(-w / 2)
    return [] if r.is_empty else list(getattr(r, 'geoms', [r]))


# ---------------------------------------------------------------- unfold
def unfold(solid, k, text=()):
    """Unfolded blank and bends of a formed sheet metal solid; k: the K factor of the bend table, or a function that
    gives it for the model's thickness in mm (a K table row is picked by thickness). text: the boxes (low, high corner) round the
    part's engraved texts, whose letters are cut into the blank with the islands inside them. Raises UnfoldError."""
    from shapely.affinity import translate
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    sols = solid.solids()
    if len(sols) != 1:
        raise UnfoldError(f'the model has {len(sols)} solid bodies; a bent part is one')
    solid = sols[0]; faces = [_Face(f) for f in solid.faces()]
    near = {}
    for i, f in enumerate(faces):
        for e in f.edges:
            near.setdefault(e, []).append(i)
    t = _thickness(faces, solid)
    k = k(t) if callable(k) else k
    skins = [i for i, f in enumerate(faces) if f.t is not None and abs(f.t - t) < TOL]
    up = [i for i in skins if faces[i].n[2] > SMOOTH]
    if not up:
        raise UnfoldError("no flat part of the sheet faces up in the top view: turn the part (spec 'rotate') so that its main "
                          'face is level')
    big = max(faces[i].f.area for i in up)               # the main face; of equals, the lowest, then the leftmost
    base = min((i for i in up if faces[i].f.area > .99 * big), key=lambda i: tuple(np.round(faces[i].o[[2, 0, 1]], 2)))
    M = np.array([[1., 0, 0], [0, 1, 0]]); o = faces[base].o
    under = _under(faces, base, t)
    sides = [_walk(i, _Flat(o, o[:2], M), faces, near, t, k) for i in (base, under)]
    laid = [{i: _lay(faces[i], pl) for i, pl in got.items()} for got, _ in sides]
    polys = [unary_union([p.buffer(1e-4, join_style=2) for _, p in s.values()]) for s in laid]

    for s, whole in zip(laid, polys):
        extra = sum(p.area for _, p in s.values()) - whole.area
        if extra > WIDE * whole.length / 2 + 1e-3 * whole.area:
            raise UnfoldError('the blank would overlap itself')
    pockets = _pockets(sides, laid, polys, faces, t, text); whole = lambda p: Polygon(p.exterior)      # an opening with the islands in it
    _volume(solid, sides, faces, t, skins, sum(p.area * (t / 2 - d) + (whole(p).area - p.area) * t / 2 for _, d, _, p, *_ in pockets))
    lo = np.min([p.bounds[:2] for p in polys], axis=0)          # places are named from the blank's bottom-left corner
    warn, differ = _compare(sides, laid, polys, t, lo, [whole(p) for _, _, _, p, *_ in pockets])
    blank = _join(laid, polys, differ)
    bends = _bends(sides[0][0], faces, polys[0])
    c = blank.bounding_box().min; lo = np.array([c.X, c.Y])
    flat = _extrude(blank, -c.X, -c.Y, t)
    letters = {}
    for skin, d, f, p, box, pl in pockets:                               # cut from the face it is cut from: the blank's top is the top view's side
        flat = flat.cut(_extrude(f, -c.X, -c.Y, d, t - d if skin == 0 else 0.)).solids()[0]
        if box is not None:
            letters.setdefault(box, dict(near=skin == 0, polys=[], to=lambda q, pl=pl: pl(np.asarray(q, float))[0] - lo))['polys'].append(translate(whole(p), *-lo))
    for b in bends:
        b['p0'], b['p1'] = (tuple(round(float(x), 6) for x in np.asarray(p) - lo) for p in (b['p0'], b['p1']))
    rs = Counter(round(b['r'], 3) for b in bends)
    main = rs.most_common(1)[0][0] if rs else None              # the radius most bends have, as the model has it
    places = [(faces[i], pl, Polygon(laid[0][i][1].exterior), lo) for i, pl in sides[0][0].items() if isinstance(pl, _Flat)]
    return Unfolded(flat, bends, t, next((b['r'] for b in bends if round(b['r'], 3) == main), None), warn, places,
                    _moves(sides[0][0], laid[0], _walk(base, _Flat(o, o[:2], M), faces, near, t, k + .1)[0], faces, lo), letters)


def _moves(got, laid, other, faces, lo):
    """[(area on the blank, how far it moves from 0,0 when K changes, is it a bend)]: nan along what a bend itself stretches."""
    from shapely.affinity import translate
    box = {i: (np.array(laid[i][1].bounds), np.array(_lay(faces[i], other[i])[1].bounds)) for i in got}
    lo2 = np.min([b[:2] for _, b in box.values()], axis=0); lo1 = np.min([a[:2] for a, _ in box.values()], axis=0); out = []
    for i, (a, b) in box.items():
        d = (b - a).reshape(2, 2) - (lo2 - lo1); d = np.where(abs(d[0] - d[1]) < 1e-6, d[0], np.nan)
        out.append((translate(laid[i][1], *-lo), d, isinstance(got[i], _Bend)))
    return out


def _under(faces, base, t):
    """the face on the other side of the sheet from the base."""
    from build123d import Vector
    b = faces[base]
    for p in (q - t * b.n for q in _spots(b)):           # a pocket in the other skin may lie under any one point
        for i, g in enumerate(faces):
            if g.kind == 'PLANE' and np.dot(g.n, b.n) < -SMOOTH and abs(np.dot(g.o - p, b.n)) < TOL and g.f.is_inside(Vector(*p), TOL):
                return i
    raise UnfoldError('the main face has no matching face under it')


def _volume(solid, sides, faces, t, skins, pockets=0.):
    """the metal the walk covers must be the whole part: a sharp corner, an emboss or a welded-on piece is left out of it.
    pockets: what the metal under the pockets' floors adds to half a sheet over their openings."""
    est = pockets
    for got, _ in sides:
        for i in got:
            g = faces[i]
            est += g.f.area * t * (1 if g.kind == 'PLANE' else ((g.r + t / 2) if g.concave else (g.r - t / 2)) / g.r) / 2
    if abs(est - solid.volume) <= VOLUME * solid.volume:
        return
    seen = set(sides[0][0]) | set(sides[1][0])
    left = [faces[i] for i in skins if i not in seen and faces[i].f.area > 4 * t * t]
    where = f', first near {_at(_v(max(left, key=lambda g: g.f.area).f.center()))}' if left else ''
    raise UnfoldError(f'{abs(est - solid.volume) / solid.volume:.1%} of the metal is not reached over smooth bends{where}: a bend '
                      'modeled as a sharp corner, a formed or added feature, or uneven thickness')


def _pockets(sides, laid, polys, faces, t, text=()):
    """[(skin 0 or 1, depth, its floor laid on the blank as a build123d Face, as a shapely Polygon, the text box it is in or None, its
    face's place)] of every pocket and blind
    hole: an opening in one skin of a flat face, with square walls down to one flat floor inside the sheet. The blank carries
    it, cut from the face it is cut from, and the flat pattern sheet sizes it (DRAWING-RULES 81b). One round an island or with
    a hole at its edge is left to _compare, which lists it; only a letter (A, O, P) is cut with its islands."""
    import feat
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    skin = set(sides[0][0]) | set(sides[1][0]); out = []
    zones = unary_union([laid[s][i][1] for s in (0, 1) for i, pl in sides[s][0].items() if isinstance(pl, _Bend)])
    diff = polys[0].symmetric_difference(polys[1])
    for d in getattr(diff, 'geoms', [diff]):
        if d.is_empty or not _wide(d) or _wide(d.intersection(zones.buffer(-WIDE))) or _step(d, polys):
            continue
        q = d.representative_point(); s = 1 if polys[0].contains(q) else 0      # the skin with the opening
        for i, pl in sides[s][0].items():
            f = faces[i]
            if not isinstance(pl, _Flat) or not laid[s][i][1].convex_hull.contains(q):
                continue
            for j, g in enumerate(faces):
                if j in skin or g.kind != 'PLANE' or np.dot(g.n, f.n) < SMOOTH or not TOL < (depth := float(np.dot(f.o - g.o, f.n))) < t - TOL:
                    continue
                try:
                    face, floor = _lay(g, pl)
                except UnfoldError:
                    continue
                box = next((n for n, b in enumerate(text) if feat.in_box(g.f, b)), None); whole = Polygon(floor.exterior) if box is not None else floor
                if whole.buffer(.02).contains(d) and d.buffer(.02).contains(floor) and not whole.interiors and polys[1 - s].contains(d.buffer(.05)):      # full metal behind it and round it: no island, no hole at its edge
                    out.append((s, depth, face, floor, box, pl)); break
            else:
                continue
            break
    return out


def _compare(sides, laid, polys, t, lo, pockets=()):
    """(warnings where the two skins differ on a flat face, do they differ at all); UnfoldError where they differ in a bend or on both faces' edges.
    pockets: the openings the blank carries as pockets, which are no mismatch."""
    from shapely.ops import unary_union
    (_, sa), (_, sb) = sides
    for p, i in sa:
        if any(np.linalg.norm(p - q) < t for q, j in sb if j != i):      # one face cut through at a slant is seen below
            raise UnfoldError(f'edges are rounded or chamfered on both faces (first at {_at(p - lo)} on the flat): the blank size cannot be '
                              'read from the faces. Take the edge breaks off the model (DRAWING-RULES 19)')
    zones = unary_union([laid[s][i][1] for s in (0, 1) for i, pl in sides[s][0].items() if isinstance(pl, _Bend)])
    warn = []; differ = False
    for d in _wide(polys[0].symmetric_difference(polys[1])):
        differ = True
        c = d.convex_hull.centroid
        if _wide(d.intersection(zones.buffer(-WIDE))):
            raise UnfoldError(f'a cut through the bend at {_at(np.array([c.x, c.y]) - lo)} on the flat is not square to the sheet: its two faces give '
                              'different outlines')
        if _step(d, polys) or any(p.buffer(WIDE).contains(d) for p in pockets):
            continue
        warn.append('one face is cut back more than the other (a pocket or slanted edge) at '
                    f'{_at(np.array([c.x, c.y]) - lo)} on the flat; the blank keeps the full metal there')
    return warn, differ


def _step(d, polys, tol=.06):
    """is this difference between the two skins the ring of a counterbore or countersink: round, with a hole through both
    skins in its middle. The blank keeps the small hole and the drawing sizes the step (DRAWING-RULES 81), so it is no mismatch."""
    from shapely.geometry import Point
    if d.geom_type != 'Polygon' or len(d.interiors) != 1:
        return False
    c = np.array(d.interiors[0].centroid.coords[0])
    round_ = lambda ring: np.ptp(np.linalg.norm(np.asarray(ring.coords)[:, :2] - c, axis=1)) < tol
    return round_(d.exterior) and round_(d.interiors[0]) and not any(p.contains(Point(*c)) for p in polys)


def _join(laid, polys, both):
    """one face: the laid faces of the top skin (of both skins where they differ, so the blank keeps the most metal)."""
    from shapely.ops import unary_union
    fs = [f for s in laid[:2 if both else 1] for f, _ in s.values()]
    want = unary_union(polys).area if both else polys[0].area
    one = fs[0] if len(fs) == 1 else fs[0].fuse(*fs[1:], tol=1e-4).clean()
    got = one.faces()
    if len(got) != 1 or abs(got[0].area - want) > 1e-3 * want + .01:
        raise UnfoldError('the unfolded faces do not join into one blank')
    return got[0]


def _extrude(face, dx, dy, t, z=0.):
    import build123d as b3
    s = b3.extrude(face.moved(b3.Location((dx, dy, z))), t, dir=(0, 0, 1)).solids()
    return s[0]


def _bends(got, faces, blank):
    """the bend list from the top skin: one entry per press stroke, numbered left to right, then bottom to top."""
    from shapely.geometry import LineString
    raw = []
    for i, pl in got.items():
        if not isinstance(pl, _Bend):
            continue
        g = faces[i]; pts = [_v(p) for e in g.edges for p in e.positions([0, .25, .5, .75, 1])]
        s = [float(np.dot(p - pl.o3, g.d)) for p in pts]; th = max(pl.angle(p) for p in pts)
        raw.append(dict(pl=pl, s0=min(s), s1=max(s), th=th))
    out = []
    for b in raw:                                        # the ends of the bend line, at the middle of the bend zone
        pl = b['pl']; mid = pl.o2 + b['th'] / 2 * pl.rn * pl.a2
        p0, p1 = mid + b['s0'] * pl.d2, mid + b['s1'] * pl.d2
        if tuple(np.round(p1, 3)) < tuple(np.round(p0, 3)):
            p0, p1 = p1, p0
        out.append(dict(p0=p0, p1=p1, dir='UP' if pl.face.concave else 'DOWN', angle=round(math.degrees(b['th']), 6),
                        r=round(pl.ri, 6)))
    merged = []
    for b in sorted(out, key=lambda b: tuple(np.round(b['p0'], 3))):
        for m in merged:                                 # one line cut by a notch with no metal in it is one stroke
            d = (m['p1'] - m['p0']) / np.linalg.norm(m['p1'] - m['p0']); w = b['p0'] - m['p0']
            gap = LineString([tuple(m['p1']), tuple(b['p0'])])
            if (m['dir'] == b['dir'] and abs(m['angle'] - b['angle']) < .01 and abs(m['r'] - b['r']) < 1e-3 and abs(d[0] * w[1] - d[1] * w[0]) < TOL
                    and abs(d[0] * (b['p1'] - b['p0'])[1] - d[1] * (b['p1'] - b['p0'])[0]) < TOL
                    and (np.dot(b['p0'] - m['p1'], d) < TOL or gap.intersection(blank).length < TOL)):
                if np.dot(b['p1'] - m['p1'], d) > 0:
                    m['p1'] = b['p1']
                break
        else:
            merged.append(b)
    for b in merged:                                     # exactly square lines stay exactly square
        for a in (0, 1):
            if abs(b['p0'][a] - b['p1'][a]) < 1e-3:
                b['p1'][a] = b['p0'][a]
    kind = lambda b: 0 if b['p0'][0] == b['p1'][0] else 1 if b['p0'][1] == b['p1'][1] else 2
    merged.sort(key=lambda b: (kind(b), round(b['p0'][1 if kind(b) == 1 else 0], 2), round(b['p0'][0 if kind(b) == 1 else 1], 2)))
    return [dict(id=f'B{i}', p0=tuple(map(float, b['p0'])), p1=tuple(map(float, b['p1'])), dir=b['dir'], angle=b['angle'], r=b['r'])
            for i, b in enumerate(merged, 1)]
