"""Exploded views on assembly drawings (DRAWING-RULES 25a, 25b, 25c) and the BOM rows they follow (102b).

25a. A view moves the rows of its own BOM, never pieces of one. `move=[(item, vec)]` moves a whole row. `custom=[(item, shape,
     vec)]` moves chosen solids of a row: right for one of four screws (a whole copy of its row), wrong for one bracket out of
     a sub-assembly. A row's copies come from its `qty`.
25b. A part moves in straight steps along its axes. vec is (dx, dy, dz), or a list of them for a path with corners:
     `[(0, 0, 40), (60, 0, 0)]` lifts a part and then takes it aside. A screw backs out along its own axis, head first.
25c. Every assembly drawing has an exploded view (sheet 1 `exploded`, or an install step that moves a part).
102b. A sub-assembly is one BOM row; the assembly STEP's own tree shows which parts belong to one.

`<pdf>.checks.json` `explode_problems` and `bom_row_problems`; each entry refuses the drawing after its sheets are written.
An item number with no BOM row stops the build at once: there is nothing to draw.
"""
import math
import os
import re

import numpy as np

import fasteners

WHY = {
    'split': 'the view takes it apart, but the BOM lists it as one row. Move the whole row, and explode what is inside a sub-assembly on '
             'its own drawing, by its own BOM (DRAWING-RULES 25a)',
    'not_in_row': 'the view moves a shape that is not in that BOM row (DRAWING-RULES 25a)',
    'turned': "the moved shape is turned from the way it sits in the model. Parts only slide, they never turn (DRAWING-RULES 25b)",
    'diagonal': "it moves on a diagonal, along none of its own axes. Move it the way it installs, or give the path in straight steps: "
                "[(0, 0, 40), (60, 0, 0)] (DRAWING-RULES 25b)",
    'not_along_axis': 'a fastener backs out along its own axis first (DRAWING-RULES 25b)',
    'wrong_way': 'the screw moves point first, through what it clamps. It backs out on its head side (DRAWING-RULES 25b)',
    'no_exploded_view': "the drawing has no exploded view. Give it spec 'exploded', or install steps that move the parts (DRAWING-RULES 25c)",
}


FIX = {     # for the drawing gate (DRAWING-RULES 111): what clears each problem
    'split': "move the whole BOM row; its parts are exploded on the sub-assembly's own drawing",
    'not_in_row': 'move a shape under the BOM row it belongs to',
    'turned': 'slide the part, never turn it',
    'diagonal': 'move it along its own axis, or give the path in straight steps',
    'not_along_axis': 'back the fastener out along its own axis first',
    'wrong_way': 'back the screw out on its head side',
    'no_exploded_view': "give spec 'exploded', or install steps that move the parts",
}


def _gated(p):
    return dict(p, rule=re.search(r'DRAWING-RULES (\w+)', WHY[p['problem']]).group(1), fix=FIX[p['problem']])


class ExplodedRowError(ValueError):
    """an exploded view breaks DRAWING-RULES 25a to 25c."""


class BomRowError(ValueError):
    """the BOM lists the parts of a sub-assembly as loose rows (DRAWING-RULES 102b)."""


def legs(vec):
    """[step vectors] of a move: vec is one (dx, dy, dz) or a list of them."""
    a = np.asarray(vec, float)
    return [v for v in a.reshape(-1, 3) if np.linalg.norm(v) > 1e-6]


def total(vec):
    """where a move ends, from where it began."""
    return np.asarray(vec, float).reshape(-1, 3).sum(0)


def _solids(shape):
    return list(shape.solids()) or [shape]


def _sig(s):
    """(volume, or area for a body with no volume; centre) of a solid: enough to know it again after a reload."""
    v = abs(s.volume) or s.area
    return v, np.array(tuple(s.center()), float)


def _known(sig, sigs):
    return [k for k, (w, d) in enumerate(sigs) if _same(sig[0], w) and np.linalg.norm(sig[1] - d) < 0.01]


def _size(s):
    return np.array(tuple(s.bounding_box().size), float)


