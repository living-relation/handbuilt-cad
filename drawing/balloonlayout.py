"""Balloon layouts a person picks for a view (DRAWING-RULES 27c): a pattern and a spacing. Nothing picked: best fit at normal spacing,
which is how asm.py and balloonroom.py place them.

The owner, 2027-01-02: "give the user a few pre defined choices for balloon layout patterns such as frame, above, below, circle, tight,
loose, and others you can determine now as choices appropriately". He approved the list below the same day.

Where to type it, one choice for every view or one for each:

    balloon_layout = 'above'                                      every view of the drawing
    balloon_layout = {'exploded': 'frame, loose', 'top': 'left'}  view by view: VIEWS, and 'all' for the rest
    a step of stage_sheets: its own 'balloon_layout'

Rows and columns follow ISO 6433:2012, 4.5: "part references should preferably be arranged in horizontal rows and/or vertical columns";
4.4: "Part references shall be placed outside the outlines of the parts concerned", leader lines "shall not intersect" and "should be
kept as short as practicable" (free sample: https://cdn.standards.iteh.ai/samples/51527/d4eaa720fb0448bea2952817ce24d508/ISO-6433-2012.pdf).
"""
import math

import numpy as np
from scipy.optimize import linear_sum_assignment

import balloonroom as BR
import dwg

SIDES = {'above': ('above',), 'below': ('below',), 'left': ('left',), 'right': ('right',), 'above and below': ('above', 'below'),
         'left and right': ('left', 'right'), 'frame': ('above', 'right', 'below', 'left')}
PATTERNS = ('best fit', 'frame', 'circle', 'above', 'below', 'left', 'right', 'above and below', 'left and right')
SPACINGS = {'tight': (-2.0, 16.0, 10.0, 2.0), 'normal': (0.0, 19.0, 14.0, 2.0), 'loose': (10.0, 24.0, 20.0, 10.0)}      # mm: farther from the view than usual; centre to centre in a row; in a column; best fit: clear between circles
VIEWS = ('assembled', 'open', 'exploded', 'front', 'top', 'right', 'steps', 'all')
ROWS = 4              # rows, one outside the other, that are tried
CROSSED = 3.0         # a crossing less is worth three times what best fit gives for it: whoever picks a pattern wants the balloons in it, not in another view
NOT_BENT = 5.0        # what a leader without its bend counts, beside 1 for a crossing (rule 108a holds the drawing for it)


OVER = 3.0            # mm of longer leader a layout takes to keep it off one drawn edge of another part (rule 24)
BACK = 20.0           # ... and off a leader that first runs away from its balloon and then back, like a hook


class Layout:
    """one view's choice. usual: nothing that changes how the view was always drawn."""
    def __init__(s, pattern='best fit', spacing='normal'):
        s.pattern, s.spacing = pattern, spacing; s.out, s.row, s.col, s.gap = SPACINGS[spacing]; s.usual = pattern == 'best fit' and spacing == 'normal'
        s.best = pattern == 'best fit'

    def __str__(s): return f'{s.pattern}, {s.spacing}'

    def side(s, box):
        """is a place on a side of the view this pattern uses? None: all sides are."""
        if s.best or s.pattern in ('circle', 'frame'): return None
        x0, y0, x1, y1 = box; on = {'above': lambda q: q[1] > y1, 'below': lambda q: q[1] < y0, 'left': lambda q: q[0] < x0, 'right': lambda q: q[0] > x1}
        return lambda q: any(on[k](q) for k in SIDES[s.pattern])


USUAL = Layout()


def read(words):
    """the Layout of a typed choice: 'above', 'loose', 'left and right, tight', in any order. Anything else is refused with the list."""
    if words is None: return USUAL
    if isinstance(words, Layout): return words
    left = ' '.join(str(words).lower().replace(',', ' ').replace('_', ' ').replace('-', ' ').split()); got = {}
    for name in SPACINGS:
        if name in left.split(): got['spacing'] = name; left = ' '.join(w for w in left.split() if w != name); break
    if left in PATTERNS: got['pattern'] = left
    elif left or not got:
        raise ValueError(f"balloon_layout {words!r} is no choice. Pattern: {', '.join(PATTERNS)}. Spacing: {', '.join(SPACINGS)} (DRAWING-RULES 27c)")
    return Layout(**got)


