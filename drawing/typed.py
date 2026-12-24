"""The decimals the engineer typed (DRAWING-RULES 50a).

A STEP file holds exact sizes but not how they were typed: 2.15 and 2.150 are one number in it. Only ending zeros are lost
that way, and a list of typed sizes brings them back:

    typed_sizes: [{'size_mm': 2.15, 'decimals': 3, 'unit': 'mm', 'kind': 'diameter'}, ...]

From spec `typed_sizes` (a build script's own numbers), else from `<step name>.bom.json` beside the STEP, when that file has
`typed_sizes` and its `step_sha256` is the STEP's own: an older file is not used. `kind` (may be left out): diameter, radius,
distance or depth. Formulas and fractions are left out of the list: they have no typed decimals.
"""
import hashlib
import json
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


def places(rows, x_mm, kind=None):
    """{'decimals', 'unit', 'clash'} for a size of x_mm, or None when it was not typed. Typed twice with different decimals:
    the fewer count (the looser row), and `clash` is True."""
    hit = [r for r in rows if abs(float(r['size_mm']) - float(x_mm)) < SAME and (kind is None or r.get('kind') in (None, kind))]
    if not hit:
        return None
    row = lambda r: int(r['decimals']) + (r['unit'] == 'mm')       # X.X mm and .XX in are one row
    low = min(hit, key=row)
    return dict(decimals=int(low['decimals']), unit=low['unit'], clash=len({row(r) for r in hit}) > 1)