def _same(a, b):
    return math.isclose(a, b, rel_tol=1e-4, abs_tol=1e-3)


def _kinds(vols):
    """[(volume, how many)] of the solids that have the same volume."""
    out = []
    for v in sorted(vols):
        if out and _same(out[-1][0], v):
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return out


def _copies(qty, vols):
    """how many copies of the row its solids make. The qty says so when the solids divide by it; a qty that can't be read,
    or that counts copies not modeled, leaves equal solids as a copy each and anything else as one piece."""
    kinds = _kinds(vols)
    try:
        q = int(qty)
    except (TypeError, ValueError):
        q = 0
    if q > 0 and all(n % q == 0 for _, n in kinds):
        return q
    return len(vols) if len(kinds) == 1 else 1


def _whole(moved, row, n):
    """do the moved solids (volumes) make whole copies of a row that holds n copies?"""
    m, rest = divmod(len(moved) * n, len(row))
    if rest or not m:
        return False
    got = _kinds(moved)
    return all(any(_same(v, w) and k * n == m * c for w, k in got) for v, c in _kinds(row))


def line_shapes(it):
    """[[shapes]] of one BOM row, one list per copy: each copy gets one dotted line to its place, not one per solid."""
    shs = list(it.get('shapes') or [])
    if len(shs) < 2:
        return [[s] for s in shs]
    vols = [_sig(s)[0] for s in shs]
    n = _copies(it.get('qty'), vols)
    k = len(shs) // n
    out = [shs[i * k:(i + 1) * k] for i in range(n)]
    same = all(_whole(vols[i * k:(i + 1) * k], vols, n) for i in range(n))
    return out if same else [shs]      # copies not listed one after the other: one line for the row


def views(spec):
    """[(view name, exploded view dict)] of a drawing spec."""
    out = [('EXPLODED VIEW', spec['exploded'])] if spec.get('exploded') else []
    return out + [(f"STEP {st.get('no')}", st) for g in spec.get('stage_sheets') or [] for st in g]


def _face_axes(solids):
    """[(direction, area, point, is a round face)] of the flat and round faces: the ways a part can be fitted along."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Torus
    get = {GeomAbs_Plane: 'Plane', GeomAbs_Cylinder: 'Cylinder', GeomAbs_Cone: 'Cone', GeomAbs_Torus: 'Torus'}
    out = []
    for s in solids:
        for f in s.faces():
            a = BRepAdaptor_Surface(f.wrapped)
            k = get.get(a.GetType())
            if k:
                x = getattr(a, k)().Axis()
                d, p = x.Direction(), x.Location()
                out.append((np.array([d.X(), d.Y(), d.Z()]), f.area, np.array([p.X(), p.Y(), p.Z()]), k == 'Cylinder'))
    return out


def _along(a, b):
    return abs(a @ b) > np.linalg.norm(a) * np.linalg.norm(b) * math.cos(math.radians(0.5))


def _screw_axis(solids):
    """(axis, a point on it) of a fastener: the axis with the most round face on it, or None."""
    best = []
    for d, area, p, round_ in _face_axes(solids):
        if round_:
            hit = next((b for b in best if _along(b[0], d)), None)
            if hit:
                hit[1] += area
            else:
                best.append([d, area, p])
    return max(best, key=lambda b: b[1])[::2] if best else None


def _head_side(solids, axis, p0):
    """the direction from a screw's point to its head, or None when neither end is wider (a set screw, a stud)."""
    P = np.array([tuple(e.position_at(t)) for s in solids for e in s.edges() for t in (0, .25, .5, .75)], float) - p0
    if not len(P):
        return None
    z = P @ axis
    r = np.linalg.norm(P - np.outer(z, axis), axis=1)
    lo, hi = z.min(), z.max()
    wide = z[r > 0.9 * r.max()]
    if hi - lo < 1e-6:
        return None
    if wide.min() > lo + 0.4 * (hi - lo):
        return axis
    return -axis if wide.max() < hi - 0.4 * (hi - lo) else None


