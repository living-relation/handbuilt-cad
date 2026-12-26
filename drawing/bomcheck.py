"""Every row of a parts list names its part (DRAWING-RULES 102, CAD-RULES 30).

- Every part has a part number, at least the maker's, and is on the BOM ("Every part must have a part number and must be
  listed on bom. No exceptions", the owner 2026-12-22).
- Every part has a description of its own: a blank, a placeholder or the part number again is no description ("We shouldn't
  allow parts to have no description", the owner 2026-12-24).
- One part number is one row. The same number on two rows is a fault: either one part listed twice or two parts that share a
  number (the owner, 2026-12-24: "you have to look at just part numbers mainly").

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


def check_own(spec):
    """the drawing's own part: a part number and a description (title), on every part, assembly and weldment drawing."""
    pn, title = spec.get('pn'), spec.get('title')
    miss = (['part number'] if blank(pn) else []) + (['description'] if no_description(title, pn) else [])
    if miss:
        raise BomError(f"{pn or title or 'drawing'}: no {' and no '.join(miss)}: every part has both, as separate properties "
                       "(DRAWING-RULES 102); set them in the model")
