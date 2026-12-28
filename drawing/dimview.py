"""Dimensions only where their feature can clearly be seen (DRAWING-RULES 49, 51; the owner, 2026-12-22).

The owner could not tell what "NOTCH 42.1" pointed at on ST185-FB-109 rev M: in the end view the far end's notch (top 41.3)
sat right behind the near one and the ordinate line ran across the wall almost on top of a dashed hidden line. His rule:
"Dims must only be placed in views where the feature can clearly be seen. I.e. a view where the feature would have been
created or sketched, typically. Some exceptions are section views, and detail views for complex holes or features, and
similar".

`check` tests every dimension the spec placed on a standard view (linear, ordinate, note leader, hole table tag, angle;
section views and details are the owner's exceptions and are not tested) and returns one entry per problem for
`<pdf>.checks.json` 'unclear_dims':

    hidden        the point the dimension measures to is behind the part in that view (exact B-rep ray casts toward the
                  viewer, just around the point: every ray meets a face nearer the viewer)
    behind        another model edge, nearer or farther from the viewer, runs right beside the point parallel to the
                  measured edge, offset along the measured direction by `clear_min` to `clear_gap` page mm (defaults
                  0.3 and 1.2; closer prints as one line): two features line up behind each other and the reader cannot tell which one is meant.
                  Only an edge the view prints counts: one covered by solid counts only where hidden lines are drawn
    along_dashed  a dimension or ordinate line runs along a dashed line (hidden or tangent edge) of the view, closer than
                  `dash_gap` page mm (default 0.8) for `dash_len` page mm or more (default 3.0), so the two read as one
    angle_not_true  an angle whose sides are not parallel to the screen: the view shows another angle than the model has
    name_unclear  an ordinate name is a feature with two edges (NOTCH, SLOT, TAB ...) with no word saying which edge or the
                  centre is meant: write NOTCH TOP, SLOT LEFT, TAB CTR (DRAWING-RULES 51)

A warning, never a failed build: the agent moves the dimension to the view where the feature is sketched, or a section or
detail, before the drawing goes out (cad-drawing step 5). One dimension the owner accepts as it is takes `'clear_ok': True`
in its options; spec `clear_view_check: False` turns the whole check off; `clear_gap`, `clear_min`, `dash_gap`, `dash_len` and
`ord_feature_words` / `ord_edge_words` (lists) tune it in the spec. Exact B-rep geometry only, never a mesh.
"""
import re

import numpy as np

import dwg
from dwg import warned

CLEAR_GAP = 1.2        # page mm: another edge this close to the point reads as the same place
CLEAR_MIN = 0.3        # page mm: closer than this the two print as one line (a curved face running into the edge)
DEPTH_TOL = 0.5        # model mm: edges closer than this in depth are the same feature's own edges (a chamfer, a lip step)
HIDE_TOL = 0.2         # model mm: a face this much nearer the viewer than the point covers it
RAY_EPS = 0.05         # model mm: the rays are cast this far either side of the point
SEE_LEN = 3.0          # page mm: an edge that shows this close to the point still prints beside it
DASH_GAP = 0.8         # page mm
DASH_LEN = 3.0         # page mm

# features that have two edges across the measured direction: the name must say which edge (or the centre) is meant
FEATURE_WORDS = ('NOTCH', 'SLOT', 'POCKET', 'TAB', 'RIB', 'RECESS', 'SADDLE', 'TROUGH', 'HOOK', 'LAND', 'GROOVE', 'CUTOUT',
                 'OPENING', 'WINDOW', 'RELIEF', 'BOSS', 'KEYWAY', 'CHANNEL', 'BAR', 'LUG', 'EAR', 'FLANGE', 'BEAD')
EDGE_WORDS = ('TOP', 'BOTTOM', 'LEFT', 'RIGHT', 'FRONT', 'BACK', 'END', 'EDGE', 'SIDE', 'FACE', 'CTR', 'CENTER', 'CENTRE',
              'CL', 'BASE', 'RIM', 'INSIDE', 'OUTSIDE', 'INNER', 'OUTER', 'UPPER', 'LOWER', 'NEAR', 'FAR', 'START', 'FLOOR',
              'ROOT', 'TIP', 'MOUTH', 'AXIS', 'R', '⌀')


