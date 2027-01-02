"""Ordinate dimensions, hole tables and angle dimensions for part drawings (DRAWING-RULES 51, 52, 65, 69, 70).

Spec dims (in a sheet's 'dims' list, beside 'lin', 'note' and 'text'):

    ('ord', view, axis, side, origin, [(point, 'RIB'), (point, ''), ...], {'tier': 1, 'h': 2.5})
        Ordinate dimensions. axis 'u' measures across the view (lines run to a row below or
        above it), 'v' up the view (lines run to a column left or right of it); origin is the model point printed as 0
        (the view's bottom-left datum faces, so no value is negative); each line starts at its point and carries the
        value alone. The name is never printed (DRAWING-RULES 51): it tells the line apart in the check report. Only a
        tolerance written in it prints, after the value ('±.001'). Close values are jogged well apart (DRAWING-RULES 62a).
    ('htable', view, origin, [('A1', point[, (dx, dy) or None[, 'SIZE CALLOUT']]), ...],
        {'at': (x, y) top-left of the table, 'size_of': {'A': '⌀4.0 THRU', 'B3': 'SLOT 2.6 X 11.4 CENTER TO CENTER THRU'},
         'sizes': ['A1 - A24: SLOT 2.6 X 11.4 CENTER TO CENTER THRU'], 'datums': ['...'], 'blocks': 2, 'tag_off': (dx, dy), 'title': 'HOLE TABLE'})
        A hole table (ISO 129:1985, 5.3, dimensioning by coordinates): each feature is tagged on the view, a small circle and the X / Y origin
        arrows sit at the view's 0,0 and the table lists TAG | X LOC | Y LOC | SIZE (the owner, 2026-12-19: "they need more
        than just location"). SIZE is the row's full callout (diameter, or a slot's width X the distance between its radius centres, THRU or depth, thread): the row's 4th
        item, else 'size_of' by tag, then by tag letter, else a 'sizes' line 'A1 - A24: <callout>' for that letter (such a
        line then goes into the column, not under the table). Its width follows the longest callout. Lines under the table
        carry only shared notes and the pattern datums. A row with no size prints a WARNING and is listed in
        sh.htable_problems. A tag asked for where it reads as another feature's goes to its own, or gets a leader (tabletags). Slots go in by their centres. A title wider than the table is shrunk to fit (and warned).
    ('ang', view, vertex, p1, p2, {'r': page mm, 'text': '60°'})
        An angle dimension: an arc about the vertex between the legs vertex -> p1 and vertex -> p2.

A detail (spec 'details') may carry 'ords', 'tags' and 'angs' in its own scale (part._detail_body).

The 'u' ordinates below a view record how far their text reaches (Sheet.ord_floors), so a label under the view goes
under them, and their lines are listed in Sheet.ord_lines, which the detail placer may cross while it still avoids their text. From st185-link-ecu-config
cad/drawings/part_sheets.py (2026-12-17), moved into the engine 2026-12-18.
"""
import math
import re

import numpy as np

import dwg
import tabletags

ORD_H = 2.5          # ordinate text height


def _floors(sh):
    if not hasattr(sh, 'ord_floors'):
        sh.ord_floors = {}
    return sh.ord_floors


def floor_below(sh, box):
    """lowest page y reached by 'u' ordinate text below box (x0, y0, x1, y1), or None."""
    ys = [f for (x0, y0, x1, y1), f in _floors(sh).items()
          if x0 < box[2] + 1 and x1 > box[0] - 1 and abs(y0 - box[1]) < 1.0]
    return min(ys) if ys else None


TOLERANCE = re.compile(r"(±|[+-]\s*\d*\.?\d+\s*/).*$")


def beside_value(name):
    """what of an ordinate's name prints beside its value: the engineer's own tolerance, never the feature's name (DRAWING-RULES 51)."""
    m = TOLERANCE.search(str(name or ''))
    return m.group(0).strip() if m else ''


