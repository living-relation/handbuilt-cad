"""Circuit boards on an assembly drawing (DRAWING-RULES 16f): a plain board with its few main parts, never every component.

The owner, 2026-12-27: "rather than trying to draw every single component on a PCB for an assembly drawing just show a simplified
rectangular board with a few of the main components that need to be shown".

`swapped(spec)` gives the spec back with each circuit board row's shapes swapped for simple ones, before anything is drawn. Only the
drawing changes: the model, the parts list and the board's own drawings are never touched.

The board: a plain rectangle of the board's own size and thickness, with its open mounting holes. A board that fills less than
FILL of its rectangle (round, L-shaped) keeps its own outline, because a rectangle would show board where there is none.
A main part is one that
  mates or mounts      it touches another part of the assembly (a plug, a lug, a bracket)
  connector            its name says so, or it stands at the board's edge
  sets the height      the tallest on its side of the board, and any as tall
  sets the overall size of the assembly
A part smaller than SMALL of the board's longest side is never picked for the first three reasons.

Row keys: `pcb` True / False (this row is a board / draw this one as modeled), `pcb_show` [name, or a point (x, y, z) on the part]: exactly
these main parts in place of the automatic ones; [] for the bare board.
"""
import math
import re

import numpy as np

WORDS = re.compile(r'(?<![A-Z0-9])(?:PCB|PCBA|PWB|PWA|(?:PRINTED )?(?:CIRCUIT|WIRING)[ -]BOARD)S?(?![A-Z0-9])', re.I)
CONNECTOR = re.compile(r'CONN|HEADER|SOCKET|RECEPTACLE|TERMINAL|USB|RJ-?\d\d|JST|MOLEX|PHOENIX|D-?SUB|(?<![A-Z0-9])[JPX]\d+(?![A-Z0-9])', re.I)
THICK = 5.0        # mm: no circuit board is thicker
LAYER = 0.15       # mm: copper, solder mask and print some programs write as bodies of their own: part of the board, not parts on it
SMALL = 0.05       # of the board's longest side
FILL = 0.90        # of its rectangle
EDGE = 2.0         # mm from the board's edge that still counts as at the edge
TOUCH = 0.05       # mm between two parts that touch
PAD = 4            # a body that touches more parts of one board than this is a pad or a cover over the board, not a mate of each
HOLE = 2.0         # mm: a smaller open hole is a via or a pin's hole, not one for a screw


def is_board(it):
    if it.get('pcb') is not None:
        return bool(it['pcb'])
    return any(WORDS.search(str(it.get(k) or '')) for k in ('pn', 'desc'))


def _box(shape, trsf=None):
    """(low corner, high corner), in the frame trsf moves to."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.TopLoc import TopLoc_Location
    w = shape.wrapped if trsf is None else shape.wrapped.Moved(TopLoc_Location(trsf))
    b = Bnd_Box(); BRepBndLib.AddOptimal_s(w, b, False, False)
    a, c = b.CornerMin(), b.CornerMax()
    return np.array([a.X(), a.Y(), a.Z()]), np.array([c.X(), c.Y(), c.Z()])


def _slab(s):
    """(face, area, thickness) when a solid is a flat plate a board could be, else None."""
    f = max(s.faces(), key=lambda f: f.area)
    if f.geom_type.name != 'PLANE' or not f.area:
        return None
    t = s.volume / f.area
    return (f, f.area, t) if 0 < t <= THICK and t * 8 < math.sqrt(f.area) else None


def _frame(f):
    """the board's own frame: Z square to it, X along its longest straight side, origin on one of its two faces."""
    from build123d import Plane
    lines = [e for e in f.outer_wire().edges() if e.geom_type.name == 'LINE']
    x = max(lines, key=lambda e: e.length) % 0.5 if lines else None
    return Plane(origin=f.center(), x_dir=x, z_dir=f.normal_at(f.center()))


class Part:
    """one component on a board: its solids, its size in the board's frame, its name when the model gives one."""
    def __init__(p, solids, lo, hi, name=''):
        p.solids, p.lo, p.hi, p.name, p.why = list(solids), lo, hi, name, ''

    size = property(lambda p: float(max(p.hi - p.lo)))


