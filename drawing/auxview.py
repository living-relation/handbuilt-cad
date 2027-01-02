"""Auxiliary views: the holes that no front, top or right view looks straight at (DRAWING-RULES 21c, 49).

A size goes only in a view where the feature is parallel to the screen (the owner, 2026-12-24), so each face with such holes in
it gets its own view, square to the face: VIEW A-A, with a viewing line and two arrows A along the face in the parent view
(SOLIDWORKS' style; the owner, 2027-01-02). When the two are on different sheets, each names the other's sheet and zone. It works the way Fusion, SolidWorks,
Inventor and Onshape make one: projected square off the edge the face shows as in a standard view (the parent), lined up with it, turned
with it, at the parent's scale. Like every projected view it shows all the visible edges of the whole part, not the face alone. It holds the hole callouts (the same as a straight hole's,
part.hole_callouts) and the hole places, ordinates from the face's bottom-left corner; the parent gets the angle of the face.

No room lined up: the view moves, still turned as it would be there, so it needs no turning note. No room on the sheet: part._make_part
adds a sheet for it. No view can show the holes (something is in front of them): a section through the hole sizes it. What is
still left is listed as `angled_hole_not_called_out`; it never goes on the oval a standard view shows.

A hole that goes into its face at an angle (or into a round one) gets a view along its own centre line instead (the owner, 2027-01-02),
with its diameter and its depth on that centre line. The place where the centre line meets the face, and the angle between the two,
go in the standard views that show them (leaning, _lean_angle).

Engraved or raised text in a face no main view looks straight at (spec `engraved`, DRAWING-RULES 50d) gets the same view: its callout, and the line it stands on.

Spec: `aux_at` {'A': (x, y)} places a view (page centre), `aux_scale` sets their scale (one, or {'A': '2:1'}), `aux_views: False` leaves them off a
sheet (True on an extra sheet puts them there), `hole_text` {('ANGLED', dia): text or 'skip'} words one callout by hand.
"""
import math
import re

import numpy as np

import dwg
import feat
import lettering
from dwg import PH, PW, STD_SCALES, TH, View, basis, centermark, leader, on_visible, scale_str, Sheet

LETTERS = 'ABCDEFGHJKLMNPRSTUVWXYZ'      # no I, O, Q: they read as digits
MIN_HOLE = 2.5                            # page mm: a hole drawn smaller than this can't be read, so the view goes up in scale
ALIKE = 3                                 # more directions than this with the very same callouts share one view, and its callout counts them all
ARROW_ROOM = 11.0                         # page mm between the face and its view, for the viewing line and its arrows
FAR_TIP = 15.0                            # page mm: arrows farther than this from the face or hole are listed (agent pick)
ORD_AT = 9.0                              # page mm from the part's outline to the ordinate values
VIEW_GAP = 6.0                            # page mm kept clear round the view and its callouts
LOC_H = 2.5                               # text height of SEE SHEET 2, ZONE C4
LABEL_GAP = 3.0                           # page mm from the view down to its own label
LABEL_ROOM = 12.0                         # page mm kept clear round that label, so it never reads as another view's


def used_labels(specs):
    """the letters sections and details already carry, on every sheet."""
    out = set()
    for sp in specs:
        out |= {str(d.get('label', '')).upper() for d in sp.get('details') or []}
        out |= set(str((sp.get('section') or {}).get('label', '')).upper().replace('-', ''))
    return out


def directions(solid):
    """the directions not along X, Y or Z that have a full round hole (or a countersink with no bore) along them, one way each."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepTools import BRepTools
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
    bores = []
    for f in solid.faces():
        a = BRepAdaptor_Surface(f.wrapped); t = a.GetType()
        if t not in (GeomAbs_Cylinder, GeomAbs_Cone):
            continue
        s = a.Cylinder() if t == GeomAbs_Cylinder else a.Cone()
        ax = s.Axis(); d = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
        if feat.axname(d) is not None:
            continue
        if next(x for x in d[::-1] if abs(x) > 1e-6) < 0:
            d = -d
        loc = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()]); base = loc - (loc @ d) * d
        pc = f.position_at(.5, .5); n = np.array(tuple(f.normal_at(pc))); rad = np.array(tuple(pc)) - base; rad -= (rad @ d) * d
        if n @ rad >= 0:                                 # the outside of a boss or a tube
            continue
        u0, u1, _, _ = BRepTools.UVBounds_s(f.wrapped)
        r = round(s.Radius(), 3) if t == GeomAbs_Cylinder else None
        b = next((b for b in bores if b['r'] == r and b['d'] @ d > 1 - 1e-7 and np.linalg.norm(b['base'] - base) < .01), None)
        if b is None:
            bores.append(dict(d=d, base=base, r=r, span=u1 - u0))
        else:
            b['span'] += u1 - u0
    out = []
    for b in bores:
        if b['span'] > 2 * math.pi - .05 and not any(abs(q @ b['d']) > math.cos(math.radians(.5)) for q in out):
            out.append(b['d'])
    return out


_last = []


class _Frame:
    """the part turned so direction d points along +Z: its top view is the view straight down the holes from d's side."""

    def __init__(self, solid, d):
        from build123d import Plane
        self.c, self.r, self.u = basis(d, (0, 0, 1) if abs(d[2]) < .7 else (0, math.copysign(1, d[2]), 0))      # any turn will do: _turn() lays it out on the page
        self.solid = Plane(origin=(0, 0, 0), x_dir=tuple(self.r), z_dir=tuple(self.c)).to_local_coords(solid)

    def back(self, p):
        p = np.asarray(p, float)
        return p[..., :1] * self.r + p[..., 1:2] * self.u + p[..., 2:3] * self.c


def holes(solid):
    """[(frame, [hole, ...])]: every hole not along X, Y or Z, once, in the frame of the side it is best seen from: a blind hole's open
    side; for the through holes of one direction the side with the most counterbores and countersinks, else the upper one."""
    import part
    if _last and _last[0] is solid:                      # asked for once per sheet and once for the whole drawing
        return _last[1]
    out = []
    for d in directions(solid):
        f = _Frame(solid, d); hs = [h for h in feat.analyze(f.solid, broken=True)[0] if h['axis'] == 'Z']
        n = 0
        for h in hs:
            if h['through']:
                bores, sinks, _ = part._hole_steps(h)
                n += sum(1 if q[0] else -1 for q in bores + sinks)
                n += sum(1 if a + b > h['lo'] + h['hi'] else -1 for a, b in h['broken'].values())
        up = lambda h: n >= 0 if h['through'] else h['open_hi']
        for side in (True, False):
            mine = {h['id'] for h in hs if up(h) == side}
            if mine:
                g = f if side else _Frame(solid, -d)
                out.append((g, [h for h in (hs if side else feat.analyze(g.solid, broken=True)[0]) if h['axis'] == 'Z' and h['id'] in mine]))
    _last[:] = [solid, out]
    return out


