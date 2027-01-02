"""Balloons whose leaders cross get more room (DRAWING-RULES 27a). Used only for a view where the usual places leave a crossing, so a
view with none is drawn as before.

The owner, 2026-12-26: a crossing is "something that we ideally try to avoid by making the leaders longer so that they have more
space or simply not calling out the items in that view and doing it in another view where there is more room for more balloons", and
"Look at how solid works Auto arranges balloons". SOLIDWORKS puts Auto Balloons in a pattern round the view, outside its border, so
that the leaders do not intersect, and in the views that fit without a second balloon for the same item.

1. `arrange`: the balloons stand on one square round the view, each at the place that gives the shortest leaders together (lines
   chosen that way do not cross each other), then trade places while a crossing is left. The square grows until none is left.
2. What still crosses is left out of the view (`drop`) and goes to another view (asm._second_views). An item no other view can take
   comes back with its crossing: every item keeps one balloon.
"""
import math

import numpy as np
from scipy.optimize import linear_sum_assignment

import dwg

RINGS = (0, 6, 12, 18, 25, 33, 42)      # how much farther out than usual the square stands, tried in this order (mm); then RING_MORE farther each time
RING_MORE = 10        # until nothing crosses or the paper ends: leader length has no limit (DRAWING-RULES 27a; the owner, 2027-01-01)
RING_WORTH = 20.0     # mm of longer leaders one crossing less is worth, to choose between two squares (an agent pick)
STEP = 2.5            # places on the square are this far apart (mm)
CROSS = 100.0
TOUCH = 1.5           # leaders closer than this read as one line (mm)
NEAR = 0.4            # what two such leaders count, beside 1 for a crossing
HEAD = 0.7            # and a leader through another's arrowhead
FACE = 3.0            # level ends at one height that face each other keep this much between them (mm)


class Room:
    """what is round a view on its sheet. bounds: where balloon circles may be; boxes: rects no circle or leader should touch (other
    views, tables, the title block, words, other balloons); leaders: lines that are leaders already, not to be crossed either;
    lines: dimension and extension lines, better not crossed; later: boxes for what is not on the sheet yet."""

    def __init__(self, bounds, boxes=(), lines=(), leaders=(), later=()):
        self.bounds, self.later = bounds, list(later)
        self.boxes, self.lines, self.leaders = (np.array(list(q), float).reshape(-1, 4) for q in ([*boxes, *later], lines, leaders))

    def free(self, q, r):
        """which of the circle centres q touch nothing."""
        b = self.bounds; ok = (q[:, 0] >= b[0] + r) & (q[:, 0] <= b[2] - r) & (q[:, 1] >= b[1] + r) & (q[:, 1] <= b[3] - r)
        for x0, y0, x1, y1 in self.boxes:
            ok &= np.hypot(q[:, 0] - np.clip(q[:, 0], x0, x1), q[:, 1] - np.clip(q[:, 1], y0, y1)) > r + 2
        for l in np.vstack([self.lines, self.leaders]):
            ok &= near(q, l[:2], l[2:]) > r + 1
        return ok

    def hits(self, paths):
        """how many boxes and leaders each path runs over."""
        t = np.linspace(0, 1, 40)[:, None]
        pts = np.concatenate([paths[:, None, k] * (1 - t) + paths[:, None, k + 1] * t for k in (0, 1)], 1); x, y = pts[..., 0], pts[..., 1]
        n = _lines_crossed(paths, self.leaders); lo, hi = pts.min((0, 1)), pts.max((0, 1))
        for x0, y0, x1, y1 in self.boxes:
            if x0 < hi[0] and x1 > lo[0] and y0 < hi[1] and y1 > lo[1]: n += ((x > x0) & (x < x1) & (y > y0) & (y < y1)).any(1)
        return n

    def lined(self, paths):
        """how many dimension lines each path crosses."""
        return _lines_crossed(paths, self.lines)