def load(typed):
    """{view: Layout} of spec 'balloon_layout'; refused before the drawing starts when a view or a choice is not known."""
    if not isinstance(typed, dict): typed = {'all': typed}
    if bad := [k for k in typed if k not in VIEWS]:
        raise ValueError(f"balloon_layout: no view {bad[0]!r}; the views are {', '.join(VIEWS)} (DRAWING-RULES 27c)")
    every = read(typed.get('all'))
    return {v: read(typed[v]) if v in typed else every for v in VIEWS}


def _spread(n, rows):
    """n balloons over so many rows, the fuller rows nearest the view."""
    return [n // rows + (k < n % rows) for k in range(rows)]


class _Open:
    """which places are open: room round the view, and `free`. A row's line is looked at once, every mm."""
    def __init__(s, room, r, free): s.room, s.r, s.also, s.seen = room, r, free, {}
    def __call__(s, q): return s.room.free(q, s.r) & (True if s.also is None else np.array([bool(s.also(p)) for p in q], bool))
    def line(s, v, level, flat):
        if (level, flat) not in s.seen: s.seen[level, flat] = s(_line(v, level, flat)) if len(v) else np.zeros(0, bool)
        return s.seen[level, flat]


def _line(v, level, flat): return np.c_[v, np.full(len(v), level)] if flat else np.c_[np.full(len(v), level), v]


def _row(side, n, rows, mid, box, m, lay, r, bounds, free):
    """n free places on one side of the view, evenly apart, in so many rows; None where there are not that many."""
    flat = side in ('above', 'below'); k = 0 if flat else 1; pitch = lay.row if flat else lay.col; step = lay.col if flat else lay.row
    lo, hi = bounds[k] + r, bounds[k + 2] - r; out = []; counts = _spread(n, rows)
    for i, c in enumerate(counts):
        at = mid + (pitch / 2 if i % 2 and c == counts[0] else 0); far = m + i * step
        level = {'above': box[3] + far, 'below': box[1] - far, 'left': box[0] - far, 'right': box[2] + far}[side]
        fine = np.arange(lo, hi + 1e-6, 1.0); on = free.line(fine, level, flat); half = (c - 1) * pitch / 2
        if not on.any(): return None
        cut = np.flatnonzero(np.diff(on)) + 1
        runs = [(g[0] + half, g[-1] - half) for g, o in zip(np.split(fine, cut), np.split(on, cut)) if o[0] and np.ptp(g) >= 2 * half]
        if runs: at = min((min(max(at, x), y) for x, y in runs), key=lambda v: abs(v - at))      # the whole row where nothing is in the way
        a = at - half
        j = a + pitch * np.arange(math.ceil((lo - a) / pitch - 1e-9), math.floor((hi - a) / pitch + 1e-9) + 1)
        mm = np.clip(j - lo, 0, len(fine) - 1); j = j[on[np.floor(mm + 1e-6).astype(int)] & on[np.ceil(mm - 1e-6).astype(int)]]; q = _line(j, level, flat)
        if len(q) < c: return None
        q = q[np.sort(np.argsort(np.abs(q[:, k] - at), kind='stable')[:c])]
        if np.ptp(q[:, k]) > c * pitch + 1e-6: return None      # past something in the way it may skip one place, no more: a balloon far off reads as lost
        out.append(q)
    return np.vstack(out)


def _share(items, pattern, box, m, lay, r):
    """{side: the numbers of its items}: each goes to the side nearest to its tip, and every side gets its part: half each, or round a
    frame as many as the side is long."""
    sides = SIDES[pattern]; n = len(items)
    if len(sides) == 1: return {sides[0]: list(range(n))}
    w, h = box[2] - box[0] + 2 * m, box[3] - box[1] + 2 * m; L = {'above': w / lay.row, 'below': w / lay.row, 'left': h / lay.col, 'right': h / lay.col}
    if pattern != 'frame': L = dict.fromkeys(sides, 1)
    cap = {s: max(1, math.ceil(n * L[s] / sum(L[q] for q in sides) - 1e-9)) + (pattern == 'frame') for s in sides}      # one more round a frame: nobody counts its sides, a leader across the view is seen
    far = {'above': lambda a: box[3] - a[1], 'below': lambda a: a[1] - box[1], 'left': lambda a: a[0] - box[0], 'right': lambda a: box[2] - a[0]}
    slots = [s for s in sides for _ in range(cap[s])]
    i, j = linear_sum_assignment(np.array([[far[s](a) for s in slots] for _, a in items], float))
    return {s: got for s in sides if (got := [int(a) for a, b in zip(i, j) if slots[b] == s])}


def _round(n, box, m, lay, r, bounds, free):
    """places for n balloons evenly round a circle outside the view, started at a few angles. Where the paper is too small for the
    circle it is pressed flat: an ellipse round the view. Where something is in the way: the free places that are left on it."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2; w, h = (box[2] - box[0]) / 2, (box[3] - box[1]) / 2
    R = max(math.hypot(w, h) + m, lay.row / (2 * math.sin(math.pi / n)) if n > 1 else 0)
    a = min(R, cx - bounds[0] - r, bounds[2] - r - cx); b = min(R, cy - bounds[1] - r, bounds[3] - r - cy)
    if a < w + r or b < h + r: return
    t = np.linspace(0, 2 * math.pi, 721); s = np.r_[0, np.cumsum(np.hypot(np.diff(a * np.cos(t)), np.diff(b * np.sin(t))))]      # even along the line, an ellipse too
    def at(n, k): q = np.interp((np.arange(n) + k) / n * s[-1], s, t); return np.c_[cx + a * np.cos(q), cy + b * np.sin(q)]
    if s[-1] / n < lay.col: return
    even = [q for k in range(6) if free(q := at(n, k / 6)).all()]
    for q in even or [q[free(q)] for k in (0, .5) for q in [at(int(s[-1] / lay.row), k)]]:
        if len(q) >= n: yield q, 0.0


def _tries(items, box, m, lay, r, bounds, free):
    """sets of places for the whole view, the plainest first: [(places, what they count for: a second row is no first choice)]."""
    n = len(items)
    if lay.pattern == 'circle': yield from _round(n, box, m, lay, r, bounds, free); return
    who = _share(items, lay.pattern, box, m, lay, r); A = np.array([a for _, a in items], float)
    first = 0
    for rows in range(1, ROWS + 1):
        if first and rows > first + 1: return
        for shift in (0, .25, .5, 1, -1):
            got = []
            for s, ids in who.items():
                k = 0 if s in ('above', 'below') else 1; mid = (A[ids, k].mean() + (box[k] + box[k + 2]) / 2) / 2
                got.append(_row(s, len(ids), min(rows, len(ids)), mid + shift * (lay.row if k == 0 else lay.col), box, m, lay, r, bounds, free))
            if all(g is not None for g in got): first = first or rows; yield np.vstack(got), (rows - 1) / 2


def _leads(A, q, r):
    """asm.balloon_lead from every tip of A to every place of q at once, and which of them dwg.lead_problem would refuse. Same numbers,
    worked out together: a crowded view tries thousands of them (tests/test_balloon_layout.py holds the two alike)."""
    a, c = np.broadcast_arrays(A[:, None], q[None]); s = np.where(c[..., 0] >= a[..., 0], 1, -1); end = c - np.stack([s * r, 0 * s], -1)
    knee = end - np.stack([s * dwg.LEAD_LEVEL, 0 * s], -1); dx, dy = (knee[..., 0] - a[..., 0]) * s, np.abs(knee[..., 1] - a[..., 1])
    flat = (dx > 0) & (dy > 1e-6) & (np.degrees(np.arctan2(dy, np.abs(dx))) < dwg.LEAD_GOOD[0])
    t = np.minimum(math.radians(45), np.arcsin(np.minimum(1, np.maximum(dy, 1e-9) / dwg.LEAD_LEG_MIN)))
    x = a[..., 0] + s * dy / np.tan(t); x = np.where((end[..., 0] - x) * s < dwg.LEAD_LEVEL, end[..., 0] - s * dwg.LEAD_LEVEL, x)
    knee[..., 0] = np.where(flat, x, knee[..., 0]); d = knee - a; up = np.degrees(np.arctan2(np.abs(d[..., 1]), np.abs(d[..., 0])))
    return np.stack([a, knee, end], -2), (up < dwg.LEAD_FLAT) | (up > dwg.LEAD_STEEP) | (np.hypot(d[..., 0], d[..., 1]) < dwg.LEAD_LEG_MIN - 1e-6)


def _looks(n, P, edges):
    """what the leaders P of item n cost for how they read, in mm: edges of other parts under them, hooks (dwg.doubles_back)."""
    P = np.asarray(P, float); return OVER * np.asarray(edges(n, P), float) + BACK * ((P[:, 1, 0] - P[:, 0, 0]) * (P[:, 2, 0] - P[:, 1, 0]) < 0)


def _match(items, q, r, room, edges):
    """a place of q for each item: the shortest leaders together (straight lines chosen that way do not cross), then two that still
    cross trade places (or three do) while that leaves fewer crossings, or as many with shorter leaders."""
    A = np.array([a for _, a in items], float); n = len(items); k = np.arange(n); P, no = _leads(A, q, r)
    own = np.linalg.norm(np.diff(P, axis=2), axis=3).sum(2) + 1000.0 * no + 300.0 * np.array([room.hits(row) for row in P]) + np.array([_looks(n, row, edges) for (n, _), row in zip(items, P)])
    at = linear_sum_assignment(own)[1]; every = P.reshape(-1, 3, 2); seat = np.tile(q, (n, 1)); known = {}
    def hits(i, s, at, but=()):
        """how badly each other leader, as they stand, meets item i's from place s: 1, over a number 3."""
        if (i, s) not in known:
            p = P[i, s]; known[i, s] = (BR._crossed(every, p) + 3.0 * ((BR._over(seat, p) < r + .5) | (BR._over(q[s], every) < r + .5))).reshape(n, -1)
        w = known[i, s][k, at]; w[[i, *but]] = 0; return w
    def cost(ids, at):
        """what the items ids cost where they stand, each pair among them once."""
        return sum(100 * sum(hits(i, at[i], at, ids[:x])) + own[i, at[i]] for x, i in enumerate(ids))
    for _ in range(6):
        moved = False
        for i in range(n):
            met = np.flatnonzero(hits(i, at[i], at))
            if not len(met): continue
            best = None
            for ids in [(i, j) for j in range(n) if j != i] + [(i, int(j), l) for j in met for l in range(n) if l not in (i, j)]:
                was = cost(ids, at)
                for turn in range(1, len(ids)):      # two trade places, or three pass theirs on
                    new = at.copy(); new[list(ids)] = np.roll(at[list(ids)], turn); d = cost(ids, new) - was
                    if d < -1e-6 and (best is None or d < best[0]): best = (d, new)
            if best: at = best[1]; moved = True
        if not moved: break
    return [(items[i][0], q[at[i]], items[i][1]) for i in range(n)]


def _bend(out, r, room, lead, free, far=9):
    """a balloon level with its tip, or right over it, moves the shortest way along its row until its leader bends (rule 108a)."""
    out = list(out)
    for i, (n, c, a) in enumerate(out):
        if dwg.lead_problem(lead(c, a, r)) is None: continue
        rest = np.array([o[1] for j, o in enumerate(out) if j != i], float).reshape(-1, 2)
        for q in (c + d for k in range(1, far) for d in ((k, 0), (-k, 0), (0, k), (0, -k))):
            if (dwg.lead_problem(lead(q, a, r)) is None and room.free(q[None], r)[0] and (free is None or free(q))
                    and (not len(rest) or np.hypot(*(rest - q).T).min() >= 2 * r + 2 - 1e-6)): out[i] = (n, q, a); break
    return out


def _retip(out, r, room, lead, tips, edges):
    """a leader that still meets another one, has no bend, or reads badly (_looks), points at another clear spot of its own part where that clears it."""
    was = out; out = list(out); moved = False; P = np.array([lead(c, a, r) for _, c, a in out]); C = np.array([c for _, c, _ in out], float)
    for i, (n, c, a) in enumerate(out):
        j = np.arange(len(out)) != i; meets = lambda p: (BR._crossed(P[j], p) | (BR._over(C[j], p) < r + .5) | (BR._over(C[i], P[j]) < r + .5)).any()
        ugly = _looks(n, P[i][None], edges)[0]; must = meets(P[i]) or dwg.lead_problem(P[i])
        if n not in tips or not (must or ugly): continue
        t = np.asarray(tips[n], float); t = t[::max(1, len(t) // 40)]
        if len(out) > 1: t = t[np.hypot(t[:, None, 0] - P[None, j, 0, 0], t[:, None, 1] - P[None, j, 0, 1]).min(1) >= 4.0]
        if not len(t): continue
        L, no = _leads(t, C[i][None], r); L = L[:, 0]; no = no[:, 0] | (room.hits(L) > 0)
        for p, seat in zip(P[j], C[j]): no |= BR._crossed(L, p) | (BR._over(seat, L) < r + .5)
        if (BR._over(C[i], P[j]) < r + .5).any() or no.all(): continue      # another leader runs over this balloon: no spot helps
        w = np.linalg.norm(np.diff(L, axis=1), axis=2).sum(1) + _looks(n, L, edges) + 1e6 * no; k = int(np.argmin(w))
        if not must and w[k] > np.linalg.norm(np.diff(P[i], axis=0), axis=1).sum() + ugly - 1: continue
        out[i] = (n, c, t[k]); P[i] = L[k]; moved = True
    return out if moved else was


STARTS = 1750         # tries from other leader tips, times the balloons squared, for each distance from the view: 35 tries for 7 balloons, 2 for 26
ALL_TRIES = 8000     # the same for all distances together: a crowded view stops at the best it has found


def _long(out, r, lead): return sum(float(np.linalg.norm(np.diff(lead(c, a, r), axis=0), axis=1).sum()) for _, c, a in out)
def _ugly(out, r, lead, edges): return sum(float(_looks(n, [lead(c, a, r)], edges)[0]) for n, c, a in out)


def _seat(items, q, r, room, lead, free, tips, meets, left, edges):
    """the balloons on the places q. While leaders still meet: other spots on the parts, and another order for those; then again from
    other spots, the same ones at every run, while left[0] lasts: the best read of the first few ways that are clear."""
    rng = np.random.default_rng(0); best = None; now = items; clear = 0
    while True:
        left[1] -= len(items) ** 2; out = _bend(_match(now, q, r, room, edges), r, room, lead, free)
        for _ in range(3 if tips else 0):
            was = out; out = _retip(out, r, room, lead, tips, edges)
            if out is was or not meets(out): break
            out = _retip(_bend(_match([(n, a) for n, _, a in out], q, r, room, edges), r, room, lead, free), r, room, lead, tips, edges)
        k = sum(sum(w.values()) for w in meets(out).values()) + NOT_BENT * sum(dwg.lead_problem(lead(c, a, r)) is not None for _, c, a in out)
        ugly = _ugly(out, r, lead, edges); k = (k, _long(out, r, lead) + ugly)
        if best is None or k < best[0]: best = (k, out)
        clear += not k[0]
        if not tips or clear > 7 or not (k[0] or ugly) or left[0] < len(items) ** 2: break
        left[0] -= len(items) ** 2
        now = []
        for n, a in items:      # a clear spot of each part, 4 mm from the ones before it
            t = np.asarray(tips.get(n, [a]), float); t = t[rng.permutation(len(t))[:20]]
            now.append((n, next((p for p in t if all(np.hypot(*(p - b)) >= 4 for _, b in now)), t[0])))
    return best[1]


def arrange(lay, items, box, margin, r, gap, room, lead, drop=(), fixed=(), free=None, tips=None, edges=None):
    """the balloons of one view in the picked pattern: ([(number, centre, tip)], [numbers left to another view]), or None where the paper
    has no room for it even at a closer spacing. As balloonroom.arrange: it goes farther out while that clears a crossing, and what still crosses may go to
    another view (rule 27a). free: which places are open. tips: {number: every clear spot of its part}; edges: as
    balloonroom's runs_over, the edges of other parts under leaders."""
    if not items: return [], []
    edges = edges or (lambda n, P: np.zeros(len(P))); best = None; items = [(n, np.asarray(a, float)) for n, a in items]; idle = 0; left = [STARTS, ALL_TRIES]
    def bad(out, touch): return BR.tangles(out, r, room, lead, fixed, touch=touch)
    open_ = _Open(room, r, free)
    for m in (*BR.rings(box, margin, room.bounds), -4, -8, -12):      # less far than picked only where the paper has no other room
        if best is not None and (m < 0 or idle > 4 or best[0] <= m / BR.RING_WORTH or left[1] < 0): break
        idle += best is not None; left = [STARTS, left[1]]
        for q, more in _tries(items, box, max(margin + m + lay.out, r + 1), lay, r, room.bounds, open_):
            if best is not None and left[1] < 0: break
            if len(q) > 1 and np.sort(np.hypot(*(q[:, None] - q[None]).transpose(2, 0, 1)), axis=1)[:, 1].min() < 2 * r + gap - 1e-6: continue      # a row meets a column
            out = _seat(items, q, r, room, lead, free, tips or {}, lambda o: bad(o, False), left, edges)
            long = (_long(out, r, lead) + _ugly(out, r, lead, edges)) / len(out)
            rank = (CROSSED * sum(sum(v.values()) for v in bad(out, True).values()) / 2 + NOT_BENT * sum(dwg.lead_problem(lead(c, a, r)) is not None for _, c, a in out)
                    + m / BR.RING_WORTH + more)
            if best is None or (rank, long) < best[:2]: best = (rank, long, out); idle = 0
            if rank <= m / BR.RING_WORTH: break
        if best and not any(dwg.lead_problem(lead(c, a, r)) for _, c, a in best[2]) and max((w for v in bad(best[2], lay.spacing != 'tight').values() for w in v.values()), default=0) < 1: break      # nothing crosses
    if best is None:      # the pattern stays, closer together
        less = {'loose': 'normal', 'normal': 'tight'}.get(lay.spacing)
        return arrange(Layout(lay.pattern, less), items, box, margin, r, gap, room, lead, drop, fixed, free, tips, edges) if less else None
    out, gone = best[2], []
    def worst():
        b = {n: sum(w.values()) for n, w in bad(out, False).items()}
        for n, c, a in out: b[n] = b.get(n, 0) + NOT_BENT * (dwg.lead_problem(lead(c, a, r)) is not None)
        return {n: w for n, w in b.items() if w and n in drop}
    while can := worst():
        n = max(can, key=can.get); gone.append(n); out = [o for o in out if o[0] != n]
    if gone and out and (again := arrange(lay, [(n, a) for n, _, a in out], box, margin, r, gap, room, lead, (), fixed, free, tips, edges)) and len(bad(again[0], False)) == 0: out = again[0]      # no gaps in the row
    return _bend(out, r, room, lead, free, 40), gone      # one without its bend would hold the drawing: it may leave its row