def _is_screw(it):
    if not fasteners.is_fastener(it):
        return False
    words = str(it.get('desc') or '').split(',')[0]
    return bool(re.search(r'\b(?:screws?|bolts?)\b', words, re.I) or re.match(r'S[A-Z]{2}-\S+ x ', str(it.get('pn') or '')))


def _path_problem(it, solids, path, with_others):
    """how a move breaks 25b, or None. with_others: a row that is no fastener makes the same move, so a screw in it rides along."""
    if not path:
        return None
    if fasteners.is_fastener(it) and not with_others:
        ax = _screw_axis(solids)
        if ax is not None:
            if not _along(ax[0], path[0]):
                return 'not_along_axis'
            head = _head_side(solids, *ax) if _is_screw(it) else None
            if head is not None and head @ path[0] < 0:
                return 'wrong_way'
    if all(sum(abs(v) > 1e-6) == 1 for v in path):
        return None
    dirs = [np.eye(3)[k] for k in range(3)] + [d for d, *_ in _face_axes(solids)]
    return None if all(any(_along(d, v) for d in dirs) for v in path) else 'diagonal'


def check(items, vs):
    """explode_problems of the views; raises when a view moves an item number that has no BOM row."""
    rows = {it['item']: it for it in items}
    out = []
    for name, st in vs:
        moves = list(st.get('move', []))
        lost = [i for i in [m[0] for m in moves] + [c[0] for c in st.get('custom', [])] if i not in rows]
        if lost:
            raise ExplodedRowError(f"{name} moves item(s) {list(dict.fromkeys(lost))}, which this drawing's BOM does not list. An "
                                   "exploded view moves BOM rows only (DRAWING-RULES 25a)")
        by_item = {}
        for i, s, vec in st.get('custom', []):
            by_item.setdefault(i, {}).setdefault(_key(vec), []).extend(_solids(s))
        paths = {}      # path -> the rows that take it
        for i, k in [(i, _key(v)) for i, v in moves] + [(i, k) for i, g in by_item.items() for k in g]:
            paths.setdefault(k, []).append(rows[i])
        company = lambda k: any(not fasteners.is_fastener(it) for it in paths[k])
        for i, vec in moves:
            sols = [s for sh in (line_shapes(rows[i]) or [[]])[0] for s in _solids(sh)]
            kind = _path_problem(rows[i], sols, legs(vec), company(_key(vec))) if sols else None
            if kind:
                out.append(dict(view=name, item=i, problem=kind))
        for i, groups in by_item.items():
            own = [s for sh in rows[i].get('shapes') or [] for s in _solids(sh)]
            row = [_sig(s) for s in own]
            vols = [v for v, _ in row]
            n = _copies(rows[i].get('qty'), vols) if row else 0
            for key, sols in groups.items():
                got = [_sig(s) for s in sols]
                hits = [_known(g, row) for g in got]
                if not all(hits):
                    kind = 'not_in_row'
                elif not _whole([v for v, _ in got], vols, n):
                    kind = 'split'
                elif not all(any(s is own[k] or np.abs(_size(s) - _size(own[k])).max() < 0.05 for k in h) for s, h in zip(sols, hits)):
                    kind = 'turned'
                else:
                    kind = _path_problem(rows[i], sols, legs(key), company(key))
                if kind:
                    out.append(dict(view=name, item=i, problem=kind, **(dict(moved=len(got), row_solids=len(row), copies=n) if kind == 'split' else {})))
    return out


def _key(vec):
    return tuple(tuple(round(float(x), 3) for x in v) for v in legs(vec))


def need_view(items, vs):
    """[a no_exploded_view problem] when an assembly of two or more modeled rows has no view that moves one (DRAWING-RULES 25c)."""
    n = sum(1 for it in items if it.get('shapes') and not it.get('hide_in_asm'))
    moved = any(st.get('move') or st.get('custom') for _, st in vs)
    return [] if n < 2 or moved else [dict(view=None, item=None, problem='no_exploded_view')]


