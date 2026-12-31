"""Outside diameters: a round post, boss, disc or shaft, and the chamfer round its end (DRAWING-RULES 49a).

A cylinder's diameter and length go in the view that shows it from the side, as a rectangle; only a hole is sized where it is round.
The chamfer round its end gets its note on the slanted edge of the same view."""
import math
import numpy as np
import feat
from shapely.geometry import LineString, box
from dwg import ARROW_L, TEXT_GAP, TH, dang, dim_lin, dim_text_box, dlen, ext_lines_score, on_visible, placed, text_shape

SIDE_VIEWS = {'Z': ('front', 'right', 'back', 'left'), 'X': ('front', 'top', 'back', 'bottom'), 'Y': ('right', 'top', 'left', 'bottom')}
ROUND_VIEWS = {'Z': ('top', 'bottom'), 'X': ('right', 'left'), 'Y': ('front', 'back')}
MIN_R = 0.6      # mm: as for a radius, nothing smaller gets a callout


def posts(solid):
    """every full round outside cylinder, one cut into two halves by a CAD export joined again. Each: axis, d, base, r, t0, t1 (its
    ends along the axis, an end chamfer counted in), faces, and chamfers [(leg along the axis, leg across, t and r at the middle)]."""
    out = []; cones = []
    for c in feat.cyl_faces(solid):
        if c['concave']: continue
        if c['kind'] == 'cone':
            q = next((q for q in cones if q['axis'] == c['axis'] and np.linalg.norm(q['base'] - c['base']) < .01
                      and all(abs(a - b) < .01 for a, b in zip((q['t0'], q['t1'], *q['ends']), (c['t0'], c['t1'], *c['ends'])))), None)
            if q: q['span'] += c['span']
            else: cones.append(dict(c))
            continue
        if c['r'] < MIN_R: continue
        q = next((q for q in out if q['axis'] == c['axis'] and np.linalg.norm(q['base'] - c['base']) < .01 and abs(q['r'] - c['r']) < 1e-3
                  and abs(q['t0'] - c['t0']) < .01 and abs(q['t1'] - c['t1']) < .01), None)
        if q: q['span'] += c['span']; q['faces'].append(c['face'])
        else: out.append(dict(axis=c['axis'], d=c['d'], base=c['base'], r=float(c['r']), t0=float(c['t0']), t1=float(c['t1']), span=c['span'], faces=[c['face']], chamfers=[]))
    out = [q for q in out if q['span'] > 2 * math.pi - .05]
    for c in cones:
        if c['span'] < 2 * math.pi - .05: continue
        for q in out:
            if q['axis'] != c['axis'] or np.linalg.norm(q['base'] - c['base']) > .01: continue
            hi = abs(c['t0'] - q['t1']) < .01 and abs(c['ends'][0] - q['r']) < .01 and c['ends'][1] < q['r']
            lo = abs(c['t1'] - q['t0']) < .01 and abs(c['ends'][1] - q['r']) < .01 and c['ends'][0] < q['r']
            if hi or lo:
                q['chamfers'].append(dict(along=float(c['t1'] - c['t0']), across=float(abs(c['ends'][1] - c['ends'][0])), t=(c['t0'] + c['t1']) / 2, r=sum(c['ends']) / 2, hi=hi, end=c['t1'] if hi else c['t0']))
                break
    return out


def _sides(v, q):
    """the two directions square to the post's axis that its outline runs along in view v, or None when v does not see it from the side."""
    if abs(v.c @ q['d']) > 1e-6: return None
    n = np.cross(v.c, q['d']); return n / np.linalg.norm(n)


def _seen(v, q, t, r):
    n = _sides(v, q); return n is not None and all(on_visible(v, v.P(q['base'] + t * q['d'] + s * r * n), .15) for s in (-1, 1))


def _runs(v, q):
    """how far up its axis both edges of a post are drawn, looked at in seven places."""
    e = .02 * (q['t1'] - q['t0']); return [t for t in np.linspace(q['t0'] + e, q['t1'] - e, 7) if _seen(v, q, t, q['r'])]


