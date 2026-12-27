"""Drafting-practice checks on a part drawing (DRAWING-RULES 109; rules 13a, 21b, 21c, 47-50, 53, 62-64, 72, 107).

The owner's drawing reviews left some rules only a reader could check. The ones that geometry or the printed words can
decide are tested here and listed under `drafting_warnings` in `<pdf>.checks.json`, one entry each: rule, problem, sheet,
view, dim and fix. A warning, never a failed build: the agent fixes each one before the drawing goes out.

    snap_no_detail    47  a label names a snap feature (SNAP, CATCH, LATCH, BARB, BUMP) and the drawing has no detail and
                          no section
    over_bumps        47  a size given over the bumps
    near_equal        48  two sizes, or two unnamed overall ordinates, print closer than `near_gap` page mm at both ends
    dim_on_part       49  a dimension's or note's text sits on a view of the part
    order             49  a shorter dimension sits outside a longer one that spans it
    duplicate     49, 107 the same size, or the same named ordinate, is given twice
    mixed_methods     50  ordinates and linear dimensions on standard views of one sheet
    slot_no_width     53  a slot's width (or end radius) is printed nowhere
    slot_not_located  53  no dimension gives the centre of a slot's end radius
    slot_overall      53  a typed size gives a slot's overall length, not the distance between its radius centres
    ext_crosses       62  extension lines cross more of the view than they would on its other side
    far_side          62  the dimension sits on the far side of the view from its feature
    runs_on_edge  62, 107 an extension line is drawn along the edge it measures: it starts at the edge's far end
    leader_off        63  a leader ends off the part
    leader_wrong_size 63  a radius or diameter callout ends on something that is not that size
    leader_not_floor  63  a note about a FLOOR does not end on a face seen square-on in that view
    angled_hole_not_called_out 21c  a hole in an angled face has no callout on any sheet
    angled_hole_on_oval       21c  the spec sizes it where a standard view shows it as an oval (a note there is left off)
    angled_step_not_called_out 21c  a step or a depth of it differs round its mouth, so no number is printed
    aux_arrow_not_clear       21c  the viewing arrow of an auxiliary view has no clear place at its face
    angled_hole_not_located   21c  no angle on the drawing and no note that the 3D model gives its place and angle
    hole_step_not_called_out  21b  a countersink, taper or wider bore was found in a hole and its callout does not give it
    no_model_note     64  sizes are left to the 3D model and no note says so
    text_overlap     13a  text is printed over other text
    line_over_text   13a  an extension line or the part itself runs through a text (a leader: 27a, a warning)
    angle_text_close  72  other text is closer than `angle_gap` page mm to an angle's text

Section views and details are not tested for 48-50 and 62-63 (they are drawn to show what a standard view cannot). One
dimension the owner accepts takes `'draft_ok': True` in its options; spec `drafting_ok: ['order', ...]` drops a kind of
problem and `drafting_check: False` turns the whole check off. `near_gap` (1.0), `angle_gap` (1.0) tune it in the spec.
Exact B-rep geometry only, never a mesh.
"""
import re

import numpy as np

import dwg
import feat

NEAR_GAP = 1.0         # page mm: two sizes whose ends are both this close cannot be told apart
ANGLE_GAP = 1.0        # page mm of clear space round an angle's text
FAR_RUN = 5.0          # page mm: an extension line this much longer over the view than on the other side is on the far side
ON_EDGE = 3.0          # page mm of an extension line drawn on top of a visible line
TOL = 0.03             # model mm: the same position
SNAP = re.compile(r"(?<![A-Z])(SNAPS?|CATCH(?:ES)?|LATCH(?:ES)?|BARBS?|BUMPS?)(?![A-Z])", re.I)
OVER_BUMPS = re.compile(r"\bOVER\s+(?:THE\s+)?(?:\w+\s+)?BUMPS?\b", re.I)
SIZE = re.compile(r"(?<![A-Z0-9])(⌀|Ø|R)\s*(\d*\.?\d+)", re.I)
MODEL_NOTE = re.compile(r"\bMODEL\b", re.I)
WHERE = {'below': 'below', 'above': 'above', 'left': 'left of', 'right': 'right of'}
OPPOSITE = {'below': 'above', 'above': 'below', 'left': 'right', 'right': 'left'}


