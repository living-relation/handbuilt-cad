"""Round-bottom grooves cut in a face whose arc no view shows from its end (DRAWING-RULES 54c; the owner, 2027-01-02, answer a on
question N2): both ends and the centre are placed in the view that faces the groove, and the radius is called out in a section across it,
enlarged when it is under 2 mm on paper."""
import math

import numpy as np

import dwg
import feat

SECTION = {'X': ('right', 'front'), 'Y': ('front', 'top'), 'Z': ('top', 'front')}      # looking along the groove: (the section, the view it is cut on)
OPPOSITE = {'front': 'back', 'top': 'bottom', 'right': 'left'}


def opening(rec):
    """the direction a hollow arc is open to."""
    d = rec['d']; m = np.zeros(3)
    for f in rec['faces']:
        q = np.array(tuple(f.position_at(.5, .5))) - rec['base']; q -= (q @ d) * d; m += q / (np.linalg.norm(q) + 1e-9) * f.area
    return -m / (np.linalg.norm(m) + 1e-9)


def find(solid, shown):
    """[dict(id, axis, d, base, r, open, runs=[(t0, t1)])]: the round cuts open to one side that `shown(face)` sees in no view along
    them. Grooves in line on one axis are one entry with a run each."""
    out = []
    for q in feat.open_bores(feat.analyze(solid)[1]):
        r = min(q['segs'])
        if r < .6 or any(shown(f) for f in q['faces']):
            continue
        runs = []
        for a, b in sorted(t for ts in q['runs'].values() for t in ts):
            if runs and a < runs[-1][1] + .01: runs[-1][1] = max(b, runs[-1][1])
            else: runs.append([a, b])
        out.append(dict(id=q['id'], axis=q['axis'], d=q['d'], base=q['base'], r=r, open=opening(q), runs=[tuple(t) for t in runs]))
    return out


def faces_it(v, g):
    """does this view look straight into the groove and draw its ends?"""
    if v.c @ g['open'] < .999:
        return False
    side = np.cross(g['d'], g['open'])
    return all(dwg.on_visible(v, v.P(g['base'] + t * g['d'] + .5 * g['r'] * side)) for run in g['runs'] for t in run)


def facing_view(g):
    """[the view from below, behind or the left] that faces a groove the views on sheet 1 turn their back on; [] when none is square to it."""
    return [k for k in ('bottom', 'back', 'left', 'top', 'front', 'right') if dwg.basis(*dwg.VIEWDIR[k])[0] @ g['open'] > .999]


def places(v, g):
    """[(0 across or 1 up, view point)]: the ends of every run, and the centre line once."""
    i = int(np.argmax(np.abs([g['d'] @ v.r, g['d'] @ v.u]))); uv = lambda t: v.uv(g['base'] + t * g['d'])
    return [(i, uv(t)) for run in g['runs'] for t in run] + [(1 - i, uv(g['runs'][0][0]))]


def cuts(gs):
    """the sections that cut every run with the fewest sheets: [(axis, place along it, [groove, ...])]."""
    left = [(g, run) for g in gs for run in g['runs']]; out = []
    while left:
        ax, t = max(((g['axis'], (a + b) / 2) for g, (a, b) in left), key=lambda k: (sum(g['axis'] == k[0] and a < k[1] < b for g, (a, b) in left), k[0], -k[1]))
        hit = [q for q in left if q[0]['axis'] == ax and q[1][0] < t < q[1][1]]; left = [q for q in left if not any(q is h for h in hit)]
        out.append((ax, t, [g for g, _ in hit]))
    return out


def callouts(gs, t):
    """{radius: [(groove, centre of its arc in the cutting plane)]}: equal radii of one section share a callout with their count."""
    out = {}
    for g in gs:
        out.setdefault(round(g['r'], 3), []).append((g, g['base'] + t * g['d']))
    return out


def arc_tip(P, c, g):
    """the page point a radius leader ends on: on the arc, half way down the side nearest the right of the sheet."""
    s = np.cross(g['d'], g['open']); s = s if (P(c + s) - P(c))[0] >= 0 else -s
    if abs((P(c + s) - P(c))[0]) < 1e-6 * np.linalg.norm(P(c + s) - P(c)): s = np.cross(g['d'], g['open'])
    return P(c + g['r'] * (s - g['open']) / math.sqrt(2))


