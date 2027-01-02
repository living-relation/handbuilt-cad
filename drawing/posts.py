"""Outside diameters: a round post, boss, disc or shaft, and the chamfer round its end (DRAWING-RULES 49a).

A diameter is called out only in the view that shows the full circle, never in a side view (the owner, 2027-01-01). Where the post
starts and ends, and the chamfer round its end, are sized in a view that shows it from the side."""
import math
import numpy as np
import feat
from dwg import dang, dlen, on_visible, placed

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


def _spot(q):
    return tuple(round(float(x), 2) for x in q['base'])


def _on_circle(v, q, covered=None):
    """a page point on the post's circle where view v, looking along its axis, draws it in plain sight, or None."""
    if np.linalg.norm(np.cross(v.c, q['d'])) > 1e-6: return None
    near = q['t1'] if v.c @ q['d'] > 0 else q['t0']
    for a in (.785, .4, 1.2, 2.36, 3.93, 5.5, 0, 1.57, 3.14, 4.71):
        n = math.cos(a) * v.r + math.sin(a) * v.u; p = q['base'] + near * q['d'] + q['r'] * n
        if on_visible(v, v.P(p), .15) and not (covered and covered(p + .02 * n, v.c)): return v.P(p)
    return None


def draw(sh, V, solid, spec, given, skip=(), probe=None, covered=None, section=None, only=None):
    """size every post on this sheet. given: words the sheet already prints (a size typed by the engineer is not said twice);
    probe(name): a view the sheet does not have; covered(point, toward the eye): is metal in the way; section: the name of a section
    view, which shows a circle no outside view does; only: {(key, view)} on a sheet added for them. Returns
    dict(places=[(view, 0 across or 1 up, view point)] for the ordinate lines (the ends of each post along its axis, and its centre),
    pending=[callouts], full={X, Y, Z where a diameter is the part's whole size}, chamfers=[...], done={(key, spot)}, all={key: (words,
    spots)}, far=[dict(want=view to add, key, text, count)])."""
    out = dict(places=[], pending=[], full=set(), chamfers=[], done=set(), all={}, far=[])
    qs_ = posts(solid); groups = {}; ends = {}
    for q in qs_:
        groups.setdefault((q['axis'], round(q['r'], 3)), []).append(q)
        ends.setdefault((q['axis'], round(q['r'], 3), round(q['t0'], 2), round(q['t1'], 2)), []).append(q)
    bb = solid.bounding_box(); size_of = dict(X=bb.size.X, Y=bb.size.Y, Z=bb.size.Z); axes = []      # the axis lines of posts as wide as the part
    wide = {key: {a for a in 'XYZ' if a != key[0] and abs(size_of[a] - 2 * qs[0]['r']) < .01} for key, qs in groups.items()}
    for key, qs in groups.items():
        if wide[key]: axes.append((qs[0], wide[key]))
    for key, qs in groups.items():
        ax, r = key[0], qs[0]['r']; main, other = ROUND_VIEWS[ax]; whole = wide[key]
        with placed(view=main): size = '⌀' + dlen(2 * r, kind='diameter')
        spots = {_spot(q) for q in qs}; out['all'][key] = (size, spots)
        typed = any(size in g for g in given)
        if typed: out['done'] |= {(key, p) for p in spots}; out['full'] |= whole

        def shows(vn):      # one tip for each circle the view shows; two lands on one axis are one circle
            v = V[vn] if vn in V and (vn not in skip or vn == section) else probe(vn) if probe and vn in (main, other) else None; got = {}
            for q in qs if v is not None else ():
                tip = _on_circle(v, q, None if vn == section else covered)
                if tip is not None: got.setdefault(_spot(q), tip)
            return got
        # a count is of what its view shows (rule 54): the usual view when it shows them all, else the one from the other side when that
        # one does, else each its own; then a section across the axis
        m = shows(main); plan = [(main, m)]
        if len(m) < len(spots):
            o = shows(other); plan = [(other, o)] if len(o) == len(spots) else [(main, m), (other, {p: t for p, t in o.items() if p not in m})]
            if section in V and section not in (main, other) and only is None:
                seen = {p for _, c in plan for p in c}; plan.append((section, {p: t for p, t in shows(section).items() if p not in seen}))
        for vn, cand in plan:
            if not cand or (only is not None and (key, vn) not in only): continue
            words = (f"{len(cand)}X " if len(cand) > 1 else '') + size
            if vn not in V or vn in skip and vn != section:
                if not typed: out['far'].append(dict(want=vn, key=key, text=words, count=len(cand)))
                continue
            v = V[vn]
            if not typed:
                p, tip = max(cand.items(), key=lambda pt: (pt[1] - [v.cx, v.cy]) @ np.array([1, 1.]))
                out['pending'].append((v, tip, words, tip[0] >= v.P(np.array(p))[0], (v.P(np.array(p)), r * v.scale)))
            out['done'] |= {(key, p) for p in cand}; out['full'] |= whole
            for p in cand:      # where it stands; on the axis of the whole round part there is nothing to place
                on = set().union(*(k for a, k in axes if a['axis'] == ax and np.linalg.norm(a['base'] - np.array(p)) < .02))
                out['places'] += [(vn, i, v.uv(np.array(p))) for i, w in enumerate((v.r, v.u)) if 'XYZ'[int(np.argmax(np.abs(w)))] not in on]
    if only is not None: return out
    for (ax, *_), qs in ends.items():      # both ends, as ordinates in a view from the side
        best = max((len(_runs(V[vn], q)), -i, vn, k) for i, vn in enumerate(SIDE_VIEWS[ax]) if vn in V and vn not in skip for k, q in enumerate(qs)) if any(vn in V and vn not in skip for vn in SIDE_VIEWS[ax]) else (0,)
        if not best[0]: continue
        v = V[best[2]]; q = qs[best[3]]; r = q['r']; n = _sides(v, q); k = 0 if abs((v.P(q['base'] + q['d']) - v.P(q['base']))[1]) > 1e-6 else 1
        for t in (q['t0'], q['t1']):
            ch = next((c for c in q['chamfers'] if abs((c['t'] - c['along'] / 2 if c['hi'] else c['t'] + c['along'] / 2) - t) < .01), None)
            te, re = (ch['end'], r - ch['across']) if ch else (t, r)
            c = [p for s in (-1, 1) if on_visible(v, v.P(p := q['base'] + te * q['d'] + s * re * n), .15)]
            if c: out['places'].append((best[2], 1 - k, min((v.uv(p) for p in c), key=lambda u: u[k])))
    if spec.get('chamfers', True) is not False: _chamfers(V, spec, qs_, out, given, skip)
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
        out['all'][key] = (f"{words} chamfer round an outside diameter", {0})
        if any(t in g for g in given): out['done'].add((key, 0)); continue
        for vn in (k for k in SIDE_VIEWS[ax] if k in V and k not in skip):
            v = V[vn]; tips = []
            for q, c in cc:
                n = _sides(v, q); pp = [v.P(q['base'] + c['t'] * q['d'] + s * c['r'] * n) for s in (-1, 1)]; pp = [p for p in pp if on_visible(v, p, .15)]
                if pp: tips.append(max(pp, key=lambda p: (p[0], p[1])))
            if len(tips) < len(cc): continue      # a count is of what its view shows (rule 54)
            tip = max(tips, key=lambda p: (p - [v.cx, v.cy]) @ np.array([1, .6]))
            out['pending'].append((v, tip, words, tip[0] >= v.cx, None)); out['chamfers'].append(dict(view=vn, text=t, count=len(cc))); out['done'].add((key, 0)); break


def missing(spec, sheets):
    """outside diameters and their chamfers no sheet gives a size: entries for sizes_missing (DRAWING-RULES 50b)."""
    al = {}; done = set()
    for s in sheets:
        p = getattr(s, 'posts', None)
        if p: al.update(p['all']); done |= p['done']
    out = []
    for k, (w, spots) in al.items():
        left = len({p for p in spots if (k, p) not in done})
        if left: out.append(dict(axis=k[1] if k[0] == 'chamfer' else k[0], position_mm=None, from_low_side='', text=f"{f'{left}X ' if left > 1 else ''}{w}{'' if k[0] == 'chamfer' else ' outside diameter'} has no dimension"
                                 + ('' if k[0] == 'chamfer' else ': no view shows its full circle; add a section across it')))
    return out