def _lines_crossed(paths, lines):
    n = np.zeros(len(paths), int)
    for l in lines: n += cross(paths[:, 0], paths[:, 1], l[:2], l[2:]) | cross(paths[:, 1], paths[:, 2], l[:2], l[2:])
    return n


def around(sh, view, bounds, later=(), own=(), more=()):
    """the Room of a view: everything already on its sheet but the view itself, and what will stand there later. own: the view's own
    balloons, whose leaders are looked at one by one; more: [(name, path)] of leaders that are not drawn yet."""
    box = np.array(view.bbox()); f0, f1 = getattr(sh, 'frame_span', (0, 0)); led = dwg.leader_lines(sh); mine = {f'balloon {n}' for n, *_ in own}
    boxes = [*(q for q in sh.rects if not np.allclose(q, box, atol=.6)), *sh.tables, *(q for _, q in getattr(sh, 'keepout', []))]
    segs = lambda p: [(*a, *b) for a, b in zip(p[:-1], p[1:])]
    lines = [s for i, it in enumerate(sh.items) if it[0] == 'pl' and it[2] == 'dim' and i not in led and not f0 <= i < f1 for s in segs(it[1])]
    return Room(bounds, boxes, lines, [s for n, p in [*((ld.name, sh.items[i][1]) for i, ld in led.items()), *more] if n not in mine for s in segs(p)], later)


def cross(p1, p2, p3, p4):
    o = lambda a, b, c: (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0])
    return (o(p1, p2, p3) * o(p1, p2, p4) < 0) & (o(p3, p4, p1) * o(p3, p4, p2) < 0)


def near(P, a, b):
    """distance of each point P to the segment a-b (each may be many)."""
    dx, dy = b[..., 0] - a[..., 0], b[..., 1] - a[..., 1]; x, y = P[..., 0] - a[..., 0], P[..., 1] - a[..., 1]
    t = np.clip((x * dx + y * dy) / np.maximum(dx * dx + dy * dy, 1e-12), 0, 1)
    return np.hypot(x - dx * t, y - dy * t)


def _gap(P, p):
    """how close each leader P comes to the leader p (0 where they cross or meet)."""
    n = np.full(len(P), np.inf)
    for k in (0, 1):
        for e in (0, 1, 2): n = np.minimum(n, np.minimum(near(p[e], P[:, k], P[:, k + 1]), near(P[:, e], p[k], p[k + 1])))
    return n


def _touch(P, p):
    """which leaders P come so close to the leader p at a tip, a bend or an end that the two read as one line."""
    return _gap(P, p) < TOUCH


def _crossed(P, p):
    """which leaders P cross the leader p, touch it or lie on it (dwg.LEAD_GAP)."""
    return (cross(P[:, 0], P[:, 1], p[0], p[1]) | cross(P[:, 0], P[:, 1], p[1], p[2]) | cross(P[:, 1], P[:, 2], p[0], p[1]) | cross(P[:, 1], P[:, 2], p[1], p[2])
            | (_gap(P, p) < dwg.LEAD_GAP))


def _head(P, p):
    """which leaders P run through the arrowhead of the leader p, or it through theirs."""
    return np.minimum(np.minimum(near(p[0], P[:, 0], P[:, 1]), near(p[0], P[:, 1], P[:, 2])), np.minimum(near(P[:, 0], p[0], p[1]), near(P[:, 0], p[1], p[2]))) < TOUCH


def _facing(P, p):
    """which leaders P have their level end at the height of p's, the two facing each other with less than FACE between them: they
    read as one line that joins two balloons."""
    lo, hi = np.minimum(P[:, 1, 0], P[:, 2, 0]), np.maximum(P[:, 1, 0], P[:, 2, 0]); a, b = min(p[1][0], p[2][0]), max(p[1][0], p[2][0])
    return (np.abs(P[:, 2, 1] - p[2][1]) < TOUCH) & (np.maximum(lo, a) - np.minimum(hi, b) < FACE)


