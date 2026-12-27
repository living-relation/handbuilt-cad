"""The thread symbol (DRAWING-RULES 16b): a thread is drawn as thin and thick lines, never as teeth.

Practice from ISO 6410-1:1993, clauses 3.2.1 to 3.2.6 (free sample of the standard):
https://cdn.standards.iteh.ai/samples/12750/07f99becf07a454ab9fece84a0dce861/ISO-6410-1-1993.pdf
  side view and section   crests a thick line, roots a thin line; hatching runs to the crest line
  end view                roots a thin circle, about three quarters of it, open in the upper right
  end of the thread       a thick line that stops at the lines of the major diameter
  the gap between them    about the depth of the thread, but never under twice the thick line
An assembly drawing shows no thread lines in any view, unless a person turns them on (DRAWING-RULES 16e): a thread there is a plain outline.

`plain(solid)` finds modeled helical threads and gives the solid back with each one as a plain cylinder: the major diameter
outside, the minor diameter in a hole, chamfers kept. The hidden-line pass then never sees a tooth, and every view, dimension and
callout works on plain geometry. `register` keeps where the threads were; `of(shape)` finds them again in any moved copy, and
dwg.View draws the symbol. A bore the engineer gave a thread (spec 'threads') gets the same symbol.
The size is never printed from here: it stays in the callout, which the engineer gives (rule 21a).
"""
import math

import numpy as np

MIN_TURNS = 1.5          # a helix shorter than this is no thread (a cam slot, a drill point)
MAX_LEAD_DEG = 30.0      # steeper is a helical gear, a knurl or a flute
MIN_GAP = 1.0            # page mm between crest and root line: twice the 0.50 mm thick line
MIN_PAGE_R = 1.6         # a thread drawn smaller than this has no room for two lines: plain cylinder
SHOW = [True]            # which views get thread lines: True all; False none; a set of view names ('front', 'iso'): those. An assembly drawing sets it (DRAWING-RULES 16e)


class Thread:
    """one thread: a point on its axis, the axis, how far it runs along it (z0..z1), crest and root radius, inside or outside."""
    def __init__(self, o, a, z0, z1, rmin, rmax, internal, pitch=None, modeled=True):
        self.o, self.a = np.asarray(o, float), np.asarray(a, float) / np.linalg.norm(a)
        self.x, self.lines = None, []
        self.z0, self.z1, self.rmin, self.rmax, self.internal, self.pitch, self.modeled = z0, z1, rmin, rmax, internal, pitch, modeled

    def at(self, z):
        return self.o + self.a * z

    def moved(self, f):
        """the same thread after the rigid move f (point -> point)."""
        p, q = np.asarray(f(self.o), float), np.asarray(f(self.o + self.a), float)
        return Thread(p, q - p, self.z0, self.z1, self.rmin, self.rmax, self.internal, self.pitch, self.modeled)

    def row(self):
        """for the check report (mm)."""
        return dict(internal=self.internal, major=round(float(2 * self.rmax), 3), minor=round(float(2 * self.rmin), 3),
                    length=round(float(self.z1 - self.z0), 3), pitch=None if self.pitch is None else round(float(self.pitch), 3), modeled=self.modeled)


# ---------------------------------------------------------------- finding modeled threads
def _v(p):
    return np.array([p.X(), p.Y(), p.Z()])