def _names(shape):
    """[(name, [its solids])] of the labelled pieces of a shape with a tree (import_step of a board), or [] when it has none."""
    whole = list(shape.solids()); size = np.ptp(_box(shape), axis=0).max() if whole else 0; out = []

    def walk(s):
        kids = list(getattr(s, 'children', ()) or ())
        if len(kids) > 1 and all(getattr(k, 'label', '') for k in kids):
            for k in kids:
                if len(getattr(k, 'children', ()) or ()) >= 5 and np.ptp(_box(k), axis=0).max() > size / 2:
                    walk(k)      # a folder of parts ("Components"), not a part
                else:
                    out.append((k.label, list(k.solids())))
        else:
            for k in kids:
                walk(k)
    walk(shape)
    # a moved copy keeps its tree where the original was: the pieces are known again by their order
    if sum(len(ss) for _, ss in out) != len(whole):
        return []
    named, k = [], 0
    for n, ss in out:
        if not all(x.wrapped.IsPartner(y.wrapped) or math.isclose(x.volume, y.volume, rel_tol=1e-6) for x, y in zip(ss, whole[k:])):
            return []
        named.append((n, whole[k:k + len(ss)])); k += len(ss)
    return [q for q in named if q[1]]


def _group(solids, back, named):
    """the solids standing on one board as parts: by the model's own names, else a small solid joins the bigger one it is mostly inside of."""
    parts, loose, used = [], [], set()
    for s in solids:
        hit = next((k for k, (_, ss) in enumerate(named) if any(x.wrapped.IsSame(s.wrapped) for x in ss)), None)
        if hit is None:
            loose.append(s)
        elif hit not in used:
            used.add(hit)
            mine = [x for x in solids if any(y.wrapped.IsSame(x.wrapped) for y in named[hit][1])]
            bb = [_box(x, back) for x in mine]
            parts.append(Part(mine, np.min([b[0] for b in bb], 0), np.max([b[1] for b in bb], 0), named[hit][0]))
    boxes = sorted(((s, *_box(s, back)) for s in loose), key=lambda b: -float(np.prod(np.maximum(b[2] - b[1], 1e-3))))
    heads = []
    for s, lo, hi in boxes:
        area = float(np.prod(np.maximum(hi - lo, 1e-3)[:2]))
        for h in heads:
            o = np.minimum(hi, h.hi + 0.05) - np.maximum(lo, h.lo - 0.05)
            if min(o) > 0 and o[0] * o[1] > 0.25 * area:
                h.solids.append(s); break
        else:
            heads.append(Part([s], lo, hi, str(getattr(s, 'label', '') or '')))
    for h in heads:      # sizes only now: a pin that sticks out must not make its part catch its neighbours
        bb = [_box(x, back) for x in h.solids] if len(h.solids) > 1 else [(h.lo, h.hi)]
        h.lo, h.hi = np.min([b[0] for b in bb], 0), np.max([b[1] for b in bb], 0)
    return parts + heads


class Board:
    """one copy of a circuit board row."""
    def __init__(b, solid, face, t):
        b.solid, b.face, b.t, b.parts, b.solids, b.layers = solid, face, t, [], [solid], []
        b.plane = _frame(face)
        b.back = b.plane.location.inverse().wrapped.Transformation()
        b.lo, b.hi = _box(solid, b.back)
        b.long = float(max(b.hi - b.lo))

    def bare(b):
        """the plain board, and how it was drawn."""
        from build123d import Align, Box, Cylinder, Face, Pos, Vector, extrude
        w, d = b.hi[:2] - b.lo[:2]
        full = Face(b.face.outer_wire()).area
        if full >= FILL * w * d:
            kind = 'rectangle'
            s = Pos(*((b.lo + b.hi) / 2)) * Box(*(b.hi - b.lo))
        else:
            kind = 'own outline'
            f = b.plane.to_local_coords(Face(b.face.outer_wire()))
            s = extrude(f, amount=b.t, dir=(0, 0, -1))
        holes = 0
        for q in b.face.inner_wires():
            es = q.edges()
            if not all(e.geom_type.name == 'CIRCLE' for e in es):
                continue
            c = b.plane.to_local_coords(Vector(es[0].arc_center)); r = es[0].radius
            if 2 * r < HOLE - 1e-6 or any(p.lo[0] < c.X < p.hi[0] and p.lo[1] < c.Y < p.hi[1] for p in b.parts):
                continue
            s = s - Pos(c.X, c.Y, (b.lo[2] + b.hi[2]) / 2) * Cylinder(r, 4 * b.t, align=(Align.CENTER,) * 3); holes += 1
        return (b.plane.location * s).solids()[0], kind, holes

    def mark(b, others):
        """say why each part is a main one ('' : it is not). others: [(solid, low corner, high corner)] of the rest of the assembly."""
        big = [p for p in b.parts if p.size >= SMALL * b.long]
        for p in big:
            if CONNECTOR.search(p.name):
                p.why = 'connector'
            elif any(p.lo[k] < b.lo[k] + EDGE or p.hi[k] > b.hi[k] - EDGE for k in (0, 1)):
                p.why = "at the board's edge"
        for up in (True, False):
            side = [p for p in big if ((p.lo + p.hi)[2] > (b.lo + b.hi)[2]) == up]
            if side:
                high = lambda p: p.hi[2] if up else -p.lo[2]
                top = max(map(high, side))
                for p in side:      # parts of the same height come together: one relay of three would look like a mistake
                    if high(p) > top - 0.1:
                        p.why = p.why or 'sets the height'
        if big and others:
            _mates(b, big, others)


