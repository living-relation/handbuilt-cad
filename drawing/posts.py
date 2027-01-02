"""Outside diameters: a round post, boss, disc or shaft, and the chamfer round its end (DRAWING-RULES 49a).

A diameter is called out only in the view that shows the full circle, never in a side view (the owner, 2027-01-01). Where the post
starts and ends, and the chamfer round its end, are sized in a view that shows it from the side."""
import math
import re
import numpy as np
import feat
from dwg import VIEWDIR, basis, dang, dlen, on_visible, placed

SIDE_VIEWS = {'Z': ('front', 'right', 'back', 'left'), 'X': ('front', 'top', 'back', 'bottom'), 'Y': ('right', 'top', 'left', 'bottom')}
ROUND_VIEWS = {'Z': ('top', 'bottom'), 'X': ('right', 'left'), 'Y': ('front', 'back')}
MIN_R = 0.6      # mm: as for a radius, nothing smaller gets a callout


def posts(solid, inside=False):
    """every full round outside cylinder, one cut into two halves by a CAD export joined again. Each: axis, d, base, r, t0, t1 (its
    ends along the axis, an end chamfer counted in), faces, and chamfers [(leg along the axis, leg across, t and r at the middle)]. inside: the
    full round inside ones instead (bores, grooves)."""
    out = []; cones = []
    for c in feat.cyl_faces(solid):
        if bool(c['concave']) != inside: continue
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


def _id(q):
    return (_spot(q), round(q['t0'], 2), round(q['t1'], 2))


def grooves(solid, unread):
    """the inside diameters the hole callouts found and could not give (unread: part.hole_callouts' list), a groove inside a bore: no
    end view shows their circle. {(axis, words): [cylinders]}"""
    words = {(ax, w) for ax, w, *_ in unread or [] if ' bore in the ' in w}; out = {}
    for q in posts(solid, inside=True) if words else []:
        for ax, w in words:
            if ax == q['axis'] and w.startswith(f"⌀{dlen(2 * q['r'])} bore in the "): out.setdefault((ax, w), []).append(q); break
    return out


def in_profile(v, q, origin):
    """does a section looking along v, cut through origin, run along this cylinder's axis, so that it shows the diameter's profile?"""
    return abs(v.c @ q['d']) < 1e-6 and abs((q['base'] - np.asarray(origin, float)) @ v.c) < .01


def _edges(v, q):
    """the two drawn edges of a cylinder in a section along its axis, at the middle of its length, or []."""
    n = _sides(v, q)
    for f in (.5, .35, .65, .2, .8):
        t = q['t0'] + f * (q['t1'] - q['t0']); pp = [v.P(q['base'] + t * q['d'] + s * q['r'] * n) for s in (1, -1)]
        pp = [p for p in pp if on_visible(v, p, .15)]
        if pp: return pp
    return []


def section_sheets(solid, hidden, labels, letters, slots):
    """extra sheets for cylinders whose circle no view shows: one section along each axis line (the owner, 2027-01-01: a diameter
    may appear in a side view only "if it's a section view of the diameter profile and only when necessary or requested")."""
    lines = []; free = [c for c in letters if c not in labels]
    for q in hidden:
        for slot, up in slots:
            c = basis(*VIEWDIR[slot])[0]
            if abs(c @ q['d']) < 1e-6: break
        else: continue
        g = next((g for g in lines if g['slot'] == slot and abs((q['base'] - g['p']) @ c) < .01), None)
        if g is None: lines.append(dict(slot=slot, up=up, p=q['base'] + (q['t0'] + q['t1']) / 2 * q['d']))
    return [dict(section=dict(slot=g['slot'], origin=tuple(float(x) for x in g['p']), label=f'{l}-{l}'), hide_views=[k for k in ('front', 'top', 'right') if k not in (g['slot'], g['up'])],
                 dims=[], aux_views=False, chamfers=False) for g, l in zip(lines, free)]


