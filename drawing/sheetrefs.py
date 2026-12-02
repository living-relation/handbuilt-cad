"""Sheet references by name (DRAWING-RULES 13b): notes, step titles, balloon notes and BOM notes never type a sheet number.
They name an anchor in braces and the engine writes the number after the package is laid out, so adding or moving sheets
(e.g. BOM continuation sheets right after sheet 1) renumbers every reference.

    {sheet:A}       -> "SHEET 4"
    {sheets:A..B}   -> "SHEETS 4-5" ("SHEET 4" when A and B are on the same sheet)
    {sheetno:A}     -> "4"

Anchors A: main (sheet 1), bom / bom:<k> / bom:last (BOM continuation sheets), label:<k> / label:<id> (label-view sheets),
install / install:<k> / install:last (install-step sheets), step:<no> (the sheet holding that install step), last.
A typed number ("SHEET 3", "SHEETS 2-3", "SHT 4", "SH. 2") in a note, or an anchor that does not resolve, is a problem:
make_assembly fails (SheetRefError) and lists it under sheet_ref_problems in <pdf>.checks.json."""
import re

ANCHOR_RE = re.compile(r'\{(sheet|sheets|sheetno):([^{}]*)\}')
TYPED_RE = re.compile(r'\b(?:SHEETS?|SHTS?\.?|SH\.)\s*(?:NO\.?\s*|#\s*)?\d+', re.I)


class SheetRefError(ValueError):
    """a note names a sheet by a typed number, or an anchor does not resolve (DRAWING-RULES 13b)."""


def sheet_order(n_bom, label_views=(), stage_chunks=()):
    """[(sheet no, kind, info)] in package order: sheet 1, BOM continuation sheets, label sheets, install-step sheets.
    stage_chunks: the step numbers on each install sheet, in order."""
    out = [(1, 'main', {})]
    for k in range(n_bom):
        out.append((len(out) + 1, 'bom', dict(k=k + 1)))
    for k, lv in enumerate(label_views):
        out.append((len(out) + 1, 'label', dict(k=k + 1, id=lv.get('id'))))
    for k, steps in enumerate(stage_chunks):
        out.append((len(out) + 1, 'install', dict(k=k + 1, steps=[s for s in steps])))
    return out


def anchor_map(order):
    """{anchor: sheet no} for every anchor the order defines."""
    m = {'main': 1, 'last': order[-1][0]}
    by = {}
    for no, kind, inf in order:
        by.setdefault(kind, []).append(no)
        if kind in ('bom', 'label', 'install'):
            m[f"{kind}:{inf['k']}"] = no
        if kind == 'label' and inf.get('id'):
            m[f"label:{inf['id']}"] = no
        for s in inf.get('steps', []):
            m[f"step:{s}"] = no
    for kind in ('bom', 'label', 'install'):
        if by.get(kind):
            m[kind] = by[kind][0]; m[f"{kind}:last"] = by[kind][-1]
    return m


def _norm(t):
    return re.sub(r'\s+', '', str(t)).upper()


class Resolver:
    """resolves anchors against one package's anchor map and records what it did (for checks.json)."""

    def __init__(self, amap):
        self.amap = amap
        self.refs = []          # [{where, text, resolved}]
        self.problems = []      # [{where, text, problem}]
        self._made = []         # normalised resolved texts, for the drawn-text check

    def _no(self, a):
        a = a.strip()
        if a not in self.amap:
            raise KeyError(a)
        return self.amap[a]

    def __call__(self, text, where='engine'):
        if text is None:
            return None
        t = str(text)
        for m in TYPED_RE.finditer(ANCHOR_RE.sub('', t)):
            self.problems.append(dict(where=where, text=t, problem=f"typed sheet number '{m.group(0)}': use an anchor"))
        bad = []

        def sub(m):
            kind, arg = m.group(1), m.group(2)
            try:
                if kind == 'sheets':
                    a, _, b = arg.partition('..')
                    n0, n1 = self._no(a), self._no(b or a)
                    n0, n1 = min(n0, n1), max(n0, n1)
                    return f"SHEET {n0}" if n0 == n1 else f"SHEETS {n0}-{n1}"
                n = self._no(arg)
                return f"SHEET {n}" if kind == 'sheet' else str(n)
            except KeyError as e:
                bad.append(str(e).strip("'"))
                return m.group(0)
        out = ANCHOR_RE.sub(sub, t)
        for a in bad:
            self.problems.append(dict(where=where, text=t, problem=f"anchor '{a}' does not resolve",
                                      anchors=sorted(self.amap)))
        if ANCHOR_RE.search(t):
            self.refs.append(dict(where=where, text=t, resolved=out))
            self._made.append(_norm(out))
        return out

    def drawn_problems(self, sheets, frame_span=True):
        """typed sheet numbers in text drawn on the sheets that did not come out of this resolver (frame excluded)."""
        out = []
        for i, sh in enumerate(sheets):
            f0, f1 = getattr(sh, 'frame_span', (0, 0)) if frame_span else (0, 0)
            for j, it in enumerate(sh.items):
                if it[0] != 'tx' or f0 <= j < f1 or not TYPED_RE.search(str(it[3])):
                    continue
                t = re.sub(r'^\s*\d+\.\s+', '', str(it[3]))
                if not any(_norm(t) in m for m in self._made):
                    out.append(dict(where=f"sheet {i + 1}", text=str(it[3]), problem='typed sheet number not from an anchor'))
        return out