def _helix(edge):
    """(axis point, axis, radius, lead, turns, z0, z1) when an edge is a helix, else None. The axis comes from the curve's own
    derivatives (tangent, curvature, torsion) and is then checked along the whole edge."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Line, GeomAbs_Circle, GeomAbs_Ellipse
    from OCP.gp import gp_Pnt, gp_Vec
    c = BRepAdaptor_Curve(edge)
    if c.GetType() in (GeomAbs_Line, GeomAbs_Circle, GeomAbs_Ellipse):
        return None
    f, l = c.FirstParameter(), c.LastParameter()
    ax = []
    for t in np.linspace(f, l, 9)[1:-1]:
        p, d1, d2, d3 = gp_Pnt(), gp_Vec(), gp_Vec(), gp_Vec()
        try:
            c.D3(float(t), p, d1, d2, d3)
        except Exception:
            return None
        p, d1, d2, d3 = _v(p), _v(d1), _v(d2), _v(d3)
        b = np.cross(d1, d2); nb, n1 = np.linalg.norm(b), np.linalg.norm(d1)
        if nb < 1e-12 or n1 < 1e-12:
            return None
        k, tau = nb / n1 ** 3, (b @ d3) / nb ** 2
        T, B = d1 / n1, b / nb
        w = tau * T + k * B
        ax.append((p + np.cross(B, T) * k / (k * k + tau * tau), w / np.linalg.norm(w)))
    a = np.mean([q[1] for q in ax], axis=0)
    if np.linalg.norm(a) < 0.9:
        return None
    a /= np.linalg.norm(a); o = np.mean([q[0] - a * (q[0] @ a) for q in ax], axis=0)
    P = np.array([_v(c.Value(float(t))) for t in np.linspace(f, l, 65)])
    n = max(65, int(_turn(P, o, a) * 24) + 1)
    if n > 65:
        P = np.array([_v(c.Value(float(t))) for t in np.linspace(f, l, min(n, 2000))])
    z = P @ a; q = P - o - np.outer(z, a); r = np.linalg.norm(q, axis=1); R = r.mean()
    if R < 1e-6 or np.ptp(r) > max(0.02 * R, 0.01):
        return None
    turns = _turn(P, o, a)
    if turns < 0.05 or np.ptp(z) < 1e-6:
        return None
    lead = np.ptp(z) / turns
    ang = _angles(P, o, a)
    if np.abs(z - np.polyval(np.polyfit(ang, z, 1), ang)).max() > 0.05 * lead:
        return None
    return o, a, R, lead, turns, z.min(), z.max()


def _angles(P, o, a):
    x = np.cross(a, [1, 0, 0] if abs(a[0]) < 0.9 else [0, 1, 0]); x /= np.linalg.norm(x); y = np.cross(a, x)
    q = P - o
    return np.unwrap(np.arctan2(q @ y, q @ x))


def _turn(P, o, a):
    return abs(np.ptp(_angles(P, o, a))) / (2 * math.pi)


def _groups(solid):
    """helical edges that share an axis and a lead: [dict(o, a, lead, edges [(radius, turns, z0, z1)])]."""
    out = []
    for e in solid.edges():
        h = _helix(e.wrapped)
        if h is None:
            continue
        o, a, R, lead, turns, z0, z1 = h
        for g in out:
            s = 1 if g['a'] @ a > 0 else -1
            d = o - g['o']; d = d - g['a'] * (d @ g['a'])
            if abs(g['a'] @ a) > 1 - 1e-4 and np.linalg.norm(d) < max(0.01 * R, 0.01) and abs(lead - g['lead']) < 0.05 * g['lead']:
                g['edges'].append((R, turns, z0, z1) if s > 0 else (R, turns, -z1, -z0)); break
        else:
            out.append(dict(o=o, a=a, lead=lead, edges=[(R, turns, z0, z1)]))
    return out


def _runs(edges, gap):
    """the edges split where the thread stops along the axis (a stud threaded at both ends has two runs)."""
    out = []
    for e in sorted(edges, key=lambda q: q[2]):
        if out and e[2] <= out[-1][1] + gap:
            out[-1][0].append(e); out[-1][1] = max(out[-1][1], e[3])
        else:
            out.append([[e], e[3]])
    return [q[0] for q in out]


def _inside(solid):
    """is the point inside the solid?"""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Pnt
    k = BRepClass3d_SolidClassifier(solid.wrapped)

    def f(p):
        k.Perform(gp_Pnt(*map(float, p)), 1e-6)
        return k.State() == TopAbs_IN
    return f


def _ring_pts(o, a, z, r, n=8):
    x = np.cross(a, [1, 0, 0] if abs(a[0]) < 0.9 else [0, 1, 0]); x /= np.linalg.norm(x); y = np.cross(a, x)
    return [o + a * z + r * (x * math.cos(t) + y * math.sin(t)) for t in np.arange(n) * 2 * math.pi / n + 0.1]


def find(solid):
    """the modeled threads of one solid."""
    out = []; inside = None
    for g in _groups(solid):
        for run in _runs(g['edges'], 1.5 * g['lead']):
            rmin, rmax = min(e[0] for e in run), max(e[0] for e in run); depth = rmax - rmin
            z0, z1 = min(e[2] for e in run), max(e[3] for e in run)
            by_r = {}
            for R, t, *_ in run:
                by_r[round(R, 2)] = by_r.get(round(R, 2), 0) + t
            if max(by_r.values()) < MIN_TURNS or depth < 0.02 * rmax or depth > 1.3 * g['lead'] or \
                    math.degrees(math.atan2(g['lead'], 2 * math.pi * rmin)) > MAX_LEAD_DEG:
                continue            # one radius only is the seam of a coil spring; steep is a gear or a flute
            inside = inside or _inside(solid)
            zs = z0 + (z1 - z0) * np.array([0.3, 0.5, 0.7]); eps = 0.05 * depth
            core = all(inside(p) for z in zs for p in _ring_pts(g['o'], g['a'], z, rmin - eps))
            wall = all(inside(p) for z in zs for p in _ring_pts(g['o'], g['a'], z, rmax + eps))
            if core == wall:        # neither a rod with grooves nor a hole with grooves
                continue
            out.append(_exact(solid, Thread(g['o'], g['a'], z0, z1, rmin, rmax, internal=wall, pitch=g['lead'])))
    return out


# ---------------------------------------------------------------- plain geometry in place of the teeth
def _extent(solid, t):
    """how far the thread runs, its fading ends included: every face that lies wholly in the ring between root and crest."""
    lead = t.pitch or 1.0; z0, z1 = t.z0, t.z1; eps = 0.02 * (t.rmax - t.rmin) + 1e-3
    from build123d import GeomType
    for f in solid.faces():
        if f.geom_type in (GeomType.PLANE, GeomType.CONE, GeomType.CYLINDER):
            continue                # a crest cylinder can run on into the plain shank: the flanks say where the thread ends
        P = np.array([tuple(e.position_at(k)) for e in f.edges() for k in np.linspace(0, 1, 9)]) - t.o
        z = P @ t.a; r = np.linalg.norm(P - np.outer(z, t.a), axis=1)
        if r.min() >= t.rmin - eps and r.max() <= t.rmax + eps and z.max() > t.z0 - lead and z.min() < t.z1 + lead:
            z0, z1 = min(z0, z.min()), max(z1, z.max())
    return z0, z1


def _exact(solid, t):
    """the thread with its axis and radii taken from the model's own cylinders: a helix is a fitted curve, a cylinder is exact."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from build123d import GeomType
    cyl = []
    for f in solid.faces():
        if f.geom_type == GeomType.CYLINDER:
            cy = BRepAdaptor_Surface(f.wrapped).Cylinder(); d = _v(cy.Axis().Direction()); q = _v(cy.Axis().Location()) - t.o
            if abs(d @ t.a) > 1 - 1e-5 and np.linalg.norm(q - t.a * (q @ t.a)) < 0.01 * t.rmax:
                cyl.append((cy.Radius(), d if d @ t.a > 0 else -d, _v(cy.Axis().Location()), _v(cy.Position().XDirection())))
    if cyl:
        r, a, q, x = min(cyl, key=lambda c: min(abs(c[0] - t.rmin), abs(c[0] - t.rmax)))
        if min(abs(r - t.rmin), abs(r - t.rmax)) < 0.02 * t.rmax:
            t.o, t.a, t.x = q + a * ((t.o - q) @ a), a, x      # x: where that cylinder's seam is, so the plain one's falls on it
    if t.x is None:                 # a maker's thread of spline faces has no cylinder of its own: the circles at its ends are exact
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.GeomAbs import GeomAbs_Circle
        best = None
        for e in solid.edges():
            c = BRepAdaptor_Curve(e.wrapped)
            if c.GetType() != GeomAbs_Circle:
                continue
            ci = c.Circle(); d = _v(ci.Axis().Direction()); q = _v(ci.Location()) - t.o; z = q @ t.a; off = np.linalg.norm(q - t.a * z)
            if abs(d @ t.a) > 1 - 1e-6 and off < 0.01 * t.rmax and t.z0 - 2 * (t.pitch or 1) < z < t.z1 + 2 * (t.pitch or 1) and \
                    0.5 * t.rmin < ci.Radius() < 2 * t.rmax and (best is None or off < best[0]):
                best = (off, d if d @ t.a > 0 else -d, _v(ci.Location()))
        if best:
            _, a, q = best
            z0 = (t.at(t.z0) - q) @ a; t.z0, t.z1 = z0, z0 + (t.z1 - t.z0); t.o, t.a = q, a
    near = lambda r: min((c[0] for c in cyl if abs(c[0] - r) < 0.01 * r), key=lambda x: abs(x - r), default=r)
    t.rmin, t.rmax = near(t.rmin), near(t.rmax)
    return t