# ---- the BOM rows (DRAWING-RULES 102b)
_NAUO = re.compile(rb"NEXT_ASSEMBLY_USAGE_OCCURRENCE\s*\((?:\s*(?:'(?:[^']|'')*'|\$)\s*,){3}\s*(#\d+)")


def _sub_assemblies(path):
    """[(name, [solid signatures])] of the sub-assemblies directly under the assembly in a STEP file."""
    from build123d import import_step
    with open(path, 'rb') as f:
        if len(set(_NAUO.findall(f.read()))) < 2:
            return []           # one level: no sub-assembly in it, and no need to load it
    root = import_step(path)
    while len(root.children) == 1:      # a file that wraps the assembly in one more level
        root = root.children[0]
    out = []
    for c in root.children:
        if len(c.children) > 1:
            out.append((c.label or '(no name)', [_sig(s) for s in c.solids()]))
    return out


def bom_rows(items, path=None):
    """dict(bom_row_problems, bom_tree): sub-assemblies whose parts are loose rows. The assembly STEP's tree shows them; an item
    number such as 2.1 shows an indented list. bom_tree says whether the tree could be read, so an empty list is never
    mistaken for a checked one."""
    out = []
    for it in items:
        m = re.match(r'\s*(\d+)\.\d', str(it.get('item')))
        if m:
            out.append(dict(problem='indented_row', item=it['item'], sub_assembly=f'item {m.group(1)}'))
    if not path or not os.path.isfile(str(path)):
        return dict(bom_row_problems=out, bom_tree='not checked: no assembly STEP given')
    try:
        subs = _sub_assemblies(str(path))
    except Exception as e:
        return dict(bom_row_problems=out, bom_tree=f'not checked: the assembly STEP could not be read: {e!r}')
    if not subs:
        return dict(bom_row_problems=out, bom_tree='the assembly STEP has no sub-assemblies')
    sigs = [(it['item'], _sig(s)) for it in items for sh in it.get('shapes') or [] for s in _solids(sh)]
    seen = 0
    for name, sols in subs:
        hit = list(dict.fromkeys(sigs[k][0] for g in sols for k in _known(g, [q for _, q in sigs])))
        seen += bool(hit)
        if len(hit) > 1:
            out.append(dict(problem='sub_assembly_as_loose_rows', sub_assembly=name, items=hit))
    return dict(bom_row_problems=out, bom_tree='checked' if seen == len(subs) else
                f'{len(subs) - seen} of {len(subs)} sub-assemblies in the STEP not found among the BOM rows')


def report(pn, probs, bom=None):
    """the check-report fields, with a WARNING line for each problem."""
    for p in probs:
        print(f"WARNING: {pn}: " + (f"{p['view']}: item {p['item']}: " if p['view'] else '') + WHY[p['problem']])
    for p in (bom or {}).get('bom_row_problems', []):
        print(f"WARNING: {pn}: {_bom_words(p)} (DRAWING-RULES 102b)")
    if bom and bom['bom_tree'].startswith('not checked'):
        print(f"NOTE: {pn}: sub-assemblies listed as loose BOM rows: {bom['bom_tree']} (DRAWING-RULES 102b)")
    return dict(explode_problems=[_gated(p) for p in probs], **(bom or {}))


def _bom_words(p):
    if p['problem'] == 'indented_row':
        return f"BOM item {p['item']} is a part inside {p['sub_assembly']}: list it on the sub-assembly's own drawing only"
    return f"the model has {p['sub_assembly']!r} as one sub-assembly, but the BOM lists its parts as items {p['items']}: give it one row"


def raise_if_problems(pn, ck):
    bad = ck.get('bom_row_problems') or []
    if bad:
        raise BomRowError(f"{pn}: {len(bad)} sub-assembly problem(s) in the BOM. First: {_bom_words(bad[0])}; its parts are listed on its "
                          "own drawing (DRAWING-RULES 102b)")
    bad = ck.get('explode_problems') or []
    if bad:
        p = bad[0]
        raise ExplodedRowError(f"{pn}: {len(bad)} exploded view problem(s). First: " + (f"{p['view']}, item {p['item']}: " if p['view'] else '')
                               + WHY[p['problem']])