def _words(name):
    return set(re.findall(r"[A-Z0-9⌀]+", str(name).upper()))


def name_unclear(name, feature_words=FEATURE_WORDS, edge_words=EDGE_WORDS):
    """True when an ordinate name is a two-edged feature (NOTCH) with no word for the edge or centre meant (NOTCH TOP)."""
    w = _words(name)
    return bool(w & set(feature_words)) and not (w & set(edge_words))


def name_hint(name, axis):
    n = str(name).strip()
    return (f"{n} TOP or {n} BOTTOM" if axis == 'v' else f"{n} LEFT, {n} RIGHT or {n} CTR")


class _ViewGeom:
    """one view's model edges as 3D segments (for 'behind') and its nearest-face ray caster (for 'hidden')."""

    def __init__(self, solid, v):
        import dwg
        self.v = v
        A, B = [], []
        for e in solid.edges():
            p = dwg._edge_pts3d(e.wrapped, 0.01)
            if p is None or len(p) < 2:
                continue
            A.append(p[:-1]); B.append(p[1:])
        self.A = np.vstack(A) if A else np.zeros((0, 3))
        self.B = np.vstack(B) if B else np.zeros((0, 3))
        self.nf = dwg._NearestFace(solid, v.c, v.r, v.u)

    def hidden(self, p):
        """True when every ray just around model point p meets a face nearer the viewer than p."""
        v = self.v
        a, b = float(p @ v.r), float(p @ v.u)
        h = float(p @ v.c)
        for da, db in ((0, 0), (RAY_EPS, 0), (-RAY_EPS, 0), (0, RAY_EPS), (0, -RAY_EPS)):
            top = self.nf.height(a + da, b + db)
            if top is None or top <= h + HIDE_TOL:
                return False
        return True

    def behind(self, p, gap_pg, min_pg=CLEAR_MIN, axis=None):
        """(page distance, depth difference) of the nearest other edge that lines up with point p in this view, or None.
        axis 0 (u) or 1 (v): the direction the dimension measures; only an edge that runs across it (within 20 deg) and
        is offset along it, right beside the point, can be read as the measured feature (a parallel line a hair away).
        With no axis any direction counts."""
        if not len(self.A):
            return None
        v = self.v
        A, B = self.A, self.B
        d3 = B - A
        L2 = np.einsum('ij,ij->i', d3, d3)
        # an edge through the point itself is the feature's own edge
        t3 = np.clip(np.einsum('ij,ij->i', p - A, d3) / np.where(L2 > 1e-18, L2, 1.0), 0, 1)
        own = np.linalg.norm(A + t3[:, None] * d3 - p, axis=1) < 0.05
        a2 = np.c_[A @ v.r, A @ v.u]; b2 = np.c_[B @ v.r, B @ v.u]; q = np.array([p @ v.r, p @ v.u])
        d2 = b2 - a2
        l2 = np.einsum('ij,ij->i', d2, d2)
        t = np.clip(np.einsum('ij,ij->i', q - a2, d2) / np.where(l2 > 1e-18, l2, 1.0), 0, 1)
        off = (a2 + t[:, None] * d2 - q) * v.scale              # page offset from the point to the edge's nearest point
        dist = np.linalg.norm(off, axis=1)
        depth = (A + t[:, None] * d3) @ v.c - float(p @ v.c)
        # an edge seen end-on (a dot in the view) draws nothing, so it cannot be mistaken for the feature
        ok = (~own) & (l2 * v.scale ** 2 > 1e-6) & (np.abs(depth) > DEPTH_TOL)
        if axis is None:
            ok &= (dist > min_pg) & (dist < gap_pg)
        else:
            along = np.abs(off[:, axis]); across = np.abs(off[:, 1 - axis])
            ln = np.sqrt(np.where(l2 > 0, l2, 1.0))
            runs_across = np.abs(d2[:, axis]) / ln <= np.sin(np.radians(20))
            ok &= runs_across & (along > min_pg) & (along < gap_pg) & (across < 0.5)
            dist = along
        for k in sorted(np.flatnonzero(ok), key=lambda i: dist[i]):
            if self.printed(A[k], B[k], A[k] + t[k] * d3[k]):
                return float(dist[k]), float(depth[k])
        return None

    def printed(self, a, b, m):
        """True when the view prints a line for the model edge a-b near its point m. A view with hidden lines (dashed or
        solid) prints every edge; any other view leaves out an edge that is behind solid at m and SEE_LEN page mm around it."""
        if self.v.mode in ('hlv', 'wire'):
            return True
        d = b - a
        flat = float(np.hypot(d @ self.v.r, d @ self.v.u)) * self.v.scale      # the edge's length on the page
        at = float((m - a) @ d / (d @ d))
        return any(not self.hidden(a + min(max(at + o / flat, 0.0), 1.0) * d) for o in (0, SEE_LEN / 2, -SEE_LEN / 2, SEE_LEN, -SEE_LEN))


