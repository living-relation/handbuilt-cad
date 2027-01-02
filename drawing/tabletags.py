"""Where a hole table's tags stand on the view (DRAWING-RULES 52): each one in, right beside, or led to its own feature.

On ST185-FB-101 rev AE seven tags stood at an offset typed in the spec, past the edge of a trough and nearer to the slots
there than to their own hex holes; the sheet read as if the hexes had no tag and every check passed.

`settle` picks the place of every tag of one table before it is drawn; `check` reads the finished sheet, whoever drew it,
and lists each tag a reader would take for another feature's (`<pdf>.checks.json` 'htable_tags_off').

A tag reads as its feature's when one of these holds:
    - its middle is inside the feature's outline;
    - it stands right above, below, left or right of it, within BESIDE, and no other row's feature lies as near on one of those
      sides (one that is only off a corner does not count, nor an edge of the part that happens to pass close by);
    - it is within REACH of it, and no other feature is as near;
    - a leader runs from it to the feature.
A row that gives a datum of a group (a point on no outline) is measured from that point, against the other rows and against
any outline it stands on: the slots of its own group are near it on purpose.
"""
import math

import numpy as np
from shapely import union_all
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union

import dwg

REACH = 6.0          # page mm from the feature's outline to the tag's letters
BESIDE = 3.5         # page mm: a tag this close, straight above, below, left or right of its feature, stands beside it
NEARER = 0.2         # page mm: another feature this close to being as near counts as near
MIN_H = 1.4          # page mm: a table's tags are never made smaller than this to fit in their holes
SIDE = .25           # page mm kept between a tag's letters and the outline they stand in
CROSS = 8.0          # page mm of extra length a leader takes to keep off one line of the view
LED = 1.2            # page mm: a leader's tip this close to the feature is on it
AIR = 0.2            # page mm kept between a moved tag's letters and the ink of any line, arrowhead or text
TEXT_GAP = 1.0       # page mm between a leader's end and the tag, as every callout has


def _tag(x, y, tag, h):
    return ('tx', x, y, str(tag), h, 'center', 'center', 0, False, False, 'TEXT')


def _letters(it):
    return dwg.text_shape(it, .3 * it[4], .2)


def _loops(v):
    """page outlines of the openings and raised shapes in faces square to the view, the ones the view shows."""
    out = []
    for f in (v.shape.faces() if v.shape is not None else []):
        try:
            n = f.normal_at()
            if str(f.geom_type).split('.')[-1] != 'PLANE' or np.array([n.X, n.Y, n.Z]) @ v.c < .9999:
                continue
            for w in f.inner_wires():
                pts = []
                for e in w.order_edges():
                    p = dwg._edge_pts3d(e.wrapped, .05)
                    p = np.array([v.P(q) for q in p])
                    if pts and np.linalg.norm(p[0] - pts[-1]) > np.linalg.norm(p[-1] - pts[-1]):
                        p = p[::-1]
                    pts += list(p)
                g = Polygon(pts).buffer(0)
                if g.is_empty or g.geom_type != 'Polygon':
                    continue
                at = [g.exterior.interpolate(k / 8, normalized=True) for k in range(8)]
                if sum(dwg.on_visible(v, (q.x, q.y)) for q in at) >= 4:
                    out.append(g)
        except Exception:      # one odd face never costs the drawing; the other outlines still count
            continue
    return out


def outlines(v, points):
    """(own, rows, near): per row's page point its feature's outline (or the point itself), and the outlines each tag is measured
    against."""
    P = [Point(*v.P(np.asarray(p, float))) for p in points]
    lines = [LineString([v.uv2pg(q) for q in p]) for p in v.vis if len(p) > 1]
    cells = [c for c in polygonize(union_all(lines, grid_size=.01)) if not c.interiors and c.area > .05] if lines else []
    loops = _loops(v)
    own = []
    for i, p in enumerate(P):      # the smallest outline round the point that holds no other row and nothing else drawn
        fit = [c for c in cells + [g for g in loops if not any(h is not g and g.contains(h) for h in loops)] if c.contains(p)
               and not any(c.contains(q) for j, q in enumerate(P) if j != i and q.distance(p) > .05)]
        own.append(max(fit, key=lambda c: (c in loops, -c.area)) if fit else p)
    near = []
    for i, p in enumerate(P):
        mine = own[i]
        apart = lambda g: not g.contains(p) and not g.buffer(-.05).intersects(mine)
        rows = [own[j] for j in range(len(P)) if j != i and P[j].distance(p) > .05 and apart(own[j])]
        drawn = [g for g in loops if apart(g)]
        near.append((rows, drawn))
    return own, near


def _in_line(letters, g):
    """True when the tag is straight above, below, left or right of outline g: the two overlap across the page or up it."""
    a, b = letters.bounds, g.bounds
    return any(min(a[k + 2], b[k + 2]) > max(a[k], b[k]) - 1e-6 for k in (0, 1))


