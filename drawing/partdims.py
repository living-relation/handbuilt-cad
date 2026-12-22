"""Named ordinate dimensions, hole tables and angle dimensions for part drawings (DRAWING-RULES 51, 52, 65, 69, 70).

Spec dims (in a sheet's 'dims' list, beside 'lin', 'note' and 'text'):

    ('ord', view, axis, side, origin, [(point, 'RIB'), (point, ''), ...], {'tier': 1, 'origin_name': 'END FACE', 'h': 2.5})
        Ordinate dimensions with a name on each line. axis 'u' measures across the view (lines run to a row below or
        above it), 'v' up the view (lines run to a column left or right of it); origin is the model point printed as 0
        (the view's bottom-left datum faces, so no value is negative); each line starts at its point and carries the
        value and its feature name. Values closer than one text height are jogged apart.
    ('htable', view, origin, [('A1', point[, (dx, dy)]), ...],
        {'at': (x, y) top-left of the table, 'sizes': ['A1 - A24: SLOT 2.6 x 14.0 THRU'], 'datums': ['...'],
         'blocks': 2, 'tag_off': (dx, dy), 'title': 'HOLE TABLE'})
        A hole table (ASME Y14.5-2018 4.6.3 tabulated dimensioning): each feature is tagged on the view, the X / Y origin
        arrows sit at the view's 0,0 and the table lists TAG | X LOC | Y LOC; one size line per tag letter under it, then
        any pattern datum lines. Slots go in by their centres.
    ('ang', view, vertex, p1, p2, {'r': page mm, 'text': '60°'})
        An angle dimension: an arc about the vertex between the legs vertex -> p1 and vertex -> p2.

A detail (spec 'details') may carry 'ords', 'tags' and 'angs' in its own scale (part._detail_body).

The 'u' ordinates below a view record how far their text reaches (Sheet.ord_floors), so a section or detail caption goes
under them (DRAWING-RULES 67, 71), and their lines are listed in Sheet.ord_lines, which the detail placer may cross (ASME
allows a leader across an extension line) while it still avoids their text. From st185-link-ecu-config
cad/drawings/part_sheets.py (2026-12-17), moved into the engine 2026-12-18.
"""
import math

import numpy as np

import dwg

ORD_H = 2.5          # ordinate text height
ORD_STEP = 3.6       # least spacing between two ordinate lines' text


def _floors(sh):
    if not hasattr(sh, 'ord_floors'):
        sh.ord_floors = {}
    return sh.ord_floors


def floor_below(sh, box):
    """lowest page y reached by 'u' ordinate text below box (x0, y0, x1, y1), or None."""
    ys = [f for (x0, y0, x1, y1), f in _floors(sh).items()
          if x0 < box[2] + 1 and x1 > box[0] - 1 and abs(y0 - box[1]) < 1.0]
    return min(ys) if ys else None


def ord_group(sh, P, UV, box, axis, side, origin, items, o):
    """One ordinate group: P(point) -> page xy, UV(point) -> model (u, v) of the view, box = the view's page bbox."""
    x0, y0, x1, y1 = box
    tier = o.get('tier', 1)
    off = 5.0 + 9.0 * (tier - 1)
    at = {'below': y0 - off, 'above': y1 + off, 'left': x0 - off, 'right': x1 + off}[side]
    k = 0 if axis == 'u' else 1
    pts = [(origin, o.get('origin_name', ''))] + list(items)
    rows = []
    for p, name in pts:
        rows.append((P(p), dwg.dlen(abs(float(UV(p)[k] - UV(origin)[k])), 2), name))
    rows.sort(key=lambda r: r[0][k])
    h = o.get('h', ORD_H)
    if axis == 'u' and side == 'below':            # how far the rotated text reaches: captions go under it
        longest = max(dwg._tw(('%s %s' % (val, name)).strip(), h) for _, val, name in rows)
        fl = _floors(sh)
        fl[tuple(box)] = min(fl.get(tuple(box), 1e9), at - 0.5 - longest)
    n0 = len(sh.items)
    last = -1e9
    for pg, val, name in rows:
        c = pg[k]
        pos = max(c, last + ORD_STEP)
        last = pos
        if axis == 'u':
            sgn = 1 if at > pg[1] else -1
            sh.pl([(c, pg[1] + sgn * 1.2), (c, at - sgn * 3.0), (pos, at - sgn * 0.5)], 'dim')
            t = ('%s %s' % (val, name) if sgn > 0 else '%s %s' % (name, val)).strip()
            sh.txt(pos, at, t, h=h, rot=90, ha='center', va='bottom' if sgn > 0 else 'top')
        else:
            sgn = 1 if at > pg[0] else -1
            sh.pl([(pg[0] + sgn * 1.2, c), (at - sgn * 3.0, c), (at - sgn * 0.5, pos)], 'dim')
            t = ('%s %s' % (val, name) if sgn > 0 else '%s %s' % (name, val)).strip()
            sh.txt(at, pos, t, h=h, ha='left' if sgn > 0 else 'right', va='center')
    new = sh.items[n0:]
    if not hasattr(sh, 'ord_lines'):
        sh.ord_lines = set()
    sh.ord_lines |= {id(it) for it in new if it[0] == 'pl'}
    return new


def ords(sh, views, dims):
    """Draw the spec's ('ord', ...) dimensions."""
    for d in dims:
        if not d or d[0] != 'ord':
            continue
        _, vn, axis, side, origin, items = d[:6]
        o = d[6] if len(d) > 6 else {}
        v = views[vn]
        ord_group(sh, lambda p: v.P(np.asarray(p, float)), lambda p: v.uv(np.asarray(p, float)), v.bbox(),
                  axis, side, origin, items, o)