def _flat_ends(solid, t, zs):
    """each end moved to the model's own flat face when it is within 0.02 mm of one."""
    from build123d import GeomType
    at = [float((np.array(tuple(f.center())) - t.o) @ t.a) for f in solid.faces()
          if f.geom_type == GeomType.PLANE and abs(np.array(tuple(f.normal_at())) @ t.a) > 1 - 1e-6]
    return [min((q for q in at if abs(q - z) < 0.02), key=lambda q: abs(q - z), default=float(z)) for z in zs]


def _cones(solid, t):
    """the chamfers on the thread's ends, as lines (r, z) -> (r, z) in the plane through the axis."""
    from build123d import GeomType
    out = []
    for f in solid.faces():
        if f.geom_type != GeomType.CONE:
            continue
        P = np.array([tuple(e.position_at(k)) for e in f.edges() for k in np.linspace(0, 1, 9)]) - t.o
        z = P @ t.a; r = np.linalg.norm(P - np.outer(z, t.a), axis=1)
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        co = BRepAdaptor_Surface(f.wrapped).Cone(); d = co.Axis().Direction(); q = _v(co.Axis().Location()) - t.o
        d = np.array([d.X(), d.Y(), d.Z()])
        if abs(d @ t.a) < 1 - 1e-6 or np.linalg.norm(q - t.a * (q @ t.a)) > 0.01 or np.ptp(z) < 1e-6:
            continue
        wide = 1 if (r - r.mean()) @ (z - z.mean()) > 0 else -1; k = wide * abs(math.tan(co.SemiAngle())); at = float(q @ t.a)
        ref = co.RefRadius(); line = [(ref + k * (y - at), float(y)) for y in (z.min(), z.max())]      # the cone's own numbers
        if min(p[0] for p in line) < t.rmax and max(p[0] for p in line) > t.rmin and z.max() > t.z0 - 1e-3 and z.min() < t.z1 + 1e-3:
            out.append(tuple(sorted(line)))
    return out