def ord_group(sh, P, UV, box, axis, side, origin, items, o, rec=None):
    """One ordinate group: P(point) -> page xy, UV(point) -> model (u, v) of the view, box = the view's page bbox.
    rec: a list that gets one record per line (point, name, value, the line drawn) for the clear-view check (dimview)."""
    x0, y0, x1, y1 = box
    tier = o.get('tier', 1)
    off = 5.0 + 9.0 * (tier - 1)
    at = {'below': y0 - off, 'above': y1 + off, 'left': x0 - off, 'right': x1 + off}[side]
    k = 0 if axis == 'u' else 1
    pts = [(origin, o.get('origin_name', ''))] + list(items)
    rows = []
    for j, (p, name) in enumerate(pts):
        with dwg.placed(axis='XY'[k], name=name):
            rows.append((P(p), dwg.dlen(abs(float(UV(p)[k] - UV(origin)[k])), kind='distance', exact=not dwg.across(p, origin)[k]), name, p, j == 0))
    rows.sort(key=lambda r: r[0][k])
    say = lambda val, name: ('%s %s' % (val, beside_value(name))).strip()
    h = o.get('h', ORD_H)
    if axis == 'u' and side == 'below':            # how far the rotated text reaches: captions go under it
        longest = max(dwg._tw(say(val, name), h) for _, val, name, _p, _o in rows)
        fl = _floors(sh)
        fl[tuple(box)] = min(fl.get(tuple(box), 1e9), at - 0.5 - longest)
    n0 = len(sh.items)
    put = dwg.spread([r[0][k] for r in rows], h * dwg.VALUE_JOG[0], h * dwg.VALUE_JOG[1])      # close values stand apart (DRAWING-RULES 62a)
    for (pg, val, name, p3, is_origin), pos in zip(rows, put):
        n1 = len(sh.items)
        c = pg[k]
        bend = min(dwg.jog_end(c, pos), off - 0.5) if abs(pos - c) > 1e-6 else 3.0      # where its slope starts, before the value
        if axis == 'u':
            sgn = 1 if at > pg[1] else -1
            sh.pl([(c, pg[1] + sgn * dwg.EXT_GAP), (c, at - sgn * bend), (pos, at - sgn * min(2.0, bend / 2)), (pos, at - sgn * 0.5)], 'dim')
            sh.txt(pos, at, say(val, name), h=h, rot=90, ha='center', va='bottom' if sgn > 0 else 'top')
        else:
            sgn = 1 if at > pg[0] else -1
            sh.pl([(pg[0] + sgn * dwg.EXT_GAP, c), (at - sgn * bend, c), (at - sgn * min(2.0, bend / 2), pos), (at - sgn * 0.5, pos)], 'dim')
            sh.txt(at, pos, say(val, name), h=h, ha='left' if sgn > 0 else 'right', va='center')
        if rec is not None:
            rec.append(dict(kind='ord', name=name, value=val, points=[p3], items=sh.items[n1:], axis=axis,
                            side=side, origin=is_origin, opts=o))
    new = sh.items[n0:]
    if not hasattr(sh, 'ord_lines'):
        sh.ord_lines = set()
    sh.ord_lines |= {id(it) for it in new if it[0] == 'pl'}
    return new


def _on_edge(v, p, axis, side):
    """where an ordinate's line starts: at its point, or, when the view draws nothing there and it is a place at the view's own edge
    (the 0,0 corner of a part with a step cut out of that corner), at the edge itself (DRAWING-RULES 62a)."""
    pg = v.P(p); k = 0 if axis == 'u' else 1; b = v.bbox()
    end = next((e for e, q in (('min', b[k]), ('max', b[k + 2])) if abs(pg[k] - q) < .05), None)
    return pg if end is None or dwg.on_visible(v, pg) else v.edge_point('hv'[k], end, side)


