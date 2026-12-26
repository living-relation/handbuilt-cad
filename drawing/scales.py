"""The scales of a drawing: the standard list, and a scale typed by a person (DRAWING-RULES 44a, 44b).

Nothing typed: the engine takes the largest standard scale that fits. The list follows ISO 5455:1979 (free to read as a sample,
https://cdn.standards.iteh.ai/samples/11500/dc0452907ab547f5aee36c22006aa275/ISO-5455-1979.pdf): 1:2, 1:5, 1:10 ... 1:10000, and on
in the same steps times ten, so it never ends. 1:1.5, 1:2.5, 1:3 and 1:4 are this engine's own steps in between.

Typed (the owner, 2026-12-26: "the ability to allow users to enter manual scales as needed"): a ratio in quotes, '1:12' or '1/12', at
any size. It is drawn and printed exactly as typed, never swapped for another. When it needs more room than there is, the drawing is
not ready and says the largest scale there is room for. Where to type it:

    scale                  the sheet: the front view and all views in line with it (an extra sheet and a label view have their own)
    iso_scale              the trimetric (on an assembly the lid-removed one too)
    exploded['scale']      the exploded view on sheet 1
    details[..]['scale']   a detail
    aux_scale              the auxiliary views: one scale, or {'A': '2:1'} for one of them
    step_scale             the install step sheets; one step: its own 'scale'
    sheet_metal['flat_scale']  the flat pattern sheet

A number (0.5) is the engine user's own pick, handled as before: a detail given one may still be made smaller (rule 68).
"""
import math
import re

STD_SCALES = [10, 8, 5, 4, 3, 2, 1.5, 1, 2/3, 0.5, 0.4, 1/3, 0.25, 0.2, 0.1, 0.05, 0.02, 0.01, 0.005,
              1/500, 1/1000, 1/2000, 1/5000, 1/10000]
RATIO = re.compile(r'^\d+(\.\d+)?:\d+(\.\d+)?$')
KEYS = ('scale', 'iso_scale', 'aux_scale', 'step_scale', 'flat_scale')


class Typed(float):
    """a scale a person typed: the number to draw at, and `text`, the ratio to print."""
    def __new__(cls, value, text=None):
        s = super().__new__(cls, value)
        s.text = text
        return s


def scale_str(s):
    if getattr(s, 'text', None):
        return s.text
    if s >= 1:
        return f"{s:g}:1"
    return f"1:{1/s:.2f}".rstrip('0').rstrip('.')


def same(a, b):
    """do two scales read the same? '2:4' and 1:2 do."""
    return scale_str(float(a)) == scale_str(float(b))


def pick_scale(room):
    """the largest standard scale that is not more than room."""
    for s in STD_SCALES:
        if s <= room + 1e-9:
            return s
    if room <= 0:      # no room at all: the caller's layout check says so
        return STD_SCALES[-1]
    ten = 10 ** math.ceil(-math.log10(room) - 1e-9)      # 1:20000, 1:50000, 1:100000 ... in the same steps
    return next(1 / d for d in (ten / 5, ten / 2, ten) if 1 / d <= room * (1 + 1e-9))


def read(v, where='scale'):
    """a spec's scale: None, a number as it is, or a typed ratio as Typed. Anything else stops the drawing."""
    if v is None or isinstance(v, Typed):
        return v
    t = str(v).replace(' ', '').replace('/', ':') if isinstance(v, str) else ''
    if RATIO.match(t):
        a, b = map(float, t.split(':'))
        if a > 0 and b > 0:
            return Typed(a / b, t)
    elif not isinstance(v, (str, bool)) and float(v) > 0:
        return v
    raise ValueError(f"{where} is {v!r}: type it as a ratio in quotes, such as '1:12' or '2:1' (DRAWING-RULES 44b)")