def _mates(b, big, others):
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    boxes = [[_box(s) for s in p.solids] for p in big]
    for o, lo, hi in others:
        hit = []
        for p, bb in zip(big, boxes):
            for s, (a, c) in zip(p.solids, bb):
                if np.any(a > hi + TOUCH) or np.any(c < lo - TOUCH):
                    continue
                d = BRepExtrema_DistShapeShape(s.wrapped, o.wrapped)
                if d.IsDone() and d.Value() <= TOUCH:
                    hit.append(p); break
            if len(hit) > PAD:
                break
        if len(hit) <= PAD:
            for p in hit:
                p.why = 'touches another part'


def boards_of(shapes):
    """[Board] of one BOM row: each copy with the parts that stand on it. [] when the row has no flat board with parts on it."""
    sols = [s for sh in shapes for s in (sh.solids() or [])]
    if len(sols) < 2:
        return []
    named = [n for sh in shapes for n in _names(sh)]
    rough = [_box(s) for s in sols]
    diag = [float(np.linalg.norm(h - l)) for l, h in rough]
    slabs = [(i, _slab(sols[i])) for i in range(len(sols)) if diag[i] > 0.5 * max(diag)]
    slabs = [(i, q) for i, q in slabs if q]
    real = [(i, q) for i, q in slabs if q[2] > LAYER]
    if not real:
        return []
    most = max(q[1] for _, q in real)
    real = [(i, q) for i, q in real if q[1] > 0.8 * most]
    out = [Board(sols[i], q[0], q[2]) for i, q in real]
    core = {i for i, _ in real}
    rest = {id(b): [] for b in out}
    for i, s in enumerate(sols):
        if i in core:
            continue
        c = (rough[i][0] + rough[i][1]) / 2

        def far(b):
            v = b.plane.to_local_coords(_vec(c)); q = np.array([v.X, v.Y, v.Z])
            return float(np.linalg.norm(np.maximum(np.maximum(b.lo - q, q - b.hi), 0)))
        b = min(out, key=far); b.solids.append(s)
        q = _slab(s) if min(rough[i][1] - rough[i][0]) < 3 * LAYER else None
        (b.layers if q and q[2] <= LAYER else rest[id(b)]).append(s)
    for b in out:
        b.parts = _group(rest[id(b)], b.back, named)
    return [b for b in out if b.parts]


def _vec(p):
    from build123d import Vector
    return Vector(*map(float, p))


def _asked(b, show):
    """mark exactly the parts pcb_show names. Returns the entries no part of this board answers to."""
    miss = []
    for p in b.parts:
        p.why = ''
    for w in show:
        if isinstance(w, str):
            hit = [p for p in b.parts if p.name and (p.name.upper() == w.upper() or w.upper() in re.split(r'[^A-Z0-9.-]+', p.name.upper()))]
        else:
            v = b.plane.to_local_coords(_vec(w)); q = np.array([v.X, v.Y, v.Z])
            hit = [p for p in b.parts if np.all(q > p.lo - 0.5) and np.all(q < p.hi + 0.5)]
            hit = [min(hit, key=lambda p: float(np.prod(p.hi - p.lo)))] if hit else []
        for p in hit:
            p.why = 'asked for'
        if not hit:
            miss.append(w)
    return miss


def _alike(boards):
    """copies of one board show the same parts: one that is a main part on any copy is one on all."""
    sig = lambda b, p: (round(sum(s.volume for s in p.solids), 2), *np.round((p.lo + p.hi - b.lo - b.hi) / 2, 1))
    why = {}
    for b in boards:
        for p in b.parts:
            if p.why:
                why.setdefault(sig(b, p), p.why)
    for b in boards:
        for p in b.parts:
            p.why = p.why or why.get(sig(b, p), '')


