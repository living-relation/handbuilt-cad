"""Engraved or raised text on a part (DRAWING-RULES 50d): what the engineer says about it, where its line runs, and its callout.

spec `engraved`: one row per line of text,

    {'text': 'SPARK', 'box': ((x, y, z), (x, y, z)), 'font': 'ARIAL BOLD', 'size': 16, 'color': 'WHITE, RAL 9003', 'color_by': 'paint'}

text, box    the letters, and two opposite corners round them in model mm (the same coordinates as `dims`)
font, size   from the CAD sketch or the engineer; a STEP file holds only the outlines of the letters. size: a number in mm, printed in
             the drawing's units, or words such as '24 PT', printed as typed
color        only when the letters are finished in another color than the part: its name and its number in a color system.
             color_by: 'paint', 'ink', 'powder' or 'laser'. False: the color the CAD file gives the letters is not a finish
line         optional, ((x, y, z), (x, y, z)): the sketch line the text stands on. Without it the line is read from the letters
up           optional, '+X', '-Y' ...: where the top of the letters points, when that is not up in the view that faces them
"""
import re
from collections import Counter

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
    return out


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
    """the callout: the letters and their depth, the font and its size, the color. What nobody gave is left out (`missing` lists it)."""
    out = [f'TEXT "{row["text"]}" {depth} ' + ('HIGH' if raised else 'DEEP')]
    said = [f"FONT: {str(row['font']).strip().upper()}"] if row.get('font') else []
    if row.get('size'): said.append(('' if said else 'FONT ') + f"SIZE {size_words(row['size'], units)}")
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
    if np.linalg.norm(up) < .99: raise ValueError(f"engraved text \"{row['text']}\": 'up' {row['up']} does not lie in the {view.name} view (DRAWING-RULES 50d)")
    return np.array([up[1], -up[0]]), up


def _letters(solid, row, view):
    """each letter of the text as [left, low, right, high] along its own reading direction, from the flat faces that make it."""
    across, up = _frame(row, view); got = []
    square = np.abs(across).max() > 1 - 1e-9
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


def missing(solid, row, view):
    """what the callout still needs from the engineer, and what does not fit the letters of the model."""
    out = [f"its {k} is not given: take it from the CAD sketch or the engineer, a STEP file does not hold it" for k in ('font', 'size') if not row.get(k)]
    L, across, up = _letters(solid, row, view); high = float(L[:, 3].max() - L[:, 1].min()); mm = size_mm(row.get('size'))
    if row.get('size') and mm is None: out.append(f"size '{row['size']}' does not say its unit: a number in mm, or words such as '24 PT'")
    if mm and not (set(row['text']) <= ABOVE | set('.,_ ')) and not .35 <= high / mm <= 1.3:
        out.append(f"a font size of {mm:.4g} mm does not fit letters {high:.4g} mm high: check the size and its unit, and give each line of text its own row")
    if row.get('up') is None and row.get('line') is None and len(''.join(row['text'].split())) > 2 and high > 1.5 * np.ptp(L[:, [0, 2]]):
        out.append("the letters seem to run up the view: say where their top points with 'up'")
    if row.get('line') is not None:
        gap = float(L[:, 1].min() - view.uv(row['line'][0]) @ up)
        if not -.6 * high <= gap <= .6 * high: out.append("its 'line' does not run along the foot of the letters")
    if row.get('color'):
        if not row.get('color_by'): out.append(f"how it gets its color is not given: 'color_by' {', '.join(COLOR_BY)}")
        if row.get('color_by') != 'laser' and not re.search(r'\d', str(row['color'])):
            out.append(f"color {row['color']} has no number: give the one of its color system or its maker (RAL, FED-STD-595, Pantone ...)")
    return out


def cad_colors(path, solid, boxes, index=0):
    """for each box, True when the CAD file gives the letters another color than the rest of the part, False when not, None when it
    does not say. solid: the part as filed, whose faces come in the order of the file's own."""
    from OCP.Quantity import Quantity_Color
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_DocumentTool
    from OCP.collections import Sequence_TDF_Label

    def inside(shape, kind):
        e = TopExp_Explorer(shape, kind)
        while e.More():
            yield e.Current(); e.Next()
    doc = TDocStd_Document(TCollection_ExtendedString('lettering')); rd = STEPCAFControl_Reader(); rd.SetColorMode(True)
    if int(rd.ReadFile(str(path))) != 1 or not rd.Transfer(doc): return [None] * len(boxes)
    tool, col = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()), XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    free = Sequence_TDF_Label(); tool.GetFreeShapes(free)
    solids = [s for i in range(1, free.Length() + 1) for s in inside(tool.GetShape_s(free.Value(i)), TopAbs_SOLID)]
    if index >= len(solids): return [None] * len(boxes)

    def color(s):
        for t in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
            c = Quantity_Color()
            if col.GetColor(s, t, c): return tuple(round(x, 3) for x in (c.Red(), c.Green(), c.Blue()))
    own = color(solids[index]); got = [color(f) or own for f in inside(solids[index], TopAbs_FACE)]; faces = solid.faces()
    if len(got) != len(faces): return [None] * len(boxes)
    where = [feat.in_box(f, b) for f in faces for b in boxes]; n = len(boxes)
    plain = Counter(); out = []
    for i, f in enumerate(faces):
        if not any(where[i * n:i * n + n]): plain[got[i]] += f.area
    for j in range(n):
        mine = Counter(got[i] for i in range(len(faces)) if where[i * n + j])
        out.append(None if not mine or not plain or None in mine else bool(mine.most_common(1)[0][0] != plain.most_common(1)[0][0]))
    return out
