"""The decimals a size has in the model (DRAWING-RULES 50a).

A STEP file holds exact sizes but not how they were typed or shown: 2.15 and 2.150, 10 and 10.00 are one number in it. The program
that made the model says it, in one or both of these (spec keys; else keys of `<step name>.bom.json` beside the STEP, when its
`step_sha256` is the STEP's own: an older file is not used):

    typed_sizes: [{'size_mm': 2.15, 'decimals': 3, 'unit': 'mm', 'kind': 'diameter'}, {'size_mm': 10, 'shown': 2, 'unit': 'mm'}, ...]
    shown_decimals: {'unit': 'mm', 'decimals': 3, 'zeros': False, 'min': 1, 'angle': 1}

`typed_sizes` is one size at a time: `decimals` as typed (Fusion keeps a typed "2.150 mm", zeros too), `shown` as the program shows
that dimension; one of them is enough, and what is shown wins. `kind` (may be left out): diameter, radius, distance or depth.
Formulas and fractions are left out: they have no typed decimals.
`shown_decimals` is a display setting for the sizes with no row: how many decimals the program shows, `zeros` False when it hides
ending zeros (then never fewer than `min`), `angle` the decimals of an angle. In SOLIDWORKS it is saved in the part (its document
properties). In Fusion it is the person's own preference, not the file's (Unit and Value Display), so give it only when the engineer
says those are the model's decimals. Nothing given: no zero is added.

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


def _unused(spec, why):
    """say it, and keep it for the check report (drawing/gate.py)."""
    print(f"WARNING: {spec.get('pn')}: {why}")
    if why not in (kept := spec.setdefault('_typed_warn', [])):
        kept.append(why)


def _beside(spec, say=True, keys=('typed_sizes', 'shown_decimals')):
    """what `<step name>.bom.json` beside the STEP says, {} when it is missing, has none of `keys` or was written with another STEP."""
    if not isinstance(spec.get('file'), (str, Path)):
        return {}
    step = Path(spec['file']); side = step.with_suffix('.bom.json')
    try:
        doc = json.loads(side.read_text(encoding='utf-8')) if side.is_file() else {}
    except (OSError, ValueError) as e:
        doc = {}
        if say:
            _unused(spec, f"{side.name} can't be read, so its typed sizes are not used: {e}")
    if not isinstance(doc, dict) or not any(doc.get(k) for k in keys):
        return {}
    if str(doc.get('step_sha256') or '').lower() != hashlib.sha256(step.read_bytes()).hexdigest():
        if say:
            _unused(spec, f"{side.name} was not written with this {step.name}, so its typed sizes are not used")
        return {}
    return doc


def beside_material(spec):
    """`material` in the file beside the STEP: the model's own material, as the program that wrote the file read it from the model
    (DRAWING-RULES 42). '' when the file is missing, older than the STEP or names none."""
    return str(_beside(spec, say=False, keys=('material',)).get('material') or '').strip()


def load(spec):
    """the typed sizes of this drawing: the spec's own, else the file beside the STEP. [] when nothing says."""
    rows = spec.get('typed_sizes')
    if rows is None:
        rows = _beside(spec).get('typed_sizes')
    return [r for r in rows or [] if r.get('size_mm') is not None and r.get('unit') in ('mm', 'in') and (r.get('decimals') is not None or r.get('shown') is not None)]


def shown(spec):
    """the model's display setting: spec `shown_decimals`, else the file beside the STEP. {} when nothing says."""
    q = spec.get('shown_decimals')
    if q is None:
        q = _beside(spec, say=spec.get('typed_sizes') is not None).get('shown_decimals')
    if not q:
        return {}
    whole = lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 9
    if not isinstance(q, dict) or set(q) - {'unit', 'decimals', 'zeros', 'min', 'angle'} or q.get('unit') not in ('mm', 'in') or not whole(q.get('decimals')) or not all(
            whole(q[k]) for k in ('min', 'angle') if q.get(k) is not None):
        raise ValueError(f"{spec.get('pn')}: shown_decimals {q!r}: write it as {{'unit': 'mm', 'decimals': 3, 'zeros': False, 'min': 1, 'angle': 1}} "
                         "from the model's own setting; zeros, min and angle may be left out (DRAWING-RULES 50a)")
    return dict(q)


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
    """{'decimals' or 'shown', 'unit', 'clash'} for a size of x_mm, or None when no row has it. What the program shows wins. Two rows
    with different decimals: the fewer count (the looser row), and `clash` is True."""
    hit = [r for r in rows if abs(float(r['size_mm']) - float(x_mm)) < SAME and (kind is None or r.get('kind') in (None, kind))]
    if not hit:
        return None
    seen = [r for r in hit if r.get('shown') is not None]; key = 'shown' if seen else 'decimals'
    row = lambda r: int(r[key]) + (r['unit'] == 'mm')       # X.X mm and .XX in are one row
    low = min(seen or hit, key=row)
    return dict({k: int(low[k]) for k in ('decimals', 'shown') if low.get(k) is not None}, unit=low['unit'], clash=len({row(r) for r in seen or hit}) > 1)