def _entry(rule, problem, view, dim, fix, **kw):
    return dict(rule=rule, problem=problem, view=view, dim=str(dim).split('\n')[0], fix=fix, **kw)


def failed(e):
    """the entry that says the check itself broke, so an empty list always means checked and clean."""
    return _entry('109', 'check_failed', None, repr(e), 'report it: the drafting check did not run here')


def unread_steps(spec):
    """countersinks and counterbores the hole callouts found and could not print (part.hole_callouts, DRAWING-RULES 21b)."""
    view = dict(dict(Z='top', X='right', Y='front'), **(spec.get('hole_view') or {}))
    return [_entry('21b', 'hole_step_not_called_out', view[ax], (f"{n}X " if n > 1 else '') + what,
                   fix=f"not on the drawing ({why}): size it in spec 'hole_text', a note or a section, or ask the user")
            for ax, what, why, n in spec.get('_hole_unread') or []]


def hidden_chamfers(hidden):
    """chamfers of a group that is called out, which no view on the sheet shows: the count leaves them out (DRAWING-RULES 54), so they
    are listed. [(view of the group, text, how many)]"""
    return [_entry('54', 'chamfer_not_shown', vn, (f"{n}X " if n > 1 else '') + t, fix='no view on the sheet shows it, so no count covers it: add the view that does')
            for vn, t, n in hidden]


def thin_floors(spec):
    """blind holes whose floor, or the wall to the hole facing them, is thinner than feat.THIN: the depth prints, never THRU
    (DRAWING-RULES 21a), and the engineer is told, because metal that thin is most likely a slip in the model."""
    view = dict(dict(Z='top', X='right', Y='front'), **(spec.get('hole_view') or {}))
    return [_entry('21a', 'hole_floor_thin', view[ax], (f"{n}X " if n > 1 else '') + what, floor_mm=t,
                   fix=f"{t:g} mm of metal closes this hole, so it prints its depth, not THRU: if it should go through, fix the model")
            for ax, what, t, n in spec.get('_hole_thin') or []]


def two_leaders(sh, V, recs):
    """rule 21d: a hole gets one leader in a view. A typed size on a hole that already has a callout is a second one."""
    from auxview import SIZED
    out = []; said = list(getattr(sh, 'hole_leaders', []))
    for r in recs:
        if r['kind'] != 'note' or not SIZED.search(str(r.get('text') or r['name'])):
            continue
        tip = V[r['view']].P(np.asarray(r['points'][0], float))
        first = next((t for vn, c, rad, t in said if vn == r['view'] and np.linalg.norm(tip - c) <= rad + .6), None)
        if first is not None:
            out.append(_entry('21d', 'two_leaders_on_a_hole', r['view'], r['name'], other=first,
                              fix="one leader per hole: take this note off, or word the hole's own callout with spec 'hole_text'"))
        said.append((r['view'], tip, .4, r['name']))
    return out


def _overlap(a, b, gap=0.0):
    return a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap


def silhouette(v):
    """the view's outline on the page with its holes filled, or None."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union
    ls = [LineString(p) for p in v.drawn_lines()]
    if not ls:
        return None
    g = unary_union(ls).buffer(0.05)
    polys = [g] if g.geom_type == 'Polygon' else list(g.geoms)
    return unary_union([Polygon(p.exterior) for p in polys])


# ---------------- one dimension's own lines ----------------
def _ext_segs(v, points, orient, at):
    """the two extension lines of a linear dimension at page position `at`, as dwg.dim_lin draws them."""
    k = 1 if orient == 'h' else 0
    out = []
    for p in points:
        a = v.P(np.asarray(p, float)); b = a.copy(); s = 1 if at > a[k] else -1
        a[k] += s * dwg.EXT_GAP; b[k] = at
        out.append((v.P(np.asarray(p, float)), a, b))
    return out


def _crossings(segs, lines):
    """how often the extension lines cross the view's drawn lines; a circle round the measured point (the hole a dimension
    locates) does not count."""
    from shapely.geometry import LineString
    n = 0
    for p, a, b in segs:
        s = LineString([a, b])
        for q, g in lines:
            if g.crosses(s) and (len(q) < 3 or np.ptp(np.linalg.norm(q - p, axis=1)) > 0.1):
                x = g.intersection(s)
                n += len(getattr(x, 'geoms', [x]))
    return n


def _run(v, segs, k):
    """page mm the extension lines run over the view's own box."""
    b = v.bbox()
    return sum(max(0.0, min(max(p[k], q[k]), b[k + 2]) - max(min(p[k], q[k]), b[k])) for _, p, q in segs)


