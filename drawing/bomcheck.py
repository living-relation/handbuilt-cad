"""Every row of a parts list names its part (DRAWING-RULES 102, CAD-RULES 30).

- Every part has a part number, at least the maker's, and is on the BOM ("Every part must have a part number and must be
  listed on bom. No exceptions", the owner 2026-12-22).
- Every part has a description of its own: a blank, a placeholder or the part number again is no description ("We shouldn't
  allow parts to have no description", the owner 2026-12-24).
- One part number is one row. The same number on two rows is a fault: either one part listed twice or two parts that share a
  number (the owner, 2026-12-24: "you have to look at just part numbers mainly").
- The list reads from the bottom up on every sheet: "Bom is always bottom to top" (the owner 2026-12-26, rule 102a).

`check` stops the drawing before the heavy work and names every bad row, as the fastener check does (rule 104).
"""
import re


class BomError(ValueError):
    """a parts list row with no part number or description, or a part number on two rows."""


PLACEHOLDERS = {'TBD', 'TBA', 'N/A', 'NA', 'NONE', 'NIL', 'NULL', 'UNKNOWN', 'XXX', 'PART NUMBER', 'DESCRIPTION', 'NO PART NUMBER',
                'NO DESCRIPTION'}


def words(v):
    """text for comparing: one space between words, upper case."""
    return ' '.join(str('' if v is None else v).split()).upper()


def blank(v):
    """True for nothing, only punctuation (-, ?, ...) or a placeholder such as TBD."""
    t = words(v)
    return not re.search(r'[^\W_]', t) or t in PLACEHOLDERS


def no_description(desc, pn):
    """True when a description says nothing: blank, a placeholder, or only the part number again."""
    import dwg
    return blank(desc) or (not blank(pn) and blank(dwg.description_of(desc, pn)))


def problems(items, numbers=True):
    """[dict(item, pn, problem)] for the rows of a BOM. numbers False: a weldment's cut list, which has no part number column."""
    out, seen = [], {}
    for it in items:
        pn = '' if it.get('pn') is None else str(it.get('pn')).strip()
        row = dict(item=it.get('item'), pn=pn)
        if numbers and blank(pn):
            out.append(dict(row, problem="no part number" + (": the maker's number goes in PART NUMBER too" if not blank(it.get('mfr')) else
                                                             " (a bought part carries at least the maker's)")))
        if no_description(it.get('desc'), pn):
            out.append(dict(row, problem='no description' + (' (it only repeats the part number)' if not blank(it.get('desc')) else '')))
        if numbers and not blank(pn):
            first = seen.setdefault(words(pn), it)
            if first is not it:
                same = words(first.get('desc')) == words(it.get('desc'))
                out.append(dict(row, problem=f"same part number as item {first.get('item')}: " +
                                             ('one part number is one row, add the quantities' if same else
                                              'two different parts never share a number, fix it in the model')))
    return out


def check(spec_pn, items, numbers=True):
    """raise BomError naming every bad row; returns [] when all are good."""
    bad = problems(items, numbers)
    if bad:
        raise BomError(f"{spec_pn}: {len(bad)} parts list problem(s) (DRAWING-RULES 102): " +
                       '; '.join(f"item {b['item']} '{b['pn']}': {b['problem']}" for b in bad))
    return bad


def _number(item):
    """an item number for comparing: 2 before 10, 2 before 2A."""
    return [(0, int(t), '') if t.isdigit() else (1, 0, t) for t in re.findall(r'\d+|[^\W\d_]+', words(item))]


