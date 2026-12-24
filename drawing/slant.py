"""Holes that run at a slant, so no standard view looks straight into them (DRAWING-RULES 21c, 49; reported from SR Drawing,
2026-12-24: a strut's drawing left out four countersinks and said nothing).

A hole is sized where it shows round (rule 49), so each slanted direction gets its own small view that looks straight down
the hole: VIEW A, with a viewing arrow A at the hole on a standard view. Holes of one direction share a view. The callout is
the same as a straight hole's (part.hole_callouts), read from the side the view looks at, so FAR SIDE works the same way.

When the sheet has no clear spot for the view, the callout goes on the oval the mouth shows as, in the standard view that shows
the most of those holes whole in visible lines, then the squarest one, and `slant_hole_on_oval` is listed. Whatever ends up with
no callout on any sheet is listed as `slant_hole_not_called_out`: a slanted hole is never left off in silence.

Spec: `slant_at` {'A': (x, y)} places a view (page centre), `slant_scale` sets their scale, `slant_views: False` leaves them off a
sheet (True on an extra sheet puts them there), `hole_text` {('SLANT', dia): text or 'skip'} words one callout by hand.
"""
import math
import re

import numpy as np

import dwg
import feat
from dwg import PH, PW, STD_SCALES, TH, View, basis, centermark, leader, on_visible, scale_str, Sheet

LETTERS = 'ABCDEFGHJKLMNPRSTUVWXYZ'      # no I, O, Q: they read as digits
HOLE_PG = 7.0                             # page mm: draw the smallest hole at least this wide where a standard scale allows
ALIKE = 3                                 # more directions than this with the very same callouts share one view, and its callout counts them all
VIEW_R = 30.0                             # page mm: the view's circle at most
FAR_TIP = 3.0                             # page mm: an arrow tip farther than this from its hole gets a centre line to it


def used_labels(specs):
    """the letters sections and details already carry, on every sheet."""
    out = set()
    for sp in specs:
        out |= {str(d.get('label', '')).upper() for d in sp.get('details') or []}
        out |= set(str((sp.get('section') or {}).get('label', '')).upper().replace('-', ''))
    return out


def directions(solid):
    """the slanted directions that have a full round hole (or a countersink with no bore) along them, one way each."""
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
        self.c, self.r, self.u = basis(d, (0, 0, 1) if abs(d[2]) < .7 else (0, math.copysign(1, d[2]), 0))      # turned like the standard view it is nearest to
        self.solid = Plane(origin=(0, 0, 0), x_dir=tuple(self.r), z_dir=tuple(self.c)).to_local_coords(solid)

    def back(self, p):
        p = np.asarray(p, float)
        return p[..., :1] * self.r + p[..., 1:2] * self.u + p[..., 2:3] * self.c