def _on_edge(a, b, lines):
    """page mm of segment a-b drawn on top of the view's visible straight lines."""
    from shapely.geometry import LineString
    s = LineString([a, b])
    if s.length < ON_EDGE:
        return 0.0
    zone = s.buffer(0.08, cap_style=2)
    return max([g.intersection(zone).length for _, g in lines if g.intersects(zone)] or [0.0])


# ---------------- one sheet ----------------
def _side_checks(v, vn, r, lines, out):
    """rules 62 and 107 for one linear dimension or one named ordinate."""
    k = 1 if (r['kind'] == 'lin' and r['orient'] == 'h') or (r['kind'] == 'ord' and r.get('axis') == 'u') else 0
    side = r.get('side'); b = v.bbox()
    if side not in OPPOSITE or not r.get('items'):
        return
    pl = [it[1] for it in r['items'] if it[0] == 'pl']
    if not pl:
        return
    if r['kind'] == 'ord':
        a, e = np.asarray(pl[0][0], float), np.asarray(pl[0][1], float)
        drawn = [(v.P(np.asarray(r['points'][0], float)), a, e)]; at = e[k]
    else:
        at = float(r['at']); drawn = _ext_segs(v, r['points'], r['orient'], at)
    name = r.get('name') or r.get('value')
    on = max(_on_edge(a, e, lines) for _, a, e in drawn)
    if on >= ON_EDGE:
        out.append(_entry('62, 107', 'runs_on_edge', vn, name, on_mm=round(on, 1),
                          fix=f"start the extension line at the end of the edge nearest the {side} side"))
        return                                     # started at the near end, it crosses nothing on its way
    if r['kind'] == 'ord' and side in ('below', 'left'):
        return                                     # rule 50 puts every ordinate at the 0,0 corner
    other = b[k] - (at - b[k + 2]) if side in ('above', 'right') else b[k + 2] + (b[k] - at)
    if r['kind'] == 'ord':
        p = drawn[0][0]; q = p.copy(); q[k] += (1 if other > p[k] else -1) * dwg.EXT_GAP; w = p.copy(); w[k] = other
        flip = [(p, q, w)]
    else:
        flip = _ext_segs(v, r['points'], r['orient'], other)
    n0, n1 = _crossings(drawn, lines), _crossings(flip, lines)
    r0, r1 = _run(v, drawn, k), _run(v, flip, k)
    if n1 < n0:
        out.append(_entry('62', 'ext_crosses', vn, name, crossings=n0, other_side=n1,
                          fix=f"put it {WHERE[OPPOSITE[side]]} the view: its extension lines cross {n1} line(s) there, {n0} here"))
    elif n1 == n0 and r0 - r1 > FAR_RUN:
        out.append(_entry('62', 'far_side', vn, name, fix=f"put it {WHERE[OPPOSITE[side]]} the view, the side nearest its feature"))