def _beside(P, p):
    """how bad each leader P is beside the leader p, short of crossing it: 1 for level ends that face each other, HEAD or NEAR."""
    return np.maximum(1.0 * _facing(P, p), np.maximum(HEAD * _head(P, p), NEAR * _touch(P, p)))


def _over(c, P):
    """distance of the balloon centre(s) c from the leader(s) P."""
    return np.minimum(near(c, P[..., 0, :], P[..., 1, :]), near(c, P[..., 1, :], P[..., 2, :]))


def _pair(q, P, c, p, r, gap):
    """what each place (centre q, leader P) costs beside one balloon that stands at c with leader p."""
    d = np.hypot(q[:, 0] - c[0], q[:, 1] - c[1])
    return (5000.0 * (d < 2 * r + .5) + 40 * (d < 2 * r + gap) + 3 * CROSS * (_over(c, P) < r + .5) + 3 * CROSS * (_over(q, p) < r + .5)
            + CROSS * np.maximum(_crossed(P, p), _beside(P, p)))


def tangles(out, r, room, lead, fixed=(), touch=False):
    """{number: {what its leader crosses, or whose leader runs over it: how bad}} for the balloons of `out` that have any: 3 for a
    leader over a number or a text, 1 for one that crosses, touches or lies on another leader. touch: also 1 for level ends that face
    each other too closely, HEAD for a leader through another's arrowhead and NEAR
    for leaders so close that they read as one line (not asked when a view is tested for what it has today: only a crossing sends it
    here, so the others stay as they are drawn now)."""
    al = [*out, *fixed]; bad = {}; new = len(out)
    if not new: return bad
    C = np.array([c for _, c, _ in al], float); P = np.array([lead(c, a, r) for _, c, a in al]); hit = room.hits(P[:new])
    if touch: hit = hit + ~room.free(C[:new], r - 2)      # a circle on something
    for i in range(new):
        w = np.maximum(3.0 * ((_over(C[i], P) < r + .3) | (_over(C, P[i]) < r + .3)), np.maximum(_crossed(P, P[i]), touch * _beside(P, P[i]))); w[i] = 0
        s = {al[j][0]: float(w[j]) for j in np.flatnonzero(w)} | ({'text': 3} if hit[i] else {})
        if s: bad[al[i][0]] = s
    return bad


def rings(box, margin, bounds):
    """how much farther out than usual the square stands, one after another, as far as the paper goes."""
    end = max(box[0] - bounds[0], box[1] - bounds[1], bounds[2] - box[2], bounds[3] - box[3]) - margin
    yield from RINGS
    yield from range(RINGS[-1] + RING_MORE, int(max(end, 0)) + RING_MORE, RING_MORE)


def _square(box, m, r, room):
    """free places on the square m outside the view's box, every STEP mm, and every place of a full row (one pitch apart)."""
    x0, y0, x1, y1 = box[0] - m, box[1] - m, box[2] + m, box[3] + m
    b = room.bounds; x0, y0, x1, y1 = max(x0, b[0] + r), max(y0, b[1] + r), min(x1, b[2] - r), min(y1, b[3] - r)
    X, Y = (np.linspace(a, c, max(2, int((c - a) / STEP) + 1)) for a, c in ((x0, x1), (y0, y1)))
    q = np.array([(x, y1) for x in X] + [(x1, y) for y in Y[::-1][1:]] + [(x, y0) for x in X[::-1][1:]] + [(x0, y) for y in Y[1:-1]])
    return q[room.free(q, r)]


def _slots(q, pitch, row=None):
    """indices of places at least a pitch apart, taken in order round the square. row: the pitch of balloons side by side, which
    need room between them for the level end of a leader (DRAWING-RULES 108a)."""
    got = []; f = (row or pitch) / pitch
    for i in range(len(q)):
        if all(math.hypot((q[i][0] - q[k][0]) / f, q[i][1] - q[k][1]) >= pitch for k in got[-3:] + got[:3]): got.append(i)
    return got