def holes(solid):
    """[(frame, [hole, ...])]: every slanted hole, once, in the frame of the side it is best seen from: a blind hole's open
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


def _plain(h):
    return h['through'] and len(h['segs']) == 1 and not h['cones'] and not h['broken']


def _on_flat(spec, h):
    """a plain hole square through sheet metal: the flat pattern sheet sizes and places it where it is round (rule 81)."""
    return bool(spec.get('sheet_metal')) and _plain(h) and feat.mouth(h, True)[1]


def _count(text, n):
    return f"{n}X {text}" if n > 1 and not re.match(r'\d+X ', text) else text


def _whole(v, pts):
    """is this mouth (model points) drawn whole in visible lines in view v?"""
    return len(pts) > 0 and all(on_visible(v, v.P(p)) for p in pts[::max(1, len(pts) // 24)])


def _obstacles(sh, V, keep):
    import part
    from shapely.geometry import box
    return part._obstacles(sh) + [box(*v.bbox()) for v in V.values()] + [box(*r) for _, r in keep]


class _Hits:
    def __init__(self, geoms):
        from shapely.strtree import STRtree
        self.g = geoms; self.t = STRtree(geoms)

    def __call__(self, q):
        return any(self.g[k].intersects(q) for k in self.t.query(q))


def _near(solid, insts, spec):
    """the part cut to a block round these holes, wider than any circle _body draws: the hidden-line pass takes seconds on a
    whole round part and milliseconds on this."""
    from build123d import Box, Compound, Pos
    c = np.array([i['c'][:2] for i in insts]); small = 2 * min(i['r'] for i in insts); rmax = max(i['rmax'] for i in insts)
    pad = np.linalg.norm(np.ptp(c, 0)) + 2 * rmax + max(rmax, 3 / (spec.get('slant_scale') or 2.5 / small)); lo, hi = c.min(0) - pad, c.max(0) + pad
    bb = solid.bounding_box()
    if lo[0] <= bb.min.X and lo[1] <= bb.min.Y and hi[0] >= bb.max.X and hi[1] >= bb.max.Y:
        return solid
    cut = solid.intersect(Pos(*(lo + hi) / 2, (bb.min.Z + bb.max.Z) / 2) * Box(*(hi - lo), bb.size.Z + 2))
    got = cut.solids() if cut is not None else []
    return Compound(got) if got else solid


def _body(view, f, shown, label, sc, side):
    """the view on a sheet of its own round (0, 0): the part cut to a circle round the holes, centre marks, callouts beside it.
    shown: [(text, [instance, ...] seen whole)]. None when the circle would be too big."""
    import part
    insts = [i for _, ii in shown for i in ii]
    uv = np.array([view.uv(i['c']) for i in insts]); mid = (uv.min(0) + uv.max(0)) / 2
    R = max(np.linalg.norm(q - mid) + i['rmax'] for q, i in zip(uv, insts)) + max(insts[0]['rmax'], 3 / sc)
    if R * sc > VIEW_R:
        return None
    tmp = Sheet(); z = insts[0]['c'][2]
    part._detail_body(tmp, view, dict(center=(mid[0], mid[1], z), radius=R, scale=sc, label=label, caption=f'VIEW {label}'), 0.0, 0.0)
    at = lambda i: (view.uv(i['c']) - mid) * sc
    for i in insts:
        centermark(tmp, at(i), i['r'] * sc)
    rows = {-1: [], 1: []}
    for text, ii in shown:
        s = {'right': 1, 'left': -1}.get(side) or (1 if np.mean([at(i)[0] for i in ii]) >= 0 else -1)
        i = max(ii, key=lambda q: s * at(q)[0]); rows[s].append((at(i), i['rmax'] * sc, text))
    crossed = 0
    for s, rr in rows.items():
        rr.sort(key=lambda r: -r[0][1])
        hs = [(t.count('\n') + 1) * TH * 1.6 + 2 for _, _, t in rr]; y = rr[0][0][1] + hs[0] / 2 if len(rr) == 1 else sum(hs) / 2
        for (c, r, text), h in zip(rr, hs):
            to = np.array([s * (R * sc + 8), y - h / 2]); y -= h
            e = to - np.array([s * 4, 0]) - c; run = np.linalg.norm(e); e /= run
            leader(tmp, c + e * r, to, text)
            for i in insts:                              # a leader that runs over another hole reads as that hole's
                q = at(i) - c
                crossed += np.linalg.norm(q) > .1 and 0 < q @ e < run and abs(q @ [-e[1], e[0]]) < i['rmax'] * sc + 1
    tmp.crossed = crossed
    return tmp


def _extent(tmp):
    P = [it[1] for it in tmp.items if it[0] in ('pl', 'tri')]
    P += [np.array(dwg._text_box(it)).reshape(2, 2) for it in tmp.items if it[0] == 'tx']
    P = np.vstack(P)
    return (*P.min(0), *P.max(0))


def _paste(sh, tmp, at):
    """move everything on tmp by `at` onto the sheet."""
    d = np.asarray(at, float)
    for it in tmp.items:
        if it[0] == 'pl':
            sh.items.append(('pl', it[1] + d, *it[2:]))
        elif it[0] == 'tri':
            sh.items.append(('tri', it[1] + d))
        elif it[0] == 'tx':
            sh.items.append(('tx', it[1] + d[0], it[2] + d[1], *it[3:]))
    sh.rects += [(r[0] + d[0], r[1] + d[1], r[2] + d[0], r[3] + d[1]) for r in tmp.rects]
    sh.leaders += [(a + d, b + d) for a, b in tmp.leaders]


def _spot(hit, ext, near):
    """the page centre nearest `near` where the whole view and its callouts are clear of everything, or None."""
    from shapely import box
    m = dwg.FRAME_M + 3
    x, y = (g.ravel() for g in np.meshgrid(np.arange(m - ext[0], PW - m - ext[2], 4.0), np.arange(m - ext[1], PH - m - ext[3], 4.0)))
    if not len(x):
        return None
    order = np.argsort(np.hypot(x + (ext[0] + ext[2]) / 2 - near[0], y + (ext[1] + ext[3]) / 2 - near[1]), kind='stable'); x, y = x[order], y[order]
    for k in range(0, len(x), 400):
        q = box(x[k:k + 400] + ext[0] - 2, y[k:k + 400] + ext[1] - 2, x[k:k + 400] + ext[2] + 2, y[k:k + 400] + ext[3] + 2)
        free = np.setdiff1d(np.arange(len(q)), hit.t.query(q, predicate='intersects')[0])
        if len(free):
            return x[k + free[0]], y[k + free[0]]
    return None


def _lean(std, d):
    """the standard views that show the line of sight d in (nearly) its true direction, the best one first."""
    least = min((abs(d @ v.c) for v in std.values()), default=0)
    return sorted((v for v in std.values() if abs(d @ v.c) < least + .1), key=lambda v: abs(d @ v.c))


def _rim(i):
    """the mouth of one hole of a view, at the end the view looks into: (its middle, the points round it), in the model."""
    f, h = i['frame'], i['hole']
    return f.back(h['base'] + h['hi'] * h['d']), f.back(feat.mouth(h, True)[0])


def _arrow(sh, std, keep, mouths, d, label):
    """the viewing arrow at a hole of the view, on the standard view that shows the lean of direction d best: along the line of
    sight, its letter at the tail. Every hole (mouths: _rim() of each) and every place along it is scored and the best one
    drawn: the letter clear of lines and off the part first, then near the hole, a hole the view shows on its near side, a shaft that crosses little. A tip more
    than FAR_TIP from its hole is joined to it by a thin centre line, so the arrow always shows which hole it means.
    False when the letter had to go on a line, or no place is inside the frame."""
    from shapely.geometry import LineString, box
    from shapely.ops import polygonize, unary_union
    from shapely.strtree import STRtree
    import part
    drawn = Sheet(); drawn.items = sh.items; drawn.rects = [r for _, r in keep]      # what is drawn, not the room kept round it
    every = STRtree(part._obstacles(drawn)); over = lambda q: len(every.query(q, predicate='intersects'))
    words = _Hits([box(*dwg._text_box(it)) for it in sh.items if it[0] == 'tx' and str(it[3]).strip()] + [box(*r) for r in drawn.rects])
    best = None
    for v in _lean(std, d):
        n = np.array([d @ v.r, d @ v.u]); n = n / np.linalg.norm(n)
        body = unary_union([*polygonize(unary_union([LineString(q) for q in v.drawn_lines()])), *(box(*w.bbox()) for w in std.values() if w is not v)])
        for p, rim in mouths:
            at = v.P(p); behind = 10 * (not _whole(v, rim))
            for g in np.arange(1.5, 45.0, 1.5):
                for shaft in (10, 7):
                    tip = at + n * g; tail = tip + n * shaft; c = tail + n * 4
                    if min(c[0], c[1], PW - c[0], PH - c[1]) < dwg.FRAME_M + 5:
                        continue
                    room, tight = (box(c[0] - w, c[1] - h, c[0] + w, c[1] + h) for w, h in ((3.2, 4), (2.4, 3)))
                    run = LineString([at + n if g > FAR_TIP else tip, tail])
                    cost = behind + g + (10 - shaft) / 3 + 15 * body.intersects(LineString([tip, tail])) + 2 * over(run)
                    on = over(tight) + words(tight)
                    cost += 1000 * on or 8 * bool(over(room))
                    cost += 300 * words(run) + 100 * body.intersects(tight)
                    if best is None or cost < best[0] - 1e-9:
                        best = (cost, at, tip, tail, c, on)
    if best is None:
        return False
    _, at, tip, tail, c, on = best
    if np.linalg.norm(tip - at) > FAR_TIP:
        sh.line(at, tip, 'ctr')
    sh.line(tail, tip, 'thin'); sh.arrow(tip, tail, L=3.5, W=1.4); sh.txt(c[0], c[1], label, h=4.5, bold=True)
    return not on


def _callouts(f, hs, proc, spec):
    """[(text, [instance, ...])] for these holes, and what their mouths leave unsaid."""
    import part
    sp = {k: v for k, v in spec.items() if k != 'hole_view'}
    sp['hole_text'] = {('Z', k[1]): t for k, t in (spec.get('hole_text') or {}).items() if k[0] == 'SLANT'}
    groups, _, flags = part.hole_callouts(f.solid, proc, sp, only={h['id'] for h in hs})
    return [(t, ii) for (_, t), ii in sorted(groups.items(), key=lambda kv: -kv[1][0]['r'])], sp['_hole_unread'], flags


def draw(sh, V, solid, spec, proc, keep, secslot=None):
    """draw the views straight into the slanted holes on this sheet. Returns the leaders still to be placed (callouts on ovals,
    for part.place_leaders) and leaves sh.slant_done (hole ids), sh.slant_views and sh.slant_warnings."""
    from draftcheck import _entry
    sh.slant_done = set(); sh.slant_views = []; sh.slant_warnings = []; pending = []; ovals = {}
    std = {k: v for k, v in V.items() if k not in ('iso', secslot)}
    used = set(spec.get('_labels') or used_labels([spec])); letters = (c for c in LETTERS if c not in used)
    s0 = next(iter(std.values())).scale if std else 1.0
    dirs = []; same = {}; missing = {}
    for f, hs in holes(solid):
        hs = [h for h in hs if not _on_flat(spec, h)]
        if not hs:
            continue
        groups, unread, flags = _callouts(f, hs, proc, spec)
        spec.setdefault('_hole_flags', []).extend(flags)
        for _, w, why, n in unread:
            missing[w, why] = missing.get((w, why), 0) + n
        told = {i['hole']['id'] for _, ii in groups for i in ii}
        sh.slant_done |= {h['id'] for h in hs} - told                       # hole_text 'skip': the user's own word
        insts = [i for _, ii in groups for i in ii]
        for i in insts:
            i['frame'] = f
        if insts:
            dirs.append((f, groups, insts)); same.setdefault(tuple(sorted(t for t, _ in groups)), []).append(dirs[-1])
    for q in same.values():                              # holes all round a part: one view says it for all of them
        if len(q) > ALIKE:                               # the view looks into one whose mouth a standard view shows on its near side
            q.sort(key=lambda e: not any(_whole(v, _rim(i)[1]) for v in _lean(std, e[0].c) for i in e[2]))
            for _, more, _ in q[1:]:
                for t, ii in q[0][1]:
                    ii += next(jj for u, jj in more if u == t)
            dirs = [d for d in dirs if d is q[0] or not any(d is e for e in q)]
    for f, groups, insts in dirs:
        view = View(_near(f.solid, insts, spec), 'top', 1.0, defl=.002)
        seen = [(t, [i for i in ii if i['frame'] is f and _whole(view, feat.mouth(i['hole'], True)[0])], ii) for t, ii in groups]
        todo = [q for q in seen if q[1]]; oval = [(t, ii) for t, s, ii in seen if not s]
        one = lambda qs: [(t, s[:1], ii) for t, s, ii in qs]
        # all the holes in one view; else one hole of each size; else a view for each size
        for plan in ([todo], [one(todo)], [[q] for q in one(todo)]) if todo else ():
            left = [p for p in plan if not _place(sh, V, std, f, view, p, spec, s0, letters, keep)]
            if len(left) < len(plan):
                todo = [q for p in left for q in p]
                break
        for t, ii in oval + [(t, ii) for t, _, ii in todo]:
            ovals.setdefault(t, []).extend(ii)
    for (w, why), n in missing.items():
        sh.slant_warnings.append(_entry('21c', 'slant_step_not_called_out', None, _count(w, n),
                                        fix=f"no number on the drawing ({why}): give it in a section, a note or spec 'hole_text' ('SLANT', diameter)"))
    for t, ii in ovals.items():                          # no view straight in: the same callout once, for every direction it holds for
        got = _oval(std, ii)
        if got is None:
            continue                                     # unfinished() lists it
        v, tip, dirv = got; pending.append((v, tip, _count(t, len(ii)), dirv[0] >= 0, dirv))
        sh.slant_done |= {i['hole']['id'] for i in ii}
        sh.slant_warnings.append(_entry('21c', 'slant_hole_on_oval', next(k for k, q in std.items() if q is v), _count(t.split('\n')[0], len(ii)),
                                        fix="called out on the oval it shows as: make room for a view straight into it (spec 'slant_at', a smaller "
                                            "'slant_scale', or 'slant_views': True on an extra sheet), or accept it"))
    if not sh.slant_views:
        del sh.slant_views
    return pending


def _place(sh, V, std, f, view, todo, spec, s0, letters, keep):
    """draw one view with its arrow; False when no scale and no spot takes it."""
    from draftcheck import _entry
    shown = [(_count(t, len(ii)), s) for t, s, ii in todo]
    small = min(i['r'] for _, s in shown for i in s) * 2
    want = spec.get('slant_scale') or next((q for q in sorted(STD_SCALES) if q >= s0 - 1e-9 and q * small >= HOLE_PG), max(STD_SCALES))
    label = getattr(sh, 'slant_next', None) or next(letters); sh.slant_next = label
    geoms = _obstacles(sh, V, keep); hit = _Hits(geoms)
    h = shown[0][1][0]['hole']; first = h['base'] + h['hi'] * h['d']          # the middle of its mouth
    near = np.mean([v.P(f.back(first)) for v in std.values()], axis=0) if std else (PW / 2, PH / 2)
    scales = [want] if spec.get('slant_scale') else sorted((q for q in STD_SCALES if q <= want + 1e-9 and q * small >= 2.5), reverse=True)
    lays = [(sc, t) for sc in scales for side in ('right', 'left', 'both')[:3 if len(shown) > 1 else 2] if (t := _body(view, f, shown, label, sc, side))]
    for sc, tmp in sorted(lays, key=lambda q: q[1].crossed > 0):              # a smaller view before a leader over another hole
        at = (spec.get('slant_at') or {}).get(label) or _spot(hit, _extent(tmp), near)
        if at is None:
            continue
        _paste(sh, tmp, at); sh.slant_next = None
        mouths = [_rim(i) for _, _, ii in todo for i in ii if i['frame'] is f]
        if std and not _arrow(sh, std, keep, mouths, f.c, label):
            sh.slant_warnings.append(_entry('21c', 'slant_arrow_not_clear', None, f'VIEW {label}',
                                            fix="its viewing arrow has no clear place: a larger sheet scale or fewer dimensions near the hole, or move the view ('view_at')"))
        sh.slant_done |= {i['hole']['id'] for _, _, ii in todo for i in ii}
        sh.slant_views.append(dict(view=label, scale=scale_str(sc), callouts=[t for t, _ in shown], direction=[round(float(x), 4) for x in f.c]))
        return True
    return False


def _oval(std, insts):
    """(view, leader tip, outward direction) for a callout on the oval these holes show as: the view that
    shows the most of these mouths whole in visible lines, then the squarest one; None when no view shows one whole."""
    best = None
    rims = [(f.c, f.back(feat.mouth(i['hole'], True)[0])) for f, i in ((i['frame'], i) for i in insts)]
    rims += [(-f.c, f.back(feat.mouth(i['hole'], False)[0])) for f, i in ((i['frame'], i) for i in insts) if _plain(i['hole'])]      # a plain hole reads the same from both ends
    for v in std.values():
        ok = [(c @ v.c, r) for c, r in rims if c @ v.c > .15 and _whole(v, r)]      # it looks into the mouth, not along the face it is in
        if ok and (best is None or (len(ok), max(q for q, _ in ok)) > best[0]):
            best = ((len(ok), max(q for q, _ in ok)), v, [r for _, r in ok])
    if best is None:
        return None
    _, v, ok = best; mid = np.array([v.cx, v.cy])
    rim = max((np.array([v.P(p) for p in r]) for r in ok), key=lambda q: (q.mean(0) - mid) @ np.array([1, .6]))
    d = rim.mean(0) - mid; d = d / np.linalg.norm(d) if np.linalg.norm(d) > 1e-6 else np.array([.7, .7])
    return v, rim[np.argmax(rim @ d)], d


def unfinished(spec, solid, sheets, by_model):
    """the whole drawing: slanted holes with no callout on any sheet, and holes whose place and angle nothing gives."""
    from draftcheck import _entry
    hs = [(f, h) for f, q in holes(solid) for h in q if not _on_flat(spec, h)]
    cones = [c for d in directions(solid) for c in feat.lone_cones(_Frame(solid, d).solid) if c['axis'] == 'Z']
    if not hs and not cones:
        return []
    done = set().union(*[getattr(s, 'slant_done', set()) for s in sheets])
    recs = [r for s in sheets for r in (getattr(s, 'draft', None) or {}).get('recs', [])]

    def noted(f, h):                                     # a note the agent put on the hole itself
        for r in recs:
            if r['kind'] == 'note' and any(c in str(r.get('text')) for c in '⌀M#'):
                q = np.array([np.asarray(r['points'][0], float) @ a for a in (f.r, f.u, f.c)])
                if np.hypot(*(q - h['base'])[:2]) <= 1.6 * max(h['segs']) and h['lo'] - .2 <= q[2] <= h['hi'] + .2:
                    return True
        return False
    out = []; bad = {}
    for f, h in hs:
        if h['id'] not in done and not noted(f, h):
            bad[round(h['dia'], 3)] = bad.get(round(h['dia'], 3), 0) + 1
    for d, n in sorted(bad.items()):
        out.append(_entry('21c', 'slant_hole_not_called_out', None, _count(f"⌀{dwg.dlen(d)}", n) + ' at a slant',
                          fix="no view shows it whole or has room: add a section, or 'slant_views': True on an extra sheet"))
    out += [_entry('21c', 'slant_hole_not_called_out', None, f"⌀{dwg.dlen(2 * max(c['r0'], c['r1']))} X {dwg.fmt(2 * c['half'], 0)}° cone at a slant",
                   fix='it has no straight bore: give it in a section or a note') for c in cones]
    if not by_model and not any(r['kind'] == 'ang' for r in recs):
        out.append(_entry('21c', 'slant_hole_not_located', None, f"{len(hs) + len(cones)} hole(s) at a slant",
                          fix='give the angle and the centre of the mouth in a view that shows the hole side-on, or add a note that the 3D model defines them'))
    return out