def texts(solid, spec, have=()):
    """[(frame, inst)]: each engraved or raised text in a face no standard view looks straight at, as one more thing a view square to that face calls out. Its
    'hole' stands for the letters: where they are and what they are told apart by. have: frames of other views, used again when they look the same way."""
    out = []; frames = list(have)
    for k, row in enumerate(lettering.rows(spec)):
        got = feat.text_faces(solid, row['box'])
        if got is None or got['axis'] is not None:
            continue
        f = next((g for g in frames if g.c @ got['n'] > 1 - 1e-7), None)
        if f is None:
            f = _Frame(solid, got['n']); frames.append(f)
        v = lettering.facing(got); z = got['lo'] if got['raised'] else got['hi']
        put = lambda q: np.array([(v.r * q[0] + v.u * q[1]) @ f.r, (v.r * q[0] + v.u * q[1]) @ f.u])
        rim = np.array([[p @ f.r, p @ f.u, p @ f.c] for q in got['flats'] for e in q.edges() for p in (np.array(tuple(e.position_at(t))) for t in (0, .25, .5, .75, 1))])
        lo, hi = rim[:, :2].min(0), rim[:, :2].max(0); c = np.array([*(lo + hi) / 2, z])
        out.append((f, dict(frame=f, c=c, r=(hi - lo).min() / 2, rmax=np.linalg.norm(hi - lo) / 2, rim=rim, line=np.array([put(q) for q in lettering.line(solid, row, v)]),
                            row=row, got=got, face=v, hole=dict(id=('TEXT', k), base=np.array([c[0], c[1], 0.]), d=np.array([0., 0., 1.]), hi=z, text=True))))
    return out


def _mouth(i):
    """the points round what a view looks straight into, in its frame: the mouth of a hole, or the letters of a text."""
    return i['rim'] if 'rim' in i else feat.mouth(i['hole'], True)[0]


def _tip(i, at, s):
    """(where a callout's leader meets it, the radius it stops at), on the page: a hole's rim, or the outermost letter on side s."""
    if 'rim' not in i:
        return at(i['c']), None
    P = np.array([at(q) for q in i['rim']]); return P[np.argmax(P @ np.array([s, .3]))], 0.0


def _on_flat(spec, h):
    """is this a sheet metal hole that the flat pattern sheet sizes and places, where it is round (rule 81)?"""
    return h['id'] in ((spec.get('sheet_metal') or {}).get('_told') or ())


def _count(text, n):
    return f"{n}X {text}" if n > 1 and not re.match(r'\d+X ', text) else text