def _leader_checks(v, vn, r, sil, cyls, solid, out):
    """rule 63: a note's leader ends on the part, and on the feature its text names."""
    from shapely.geometry import Point
    p = np.asarray(r['points'][0], float); pg = v.P(p); name = r['name']
    if sil is not None and sil.distance(Point(pg)) > 0.4:
        out.append(_entry('63', 'leader_off', vn, name, fix='end the leader on the feature it names'))
        return
    text = str(r.get('text') or name)
    m = SIZE.findall(text)
    if m:
        kind, val = m[0]
        rad = float(val) * (25.4 if dwg.units_key(dwg.UNITS) == 'in' else 1.0) / (1 if kind.upper() == 'R' else 2)
        eps = (0.0051 * 25.4 if dwg.units_key(dwg.UNITS) == 'in' else 0.051)
        same = [c for c in cyls if abs(c['r'] - rad) <= eps]

        def at(c):
            t = float(p @ c['d']); rho = float(np.linalg.norm(p - c['base'] - t * c['d']))
            full = kind.upper() != 'R'
            return c['t0'] - 0.2 <= t <= c['t1'] + 0.2 and (rho <= c['r'] + 0.2 if full else abs(rho - c['r']) <= 0.2)
        if same and not any(at(c) for c in same):
            out.append(_entry('63', 'leader_wrong_size', vn, name, fix=f"end the leader on the {kind}{val} feature"))
    if re.search(r'\bFLOOR\b', text, re.I):
        from build123d import GeomType, Vector
        q = Vector(*p); bb = solid.bounding_box()
        top = max(float(np.array([x, y, z]) @ v.c) for x in (bb.min.X, bb.max.X) for y in (bb.min.Y, bb.max.Y) for z in (bb.min.Z, bb.max.Z))
        ok = float(p @ v.c) < top - 0.05 and any(f.geom_type == GeomType.PLANE and f.distance_to(q) < 0.05
                 and abs(abs(np.array(tuple(f.normal_at())) @ v.c) - 1) < 1e-4 for f in solid.faces())
        if not ok:
            out.append(_entry('63', 'leader_not_floor', vn, name, fix='end the leader on the floor, not the wall beside it'))


def _near_equal(v, vn, recs, edge_ords, gap, out):
    """rule 48: two different sizes that look the same at the sheet scale."""
    lins = [r for r in recs if r['kind'] == 'lin']
    for i, a in enumerate(lins):
        for b in lins[i + 1:]:
            if a['orient'] != b['orient'] or a['value'] == b['value']:
                continue
            k = 0 if a['orient'] == 'h' else 1
            sa = sorted(v.P(np.asarray(p, float))[k] for p in a['points'])
            sb = sorted(v.P(np.asarray(p, float))[k] for p in b['points'])
            d = max(abs(sa[0] - sb[0]), abs(sa[1] - sb[1]))
            if TOL * v.scale < d < gap:
                ends = [sorted(float(v.uv(p)[k]) for p in r['points']) for r in (a, b)]
                at = [x for lo, hi in zip(*ends) if abs(lo - hi) > TOL for x in (lo, hi)]      # the ends that differ
                out.append(_entry('48', 'near_equal', vn, f"{a['value']} / {b['value']}", gap_mm=round(d, 2),
                                  axis='xy'[k], at=at,
                                  fix='show the small step in a detail or on named ordinate lines'))
    for axis, vals in (edge_ords or {}).items():
        for lo, hi in zip(vals, vals[1:]):
            d = (hi - lo) * v.scale
            if TOL * v.scale < d < gap:
                out.append(_entry('48', 'near_equal', vn, f"{axis} ordinates {dwg.dlen(hi - lo)} apart", gap_mm=round(d, 2),
                                  axis=axis, at=[lo, hi], fix='show the small step in a detail or on named ordinate lines'))


def _order(v, vn, recs, out):
    """rule 49: on one side of a view, longer dimensions go outside shorter ones."""
    lins = [r for r in recs if r['kind'] == 'lin']
    for a in lins:                  # a: the longer one, nearer the view
        for b in lins:
            if a is b or a['orient'] != b['orient'] or a.get('side') != b.get('side'):
                continue
            k = 0 if a['orient'] == 'h' else 1
            c = (v.bbox()[k ^ 1] + v.bbox()[(k ^ 1) + 2]) / 2
            if abs(a['at'] - c) >= abs(b['at'] - c) - 0.5:
                continue
            sa = sorted(v.P(np.asarray(p, float))[k] for p in a['points'])
            sb = sorted(v.P(np.asarray(p, float))[k] for p in b['points'])
            if sa[1] - sa[0] > sb[1] - sb[0] + 0.1 and sa[0] <= sb[0] + 0.1 and sa[1] >= sb[1] - 0.1:
                out.append(_entry('49', 'order', vn, f"{b['value']} outside {a['value']}",
                                  fix='swap them: the longer dimension goes outside the shorter'))


