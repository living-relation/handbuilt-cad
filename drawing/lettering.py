"""Engraved or raised text on a part (DRAWING-RULES 50d): what the engineer says about it, where its line runs, and its callout.

spec `engraved`: one row per line of text,

    {'text': 'SPARK', 'box': ((x, y, z), (x, y, z)), 'font': 'ARIAL BOLD', 'size': 16, 'color': 'WHITE, RAL 9003', 'color_by': 'paint'}

text, box    the letters, and two opposite corners round them in model mm (the same coordinates as `dims`)
font, size   from the CAD sketch or the engineer; a STEP file holds only the outlines of the letters. size: a number in mm, printed in
             the drawing's units, or words such as '24 PT', printed as typed. One nobody gave yet is left out of the callout and listed
             in the report; the drawing is made without it
color        optional, when the engineer wants one on the callout, in their own words. color_by: 'paint', 'ink', 'powder' or 'laser'
line         optional, ((x, y, z), (x, y, z)): the sketch line the text stands on. Without it the line is read from the letters
up           optional, '+X', '-Y' ...: where the top of the letters points, when that is not up in the view that faces them (in an
             angled face: not uphill); there the axis that runs nearest that way

One note on the drawing gives the depth and font of all its text, and each text it covers is called out by its letters alone. Spec
`engraved_note`: {'font': ..., 'size': ...} when the rows don't give them; False turns the note off, and every text says its own. The
depth is always the model's.
"""
import re

import numpy as np

import feat

KEYS = {'text', 'box', 'font', 'size', 'color', 'color_by', 'line', 'up'}
COLOR_BY = {'paint': ('PAINT FILL', 'PAINT'), 'ink': ('INK FILL', 'INK'), 'powder': ('POWDER COAT',) * 2, 'laser': ('LASER MARK',) * 2}      # engraved, raised
BELOW = set('gjpqyQJ,;_()[]{}@$|/\\')      # letters that may hang under the line the others stand on
ABOVE = set('-\'"*^~°+=·•')                # and marks that stand above it
MM_PER = {'PT': 25.4 / 72, 'MM': 1.0, 'IN': 25.4, '"': 25.4}


def rows(spec):
    """the spec's `engraved` rows, checked: text, box as (low corner, high corner), and the rest as given."""
    out = []
    for e in spec.get('engraved') or []:
        def bad(why): return ValueError(f"{spec.get('pn')}: engraved {e!r}: {why} (DRAWING-RULES 50d)")
        if not isinstance(e, dict) or not str(e.get('text') or '').strip() or np.shape(e.get('box')) != (2, 3):
            raise bad("give {'text': the letters, 'box': two opposite corners in mm}")
        if set(e) - KEYS: raise bad(f"unknown {sorted(set(e) - KEYS)}; it takes {sorted(KEYS)}")
        if e.get('line') is not None and (np.shape(e['line']) != (2, 3) or np.allclose(*e['line'])): raise bad("'line' is two points in mm")
        if e.get('up') is not None and not re.fullmatch(r'[+-][XYZ]', str(e['up'])): raise bad("'up' is one of +X -X +Y -Y +Z -Z")
        if e.get('color_by') is not None and e['color_by'] not in COLOR_BY: raise bad(f"'color_by' is one of {list(COLOR_BY)}")
        if e.get('size') is not None and not _said(e['size']): raise bad("'size' is a number in mm above 0, or words such as '24 PT'")
        b = np.array(e['box'], float)
        out.append(dict(e, text=str(e['text']).strip(), box=(b.min(0), b.max(0))))
    if note := spec.get('_engraved_note'):
        for i in note['rows']: out[i].update({k: note[k] for k in ('font', 'size') if note[k]}, in_note={'depth', *(k for k in ('font', 'size') if note[k])})
    return out