def _smooth(solid, t, ways=('cut_first', 'fill_first')):
    """(the solid with the thread as a plain cylinder, the thread with its full length). Two ways to get there; the second is for
    the threads the first can't take out."""
    from build123d import Axis, Face, Plane, Polyline, Wire, Vector, revolve
    from shapely.geometry import Polygon, box
    z0, z1 = _extent(solid, t); cones = _cones(solid, t)
    for (r0, za), (r1, zb) in cones:
        z0, z1 = min(z0, za, zb) if min(za, zb) < t.z0 + 1e-3 else z0, max(z1, za, zb) if max(za, zb) > t.z1 - 1e-3 else z1
    z0, z1 = _flat_ends(solid, t, (z0, z1)); depth = t.rmax - t.rmin
    k = _inside(solid); zs = z0 + (z1 - z0) * np.linspace(0.1, 0.9, 5)
    full = lambda r: all(k(p) for z in zs for p in _ring_pts(t.o, t.a, z, r))
    if t.internal:                 # the ring reaches into solid metal, well clear of the thread where there is room
        lo, hi = t.rmin, next((r for r in (1.3 * t.rmax, 1.15 * t.rmax) if full(r)), t.rmax + 0.1 * depth)
    else:
        lo, hi = next((r for r in (0.5 * t.rmin, 0.75 * t.rmin) if full(r)), t.rmin - 0.1 * depth), t.rmax
    room = box(lo - (0.02 if t.internal else 0), z0, hi + (0 if t.internal else 0.02), z1)          # everything in the thread's ring goes ...
    fill = box(lo, z0, hi, z1)                                                             # ... and comes back plain, chamfers cut
    mid = (hi if t.internal else lo, (z0 + z1) / 2)
    for (r0, za), (r1, zb) in cones:
        d = np.array([r1 - r0, zb - za]); d = d / np.linalg.norm(d); n = np.array([-d[1], d[0]])
        if n @ (np.array(mid) - (r0, za)) < 0:
            n = -n
        S = 10 * (z1 - z0 + hi); p, q = np.array([r0, za]) - d * S, np.array([r1, zb]) + d * S
        fill = fill.intersection(Polygon([p, q, q + n * S, p + n * S]))
    x = t.x if t.x is not None else np.cross(t.a, [1, 0, 0] if abs(t.a[0]) < 0.9 else [0, 1, 0]); pl = Plane(origin=tuple(t.o), x_dir=tuple(x), z_dir=tuple(np.cross(x, t.a)))
    ax = Axis(tuple(t.o), tuple(t.a))

    def ring(g):
        pts = [pl.from_local_coords(Vector(r, z, 0)) for r, z in list(g.exterior.coords)[:-1]]
        return revolve(Face(Wire(Polyline(*pts, close=True).edges())), axis=ax)
    vol = solid.volume

    def good(s):
        """the one valid body with no tooth left, or None. A crumb the kernel leaves beside it (under a millionth of the part) is dropped."""
        s = s.clean() if hasattr(s, 'clean') else s
        sols = [q for q in s.solids() if q.volume > 1e-6 * vol]
        if len(sols) != 1 or not sols[0].is_valid or not 0.5 < sols[0].volume / vol < 2 or any(_near_helix(e, t) for e in sols[0].edges()):
            return None
        return sols[0]

    def cut_first():               # everything in the thread's ring goes, then comes back plain
        return (solid - ring(room)) + ring(fill)

    def fill_first(past=False):
        """a maker's model (teeth of spline faces, no cylinder under them): the plain metal goes in over the teeth first, then the bore
        is drilled or the outside turned to size. No face of the new metal lies on a face of the teeth, which is where the kernel
        loses the body. `past`: the tool runs on past an open end, for the model whose end face the tool's own end can't lie on."""
        e = max(0.02, 0.25 * depth); open_ = lambda z, rs: past and not any(k(p) for r in rs for p in _ring_pts(t.o, t.a, z, r))
        if t.internal:             # a plug down to the axis, then the bore drilled
            rs = (0.3 * lo, 0.6 * lo, 0.95 * lo); plug = fill.union(box(0, z0, lo, z1)); a, b = 0, lo
        else:                      # a sleeve that stands proud of the crests, then turned down to them
            rs = (hi + 0.2 * e, hi + 0.8 * e); plug = box(lo, z0, hi + e, z1); a, b = hi, hi + e
        tool = plug.difference(fill).union(box(a, z0 - (e if open_(z0 - e, rs) else 0), b, z1 + (e if open_(z1 + e, rs) else 0)))
        s = solid + ring(plug)
        s = s.clean() if hasattr(s, 'clean') else s
        for g in getattr(tool, 'geoms', [tool]):
            if g.geom_type == 'Polygon' and g.area > 1e-9:
                s = s - ring(g)
        return s
    out = None
    for way in [f for w in ways for f in dict(cut_first=[cut_first], fill_first=[fill_first, lambda: fill_first(True)])[w]]:
        try:
            out = good(way())
        except Exception:
            out = None
        if out is not None:
            break
    if out is None:
        raise ValueError('the plain solid is not one valid body')
    return out, Thread(t.o, t.a, z0, z1, t.rmin, t.rmax, t.internal, t.pitch)