def angle_text(sh, gap=ANGLE_GAP):
    """rule 72: text closer than gap to an angle's own text, on views and in details."""
    f0, f1 = getattr(sh, 'frame_span', (0, 0))
    tx = [(it, dwg._text_box(it)) for i, it in enumerate(sh.items)
          if it[0] == 'tx' and str(it[3]).strip() and not f0 <= i < f1]
    ang = getattr(sh, 'ang_texts', [])
    out = []; seen = set()
    for a, ba in tx:
        if not any(a is q for q in ang):
            continue
        for b, bb in tx:
            key = frozenset((id(a), id(b)))
            if a is b or key in seen or not _overlap(ba, bb, gap):
                continue
            seen.add(key)
            out.append(_entry('72', 'angle_text_close', None, f"{a[3]} / {b[3]}",
                              fix='move the linear dimension to the open side, clear of the angle'))
    return out


def text_overlaps(sh):
    """rule 13a: dimension, callout and note text printed over other text, or with a line drawn through it (an
    extension line, the part; one-letter marks such as a table origin's X and Y sit on lines on purpose). One entry for each kind with the first ten. Text round an angle is `angle_text`'s."""
    from shapely.geometry import LineString
    from shapely.strtree import STRtree
    f0, f1 = getattr(sh, 'frame_span', (0, 0))
    ang = getattr(sh, 'ang_texts', [])
    tx = []; lines = []; led = dwg.leader_lines(sh)      # a leader over a text is a warning of its own (27a, dwg.leader_crossings)
    for i, it in enumerate(sh.items):
        if f0 <= i < f1:
            continue
        if it[0] == 'pl' and len(it[1]) > 1 and i not in led:
            lines.append(LineString(np.vstack([it[1], it[1][:1]]) if it[3] else it[1]))
        if it[0] != 'tx' or not str(it[3]).strip() or any(it is q for q in ang):
            continue
        if not (len(it) > 9 and it[9]):                                        # a masked text blanks what is under it
            tx.append((str(it[3]).split('\n')[0], dwg.text_shape(it, .3 * it[4], .2)))      # the box leaves line spacing round the letters
    out = []
    hits = [f"{a[0]} / {b[0]}" for i, a in enumerate(tx) for b in tx[i + 1:] if _overlap(a[1].bounds, b[1].bounds) and a[1].intersection(b[1]).area > 0]
    if hits:
        out.append(_entry('13a', 'text_overlap', None, hits[0], count=len(hits), items=hits[:10],
                          fix='move one of each pair, or give the crowded features a larger view or a detail'))
    if lines and tx:
        tree = STRtree(lines); hits = []
        for t, g in tx:
            if len(t.strip()) > 1 and any(lines[k].intersection(g).length > 1.0 for k in tree.query(g)):
                hits.append(t)
        if hits:
            out.append(_entry('13a', 'line_over_text', None, hits[0], count=len(hits), items=hits[:10],
                              fix='move the text clear, or give the crowded features a larger view or a detail'))
    return out


