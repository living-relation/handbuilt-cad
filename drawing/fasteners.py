"""BOM fastener rows carry SR Fasteners smart part numbers (DRAWING-RULES 104, CAD-RULES 22).

SR Fasteners writes the part number itself when it inserts a screw, nut, washer or PEM press-in part, so a fastener row
whose number does not have that shape was typed by hand (a standard code such as ISO4762-M3x12, a McMaster number, a
blank). Such a row stops the assembly drawing before the heavy work; the fix is in the model (insert the fastener with
SR Fasteners) and the BOM is regenerated (CAD-RULES 30).

The shapes, as SR Fasteners writes them:
  screw    SSH-M3-0.5 x 12 18-8 SS, SBH-1/4-20 x 1.5 18-8 SS-BO, SSH-4-40 x 0.25 18-8 SS
  nut      NHX-M5-0.8 18-8 SS, NHX-1/4-20 18-8 SS
  washer   WGP-M5 x 10 18-8 SS, WSA-1/4 x 0.734 18-8 SS
  press-in FHS-M5-12, S-M3-1ZI (the PEM designation)

A fastener SR Fasteners does not offer is a maker part (CAD-RULES 22, the user's H1 b): mark the row
`fastener_source: 'maker'` and give the maker's number in `mfr`. A row the word check takes for a fastener by mistake
takes `fastener: False`; `fastener: True` forces the check on a row the words miss.

Stainless steel is the default finish for every fastener (the owner, 2026-12-23): SR Fasteners' `18-8 SS` (or `18-8 SS-BO`,
black oxide on the same stainless). A screw, nut or washer in any other finish is a warning unless its row says who asked for
it: `finish_asked: 'grade 8 for the seat bolts, the owner 2026-12-23'`. PEM press-in parts and maker parts keep their maker's
own designation and are not checked.
"""
import re

FINISH = r'(?:18-8 SS(?:-BO)?|ALLOY-BO|STL|ZN|GR8|CL10\.9|CL10)'
_THREAD = r'(?:M\d+(?:\.\d+)?-\d+(?:\.\d+)?|\d+(?:/\d+)?-\d+)'      # M3-0.5, 1/4-20, 10-32
_NUM = r'\d+(?:\.\d+)?'
PEM_CODES = ('S', 'SS', 'CLS', 'CLSS', 'FH', 'FHS', 'FH4', 'SO', 'SOS', 'BSO', 'BSOS', 'AS', 'LAS')
SR_PN_RE = re.compile(
    r'^(?:[A-Z]{3}-%s x %s %s'                                   # screw
    r'|[A-Z]{3}-%s %s'                                           # nut
    r'|[A-Z]{3}-(?:M\d+(?:\.\d+)?|\d+(?:/\d+)?) x %s %s'         # washer
    r'|(?:%s)-[0-9A-Z.]+-[0-9A-Z.]+)$'                           # PEM press-in
    % (_THREAD, _NUM, FINISH, _THREAD, FINISH, _NUM, FINISH, '|'.join(PEM_CODES)))

# a body's name in a model or STEP file: the same number, maybe with what Fusion or a script put after it ("(1)" on a second
# component of that name, "(SR Fastener)"). PEM_CODES are short enough to start ordinary part numbers (SS-100-A), so a
# press-in name must also have the metric thread and length SR Fasteners writes (FHS-M5-12, SO-3.5M3-8ZI, LAS-M4-1MD)
_NAME_TAIL_RE = re.compile(r'(?:\s*\((?:\d+|SR Fastener)\))+$', re.I)
_PEM_PN_RE = re.compile(r'^(?:%s)-(?:\d\.\d)?M\d+(?:\.\d+)?-\d{1,2}(?:ZI|MD)?$' % '|'.join(PEM_CODES))