def _dashed_lines(v):
    """the view's dashed lines on the page: hidden edges (hidden lines visible mode) and tangent edges."""
    out = []
    if v.mode == 'hlv':
        out += v.hid
    if v.mode != 'shaded':
        out += v.tan
    return [np.array([v.uv2pg(q) for q in p]) for p in out if len(p) >= 2]


def _along_dashed(items, dashed, box, gap, min_len):
    """the longest run (page mm) of the dimension's own lines, inside the view's box, closer than gap to one dashed line."""
    from shapely.geometry import LineString, box as sbox
    if not dashed:
        return 0.0
    B = sbox(*box)
    D = [LineString(d) for d in dashed]
    best = 0.0
    for it in items:
        if it[0] != 'pl' or len(it[1]) < 2:
            continue
        seg = LineString(it[1]).intersection(B)
        if seg.is_empty or seg.length < min_len:
            continue
        zone = seg.buffer(gap, cap_style=2)
        for d in D:
            if not d.intersects(zone):
                continue
            best = max(best, d.intersection(zone).length)
    return best


def _axis(r):
    """0 (u, across the view) or 1 (v, up it): the direction a record measures; None when unknown."""
    if r['kind'] == 'ord':
        return {'u': 0, 'v': 1}.get(r.get('axis'))
    if r['kind'] == 'lin':
        return {'h': 0, 'v': 1}.get((r.get('orient') or '')[:1])
    return None


def _angle(a, b):
    return float(np.degrees(np.arccos(np.clip(a @ b / max(np.linalg.norm(a) * np.linalg.norm(b), 1e-12), -1, 1))))


def at_sharp_corner(v, pg, tol=.4):
    """True where two straight lines the view draws solid would meet if carried on: the sharp point of a bent or a rounded
    corner. A formed size runs to it, the mold line (DRAWING-RULES 79), and no line is drawn there."""
    dirs = []
    for p in v.vis:
        if len(p) < 2:
            continue
        q = np.array([v.uv2pg(x) for x in p], float); d = q[-1] - q[0]; n = float(np.linalg.norm(d))
        if n < 1.0 or np.abs((q - q[0]) @ np.array([-d[1], d[0]]) / n).max() > .02:      # straight lines only: every point near a circle is on two of its tangents
            continue
        d /= n; w = np.asarray(pg, float) - q[0]; along = float(w @ d)
        if abs(w[0] * d[1] - w[1] * d[0]) < tol and (along < tol or along > n - tol):
            dirs.append(d)
    return any(abs(a[0] * b[1] - a[1] * b[0]) > .34 for i, a in enumerate(dirs) for b in dirs[i + 1:])