def _clash(sh, V, v, occ, p1, p2, o, at, words):
    """how much a diameter placed here would run into: other views with the room their own ordinate values take, other dimension
    lines, and words (its own over a line, its extension lines through another's)."""
    k = 0 if o == 'h' else 1; lo, hi = sorted((p1[k], p2[k])); tw, th = dim_text_box(words, TH); w_ = tw if k == 0 else th
    inside = hi - lo >= w_ + 2 * TEXT_GAP + 2 * ARROW_L + 1; m = (lo + hi) / 2      # where dim_lin puts the value
    a, b = (m - w_ / 2, m + w_ / 2) if inside else (hi + 4 + 2 * TEXT_GAP, hi + 4 + 2 * TEXT_GAP + w_)
    half = (th if k == 0 else tw) / 2; word = box(a, at - half, b, at + half) if k == 0 else box(at - half, a, at + half, b)
    span = box(min(lo, a), at - 1, max(hi, b), at + 1) if k == 0 else box(at - 1, min(lo, a), at + 1, max(hi, b))
    ext = [LineString([p, (p[0], at) if k == 0 else (at, p[1])]) for p in (p1, p2)]
    rooms = [box(x0 - 17, y0 - 16, x1 + 1, y1 + 1) for q in V.values() if q is not v for x0, y0, x1, y1 in [q.bbox()]]; own = v.bbox()
    n = sum(r.intersects(word) or r.intersects(span) for r in rooms) + sum(box(*r).intersects(span) for r in occ.rects if tuple(r) != tuple(own) and all(tuple(r) != tuple(q.bbox()) for q in V.values()))
    for it in sh.items:
        if it[0] == 'tx' and str(it[3]).strip():
            g = text_shape(it).buffer(.5); n += g.intersects(word) + sum(g.intersects(e) for e in ext)
        elif it[0] == 'pl' and len(it[1]) > 1 and it[2] != 'border': n += LineString(it[1]).intersects(word)
    return n


def draw(sh, V, solid, spec, occ, side_pos, given, skip=()):
    """size every post on this sheet. given: words the sheet already prints (a size typed by the engineer is not said twice). Returns
    dict(places=[(view, 0 across or 1 up, view point)] for the ordinate lines (the ends of each post along its axis, and its centre),
    pending=[callouts], full={X, Y, Z where a diameter is the part's whole size}, chamfers=[...], done={keys}, all={key: words})."""
    out = dict(places=[], pending=[], full=set(), chamfers=[], done=set(), all={}, on=set())
    groups = {}
    for q in posts(solid): groups.setdefault((q['axis'], round(q['r'], 3), round(q['t0'], 2), round(q['t1'], 2)), []).append(q)
    bb = solid.bounding_box(); size_of = dict(X=bb.size.X, Y=bb.size.Y, Z=bb.size.Z); axes = []      # the axis lines of posts as wide as the part
    for qs in groups.values():
        k = {a for a in 'XYZ' if a != qs[0]['axis'] and abs(size_of[a] - 2 * qs[0]['r']) < .01}
        if k: out['full'] |= k; axes.append((qs[0], k))
    order = sorted(groups.items(), key=lambda kv: kv[0][1])      # the smaller size nearest the part
    sh_tiers = {}
    for key, qs in order:
        ax, r = key[0], qs[0]['r']; n = len(qs)
        with placed(view=SIDE_VIEWS[ax][0]): size = '⌀' + dlen(2 * r, kind='diameter')
        words = (f"{n}X " if n > 1 else '') + size
        out['all'][key] = f"{words} outside diameter"
        typed = any(size in g for g in given)
        best = None
        for i, vn in enumerate(k for k in SIDE_VIEWS[ax] if k in V and k not in skip):
            v = V[vn]; q = max(qs, key=lambda q: len(_runs(v, q))); tt = _runs(v, q)
            if not tt: continue
            n_ = _sides(v, q); a, b = (v.P(q['base'] + s * r * n_) for s in (-1, 1)); up = abs((v.P(q['base'] + q['d']) - v.P(q['base']))[1]) > 1e-6      # the axis stands up in this view
            for j, side in enumerate(('above', 'below') if up else ('right', 'left')):
                t = max(tt, key=lambda t: (v.P(q['base'] + t * q['d'])[1 if up else 0]) * (1 if side in ('above', 'right') else -1))
                p1, p2 = (v.P(q['base'] + t * q['d'] + s * r * n_) for s in (-1, 1)); at = side_pos(v, side, probe=True); o = 'h' if up else 'v'
                step = 0 if up else max(0.0, dim_text_box(words, TH)[0] + 2 - 8)      # values side by side need their own width
                at += (1 if side == 'right' else -1) * step * (sh_tiers.get((vn, side), 0) + .5) if not up else 0
                c, x, run = ext_lines_score(sh, v, p1, p2, o, at)
                sc = (_clash(sh, V, v, occ, p1, p2, o, at, words), c, i, x, j, run)
                if best is None or sc < best[0]: best = (sc, vn, side, p1, p2, o, q, at)
        if best:
            _, vn, side, p1, p2, o, q, at = best; v = V[vn]; k = 0 if o == 'h' else 1
            if not typed:
                side_pos(v, side); sh_tiers[vn, side] = sh_tiers.get((vn, side), 0) + 1; dim_lin(sh, p1, p2, o, at, words)
            out['done'].add(key); out['on'].add(vn)
            n_ = _sides(v, q)
            for t in (q['t0'], q['t1']):
                ch = next((c for c in q['chamfers'] if abs((c['t'] - c['along'] / 2 if c['hi'] else c['t'] + c['along'] / 2) - t) < .01), None)
                te, re = (ch['end'], r - ch['across']) if ch else (t, r)
                c = [q['base'] + te * q['d'] + s * re * n_ for s in (-1, 1)]; c = [p for p in c if on_visible(v, v.P(p), .15)]
                if c: out['places'].append((vn, 1 - k, min((v.uv(p) for p in c), key=lambda u: u[k])))
        else:      # seen from no side: a leader on the circle, where that is drawn
            for vn in (k for k in ROUND_VIEWS[ax] if k in V and k not in skip):
                v = V[vn]; pick = [q for q in qs if on_visible(v, v.P(q['base'] + q['t1'] * q['d']) + r * v.scale * np.array([.7071, .7071]), .15)]
                if len(pick) < n: continue
                q = pick[0]; c = v.P(q['base'])
                if not typed: out['pending'].append((v, c + r * v.scale * np.array([.7071, .7071]), words, True, (c, r * v.scale)))
                out['done'].add(key); out['on'].add(vn); break
        for vn in ROUND_VIEWS[ax]:      # where it stands
            if vn not in V or vn in skip: continue
            v = V[vn]
            for q in qs:
                c = v.uv(q['base']); on = set().union(*(k for a, k in axes if a['axis'] == ax and np.linalg.norm(a['base'] - q['base']) < .01))      # on the axis of the whole round part: nothing to place
                if not any(on_visible(v, v.P(q['base']) + r * v.scale * np.array([math.cos(a), math.sin(a)]), .15) for a in (.7, 2.3, 3.9, 5.5)): continue
                out['places'] += [(vn, i, c) for i, w in enumerate((v.r, v.u)) if 'XYZ'[int(np.argmax(np.abs(w)))] not in on]
            break
    if spec.get('chamfers', True) is not False: _chamfers(V, spec, [q for qs in groups.values() for q in qs], out, given, skip)
    return out