def load(spec):
    """read every scale of a spec, before the heavy work, so a typing mistake stops at once. Changes the spec; safe to do twice."""
    def one(d, where=''):
        for k in KEYS:
            v = d.get(k)
            if k == 'aux_scale' and isinstance(v, dict):
                d[k] = {a: read(q, f'{where}aux_scale {a}') for a, q in v.items()}
            elif v is not None:
                d[k] = read(v, where + k)
        for i, q in enumerate(d.get('details') or [], 1):
            q['scale'] = read(q.get('scale'), f"{where}detail {q.get('label', i)} scale")
    one(spec)
    if spec.get('exploded'):
        one(spec['exploded'], 'exploded ')
    if spec.get('sheet_metal'):
        one(spec['sheet_metal'], 'sheet_metal ')
    for i, q in enumerate(spec.get('extra_sheets') or [], 1):
        one(q, f'extra sheet {i} ')
    for i, q in enumerate(spec.get('label_views') or [], 1):
        one(q, f'label view {i} ')
    for st in (st for g in spec.get('stage_sheets') or [] for st in g):
        one(st, f"step {st.get('no')} ")
    return spec


def note(sh, name, scale, boxes, room=None, inside=None):
    """remember a typed scale and the views drawn at it, for report(). room: the largest scale there was room for, when known;
    inside: the part of the sheet they must stay in, when it is less than the sheet."""
    if isinstance(scale, Typed):
        sh.__dict__.setdefault('typed_scales', []).append(dict(view=name, scale=scale, boxes=[tuple(map(float, b)) for b in boxes], room=room, inside=inside))


def view_box(sh, name, box):
    """every view drawn on a sheet leaves its box here."""
    sh.__dict__.setdefault('view_boxes', []).append((name, tuple(map(float, box))))


def _room(s):
    """the room as a scale to type, rounded down so it fits: 1:19, 2.4:1."""
    return f"1:{math.ceil(1 / s - 1e-6)}" if s < 1 else f"{math.floor(s * 10 + 1e-6) / 10:g}:1"


def report(sheets, area, layout=(), tol=0.5):
    """what was typed, and what of it does not fit its sheet: a view at a typed scale that leaves the border, or lies over a box
    of the frame, a table or another view, or whose sizes do. area: the inside of the border; layout: dwg.layout_problems of the sheets."""
    typed, bad = [], []
    over = lambda a, b: min(a[2], b[2]) - max(a[0], b[0]) > tol and min(a[3], b[3]) - max(a[1], b[1]) > tol
    for no, sh in enumerate(sheets, 1):
        for r in getattr(sh, 'typed_scales', []):
            typed.append(dict(sheet=no, view=r['view'], scale=r['scale'].text))
            hits = []
            for b in r['boxes']:
                if b[0] < area[0] - tol or b[1] < area[1] - tol or b[2] > area[2] + tol or b[3] > area[3] + tol:
                    hits.append('the border')
                if (q := r['inside']) and (b[0] < q[0] - tol or b[1] < q[1] - tol or b[2] > q[2] + tol or b[3] > q[3] + tol) and not hits:
                    hits.append('the text beside it')
                hits += ['the ' + str(n).replace('_', ' ') for n, q in getattr(sh, 'keepout', []) if over(b, q)]
                hits += ['a table' for q in getattr(sh, 'table_items', []) if over(b, q[0])]
                hits += [n for n, q in getattr(sh, 'view_boxes', []) if q not in r['boxes'] and over(b, q)]
            room = r['room'] if r['room'] and r['room'] < r['scale'] - 1e-9 else None
            if room and not hits and any(p.get('sheet') == no for p in layout):
                hits = ['the ' + str(h).replace('_', ' ') + ' with its sizes' for p in layout if p.get('sheet') == no for h in p['hits']]
            if hits:
                bad.append(dict(problem=f"{r['view']} at the typed scale {r['scale'].text} does not fit: it runs into {', '.join(dict.fromkeys(hits))}",
                                sheet=no, room_for=_room(room) if room else None))
    return dict(typed_scales=typed, typed_scale_problems=bad)


def hint(rep):
    """the end of a stopped build's message when a typed scale is behind it."""
    return ''.join(f". {p['problem']}" + (f"; there is room for {p['room_for']}" if p['room_for'] else '') for p in rep['typed_scale_problems'])