def arrange(items, box, margin, r, gap, room, lead, runs_over, drop=(), fixed=(), usual=None):
    """the best places for the balloons of one view: ([(number, centre, tip)], [numbers left out]). items: [(number, tip)];
    box: the view on the page; margin: how far out balloons usually stand; drop: numbers that may go to another view; fixed: balloons
    that already stand there; usual: today's places, kept unless these are better. lead, runs_over: asm.balloon_lead and the
    edges of other parts under a leader."""
    best = None
    def score(out, m):
        """(rank, places, left out): takes out what may go elsewhere while that clears a crossing."""
        gone = []; out = list(out); bad = tangles(out, r, room, lead, fixed, touch=True)
        far = {n: np.linalg.norm(np.asarray(c) - a) for n, c, a in out}
        while can := [n for n in bad if n in drop and sum(bad[n].values()) >= 1]:
            n = max(can, key=lambda n: (sum(bad[n].values()), far[n])); gone.append(n)
            bad = {k: w for k, v in bad.items() if k != n and (w := {j: x for j, x in v.items() if j != n})}
        return len(gone) + sum(sum(v.values()) for v in bad.values()) / 2 + m / RING_WORTH, [o for o in out if o[0] not in gone], gone
    if usual is not None: best = score(usual, 0)
    seen = -1; last = None
    for m in rings(box, margin, room.bounds):
        if best is not None and best[0] <= m / RING_WORTH: break
        q = _square(box, margin + m, r, room); slots = _slots(q, 2 * r + gap, 2 * r + dwg.LEAD_LEVEL + 1.5)
        if len(slots) < len(items):      # one square is too short: a second one outside it
            q = np.vstack([q, _square(box, margin + m + 2 * r + gap + 1, r, room)]); slots = _slots(q, 2 * r + gap, 2 * r + dwg.LEAD_LEVEL + 1.5)
        size = round(float(np.ptp(q[:, 0]) + np.ptp(q[:, 1])), 1) if len(q) else 0
        if not len(slots) or size == seen: continue      # the paper ends here
        seen = size
        here = _apart(_settle(items, q, slots, r, gap, room, lead, runs_over, fixed), r, gap, room, lead, fixed)
        s = score(here, m); s = (s[0] + sum(n not in {o[0] for o in here} for n, _ in items), s[1], [*s[2], *(n for n, _ in items if n not in {o[0] for o in here})])
        if any(n not in drop for n in s[2]): continue      # no place for one that has to stay
        if best is None or s[0] < best[0] - 1e-9: best = s; last = (q, slots, m)
    if last and best[1] and best[2]:      # with some left out the others can stand better
        q, slots, m = last
        again = score(_apart(_settle([i for i in items if i[0] not in best[2]], q, slots, r, gap, room, lead, runs_over, fixed), r, gap, room, lead, fixed), m)
        if again[0] <= m / RING_WORTH and len(again[1]) == len(best[1]): best = again[0], again[1], best[2]
    return (best[1], best[2]) if best else ([], [n for n, _ in items])


