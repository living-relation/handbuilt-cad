"""A balloon's leader in an exploded view keeps off the other parts where a free place exists (DRAWING-RULES 24a; the owner picked it
2027-01-01). A leader that has no such place stays as it is: a note in the check report, never a stop.

Used after the balloons have their places: only a leader that runs over another part is moved, to another point of its own part or a place
farther out, and only where it then runs over fewer parts and nothing else gets worse. So a view with no such leader is drawn as before.
"""
import numpy as np

import balloonroom as BR
import dwg

OVER = 1.0        # mm of a leader on another part that count
TIPS = 24         # points of the part tried
WORTH = 1000.0    # one part less under a leader counts before any length


def silhouettes(view, shapes):
    """{item: the area its shapes cover in the view, in page mm}."""
    import shapely
    from build123d import Shape
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    mid = np.array([(view.umin + view.umax) / 2, (view.vmin + view.vmax) / 2]); ctr = np.array([view.cx, view.cy]); out = {}
    for k, shs in shapes.items():
        tri = []
        for s in shs:
            size = max(s.bounding_box().size)
            s = Shape(BRepBuilderAPI_Copy(s.wrapped, True, False).Shape())      # a display mesh changes the part's own bytes, and with them the views kept from an earlier build
            vs, ts = s.tessellate(max(size * .01, .05), .5)
            if ts:
                p = np.array([tuple(q) for q in vs]); tri.append((ctr + (np.c_[p @ view.r, p @ view.u] - mid) * view.scale)[np.array(ts)])
        if not tri:
            continue
        g = shapely.polygons(np.vstack(tri)); g = g[shapely.area(g) > 1e-4]
        if len(g):
            out[k] = shapely.union_all(shapely.make_valid(g), grid_size=.01)
    return out


def others(masks):
    """{item: [what each other part covers and it does not]}."""
    return {k: [q for j, m in masks.items() if j != k and not (q := m.difference(own)).is_empty] for k, own in masks.items()}


def over(paths, areas):
    """how many of the parts `areas` each leader runs over, and for how many mm in all."""
    import shapely
    n = np.zeros(len(paths), int); mm = np.zeros(len(paths))
    if len(paths):
        L = shapely.linestrings(np.asarray(paths, float))
        for a in areas or ():
            l = shapely.length(shapely.intersection(L, a)); n += l > OVER; mm += l * (l > OVER)
    return n, mm


def settle(out, view, area, tips, r, margin, gap, room, lead, free=None, stay=False):
    """out: [(item, centre, tip)] as placed. stay: the balloons keep their places, only the tips may change (a picked layout, rule 27c). Returns (the balloons, {item: how many other parts its leader still runs over})."""
    out = list(out); box = view.bbox(); q = None; left = {}
    for i, (n, c, a) in enumerate(out):
        had = int(over([lead(c, a, r)], area.get(n))[0][0])
        if not had:
            continue
        if stay: q = np.asarray(c, float)[None]
        elif q is None:
            q = np.vstack([BR._square(box, margin + m, r, room) for m in (0, 8, 16, 26, 38)])
            if free is not None:
                q = q[[bool(free(p)) for p in q]] if len(q) else q
        rest = [o for j, o in enumerate(out) if j != i]; best = None
        t = np.asarray(tips.get(n, [a]), float); t = t[::max(1, len(t) // TIPS)]
        if rest:
            C = np.array([o[1] for o in rest], float); A = np.array([o[2] for o in rest], float); P2 = [lead(o[1], o[2], r) for o in rest]
            ok = q[np.hypot(q[:, None, 0] - C[None, :, 0], q[:, None, 1] - C[None, :, 1]).min(1) >= 2 * r + gap]
            t = t[np.hypot(t[:, None, 0] - A[None, :, 0], t[:, None, 1] - A[None, :, 1]).min(1) >= 4.0]
        else:
            ok, P2 = q, []
        for tip in t:
            near = ok[np.linalg.norm(ok - tip, axis=1) > r + dwg.LEAD_LEG_MIN]
            near = near[np.argsort(np.linalg.norm(near - tip, axis=1))[:80]]
            if not len(near):
                continue
            P = np.array([lead(s, tip, r) for s in near])
            good = np.array([dwg.lead_problem(p) is None for p in P]) & (room.hits(P) == 0)
            for o, p in zip(rest, P2):
                good &= ~(BR._crossed(P, p) | BR._touch(P, p)) & (BR._over(np.asarray(o[1], float), P) >= r + .5) & (BR._over(near, p) >= r + .5)
            if not good.any():
                continue
            near, P = near[good], P[good]; num, mm = over(P, area.get(n))
            cost = WORTH * num + mm + np.linalg.norm(np.diff(P, axis=1), axis=2).sum(1) + np.array([dwg.lead_cost(p) for p in P]); k = int(np.argmin(cost))
            if best is None or cost[k] < best[0]:
                best = (cost[k], near[k], tip, int(num[k]))
        if best and best[3] < had:
            out[i] = (n, best[1], best[2]); had = best[3]
        if had:
            left[n] = had
    return out, left