def _near_helix(e, t):
    h = _helix(e.wrapped)
    return h is not None and abs(abs(h[1] @ t.a) - 1) < 1e-3 and t.rmin - 0.1 < h[2] < t.rmax + 0.1 and h[4] > 0.5 and h[5] < t.z1 and h[6] > t.z0


def plain(shape, name=''):
    """(shape with every modeled thread as a plain cylinder, [Thread], [what stayed as modeled]). The same shape comes back when it
    has none. A thread the CAD kernel can't take out stays as modeled and is said so: never a lost solid."""
    from build123d import Compound
    sols = shape.solids(); new = []; threads = []; left = []; changed = False
    for s in sols:
        mine = []
        for t in find(s):
            try:
                s, t = _smooth(s, t); mine.append(t); changed = True
            except Exception as e:
                left.append(dict(t.row(), why=str(e) or type(e).__name__))
                print(f"WARNING: {name}: a modeled thread ⌀{2 * t.rmax:.2f} could not be drawn as the thread symbol and stays as modeled ({e}): "
                      "model it as a plain cylinder or hole (DRAWING-RULES 16b)")
        new.append(s); register(s, mine); threads += mine
    if not changed:
        return shape, threads, left
    return (new[0] if len(new) == 1 else Compound(children=new)), threads, left