def side_diameters(V, solid, records, skip=()):
    """typed diameters that stand in a view from the side and not in a section (DRAWING-RULES 49a): entries for unclear_dims."""
    out = []; cyl = None
    for r in records:
        v = V.get(r['view']); t = str(r.get('text') or r.get('value') or '')
        m = re.search(r'⌀\s*(\d*\.?\d+)', t)
        if v is None or r['view'] in skip or not m or (r.get('opts') or {}).get('clear_ok'): continue
        if cyl is None: cyl = posts(solid) + posts(solid, inside=True)
        on = []
        for p in r.get('points') or []:
            for q in cyl:
                w = np.asarray(p, float) - q['base']; h = w @ q['d']
                if q['t0'] - .05 <= h <= q['t1'] + .05 and abs(np.linalg.norm(w - h * q['d']) - q['r']) < .05 and m[1].lstrip('0') in dlen(2 * q['r']): on.append(abs(v.c @ q['d']) < 1e-6)
        if on and all(on):
            out.append(dict(view=r['view'], dim=r.get('name') or t, kind=r['kind'], value=r.get('value'), problem='diameter_from_the_side',
                            fix='a diameter goes in the view that shows its full circle, or in a section along it when no view does'))
    return out


def _on_circle(v, q, covered=None):
    """a page point on the post's circle where view v, looking along its axis, draws it in plain sight, or None."""
    if np.linalg.norm(np.cross(v.c, q['d'])) > 1e-6: return None
    near = q['t1'] if v.c @ q['d'] > 0 else q['t0']
    for a in (.785, .4, 1.2, 2.36, 3.93, 5.5, 0, 1.57, 3.14, 4.71):
        n = math.cos(a) * v.r + math.sin(a) * v.u; p = q['base'] + near * q['d'] + q['r'] * n
        if on_visible(v, v.P(p), .15) and not (covered and covered(p + .02 * n, v.c)): return v.P(p)
    return None


def draw(sh, V, solid, spec, given, skip=(), probe=None, covered=None, section=None, origin=None, only=None, profile=False, had=()):
    """size every post on this sheet. given: words the sheet already prints (a size typed by the engineer is not said twice);
    probe(name): a view the sheet does not have; covered(point, toward the eye): is metal in the way; section: the name of a section
    view, which shows a circle or, cut along the axis, the profile of a diameter no outside view does; only: {(key, view)} on a sheet added
    for them; profile: size only such profiles on this sheet; had: what earlier sheets sized. Returns
    dict(places=[(view, 0 across or 1 up, view point)] for the ordinate lines (the ends of each post along its axis, and its centre),
    pending=[callouts], full={X, Y, Z where a diameter is the part's whole size}, chamfers=[...], done={(key, which)}, all={key: (words,
    which ones)}, far=[dict(want=view to add, key, text, count)])."""
    out = dict(places=[], pending=[], full=set(), chamfers=[], done=set(), all={}, far=[], hidden=[], round=[])
    qs_ = posts(solid); groups = {}; ends = {}
    for q in qs_:
        groups.setdefault((q['axis'], round(q['r'], 3)), []).append(q)
        ends.setdefault((q['axis'], round(q['r'], 3), round(q['t0'], 2), round(q['t1'], 2)), []).append(q)
    bb = solid.bounding_box(); size_of = dict(X=bb.size.X, Y=bb.size.Y, Z=bb.size.Z); axes = []      # the axis lines of posts as wide as the part
    wide = {key: {a for a in 'XYZ' if a != key[0] and abs(size_of[a] - 2 * qs[0]['r']) < .01} for key, qs in groups.items()}
    for key, qs in groups.items():
        if wide[key]: axes.append((qs[0], wide[key]))
        if len(wide[key]) == 2: out['round'].append((qs[0]['d'], qs[0]['base']))      # a hole on this axis has no place to give either
    for key, qs in groups.items():
        ax, r = key[0], qs[0]['r']; main, other = ROUND_VIEWS[ax]; whole = wide[key]
        with placed(view=main): size = '⌀' + dlen(2 * r, kind='diameter')
        ids = {_id(q) for q in qs}; out['all'][key] = (size, ids)
        typed = any(size in g for g in given)
        if typed: out['done'] |= {(key, p) for p in ids}; out['full'] |= whole

        def shows(vn):      # one tip for each one the view shows
            v = V[vn] if vn in V and (vn not in skip or vn == section) else probe(vn) if probe and vn in (main, other) else None; got = {}
            for q in qs if v is not None else ():
                tip = _on_circle(v, q, None if vn == section else covered)
                if tip is not None: got[_id(q)] = tip
            return got
        # a count is of what its view shows (rule 54): the usual view when it shows them all, else the one from the other side when that
        # one does, else each its own; then a section across the axis
        m = shows(main); o = shows(other) if len(m) < len(ids) else {}
        plan = [(other, o)] if len(o) == len(ids) else [(main, m), (other, {p: t for p, t in o.items() if p not in m})]
        if section in V and section not in (main, other) and only is None:
            plan.append((section, {p: t for p, t in shows(section).items() if p not in m and p not in o}))
        seen = {p for _, c in plan for p in c} | {p for k, p in had if k == key}; lost = [q for q in qs if _id(q) not in seen]
        if lost and not typed:
            out['hidden'] += lost
            if section in V and origin is not None and only is None: _profiles(V[section], lost, key, size, origin, out)
        if profile: continue
        for vn, cand in plan:
            if not cand or (only is not None and (key, vn) not in only): continue
            n = len({p[0] for p in cand}); words = (f"{n}X " if n > 1 else '') + size      # two lands on one axis are one circle
            if vn not in V or vn in skip and vn != section:
                if not typed: out['far'].append(dict(want=vn, key=key, text=words, count=n))
                continue
            v = V[vn]
            if not typed:
                p, tip = max(cand.items(), key=lambda pt: (pt[1] - [v.cx, v.cy]) @ np.array([1, 1.]))
                out['pending'].append((v, tip, words, tip[0] >= v.P(np.array(p[0]))[0], (v.P(np.array(p[0])), r * v.scale)))
            out['done'] |= {(key, p) for p in cand}; out['full'] |= whole
            for p in {p[0] for p in cand}:      # where it stands; on the axis of the whole round part there is nothing to place
                on = set().union(*(k for a, k in axes if a['axis'] == ax and np.linalg.norm(a['base'] - np.array(p)) < .02))
                out['places'] += [(vn, i, v.uv(np.array(p))) for i, w in enumerate((v.r, v.u)) if 'XYZ'[int(np.argmax(np.abs(w)))] not in on]
    if only is not None or profile: return out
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


