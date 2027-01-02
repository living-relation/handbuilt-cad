"""What the words typed into a spec may not say (DRAWING-RULES 13b, 42, 76, 110). Each finding goes into the check report and
stops the drawing at the gate (drawing/gate.py). Only typed words are read: what the engine writes itself is tested in tests/."""
import re

# a name of its own, not the end of a longer one (relay K-EPS-EN, terminal 30), with a number: two digits or more when nothing stands
# between ("ISO2768"; "iso2" is a view of the template, "EN1" a pin). NF-, UNI-, NEN- and SS- are countries' own prints of an EN or ISO
STANDARD = re.compile(r"(?<![A-Z0-9_-])(?:(?:NF|UNI|NEN|SS)-)?((?:ASME|ANSI|ISO|DIN|EN|ASTM|SAE|AMS|AWS|BS|JIS|NFPA|IPC|UL|MIL|NAS|NASM|UNS)"
                      r"(?:[ /-](?:ISO|EN|IEC|STD|DTL|PRF|A|B|C|D|H|HB|SPEC|TR|TS|QQ|S))*(?:[ -][A-Z]{0,2}\d|[A-Z]{1,2}\d|\d{2})[A-Z0-9.:/-]*)", re.I)
# keys whose words are the engineer's or the model's own data, not a claim about drawing practice (rules 76, 91, 104)
DATA_KEYS = {'material', 'mat', 'material_spec', 'weld_quality', 'weld_process', 'process', 'items', 'stage_items', 'item', 'pn', 'desc',
             'title', 'file', 'source', 'stock', 'tol', 'sheet_metal', 'standards_read', 'accepted', 'finish_asked', 'asked_for', 'naming_words_ok', 'engraved'}
SHEET_NO = re.compile(r"\b(?:SHEETS?|SHT\.?|SH\.)\s*(\d+)(?:\s*(?:-|TO|AND|&)\s*(\d+))?", re.I)


def typed_words(spec, skip=DATA_KEYS):
    """every text typed into a spec, [(where, text)]; private keys, data keys and file paths are left out."""
    out = []

    def walk(v, where):
        if isinstance(v, str):
            out.append((where, v))
        elif isinstance(v, dict):
            for k, x in v.items():
                if not (isinstance(k, str) and (k.startswith('_') or k in skip)):
                    walk(x, f"{where}.{k}" if where else str(k))
        elif isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                walk(x, where if where.startswith('dims') else f"{where}[{i + 1}]")
    walk({k: v for k, v in spec.items() if k not in skip}, '')
    return out


def _norm(s):
    return re.sub(r'[^A-Z0-9]', '', str(s).upper())


def standards_not_read(spec):
    """standards named in typed words that spec `standards_read` ({name: link to the text that was read}) does not cover."""
    import finishes
    fin = _norm(finishes.text(spec['finish'])) if isinstance(spec.get('finish'), dict) else None      # picked from the finish list: its standards are the owner's list (rule 43a)
    read = {_norm(k) for k, link in (spec.get('standards_read') or {}).items() if re.match(r'https?://\S+', str(link or ''))}
    out = []
    for where, t in typed_words(spec):
        if re.match(r'\s*MATERIAL\b', t, re.I):      # the material note names its own standard (rule 76)
            continue
        if fin and (where.startswith('finish') or _norm(t) == 'FINISH' + fin):
            continue
        for m in STANDARD.finditer(t):
            name = m[1].rstrip('.:/-')
            if not any(_norm(name).startswith(r) for r in read) and (q := dict(where=where, standard=name)) not in out:
                out.append(q)
    return out


def typed_sheet_numbers(spec, sheets):
    """a typed SHEET number this drawing does not have. Assemblies number every reference themselves (rule 13b)."""
    return [dict(where=where, text=t.replace('\n', ' ')[:80], sheets=sheets) for where, t in typed_words(spec)
            for m in SHEET_NO.finditer(t) if any(n and not 1 <= int(n) <= sheets for n in m.groups())]


def blank(material):
    return re.sub(r'[^A-Z0-9]', '', str(material or '').upper()) in ('', 'TBD', 'NA', 'NONE', 'UNKNOWN', 'SEENOTE')


def blank_materials(spec, kind):
    """what has no material (rule 42): the part itself, or a BOM row. A fastener's part number ends in its material, a bought
    item is the maker's, and an assembly row has none of its own."""
    if kind == 'part':
        return ["the title block's MATERIAL box"] if not spec.get('sheet_metal') and blank(spec.get('material')) else []
    if kind != 'assembly':
        return []
    import fasteners
    return [f"item {it.get('item')}, {it.get('pn') or it.get('desc') or ''}" for it in spec.get('items') or []
            if blank(it.get('mat')) and not str(it.get('mfr') or '').strip() and not fasteners.is_fastener(it)
            and not re.search(r'\b(ASSEMBLY|ASSY|SUBASSEMBLY|WELDMENT|KIT)\b', str(it.get('desc') or ''), re.I)]