# ---------------------------------------------------------------- where the threads of a drawing are
_KNOWN = []      # [(shape, [Thread])]: solids of this drawing with threads, in the place they had when they were registered


def forget():
    _KNOWN.clear(); SHOW[0] = True


def known():
    return list(_KNOWN)


def keep(entries):
    """threads found in an earlier build of the same file, known again."""
    _KNOWN.extend(e for e in entries if not any(e is k for k in _KNOWN))


def _trsf(shape, back):
    """point -> point: from the registered place `back` to where `shape` is now."""
    t = shape.wrapped.Location().Transformation().Multiplied(back.wrapped.Location().Transformation().Inverted())

    def f(p):
        from OCP.gp import gp_Pnt
        return _v(gp_Pnt(*map(float, p)).Transformed(t))
    return f


def register(solid, threads):
    """keep the threads of one solid; every moved copy of it is found again by `of`."""
    if threads:
        _KNOWN.append((solid, list(threads)))
        for t in threads:
            t.lines = [z for z, out in ((t.z0, -1), (t.z1, 1)) if _line_end(solid, t, z, out)]


def of(shape):
    """the threads of every solid in the shape, where they are now."""
    if not _KNOWN:
        return []
    out = []
    for s in shape.solids():
        for back, ts in _KNOWN:
            if s.wrapped.IsPartner(back.wrapped):
                f = _trsf(s, back)
                for t in ts:
                    q = t.moved(f); q.lines = t.lines; out.append(q)
    return out