def sheet(ax, t, gs, label):
    """an added sheet's settings: the section across these grooves beside the view it is cut on."""
    slot, up = SECTION[ax]; at = gs[0]['base'] + t * gs[0]['d']
    return dict(section=dict(slot=slot, origin=tuple(float(x) for x in at), label=f'{label}-{label}'),
                hide_views=[k for k in ('front', 'top', 'right') if k not in (slot, up)], dims=[], aux_views=False, chamfers=False)


ROOM = 45.0      # mm on paper: the largest circle an enlarged view of several grooves gets (an agent's pick)


def small_groups(said, scale):
    """the radii under 2 mm on paper, [[(groove, centre), ...]]: each list is equal grooves near enough for one enlarged view that shows
    them all at 2 mm or more, so its count is of what it shows (rules 54, 54b)."""
    out = []
    for r, qs in said.items():
        if r * scale >= dwg.RADIUS_CLEAR: continue
        side = np.abs(np.cross(qs[0][0]['d'], qs[0][0]['open'])); now = []
        for q in sorted(qs, key=lambda q: (tuple(np.round(q[0]['open'], 3)), float(q[1] @ side), float(q[1] @ np.abs(q[0]['open'])))):
            if now and (now[0][0]['open'] @ q[0]['open'] < .999 or dwg.pick_scale(ROOM / _span(now + [q])[1]) * r < dwg.RADIUS_CLEAR): out.append(now); now = []
            now.append(q)
        out.append(now)
    return out


def _span(qs):
    """(middle, radius in mm) of the circle round these grooves in the cutting plane."""
    c = np.array([c - .6 * g['r'] * g['open'] for g, c in qs]); mid = (c.min(0) + c.max(0)) / 2
    return mid, max(np.linalg.norm(c - mid, axis=1)) + 2.5 * qs[0][0]['r']


def detail(ax, qs, label, beside, n=0):
    """the enlarged view of small equal grooves on their section, with their radius: right of the section, as the owner saw it, where
    there is room; else where the placer finds a clear spot. beside: the section's page box."""
    r = qs[0][0]['r']; mid, R = _span(qs); k = dwg.pick_scale(min(10.5 / r, ROOM / R)); rd = R * k; at = (beside[2] + rd + 30, beside[3] + 15 - n * (2 * rd + 20))
    room = at[0] + rd + 30 < dwg.PW - 12 and at[1] - rd - 18 > dwg.view_floor(2) and at[1] + rd < dwg.PH - 14
    return dict(parent=SECTION[ax][0], label=label, center=tuple(float(x) for x in mid), radius=R, scale=k, min_pg_r=3.0, radii=qs, **({'at': at} if room else {}))


def on_section(V, slot, said):
    """[(words, tip, centre, page radius)] of the radius callouts on the section itself: the count is of what it cuts (rule 54)."""
    out = []
    for r, qs in (said or {}).items():
        v = V[slot]; c, g = max(((c, g) for g, c in qs), key=lambda k: v.P(k[0]) @ np.array([1, .6])); tip = arc_tip(v.P, c, g)
        with dwg.placed(view=slot): w = (f'{len(qs)}X ' if len(qs) > 1 else '') + 'R' + dwg.dlen(r, kind='radius')
        out.append((w, tip, v.P(c), r * v.scale))
    return out


def draw_radii(sh, P, qs, px, rd, say):
    """the radius callout of an enlarged view: the words right of its circle, with the count it shows, and a mark on the centre (54b)."""
    c, g = max(((c, g) for g, c in qs), key=lambda k: P(k[0])[0]); tip = arc_tip(P, c, g)
    dwg.radius_mark(sh, P(c), np.linalg.norm(tip - P(c)))
    dwg.leader(sh, tip, (px + rd + 5, tip[1] - 4), (f'{len(qs)}X ' if len(qs) > 1 else '') + say(g['r']), side=1)
