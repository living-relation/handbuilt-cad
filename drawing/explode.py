"""An exploded view moves BOM rows, never pieces of one (DRAWING-RULES 25a). Each row of the drawing's own BOM (a part, or a
sub-assembly listed as one row) moves as one piece; what is inside a sub-assembly is exploded on that sub-assembly's own
drawing, by its own BOM.

The views checked are the sheet-1 `exploded` view and every install step (`stage_sheets`). `move=[(item, vec)]` moves a whole
row. `custom=[(item, shape, vec)]` moves chosen solids of a row: right for one of four screws (a whole copy of its row), wrong
for one bracket out of a sub-assembly. A row's copies come from its `qty`.

`<pdf>.checks.json` `explode_problems`, each refuses the drawing after its sheets are written:
  split       part of a copy moves by itself: the view takes a BOM row apart
  not_in_row  the shape moved under this item number is not one of the row's solids
An item number with no BOM row stops the build at once: there is nothing to draw.
"""
import math

import numpy as np


class ExplodedRowError(ValueError):
    """an exploded view takes apart something the BOM lists as one row (DRAWING-RULES 25a)."""


def _solids(shape):
    return list(shape.solids()) or [shape]


def _sig(s):
    """(volume, or area for a body with no volume; centre) of a solid: enough to know it again after a reload."""
    v = abs(s.volume) or s.area
    return v, np.array(tuple(s.center()), float)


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


def check(items, vs):
    """explode_problems of the views; raises when a view moves an item number that has no BOM row."""
    rows = {it['item']: it for it in items}
    out = []
    for name, st in vs:
        lost = [i for i in [m[0] for m in st.get('move', [])] + [c[0] for c in st.get('custom', [])] if i not in rows]
        if lost:
            raise ExplodedRowError(f"{name} moves item(s) {list(dict.fromkeys(lost))}, which this drawing's BOM does not list. An "
                                   "exploded view moves BOM rows only (DRAWING-RULES 25a)")
        by_item = {}
        for i, s, vec in st.get('custom', []):
            by_item.setdefault(i, {}).setdefault(tuple(round(float(x), 3) for x in vec), []).extend(_solids(s))
        for i, groups in by_item.items():
            row = [_sig(s) for sh in rows[i].get('shapes') or [] for s in _solids(sh)]
            vols = [v for v, _ in row]
            n = _copies(rows[i].get('qty'), vols) if row else 0
            for vec, sols in groups.items():
                got = [_sig(s) for s in sols]
                if not all(any(_same(v, w) and np.linalg.norm(c - d) < 0.01 for w, d in row) for v, c in got):
                    kind = 'not_in_row'
                elif not _whole([v for v, _ in got], vols, n):
                    kind = 'split'
                else:
                    continue
                out.append(dict(view=name, item=i, problem=kind, moved=len(got), row_solids=len(row), copies=n))
    return out


def report(pn, probs):
    """the check-report field, with a WARNING line for each problem."""
    for p in probs:
        print(f"WARNING: {pn}: {p['view']}: item {p['item']}: {p['problem']}: {p['moved']} of the row's {p['row_solids']} solid(s) "
              "moved apart (DRAWING-RULES 25a)")
    return dict(explode_problems=probs)


def raise_if_problems(pn, ck):
    bad = ck.get('explode_problems') or []
    if bad:
        p = bad[0]
        why = ("takes it apart, but the BOM lists it as one row" if p['problem'] == 'split'
               else "moves a shape that is not in that BOM row")
        raise ExplodedRowError(f"{pn}: {len(bad)} exploded view problem(s). First: {p['view']}, item {p['item']}: the view {why}. Move the "
                               "whole row ('move'), and explode what is inside a sub-assembly on its own drawing, by its own BOM "
                               "(DRAWING-RULES 25a)")