def ords(sh, views, dims, rec=None):
    """Draw the spec's ('ord', ...) dimensions; rec gets their records (view name added) for the clear-view check."""
    for d in dims:
        if not d or d[0] != 'ord':
            continue
        _, vn, axis, side, origin, items = d[:6]
        o = d[6] if len(d) > 6 else {}
        v = views[vn]
        r = []
        with dwg.placed(view=vn):
            ord_group(sh, lambda p: _on_edge(v, np.asarray(p, float), axis, side), lambda p: v.uv(np.asarray(p, float)), v.bbox(),
                      axis, side, origin, items, o, rec=r)
        if rec is not None:
            rec += [dict(x, view=vn) for x in r]


def ang(sh, c, legs, o):
    """One angle dimension on the page: vertex c, leg vectors legs (page mm), o = {'r', 'text', 'h'}. No text: the model's angle.
    Returns the text printed."""
    c = np.asarray(c, float)
    r = float(o.get('r', 12.0))
    a1, a2 = (math.atan2(q[1], q[0]) for q in legs)
    sweep = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi      # the short way round
    own = dwg.dang(abs(math.degrees(sweep)))
    text = o.get('text') or own
    if w := dwg.typed_differs(text, [abs(math.degrees(sweep))], '°'):
        dwg.note_wrong(text, w + '°', own)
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
    sh.txt(t[0], t[1], text, h=o.get('h', 2.8), ha='center', va='center')
    if not hasattr(sh, 'ang_texts'):
        sh.ang_texts = []
    sh.ang_texts.append(sh.items[-1])          # other text keeps clear of it (DRAWING-RULES 72, draftcheck)
    return text


def angs(sh, views, dims, rec=None):
    """Draw the spec's ('ang', view, vertex, p1, p2, {'r', 'text'}) angle dimensions."""
    for d in dims:
        if not d or d[0] != 'ang':
            continue
        _, vn, vx, p1, p2 = d[:5]
        o = d[5] if len(d) > 5 else {}
        v = views[vn]
        c = v.P(np.asarray(vx, float))
        with dwg.placed(view=vn, name=o.get('name')):
            text = ang(sh, c, [v.P(np.asarray(p, float)) - c for p in (p1, p2)], o)
        if rec is not None:
            rec.append(dict(kind='ang', view=vn, name=text, value=text, points=[vx], legs=(p1, p2), opts=o))


_SIZE_LINE = re.compile(r"^\s*([A-Z]+)\d+(?:\s*-\s*\1?\d+)?\s*:\s*(.+?)\s*$")


def _tag_letter(tag):
    m = re.match(r"^([A-Za-z]+)", str(tag))
    return m.group(1).upper() if m else str(tag)


def size_map(o):
    """{tag or letter: callout} from 'size_of' and the 'A1 - A24: <callout>' size lines; returns (map, lines left over)."""
    sz, rest = {}, []
    for line in o.get('sizes', []):
        m = _SIZE_LINE.match(str(line))
        if m and m.group(1) not in sz:
            sz[m.group(1)] = m.group(2)
        else:
            rest.append(line)
    sz.update({str(k).upper(): v for k, v in (o.get('size_of') or {}).items()})
    return sz, rest


def row_size(row, sz):
    """the SIZE cell of one hole table row: its 4th item, else size_of / size line by tag, then by tag letter."""
    if len(row) > 3 and row[3]:
        return str(row[3])
    if len(row) == 3 and isinstance(row[2], str):
        return row[2]
    tag = str(row[0]).upper()
    return sz.get(tag) or sz.get(_tag_letter(tag)) or ''