def misread(letters, own, near):
    """why a tag with these letters is not read as its own feature's, or None."""
    if own.contains(letters.centroid):
        return None
    d = letters.distance(own)
    rows, drawn = near
    if d <= BESIDE and _in_line(letters, own) and not any(g.contains(letters.centroid) for g in (*rows, *drawn)) \
            and not any(_in_line(letters, g) and letters.distance(g) < d + NEARER for g in rows):
        return None
    group = own.geom_type == 'Point'
    if any(letters.distance(g) < d + NEARER for g in rows) or any(letters.distance(g) < (1e-6 if group else d + NEARER) for g in drawn):
        return 'another feature is as near to it as its own'
    return f'{d:.0f} mm away from its feature' if d > REACH else None


def led(sh, letters, own):
    """True when a leader runs from the tag to its feature."""
    return any(own.distance(Point(*ld.tip)) < LED and letters.distance(Point(*np.asarray(ld.path, float)[-1])) < 2 * TEXT_GAP for ld in sh.leaders)


def ink(sh, v):
    """everything drawn on the sheet so far that a tag must not touch, as wide as it prints: the view's lines, every other line
    (leaders, dimensions) and the arrowheads."""
    half = lambda sty: dwg.STY[sty][0] / 2
    out = [LineString(p).buffer(half('vis')) for p in v.drawn_lines()]
    for it in sh.items:
        if it[0] == 'pl' and len(it[1]) > 1:
            out.append(LineString([*it[1], it[1][0]] if it[3] else it[1]).buffer(half(it[2])))
        elif it[0] == 'tri':
            out.append(Polygon(it[1]))
    return unary_union(out)


def _clear(letters, drawn, taken):
    s = letters.buffer(AIR)
    return not drawn.intersects(s) and not any(s.intersects(t) for t in taken)


def _open_to(letters, own, lines):
    """no line of the view stands between the tag and its feature (an edge of the pocket the feature is in, say)."""
    from shapely.ops import nearest_points
    a, b = nearest_points(letters, own)
    return lines.intersection(LineString([a, b])).difference(own.buffer(.1)).is_empty


def _beside(own, near, tag, h, lines, drawn, taken, marked):
    """a place in the feature (not where a center mark goes), else right beside it with no line through the letters or between the
    two, or None."""
    c = own.centroid
    it = _tag(c.x, c.y, tag, h)
    if own.buffer(-SIDE).contains(_letters(it)) and not drawn.intersects(_letters(it)) and _clear(_letters(it), Point(), taken) and not any(own.contains(m) for m in marked):
        return c.x, c.y
    b = own.bounds
    a = _letters(_tag(0, 0, tag, h)).bounds
    for gap in (.6, 1.2, 2.0, 3.0):
        xs, ys = (b[0] - gap - a[2], c.x, b[2] + gap - a[0]), (b[1] - gap - a[3], c.y, b[3] + gap - a[1])
        for i, j in ((1, 2), (2, 1), (1, 0), (0, 1), (2, 2), (0, 2), (2, 0), (0, 0)):
            s = _letters(_tag(xs[i], ys[j], tag, h))
            if _clear(s, drawn, taken) and not misread(s, own, near) and _open_to(s, own, lines):
                return xs[i], ys[j]
    return None


def _leader(own, near, tag, h, at, lines, drawn, arrows, taken, leads):
    """((x, y), path) of a tag with a leader to its feature: as near as it can be to the place that was asked for, or None."""
    c = np.array(own.centroid.coords[0])
    a = _letters(_tag(0, 0, tag, h)).bounds
    others = [*near[0], *near[1]]
    spots = [np.asarray(at, float)] + [c + r * np.array([math.cos(t), math.sin(t)]) for r in range(5, 26, 2) for t in np.radians(range(0, 360, 15))]
    best = None
    for q in spots:
        s = _letters(_tag(*q, tag, h))
        if not _clear(s, drawn, taken) or any(s.intersects(g) for g in others) or own.intersects(s):
            continue
        for side in (1, -1):
            path = dwg.bent(c, (q[0] + (a[0] - TEXT_GAP if side > 0 else a[2] + TEXT_GAP), q[1]), side)
            if own.geom_type == 'Polygon':      # the arrow ends on the outline and points at the middle
                out = LineString(path[:2]).difference(own)
                if out.is_empty:
                    continue
                path[0] = np.array((out if out.geom_type == 'LineString' else out.geoms[-1]).coords[0])
            g = LineString(path)
            if dwg.lead_problem(path) or g.intersects(s.buffer(AIR)) or any(g.intersects(o) for o in (*others, *taken, *arrows)) or any(dwg.leaders_meet(path, p) for p in leads):
                continue
            cut = g.difference(own.buffer(.3)).intersection(lines)      # a leader over few lines of the view reads best
            cost = (0 if cut.is_empty else CROSS * len(getattr(cut, 'geoms', [cut]))) + float(np.linalg.norm(q - spots[0])) + g.length + dwg.lead_cost(path) + (25.0 if dwg.doubles_back(path) else 0.0)
            if best is None or cost < best[0]:
                best = cost, (float(q[0]), float(q[1])), path
    return best and best[1:]