def _profiles(v, qs, key, size, origin, out):
    """a diameter no end view shows, called out on its edge in a section along its axis. A count covers what the cut runs through."""
    got = [(q, e) for q in qs if in_profile(v, q, origin) and (e := _edges(v, q))]
    if not got: return
    tips = max((e for _, e in got), key=lambda e: e[0][0] + e[0][1]); n = len(got)
    out['pending'].append((v, tips, (f"{n}X " if n > 1 else '') + size, tips[0][0] >= v.cx, None))
    out['done'] |= {(key, _id(q)) for q, _ in got}


def draw_grooves(V, solid, unread, section, origin, had=()):
    """the same for a groove inside a bore. Returns dict(pending, places=[(view, 0 across or 1 up, view point)] for its two ends, done={(axis, words)})"""
    out = dict(pending=[], places=[], done=set())
    if section not in V or origin is None: return out
    v = V[section]
    for key, qs in grooves(solid, unread).items():
        if key in had or not all(in_profile(v, q, origin) and _edges(v, q) for q in qs): continue      # every one of the count, or it stays on the list
        with placed(view=section): size = '⌀' + dlen(2 * qs[0]['r'], kind='diameter')
        _profiles(v, qs, key, size, origin, tmp := dict(pending=[], done=set())); out['pending'] += tmp['pending']; out['done'].add(key)
        for q in qs:
            i = int(np.argmax(np.abs([q['d'] @ v.r, q['d'] @ v.u])))
            out['places'] += [(section, i, v.uv(q['base'] + t * q['d'] + q['r'] * _sides(v, q))) for t in (q['t0'], q['t1'])]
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
                                 + ('' if k[0] == 'chamfer' else ': no view shows its full circle and no section its profile; add a section along it')))
    return out