def _whole(v, pts):
    """is this mouth (model points) drawn whole in visible lines in view v?"""
    return len(pts) > 0 and all(on_visible(v, v.P(p)) for p in pts[::max(1, len(pts) // 24)])


def _face(f, h):
    """the outline of the flat face this hole goes square into, in the frame's (x, y), or None."""
    from build123d import GeomType
    from shapely.geometry import Point, Polygon
    from sheetmetal import _outline
    if not h.get('text') and not feat.mouth(h, True)[1]:
        return None
    for q in f.solid.faces():
        if q.geom_type != GeomType.PLANE or q.normal_at().Z < 1 - 1e-6 or abs(q.center().Z - h['hi']) > .02:
            continue
        p = Polygon(_outline(q.outer_wire())).buffer(0)
        if p.buffer(.01).contains(Point(*h['base'][:2])):
            return p
    return None


def _turn(f, v):
    """(M, n): M takes the frame's (x, y) to page directions, as the view projected square off this face in parent view v; n is
    the page direction the face looks in. Away from the parent on the page is away from the parent's viewer on the part."""
    if v is None:
        return np.eye(2), np.array([0., 1.])
    n = np.array([f.c @ v.r, f.c @ v.u]); n = n / np.linalg.norm(n)
    deep = -v.c + (v.c @ f.c) * f.c; deep = deep / np.linalg.norm(deep); along = np.cross(deep, f.c)      # along x deep = f.c
    t = np.array([n[1], -n[0]])                          # along on the page: t x n is counterclockwise
    M = np.outer(t, [along @ f.r, along @ f.u]) + np.outer(n, [deep @ f.r, deep @ f.u])
    return M, n


def _outline(view):
    """the area the whole part covers in this view, in the view's own plane."""
    from shapely.geometry import LineString, MultiPoint
    from shapely.ops import polygonize, unary_union
    ls = [np.asarray(p)[:, :2] for p in view.vis + view.tan if len(p) > 1]
    got = unary_union([*polygonize(unary_union([LineString(p) for p in ls]))]); full = MultiPoint(np.vstack(ls)).convex_hull
    return got if np.allclose(got.bounds or (0,) * 4, full.bounds, atol=.1) else full      # an outline with a gap in it: the room round all of it


class _Aux:
    """one auxiliary view before it is placed: what it shows, and its lines."""

    def __init__(self, f, groups, insts, std, spec=None):
        from shapely.geometry import box
        from shapely.ops import unary_union
        self.f = f; self.groups = groups; self.parent = next(iter(_lean(std, f.c)), None)
        self.M, self.n = _turn(f, self.parent)
        self.edge_on = self.parent is not None and abs(f.c @ self.parent.c) < 1e-3
        mine = [i for i in insts if i['frame'] is f]
        faces = [_face(f, i['hole']) for i in mine]; self.flat = all(faces)
        r = max(i['rmax'] for i in mine)
        self.area = unary_union(faces) if self.flat else unary_union([box(*(i['c'][:2] - 2 * r), *(i['c'][:2] + 2 * r)) for i in mine]).envelope
        b = np.array(self.area.bounds); self.mid = (b[:2] + b[2:]) / 2
        self.z = mine[0]['hole']['hi']
        self.view = View(f.solid, 'top', 1.0, defl=.01, threads=self._threads(f, [i['hole'] for i in mine if 'rim' not in i], spec or {}))
        self.body = _outline(self.view)
        self.seen = [i for i in mine if _whole(self.view, _mouth(i))]
        # the page angle of the face's own up and across, whichever is the more level: its ordinates run along these
        t = math.degrees(math.atan2(self.n[1], self.n[0])) % 90; self.phi = t - 90 if t > 45 else t

    @staticmethod
    def _threads(f, holes, spec):
        """the threads of the holes this view looks into: modeled ones, and those the engineer gave (DRAWING-RULES 16b)."""
        import part
        import threads as TH
        return [t for t in TH.of(f.solid) if t.modeled and abs(t.a[2]) > 1 - 1e-4] + part.bore_threads(holes, spec, f.back, True)

    def at(self, sc):
        """frame (x, y) -> page mm round the view's own centre."""
        return lambda q: self.M @ (np.asarray(q, float)[:2] - self.mid) * sc

    def world(self):
        return self.f.back(np.array([*self.mid, self.z]))

    def draw(self, sc, label, s0, side, ords, seen_from=None):
        """the view on a sheet of its own round (0, 0), or None when a callout finds no room beside it."""
        import part
        from shapely.affinity import affine_transform
        from shapely.geometry import box
        at = self.at(sc); tmp = Sheet()
        for p, sty in self.view.lines(sc):
            if len(p) > 1:
                tmp.pl([at(c) for c in p], sty)
        for i in self.seen:
            if 'rim' in i:                                # the line the text stands on, a little past its last letter (DRAWING-RULES 50d)
                a, b = (at(q) for q in i['line']); tmp.line(a, b + (b - a) / np.linalg.norm(b - a) * dwg.EXT_OVER, 'dim')
            else:
                centermark(tmp, at(i['c']), i['r'] * sc)
        if ords and self.flat:
            with dwg.placed(view=label):
                self._ordinates(tmp, sc)
        (a, b), (c, d) = self.M * sc; e = -self.M @ self.mid * sc
        body = affine_transform(self.body, [a, b, c, d, *e])
        rows = []
        for t, ii in self.groups:
            mine = [i for i in ii if any(i is q for q in self.seen)]
            if mine:
                rows.append((_count(t, len(ii)), mine))
        if not _say(tmp, rows, self.seen, at, sc, body, side):
            return None
        # the label stands right above what the view draws there, in the middle of the part (ISO 128-3, 4.1): a turned view's corners do not lift it
        text = f'VIEW {label}-{label}' + (f' ({scale_str(sc)})' if abs(sc - s0) > 1e-9 else ''); x0, _, x1, _ = body.bounds; xm = (x0 + x1) / 2
        w = max(dwg._tw(text, dwg.CAPTION_H, True), dwg._tw(seen_from or '', LOC_H)) / 2 + 1; strip = box(xm - w, -1e4, xm + w, 1e4)
        y1 = max(q.bounds[3] for g in part._obstacles(tmp) + [body] if not (q := g.intersection(strip)).is_empty) + LABEL_GAP
        if seen_from:                                    # the viewing line is on another sheet (DRAWING-RULES 21c)
            tmp.txt(xm, y1, seen_from, h=LOC_H, va='bottom'); y1 += LOC_H * 1.3 + 1.2
        tmp.txt(xm, y1, text, h=dwg.CAPTION_H, bold=True, va='bottom')
        tmp.said = [t for t, _ in rows]; tmp.part = lambda p: affine_transform(body, [1, 0, 0, 1, *p])
        return tmp

    @staticmethod
    def _placed(i, lay):
        """the points that place it: a hole's centre, a text's line by its first end (both ends when it runs at an angle)."""
        if 'rim' not in i:
            return [i['c']]
        d = lay(i['line'][1]) - lay(i['line'][0]); return list(i['line'][:1 if abs(d).min() < 1e-3 else 2])

    def _ordinates(self, tmp, sc):
        """hole places from the face's bottom-left corner, square to the face (no minus signs, DRAWING-RULES 65)."""
        from dwg import dlen, near_same, ordinate
        from shapely.geometry import LineString
        w = math.radians(self.phi); R = np.array([[math.cos(w), -math.sin(w)], [math.sin(w), math.cos(w)]])      # the face's level frame -> page
        lay = lambda q: R.T @ self.at(1.0)(q)
        rim = np.array([lay(q) for g in getattr(self.area, 'geoms', [self.area]) for q in g.exterior.coords]); lo = rim.min(0)
        full = np.array([lay(q) for g in getattr(self.body, 'geoms', [self.body]) for q in g.exterior.coords]); ends = full.min(0), full.max(0)      # the values stand off the whole part
        drawn = _Hits([LineString([lay(q) for q in p]) for p in self.view.vis if len(p) > 1])
        loc = Sheet(); C = np.array([lay(q) for i in self.seen for q in self._placed(i, lay)])
        for k, axis in ((0, 'x'), (1, 'y')):
            pts, vals, mid, seen = [], [], set(), []; off = lambda s: ends[s > 0][1 - k] + s * ORD_AT / sc
            for v in [lo[k]] + near_same(C[:, k]):
                on = rim[np.abs(rim[:, k] - v) < .01] if v == lo[k] else C[np.abs(C[:, k] - v) < .01]
                p = {s: np.insert([v], 1 - k, (on[:, 1 - k] * s).max() * s) for s in (-1, 1)}      # the first feature from the value's side (rule 62b)
                with dwg.placed(axis=axis.upper()):
                    t = dlen(v - lo[k], kind='distance')
                if t not in seen:
                    if v != lo[k]:
                        mid.add(len(pts))      # on the nearest hole's centre; the count says how many holes share the place (rules 62a, 62b)
                    pts.append(p); seen.append(t); vals.append(t if v == lo[k] else dwg.counted(len(on), t))
            s = min((-1, 1), key=lambda s: sum(drawn.count(LineString([p[s], np.insert([p[s][k]], 1 - k, off(s))])) for p in pts[1:]))
            ordinate(loc, [p[s] * sc for p in pts], axis, None, off(s) * sc, vals, centers=mid)      # left and below, or the side its lines reach across less of the part
        for it in loc.items:
            if it[0] == 'tx':
                b = dwg._text_box(it); c = R @ [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]; rot = it[7] + self.phi
                tmp.items.append(('tx', *c, *it[3:5], 'center', 'center', rot - 180 if rot > 90 + 1e-6 else rot, *it[8:]))
            else:
                tmp.items.append((it[0], it[1] @ R.T, *it[2:]))


def _say(tmp, rows, holes, at, sc, body, side):
    """the callouts beside the view: level text, on the nearest spot clear of the part and the ordinates, with a leader that
    crosses no other hole. False when one finds no spot."""
    import part
    from shapely.geometry import LineString, MultiPoint, Point, box
    bb = body.bounds; far = max(130, int(bb[2] - bb[0]) + 60); high = max(60, 5 * int((bb[3] - bb[1]) / 5))
    for text, ii in sorted(rows, key=lambda r: -max(at(i['c'])[1] for i in r[1])):
        hit = _Hits(part._obstacles(tmp) + [body]); words = _Hits([dwg.text_shape(it) for it in tmp.items if it[0] == 'tx'] or [Point(1e6, 0)])
        W = max(dwg._tw(q, TH) for q in text.split('\n')); H = (text.count('\n') + 1) * TH * 1.6; best = None
        for i in ii:
            others = [(MultiPoint([at(p) for p in q['rim']]).convex_hull if 'rim' in q else Point(*at(q['c'])).buffer(q['rmax'] * sc)).buffer(1) for q in holes if q is not i]
            for s in (1, -1):
                c, r = _tip(i, at, s); r = i['rmax'] * sc if r is None else r
                for dx in range(8, far, 4):
                    for dy in range(-high, high + 1, 5):
                        cost = math.hypot(dx, dy) + 10 * (s != side) + .3 * abs(dy)
                        if best and cost >= best[0]:
                            continue
                        to = c + [s * dx, dy]; x = to[0] + s
                        if hit(box(min(x, x + s * W) - 1, to[1] - H / 2 - 1, max(x, x + s * W) + 1, to[1] + H / 2 + 1)):
                            continue
                        path = dwg.bent(c, to, s, r); run = LineString(path)      # off the hole at an angle, then level (DRAWING-RULES 108a)
                        if dwg.lead_problem(path) or words(run) or any(o.intersects(run) for o in others):
                            continue
                        cost += dwg.lead_cost(path)
                        if not best or cost < best[0]:
                            best = (cost, c, to, s, r)
        if best is None:
            return False
        leader(tmp, best[1], best[2], text, side=best[3], r=best[4])
    return True


def _extent(tmp):
    P = [it[1] for it in tmp.items if it[0] in ('pl', 'tri')] + [np.array(dwg._text_box(it)).reshape(2, 2) for it in tmp.items if it[0] == 'tx']
    P = np.vstack(P)
    return (*P.min(0), *P.max(0))


def _hull(tmp):
    """the room the whole view takes on the page, round (0, 0), with its label clear of every other view."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union
    g = [LineString(it[1]) for it in tmp.items if it[0] == 'pl'] + [Polygon(it[1]) for it in tmp.items if it[0] == 'tri']
    words = [(dwg.text_shape(it), it[4] == dwg.CAPTION_H and it[8]) for it in tmp.items if it[0] == 'tx']
    return unary_union([unary_union(g + [w for w, _ in words]).convex_hull.buffer(VIEW_GAP)] + [w.buffer(LABEL_ROOM) for w, own in words if own]).convex_hull


def _paste(sh, tmp, at):
    """move everything on tmp by `at` onto the sheet."""
    d = np.asarray(at, float)
    for it in tmp.items:
        sh.items.append(('tx', it[1] + d[0], it[2] + d[1], *it[3:]) if it[0] == 'tx' else (it[0], it[1] + d, *it[2:]))
        if it[0] == 'tx':
            sh.rects.append(dwg._text_box(sh.items[-1]))
    sh.leaders += [ld._replace(tip=ld.tip + d, frm=ld.frm + d, path=ld.path + d) for ld in tmp.leaders]


class _Hits:
    def __init__(self, geoms):
        from shapely.strtree import STRtree
        self.g = geoms; self.t = STRtree(geoms)

    def __call__(self, q):
        return any(self.g[k].intersects(q) for k in self.t.query(q))

    def count(self, q):
        return len(self.t.query(q, predicate='intersects'))


def _inside(g):
    m = dwg.FRAME_M + 1; b = g.bounds
    return b[0] >= m and b[1] >= m and b[2] <= PW - m and b[3] <= PH - m


def _in_line(hit, hull, aux, first):
    """the nearest centre straight out from the face in the parent view where the view and its text are clear, or None."""
    from shapely.affinity import translate
    out = -aux.n if first else aux.n; c0 = aux.parent.P(aux.world())
    near = -min(np.array(q) @ out for q in hull.exterior.coords) + ARROW_ROOM      # its nearest part this far from the face
    for g in np.arange(near, near + 260, 3.0):
        c = c0 + out * g; q = translate(hull, *c)
        if _inside(q) and not hit(q):
            return c
    return None


def _spot(hit, hull, near):
    """the page centre nearest `near` where the whole view and its callouts are clear of everything, or None."""
    from shapely.affinity import translate
    from shapely import box
    m = dwg.FRAME_M + 1; ext = hull.bounds
    x, y = (g.ravel() for g in np.meshgrid(np.arange(m - ext[0], PW - m - ext[2], 4.0), np.arange(m - ext[1], PH - m - ext[3], 4.0)))
    if not len(x):
        return None
    order = np.argsort(np.hypot(x + (ext[0] + ext[2]) / 2 - near[0], y + (ext[1] + ext[3]) / 2 - near[1]), kind='stable'); x, y = x[order], y[order]
    boxed = np.zeros(len(x), bool)
    boxed[np.unique(hit.t.query(box(x + ext[0], y + ext[1], x + ext[2], y + ext[3]), predicate='intersects')[0])] = True
    return next(((a, b) for a, b, k in zip(x, y, boxed) if not k or not hit(translate(hull, a, b))), None)


def _lean(std, d):
    """the standard views that show the line of sight d in (nearly) its true direction, the best one first."""
    least = min((abs(d @ v.c) for v in std.values()), default=0)
    return sorted((v for v in std.values() if abs(d @ v.c) < least + .1), key=lambda v: abs(d @ v.c))


def _rim(i):
    """the mouth of one hole of a view, at the end the view looks into: (its middle, the points round it), in the model."""
    f, h = i['frame'], i['hole']
    return f.back(h['base'] + h['hi'] * h['d']), f.back(_mouth(i))


def _arrow(sh, std, keep, mouths, d, label, ends=None, see=None, views=()):
    """the viewing line, as SOLIDWORKS draws it: a dash-dot line square to the line of sight d, with an arrow at each end that
    points the way the view looks and the letter beside each arrow (DRAWING-RULES 21c), on the standard view that shows d best.
    It runs past the whole part where that is clear, else past the face (ends: its two ends), else beside one place on it.
    mouths: points along the face's edge, or _rim() of each hole. see: what stands beside it when the view is on another sheet.
    Every place is scored and the best one drawn: letters clear of lines and off the part first, then near the face, a hole the
    view shows on its near side, lines that cross little. False when a letter or the sheet had to go on a line, the tips are more
    than FAR_TIP away, or no place is inside the frame."""
    from shapely.geometry import LineString, MultiLineString, box
    from shapely.ops import polygonize, unary_union
    from shapely.strtree import STRtree
    import part
    drawn = Sheet(); drawn.items = sh.items; drawn.rects = [r for _, r in keep]      # what is drawn, not the room kept round it
    every = STRtree(part._obstacles(drawn)); over = lambda q: len(every.query(q, predicate='intersects'))
    words = _Hits([box(*dwg._text_box(it)) for it in sh.items if it[0] == 'tx' and str(it[3]).strip()] + [box(*r) for r in drawn.rects] + getattr(sh, 'lean_arcs', []))
    best = None; m = dwg.FRAME_M + 5; every_view = {id(w): w for w in [*std.values(), *views]}.values()
    for v in _lean(std, d):
        n = np.array([d @ v.r, d @ v.u]); n = n / np.linalg.norm(n); t = np.array([-n[1], n[0]])
        lines = v.drawn_lines(); far = np.vstack(lines) @ t
        body = unary_union([*polygonize(unary_union([LineString(q) for q in lines]))]); others = unary_union([*(box(*w.bbox()) for w in every_view if w is not v), *getattr(sh, 'aux_bodies', [])])
        for num, (p, rim) in enumerate(mouths):
            at = v.P(p); behind = 10 * (not _whole(v, rim)); c0 = at @ t
            spans = [(c0 - 8 + k, c0 + 8 + k, 12 + num + abs(k)) for k in (0, -3, 3, -5, 5, -10, 10, -15, 15)]
            if num == 0 or ends is None:
                spans.append((far.min() - 4, far.max() + 4, 0))
            if num == 0 and ends is not None:
                e = sorted(v.P(q) @ t for q in ends); spans.append((min(e[0] - 2, c0 - 8), max(e[1] + 2, c0 + 8), 5))
            for lo, hi, more in spans:
                for leg in (9, 7):
                    for g in np.arange(1.5, 45.0, 1.5):
                        a, b = (at + t * (k - c0) + n * (g + leg) for k in (lo, hi)); tips = [q - n * leg for q in (a, b)]
                        at_ = [q + n * 2 + t * k for q, k in zip(tips, (-4.2, 4.2))]
                        if min(min(q[0], q[1], PW - q[0], PH - q[1]) for q in (a, b, *at_)) < m:
                            continue
                        run = MultiLineString([[a, b], [a, tips[0]], [b, tips[1]]])
                        cost = behind + more + g + (9 - leg) / 2 + 40 * body.intersects(run) + 2 * over(run) + 300 * words(run) + 400 * others.intersects(run); on = 0
                        if best is not None and cost >= best[0]:
                            continue
                        for c in at_:
                            room, tight = (box(c[0] - w, c[1] - h, c[0] + w, c[1] + h) for w, h in ((3.2, 4), (2.4, 3)))
                            bad = over(tight) + words(tight) + tight.intersects(run); on += bad
                            cost += 1000 * bad or 8 * bool(over(room)) + 60 * bool(words(box(c[0] - 6, c[1] - 6, c[0] + 6, c[1] + 6)))      # a letter never reads as part of a size
                            cost += 100 * body.intersects(tight) + 400 * others.intersects(tight)
                        if best is None or cost < best[0] - 1e-9:
                            best = (cost, g, a, b, tips, at_, on)
    if best is None:
        return False
    _, g, a, b, tips, at_, on = best; sh.view_line_at = (a + b) / 2
    sh.line(a, b, 'view')
    for q, tip, c in zip((a, b), tips, at_):
        sh.line(q, tip, 'thin'); sh.arrow(tip, q, L=3.5, W=1.4); sh.txt(c[0], c[1], label, h=4.5, bold=True)
    return not on and g <= FAR_TIP + 10 * bool(getattr(sh, 'lean_arcs', [])) and (not see or _see(sh, at_, see, keep))


def _see(sh, letters, text, keep):
    """the sheet and zone of the view, beside one of its letters. False when every place beside them is taken."""
    from shapely.geometry import box
    import part
    tmp = Sheet(); tmp.items = sh.items; tmp.rects = [r for _, r in keep]; hit = _Hits(part._obstacles(tmp)); W = dwg._tw(text, LOC_H); m = dwg.FRAME_M + 1
    spots = [(c[0] + dx, c[1] + dy, ha) for far in (3.5, 6, 9) for c in letters for dx, dy, ha in ((far, 0, 'left'), (-far, 0, 'right'), (0, far + 1, 'center'), (0, -far - 1, 'center'))]
    for x, y, ha in spots:
        x0 = x - dict(left=0, right=W, center=W / 2)[ha]; q = box(x0 - .8, y - LOC_H * .8, x0 + W + .8, y + LOC_H * .8)
        if q.bounds[0] > m and q.bounds[1] > m and q.bounds[2] < PW - m and q.bounds[3] < PH - m and not hit(q):
            sh.txt(x, y, text, h=LOC_H, ha=ha); return True
    sh.txt(letters[1][0] + 3.5, letters[1][1], text, h=LOC_H, ha='left')
    return False


def _face_angle(sh, v, aux, given):
    """the angle between the face, seen edge-on in v, and the view's nearer axis, at the clearest spot at either end of the
    face. given: angles (deg) the spec already puts on this view. False when no spot is clear."""
    import part
    import partdims
    from shapely.geometry import box
    from shapely.ops import polygonize, unary_union
    from shapely.geometry import LineString
    pts = np.array([v.P(aux.f.back(np.array([*q, aux.z]))) for g in getattr(aux.area, 'geoms', [aux.area]) for q in g.exterior.coords])
    t = np.array([-aux.n[1], aux.n[0]]); k = pts @ t; a, b = pts[k.argmin()], pts[k.argmax()]
    ax = np.eye(2)[int(abs(t[1]) > abs(t[0]))]; deg = math.degrees(math.acos(min(1, abs(t @ ax))))
    if any(min(abs(q % 90 - deg), abs(90 - q % 90 - deg)) < .1 for q in given):
        return True
    hit = _Hits(part._obstacles(sh)); best = None
    body = unary_union([*polygonize(unary_union([LineString(q) for q in v.drawn_lines()]))])
    for c, far in ((a, b), (b, a)):
        e = (far - c) / np.linalg.norm(far - c); s = ax * np.sign(e @ ax)
        for legs in ([far - c, s * .01], [-e * .01, -s * .01]):
            for r in (12., 16., 20., 26., 32.):
                tmp = Sheet(); partdims.ang(tmp, c, legs, dict(r=r, text=dwg.dang(deg)))
                g = dwg.text_shape(tmp.items[-1]).buffer(.5)
                arc = LineString(tmp.items[0][1])
                cost = r + 1000 * (hit(g) or not _inside(g)) + 100 * g.intersects(body) + 20 * arc.intersects(body) + 15 * sum(hit(LineString(it[1])) for it in tmp.items if it[0] == 'pl' and it[2] == 'dim')
                if best is None or cost < best[0]:
                    best = (cost, c, legs, r)
    if best[0] >= 1000:
        return False
    partdims.ang(sh, best[1], best[2], dict(r=best[3], text=dwg.dang(deg)))
    return True


def leaning(solid, spec):
    """[{id, p, n, d, r, rim}]: the holes that go into their face at an angle: p = where the centre line meets the face, n = the
    face's normal (None: not flat), d = the way the hole opens, all in the model (DRAWING-RULES 21c)."""
    out = []
    for f, hs in holes(solid):
        for h in hs:
            if _on_flat(spec, h) or feat.mouth(h, True)[1]:
                continue
            got = feat.entry(f.solid, h, True)
            if got and abs(got[0] - h['hi']) > .01:
                out.append(dict(id=h['id'], p=f.back(h['base'] + got[0] * h['d']), n=None if got[1] is None else f.back(got[1]), d=f.c, r=min(h['segs']), rim=f.back(feat.mouth(h, True)[0])))
    return out


def _lean_angle(sh, v, qq, given):
    """the angle between the centre line of these like holes and the face they go into, seen edge-on in v, where the centre line
    of one of them comes out of the part. False when no spot is clear."""
    import part
    import partdims
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    page = lambda w: (lambda q: q / np.linalg.norm(q))(np.array([w @ v.r, w @ v.u]))
    ax, n = page(qq[0]['d']), page(qq[0]['n'])
    dirs = [np.array([-n[1], n[0]])] if abs(n).max() > 1 - 1e-6 else [np.array([1., 0.]), np.array([0., 1.])]      # a face that is at an angle itself: from level or upright
    dirs = [e if e @ ax > 0 else -e for e in dirs]; hit = _Hits(part._obstacles(sh)); best = None
    body = unary_union([*polygonize(unary_union([LineString(q) for q in v.drawn_lines()]))])
    for q, e in ((q, e) for q in qq for e in dirs):
        deg = math.degrees(math.acos(min(1, ax @ e))); c = v.P(q['p'])
        if any(abs(g - deg) < .1 for g in given):
            return True
        if deg < 10:
            continue
        for r in (10., 13., 16., 20., 26., 32.):
            for k in (.5, .3, .15):                      # the value: in the middle of the arc, or nearer its leg along the face
                tmp = Sheet(); tmp.line(c, c + ax * (r + 5), 'ctr'); partdims.ang(tmp, c, [ax * (r + 9), e * .01], dict(r=r, text=dwg.counted(len(qq), dwg.dang(deg))))
                it = tmp.items[-1]; u = ax * math.sin(k * math.radians(deg)) + e * math.sin((1 - k) * math.radians(deg)); u /= np.linalg.norm(u)
                x0, y0, x1, y1 = dwg._text_box(it); at = c + u * (r + 2 + abs(u[0]) * (x1 - x0) / 2 + abs(u[1]) * (y1 - y0) / 2)
                tmp.items[-1] = it = ('tx', float(at[0]), float(at[1]), *it[3:]); tmp.ang_texts = [it]
                g = dwg.text_shape(it).buffer(.5); ls = [LineString(q_[1]) for q_ in tmp.items if q_[0] == 'pl']
                cost = r + 10 * (.5 - k) + 1000 * (hit(g) or not _inside(g) or any(l.intersects(g) for l in ls)) + 200 * g.intersects(body) + 30 * any(l.intersection(body).length > 1 for l in ls) + 15 * sum(hit(l) for l in ls[1:])
                if best is None or cost < best[0]:
                    best = (cost, tmp, ls[1])
    if best is None or best[0] >= 1000:
        return False
    sh.lean_arcs = getattr(sh, 'lean_arcs', []) + [best[2].buffer(2), dwg.text_shape(best[1].items[-1]).buffer(2.5)]      # the viewing line stays off them
    sh.items.extend(best[1].items); sh.ang_texts = getattr(sh, 'ang_texts', []) + best[1].ang_texts
    return True


def _callouts(f, hs, proc, spec):
    """[(text, [instance, ...])] for these holes, and what their mouths leave unsaid."""
    import part
    sp = {k: v for k, v in spec.items() if k != 'hole_view'}
    sp['hole_text'] = {('Z', k[1]): t for k, t in (spec.get('hole_text') or {}).items() if k[0] == 'ANGLED'}
    groups, _, flags = part.hole_callouts(f.solid, proc, sp, only={h['id'] for h in hs}, world=f.back)
    return [(t, ii) for (_, t), ii in sorted(groups.items(), key=lambda kv: -kv[1][0]['r'])], sp['_hole_unread'], flags


def draw(sh, V, solid, spec, proc, keep, secslot=None, angs=(), home=None):
    """draw the auxiliary views on this sheet. angs: {view: [degrees the spec dimensions there]}. Leaves sh.aux_done (ids of the
    holes called out), sh.aux_placed (their places and angle given too), sh.aux_todo ([{text, holes, frame, ids}] still to be
    sized: no room, or no view shows them), sh.aux_views and sh.aux_warnings.
    home: the sheet that has the views these are seen from, {sh, V, no, keep, secslot, angs}, when this sheet has none of its
    own; sh.aux_marks then holds what goes on that sheet, drawn by mark_home()."""
    from draftcheck import _entry
    sh.aux_done = set(); sh.aux_placed = set(); sh.lean_angled = set(); sh.aux_todo = []; sh.aux_views = []; sh.aux_warnings = []
    sh.aux_marks = []; std = {k: v for k, v in V.items() if k not in ('iso', secslot)}
    if std or not home:
        home = None
    else:
        std = {k: v for k, v in home['V'].items() if k not in ('iso', home['secslot'])}; angs = home['angs']
    used = set(spec.get('_labels') or used_labels([spec])); letters = [c for c in LETTERS if c not in used]
    only = spec.get('_aux_only')                         # the sheet added for the views that found no room
    dirs = []; same = {}; missing = {}

    def add(f, hs):
        groups, unread, flags = _callouts(f, hs, proc, spec)
        spec.setdefault('_hole_flags', []).extend(flags)
        for _, w, why, n in unread:
            missing[w, why] = missing.get((w, why), 0) + n
        told = {i['hole']['id'] for _, ii in groups for i in ii}
        sh.aux_done |= {h['id'] for h in hs} - told                         # hole_text 'skip': the user's own word
        insts = [i for _, ii in groups for i in ii]
        for i in insts:
            i['frame'] = f
        if insts:
            dirs.append((f, groups, insts))
        return tuple(sorted(t for t, _ in groups)) if insts else None
    for f, hs in holes(solid):
        hs = [h for h in hs if not _on_flat(spec, h) and (only is None or h['id'] in only)]
        k = add(f, hs) if hs else None
        if k is not None:
            same.setdefault(k, []).append(dirs[-1])
    for q in same.values():                              # holes all round a part: one view says it for all of them
        if len(q) > ALIKE:                               # the view looks into one whose mouth a standard view shows on its near side
            q.sort(key=lambda e: not any(_whole(v, _rim(i)[1]) for v in _lean(std, e[0].c) for i in e[2]))
            for _, more, _ in q[1:]:
                for t, ii in q[0][1]:
                    ii += next(jj for u, jj in more if u == t)
            dirs = [d for d in dirs if d is q[0] or not any(d is e for e in q)]
    for f, i in texts(solid, spec, [d[0] for d in dirs]):                   # on the view of the holes in the same face, else on one of its own
        if only is None or i['hole']['id'] in only:
            with dwg.placed(name='text'):
                t = lettering.words(i['row'], dwg.dlen(i['got']['depth'], kind='depth'), i['got']['raised'], dwg.UNITS)
            own = next((d for d in dirs if d[0] is f), None)
            if own:
                own[1].append((t, [i])); own[2].append(i)
            else:
                dirs.append((f, [(t, [i])], [i]))
    turned = set()
    for f, groups, insts in dirs:                        # grows: a through hole covered on this side is read from its other one
        aux = _Aux(f, groups, insts, std, spec); aux.solid = solid; seen = {i['hole']['id'] for i in aux.seen}; ids = {}
        for t, ii in groups:
            ids[t] = {i['hole']['id'] for i in ii}
        lost = [(t, ii) for t, ii in groups if not ids[t] & seen]
        back = {i['hole']['id'] for _, ii in lost for i in ii if i['frame'] is f and i['hole']['through']} - turned
        if back:
            turned |= back; g = _Frame(solid, -f.c)
            add(g, [h for h in feat.analyze(g.solid, broken=True)[0] if h['axis'] == 'Z' and h['id'] in back])
        ok = bool(seen) and _place(sh, V, std, aux, spec, proc, letters, keep, dict(angs), home)
        for t, ii in groups:
            if ok and ids[t] & seen:
                sh.aux_done |= ids[t]
            elif not ids[t] & back and not (ii[0]['hole'].get('text') and not ids[t] & seen):      # no section shows letters: part.text_problems lists the text
                sh.aux_todo.append(dict(text=_count(t, len(ii)), hole=ii[0]['hole'], frame=ii[0]['frame'], ids=ids[t], hidden=not ids[t] & seen))
    for (w, why), n in missing.items():
        sh.aux_warnings.append(_entry('21c', 'angled_step_not_called_out', None, _count(w, n),
                                      fix=f"no number on the drawing ({why}): give it in a section, a note or spec 'hole_text' ('ANGLED', diameter)"))
    if not sh.aux_views:
        del sh.aux_views


def _ends(aux):
    """the two ends, in the model, of the edge the face shows as in the view it is seen from."""
    g = max(getattr(aux.area, 'geoms', [aux.area]), key=lambda q: q.area); P = np.array(g.exterior.coords)
    along = np.linalg.inv(aux.M) @ np.array([-aux.n[1], aux.n[0]]); k = P @ along; m = np.array(g.representative_point().coords[0])
    return [aux.f.back(np.array([*(m + along * (q - m @ along)), aux.z])) for q in (k.min(), k.max())]


def mark_home(sh, no, home, only_clear=False):
    """put the viewing lines of this sheet's auxiliary views (sheet number no) on the sheet they are seen from. only_clear:
    when one has no clear place nothing is drawn. Returns whether every one is clear."""
    on = home['sh']; was = len(on.items), len(on.rects), len(getattr(on, 'aux_warnings', [])); placed = set(sh.aux_placed), set(sh.lean_angled), list(getattr(on, 'lean_arcs', []))
    if not hasattr(on, 'aux_warnings'):
        on.aux_warnings = []
    ok = all([mark(on, home['keep'], f'SEE SHEET {no}, ZONE {zone}') for mark, zone in sh.aux_marks])
    if only_clear and not ok:
        del on.items[was[0]:], on.rects[was[1]:], on.aux_warnings[was[2]:]; sh.aux_placed, sh.lean_angled, on.lean_arcs = placed
        return False
    on.drafting_warnings += on.aux_warnings[was[2]:]
    return ok


def _place(sh, V, std, aux, spec, proc, letters, keep, angs, home=None):
    """draw one view with its arrow and the angle of its face; False when no scale and no spot takes it."""
    import part
    from draftcheck import _entry
    from shapely.geometry import LineString, box
    s0 = (spec['scale'] if home and isinstance(spec.get('scale'), (int, float)) else aux.parent.scale) if aux.parent is not None else 1.0; first = dwg.projection_key(spec.get('projection')) == 'first'
    small = 2 * min(i['r'] for i in aux.seen); label = letters[0]
    ords = spec.get('_ord_on', True)
    ok = sorted({s0, *STD_SCALES}, reverse=True); ok = [q for q in ok if q <= s0 + 1e-9 and q * small >= MIN_HOLE] or [min((q for q in ok if q * small >= MIN_HOLE), default=max(ok))]
    want = (spec.get('aux_at') or {}).get(label)
    lane = []                                            # kept free in front of the face for the viewing arrow
    ends = _ends(aux) if aux.parent is not None and aux.flat else None; see = home and f"SEE SHEET {home['no']}, ZONE {dwg.zone(aux.parent.cx, aux.parent.cy)}"
    if aux.parent is not None and not home:
        p = aux.parent.P(aux.world()); w = max([5.0 if aux.flat else 16.0] + [abs((aux.parent.P(q) - p) @ [-aux.n[1], aux.n[0]]) + 4 for q in ends or ()])
        lane = [LineString([p, p + aux.n * (ARROW_ROOM if aux.flat else ARROW_ROOM + 6)]).buffer(w, cap_style='flat')]
    hit = _Hits(part._obstacles(sh) + [box(*v.bbox()) for v in V.values()] + [box(*r) for _, r in keep] + lane)
    asked = spec.get('aux_scale'); asked = asked.get(label) if isinstance(asked, dict) else asked
    for sc in [asked] if asked else ok:
        lays = [t for side in (1, -1) if (t := aux.draw(sc, label, s0, side, ords, see))]
        spots = [(t, want) for t in lays[:1]] if want else []
        if not want and aux.edge_on and not home:
            spots = [(t, _in_line(hit, _hull(t), aux, first)) for t in lays]
        if not want and all(c is None for _, c in spots):
            near = aux.parent.P(aux.world()) if aux.parent is not None and not home else (PW / 2, PH / 2)
            spots = ((t, _spot(hit, _hull(t), near)) for t in lays)
        tmp, at = next(((t, c) for t, c in spots if c is not None), (None, None))
        if at is not None:
            break
    else:
        return False
    letters.pop(0); before = len(sh.items); _paste(sh, tmp, at); mine_ = next((it for it in sh.items[before:] if see and it[0] == 'tx' and it[3] == see), None); sh.aux_bodies = getattr(sh, 'aux_bodies', []) + [tmp.part(at)]
    x0, y0, x1, y1 = _extent(tmp); at_ = (x0 + at[0], y0 + at[1], x1 + at[0], y1 + at[1])
    dwg.scales.view_box(sh, f'VIEW {label}', at_); dwg.scales.note(sh, f'VIEW {label}', asked, [at_])
    ids = {i['hole']['id'] for i in aux.seen}
    bent = bool(spec.get('sheet_metal')) and all('rim' in i for i in aux.seen)      # the bend notes give a flange's angle (DRAWING-RULES 9)

    def mark(on_, keep_, see_=None):
        """the angle of the face and the viewing line, on the sheet with the view it is seen from: True when they have a clear place."""
        if aux.flat and ords and aux.edge_on and not bent:
            vn = next(k for k, v in std.items() if v is aux.parent)
            with dwg.placed(view=vn):
                fits = _face_angle(on_, aux.parent, aux, angs.get(vn, ()))
            if fits:
                sh.aux_placed |= ids
        if aux.edge_on and not aux.flat:                 # holes that go into their face at an angle: that angle, off their centre line
            vn = next(k for k, v in std.items() if v is aux.parent); mine = {i['hole']['id'] for i in aux.seen if i['frame'] is aux.f}
            by = {}
            for q in leaning(aux.solid, spec):
                if q['id'] in mine and q['n'] is not None and abs(q['n'] @ aux.parent.c) < 1e-3:
                    by.setdefault(tuple(np.round(q['n'], 4)), []).append(q)
            for qq in by.values():
                with dwg.placed(view=vn):
                    if _lean_angle(on_, aux.parent, qq, angs.get(vn, ())):
                        sh.lean_angled |= {q['id'] for q in qq}
        if aux.parent is None:
            return True
        if aux.flat:                                     # along the edge the face shows as, else at a hole
            mouths = [(ends[0] + (ends[1] - ends[0]) * q, np.zeros((0, 3))) for q in (.5, .35, .65, .2, .8, .08, .92)]
        else:
            mouths = [_rim(i) for i in aux.seen]
        ok = _arrow(on_, {'p': aux.parent} if aux.edge_on else std, keep_, mouths, aux.f.c, label, ends, see_, std.values())
        if home and hasattr(on_, 'view_line_at'):        # the view names the zone its own viewing line stands in, known only now
            now = f"SEE SHEET {home['no']}, ZONE {dwg.zone(*on_.view_line_at)}"
            sh.items = [(*it[:3], now, *it[4:]) if it is mine_ else it for it in sh.items]
        if not ok:
            on_.aux_warnings.append(_entry('21c', 'aux_arrow_not_clear', None, f'VIEW {label}',
                                           fix="its viewing line has no clear place: a larger sheet scale or fewer dimensions near the face, or move the view ('view_at')"))
        return ok
    if home:
        sh.aux_marks.append((mark, dwg.zone((at_[0] + at_[2]) / 2, (at_[1] + at_[3]) / 2)))
    else:
        mark(sh, keep)
    for i in aux.seen:
        if 'rim' in i:
            row, v = i['row'], i['face']
            sh.texts.append(dict(text=row['text'], view=label, depth_mm=round(i['got']['depth'], 3), raised=i['got']['raised'], faces=i['got']['faces'],
                                 callout=next(t for t, ii in aux.groups if any(i is q for q in ii)), line_mm=np.round(lettering.line(aux.solid, row, v), 3).tolist(),
                                 missing=lettering.missing(aux.solid, row, v), unsaid=lettering.unsaid(row)))
    sh.aux_views.append(dict(view=label, scale=scale_str(sc), callouts=tmp.said, direction=[round(float(x), 4) for x in aux.f.c],
                             of='face' if aux.flat else 'hole', seen_from=home['no'] if home else None, in_line=bool(aux.edge_on and not want and not home and abs((np.asarray(at) - aux.parent.P(aux.world())) @ [-aux.n[1], aux.n[0]]) < .01)))
    return True


def lean_views(V, solid, ids, spec=()):
    """names of the standard views these auxiliary views are projected from: the ones their viewing arrows go on."""
    std = {k: v for k, v in V.items() if k in dwg.VIEWDIR and dwg.square_view(k)}
    best = [_lean(std, f.c)[:1] for f, hs in holes(solid) + [(f, [i['hole']]) for f, i in texts(solid, dict(spec))] if any(h['id'] in ids for h in hs)]
    return {k for k, v in std.items() if any(v is b for q in best for b in q)}


def straight(h):
    """what section_sheet needs of a frame, for a hole along X, Y or Z: its positions are already the model's own."""
    from types import SimpleNamespace
    return SimpleNamespace(c=h['d'], back=lambda p: np.asarray(p, float))


def mid(h):
    """the middle of a hole's bore, on its axis, in the model's own X, Y, Z."""
    r = min(h['segs']); a, b = h['segs'][r]
    return straight(h).back(h['base'] + (a + b) / 2 * h['d'])


def one_cut(holes):
    """holes of one callout, no view shows -> [holes that one section along the first of them cuts through, ...]: a count covers
    only what its view shows (the owner, 2026-12-26: "everything that it's calling out has to be visible in that view normal
    to the screen"), and a section shows the holes whose axes lie in its cutting plane."""
    out = []
    for h in holes:
        f = straight(h); p = mid(h)
        c = next((c for c in (basis(*dwg.VIEWDIR[k])[0] for k in ('front', 'right', 'top')) if abs(c @ f.c) < 1e-3), None)      # the section looks along c
        g = next((g for g in out if c is not None and g[0] is not None and abs(abs(g[0] @ c) - 1) < 1e-6 and abs((p - g[1]) @ c) < .01), None)
        if g: g[2].append(h)
        else: out.append((c, p, [h]))
    return [g[2] for g in out]


def section_sheet(todo, label):
    """an extra sheet's settings: a section along the hole, which sizes it when no view can look straight at it; None when no
    standard direction cuts along it. Holes along X, Y or Z are placed there too (ord_at): each one's axis across the section,
    and the cut itself in the view the section is taken from."""
    f, h = todo['frame'], todo['hole']
    for slot, up in (('front', 'top'), ('right', 'front'), ('top', 'front')):
        c, r1, _ = basis(*dwg.VIEWDIR[slot])
        if abs(c @ f.c) < 1e-3:
            w = np.cross(f.c, c); r = min(h['segs']); a, b = h['segs'][r]; mid_ = h['base'] + (a + b) / 2 * h['d']
            p = f.back(mid_); r2 = basis(*dwg.VIEWDIR[up])[1]
            at = [(slot, 0 if abs(abs(w @ r1) - 1) < 1e-6 else 1, tuple(float(x) for x in mid(q))) for q in todo.get('holes') or []]
            at += [(up, 0 if abs(abs(c @ r2) - 1) < 1e-6 else 1, tuple(float(x) for x in p))] if at else []
            return dict(section=dict(slot=slot, origin=tuple(float(x) for x in p), label=f'{label}-{label}'), hide_views=[k for k in ('front', 'top', 'right') if k not in (slot, up)],
                        dims=[('note', slot, tuple(float(x) for x in p + r * w), todo['text'], None, None, dict(alt=tuple(float(x) for x in p - r * w)))], aux_views=False, chamfers=False, ord_at=at)
    return None


def wall_sheet(a, b, gap, p, labels):
    """an extra sheet's settings for two blind holes drilled toward each other with little stock between their bottoms: a section
    along both, and a detail of that section at the wall, so the pair is not taken for one through hole and drilled through (the
    owner, 2026-12-26). No sizes here: each hole is sized in the view that shows it. None when no standard direction cuts along them."""
    f = straight(a); free = [c for c in LETTERS if c not in labels]
    for slot, up in (('front', 'top'), ('right', 'front'), ('top', 'front')):
        if abs(basis(*dwg.VIEWDIR[slot])[0] @ f.c) < 1e-3:
            r = 1.25 * max(min(a['segs']), min(b['segs'])) + gap; at = tuple(float(x) for x in p)
            return dict(section=dict(slot=slot, origin=at, label=f'{free[0]}-{free[0]}'), hide_views=[k for k in ('front', 'top', 'right') if k not in (slot, up)], dims=[], aux_views=False, chamfers=False,
                        details=[dict(parent=slot, label=free[1], center=at, radius=r, inside=True, scale=dwg.pick_scale(min(max(3.0 / gap, 2), 40 / r)))])
    return None


SIZED = re.compile(r'⌀|↧|⌴|⌵|\bM\d|#\d')


def hole_at(solid, p, reach=1.6):
    """the id of the hole this model point is on or in, or None."""
    h = hole_found(solid, p, reach)
    return h and h['id']


def hole_found(solid, p, reach=1.6):
    """the hole this model point is on or in, or None. reach: how far from its axis, in hole radii."""
    p = np.asarray(p, float)
    for h, q in [(h, np.array([p @ a for a in (f.r, f.u, f.c)])) for f, hs in holes(solid) for h in hs] + [(h, p) for h in feat.analyze(solid)[0] if h['axis']]:
        t = q @ h['d']; off = q - h['base'] - t * h['d']
        if np.linalg.norm(off) <= reach * max(h['segs']) + .01 and h['lo'] - .2 <= t <= h['hi'] + .2:
            return h
    return None


def face_ends(solid, V, skip=(), dims=(), spec=()):
    """[(view, (u, v))]: for each face with such holes, one end of the edge it shows as in the front, top or right view. With
    the angle of the face that point places it: the end on the part's outer edge, so one new ordinate does it. skip: holes the
    flat pattern has; dims: the spec's typed ones, a face whose end they already give is left out."""
    out = []
    words = [] if dict(spec).get('sheet_metal') else texts(solid, dict(spec))      # a flange is placed by its own sizes
    for f, hs in holes(solid) + [(f, [i['hole']]) for f, i in words]:
        for h in hs:
            p = None if h['id'] in skip else _face(f, h)
            vn = next((k for k in ('front', 'top', 'right') if k in V and abs(f.c @ np.cross(V[k].r, V[k].u)) < 1e-6), None)
            if p is None or vn is None:
                continue
            v = V[vn]; uv = np.array([v.uv(f.back(np.array([*q, h['hi']]))) for q in p.exterior.coords])
            t = np.array([-(f.c @ v.u), f.c @ v.r]); k = uv @ t; ends = [uv[k.argmin()], uv[k.argmax()]]
            typed = [v.uv(q) for d in dims if len(d) > 2 and d[1] == vn for q in _points(d)]
            if any(np.linalg.norm(q - e) < .05 for q in typed for e in ends) or any(k == vn and min(np.linalg.norm(q - e) for e in ends) < .05 for k, q in out):
                continue
            edge = lambda e: (min(abs(e[1] - v.vmax), abs(e[1] - v.vmin)) < .01, min(abs(e[0] - v.umax), abs(e[0] - v.umin)) < .01)
            out.append((vn, max(ends, key=lambda e: (*edge(e), -e[0]))))
    return out


def _points(d):
    """the model points a typed dimension names."""
    if d[0] == 'lin':
        return d[2:4]
    return [q[0] for q in d[5]] if d[0] == 'ord' and len(d) > 5 else []


def angled(solid):
    """ids of the holes no standard view looks straight at."""
    return {h['id'] for _, hs in holes(solid) for h in hs}


def unfinished(spec, solid, sheets, by_model):
    """the whole drawing: angled holes with no callout on any sheet, and holes whose place and angle nothing gives."""
    from draftcheck import _entry
    hs = [(f, h) for f, q in holes(solid) for h in q if not _on_flat(spec, h)]
    cones = [c for d in directions(solid) for c in feat.lone_cones(_Frame(solid, d).solid) if c['axis'] == 'Z']
    if not hs and not cones:
        return []
    done = set().union(*[getattr(s, k, set()) for s in sheets for k in ('aux_done', 'aux_noted')])
    recs = [r for s in sheets for r in (getattr(s, 'draft', None) or {}).get('recs', [])]

    out = []; bad = {}
    for f, h in hs:
        if h['id'] not in done:
            bad[round(h['dia'], 3)] = bad.get(round(h['dia'], 3), 0) + 1
    for d, n in sorted(bad.items()):
        out.append(_entry('21c', 'angled_hole_not_called_out', None, _count(f"⌀{dwg.dlen(d)}", n) + ' that no main view looks straight at',
                          fix="no view straight at it and no section along it: add a section through it, or 'aux_views': True on an extra sheet"))
    out += [_entry('21c', 'angled_hole_not_called_out', None, f"⌀{dwg.dlen(2 * max(c['r0'], c['r1']))} X {dwg.dang(2 * c['half'])} cone that no main view looks straight at",
                   fix='it has no straight bore: give it in a section or a note') for c in cones]
    every = lambda k: set().union(*[getattr(s, k, set()) for s in sheets])
    placed = every('aux_placed') | every('lean_placed') & every('lean_angled'); left = sum(h['id'] not in placed for _, h in hs) + len(cones)
    if left and not by_model and not any(r['kind'] == 'ang' for r in recs):
        out.append(_entry('21c', 'angled_hole_not_located', None, f"{left} hole(s) that no main view looks straight at",
                          fix='give the angle and the centre of the mouth in a view that shows the hole side-on, or add a note that the 3D model defines them'))
    return out