def swapped(spec, keys=('items', 'stage_items')):
    """the spec with every shape that has modeled threads swapped for its plain one, wherever the spec names that shape: BOM rows,
    exploded views, install steps, context. (new spec, [Thread], [what stayed as modeled])"""
    done = []; new = {}; threads = []; left = []

    def one(s, name=''):
        if id(s) in new:
            return new[id(s)][0]
        for o, p in done:
            if s.wrapped.IsPartner(o.wrapped):
                from build123d import Location
                q = s if p is o else p.moved(Location(s.wrapped.Location().Transformation().Multiplied(o.wrapped.Location().Transformation().Inverted())))
                break
        else:
            q, t, l = plain(s, name); done.append((s, q)); threads.extend(t); left.extend(l)
        new[id(s)] = (q, s)
        return q

    def step(st):
        out = dict(st, custom=[(i, one(s), *v) for i, s, *v in st['custom']]) if st.get('custom') else st
        return out
    out = dict(spec)
    for k in keys:
        if spec.get(k):
            out[k] = [dict(it, shapes=[one(s, f"item {it.get('item')}") for s in it['shapes']]) if it.get('shapes') else it for it in spec[k]]
    for k in ('context', 'stage_context'):
        if spec.get(k):
            out[k] = [one(s) if hasattr(s, 'wrapped') else s for s in spec[k]]
    if spec.get('exploded'):
        out['exploded'] = step(spec['exploded'])
    if spec.get('stage_sheets'):
        out['stage_sheets'] = [[step(st) for st in g] for g in spec['stage_sheets']]
    return out, threads, left


def _line_end(solid, t, z, out):
    """does the full thread stop here on a plain shank, or in a bore that runs on? A shoulder, a flat face or the bore's floor has
    an edge of its own already."""
    k = _inside(solid); d = 0.05 * (t.rmax - t.rmin); z = z + out * max(0.02, d)
    at = lambda r: [k(p) for p in _ring_pts(t.o, t.a, z, r)]
    if t.internal:
        return all(at(t.rmin + d)) and not any(at(t.rmin - d))
    return all(at(t.rmax - d)) and not any(at(t.rmax + d))


def major_mm(name):
    """the major diameter a thread's name says: M4x0.7, 1/4-20, 1 1/2-6, #10-32, 10-32, .250-28. None when it can't be read."""
    import re
    s = str(name or '').upper()
    if m := re.search(r'\bM\s*(\d+(?:\.\d+)?)', s):
        return float(m[1])
    if m := re.search(r'(?:(\d+)[\s-]+)?(\d+)/(\d+)\s*-\s*\d', s):
        return (float(m[1] or 0) + float(m[2]) / float(m[3])) * 25.4
    if m := re.search(r'(?<![\d.])(\d*\.\d+)\s*-\s*\d', s):
        return float(m[1]) * 25.4
    if m := re.search(r'#?\b(\d{1,2})\s*-\s*\d\d', s):         # the number sizes: 0.060 in plus 0.013 in a number (ASME B1.1 series, as every tap chart lists)
        return (0.060 + 0.013 * int(m[1])) * 25.4
    return None


def given(base, d, z0, z1, bore_r, name):
    """a Thread for a plain bore the engineer gave a thread by name; None when its major diameter can't be read or fits no thread."""
    D = major_mm(name)
    if D is None or not bore_r * 1.01 < D / 2 < bore_r * 1.8 or z1 - z0 < 1e-3:
        return None
    return Thread(base, d, z0, z1, bore_r, D / 2, True, modeled=False)


# ---------------------------------------------------------------- the symbol in one view
def _root(t, scale):
    """(crest radius, root radius as drawn) or None when the thread is too small on the page for two lines."""
    rc, rr = (t.rmin, t.rmax) if t.internal else (t.rmax, t.rmin)
    if rc * scale < MIN_PAGE_R:
        return None
    gap = max(abs(rc - rr), MIN_GAP / scale)
    return rc, (rc + gap if t.internal else max(rc - gap, 0.4 * rc))


