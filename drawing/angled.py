"""Angled flats of a bent part: which sizes fix them, and which are still missing (DRAWING-RULES 80).

A bent flat that is not square to X, Y or Z is fixed by its angle (the bend table has it), its place, and the place of its
free end. One size along one axis can give only one of those two, so what is enough depends on what else the sheet gives.
Every size that touches the flat is one linear equation in those unknowns (thickness, radius and angles are known), and an
unknown is fixed when the equations give it. That way no size is asked for twice."""
import math

import numpy as np

import feat

TOL = .01
FAR = 135.0      # past this bend angle the two faces meet too far off the part to size to
WEAK = 10.0      # a size that has to be multiplied by more than this to give the length does not fix it


class _Pt:
    """one place a size can go to. row: {unknown: factor} of its position along axis k."""
    def __init__(self, kind, k, p, row, along, legs=()):
        self.kind, self.k, self.p, self.row, self.along, self.legs = kind, k, p, row, along, legs
        self.x = float(p @ feat.AX[k])


class Angled:
    def __init__(self, faces, near, t):
        """faces: unfold._Face list with .t set; near: {edge: [face numbers]}; t: sheet thickness."""
        self.planes, self.ends, self.pts = [], [], []        # planes: (normal, middle offset); ends: (plane, way, reach)
        self.free = []                                       # relations no size is needed for
        import unfold as U
        flat = {i for i, f in enumerate(faces) if f.kind == 'PLANE' and f.t is not None and abs(f.t - t) <= U.TOL}
        for j, g in enumerate(faces):
            if g.kind == 'CYLINDER':
                on = {i: e for e in g.edges for i in near[e] if i in flat and abs(g.d @ faces[i].n) < 1e-6}
                got = list(on.items())
                for i, e in got:
                    self._end(faces[i], e, g.d, {q for q in faces[i].edges if any(faces[h].kind == 'CYLINDER' and abs(faces[h].d @ faces[i].n) < 1e-6 for h in near[q])}, t)
                for a in range(len(got)):
                    for b in range(a):
                        self._bend(g, faces[got[b][0]], faces[got[a][0]], t)
        real = [(k, float(f.o @ w)) for i in flat for f in [faces[i]] for k, w in feat.AX.items() if abs(f.n @ w) > 1 - 1e-6]
        real += [(q.k, q.x) for q in self.pts if q.kind in ('end', 'top')]      # a size this close to a face or a corner is that one's, not a bend line's
        self.pts = [q for q in self.pts if q.kind != 'start' or not any(k == q.k and 1e-3 < abs(x - q.x) < 5 * TOL for k, x in real)]
        self.square = {i for i, (n, _) in enumerate(self.planes) if max(abs(n)) > 1 - 1e-6}
        used = {v for q in self.pts for v in q.row}
        self.wanted_ends = [(('e', i), ('c', e[0])) for i, e in enumerate(self.ends) if e[0] not in self.square and ('e', i) in used]
        self.wanted = [('c', i) for i in range(len(self.planes)) if i not in self.square and ('c', i) in used]

    def _plane(self, f, t):
        n = f.n * np.sign(next(x for x in f.n if abs(x) > 1e-6)); c = float((f.o - f.n * t / 2) @ n)
        for i, (m, d) in enumerate(self.planes):
            if m @ n > 1 - 1e-9 and abs(c - d) < TOL:
                return i
        self.planes.append((n, c)); return len(self.planes) - 1

    def _end(self, f, e, d, bent, t):
        """the free end of a flat, across from the bend it hangs on."""
        import unfold as U
        m = np.cross(f.n, d); m /= np.linalg.norm(m); m *= np.sign((U._inside(f) - U._v(e.position_at(.5))) @ m)
        pts = [(U._v(q.position_at(s)), q) for q in f.edges for s in (0, .5, 1)]; top = max(p @ m for p, _ in pts)
        at = [(p, q) for p, q in pts if abs(p @ m - top) < 1e-3]
        if any(q in bent for _, q in at):
            return
        a = self._plane(f, t); p = np.mean([p for p, _ in at], axis=0)
        i = next((i for i, (b, w, r) in enumerate(self.ends) if a == b and w @ m > 1 - 1e-9 and abs(r - top) < 1.5 * t), None)
        if i is None:
            self.ends.append((a, m, top)); i = len(self.ends) - 1
        n = self.planes[a][0]
        for k, w in feat.AX.items():
            if abs(d @ w) < 1e-6:
                self.pts.append(_Pt('end', k, p, {('c', a): float(n @ w), ('e', i): float(m @ w)}, d))

    def _bend(self, g, f, h, t):
        """the places on a bend: where it starts and stops, its outermost point along an axis, and where its two faces would meet."""
        import unfold as U
        a, b = self._plane(f, t), self._plane(h, t); s = -1 if g.concave else 1; u, v = s * f.n, s * h.n
        na, nb = self.planes[a][0], self.planes[b][0]
        if a == b or abs(na @ nb) > 1 - 1e-6:
            if a != b:
                self.free.append({('c', a): 1., ('c', b): -float(np.sign(na @ nb))})      # folded flat onto itself: the radius says it
            return
        mid = U._v(f.f.center()); C = g.c + ((mid - g.c) @ g.d) * g.d; M = np.linalg.inv(np.array([na, nb, g.d])); turn = math.acos(np.clip(u @ v, -1, 1))
        lo, hi = C + g.r * u, C + g.r * v; meet = C + g.r * (u + v) / (1 + u @ v)
        for k, w in feat.AX.items():
            if abs(g.d @ w) > 1e-6:
                continue
            i = 'XYZ'.index(k); row = {('c', a): float(M[i, 0]), ('c', b): float(M[i, 1])}; put = lambda kind, p: self.pts.append(_Pt(kind, k, p, row, g.d, (lo, hi)))
            put('start', lo); put('start', hi)
            for q in (w, -w):
                x, y = math.acos(np.clip(u @ q, -1, 1)), math.acos(np.clip(q @ v, -1, 1))
                if abs(x + y - turn) < 1e-6 and min(x, y) > 1e-3:
                    put('top' if s > 0 else 'start', C + g.r * q)
            put('meet' if s > 0 and math.degrees(turn) <= FAR else 'start', meet)

    # ---- what is fixed
    def _rows(self, given):
        rows = [{('c', i): 1.} for i in self.square] + self.free          # a square flat has its own check
        return rows + [q.row for q in self.pts if given(q.k, q.x)]

    def _fixed(self, what, rows):
        """do these equations give an unknown (or another equation: is it a repeat)?"""
        what = what if isinstance(what, dict) else {what: 1.}; ids = {v: i for i, v in enumerate(sorted({v for r in (*rows, what) for v in r}))}
        A = np.zeros((len(ids), len(rows)))
        for j, r in enumerate(rows):
            for v, q in r.items():
                A[ids[v], j] = q
        want = np.zeros(len(ids))
        for v, q in what.items():
            want[ids[v]] = q
        if not rows:
            return False
        y = np.linalg.lstsq(A, want, rcond=1e-9)[0]
        return np.abs(A @ y - want).max() < 1e-6 and np.abs(y).max() <= WEAK

    def plan(self, given, can=lambda q: True):
        """the sizes to add, in order, until every angled flat is fixed. given(axis, position): is it on the sheet?
        can(place): can it be drawn?"""
        base = self._rows(given); out = []; rows = list(base); has = lambda q: given(q.k, q.x) or any(o.k == q.k and abs(o.x - q.x) < 1e-3 for o in out)
        gives = lambda q: [o.row for o in self.pts if o.k == q.k and abs(o.x - q.x) < 1e-3]      # everything in line with it

        def add(q):
            out.append(q); rows.extend(gives(q))
        for e, c in self.wanted_ends:                          # its free end first: a real corner
            for _ in range(2):
                if self._fixed(e, rows) and self._fixed(c, rows):
                    break
                own = [q for q in self.pts if q.kind == 'end' and e in q.row and not self._fixed(q.row, rows)]
                side = lambda q: any(o is not q and o.p is q.p and has(o) for o in self.pts)      # the other size of the same corner is given
                own.sort(key=lambda q: (not (self._fixed(e, rows + [q.row]) and self._fixed(c, rows + [q.row])), not side(q), -abs(q.row[e])))
                hit = next((q for q in own if can(q)), None)
                if hit is None:
                    break
                add(hit)
        while left := [c for c in self.wanted if not self._fixed(c, rows)]:      # then flats that bend on at both ends
            own = [(not self._fixed(c, rows + [q.row]), q.kind == 'meet', -abs(q.row[c]), i, q) for c in left for i, q in enumerate(self.pts)
                   if q.kind in ('top', 'meet') and abs(q.row.get(c, 0)) > 1e-6 and not self._fixed(q.row, rows)]
            hit = next((q for *_, q in sorted(own, key=lambda o: o[:4]) if can(q)), None)
            if hit is None:
                break
            add(hit)
        need = {v for w in (*self.wanted_ends, self.wanted) for v in w}
        for q in sorted(out, key=lambda q: ('meet', 'top', 'end').index(q.kind)):      # a later one can make an earlier one a repeat
            less = base + [r for o in out if o is not q for r in gives(o)]
            if need and all(self._fixed(v, less) for v in need):
                out.remove(q)
        return out