def sheet(sh, V, recs, spec, solid, secslot=None):
    """the problems one part sheet shows on its own; what the whole drawing decides is in `drawing`. Leaves what that
    needs in sh.draft."""
    from shapely.geometry import LineString, box as sbox
    if spec.get('drafting_check') is False:
        sh.draft = None
        return []
    recs = [r for r in recs if r['view'] in V and r['view'] not in ('iso', secslot)]
    live = [r for r in recs if not (r.get('opts') or {}).get('draft_ok')]
    out = []; geo = {}; sils = {k: silhouette(v) for k, v in V.items()}
    cyls = feat.cyl_faces(solid) if any(r['kind'] == 'note' for r in live) else []
    cyls = [c for c in cyls if c['kind'] == 'cyl']
    for r in live:
        vn = r['view']; v = V[vn]
        if vn not in geo:
            geo[vn] = [(q, LineString(q)) for q in (np.array([v.uv2pg(x) for x in p]) for p in v.vis if len(p) > 1)]
        if r['kind'] in ('lin', 'ord'):
            _side_checks(v, vn, r, geo[vn], out)
        elif r['kind'] == 'note':
            _leader_checks(v, vn, r, sils[vn], cyls, solid, out)
        if r['kind'] in ('lin', 'ord', 'note'):
            for it in r.get('items') or []:
                if it[0] != 'tx' or not str(it[3]).strip():
                    continue
                b = sbox(*dwg._text_box(it))
                hit = [k for k, s in sils.items() if s is not None and s.intersection(b).area > 0.5]
                if hit:
                    out.append(_entry('49', 'dim_on_part', vn, r.get('name') or r.get('value'), on=hit[0],
                                      fix=f"move its text off the {hit[0]} view"))
    for vn in dict.fromkeys([r['view'] for r in live] + list(getattr(sh, 'edge_ords', {}))):
        rs = [r for r in live if r['view'] == vn]
        _near_equal(V[vn], vn, rs, getattr(sh, 'edge_ords', {}).get(vn), float(spec.get('near_gap', NEAR_GAP)), out)
        _order(V[vn], vn, rs, out)
    out += angle_text(sh, float(spec.get('angle_gap', ANGLE_GAP)))
    out += text_overlaps(sh)
    out += two_leaders(sh, V, live)
    # rule 50: one method on a sheet
    lin = [r for r in live if r['kind'] == 'lin']
    ords = getattr(sh, 'size_ord', False) or any(r['kind'] == 'ord' for r in recs)
    if ords and lin:
        out.append(_entry('50', 'mixed_methods', lin[0]['view'], ', '.join(str(r['value']) for r in lin[:6]), count=len(lin),
                          fix="give these as named ordinates, or set spec 'ordinates': True and the engine converts them"))
    sh.draft = dict(recs=live, rotate=repr(spec.get('rotate')), V=V)
    return out


# ---------------- the whole drawing ----------------
def slots(solid):
    """full-round slots: two half-round ends of one radius, facing each other across a gap. Each: axis, r, the two end
    centres (mm). Ends facing the wrong way (a rib between two U notches) and arcs under a half circle are left out."""
    half = [c for c in feat.cyl_faces(solid) if c['kind'] == 'cyl' and c['concave'] and c['r'] >= 0.6]
    ends = {}
    for c in half:                                 # a half circle may be cut into several faces
        k = (c['axis'], round(c['r'], 3), tuple(np.round(c['base'], 2)), round(c['t0'], 1), round(c['t1'], 1))
        e = ends.setdefault(k, dict(c, sweep=0.0)); e['sweep'] += c['span']
    E = [e for e in ends.values() if abs(e['sweep'] - np.pi) < 0.05]
    out = []; used = set()
    for i, a in enumerate(E):
        best = None
        for j, b in enumerate(E):
            if j <= i or i in used or j in used or a['axis'] != b['axis'] or abs(a['r'] - b['r']) > 1e-3:
                continue
            lo, hi = max(a['t0'], b['t0']), min(a['t1'], b['t1'])
            g = b['base'] - a['base']; L = float(np.linalg.norm(g))
            if hi - lo < 0.05 or L < 0.05:
                continue
            t = (lo + hi) / 2 * a['d']; u = g / L; n = np.cross(a['d'], u); mid = (a['base'] + b['base']) / 2 + t
            r = a['r']
            air = [mid, mid + 0.95 * r * n, mid - 0.95 * r * n, a['base'] + t - 0.95 * r * u, b['base'] + t + 0.95 * r * u]
            wall = [mid + (r + 0.05) * n, mid - (r + 0.05) * n, a['base'] + t - (r + 0.05) * u, b['base'] + t + (r + 0.05) * u]
            if any(feat.inside(solid, p) for p in air) or not all(feat.inside(solid, p) for p in wall):
                continue
            if best is None or L < best[0]:
                best = (L, j, mid)
        if best:
            used |= {i, best[1]}
            out.append(dict(axis=a['axis'], r=a['r'], ends=[a['base'], E[best[1]]['base']], mid=best[2]))
    return out


