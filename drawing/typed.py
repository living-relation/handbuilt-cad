"""The decimals the engineer typed (DRAWING-RULES 50a).

A STEP file holds exact sizes but not how they were typed: 2.15 and 2.150 are one number in it. Only ending zeros are lost
that way, and a list of typed sizes brings them back:

    typed_sizes: [{'size_mm': 2.15, 'decimals': 3, 'unit': 'mm', 'kind': 'diameter'}, ...]

From spec `typed_sizes` (a build script's own numbers), else from `<step name>.bom.json` beside the STEP, when that file has
`typed_sizes` and its `step_sha256` is the STEP's own: an older file is not used. `kind` (may be left out): diameter, radius,
distance or depth. Formulas and fractions are left out of the list: they have no typed decimals.

Zeros the engineer adds on the drawing itself, for a tighter row of the tolerance block (DRAWING-RULES 50c), are spec `add_zeros`:

    add_zeros: ['⌀2.150', {'size': '20.040', 'view': 'top', 'axis': 'X'}]

A size is written as it should print: ⌀ diameter, R radius, ↧ depth, 90.0° angle, nothing in front of any other length. The words pick
one dimension among equal ones: `view`, `axis` (X across the view, Y up it), `name` (an ordinate's, a hole table tag, a bend) and `at`
(a point on a hole's axis).
"""
import hashlib
import json
import re
from pathlib import Path

SAME = 1e-4        # mm: the same size


def load(spec):
    """the typed sizes of this drawing: the spec's own, else the file beside the STEP. [] when nothing says."""
    rows = spec.get('typed_sizes')
    if rows is None and isinstance(spec.get('file'), (str, Path)):
        step = Path(spec['file']); side = step.with_suffix('.bom.json')
        try:
            doc = json.loads(side.read_text(encoding='utf-8')) if side.is_file() else {}
        except (OSError, ValueError) as e:
            print(f"WARNING: {spec.get('pn')}: {side.name} can't be read, so its typed sizes are not used: {e}"); doc = {}
        rows = doc.get('typed_sizes') if isinstance(doc, dict) else None
        if rows and str(doc.get('step_sha256') or '').lower() != hashlib.sha256(step.read_bytes()).hexdigest():
            print(f"WARNING: {spec.get('pn')}: {side.name} was not written with this {step.name}, so its typed sizes are not used"); rows = None
    return [r for r in rows or [] if r.get('size_mm') is not None and r.get('decimals') is not None and r.get('unit') in ('mm', 'in')]


def added(spec):
    """spec `add_zeros` as rows dwg.added_places reads: {'asked', 'text' (the number), 'sign', 'value', 'places', and where}."""
    rows = spec.get('add_zeros') or []; out = []
    for q in [rows] if isinstance(rows, (str, dict)) else rows:
        r = dict(q) if isinstance(q, dict) else dict(size=q); size = r.pop('size', None)
        m = re.fullmatch(r'\s*([⌀R↧]?)\s*(\d+\.?\d*|\.\d+)\s*(°?)\s*', size) if isinstance(size, str) else None
        if not m or (m[1] and m[3]) or set(r) - {'view', 'axis', 'name', 'at'}:
            raise ValueError(f"{spec.get('pn')}: add_zeros {q!r}: write the size in quotes as it should print ('2.150', '⌀2.150', 'R2.00', "
                             "'↧5.00', '90.0°'), and pick one of equal sizes with view, axis, name or at (DRAWING-RULES 50c)")
        if r.get('axis'):
            r['axis'] = str(r['axis']).upper()
        out.append(dict(r, asked=size, text=m[2], sign=m[1] or m[3], value=float(m[2]), places=len(m[2].partition('.')[2])))
    return out


def places(rows, x_mm, kind=None):
    """{'decimals', 'unit', 'clash'} for a size of x_mm, or None when it was not typed. Typed twice with different decimals:
    the fewer count (the looser row), and `clash` is True."""
    hit = [r for r in rows if abs(float(r['size_mm']) - float(x_mm)) < SAME and (kind is None or r.get('kind') in (None, kind))]
    if not hit:
        return None
    row = lambda r: int(r['decimals']) + (r['unit'] == 'mm')       # X.X mm and .XX in are one row
    low = min(hit, key=row)
    return dict(decimals=int(low['decimals']), unit=low['unit'], clash=len({row(r) for r in hit}) > 1)