# a standard's name, as SR Fasteners keeps out of its part numbers and descriptions
STANDARD_RE = re.compile(r'\b(?:ISO|DIN|ASME|ANSI|ASTM|IFI|JIS)\s*-?\s*[A-Z]?\d', re.I)
# the row's own kind of thing: the words before the first comma (SR: 'Socket Head Screw, M3 x 0.5, ...')
_KIND_RE = re.compile(r'\b(?:screws?|bolts?|nuts?|washers?|self-clinching|standoffs?)\b', re.I)
_STD_FASTENER_PN = re.compile(r'^\s*(?:ISO|DIN)\s*-?\s*(?:4762|7380|10642|4017|4014|4032|4035|7089|7090|7984|7985|'
                              r'1207|1580|4026|4027|4028|4029|912|933|931|934|125|7991|985|439|6912|7985|9021)\b'
                              r'|^\s*(?:SHCS|BHCS|FHCS)\b', re.I)


class FastenerPNError(ValueError):
    """fastener rows in the BOM without an SR Fasteners part number (DRAWING-RULES 104)"""


def is_fastener(it):
    """True when a BOM item is a screw, bolt, nut, washer or press-in part, from its words, unless the item says."""
    if 'fastener' in it:
        return bool(it['fastener'])
    pn = str(it.get('pn') or '')
    if SR_PN_RE.match(pn.strip()) or _STD_FASTENER_PN.search(pn):
        return True
    kind = str(it.get('desc') or '').split(',')[0]
    return bool(_KIND_RE.search(kind))


def sr_part_number(pn):
    """True when pn has the shape SR Fasteners writes."""
    return bool(SR_PN_RE.match(str(pn or '').strip()))


def sr_body_name(name):
    """True when a body or component name is an SR Fasteners part number (release check and release STEP, CAD-RULES 21-22)."""
    pn = _NAME_TAIL_RE.sub('', str(name or '').strip())
    pem = re.match(r'(?:%s)-' % '|'.join(PEM_CODES), pn)
    return bool((_PEM_PN_RE if pem else SR_PN_RE).match(pn))


def problems(items):
    """[dict(item, pn, problem)] for every fastener row that breaks DRAWING-RULES 104."""
    out = []
    for it in items:
        if not is_fastener(it):
            continue
        pn = str(it.get('pn') or '').strip()
        desc = str(it.get('desc') or '')
        row = dict(item=it.get('item'), pn=pn)
        if it.get('fastener_source') == 'maker':
            if not str(it.get('mfr') or '').strip():
                out.append(dict(row, problem="maker fastener (SR Fasteners does not offer it) needs the maker's "
                                             "part number in MFR P/N"))
            continue
        if not sr_part_number(pn):
            out.append(dict(row, problem='not an SR Fasteners smart part number (insert it with SR Fasteners, '
                                         'e.g. SSH-M3-0.5 x 12 18-8 SS)' if pn else 'blank part number'))
            continue
        if str(it.get('mfr') or '').strip():
            out.append(dict(row, problem='SR Fasteners part with a MFR P/N (leave it blank, DRAWING-RULES 102)'))
        if STANDARD_RE.search(desc):
            out.append(dict(row, problem='description names a standard (SR Fasteners descriptions never do)'))
    return out


def finish_warnings(items):
    """[dict(item, pn, finish)] for every SR Fasteners screw, nut or washer that is not stainless and whose row does not say
    who asked for that finish (`finish_asked`)."""
    out = []
    for it in items:
        pn = str(it.get('pn') or '').strip()
        m = re.search(' (%s)$' % FINISH, pn)
        if not (m and is_fastener(it) and sr_part_number(pn)) or it.get('fastener_source') == 'maker':
            continue
        if not m.group(1).startswith('18-8 SS') and not str(it.get('finish_asked') or '').strip():
            out.append(dict(item=it.get('item'), pn=pn, finish=m.group(1)))
    return out


def check(spec_pn, items):
    """raise FastenerPNError listing every bad fastener row; returns [] when all are good."""
    bad = problems(items)
    if bad:
        lines = '; '.join(f"item {b['item']} '{b['pn']}': {b['problem']}" for b in bad)
        raise FastenerPNError(f"{spec_pn}: {len(bad)} fastener row(s) without an SR Fasteners part number "
                              f"(DRAWING-RULES 104, CAD-RULES 22): {lines}")
    return bad