def _texts(sheets):
    out = []
    for sh in sheets:
        f0, f1 = getattr(sh, 'frame_span', (0, 0))
        out += [str(it[3]) for i, it in enumerate(sh.items) if it[0] == 'tx' and not f0 <= i < f1]
    return out


def _slot_checks(solid, sheets, texts, cuts=None):
    """rule 53. cuts: the openings the flat pattern sheet sizes and places (cutouts.Told)."""
    cover = {k: [] for k in 'XYZ'}
    for sh in sheets:
        for k, vals in getattr(sh, 'size_cover', {}).items():
            cover[k] += vals
    given = lambda k, x: any(abs(x - q) <= TOL for q in cover[k])
    num = lambda s: re.compile(r'(?<![\d.])' + re.escape(s) + r'(?![\d])')
    out = []; bad = {}
    for s in slots(solid):
        L = float(np.linalg.norm(s['ends'][1] - s['ends'][0])); size = [re.escape(dwg.dlen(v)) for v in (2 * s['r'], L + 2 * s['r'])]
        if any('SLOT' in t.upper() and re.search(rf'(?<![\d.]){size[0]}(?!\.?[1-9])[^X]*X\s*{size[1]}(?!\.?[1-9])', re.sub(r'\s+', ' ', t), re.I) for t in texts):
            bad.setdefault(('slot_overall', s['axis'], round(s['r'], 2)), []).append(s)
        if cuts and cuts.find(s['mid'], feat.AX[s['axis']]):
            continue
        r = s['r']; flat = [k for k in 'XYZ' if k != s['axis']]; key = (s['axis'], round(r, 2))
        w = {dwg.dlen(2 * r)}; rr = {dwg.dlen(r)}
        width = any(any(num(x).search(t) for x in w) or any(re.search(r'R\s*' + re.escape(x) + r'(?!\d)', t) for x in rr)
                    for t in texts)
        if not width:      # both sides of the slot on ordinates give its width too
            g = s['ends'][1] - s['ends'][0]
            across = [k for k in flat if abs(g @ feat.AX[k]) < 1e-3]
            width = any(given(k, s['ends'][0] @ feat.AX[k] - r) and given(k, s['ends'][0] @ feat.AX[k] + r) for k in across)
        mid = (s['ends'][0] + s['ends'][1]) / 2     # a hole table locates a slot by its centre (rule 52)
        at = lambda p: all(given(k, float(p @ feat.AX[k])) for k in flat)
        if not width:
            bad.setdefault(('slot_no_width',) + key, []).append(s)
        if not (at(mid) or all(at(p) for p in s['ends'])):
            bad.setdefault(('slot_not_located',) + key, []).append(s)
    for (prob, axis, r), ss in sorted(bad.items()):
        fix = ('give its width or its end radius' if prob == 'slot_no_width' else 'give the distance between its two radius centres' if prob == 'slot_overall' else
               'give the centre of each end radius (ordinates), or its centre and SIZE in a hole table')
        out.append(_entry('53', prob, {'Z': 'top', 'X': 'right', 'Y': 'front'}[axis],
                          f"slot {dwg.dlen(2 * r)} wide", fix, count=len(ss)))
    return out


def _duplicates(sheets):
    """rules 49, 107: the same length between the same two positions, or one named ordinate, given twice."""
    seen = {}; out = []
    for no, sh in enumerate(sheets, 1):
        d = getattr(sh, 'draft', None)
        for r in (d or {}).get('recs', []):
            v = d['V'][r['view']]
            if r['kind'] == 'lin':
                vec = v.r if r['orient'] == 'h' else v.u
                pos = tuple(sorted(round(float(np.asarray(p, float) @ vec), 2) for p in r['points']))
                key = ('lin',) + pos
            elif r['kind'] == 'ord' and r.get('name') and not r.get('origin'):
                vec = v.r if r.get('axis') == 'u' else v.u
                key = ('ord', str(r['name']).upper(), round(float(np.asarray(r['points'][0], float) @ vec), 2))
            else:
                continue
            k = int(np.argmax(np.abs(vec)))
            if abs(abs(vec[k]) - 1) > 1e-6:
                continue
            if vec[k] < 0:             # the left and back views run the other way along the same model axis
                key = key[:1] + tuple(sorted(-x for x in key[1:])) if key[0] == 'lin' else key[:2] + (-key[2],)
            key += ('XYZ'[k], d['rotate'])
            if key in seen:
                n0, v0 = seen[key]
                if (no, r['view']) != (n0, v0) or key[0] == 'lin':
                    out.append(dict(_entry('49, 107', 'duplicate', r['view'], r.get('name') or r['value'],
                                           fix=f"already given on sheet {n0}, {v0} view: keep one"), sheet=no))
            else:
                seen[key] = (no, r['view'])
    return out