def _apart(out, r, gap, room, lead, fixed):
    """balloons side by side whose level ends face each other get FACE between those ends: the balloons on one side of the pair
    move along their row, or one of the two steps out of the row, where there is room and nothing gets worse."""
    out = list(out); weight = lambda o: sum(sum(v.values()) for v in tangles(o, r, room, lead, fixed, touch=True).values())
    def ok(o, moved):
        C = np.array([c for _, c, _ in o], float); m = np.array(sorted(moved))
        if not room.free(C[m], r).all(): return False
        d = np.hypot(C[m, None, 0] - C[None, :, 0], C[m, None, 1] - C[None, :, 1]); d[np.arange(len(m)), m] = np.inf
        return d.min() >= 2 * r + gap - 1e-6 and all(dwg.lead_problem(lead(o[i][1], o[i][2], r)) is None for i in moved)
    for _ in range(len(out)):
        rows = {}
        for i, (_, c, _) in enumerate(out): rows.setdefault(round(float(c[1]), 1), []).append(i)
        done = True
        for row in rows.values():
            row.sort(key=lambda i: out[i][1][0]); P = {i: lead(out[i][1], out[i][2], r) for i in row}
            for k in range(len(row) - 1):
                a, b = row[k], row[k + 1]; short = FACE + 0.1 - (P[b][1][0] - P[a][1][0])
                if not (P[a][1][0] > out[a][1][0] and P[b][1][0] < out[b][1][0] and short > 0): continue      # not facing, or far enough apart
                was = weight(out)
                up = lambda i: math.copysign(2 * TOUCH + 0.5, out[i][1][1] - out[i][2][1])      # away from the view
                ways = [w for more in (0, 3, 6) for w in ((row[k + 1:], (short + more, 0)), (row[:k + 1], (-short - more, 0)))]      # a little more where a leader would stand upright
                for side, d in (*ways, ([b], (0, up(b))), ([a], (0, up(a))), ([b], (0, -up(b))), ([a], (0, -up(a)))):
                    new = list(out)
                    for i in side: new[i] = (out[i][0], np.asarray(out[i][1], float) + d, out[i][2])
                    if ok(new, side) and weight(new) < was - 1e-9: out = new; done = False; break
                if not done: break
            if not done: break
        if done: break
    return out


def _settle(items, q, slots, r, gap, room, lead, runs_over, fixed):
    """one place of q for each item: the slots with the shortest way from tip to balloon together (such lines do not cross), then each
    on its own and in pairs while that helps."""
    P, own, start = [], [], []
    for num, tip in items:
        a = np.asarray(tip, float); p = np.array([lead(c, a, r) for c in q])
        k = 1000.0 * np.array([dwg.lead_problem(w) is not None for w in p]) + np.array([dwg.lead_cost(w) for w in p])
        k += .4 * np.linalg.norm(np.diff(p, axis=1), axis=2).sum(1) + 3 * runs_over(num, p) + 3 * CROSS * room.hits(p) + 25 * room.lined(p)
        k += 1000.0 * (np.linalg.norm(q - a, axis=1) <= r + dwg.LEAD_LEG_MIN)
        for _, c, t in fixed: k += _pair(q, p, np.asarray(c, float), lead(c, t, r), r, gap)
        P.append(p); own.append(k); start.append(np.linalg.norm(q - a, axis=1))
    A = [np.asarray(t, float) for _, t in items]
    if not items: return []
    rows, cols = linear_sum_assignment(np.array(start)[:, slots]); at = {int(i): slots[j] for i, j in zip(rows, cols)}
    known = {}      # (i, j): (where j stands, what each place of i costs beside it)
    def beside(i, but=()):
        k = own[i].copy()
        for j in at:
            if j == i or j in but: continue
            if known.get((i, j), (None,))[0] != at[j]: known[i, j] = at[j], _pair(q, P[i], q[at[j]], P[j][at[j]], r, gap)
            k += known[i, j][1]
        return k
    for _ in range(10):
        moved = False
        for i in at:
            k = beside(i); b = int(np.argmin(k))
            if k[b] < k[at[i]] - 1e-6: at[i] = b; moved = True
        for i in at:
            for j in at:
                if j <= i or not (np.linalg.norm(q[at[i]] - q[at[j]]) < 60): continue
                if not (_crossed(P[i][at[i]][None], P[j][at[j]]) | _touch(P[i][at[i]][None], P[j][at[j]]))[0]: continue
                ki, kj = beside(i, (j,)), beside(j, (i,)); si, sj = at[i], at[j]
                both = lambda x, y: ki[x] + kj[y] + _pair(q[[x]], P[i][[x]], q[y], P[j][y], r, gap)[0]
                if both(sj, si) < both(si, sj) - 1e-6: at[i], at[j] = sj, si; moved = True
        if not moved: break
    return [(items[i][0], q[at[i]], A[i]) for i in sorted(at)]