def _chamfers(V, spec, qs, out, given, skip):
    """the chamfer round the end of a post: its note stands on the slanted edge, in the view that shows it from the side."""
    cg = {}
    for q in qs:
        for c in q['chamfers']:
            if math.hypot(c['along'], c['across']) > spec.get('chamfer_max', 6.0): continue
            with placed(view=SIDE_VIEWS[q['axis']][0], name='chamfer'):
                t = f"{dlen(c['across'])} X {dang(45)}" if abs(c['along'] - c['across']) < .01 else f"{dlen(c['along'])} X {dang(math.degrees(math.atan2(c['across'], c['along'])))}"
            cg.setdefault((q['axis'], t), []).append((q, c))
    for (ax, t), cc in sorted(cg.items(), key=lambda kv: kv[0]):
        key = ('chamfer', ax, t); words = (f"{len(cc)}X " if len(cc) > 1 else '') + t
        if spec.get('break_edges'): continue      # the engineer's own note covers it
        out['all'][key] = f"{words} chamfer round an outside diameter"
        if any(t in g for g in given): out['done'].add(key); continue
        for vn in (k for k in SIDE_VIEWS[ax] if k in V and k not in skip):
            v = V[vn]; tips = []
            for q, c in cc:
                n = _sides(v, q); pp = [v.P(q['base'] + c['t'] * q['d'] + s * c['r'] * n) for s in (-1, 1)]; pp = [p for p in pp if on_visible(v, p, .15)]
                if pp: tips.append(max(pp, key=lambda p: (p[0], p[1])))
            if len(tips) < len(cc): continue      # a count is of what its view shows (rule 54)
            tip = max(tips, key=lambda p: (p - [v.cx, v.cy]) @ np.array([1, .6]))
            out['pending'].append((v, tip, words, tip[0] >= v.cx, None)); out['chamfers'].append(dict(view=vn, text=t, count=len(cc))); out['done'].add(key); break


def missing(spec, sheets):
    """outside diameters and their chamfers no sheet gives a size: entries for sizes_missing (DRAWING-RULES 50b)."""
    al = {}; done = set()
    for s in sheets:
        p = getattr(s, 'posts', None)
        if p: al.update(p['all']); done |= p['done']
    return [dict(axis=k[1] if k[0] == 'chamfer' else k[0], position_mm=None, from_low_side='', text=f"{w} has no dimension") for k, w in al.items() if k not in done]