def one_note(spec, solid):
    """the sheet note that gives the depth and font of all the text, and their size when it is one size (the owner, 2027-01-02: "a note on
    the drawing may specify depth and font for all machined text on the model"; "It’s it’s own note for engraved text"), or None: no text, or
    the engineer turned it off or typed a note of their own. A text that differs keeps its full callout."""
    import dwg
    ask = spec.get('engraved_note', True); ask = True if ask is None else ask; spec.pop('_engraved_note', None)
    if ask is False or (ask is True and any(re.search(r'\b(ENGRAVED|RAISED|MACHINED) TEXT\b', str(n), re.I) for n in spec.get('notes') or [])): return None
    if ask is not True and (not isinstance(ask, dict) or set(ask) - {'font', 'size'} or not (ask.get('size') is None or _said(ask['size']))):
        raise ValueError(f"{spec.get('pn')}: engraved_note {ask!r}: False, or {{'font': ..., 'size': ...}}; the depth is the model's (DRAWING-RULES 50d)")
    ask = {} if ask is True else ask; rs = rows(spec); got = [feat.text_faces(solid, r['box']) for r in rs]; low = lambda v: str(v or '').strip().upper()
    kind = [None if g is None else (g['raised'], round(g['depth'], 3), low(r.get('font') or ask.get('font'))) for r, g in zip(rs, got)]
    fits = lambda r, k: k and (not ask.get('font') or k[2] == low(ask['font'])) and (not ask.get('size') or not r.get('size') or low(r['size']) == low(ask['size']))
    can = [k for r, k in zip(rs, kind) if fits(r, k)]
    if not can: return None
    most = max(can, key=lambda k: (bool(k[2]), can.count(k)))      # one with a font first: the note is there to give it
    on = [i for i, (r, k) in enumerate(zip(rs, kind)) if k == most and fits(r, k)]
    sizes = {low(rs[i].get('size')): rs[i].get('size') for i in on}; size = ask.get('size') or (next(iter(sizes.values())) if len(sizes) == 1 else None)
    spec['_engraved_note'] = dict(rows=on, font=ask.get('font') or rs[on[0]].get('font'), size=size)
    with dwg.placed(name='text'): deep = dwg.dlen(got[on[0]]['depth'], kind='depth')
    what = 'RAISED TEXT' if most[0] else 'ENGRAVED TEXT'; every = all(i in on for i, k in enumerate(kind) if k and k[0] == most[0])
    return (f'ALL {what}: ' if every else f'{what}, UNLESS OTHERWISE SPECIFIED: ') + ', '.join([*([f'FONT {most[2]}'] if most[2] else []), *([f'SIZE {size_words(size, dwg.UNITS)}'] if size else []), f"{deep} {'HIGH' if most[0] else 'DEEP'}"]) + '.'


def _said(size):
    if isinstance(size, str): return bool(re.search(r'[1-9]', size))
    return isinstance(size, (int, float)) and not isinstance(size, bool) and size > 0


def size_mm(size):
    """the font size in mm, or None when its words do not say the unit."""
    if not isinstance(size, str): return None if size is None else float(size)
    m = re.fullmatch(r'\s*(\d*\.?\d+)\s*(PT|MM|IN|")\.?\s*', size, re.I)
    return float(m[1]) * MM_PER[m[2].upper()] if m else None


def size_words(size, units):
    if isinstance(size, str): return size.strip().upper()
    if units != 'in': return f'{size:.4f}'.rstrip('0').rstrip('.')
    s = f'{size / 25.4:.4f}'.rstrip('0').rstrip('.')
    return s[1:] if s.startswith('0.') else s


def words(row, depth, raised, units):
    """the callout: the letters and their depth, the font and its size, the color. What nobody gave is left out (`unsaid` lists it), and
    what the drawing's one note says of all its text."""
    told = row.get('in_note', ()); out = [f'TEXT "{row["text"]}"' + ('' if 'depth' in told else f' {depth} ' + ('HIGH' if raised else 'DEEP'))]
    said = [f"FONT: {str(row['font']).strip().upper()}"] if row.get('font') and 'font' not in told else []
    if row.get('size') and 'size' not in told: said.append(('' if said else 'FONT ') + f"SIZE {size_words(row['size'], units)}")
    if said: out.append(', '.join(said))
    if row.get('color'):
        by = COLOR_BY.get(row.get('color_by'))
        out.append(f"{by[raised] if by else 'COLOR'}: {str(row['color']).strip().upper()}")
    return '\n'.join(out)


def _frame(row, view):
    """(across, up) of the letters as directions in the view's plane: along the engineer's own line, else as 'up' says, else as the view."""
    if row.get('line') is not None:
        a, b = (view.uv(p) for p in row['line']); d = (b - a) / np.linalg.norm(b - a); return d, np.array([-d[1], d[0]])
    if row.get('up') is None: return np.array([1., 0.]), np.array([0., 1.])
    a = np.zeros(3); a['XYZ'.index(row['up'][1])] = 1 if row['up'][0] == '+' else -1
    up = np.array([a @ view.r, a @ view.u])
    if (least := np.linalg.norm(up)) < (.3 if getattr(view, 'angled', False) else .99): raise ValueError(f"engraved text \"{row['text']}\": 'up' {row['up']} does not lie in the {view.name} view (DRAWING-RULES 50d)")
    up = up / least      # in an angled face: the way that axis runs on it
    return np.array([up[1], -up[0]]), up