def typed_hidden(V, solid, typed, skip_views=(), spec=None):
    """typed sizes an ordinate drawing turned into ordinate lines (typed: [(view, name, points, options)]), with an end that is on
    no line the view draws solid, at no hole centre and not the sharp point of a bent or rounded corner: the floor inside a closed
    box, say. [{view, dim, point, fix}]. A
    warning in the check report, never an open item, because an engineer typed the size."""
    spec = spec or {}
    if spec.get('clear_view_check') is False:
        return []
    marks, out = {}, []
    for vn, name, pts, opts in typed:
        v = V.get(vn)
        if v is None or vn == 'iso' or vn in skip_views or (opts or {}).get('clear_ok'):
            continue
        for p in (np.asarray(p, float) for p in pts):
            pg = np.asarray(v.P(p), float)
            if dwg.on_visible(v, pg) or at_sharp_corner(v, pg):
                continue
            if vn not in marks:
                marks[vn] = [np.asarray(c, float) for c, _, _ in dwg.circle_marks(solid, v)]
            if not any(np.linalg.norm(c - pg) < .4 for c in marks[vn]):
                out.append(dict(view=vn, dim=name, point=[round(float(x), 3) for x in p],
                                fix='no line this view draws is at the point the typed size runs to: type it in the view that shows the feature, or in a section'))
    return out


def check(sh, V, solid, records, skip_views=(), spec=None):
    """the 'unclear_dims' entries for one sheet (see the module text). records: [{kind, view, name, value, points, items,
    axis, opts}] as part._part_sheet and partdims record them."""
    spec = spec or {}
    if spec.get('clear_view_check') is False:
        return []
    gap = float(spec.get('clear_gap', CLEAR_GAP)); gmin = float(spec.get('clear_min', CLEAR_MIN))
    dgap = float(spec.get('dash_gap', DASH_GAP)); dlen = float(spec.get('dash_len', DASH_LEN))
    fw = tuple(w.upper() for w in spec.get('ord_feature_words', FEATURE_WORDS))
    ew = tuple(w.upper() for w in spec.get('ord_edge_words', EDGE_WORDS))
    geo, dashed, out = {}, {}, []
    for r in records:
        vn = r['view']
        v = V.get(vn)
        if v is None or vn == 'iso' or vn in skip_views or (r.get('opts') or {}).get('clear_ok'):
            continue
        if vn not in geo:
            try:
                geo[vn] = _ViewGeom(solid, v)
            except Exception as e:      # never lose a drawing over the check itself
                warned('49', f"clear-view check skipped in view {vn}: {e}")
                geo[vn] = None
            dashed[vn] = _dashed_lines(v)
        g = geo[vn]
        base = dict(view=vn, dim=r.get('name') or r.get('value') or r['kind'], kind=r['kind'], value=r.get('value'))
        for p in r.get('points') or []:
            p = np.asarray(p, float)
            if g is None:
                break
            if g.hidden(p):
                out.append(dict(base, problem='hidden', point=[round(float(x), 3) for x in p],
                                fix='behind the part in this view: dimension it where it is sketched, or in a section or detail'))
                continue
            if r['kind'] in ('ord', 'lin'):
                b = g.behind(p, gap, gmin, _axis(r))
                if b:
                    out.append(dict(base, problem='behind', point=[round(float(x), 3) for x in p], gap_mm=round(b[0], 2),
                                    depth_mm=round(abs(b[1]), 2),
                                    fix=f"another edge {b[0]:.2f} mm away on the page, {abs(b[1]):.1f} mm "
                                        f"{'behind' if b[1] < 0 else 'in front'}: dimension each where it can be told apart"))
        if r.get('legs'):
            q = [np.asarray(p, float) - np.asarray(r['points'][0], float) for p in r['legs']]
            true, seen = (_angle(*x) for x in (q, [np.array([p @ v.r, p @ v.u]) for p in q]))
            if abs(true - seen) > .1:
                out.append(dict(base, problem='angle_not_true', fix=f"{true:.1f} deg in the model, {seen:.1f} on this view: its two sides are not "
                                "parallel to the screen. Give it in a view or section that looks straight at it, or take all three points at one depth"))
        if r['kind'] in ('ord', 'lin') and r.get('items'):
            run = _along_dashed(r['items'], dashed.get(vn) or [], v.bbox(), dgap, dlen)
            if run >= dlen:
                out.append(dict(base, problem='along_dashed', run_mm=round(run, 1),
                                fix='the dimension line runs on a dashed line: move it to another view, or a section'))
        if r['kind'] == 'ord' and r.get('name') and not r.get('origin') and name_unclear(r['name'], fw, ew):
            out.append(dict(base, problem='name_unclear', fix=f"say which edge: {name_hint(r['name'], r.get('axis'))}"))
    return out