def ang(sh, c, legs, o):
    """One angle dimension on the page: vertex c, leg vectors legs (page mm), o = {'r', 'text', 'h'}."""
    c = np.asarray(c, float)
    r = float(o.get('r', 12.0))
    a1, a2 = (math.atan2(q[1], q[0]) for q in legs)
    sweep = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi      # the short way round
    n = max(8, int(abs(sweep) * r / 1.0))
    arc = [c + r * np.array([math.cos(a1 + sweep * i / n), math.sin(a1 + sweep * i / n)]) for i in range(n + 1)]
    sh.pl(arc, 'dim')
    for end, prev in ((arc[0], arc[1]), (arc[-1], arc[-2])):
        sh.arrow(end, end + (end - prev) / np.linalg.norm(end - prev) * 2.5, L=2.5, W=0.9)
    for q in legs:
        q = np.asarray(q, float)
        L = float(np.linalg.norm(q))
        if r > L - 0.5:
            u = q / L
            sh.line(c + u * (L + 1.0), c + u * (r + 2.0), 'dim')
    am = a1 + sweep / 2
    t = c + (r + 3.0 + float(o.get('h', 2.8))) * np.array([math.cos(am), math.sin(am)])
    sh.txt(t[0], t[1], o.get('text', ''), h=o.get('h', 2.8), ha='center', va='center')


def angs(sh, views, dims):
    """Draw the spec's ('ang', view, vertex, p1, p2, {'r', 'text'}) angle dimensions."""
    for d in dims:
        if not d or d[0] != 'ang':
            continue
        _, vn, vx, p1, p2 = d[:5]
        o = d[5] if len(d) > 5 else {}
        v = views[vn]
        c = v.P(np.asarray(vx, float))
        ang(sh, c, [v.P(np.asarray(p, float)) - c for p in (p1, p2)], o)


def htable(sh, views, dims):
    """Draw the spec's ('htable', ...) hole tables; returns the tables' page boxes."""
    boxes = []
    for d in dims:
        if not d or d[0] != 'htable':
            continue
        _, vn, origin, rows = d[:4]
        o = d[4] if len(d) > 4 else {}
        v = views[vn]
        og = v.P(np.asarray(origin, float))
        for vec, lab in (((12.0, 0.0), 'X'), ((0.0, 12.0), 'Y')):       # origin arrows
            tip = og + np.array(vec)
            sh.line(og, tip, 'dim')
            sh.arrow(tip, og, L=2.5, W=0.9)
            sh.txt(tip[0] + (2.0 if vec[0] else 0.0), tip[1] + (2.0 if vec[1] else 0.0), lab, h=2.5,
                   ha='left' if vec[0] else 'center', va='center' if vec[0] else 'bottom')
        sh.txt(og[0] - 1.5, og[1] - 1.5, '0,0', h=2.2, ha='right', va='top')
        tdx, tdy = o.get('tag_off', (0.0, 2.6))
        cells = []
        for row in rows:
            tag, p = row[:2]
            dx, dy = row[2] if len(row) > 2 else (tdx, tdy)
            pg = v.P(np.asarray(p, float))
            sh.txt(pg[0] + dx, pg[1] + dy, tag, h=o.get('tag_h', 2.0), ha='center', va='center')
            uv = v.uv(np.asarray(p, float)) - v.uv(np.asarray(origin, float))
            cells.append((tag, dwg.dlen(abs(float(uv[0])), 2), dwg.dlen(abs(float(uv[1])), 2)))
        x0, y1 = o['at']
        h, rh = o.get('h', 2.2), o.get('row_h', 3.6)
        cw = o.get('col_w', (10.0, 16.0, 16.0))
        nb = max(1, int(o.get('blocks', 1)))
        per = -(-len(cells) // nb)
        bw = sum(cw)
        x1 = x0 + nb * bw
        sh.txt((x0 + x1) / 2, y1 - rh / 2, o.get('title', 'HOLE TABLE'), h=h + 0.4, bold=True)
        top = y1 - rh
        ybot = top - (per + 1) * rh
        sh.pl([(x0, y1), (x1, y1), (x1, ybot), (x0, ybot)], 'thin', closed=True)
        sh.line((x0, top), (x1, top), 'thin')
        for b in range(nb):
            xs = [x0 + b * bw]
            for w in cw:
                xs.append(xs[-1] + w)
            for a in xs[:-1]:
                sh.line((a, top), (a, ybot), 'thin')
            for k, head in enumerate(('TAG', 'X LOC', 'Y LOC')):
                sh.txt((xs[k] + xs[k + 1]) / 2, top - rh / 2, head, h=h, bold=True)
            for r, row in enumerate(cells[b * per:(b + 1) * per]):
                yc = top - (r + 1.5) * rh
                for k, val in enumerate(row):
                    sh.txt((xs[k] + xs[k + 1]) / 2, yc, val, h=h)
        sh.line((x0, top - rh), (x1, top - rh), 'thin')
        yy = ybot - 1.5
        for line in list(o.get('sizes', [])) + list(o.get('datums', [])):
            sh.txt(x0, yy, line, h=h, ha='left', va='top')
            yy -= h * 1.6
        boxes.append((x0, yy, x1, y1))
        if hasattr(sh, 'tables'):
            sh.tables.append((x0, ybot, x1, y1))       # a keep-out for revision triangles (revmarks)
    return boxes