def facing(got):
    """the view straight at the text of an angled face (feat.text_faces): up is uphill on the face, or +Y on one that lies nearly level."""
    import dwg
    from types import SimpleNamespace
    c, r, u = dwg.basis(got['n'], (0, 0, 1) if abs(got['n'][2]) < .95 else (0, np.copysign(1, got['n'][2]), 0))
    return SimpleNamespace(name='straight', angled=True, c=c, r=r, u=u, uv=lambda p: np.array([np.asarray(p, float) @ r, np.asarray(p, float) @ u]))


def _letters(solid, row, view):
    """each letter of the text as [left, low, right, high] along its own reading direction, from the flat faces that make it."""
    across, up = _frame(row, view); got = []
    square = np.abs(across).max() > 1 - 1e-9 and not getattr(view, 'angled', False)
    for f in feat.text_faces(solid, row['box'])['flats']:
        if square: bb = f.bounding_box(); pts = (bb.min, bb.max)
        else: pts = [e.position_at(t) for e in f.edges() for t in (0, .25, .5, .75, 1)]
        q = np.array([view.uv(np.array(tuple(p))) for p in pts]); a, b = np.sort(q @ across), np.sort(q @ up); got.append([a[0], b[0], a[-1], b[-1]])
    out = []
    for g in sorted(got):      # the dot of an i belongs to the stem under it
        t = out[-1] if out else None
        if t and min(t[2], g[2]) - g[0] > .5 * min(t[2] - t[0], g[2] - g[0]): t[:] = [min(t[0], g[0]), min(t[1], g[1]), max(t[2], g[2]), max(t[3], g[3])]
        else: out.append(list(g))
    return np.array(out), across, up


def line(solid, row, view):
    """the two ends, in the view's plane, of the line the text stands on: the engineer's own, else the foot of the letters from the
    first one's left side to the last one's right side."""
    if row.get('line') is not None: return np.array([view.uv(p) for p in row['line']])
    L, across, up = _letters(solid, row, view); ch = [c for c in row['text'] if not c.isspace()]
    stand = [i for i, c in enumerate(ch) if c not in BELOW | ABOVE] if len(ch) == len(L) else []
    lows = L[stand or slice(None), 1]; tol = .03 * np.ptp(L[:, [1, 3]])      # an O or S reaches a little under the line
    foot = max(lows, key=lambda y: (sum(abs(lows - y) < 1e-4), sum(abs(lows - y) < tol), y))
    return np.array([across * x + up * foot for x in (L[:, 0].min(), L[:, 2].max())])


def unsaid(row):
    """what the callout does not say yet. Never a reason to hold a drawing: the CAD sketch knows it, a STEP file holds only outlines."""
    return [f"its {k} is not given: read it from the CAD sketch, a STEP file does not hold it" for k in ('font', 'size') if not row.get(k)]


def missing(solid, row, view):
    """what the engineer's words say that does not fit the letters of the model."""
    out = []
    L, across, up = _letters(solid, row, view); high = float(L[:, 3].max() - L[:, 1].min()); mm = size_mm(row.get('size'))
    if row.get('size') and mm is None: out.append(f"size '{row['size']}' does not say its unit: a number in mm, or words such as '24 PT'")
    if mm and not (set(row['text']) <= ABOVE | set('.,_ ')) and not .35 <= high / mm <= 1.3:
        out.append(f"a font size of {mm:.4g} mm does not fit letters {high:.4g} mm high: check the size and its unit, and give each line of text its own row")
    if row.get('up') is None and row.get('line') is None and len(''.join(row['text'].split())) > 2 and high > 1.5 * np.ptp(L[:, [0, 2]]):
        out.append("the letters seem to run up the view: say where their top points with 'up'")
    if row.get('line') is not None:
        gap = float(L[:, 1].min() - view.uv(row['line'][0]) @ up)
        if not -.6 * high <= gap <= .6 * high: out.append("its 'line' does not run along the foot of the letters")
    return out