def drawing(spec, solid, sheets, left_to_model=()):
    """every drafting warning of one part drawing: each sheet's own (sh.drafting_warnings), then what the sheets show
    together. left_to_model: what other checks found with no size (sizes_missing, radii_not_shown)."""
    if spec.get('drafting_check') is False:
        return []
    out = []
    specs = [spec] + list(spec.get('extra_sheets') or [])
    details = [d for sp in specs for d in (sp.get('details') or [])]
    for no, sh in enumerate(sheets, 1):
        for w in getattr(sh, 'drafting_warnings', []):
            if w['problem'] == 'near_equal' and _in_detail(sh, w, details):
                continue                             # the enlarged view shows the step
            out.append(dict(w, sheet=no))
    for w in out:
        for k in ('at', 'axis'):
            w.pop(k, None)
    texts = _texts(sheets)
    by_model = any(MODEL_NOTE.search(str(n)) for sp in specs for n in sp.get('notes') or [])
    if any(SNAP.search(t) for t in texts) and not details and not any(sp.get('section') for sp in specs):
        t = next(t for t in texts if SNAP.search(t))
        out.append(_entry('47', 'snap_no_detail', None, t, sheet=None,
                          fix='add a detail of the feature face and a sectioned detail of its profile'))
    for t in texts:
        if OVER_BUMPS.search(t):
            out.append(_entry('47', 'over_bumps', None, t, sheet=None, fix='dimension the bump itself in a detail'))
    sl = _slot_checks(solid, sheets, texts, (spec.get('sheet_metal') or {}).get('_cuts'))
    if by_model:                                 # the model gives what is not printed, never a wrong way of printing it
        sl = [w for w in sl if w['problem'] == 'slot_overall']
    out += [dict(w, sheet=None) for w in sl]; sl = [w for w in sl if w['problem'] != 'slot_overall']
    out += _duplicates(sheets)
    out += [_entry('21d', 'hole_not_visible', vn, (f"{n}X " if n > 1 else '') + t, sheet=None,
                   fix='no view shows this hole, so it has no callout: give it in a section') for vn, t, n in spec.get('_holes_hidden') or []]
    import auxview
    out += [dict(w, sheet=None) for w in auxview.unfinished(spec, solid, sheets, by_model)]
    if (left_to_model or sl) and not by_model:
        out.append(_entry('64', 'no_model_note', None, f"{len(left_to_model) + len(sl)} size(s) not on the drawing", sheet=None,
                          fix='dimension them, or add a note that the 3D model defines the rest'))
    ok = set(spec.get('drafting_ok') or ())
    out = [w for w in out if w['problem'] not in ok]
    if out:
        print(f"WARNING: {spec.get('pn')}: {len(out)} drafting-practice problem(s) (DRAWING-RULES 109): "
              f"{[(w['sheet'], w['view'], w['dim'], w['problem']) for w in out[:8]]}")
    return out


def _in_detail(sh, w, details):
    """True when a detail on the same view covers both ends of the near-equal step."""
    v = ((getattr(sh, 'draft', None) or {}).get('V') or {}).get(w['view'])
    for d in details:
        if v is None or d.get('parent') != w['view']:
            continue
        c = v.uv(d['center']); R = float(d['radius'])
        if all(abs(x - c['xy'.index(w['axis'])]) <= R for x in w['at']):
            return True
    return False