def swapped(spec, items='items', views=('exploded', 'stage_sheets')):
    """(the spec with its circuit boards simplified, [report row per board row]). The same spec comes back when it has none."""
    from build123d import Compound
    rows = [it for it in spec.get(items) or [] if it.get('shapes')]
    found = {}; report = []
    for it in rows:
        if not is_board(it):
            continue
        bs = boards_of(it['shapes'])
        if bs:
            found[id(it)] = bs
        elif it.get('pcb') or sum(len(s.faces()) for s in it['shapes']) > 2000:
            report.append(dict(item=it['item'], drawn='as modeled', why='no flat board with separate parts on it was found in this row'))
    if not found:
        return spec, report
    drawn = [it for it in rows if not it.get('hide_in_asm')]
    solids = {id(it): [(s, *_box(s)) for sh in it['shapes'] for s in sh.solids()] for it in drawn}
    every = [q for v in solids.values() for q in v]
    lo, hi = np.min([q[1] for q in every], 0), np.max([q[2] for q in every], 0)
    new = {}
    for it in rows:
        bs = found.get(id(it))
        if not bs:
            continue
        show = it.get('pcb_show'); miss = []
        others = [q for j, v in solids.items() if j != id(it) for q in v]
        for b in bs:
            if show is None:
                b.mark(others)
            else:
                miss.append(_asked(b, show))
        lost = [w for w in show or [] if all(w in m for m in miss)]
        if lost:
            raise ValueError(f"item {it['item']}: pcb_show {lost}: no part of the board has that name or stands there (DRAWING-RULES 16f)")
        if show is None:
            _alike(bs)
    # the assembly keeps its overall size: a part that alone reaches its outer limits stays, whatever else it is
    for b in (b for it in drawn for b in found.get(id(it), ())):
        for p in b.parts:
            if p.why:
                continue
            bb = [_box(s) for s in p.solids]; a, c = np.min([q[0] for q in bb], 0), np.max([q[1] for q in bb], 0)
            if np.all(a > lo + 1e-3) and np.all(c < hi - 1e-3):
                continue
            gone = [s for bs in found.values() for x in bs for q in x.parts if not q.why for s in q.solids]
            left = [q for q in every if not any(q[0].wrapped.IsSame(s.wrapped) for s in gone)]
            if np.any(a < np.min([q[1] for q in left], 0) - 1e-3) or np.any(c > np.max([q[2] for q in left], 0) + 1e-3):
                p.why = 'sets the overall size'
    pairs = []      # (solids of the copy as modeled, its simple shape)
    for it in rows:
        bs = found.get(id(it))
        if not bs:
            continue
        shapes = []
        for b in bs:
            bare, kind, holes = b.bare()
            kept = [p for p in b.parts if p.why]
            shapes.append(Compound(children=[_loose(bare)] + [_loose(s) for p in kept for s in p.solids]))
            pairs.append((b.solids, shapes[-1]))
        new[id(it)] = dict(it, shapes=shapes)
        b = bs[0]; kept = [p for p in b.parts if p.why]
        report.append(dict(item=it['item'], drawn=kind, holes=holes, main_parts=[dict(name=p.name, size=[round(float(v), 1) for v in p.hi - p.lo], why=p.why) for p in kept],
                           left_out=len(b.parts) - len(kept)))
    out = dict(spec, **{items: [new.get(id(it), it) for it in spec[items]]})

    def step(st):
        if not st.get('custom'):
            return st
        rows_, seen = [], set()
        for i, s, *v in st['custom']:
            mine = [k for k, (ss, _) in enumerate(pairs) if any(x.wrapped.IsSame(y.wrapped) for x in s.solids() for y in ss)]
            if not mine:
                rows_.append((i, s, *v))
            for k in mine:
                if k not in seen:
                    seen.add(k); rows_.append((i, pairs[k][1], *v))
        return dict(st, custom=rows_)
    if out.get(views[0]):
        out[views[0]] = step(out[views[0]])
    if out.get(views[1]):
        out[views[1]] = [[step(st) for st in g] for g in out[views[1]]]
    return out, report


def _loose(s):
    """a copy of the handle with no parent: joining a new group must not take the piece out of the user's model."""
    from build123d import Solid
    return Solid(s.wrapped)


def say(pn, report):
    for r in report:
        if 'main_parts' in r:
            print(f"NOTE: {pn}: item {r['item']}: circuit board drawn as a plain board ({r['drawn']}) with {len(r['main_parts'])} main part(s), "
                  f"{r['left_out']} left out; pick others with the row's pcb_show, or pcb False for all of it (DRAWING-RULES 16f)")
        else:
            print(f"NOTE: {pn}: item {r['item']}: circuit board drawn as modeled: {r['why']} (DRAWING-RULES 16f)")