def htable(sh, views, dims, rec=None):
    """Draw the spec's ('htable', ...) hole tables; returns the tables' page boxes. rec gets one record per tagged feature."""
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
        sh.circle(og, dwg.ORIGIN_R, 'dim')                              # the origin (ISO 129-1, symbol 7)
        tdx, tdy = o.get('tag_off', (0.0, 2.6))
        sz, under = size_map(o)
        cells = []
        given = [len(row) > 2 and not isinstance(row[2], str) and row[2] is not None for row in rows]
        offs = [row[2] if g else (tdx, tdy) for row, g in zip(rows, given)]
        tag_h, places, moved = tabletags.settle(sh, v, [(str(row[0]), row[1], off) for row, off in zip(rows, offs)], o.get('tag_h', 2.0), [g or 'tag_off' in o for g in given])
        if moved:
            sh.htable_tags_moved = getattr(sh, 'htable_tags_moved', []) + [dict(m, view=vn) for m in moved]
            print(f"NOTE: hole table tags moved, because they read as another feature's or a line ran through them: "
                  f"{', '.join(m['tag'] + ' ' + m['done'] for m in moved)} (DRAWING-RULES 52)")
        for row, (tx, ty, lead) in zip(rows, places):
            tag, p = row[:2]
            if lead is not None:
                sh.leader(lead, name=str(tag))
            sh.txt(tx, ty, tag, h=tag_h, ha='center', va='center')
            if rec is not None:
                rec.append(dict(kind='htable', view=vn, name=str(tag), value=str(tag), points=[p], opts=o))
            uv = v.uv(np.asarray(p, float)) - v.uv(np.asarray(origin, float))
            size = row_size(row, sz)
            if rec is not None:
                rec[-1]['size'] = size
            if not size:
                if not hasattr(sh, 'htable_problems'):
                    sh.htable_problems = []
                sh.htable_problems.append(dict(tag=str(tag), problem='no size callout'))
                print(f"WARNING: hole table row {tag} has no size: give it a 4th item or a 'size_of' entry (DRAWING-RULES 52)")
            cells.append((tag, *(dwg.size_at(vn, 'XY'[k], abs(float(uv[k])), str(tag)) for k in (0, 1)), size))
        x0, y1 = o['at']
        h, rh = o.get('h', 2.2), o.get('row_h', 3.6)
        cw = tuple(o.get('col_w', (10.0, 16.0, 16.0)))[:3]
        size_w = max([dwg._tw('SIZE', h)] + [dwg._tw(c[3], h) for c in cells]) + 4.0
        cw = cw + (max(float(o.get('size_w', 0.0)), size_w),)
        nb = max(1, int(o.get('blocks', 1)))
        per = -(-len(cells) // nb)
        bw = sum(cw)
        x1 = x0 + nb * bw
        title = o.get('title', 'HOLE TABLE')
        th = h + 0.4
        if dwg._tw(title, th) > (x1 - x0) - 2.0:      # a long title is shrunk to the table's width, never run past it
            th = max(1.8, th * ((x1 - x0) - 2.0) / dwg._tw(title, th))
            if dwg._tw(title, th) > (x1 - x0) - 2.0:
                print(f"WARNING: hole table title {title!r} is wider than the table: keep the title short and put the origin "
                      "text on a datums line (DRAWING-RULES 52)")
        i0_ = len(sh.items)
        sh.txt((x0 + x1) / 2, y1 - rh / 2, title, h=th, bold=True)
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
            for k, head in enumerate(('TAG', 'X LOC', 'Y LOC', 'SIZE')):
                sh.txt((xs[k] + xs[k + 1]) / 2, top - rh / 2, head, h=h, bold=True)
            for r, row in enumerate(cells[b * per:(b + 1) * per]):
                yc = top - (r + 1.5) * rh
                for k, val in enumerate(row):
                    if k == 3:
                        sh.txt(xs[k] + 1.5, yc, val, h=h, ha='left')
                    else:
                        sh.txt((xs[k] + xs[k + 1]) / 2, yc, val, h=h)
        sh.line((x0, top - rh), (x1, top - rh), 'thin')
        yy = ybot - 1.5
        for line in list(under) + list(o.get('datums', [])):
            sh.txt(x0, yy, line, h=h, ha='left', va='top')
            yy -= h * 1.6
        boxes.append((x0, yy, x1, y1))
        if hasattr(sh, 'tables'):
            sh.tables.append((x0, ybot, x1, y1))       # a keep-out for revision triangles (revmarks)
            if hasattr(sh, 'table_items'):
                sh.table_items.append(((x0, ybot, x1, y1), i0_, len(sh.items)))
    return boxes