def order_problems(sheets):
    """what is wrong with how a drawn parts list reads (DRAWING-RULES 102a), from where its rows and headings really are:
    in every column the numbers go up from the bottom and the headings are under the lowest row; columns go on from left
    to right and from sheet to sheet. An automatic list has a corner on the border or on the title block on every sheet (it
    stands against the side border, a little space above the title block); a list whose place a person typed (spec
    bom_place) may be anywhere. [dict(problem, sheet, item)], [] when it is right."""
    import dwg
    out, last = [], None
    for no, sh in enumerate(sheets, 1):
        cols = {}
        for item, r in sh.anch['bom'].items():
            cols.setdefault(round(r[0], 2), []).append((r[1], item, r))
        heads = [t for t in sh.items if t[0] == 'tx' and t[3] == 'ITEM']
        for x0 in sorted(cols):
            rows = sorted(cols[x0], key=lambda q: q[0])
            low, _, r = rows[0]
            under = [t for t in heads if x0 <= t[1] <= r[2] and t[2] < low]
            over = [t for t in heads if x0 <= t[1] <= r[2] and t[2] >= low]
            if over or not under:
                out.append(dict(problem='column headings are not under the lowest row', sheet=no, item=rows[0][1]))
            for _, item, _ in rows:
                if last is not None and _number(item) < _number(last):
                    out.append(dict(problem=f'does not read from the bottom up: comes after item {last}', sheet=no, item=item))
                last = item
        if cols and not getattr(sh, 'bom_typed', False) and not _snapped(sh, dwg):      # a typed place may be anywhere
            out.append(dict(problem='is not snapped to the border or the title block with a corner', sheet=no, item=min(sh.anch['bom'], key=_number)))
    return out


def cut_order_problems(sh, reads='up'):
    """what is wrong with how a drawn cut list reads (DRAWING-RULES 93), from where its rows and headings really are. reads
    'up' (the default): the item numbers go up from the bottom and the headings are under the lowest row. 'down' (one
    drawing's own setting): the other way round. [dict(problem, sheet, item)], [] when it is right."""
    rows = sorted(sh.anch.get('cut', {}).items(), key=lambda q: q[1][1], reverse=(reads != 'up'))
    if not rows:
        return []
    out = []
    x0, y0, x1, y1 = rows[0][1]
    heads = [t for t in sh.items if t[0] == 'tx' and t[3] == 'ITEM' and x0 <= t[1] <= x1]
    way, side = ('from the bottom up', 'under') if reads == 'up' else ('from the top down', 'over')
    if not heads or any((t[2] > y0) if reads == 'up' else (t[2] < y1) for t in heads):
        out.append(dict(problem=f'cut list column headings are not {side} item {rows[0][0]}', sheet=1, item=rows[0][0]))
    last = None
    for item, _ in rows:
        if last is not None and _number(item) < _number(last):
            out.append(dict(problem=f'cut list does not read {way}: comes after item {last}', sheet=1, item=item))
        last = item
    return out


def _snapped(sh, dwg, tol=0.05):
    """True when a corner of the sheet's parts list lies on the border or on an edge of the title block."""
    m, w, h = dwg.FRAME_M, dwg.PW, dwg.PH
    solid = [(m, m, w - m, h - m)] + [r for n, r in getattr(sh, 'keepout', []) if n == 'title block']
    rows = list(sh.anch['bom'].values())
    lists = [t for t in sh.tables if any(t[0] - tol <= r[0] and r[2] <= t[2] + tol and t[1] - tol <= r[1] and r[3] <= t[3] + tol for r in rows)]
    on = lambda v, a, b: a - tol <= v <= b + tol      # noqa: E731
    return any((on(y, r[1], r[3]) and (abs(x - r[0]) <= tol or abs(x - r[2]) <= tol)) or
               (on(x, r[0], r[2]) and (abs(y - r[1]) <= tol or abs(y - r[3]) <= tol))
               for t in lists for x in (t[0], t[2]) for y in (t[1], t[3]) for r in solid)


def raise_if_order_problems(spec_pn, bad):
    if bad:
        raise BomError(f"{spec_pn}: the parts list reads from the bottom up on every sheet, lowest item number at the bottom "
                       "(DRAWING-RULES 102a), snapped to the border or the title block; give the items in number order: " +
                       '; '.join(f"sheet {b['sheet']}, item {b['item']}: {b['problem']}" for b in bad[:5]))


def check_own(spec):
    """the drawing's own part: a part number and a description (title), on every part, assembly and weldment drawing."""
    pn, title = spec.get('pn'), spec.get('title')
    miss = (['part number'] if blank(pn) else []) + (['description'] if no_description(title, pn) else [])
    if miss:
        raise BomError(f"{pn or title or 'drawing'}: no {' and no '.join(miss)}: every part has both, as separate properties "
                       "(DRAWING-RULES 102); set them in the model")