def _pieces(pts, seen, n):
    """[(polyline, visible)] along pts(k), k 0..1, cut where `seen` changes; each cut found to a hundredth of a step."""
    ks = np.linspace(0, 1, n); st = [seen(pts(k)) for k in ks]; cuts = [0.0]; vis = [st[0]]
    for i in range(n - 1):
        if st[i] != st[i + 1]:
            a, b = ks[i], ks[i + 1]
            for _ in range(10):
                m = (a + b) / 2
                if seen(pts(m)) == st[i]: a = m
                else: b = m
            cuts.append((a + b) / 2); vis.append(st[i + 1])
    cuts.append(1.0)
    return [([pts(k) for k in np.linspace(a, b, max(2, int((b - a) * n) + 1))], v) for a, b, v in zip(cuts, cuts[1:], vis) if b - a > 1e-6]


def show(want):
    """An assembly drawing's choice (spec['cosmetic_threads']): nothing or False = no thread lines in any view; True = every view;
    a view name or a list of them ('front', 'top', 'right', 'iso') = those views only."""
    SHOW[0] = bool(want) if want is None or isinstance(want, bool) else frozenset([want] if isinstance(want, str) else map(str, want))


def shown(view):
    return SHOW[0] is True or (SHOW[0] is not False and str(view.view) in SHOW[0])


def symbol(view, scale=None):
    """([(view-plane polyline, line style)], [(centre, r0, r1)]): the lines of every thread in a view, and the rings on whose circles
    nothing else is drawn (a chamfer's circle in an end view)."""
    scale = scale or view.scale; out = []; rings = []
    if not view.threads or view.mode == 'shaded' or not shown(view):
        return out, rings
    c, r, u = view.c, view.r, view.u; uv = lambda p: np.array([p @ r, p @ u])
    hidden = {'hlv': 'hid', 'wire': 'thin'}.get(view.mode)

    def add(pieces, sty):
        for p, v in pieces:
            if v is None:
                continue
            s = sty if v else hidden
            if s:
                out.append((np.array(p), s))
    for t in view.threads:
        rr = _root(t, scale)
        if rr is None:
            continue
        rc, rr = rr; e = 0.02 * t.rmax + 0.01; along = t.a @ c
        if abs(along) > 1 - 1e-4:                                        # end view: three quarters of a thin circle, open upper right
            o = uv(t.o); top = max(t.at(t.z0) @ c, t.at(t.z1) @ c)
            seen = lambda q: _seen(view, q, top + e)
            arc = lambda k: o + rr * np.array([math.cos(math.radians(95 + 270 * k)), math.sin(math.radians(95 + 270 * k))])
            ps = _pieces(arc, seen, 73)
            add(ps, 'thin')
            if any(v for _, v in ps):
                rings.append((o, *sorted((rc + e * (1 if t.internal else -1), 1.6 * t.rmax if t.internal else 0.75 * t.rmin))))
        elif abs(along) < 1e-3:                                          # side view or section
            n = np.cross(t.a, c); h0 = t.o @ c
            deep = 0.2 * t.rmin if t.internal else t.rmax
            seen = lambda q: _seen(view, q, h0 + deep + e)
            for s in (-1, 1):
                add(_pieces(lambda k: uv(t.at(t.z0 + (t.z1 - t.z0) * k) + n * s * rr), seen, 61), 'thin')
            for z in t.lines:
                add(_pieces(lambda k: uv(t.at(z) + n * t.rmax * (2 * k - 1)), seen, 21), 'vis')
    return out, rings


def _seen(view, q, top):
    """True: nothing nearer than `top` toward the viewer; False: something hides it; None: no part there at all."""
    h = view.near(q)
    return None if h is None else h <= top


def covered(poly, rings):
    """is this view-plane line a circle inside one of the rings (a chamfer's circle, left out in an end view)?"""
    P = np.asarray(poly, float)
    return len(P) > 4 and any(np.ptp(d := np.linalg.norm(P - o, axis=1)) < 0.02 * max(d.mean(), 1e-9) and a < d.mean() < b for o, a, b in rings)