def settle(sh, v, rows, h, typed=None):
    """The place of every tag of one table. rows: [(tag, point, (dx, dy) asked for)]; typed: per row, False when nobody asked for
    that place (the engine's own), so a tag there with a line through its letters moves as well. Returns (letter height, [(x, y, leader path or
    None)], [{tag, done}] for the tags that do not stand where they were asked for). A tag that reads right stays where it was asked for. Any other
    goes into its feature or right beside it, all tags of the table smaller (MIN_H at least) when that makes room; else it
    gets a leader."""
    own, near = outlines(v, [p for _, p, _ in rows])
    asked = [tuple(v.P(np.asarray(p, float)) + np.asarray(o, float)) for _, p, o in rows]
    lines = unary_union([LineString(p) for p in v.drawn_lines()])
    drawn = ink(sh, v)
    arrows = [Polygon(it[1]) for it in sh.items if it[0] == 'tri']
    marked = [Point(*c) for c, _, _ in dwg.circle_marks(v.shape, v)] if v.shape is not None else []
    texts = [_letters(it) for it in sh.items if it[0] == 'tx']

    def attempt(hh):
        got = [None] * len(rows)
        taken = list(texts)
        for i, (tag, _, _) in enumerate(rows):
            s = _letters(_tag(*asked[i], tag, hh))
            free = (typed is None or typed[i]) or not (drawn.intersects(s) or any(s.intersects(t) for t in taken))
            if free and (not misread(s, own[i], near[i]) or led(sh, s, own[i])):
                got[i] = (*asked[i], None)
                taken.append(s)
        for i, (tag, _, _) in enumerate(rows):
            if got[i] is None and (q := _beside(own[i], near[i], tag, hh, lines, drawn, taken, marked)):
                got[i] = (*q, None)
                taken.append(_letters(_tag(*q, tag, hh)))
        return got, taken

    first = attempt(h)
    hh = h
    got, taken = first
    while None in got and hh - .2 >= MIN_H - 1e-9:
        hh = round(hh - .2, 3)
        got, taken = attempt(hh)
    if None in got:      # smaller letters do not save the leaders: keep the size asked for
        hh = h
        got, taken = first
    leads = [ld.path for ld in sh.leaders]
    for i, (tag, _, _) in enumerate(rows):
        if got[i] is None and (q := _leader(own[i], near[i], tag, hh, asked[i], lines, drawn, arrows, taken, leads)):
            got[i] = (*q[0], q[1])
            taken += [_letters(_tag(*q[0], tag, hh)), LineString(q[1])]
            leads.append(q[1])
    moved = [dict(tag=str(rows[i][0]), done='leader added' if g[2] is not None else 'moved to its feature')
             for i, g in enumerate(got) if g is not None and (g[2] is not None or g[:2] != asked[i])]
    return hh, [g or (*asked[i], None) for i, g in enumerate(got)], moved      # no room at all: left where it was asked for, and check lists it


def check(sh, V, records):
    """the tags on the finished sheet that read as another feature's: [{view, tag, problem}]. It reads the sheet's own text, so a
    project that draws its tables itself is checked too."""
    out = []
    moved = {}
    for m in getattr(sh, 'htable_tags_moved', []):
        moved.setdefault(m['view'], set()).add(m['tag'])
    tables = [box(*b) for b in getattr(sh, 'tables', [])]
    for vn in dict.fromkeys(r['view'] for r in records if r['kind'] == 'htable'):
        v = V.get(vn)
        rs = [r for r in records if r['kind'] == 'htable' and r['view'] == vn and r.get('points')]
        if v is None or not rs:
            continue
        own, near = outlines(v, [r['points'][0] for r in rs])
        drawn = ink(sh, v) if moved.get(vn) else None
        for r, o, nr in zip(rs, own, near):
            s = [_letters(it) for it in sh.items if it[0] == 'tx' and str(it[3]) == r['name'] and not any(t.contains(Point(it[1], it[2])) for t in tables)]
            why = [misread(q, o, nr) for q in s]
            if not s:
                out.append(dict(view=vn, tag=r['name'], problem='the tag is not on the view'))
            elif r['name'] in moved.get(vn, ()) and any(q.intersects(drawn) for q in s):
                out.append(dict(view=vn, tag=r['name'], problem='moved to its feature, but a line, leader or arrowhead runs through it'))
            elif all(why) and not any(led(sh, q, o) for q in s):
                out.append(dict(view=vn, tag=r['name'], problem=why[0]))
    return out
