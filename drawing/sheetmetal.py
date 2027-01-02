"""Sheet metal parts and weldments for the drawing engine (DRAWING-RULES 74-97, 99).

What is here:
  - the gauge table (standard stock only) and the die, inside radius and minimum flange that follow from it
  - the title-block MATERIAL line and the sheet-metal and weldment tolerance blocks
  - bend allowance / deduction, the blank unfolded from the formed model (unfold.py), the flat-pattern sheet (bend lines, bend table, ordinates) and its checks
  - ISO 2553:2019 system B weld symbols, the weld symbol key, the cut list, and make_weldment()

Sources (owner-approved template, 2026-12-21; every number printed next to a named standard was checked against that
standard's own table text on 2026-12-21 by a research pass; the editions seen are named, later editions not seen):
  thickness tolerances (default tables, 1 in from the edge, total split evenly over/under the nominal, 48 in wide):
      hot rolled ASTM A568-09/-15 table 4; cold rolled A568-09 table 18 (A568-15 table 15); galvanized ASTM A924-10
      table 3; stainless ASTM A480-22a table A2.5 (+/- as printed); aluminum ANSI H35.2 (Aluminum Association
      Standards & Data 2009 reproduction; H35.2-2024 table 7.7a lists only thick-plate changes)
  gauge thickness: Manufacturers' Standard Gauge (AISI convention, not a standard), galvanized gauge, stainless
      U.S. Standard Gauge fractions; A480 4.1.7.1 discourages gauge, so the decimal thickness is always printed
  copper C110 (UNS C11000): ASTM B187/B187M-26a clauses 1.1.1 and 1.2 (bar) and ASTM B152/B152M-19 scope (sheet) both
      list it (ASTM's own pages, 2026-12-22); their size tolerance tables were not read, so none is printed
  weld symbols ISO 2553:2019 system B; process numbers ISO 4063. The process and the weld quality are the engineer's (rules 89, 91)
  NOT standards (printed with no standard named): the sheet metal tolerance block rows (shop values: Protolabs,
      SendCutSend, Protocase, Xometry; plasma +/-.030 sits inside ISO 9013:2002 class 2 for 1-3 mm sheet but is not
      cited); air-bend inside radius as a share of the die (The Fabricator, S. Benson: CR 15-17 %, HRPO 14-16 %,
      304 20-22 %, 5052-H32 11-13 %; 6061-T6 has no published share, .20 is a placeholder and every 6061 bend is
      flagged); die V about 8t and minimum flange .72 V (Amada-style air bend chart); flat-pattern limits
      (Protolabs, SendCutSend, The Fabricator); the usual K factors (SendCutSend measured .32-.48)
  BA = pi/180 A (R + K t), BD = 2 tan(A/2)(R + t) - BA
"""
import math, os, re, numpy as np
from collections import Counter
from dwg import (Sheet, View, frame, render, dim_lin, leader, dlen, places_text, set_units, units_key, units_label, scale_str,
                 pick_scale, STD_SCALES, write_checks, layout_problems, notes_block, ordinate, centermark, circle_marks,
                 resolve_revlog, check_tol, source_name, LayoutOverlap, MM_PER_IN, PW, PH, _tw)
import dwg
import gate

IN = MM_PER_IN

# ---------------------------------------------------------------- gauge table (standard stock only)
# (name, nominal thickness in, +/- tolerance in). Thickness tolerance = the standard's default table (measured 1 in
# from the edge; the table's total "over" tolerance split evenly over and under the nominal), 48 in wide sheet.
# Verified 2026-12-21 against the tables' own text (current editions not seen: see the module docstring).
HR_GAUGES = [('16 GA', .0598, .0045), ('14 GA', .0747, .005), ('12 GA', .1046, .006), ('11 GA', .1196, .006),
             ('10 GA', .1345, .006), ('7 GA', .1793, .006)]                     # ASTM A568 table 4 (hot rolled)
CR_GAUGES = [('24 GA', .0239, .0015), ('22 GA', .0299, .0015), ('20 GA', .0359, .0015), ('18 GA', .0478, .002),
             ('16 GA', .0598, .0025), ('14 GA', .0747, .0025), ('12 GA', .1046, .003), ('11 GA', .1196, .003),
             ('10 GA', .1345, .003)]                                            # ASTM A568 cold-rolled 1 in table
GALV_GAUGES = [('24 GA', .0276, .002), ('22 GA', .0336, .002), ('20 GA', .0396, .002), ('18 GA', .0516, .0025),
               ('16 GA', .0635, .003), ('14 GA', .0785, .006), ('12 GA', .1084, .007), ('11 GA', .1233, .007),
               ('10 GA', .1382, .007)]                                          # ASTM A924 table 3
STAINLESS_GAUGES = [('24 GA', .025, .002), ('22 GA', .031, .002), ('20 GA', .0375, .0025), ('18 GA', .050, .003),
                    ('16 GA', .0625, .004), ('14 GA', .078, .004), ('12 GA', .109, .005), ('11 GA', .125, .007),
                    ('10 GA', .141, .007)]                                      # ASTM A480 table A2.5 (+/- as printed)
ALUMINUM_SIZES = [('.025', .025, .002), ('.032', .032, .0025), ('.040', .040, .0035), ('.050', .050, .0035),
                  ('.063', .063, .0035), ('.080', .080, .0045), ('.090', .090, .0045), ('.100', .100, .006),
                  ('.125', .125, .006), ('.160', .160, .009), ('.190', .190, .009)]   # ANSI H35.2 sheet, 39.37-59.06 in wide
STEEL_GAUGES = HR_GAUGES                                   # the default mild steel table
V_DIES_MM = (4, 6, 8, 10, 12, 16, 20, 25, 32, 40)          # standard air-bend die openings
# plain "Steel": the uncoated sizes, wide bands. Only to find the gauge: its tolerance is never printed (rule 76)
PLAIN_STEEL_SIZES = [r for r in CR_GAUGES if r[1] < HR_GAUGES[0][1]] + HR_GAUGES
# ri_v = air-bend inside radius as a share of the die opening (The Fabricator: CR 15-17 %, HRPO 14-16 %, 304 20-22 %,
# 5052-H32 11-13 %; 6061-T6 is not listed: "larger radii", so .20 is a TBD placeholder and every 6061 bend is flagged). It is
# used by the checks of rule 86 when the model's radius could not be read, and is never printed (rule 78).
# k is the usual value, printed as assumed unless the engineer gives one (rule 83).
MATERIALS = {
    'steel': dict(name='STEEL', k=0.40, ri_v=0.15, table=PLAIN_STEEL_SIZES, stock_tol=False),
    'steel_hr': dict(name='HOT ROLLED STEEL', k=0.40, ri_v=0.15, table=HR_GAUGES,
                     thinner='hot rolled sheet thinner than 16 GA is seldom stocked: use cold rolled (steel_cr)'),
    'steel_cr': dict(name='COLD ROLLED STEEL', k=0.40, ri_v=0.16, table=CR_GAUGES),
    'galv': dict(name='GALVANIZED STEEL', k=0.40, ri_v=0.16, table=GALV_GAUGES),
    'stainless': dict(name='STAINLESS STEEL', k=0.45, ri_v=0.21, table=STAINLESS_GAUGES),
    'aluminum': dict(name='ALUMINUM', k=0.42, ri_v=0.12, table=ALUMINUM_SIZES),
    'al6061': dict(name='AL 6061', k=0.42, ri_v=0.20, table=ALUMINUM_SIZES,
                   bend_warning='6061-T6 cracks on tight bends: confirm the inside radius with the supplier or use 5052-H32'),
    # no size table, K or radius share here: none was read from a source, so all three come from the model (rule 75)
    'copper': dict(name='COPPER', k=None, ri_v=None, table=[]),
}
# what the engineer picks from when the model names no material (rule 75): metal, the words printed, the choice's label
PICKS = {
    'steel_hr': ('steel_hr', 'HOT ROLLED STEEL', 'mild steel, hot rolled, ASTM A1011 (the usual; 16 GA and thicker)'),
    'steel_cr': ('steel_cr', 'COLD ROLLED STEEL', 'mild steel, cold rolled, ASTM A1008 (smoother, costs more)'),
    'galv': ('galv', 'GALVANIZED STEEL', 'galvanized steel, ASTM A653'),
    'ss304': ('stainless', 'SS 304', 'stainless steel 304, ASTM A240'),
    'al5052': ('aluminum', 'AL 5052-H32', 'aluminum 5052-H32, ASTM B209 (bends well)'),
    'al6061': ('al6061', 'AL 6061-T6', 'aluminum 6061-T6, ASTM B209 (flat parts; bends may crack)'),
    'c110': ('copper', 'COPPER C110', 'copper C110, bar or sheet (thickness, inside radius and K from the model)'),
}
MATERIAL_CHOICES = tuple(PICKS)                            # the list the user picks from (rule 75)
# the standard of a grade, printed only when the model's words or the engineer's pick name that grade (rule 76):
# grade, metal, sheet standard, bar standard. A grade not here prints its words alone.
GRADES = ((r'\bA1011\b', 'steel_hr', 'ASTM A1011', ''), (r'\bA1008\b', 'steel_cr', 'ASTM A1008', ''), (r'\bA653M?\b', 'galv', 'ASTM A653', ''),
          (r'\b(SS|AISI|TYPE)?304L?\b', 'stainless', 'ASTM A240', ''), (r'\b5052\b', 'aluminum', 'ASTM B209', ''),
          (r'\b6061\b', 'al6061', 'ASTM B209', ''), (r'\bC110(00)?\b', 'copper', 'UNS C11000, ASTM B152', 'UNS C11000, ASTM B187'))
PICK_GRADE = {'steel_hr': 'A1011', 'steel_cr': 'A1008', 'galv': 'A653'}      # a pick whose words don't say its grade
# the metal a model's words name, first match first (after the grades above)
METALS = ((r'STAINLESS|INOX|\b(SS)?316L?\b|\bSS\b', 'stainless'), (r'ALUMINI?UM|\bAL\b', 'aluminum'), (r'GALV|\bG90\b', 'galv'),
          (r'HOT.?(OR|AND|/).*COLD.?ROLLED|COLD.?(OR|AND|/).*HOT.?ROLLED', 'steel'),
          (r'COLD.?ROLLED|\bCRS\b', 'steel_cr'), (r'HOT.?ROLLED|\bHRS\b|\bHRPO\b', 'steel_hr'), (r'STEEL\b', 'steel'), (r'COPPER', 'copper'))
OTHER_TOL = r'\b[27]\d{3}\b'                              # 2xxx and 7xxx aluminum: H35.2 has a second table for aerospace use, not read, so none is printed
SHORT = {'HR': 'HOT ROLLED STEEL', 'HRS': 'HOT ROLLED STEEL', 'HR STEEL': 'HOT ROLLED STEEL', 'HOT ROLLED': 'HOT ROLLED STEEL', 'HRPO': 'HRPO STEEL',
         'CR': 'COLD ROLLED STEEL', 'CRS': 'COLD ROLLED STEEL', 'CR STEEL': 'COLD ROLLED STEEL', 'COLD ROLLED': 'COLD ROLLED STEEL',
         'GALVANIZED': 'GALVANIZED STEEL', 'G90': 'GALVANIZED STEEL G90', 'STAINLESS': 'STAINLESS STEEL', 'SS': 'STAINLESS STEEL', '304': 'SS 304',
         'AL': 'ALUMINUM', '5052': 'AL 5052', '5052-H32': 'AL 5052-H32', '6061': 'AL 6061', '6061-T6': 'AL 6061-T6', 'CU': 'COPPER',
         'C110': 'COPPER C110', 'C11000': 'COPPER C11000', 'A1011': 'HOT ROLLED STEEL A1011', 'A1008': 'COLD ROLLED STEEL A1008',
         'A653': 'GALVANIZED STEEL A653'}                  # a bare abbreviation, spelled out; nothing else is ever added
# how the blank is cut (rule 77): sheet cutting, 'saw' (sawn to length and drilled) or 'machined' (milled, the
# machined rows). The rows themselves are dwg.TOL_CLASS.
CUT_PROCESSES = ('laser', 'punch', 'waterjet', 'plasma', 'co2_laser', 'router', 'saw', 'machined')
STOCK_KINDS = ('sheet', 'bar')            # what the blank is cut from (rule 75); a sawn blank is bar unless the spec says sheet
CUT_NAMES = {'co2_laser': 'CO2 LASER'}   # how the cut row names a process (else its key in capitals)
NONMETAL_CUTS = ('router', 'co2_laser')   # their flat cut parts are often plastic or wood: block named CUT PART
STOCK_SHEETS_IN = ((48, 96), (48, 120), (60, 120))        # US standard sheets; 60 x 120 only when needed
STOCK_SHEETS_MM = ((1000, 2000), (1250, 2500), (1500, 3000))
ROUNDING_IN = .00002                                       # number noise only (a thickness kept to .001 mm), never extra tolerance
BAR_SLOP_IN = .0005                                        # rounding allowed on a blank's width against its bar


class GaugeError(ValueError):
    """a thickness or material that is not standard stock (DRAWING-RULES 75)."""


class SheetMetalQuestion(GaugeError):
    """the drawing cannot go on until the user answers (rules 74, 75, 77): ask on a decision card with these choices,
    the agent's best guess first, then re-run with the answer in the spec. .key = the spec key the answer goes in."""
    def __init__(self, msg, key, choices):
        super().__init__(msg + ' Ask the user (decision card), then set sheet_metal[' + repr(key) + ']: '
                         + ', '.join(map(str, choices)))
        self.key = key; self.choices = list(choices)


def read_material(m):
    """what a material says (rule 76): {'key': its metal in MATERIALS, 'words': the words MATERIAL prints, 'spec' and 'bar_spec':
    the standard of the grade it names ('' when it names none), 'stock_tol': whether the stock tolerance is known}. m: the
    model's own words ('Stainless Steel', '5052-H32'), or a pick from MATERIAL_CHOICES. Nothing the words don't say is added."""
    if m is None or not str(m).strip():
        raise SheetMetalQuestion('The model sets no sheet metal material.', 'material',
                                 [f"{k} ({PICKS[k][2]})" for k in MATERIAL_CHOICES])
    raw = ' '.join(str(m).split()); pick = raw.lower() if raw.lower() in PICKS else None
    words = PICKS[pick][1] if pick else SHORT.get(raw.upper(), raw.upper())
    look = PICK_GRADE.get(pick, words)
    grade = next((q for q in GRADES if re.search(q[0], look)), None)
    key = grade[1] if grade else next((k for rx, k in METALS if re.search(rx, words)), None)
    if key is None:
        raise GaugeError(f"sheet metal material {m!r} has no bend table; use one of: " + ', '.join(MATERIAL_CHOICES))
    said = lambda t: ', '.join(x for x in t.split(', ') if x and x.split()[-1] not in words.split())      # not twice
    return dict(key=key, words=words, spec=said(grade[2]) if grade else '', bar_spec=said(grade[3]) if grade else '',
                stock_tol=MATERIALS[key].get('stock_tol', True) and not (key == 'aluminum' and re.search(OTHER_TOL, words)))


def material_key(m):
    """the metal in MATERIALS that a model's words or a pick name."""
    return read_material(m)['key']


def _norm_gauge(g):
    s = str(g).strip().upper().replace('GAUGE', 'GA')
    if s.replace('.', '', 1).isdigit() and '.' not in s:
        s += ' GA'
    if s.startswith('0.'):
        s = s[1:]
    return ' '.join(s.split())


def gauge(material='steel', g=None):
    """dict for one standard gauge: name, t / tol (in), t_mm, die V, inside radius and minimum flange (in and mm)."""
    mk = material_key(material); m = MATERIALS[mk]
    want = _norm_gauge(g if g is not None else ('.063' if m['table'] is ALUMINUM_SIZES else '16 GA'))
    for name, t, tol in m['table']:
        if name == want:
            return _row(material, name, t, tol)
    if not m['table']:
        raise GaugeError(f"{m['name']} has no gauge table here: the thickness comes from the model (rule 75)")
    raise GaugeError(f"{want} is not a standard {m['name']} size here; use one of: " + ', '.join(n for n, _, _ in m['table'])
                     + (f" ({m['thinner']})" if m.get('thinner') else ''))


def _row(material, name, t, tol):
    q = read_material(material); mk = q['key']; m = MATERIALS[mk]
    v_mm = min(V_DIES_MM, key=lambda v: abs(v - 8 * t * IN))
    v = v_mm / IN
    ri = round(m['ri_v'] * v, 3) if m['ri_v'] is not None else None      # None: the model gives it (copper)
    fl = round(4 * t, 3)                      # universal 4t minimum flange; no die-based limits (the owner, 2026-12-21)
    return dict(material=mk, name=name, t=t, tol=tol, t_mm=t * IN, v_die=round(v, 3), v_die_mm=v_mm, ri=ri,
                ri_mm=None if ri is None else ri * IN,
                min_flange=fl, min_flange_mm=fl * IN, k=m['k'], words=q['words'], spec=q['spec'], stock_tol=q['stock_tol'], k_given=False, k_from='assumed', k_table=None)


def gauges(material='steel'):
    mk = material_key(material)
    return [_row(material, *r) for r in MATERIALS[mk]['table']]


def in_band(r, t):
    """whether a gauge row's own tolerance (the one MATERIAL prints) holds a thickness t (in)."""
    return abs(t - r['t']) <= r['tol'] + ROUNDING_IN


def match_gauge(material, t_mm):
    """standard sizes whose own thickness band (nominal +/- tolerance, nothing added) holds a thickness measured from
    the model (rule 74): one row = that gauge; two or more = ask the user; none = not standard stock (rule 75)."""
    return [r for r in gauges(material) if in_band(r, t_mm / IN)]


CONFIRM_ODD = 'confirm the odd thickness (nonstandard)'


def gauge_from_model(material, t_mm, named=None):
    """the gauge row for a model's measured thickness. named: the gauge the spec or the model's sheet metal rule gives;
    it must agree with the model. Raises SheetMetalQuestion when the user must choose or confirm."""
    mk = material_key(material); m = MATERIALS[mk]; t = t_mm / IN
    if named is not None:
        r = gauge(material, named)
        if not in_band(r, t):
            fits = [x['name'] for x in match_gauge(material, t_mm)]
            raise SheetMetalQuestion(f"The model is {t:.4f} in ({t_mm:.2f} mm) thick, outside {r['name']} ({r['t']:.4f} ±{r['tol']}).",
                                     'gauge', [f"redo the model at {r['name']}"] + (fits or [CONFIRM_ODD]))
        return _as_modeled(r, t_mm)
    hits = match_gauge(material, t_mm)
    if len(hits) == 1:
        return _as_modeled(hits[0], t_mm)
    if hits:
        raise SheetMetalQuestion(f"The model is {t:.4f} in thick, which fits more than one {m['name']} size.",
                                 'gauge', [h['name'] for h in sorted(hits, key=lambda h: abs(h['t'] - t))])
    near = sorted(gauges(mk), key=lambda h: abs(h['t'] - t))[:2]
    raise SheetMetalQuestion(f"The model is {t:.4f} in ({t_mm:.2f} mm) thick: not a standard {m['name']} size. The user must confirm the "
                             f"odd thickness or redo the model.", 'gauge',
                             [f"redo the model at {h['name']}" for h in near] + [CONFIRM_ODD])


def _as_modeled(r, t_mm):
    """with no stock tolerance to print, the row prints the model's own thickness, not the gauge's nominal (rule 76)."""
    return r if r['stock_tol'] else dict(r, t_printed_mm=t_mm)


def pick_gauge(material='steel', min_t_mm=None):
    """the thinnest standard gauge at least min_t_mm thick (the agent's pick when it makes the model, rule 74)."""
    rows = gauges(material)
    if not rows:
        raise GaugeError(f"{MATERIALS[material_key(material)]['name']} has no gauge table here: ask the user for the stock size")
    for r in rows:
        if min_t_mm is None or r['t_mm'] >= min_t_mm - 1e-9:
            return r
    raise GaugeError(f"nothing in the {material} table is {min_t_mm} mm or thicker; that is plate, not sheet")


def stock_warnings(g):
    """warnings for a gauge row: a bar with no spec, a metal too vague for a stock tolerance, 6061-T6 bends crack."""
    m = MATERIALS[g['material']]; w = []
    if g.get('bar') and not g['spec']:
        w.append(f"{g['words']} bar has no material spec, so none is printed: set sheet_metal['spec'] to the bar's own")
    elif g['material'] == 'steel' and not g.get('nonstandard') and not g.get('bar'):
        w.append(f"the material says only {g['words']!r}, so no stock tolerance is printed (hot rolled, cold rolled and galvanized differ): name "
                 "the grade in the model, or set sheet_metal['material'] to steel_hr, steel_cr or galv")
    if m.get('bend_warning'):
        w.append(m['bend_warning'])
    return w


def _tol_txt(v, units):
    if units_key(units) == 'mm':
        return f"{v * IN:.2f}"
    s = f"{v:.4f}".rstrip('0')
    s = s if len(s.split('.')[1]) >= 3 else f"{v:.3f}"
    return s[1:] if s.startswith('0.') else s


def _size_text(r, units, tol=True):
    """'(.060 ±.0045)' without its brackets: the stock thickness, and its tolerance when one is known."""
    mm = units_key(units) == 'mm'; t_mm = r.get('t_printed_mm', r['t_mm'])
    t = places_text(t_mm, 2) if mm else _tol_txt(float(places_text(t_mm / IN, 4 if r.get('nonstandard') else 3, 7)), 'in')      # .0625 -> .063, not .062
    return t + (f" ±{_tol_txt(r['tol'], units)}" if tol and r['stock_tol'] and r['tol'] is not None else '')


def material_line(material='steel', g=None, units='in', tol=True):
    """title-block MATERIAL (rule 76): the gauge, the stock thickness and its tolerance, and the metal in the model's own words;
    then the standard, only when the words or the engineer's pick name the grade. '16 GA (.060 ±.0045) HOT ROLLED STEEL' /
    'ASTM A1011'; '16 GA (.063 ±.004) STAINLESS STEEL'; aluminum by its decimal size, 'AL 5052-H32 .063 ±.0035' / 'ASTM B209'.
    g may be a gauge row (a dict), e.g. the owner-confirmed nonstandard row from nonstandard_row(). tol=False: as modeled, no
    tolerance and no standard (an override drawing, rule 99)."""
    r = g if isinstance(g, dict) else gauge(material, g); m = MATERIALS[r['material']]; words = r['words']; spec = r['spec'] if tol else ''
    if r.get('bar'):
        return f"{bar_size(r, units)} {words}" + ('\n' if tol else ' ') + 'FLAT BAR' + (f", {spec}" if spec else '')
    size = _size_text(r, units, tol)
    if r.get('nonstandard'):
        parts = [f"({size})", words + (', AS MODELED' if not tol else ', NONSTANDARD' if m['table'] else '')]
    elif m['table'] is ALUMINUM_SIZES:
        parts = [words, size]
    else:
        parts = [f"{r['name']} ({size})", words]
    one = ' '.join(parts)
    if _tw(one, dwg.MAT2_H) <= dwg.TB_W - 110 - dwg.CELL_PAD:
        return one + (f"\n{spec}" if spec else '')
    return parts[0] + '\n' + ', '.join(x for x in (parts[1], spec) if x)      # long words: a line of their own


def nonstandard_row(material, t_mm, tol_in=None):
    """a gauge row for a thickness the user confirmed as nonstandard (rule 75); tol_in is the engineer's thickness tolerance,
    None when none was given (then none is printed)."""
    t = t_mm / IN; near = gauges(material)
    r = _row(material, 'NONSTD', t, None if tol_in is None else float(tol_in)); r.update(nonstandard=True, stock_tol=True)
    if near:
        r['v_die_mm'] = min(near, key=lambda h: abs(h['t'] - t))['v_die_mm']
    return r


def bar_row(material, t_mm, width_mm, spec=None):
    """a gauge row for flat bar stock (rule 75): thickness and width from the model, no gauge, no die, no stock tolerance
    (none was read from a bar standard). spec: the bar's material spec, else the named grade's bar spec; never the sheet one."""
    r = _row(material, 'BAR', t_mm / IN, None)
    r.update(bar=True, width_mm=float(width_mm), v_die=None, v_die_mm=None, ri=None, ri_mm=None,
             spec=str(spec or read_material(material)['bar_spec']))
    return r


def bar_width(flat, bends):
    """the bar's width measured on the blank: its size along the bend lines (bends run across a bar), else its short side."""
    bb = flat.bounding_box(); along = {_bend_axis(b) for b in bends or []}
    return {'x': bb.size.X, 'y': bb.size.Y}[along.pop()] if along in ({'x'}, {'y'}) else min(bb.size.X, bb.size.Y)


def _bend_axis(b):
    dx, dy = abs(b['p1'][0] - b['p0'][0]), abs(b['p1'][1] - b['p0'][1])
    return 'x' if dy < 1e-3 < dx else 'y' if dx < 1e-3 < dy else None


def bar_size(g, units=None):
    """'3.00 x 15.00' (mm) or '.125 x 1.500' (inch): the bar's thickness x width."""
    v = lambda x: places_text(x, 2) if units_key(units or dwg.UNITS) == 'mm' else _tol_txt(float(places_text(x / IN, 3, 7)), 'in')
    return f"{v(g['t_mm'])} x {v(g['width_mm'])}"


# ---------------------------------------------------------------- tolerance blocks
def sheet_tol_block(units='in', t_mm=None, long_bends=False, cut='laser', bends=True, process=None):
    """sheet-metal tolerance block (rules 58, 77): the one simple block (dwg.tol_block) with the cutting process and,
    when the part is bent, the press brake combined (each row the looser value); a laser cut in 1/4 in and thicker and a
    punch cut over .13 in take their thicker rows (dwg.THICK_CUT); bends longer than 24 in: angles ±2°. process: the part's own
    process note, combined too."""
    if cut not in CUT_PROCESSES:
        raise SheetMetalQuestion('The model does not say how the blank is cut.', 'cut', list(CUT_PROCESSES))
    note = ', '.join([cut] + (['press_brake'] if bends else []) + ([str(process)] if process else []))
    return dwg.tol_block(units, note, t_mm=t_mm, angle=dwg.ANGLE_TOL_LONG if long_bends else None)


def weldment_tol_block(units='in', process=None):
    """weldment tolerance block (rule 92): the one simple block with the values of the kind the process note names
    ('welded_sheet' or 'large_weldment'), combined with any other process in the note. A note that names neither kind stops
    with a question (dwg.ProcessQuestion): the program never guesses which of the two a weldment is."""
    welded = any(dwg.PROCESSES[k][1] == 'welded' for k in dwg.process_keys(process))
    return dwg.tol_block(units, ', '.join(([] if welded else ['weldment']) + ([str(process)] if process else [])))


# ---------------------------------------------------------------- bend math
def bend_allowance(angle_deg, r, t, k):
    return math.pi / 180.0 * angle_deg * (r + k * t)


def bend_deduction(angle_deg, r, t, k):
    return 2 * math.tan(math.radians(angle_deg) / 2) * (r + t) - bend_allowance(angle_deg, r, t, k)


def stock_fit(blank_w_mm, blank_h_mm, units='in'):
    """the smallest standard sheet the blank fits on (rule 75), or None when it fits none."""
    a, b = sorted((blank_w_mm, blank_h_mm))
    if units_key(units) == 'mm':
        sheets = [(w, h, f"{w} x {h}") for w, h in STOCK_SHEETS_MM]
    else:
        sheets = [(w * IN, h * IN, f"{w} x {h}") for w, h in STOCK_SHEETS_IN]
    for w, h, name in sheets:
        if a <= w and b <= h:
            return name
    return None


# ---------------------------------------------------------------- flat pattern checks (rule 86)
def flat_problems(flat, bends, g, r_mm=None):
    """design limits on the flat pattern: hole diameter, hole to edge, hole to bend, flange length. flat: build123d
    solid of the blank (XY, thickness along Z); bends: [{'id', 'p0', 'p1'}] centre lines in the flat's XY (mm).
    Returns [{'what', 'where', 'value', 'min'}] in inches (mm on metric sheets is the caller's to print)."""
    from shapely.geometry import Polygon as SPoly, LineString as SLine, Point as SPoint
    from shapely.ops import nearest_points
    t = g['t_mm']; r = r_mm if r_mm is not None else g['ri_mm']; k = g['k']
    bas = {id(b): bend_allowance(float(b.get('angle', 90)), b.get('r', r), t, k) for b in bends}
    face = max(flat.faces(), key=lambda f: f.center().Z)
    blank = SPoly(_outline(face.outer_wire())).buffer(0)
    holes = _flat_holes(face)
    out = []
    edge_min = (.062 if g['t'] <= .036 else .125) * IN
    for h in holes:
        if not h['round']:
            continue
        if h['d'] < t - 1e-6:
            out.append(dict(what='hole diameter under t', where=_xy(h['c']), value=round(h['d'] / IN, 9), min=round(g['t'], 9)))
        e = blank.exterior.distance(SPoint(h['c'])) - h['d'] / 2
        if e < edge_min - 1e-6:
            q = nearest_points(blank.exterior, SPoint(h['c']))[0]        # an inside corner (a slit's or notch's end) has metal
            part = blank.intersection(q.buffer(.2)).area / (math.pi * .2 ** 2)     # most of the way round; an edge has half
            out.append(dict(what=f"hole too close to {'the inside corner of a slit or notch' if part > .6 else 'edge'}", where=_xy(h['c']), value=round(e / IN, 9), min=round(edge_min / IN, 9)))
    for b in bends:
        ba = bas[id(b)]
        line = SLine([tuple(b['p0']), tuple(b['p1'])])
        for h in holes:
            dist = line.distance(SPoint(h['c'])) - h['d'] / 2 - ba / 2
            if dist < 2 * t - 1e-6 and line.distance(SPoint(h['c'])) < 50 * t:
                out.append(dict(what=f"hole too close to bend {b['id']}", where=_xy(h['c']), value=round(dist / IN, 9), min=round(2 * t / IN, 9)))
        # flange: march from the bend centre along each normal until leaving the blank; the shorter side is the flange
        p0, p1 = np.array(b['p0'], float), np.array(b['p1'], float)
        d = (p1 - p0) / max(np.linalg.norm(p1 - p0), 1e-9); n = np.array([-d[1], d[0]]); mid = (p0 + p1) / 2
        if not blank.covers(SPoint(mid)):             # a notch in the middle of the bend line: measure at its longest piece
            runs = line.intersection(blank); runs = max(getattr(runs, 'geoms', [runs]), key=lambda s: s.length)
            mid = mid if runs.length == 0 else np.array(runs.centroid.coords[0])
        lens = []
        for sg in (1, -1):
            ray = SLine([tuple(mid), tuple(mid + sg * n * 5000)])
            seg = ray.intersection(blank)
            seg = seg if seg.geom_type == 'LineString' else min(getattr(seg, 'geoms', []), key=lambda s: s.distance(SPoint(mid)), default=None)
            lens.append(0.0 if seg is None or seg.is_empty else seg.length)
        flange = min(lens) - ba / 2 + r + t           # formed outside flange height
        if flange < g['min_flange_mm'] - 1e-6:
            out.append(dict(what=f"flange at {b['id']} under the minimum", where=_xy(mid), value=round(flange / IN, 9), min=g['min_flange']))
        out += _relief_problems(blank, b, p0, p1, d, n, ba, t, b.get('r', r))
    return out


def _flat_holes(face):
    """[{'c', 'd', 'round', 'poly'}] of every hole in the blank's face; d = the diameter of a circle of the same area."""
    from shapely.geometry import Polygon as SPoly
    holes = []
    for w in face.inner_wires():
        e = w.edges()
        if len(e) == 1 and e[0].geom_type.name == 'CIRCLE':
            c = e[0].arc_center; poly = SPoly([(v.X, v.Y) for v in w.positions([i / 120 for i in range(121)])])
            holes.append(dict(c=(c.X, c.Y), d=2 * e[0].radius, round=True, poly=poly)); continue
        pts = [(v.X, v.Y) for v in w.positions([i / 120 for i in range(121)])]
        poly = SPoly(pts)
        c = poly.centroid; d = 2 * math.sqrt(poly.area / math.pi)
        circ = abs(poly.length - math.pi * d) < 0.02 * poly.length
        holes.append(dict(c=(c.x, c.y), d=d, round=circ, poly=poly))
    return holes


def pockets(flat):
    """[{'near', 'depth', 'poly', 'wire', 'round', 'c', 'd'}] of every blind hole and pocket in a blank (rule 81b): an opening in one
    face with full metal behind it. near: it is cut from the top face, the one the flat pattern shows. depth: down to its flat
    floor (None: it has none, so no depth can be printed). round: one full circle, of diameter d at c. A hole that goes through,
    stepped or not, is no pocket."""
    from shapely.geometry import Polygon as SPoly
    level = [f for f in flat.faces() if f.geom_type.name == 'PLANE' and abs(abs(f.normal_at(None).Z) - 1) < 1e-6]
    if len(level) < 2:
        return []
    ring = lambda w: SPoly([(v.X, v.Y) for v in w.positions([i / 120 for i in range(121)])]).buffer(0)
    top, low = max(level, key=lambda f: (round(f.center().Z, 4), f.area)), min(level, key=lambda f: (round(f.center().Z, 4), -f.area)); zt, zb = top.center().Z, low.center().Z
    floors = [(f.center().Z, ring(f.outer_wire())) for f in level if zb + .005 < f.center().Z < zt - .005]
    out = []
    for near, f, g in ((True, top, low), (False, low, top)):
        behind = [ring(w) for w in g.inner_wires()]; z = zt if near else zb
        for w in f.inner_wires():
            p = ring(w)
            if any(p.intersects(q) for q in behind):
                continue
            deep = [abs(z - zf) for zf, q in floors if p.buffer(.02).contains(q)]; e = w.edges()
            rnd = len(e) == 1 and e[0].geom_type.name == 'CIRCLE'
            c = (e[0].arc_center.X, e[0].arc_center.Y) if rnd else p.centroid.coords[0]
            out.append(dict(near=near, depth=max(deep) if deep else None, poly=p, wire=w, round=rnd, c=tuple(map(float, c)), d=2 * e[0].radius if rnd else None))
    return out


def _pocket_at(pk, xy, near=None, reach=.05):
    """the round pocket whose centre is at this place of the blank (its own XY), on that face."""
    return next((q for q in pk if q['round'] and (near is None or q['near'] == near) and math.dist(q['c'], xy) < reach), None)


# ---------------------------------------------------------------- hole callouts on the blank (rule 81)
def typed_sizes(specs):
    """the notes and hole table rows the user put on the formed views, on every sheet: [{'at': model point, 'text'}]."""
    import partdims
    out = []
    for d in (d for sp in specs for d in sp.get('dims') or []):
        if d[0] == 'note':
            out.append(dict(at=d[2], text=str(d[3])))
        elif d[0] == 'htable':
            sz, _ = partdims.size_map(d[4] if len(d) > 4 else {})
            out += [dict(at=row[1], text=str(partdims.row_size(row, sz) or '')) for row in d[3]]
    return out


def after_bend(solid, given):
    """ids of the holes the job says are made after bending (spec sheet_metal['after_bend']: diameters in mm, or points on
    the hole): the blank must not have them, so the formed part's sheets size them (rule 81)."""
    import auxview
    import feat
    if not given:
        return set()
    got = set(); every = [h for h in feat.analyze(solid)[0] if h['axis']] + [h for _, hs in auxview.holes(solid) for h in hs]
    for g in given:
        ids = {h['id'] for h in every if abs(h['dia'] - g) < .08} if isinstance(g, (int, float)) else {auxview.hole_at(solid, g)} - {None}
        if not ids:
            raise GaugeError(f"sheet_metal['after_bend']: no hole at {g} in the model (rule 81)")
        got |= ids
    return got


def without_holes(solid, ids):
    """the formed part before those holes are made: their faces taken off and the sheet closed over them."""
    if not ids:
        return solid
    import auxview
    import feat
    from build123d import Solid
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    try:
        from OCP.TopTools import TopTools_ListOfShape as List
    except ImportError:
        from OCP.collections import List_TopoDS_Shape as List
    out = List(); mine = solid.faces()
    for body, hs in [(solid, feat.analyze(solid)[0])] + [(f.solid, hs) for f, hs in auxview.holes(solid)]:
        faces = body.faces()                              # turned parts keep their faces' order
        for h in hs:
            if h['id'] in ids:
                rim = [e for q in h['all_faces'] for e in q.edges()]      # a blind hole: its floor goes too
                floor = [] if h['through'] else [f for f in faces if f.geom_type.name == 'PLANE' and not any(f.is_same(q) for q in h['all_faces'])
                                                 and all(any(e.is_same(k) for k in rim) for e in f.edges())]
                for q in list(h['all_faces']) + floor:
                    out.Append(mine[next(k for k, f in enumerate(faces) if f.is_same(q))].wrapped)
    op = BRepAlgoAPI_Defeaturing(); op.SetShape(solid.wrapped); op.AddFacesToRemove(out); op.Build()
    from build123d import Shape
    got = Shape.cast(op.Shape()).solids() if op.IsDone() else []
    if len(got) != 1 or len(got[0].faces()) >= len(mine):
        raise GaugeError("sheet_metal['after_bend']: those holes could not be left out of the blank; give the part's own flat pattern instead (rule 81)")
    return got[0]


def _walls(h):
    """[(low end, high end)] of each sheet a hole goes through: one drill through two flanges is two holes in the blank."""
    out = []
    for a, b in sorted(h['runs'][min(h['segs'])]):
        if out and a < out[-1][1] + .05:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([a, b])
    out[0][0] = min(out[0][0], h['lo']); out[-1][1] = max(out[-1][1], h['hi'])      # with its counterbores and countersinks
    return out


def bent_sizes(solid):
    """the sizes only bending makes, so the formed part's sheets must give them (rule 80): how far each bent flat reaches from
    its bend, and where it stands. (items, angled). items, for flats and ends square to X, Y or Z: what, at (a point on it),
    along (the bend's direction), any ([(axis, position, point)]: one of them given is enough, a flat has two faces). angled:
    angled.Angled, for the rest: what fixes one of those depends on the other sizes given."""
    import angled
    import feat
    import unfold as U
    faces = [U._Face(f) for f in solid.faces()]
    try:
        t = U._thickness(faces, solid)
    except U.UnfoldError:
        return [], None
    near = {}; out = []; mid = np.array(tuple(solid.bounding_box().center()))
    for i, f in enumerate(faces):
        for e in f.edges:
            near.setdefault(e, []).append(i)
    ax = lambda v: next((k for k, w in feat.AX.items() if abs(abs(v @ w) - 1) < 1e-6), None)
    put = lambda q: out.append(q) if not any(q['what'] == o['what'] and q['turn'] @ o['turn'] > 1 - 1e-6 and np.linalg.norm(q['at'] - o['at']) < 1.5 * t for o in out) else None
    for i, f in enumerate(faces):
        if f.kind != 'PLANE' or f.t is None or abs(f.t - t) > U.TOL:
            continue
        bent = {e: g for e in f.edges for j in near[e] if (g := faces[j]).kind == 'CYLINDER' and abs(g.d @ f.n) < 1e-6}
        if not bent:
            continue
        pts = [(U._v(e.position_at(q)), e) for e in f.edges for q in (0, .5, 1)]
        for e, g in bent.items():
            m = np.cross(f.n, g.d); m /= np.linalg.norm(m); m *= np.sign((U._inside(f) - U._v(e.position_at(.5))) @ m)
            top = max(p @ m for p, _ in pts); end = [(p, q) for p, q in pts if abs(p @ m - top) < 1e-3]
            if any(q in bent for _, q in end):               # it bends on from there: the next flat's place says it
                continue
            p = np.mean([p for p, _ in end], axis=0); k = ax(m)
            if k:
                put(dict(what='end', at=p, turn=m, along=g.d, any=[(k, float(p @ feat.AX[k]), p)]))
        k = ax(f.n)
        if k:
            p = U._inside(f); skins = sorted((p, p - t * f.n), key=lambda q: -abs((q - mid) @ f.n))      # the outside of the part first
            put(dict(what='face', at=p, turn=np.abs(f.n), along=g.d, any=[(k, float(q @ feat.AX[k]), q) for q in skins]))
    return out, angled.Angled(faces, near, t)


def bent_ordinates(sizes, given, V):
    """([(view, 0 across or 1 up, (u, v))], corners): an ordinate for each bent size the sheet does not give yet, in a view where
    it is drawn, first the one that looks along the bend. given(axis, position): does a dimension give it? corners: [(view, end of
    one face, end of the other, where they would meet)] of the bends sized to the sharp corner their two faces would make."""
    import feat
    out = []; items, ang = sizes; corners = []; placed = []
    for q in items:
        if any(given(k, x) for k, x, _ in q['any']):
            continue
        views = _along(V, q['along'])
        hit = next(((vn, i, s, k, x) for vn in views for k, x, p in q['any'] for i, w in enumerate((V[vn].r, V[vn].u)) if abs(abs(w @ feat.AX[k]) - 1) < 1e-6
                    for s in [_drawn_at(V[vn], i, V[vn].uv(p))] if s is not None), None)
        if hit and not any(vn == hit[0] and i == hit[1] and abs(s[i] - hit[2][i]) < .01 for vn, i, s in out):
            out.append(hit[:3])
        if hit:
            placed.append(hit[3:])

    def spot(q):
        for vn in _along(V, q.along):
            v = V[vn]; i = next((i for i, w in enumerate((v.r, v.u)) if abs(abs(w @ feat.AX[q.k]) - 1) < 1e-6), None); p = np.asarray(v.uv(q.p), float)
            if i is None:
                continue
            if abs(np.cross(v.r, v.u) @ q.along) > .999:       # seen along the bend: the point itself
                if all(_on_line(v, v.uv(o)) for o in (q.legs if q.kind == 'meet' else [q.p])):
                    return vn, i, p
            elif q.kind == 'end' and (s := _drawn_at(v, i, p)) is not None:
                return vn, i, s
    for q in ang.plan(lambda k, x: given(k, x) or any(k == a and abs(x - b) <= .03 for a, b in placed), spot) if ang else []:
        vn, i, s = spot(q); out.append((vn, i, s))
        if q.kind == 'meet':
            corners.append((vn, *(np.asarray(V[vn].uv(o), float) for o in (*q.legs, q.p))))
    return out, corners


def _along(V, d):
    """the standard views, the one that looks along d first."""
    return sorted((v for v in ('front', 'top', 'right') if v in V), key=lambda v: abs(np.cross(V[v].r, V[v].u) @ d) < .999)


def _on_line(v, p, near=.05):
    """is page point p on a line the view shows?"""
    from shapely.geometry import LineString, Point
    return any(len(q) > 1 and LineString(np.asarray(q, float)).distance(Point(*p)) < near for q in v.vis)


def _drawn_at(v, i, p, near=.05):
    """the low end of a visible line that runs square to page axis i through p, or None."""
    for q in v.vis:
        q = np.asarray(q, float)
        for a, b in zip(q, q[1:]):
            if abs(a[i] - p[i]) < near and abs(b[i] - p[i]) < near and min(a[1 - i], b[1 - i]) - near <= p[1 - i] <= max(a[1 - i], b[1 - i]) + near and abs(a[1 - i] - b[1 - i]) > near:
                return min((a, b), key=lambda e: e[1 - i])
    return None


def bent_missing(spec, solid, sheets, tol=.03):
    """the bent sizes no formed sheet gives: an entry each for the checks (rule 80). Clear one with spec sizes_ok."""
    if spec.get('sizes_check', True) is False:
        return []
    bb = solid.bounding_box(); lo = dict(X=bb.min.X, Y=bb.min.Y, Z=bb.min.Z); out = []
    given = lambda k, x: any(abs(x - q) <= tol for s in sheets for q in getattr(s, 'size_cover', {}).get(k, [])) or any(str(a).upper() == k and abs(float(c) - x) <= tol for a, c in spec.get('sizes_ok', []))
    items, ang = bent_sizes(solid)
    for q in items:
        if not any(given(k, x) for k, x, _ in q['any']):
            k, x, _ = q['any'][0]; d = dlen(x - lo[k])
            out.append(dict(axis=k, position_mm=round(x, 3), from_low_side=d,
                            text=f"the {'end' if q['what'] == 'end' else 'face'} of a bent flange at {k} = {d} from the low side has no dimension on the formed part"))
    for q in ang.plan(given) if ang else []:
        d = dlen(q.x - lo[q.k]); what = {'end': 'the end of an angled flange', 'top': 'the outside of the bend of an angled flat'}.get(q.kind, 'the bend of an angled flat (its outside faces taken to a sharp corner)')
        out.append(dict(axis=q.k, position_mm=round(q.x, 3), from_low_side=d,
                        text=f"{what} at {q.k} = {d} from the low side has no dimension on the formed part, so its angle and the other sizes do not fix its length"))
    out = [q for i, q in enumerate(out) if q['text'] not in [o['text'] for o in out[:i]]]
    for q in out:
        print(f"WARNING: {spec.get('pn')}: {q['text']} (DRAWING-RULES 80)")
    return out


def flat_tells(callouts, sm):
    """ids of the holes the flat pattern sheet sizes and places: the formed part's sheets don't repeat them (rule 81). Not among
    them: a hole that is not round in the blank (across a bend), one a supplied blank lacks or can't tell from another."""
    flat = load_flat(sm); bb = flat.bounding_box(); own = flat is sm.get('_unfolded')
    marks = [h for h in _flat_holes(max(flat.faces(), key=lambda f: f.center().Z)) if h['round']]; out, miss = set(), set()
    pk = [q for q in pockets(flat) if q['round'] and q['depth'] is not None]; marks = [m for m in marks if not _pocket_at(pk, m['c'], True)]
    for c in callouts:
        alike = [q for q in callouts if abs(q['d'] - c['d']) < .02 and q.get('blind') == c.get('blind')]
        if c.get('blind'):                                 # a blind hole: the pocket in the blank, on either face (rule 81b)
            ok = (c['xy'] and _pocket_at(pk, (bb.min.X + c['xy'][0], bb.min.Y + c['xy'][1]), not c['far'])) if own else (
                len({q['text'] for q in alike}) == 1 and sum(abs(q['d'] - c['d']) < .02 for q in pk) >= len(alike))
        elif own:
            ok = c['xy'] and any(math.dist(m['c'], (bb.min.X + c['xy'][0], bb.min.Y + c['xy'][1])) < .05 for m in marks)
        else:
            ok = (len({q['text'] for q in alike}) == 1 and not (c['steps'] and (not sm.get('_flat_side') or not c['xy']))
                  and (c['steps'] or sum(abs(m['d'] - c['d']) < .02 for m in marks) >= len(alike)))
        if ok and not c['see']:
            out.add(c['hole']['id'])
        else:
            miss.add(c['hole']['id'])
    return out - miss


def cutouts_told(specs, sm):
    """the slots and cut-outs the flat pattern sizes and places (rule 81a): sm['_cuts'] (cutouts.Told, or None), the words typed on
    them on the formed views, sm['_cut_words'] [(cut, text)], and sm['_cut_moved'], the notes that moved with them."""
    import cutouts
    flat = load_flat(sm); cuts = sm['_cuts'] = cutouts.told(sm, flat); notes = typed_sizes(specs)
    words, left = cutouts.typed(cuts, notes, flat is sm.get('_unfolded')) if cuts else ({}, [])
    sm['_cut_words'] = [(c, words[id(c)]) for c in cuts.cuts if id(c) in words] if cuts else []
    sm['_cut_moved'] = {(id(c), q['text']) for q in notes if cuts and q not in left and cutouts.SIZED.search(q['text']) and (c := cuts.find(q['at']))}
    sm['_flat_slots'] = [] if cuts else [c.sizes[:2] for c in cutouts.of(cutouts.top(flat)) if c.kind == 'slot']      # no model to match them with: by size
    for q in left:
        dwg.warned('81a', f"{q['text']!r} on a formed view does not say which cutouts it is for, so the flat pattern gives the model's own size")


def formed_callouts(spec, proc, sm, typed):
    """the callout of each through hole, for the flat pattern (rule 81): one hole, one callout. typed: typed_sizes().
    [{'xy': its place on the model's own blank or None, 'd', 'text' (no count), 'own': worded by hand, 'thread', 'steps'}].
    Counterbores and countersinks are worded from the side the flat pattern shows. A note or hole table row the user put on a
    hole counts too, and 'see': True marks holes whose note does not say which of them it is for."""

    import feat
    import part as _P
    import auxview
    if not spec.get('file'):
        return []
    solid = _P._load_solid(dict(spec)); r = sm.get('_model'); back = sm.get('_flat_side') == 'opposite'
    text = {k: v for k, v in (spec.get('hole_text') or {}).items() if v != 'skip'}
    sp = dict(spec, hole_text=text, sheet_metal=None, _blank=True); sp.pop('hole_view', None)
    same = lambda p: np.asarray(p, float)
    todo = [(solid, same, [h for h in feat.analyze(solid)[0] if h['axis']], sp, None)]
    todo += [(f.solid, f.back, hs, dict(sp, hole_text={('Z', k[1]): t for k, t in text.items() if k[0] == 'ANGLED'}), {h['id'] for h in hs})
             for f, hs in auxview.holes(solid)]
    out = []; late = sm.get('_after') or set(); todo = [(b, w, [h for h in q if h['id'] not in late], s, o) for b, w, q, s, o in todo]
    for body, world, hs, s, only in todo:
        near, at = {}, {}
        for h in hs:
            for lo, top in _walls(h):
                xy = None
                for hi in (True, False):
                    xy = r.at(world(h['base'] + (top if hi else lo) * h['d']), world(h['d'])) if r else None
                    if xy:
                        near[h['id']] = hi != back; break
                at.setdefault(h['id'], []).append(xy)
        for (_, t), ii in _P.hole_callouts(body, proc, s, only=only, near=near, world=world)[0].items():
            for i in ii:
                h = i['hole']
                if h['through'] and h['id'] not in late:
                    walls = at[h['id']]                   # which wall of two a counterbore is in can't be said on the blank
                    out += [dict(xy=xy, d=2 * min(h['segs']), text=t, own=i['own'], thread=i['thread'], steps=i['steps'],
                                 see=len(walls) > 1 and i['steps'], hole=h, back=world) for xy in walls]
                elif not h['through'] and h['id'] not in late and r:      # a blind hole: a pocket in the blank, in the face it is cut from (rule 81b)
                    e = h['hi'] if h['open_hi'] else h['lo']; p = h['base'] + e * h['d']; d = world(h['d'])
                    xy = r.at(world(p), d); far = xy is None
                    if far:                                # cut from the face the blank does not show: its place, through the sheet
                        xy = r.at(world(p + (-1 if h['open_hi'] else 1) * r.t_mm * h['d']), d)
                    if xy:
                        out.append(dict(xy=xy, d=2 * min(h['segs']), text=t, own=i['own'], thread=i['thread'], steps=i['steps'], see=False,
                                        hole=h, back=world, blind=True, far=far != back))
    for rec in typed:
        t = rec['text']
        if not re.search(r'⌀\s*[\d.]|\bM\d|\d-\d+\s*UN', t):
            continue
        for c in out:
            h, d = c['hole'], c['back'](c['hole']['d']); q = np.asarray(rec['at'], float) - c['back'](h['base'])
            if np.linalg.norm(q - (q @ d) * d) <= 1.6 * max(h['segs']) and h['lo'] - .2 <= q @ d <= h['hi'] + .2:
                n = re.match(r'(\d+)X\s+', t); say = dict(text=t[n.end():] if n else t, own='⌀' in t, thread='⌀' not in t, steps=False)
                alike = [e for e in out if abs(e['d'] - c['d']) < .02]; n = int(n.group(1)) if n else 1
                for e in alike if n > 1 else [e for e in out if e['hole'] is h]:
                    e.update(say if n in (1, len(alike), len({q['hole']['id'] for q in alike})) else dict(see=True))
                break
    return out


def _outline(wire):
    """(x, y) points round a wire: every corner exactly, curves in 0.1 mm steps. Even steps alone cut a sharp corner by up
    to .05 mm, which showed in the distances printed (and accepted, rule 99)."""
    runs = []
    for e in wire.edges():
        k = 1 if e.geom_type.name == 'LINE' else max(8, int(e.length / 0.1))
        runs.append([(v.X, v.Y) for v in e.positions([i / k for i in range(k + 1)])])
    pts = runs.pop(0); near = lambda a, b: math.dist(a, b)
    while runs:                                     # chain the edges end to end, whatever their order and direction
        i, r = min(((i, r) for i, q in enumerate(runs) for r in (q, q[::-1])), key=lambda c: near(pts[-1], c[1][0]))
        if near(pts[-1], r[0]) > 1e-3:
            raise GaugeError('the flat pattern outline is not one closed loop')
        pts += r[1:]; runs.pop(i)
    return pts


RELIEF_PAST_IN = .020          # relief runs at least this far past the bend zone (rule 86)


def _relief_problems(blank, b, p0, p1, d, n, ba, t, r):
    """rule 86: where a bend line ends with flat material beside it, the blank needs a relief at least t + R wide that
    clears the bend zone (BA wide) by RELIEF_PAST_IN on both sides. Samples points past each end of the bend line:
    any point still inside the blank is metal that would tear or bulge. A slit narrower than that parts the metal but is
    not a relief: it is reported as a slit. `value` and `reach` say how wide it is and how far it runs past the bend zone
    (minus: it ends inside the zone), so an accepted relief (rule 99) that later gets worse no longer matches."""
    from shapely.geometry import Point as SPoint, LineString as SLine

    def size(E, u, far):
        # the free run beside the bend's end, then the shortest free run from there along both sides of the bend line
        run = SLine([tuple(E), tuple(E + u * far)]).difference(blank)
        run = min(getattr(run, 'geoms', [run]), key=lambda s: s.distance(SPoint(*E)))
        a0 = 0 if run.is_empty else run.distance(SPoint(*E)); w = run.length; reach = half
        for a in (a0 + w / 2, a0 + .98 * w):
            for sg in (1, -1):
                q = E + u * a; hit = SLine([tuple(q), tuple(q + sg * n * half)]).intersection(blank)
                if not hit.is_empty:
                    reach = min(reach, hit.distance(SPoint(*q)))
        return dict(value=round(w / IN, 9), reach=round((reach - ba / 2) / IN, 9))
    out = []; w_min = t + r; half = ba / 2 + RELIEF_PAST_IN * IN
    side = lambda u: ('RIGHT' if u[0] > 0 else 'LEFT') if abs(u[0]) >= abs(u[1]) else ('TOP' if u[1] > 0 else 'BOTTOM')
    for E, u in ((p0, -d), (p1, d)):
        end = side(u).lower() + ' end'
        if blank.contains(SPoint(*(E + u * t / 2))):
            gap = SLine([tuple(E), tuple(E + u * t / 2)]).difference(blank).length      # 0: solid metal beside the bend
            slit = gap > .05
            out.append(dict(what=f"slit at {b['id']} {end} is too narrow for a bend relief" if slit else f"no bend relief at {b['id']} {end}",
                            where=_xy(E), min=round(w_min / IN, 9), past=RELIEF_PAST_IN,
                            **(size(E, u, t / 2) if slit else dict(value=None))))
            continue
        pts = [E + u * a + n * sv for a in (t / 2, 0.98 * w_min) for sv in np.linspace(-half, half, 9)]
        if any(blank.contains(SPoint(*q)) for q in pts):
            out.append(dict(what=f"bend relief at {b['id']} {end} too narrow or too short",
                            where=_xy(E), min=round(w_min / IN, 9), past=RELIEF_PAST_IN, **size(E, u, w_min)))
    return out


def _xy(p):
    return [round(float(p[0]), 2), round(float(p[1]), 2)]


# ---------------------------------------------------------------- flat-pattern sheet
VALUE_PITCH = 1.6          # place values of a flat pattern stand at least this many text heights apart: all on two sides, they bunch (rule 62a)


def bend_style(units=None):
    """bend lines: thin dashed, on inch and metric sheets alike (the owner, 2027-01-01: "Bend lines must be dashed"; rule 82)."""
    return 'bend'


def table(sh, x0, ytop, cols, header, rows, title=None, h=2.2, rh=4.6, reads='down', row_at=None):
    """grid table with an optional title row; cols are widths (mm). Returns the bottom y. reads 'up': the same box, the
    title row still on top, under it the rows turned around: headings at the bottom, the first row just above them.
    row_at: a dict that gets each row's box by its first cell."""
    i0_ = len(sh.items)
    W = sum(cols); y = ytop
    bands = [('head', header)] + [('row', r) for r in rows]
    if reads == 'up':
        bands.reverse()
    bands = ([('title', None)] if title else []) + bands
    xs = np.cumsum([x0] + list(cols))
    grid = []
    for kind, r in bands:
        if kind == 'title':
            sh.pl([(x0, y), (x0 + W, y), (x0 + W, y - rh), (x0, y - rh)], 'tb', closed=True)
            sh.txt(x0 + W / 2, y - rh / 2, title, h=2.4, bold=True); y -= rh
            continue
        sh.pl([(x0, y), (x0 + W, y), (x0 + W, y - rh), (x0, y - rh)], 'thin', closed=True)
        for k, c in enumerate(r):
            hh = h if kind == 'row' else 1.9
            hh = min(hh, hh * (cols[k] - 1.5) / max(1e-9, _tw(str(c), hh)))
            sh.txt((xs[k] + xs[k + 1]) / 2, y - rh / 2, c, h=hh, bold=(kind == 'head' or k == 0))
        if kind == 'row' and row_at is not None:
            row_at[str(r[0])] = (x0, y - rh, x0 + W, y)
        grid += [y, y - rh]; y -= rh
    for a in xs[1:-1]:
        sh.line((a, max(grid)), (a, min(grid)), 'thin')
    sh.pl([(x0, ytop), (x0 + W, ytop), (x0 + W, y), (x0, y)], 'tb', closed=True)
    sh.rects.append((x0, y, x0 + W, ytop)); sh.tables.append((x0, y, x0 + W, ytop)); sh.table_items.append(((x0, y, x0 + W, ytop), i0_, len(sh.items)))
    return y


BEND_COLS = (12, 19, 13, 17, 22, 23)


def direction_lines(bends, side_known=True, top_sheet=1):
    """what the bend table says about UP and DOWN. They are read from the side the flat pattern shows, so while nobody knows
    which side that is, or a bend came with no direction, the sheet sends the shop to the formed views (rules 80, 83)."""
    no = [b['id'] for b in bends if not side_known or not b.get('dir')]
    out = ['UP = TOWARD VIEWER.'] if len(no) < len(bends) or not bends else []
    if no:
        out.append(f"{'DIRECTIONS' if len(no) == len(bends) else '- ='} NOT CONFIRMED. BEND AS SHOWN ON SHEET {top_sheet}.")
    return out


def bend_radius(v):
    """'R.071', 'R2.0': a bend's inside radius as modeled; one with no exact number keeps 3 places in inches, 2 in mm (rule 83)."""
    return 'R' + dlen(v, kind='radius', least=2 if units_key(dwg.UNITS) == 'mm' else 3)


def bend_len(v):
    """a bend allowance or deduction, .071 or 1.80: worked out here, not modeled. A shop works the blank out from these; they
    are not sizes to inspect, so no tolerance row goes with them (rules 50a, 83)."""
    return dlen(v, least=2 if units_key(dwg.UNITS) == 'mm' else 3, worked_out=True)


NOT_READ = 'NOT READ'


def bend_table(sh, x0, ytop, bends, g, r_mm, order=None, side_known=True, top_sheet=1):
    """BEND | DIRECTION | ANGLE | INSIDE R | BEND ALLOW. | BEND DEDUCT. (rule 83), then the UP / order line. K is an engineering
    value and is not on the drawing; the check report has it (83b). A direction
    nobody can back up prints '-'; so do the allowance and deduction of a bend whose radius was not read (rule 78)."""
    rows = []
    for b in bends:
        a = float(b['angle']); r = b.get('r', r_mm)          # the model's angle; never assumed (rule 78)
        with dwg.placed(view='bend table', name=b['id']):
            ang, rad = dwg.dang(a), NOT_READ if r is None else bend_radius(r)
        rows.append([b['id'], b.get('dir') or '-' if side_known else '-', ang, rad,
                     '-' if r is None else bend_len(bend_allowance(a, r, g['t_mm'], g['k'])),
                     '-' if r is None or a >= 180 else bend_len(bend_deduction(a, r, g['t_mm'], g['k']))])     # a hem has no mold line corner
    y = table(sh, x0, ytop, BEND_COLS, ['BEND', 'DIRECTION', 'ANGLE', 'INSIDE R', 'BEND ALLOW.', 'BEND DEDUCT.'],
              rows, title='BEND TABLE')
    lines = direction_lines(bends, side_known, top_sheet)
    if order and lines[0].startswith('UP'):
        lines[0] += f" BEND ORDER: {order}."
    elif order:
        lines.append(f"BEND ORDER: {order}.")
    lines += slant_lines(bends)
    for i, line in enumerate(lines):
        sh.txt(x0, y - 3 - 3.6 * i, line, h=2.2, ha='left', va='top')
    return y - 6 - 3.6 * (len(lines) - 1)


def grain_arrow(sh, x, y, axis='x'):
    L = 30
    a, b = ((x, y), (x + L, y)) if axis == 'x' else ((x, y), (x, y + L))
    sh.line(a, b, 'thin'); sh.arrow(b, a); sh.arrow(a, b)
    tx = (b[0] + 3, y) if axis == 'x' else (x + 3, y + L / 2)
    sh.txt(*tx, 'GRAIN (ROLLING DIRECTION)', h=2.3, ha='left')


def sheets_text(nos):
    """'SHEET 1', 'SHEETS 1 AND 2', 'SHEETS 1, 2 AND 4'."""
    nos = [str(n) for n in nos or [1]]
    return f"SHEET {nos[0]}" if len(nos) == 1 else f"SHEETS {', '.join(nos[:-1])} AND {nos[-1]}"


def bend_ordinates(bends, x0=0.0, y0=0.0):
    """([(across, name), ...], [(up, name), ...]) of the bend lines from the blank's 0,0 at (x0, y0), named (rules 51, 81):
    a square line once by its tag (B1); a slanted one by both of its ends, B3 LEFT and B3 RIGHT. The names are for the check
    report and for sizes typed by name, never printed (rule 51): the bend's tag stands on its line. Bends at one place share a line."""
    out = ([], [])
    for b in bends:
        ax = _bend_axis(b)
        ends = [('', b['p0'])] if ax else [(f' {e}', p) for e, p in zip(('LEFT', 'RIGHT'), sorted((b['p0'], b['p1']), key=lambda p: p[0]))]
        for k, o in ((0, x0), (1, y0)):
            if ax != 'xy'[k]:                       # a line along x is placed only up the sheet, one along y only across
                out[k].extend((float(p[k] - o), b['id'] + e) for e, p in ends)     # not rounded: dlen does it once
    got = []
    for rows in out:
        m = []
        for v, n in sorted(rows, key=lambda r: r[0]):
            if m and abs(v - m[-1][0]) <= .05:
                m[-1][1].append(n)
            else:
                m.append((v, [n]))
        got.append([(v, ', '.join(ns)) for v, ns in m])
    return tuple(got)


def flat_ordinates(face, bb, bends, V, s, across=None, points=()):
    """the ordinates of a blank (rules 62a, 81, 81a): ([across], [up]), each a list of {'v': the place from 0,0; 'text'; 'q': where on
    the other axis its line starts, from 0,0; 'centre': it starts on a centre mark; 'far': its value goes above (across) or
    right (up) instead of below or left; 'n': how many features share the place (the outline is one, a slot or cut-out is one)}. A line
    stops at the first feature it places, the one nearest its value; the value prints the count for the rest (rule 62b). Every place goes below or left, beside the 0,0 corner,
    bend lines too (the owner, 2027-01-01: "All position dims should be on the same side of the view where possible"); only a place whose line would there run through another
    feature's opening, and through fewer on the other side, goes above or right. V: the blank's view at scale s. across: Unfolded.across for a blank unfolded here: a place
    that depends on a bend is worked out, so it prints the normal decimals (rule 50a). points: [(blank XY, what)] to place as well
    (the lines under engraved texts, rule 50d)."""
    from shapely.geometry import LineString as SLine
    import cutouts
    low = np.array([bb.min.X, bb.min.Y]); size = np.array([bb.size.X, bb.size.Y]); cuts = cutouts.of(face); holes = _flat_holes(face)
    open_ = [(id(c), _poly_from(c.poly.exterior.coords, low)) for c in cuts] + [(i, _poly_from(h['poly'].exterior.coords, low)) for i, h in enumerate(holes) if h['round']]
    out = []
    for k in (0, 1):
        spots = [(float(xy[k] - low[k]), float(xy[1 - k] - low[1 - k]), False, 'edge') for v in face.outer_wire().vertices() for xy in [(v.X, v.Y)]]
        spots += [(p - low[k], q - low[1 - k], m, id(c)) for c in cuts for p, q, m in c.anchors(k)]
        spots += [(h['c'][k] - low[k], h['c'][1 - k] - low[1 - k], True, i) for i, h in enumerate(holes) if h['round'] and not any(h['poly'].centroid.distance(c.poly.centroid) < .05 for c in cuts)]
        spots += [(float(q[k] - low[k]), float(q[1 - k] - low[1 - k]), False, n) for q, n in points]
        bent = [sp[0] for sp in spots if across and across((sp[0], sp[1]) if k == 0 else (sp[1], sp[0]))[k]]
        say = lambda v: dwg.size_at('flat pattern', 'XY'[k], v, exact=not any(abs(v - q) <= .05 for q in bent))
        rows = []                                              # [place, text, its spots]
        for sp in sorted(spots):
            t = say(sp[0])
            if rows and (sp[0] - rows[-1][0] <= .05 or float(t) == float(rows[-1][1])):      # a number printed twice only makes the shop look for the difference
                rows[-1][2].append(sp)
            else:
                rows.append([sp[0], t, [sp]])

        def crossed(v, own, q, far):
            """how many openings of other features a line at v from q to that side runs through."""
            end = size[1 - k] + 1 if far else -1.0; g = SLine([(v, q), (v, end)] if k == 0 else [(q, v), (end, v)])
            return sum(1 for i, o in open_ if i not in own and o.buffer(.3 / s).intersection(g).length * s > .5)
        got = []
        for v, t, sp in rows:
            qs = sorted((q, m) for _, q, m, _ in sp); own = {i for *_, i in sp}; edge = v <= .05 or v >= size[k] - .05
            (qa, ma), (qb, mb) = (qs[0], qs[0]) if edge else (qs[0], qs[-1])      # where its line stops, at the first feature: for below / left, for above / right
            far = not edge and crossed(v, own, qb, True) < crossed(v, own, qa, False)
            got.append(dict(v=v, text=t, bent=any(abs(v - q) <= .05 for q in bent), q=qb if far else qa, centre=mb if far else ma, far=int(far), n=1 if edge else len(own)))
        for v, n in bend_ordinates(bends, *low)[k]:            # bend lines: below and left, with every other place
            q = min(float(p[1 - k] - low[1 - k]) for b in bends for p in (b['p0'], b['p1']) if abs(p[k] - low[k] - v) <= .06)
            got.append(dict(v=v, text=f"{dwg.size_at('flat pattern', 'XY'[k], v, n, exact=not across)}", q=q, centre=False, far=0, n=1))
        out.append(got)
    return out


def _poly_from(pts, low):
    """a shape in the blank, from its 0,0."""
    from shapely.geometry import Polygon
    return Polygon([(p[0] - low[0], p[1] - low[1]) for p in pts]).buffer(0)


def slant_lines(bends):
    """what the bend table says about bend lines that run at an angle: a reference angle, because their ends place them."""
    by = {}
    for b in bends:
        if b.get('p0') is not None and _bend_axis(b) is None:
            dx, dy = abs(b['p1'][0] - b['p0'][0]), abs(b['p1'][1] - b['p0'][1])
            by.setdefault(f"{round(math.degrees(math.atan2(dy, dx)), 1):g}°", []).append(b['id'])
    return [f"{', '.join(ids)} LINE{'S RUN' if len(ids) > 1 else ' RUNS'} ({a}) FROM HORIZONTAL; ITS END LOCATIONS GOVERN.".replace(
        'ITS', 'THEIR' if len(ids) > 1 else 'ITS') for a, ids in by.items()]


def origin_on_part(face, bb):
    """None when the blank's bottom-left 0,0 is on the metal; else {'x': where the metal starts along the bottom edge, 'y':
    along the left edge, 'corner': the nearest square-cut corner (x, y) a shop can zero on, or None}, from 0,0 (rule 81)."""
    pts = [(x - bb.min.X, y - bb.min.Y) for x, y in _outline(face.outer_wire())]
    if min(math.hypot(*p) for p in pts) <= .05:
        return None
    lines = [e for e in face.outer_wire().edges() if e.geom_type.name == 'LINE']
    at = [(v.X - bb.min.X, v.Y - bb.min.Y) for e in lines for v in e.vertices()]; key = lambda p: (round(p[0], 2), round(p[1], 2))
    ends = Counter(map(key, at)); full = {key(p): p for p in at}
    corners = [full[k] for k, n in ends.items() if n == 2]
    return dict(x=min(p[0] for p in pts if p[1] <= .02), y=min(p[1] for p in pts if p[0] <= .02),
                corner=min(corners, key=lambda p: (round(math.hypot(*p), 2), p)) if corners else None)


def flat_pattern_sheet(sh, flat, bends, g, r_mm, info, sheet_no, n_sheets, sm, units=None, formed=(1,), top_sheet=1,
                       callouts=(), callout_sheet=1):
    """the FLAT PATTERN sheet (rules 80-85): blank view with ordinates from its bottom-left 0,0, bend lines tagged
    B1..., hole callouts by size, bend table, notes, a grain arrow when the engineer set one; sm = the spec's sheet_metal dict. formed: the sheets that
    carry the formed part's sizes; top_sheet: the sheet with the top view;
    callouts: formed_callouts(), so a hole reads the same on both sheets (rule 81), and callout_sheet the sheet they are on.
    Returns a dict for the check report."""
    bb = flat.bounding_box()
    W, H = bb.size.X, bb.size.Y
    room = min(200 / max(W, 1), 120 / max(H, 1)); s = sm.get('flat_scale') or pick_scale(room)
    frame(sh, dict(info, scale=scale_str(s)), sheet_no, n_sheets)      # its SCALE box is for this sheet's own view (rule 98)
    V = View(flat, 'top', s); across = sm['_model'].across if flat is sm.get('_unfolded') and sm.get('_model') else None
    import cutouts
    import part as _P
    face = cutouts.top(flat); texts = flat_texts(sm, flat); sm['_flat_texts'] = [t['text'] for t in texts]
    if texts:                                             # the letters are given by one note each: never sized or placed as cut-outs (rule 50d)
        import feat
        from build123d import Face
        mine = lambda w: any(t['area'].contains(_spt((w.center().X, w.center().Y))) for t in texts if t['near'])
        face = Face(face.outer_wire(), [w for w in face.inner_wires() if not mine(w)]); feat.TEXT.append((flat, [(np.array([*t['area'].bounds[:2], -1.]), np.array([*t['area'].bounds[2:], bb.max.Z + 1.])) for t in texts]))
    plan = flat_ordinates(face, bb, bends, V, s, across, [(q, 'text ' + t['text']) for t in texts if t['near'] for q in t['ends']])
    top_h, right_w = (max([_tw(r['text'], 2.4) for r in plan[k] if r['far']] or [0]) for k in (0, 1))      # how far the text above and right reaches
    head = max(28, 10 + top_h + 4)                        # the title goes over the ordinates above the blank, and stays inside the frame
    off0 = origin_on_part(face, bb); zero = '0,0 (OFF PART)' if off0 else '0,0'
    left_w = max(_tw(zero, 2.2) - 12, *(_tw(r['text'], 2.4) for r in plan[1] if not r['far']))      # the text on the left stays inside the frame
    cx, cy = sm.get('flat_at', (max(30 + 100, dwg.FRAME_M + left_w + 16 + W * s / 2), min(160, PH - dwg.FRAME_M - 8 - head - H * s / 2)))
    V.place(cx, cy); V.draw(sh); dwg.scales.note(sh, 'FLAT PATTERN', s, [V.bbox()], room)
    x0, y0, x1, y1 = V.bbox()
    P = lambda X, Y: V.P((X, Y, bb.max.Z))
    org = P(bb.min.X, bb.min.Y)
    ty = y1 + head
    sh.txt((x0 + x1) / 2, ty + 5, 'FLAT PATTERN', h=3.8, bold=True)
    seen = sm.get('_flat_side')                           # None: nobody can tell, so nothing on the sheet says it (rule 80)
    sub = 'BLANK ' + ' x '.join(dwg.size_at('flat pattern', 'XY'[k], v, 'blank', exact=not plan[k][-1 - len(bend_ordinates(bends)[k])]['bent']) for k, v in ((0, W), (1, H)))
    if seen:
        sub += f"  ({'OPPOSITE SIDE TO' if seen == 'opposite' else 'SAME SIDE AS'} TOP VIEW, SHEET {top_sheet})"
    sh.txt((x0 + x1) / 2, ty, sub, h=2.4); title_y = ty
    sty = bend_style(units)
    for b in bends:
        p, q = P(*b['p0']), P(*b['p1'])
        d = (q - p) / max(np.linalg.norm(q - p), 1e-9)
        sh.line(p - d * 4, q + d * 4, sty)
    # holes: centre marks, one callout per size
    cuts = cutouts.of(face); low = np.array([bb.min.X, bb.min.Y]); on = lambda p: P(*p)
    marks = circle_marks(flat, V); ends = [on(q.c) for c in cuts for q in c.segs if q.kind == 'arc']
    marks = [m for m in marks if not any(np.linalg.norm(m[0] - e) < .05 for e in ends)]      # a cut-out's marks are its own
    marks += [(on(c.mark), c.d * s / 2, 'hole') for c in cuts if c.kind == 'round']; cuts = [c for c in cuts if c.kind != 'round']
    for c in cuts:
        if c.ends:
            dwg.slot_marks(sh, *map(on, c.ends), c.segs[[q.kind for q in c.segs].index('arc')].r * s); continue
        for q, r in [(c.mark, min(c.poly.exterior.distance(_spt(c.mark)), 99))] if c.mark is not None else c.centers:
            centermark(sh, on(q), r * s, arc=True)
        for a, b in c.meet:                                # a rounded corner's sharp point, which its sizes are to
            sh.line(on(a), on(b), 'dim')
    for pc, rp, kind in marks:
        centermark(sh, pc, rp, arc=(kind != 'hole'))
    groups = {}; own_blank = flat is sm.get('_unfolded'); see = set()
    pk = [q for q in pockets(flat) if not any(t['near'] == q['near'] and t['area'].contains(_spt(q['c'])) for t in texts)]; unsized = [q for q in pk if q['depth'] is None]      # blind holes and pockets, of either face (rule 81b)
    words_of = lambda q, d=None: _pocket_words(q, d or q['d'], callouts, own_blank, low)
    behind = [q for q in pk if not q['near']]; other = None; of_at = None; of_box = None; far_text = [t for t in texts if not t['near']]
    if behind or far_text:                                                # cut from the face this view does not show: a projected view of that face (rule 81b)
        draw = lambda sheet, at, **kw: other_face(sheet, flat, bends, s, at, behind, words_of, units, across, zero, texts=far_text, **kw)
        want = sm.get('other_face_sheet'); of_at = sm.get('other_face_at'); here = want in (None, sheet_no)
        if isinstance(want, int) and not here and not of_at:
            dwg.warned('81b', f"sheet_metal 'other_face_sheet': {want} needs 'other_face_at', the place of the view on that sheet, so the view goes on a sheet of its own"); want = 'own'
        if here:
            bx = _drawn_box(draw)                          # the room it takes, from its middle
            if not of_at and x1 + 12 + right_w + 2 - bx[0] + bx[2] <= PW - dwg.FRAME_M - 1 and (y0 + y1) / 2 + bx[1] >= 68 and (y0 + y1) / 2 + bx[3] <= PH - dwg.FRAME_M - 1:
                of_at = (float(x1 + 12 + right_w + 2 - bx[0]), float((y0 + y1) / 2))      # in line with the flat pattern, right of it
            if of_at:
                of_box = _sbox(of_at[0] + bx[0], of_at[1] + bx[1], of_at[0] + bx[2], of_at[1] + bx[3])
    deep = {}                                               # the pockets among the cut-outs: their depth, where a through one says THRU
    for c in cuts:
        if q := next((q for q in pk if q['near'] and q['poly'].centroid.distance(c.poly.centroid) < .05 and abs(q['poly'].area - c.poly.area) < .05 * c.poly.area), None):
            deep[id(c)] = end = _deep(q)
            c.text = c.text.replace('CUTOUT THRU', f'POCKET {end}'.strip()).replace('THRU', end).strip()
            if c.dims:
                c.dims = (c.dims[0].replace('THRU', end).strip(), c.dims[1])

    def say(pc, d):
        """the callout of one hole: its size, and all the formed part's sheets say about it (rule 81)."""
        if q := next((q for q in pk if q['near'] and math.dist(P(*q['c']), pc) < .05), None):
            return words_of(q, d)                          # a blind hole: its size and depth, never THRU
        alike = [c for c in callouts if abs(c['d'] - d) < .02 and not c.get('blind')]
        c = next((c for c in alike if own_blank and c['xy'] and math.dist(P(bb.min.X + c['xy'][0], bb.min.Y + c['xy'][1]), pc) < .05), None)
        if c is None and alike:                           # a supplied blank, or a hole in a bend: told by size alone
            c = alike[0]
            if len({q['text'] for q in alike}) > 1 or (c['steps'] and (not seen or not c['xy'])):
                c = dict(c, see=True)
        with dwg.placed(view='flat pattern', at=_P.on_axis(c['hole'], c['back']) if c else lambda p: False):
            first = f"⌀{dlen(d, kind='diameter')} THRU"
        if c is None:
            return first
        if c['see']:
            see.add(dlen(d)); return f"{first}, SEE SHEET {callout_sheet}"
        if c['own']:
            return c['text']
        return '\n'.join([first] + c['text'].split('\n')[0 if c['thread'] else 1:])      # tapped: the size to cut, then the thread
    for pc, rp, kind in marks:
        if kind == 'hole':
            d = float(rp * 2 / s); t = say(pc, d)
            groups.setdefault(next((k for k in groups if k[1] == t and abs(k[0] - d) < 1e-3), (d, t)), []).append(pc)
    said = []; taken = []; leads = []; ring = [tuple(P(v.X, v.Y)) for v in _blank_ring(flat)]; cut = list(zip(ring, ring[1:] + ring[:1]))
    lines_ = [(P(*b['p0']), P(*b['p1'])) for b in bends]; dots = [(pc, rp) for pc, rp, kd in marks if kd == 'hole'] + [(on(q), 2.5) for c in cuts for q in [q for q, _ in c.centers] + (c.ends or [])]      # and the centre marks of arcs
    rows = [[dict(r, pt=org + np.array([r['v'], r['q']] if k == 0 else [r['q'], r['v']]) * s) for r in plan[k]] for k in (0, 1)]
    wide = lambda r: _tw(dwg.counted(r['n'], r['text']), 2.4)      # a value as it prints, its count included (62b)
    ords = [((r['pt'][0], y1), (r['pt'][0], y1 + 10 + wide(r))) for r in rows[0] if r['far']] + [((x1, r['pt'][1]), (x1 + 12 + wide(r), r['pt'][1])) for r in rows[1] if r['far']]
    runs = [(tuple(r['pt']), (r['pt'][0], y1 if r['far'] else y0) if k == 0 else (x1 if r['far'] else x0, r['pt'][1])) for k in (0, 1) for r in rows[k]]      # the ordinates' lines over the blank
    openings = [_page_poly(q, on) for q in [c.poly for c in cuts] + [g for t in texts if t['near'] for g in t['letters']]]
    tx, ty = sm.get('bend_table_at', (max(262, x1 + 12 + right_w + 5), 228))
    if of_box is not None and bends and 'bend_table_at' not in sm:      # the bend table stands where that view goes: under the view, else the view takes a sheet of its own
        tb = _drawn_box(lambda sheet, at: bend_table(sheet, at[0], at[1], bends, g, r_mm, sm.get('order'), bool(seen), top_sheet), 0.)
        if of_box.intersects(_sbox(tx + tb[0] - 2, ty + tb[1] - 2, tx + tb[2] + 2, ty + tb[3] + 2)):
            b_ = of_box.bounds; tx2, ty2 = min(max(262., b_[0] + 6), PW - dwg.FRAME_M - 3 - tb[2]), b_[1] - 1 - tb[3]
            if ty2 + tb[1] >= dwg.FRAME_M + dwg.CONT_H + dwg.KEEP_GAP + 1 and tx2 >= 150:
                tx, ty = tx2, ty2
            elif not sm.get('other_face_at'):
                of_at = of_box = None
    if (behind or far_text) and here and not of_at and want == sheet_no:
        dwg.warned('81b', f"the view of the blank's other face has no room on sheet {sheet_no}, so it goes on a sheet of its own: say where with sheet_metal 'other_face_at'")
    if of_box is not None:
        taken.append(of_box)
    yb = bend_table(sh, tx, ty, bends, g, r_mm, sm.get('order'), bool(seen), top_sheet)
    half = max(_tw(sub, 2.4), 40) / 2 + 2; taken.append(_sbox((x0 + x1) / 2 - half, title_y - 2, (x0 + x1) / 2 + half, title_y + 10))      # the title
    if bends:
        taken.append(_sbox(tx - 1, yb, dwg.PW, ty + 3))

    bands = []; keep = [_sbox(x0 - 4 - _tw(zero, 2.2), y0 - 7, x0 - 2, y0 - 2)]      # what is drawn after the callouts and stands off the blank: the 0,0 text, the ordinates' values and lines, the bend tags, the grain arrow
    for k, at in ((0, (y0 - 12, y1 + 10)), (1, (x0 - 12, x1 + 12))):
        for far in (0, 1):
            last = -1e9; sg = 1 if far else -1; edge = ((y0, y1), (x0, x1))[k][far]
            if ends := [at[far] + sg * (wide(r_) + 3) for r_ in rows[k] if r_['far'] == far]:      # the strip its values stand in: a callout rather stands clear of it
                strip = (min(edge, *ends), max(edge, *ends)); bands.append(_sbox(x0, strip[0], x1, strip[1]) if k == 0 else _sbox(strip[0], y0, strip[1], y1))
            for r_ in sorted((r_ for r_ in rows[k] if r_['far'] == far), key=lambda r_: r_['pt'][k]):
                c = r_['pt'][k]; pos = max(c, last + 2.4 * VALUE_PITCH); last = pos; e = at[far] + sg * (wide(r_) + 1)
                room_ = [_sbox(pos - 3, min(at[far], e), pos + 3, max(at[far], e + sg)), _sline((c, edge), (c, at[far] - sg * 3)).buffer(1.5), _sline((c, at[far] - sg * 3), (pos, at[far])).buffer(1.5)]
                keep += room_ if k == 0 else [_flip(q) for q in room_]
    for b in bends:
        p, q = sorted((P(*b['p0']), P(*b['p1'])), key=lambda z: (round(z[0], 3), round(z[1], 3))); w = _tw(b['id'], 2.6, True)
        keep.append(_sbox(q[0] + 4, q[1] - 5, q[0] + 7 + w, q[1] + 5) if abs(q[0] - p[0]) > abs(q[1] - p[1]) else _sbox(q[0] - w / 2 - 4, q[1] + 4, q[0] + w / 2 + 4, q[1] + 10))
    if sm.get('grain'):
        keep.append(_sbox(x0 + 8, y0 - 40, x0 + 90, y0 - 32) if sm['grain'] == 'x' else _sbox(x0 + 8, y0 - 38, x0 + 60, y0 - 4))

    def put_callout(pts, r, txt, off, usual):
        """one callout with its leader, at the offset the user gave or in the first clear place."""
        tip = pts[0]
        if off is None:
            find = lambda t, **kw: _callout_spot(pts, r, t, usual, (x0, y0, x1, y1), lines_, dots, **dict(dict(ords=ords, taken=taken, leads=leads, outline=cut, openings=openings), **kw))
            two = re.sub(r'^(\S*?\d( WIDE)?) (X \d|X \.\d)', r'\1\n\3', txt, count=1)      # a cut-out's size on two lines, where one line finds no room
            three = txt.replace(' CENTER TO CENTER', '\nCENTER TO CENTER', 1)
            got, txt = next(((g, t) for gap in (dwg.HOLE_GAP, 0) for kw in (dict(soft=runs), dict(soft=runs, back=True), dict(soft=runs, least=True)) for t in dict.fromkeys((txt, two, three)) if (g := find(t, clear_only=True, keep=gap, **kw))), (None, txt))      # off the ordinates' lines wherever there is room (rule 62a)
            tip, off = got or find(txt)
            if _sbox(x0, y0, x1, y1).intersects(_callout_box(tip, off, txt, 2.5)):      # that place is on the blank: its words go off it, to the nearest clear side (rule 108b)
                out, t = next(((g, t) for gap in (dwg.HOLE_GAP, 0) for t in dict.fromkeys((txt, two, three)) if (g := find(t, outside=True, keep=gap, soft=runs, floor=68., taken=taken + keep, bands=bands))), (None, txt))
                if out:
                    (tip, off), txt = out, t
                else:                                      # no side has room: on the blank, a warning
                    sh.on_part.append(txt)
        leader(sh, tip, tip + np.asarray(off[:2], float), txt, h=2.5, side=_side(off), r=r)
        taken.append(_callout_box(tip, off, txt, 2.5)); leads.append(list(_callout_lead(tip, off, r).coords))
    two_dims = []
    for c in cuts:                                         # the 'separate' way: a slot's width and the distance between its radius centres as two dimensions (rule 53a)
        if c.dims:
            boxes = dwg.slot_dims(sh, *map(on, c.ends), c.sizes[0] * s / 2, *c.dims, avoid=openings + [_sline(a, b) for a, b in runs], h=2.5, inside=(x0, y0, x1, y1))
            taken += [_sbox(*q) for q in boxes]; two_dims.append(dict(text=f"SLOT {c.dims[0]}, {c.dims[1]} CENTER TO CENTER (TWO DIMENSIONS)".replace('\n', ' '), qty=1))
    for i, ((dia, t), pts) in enumerate(sorted(groups.items())):
        pts = sorted(pts, key=lambda p: (p[1], p[0]))
        n = len(pts); txt = (f"{n}X " if n > 1 else '') + t; said.append(dict(text=t, qty=n))
        co = sm.get('callout_off', {}); off = next((co[k] for k in (dlen(dia), dwg.fmt(dia, 2)) if k in co), None)
        put_callout(pts, dia * s / 2, txt, off, (12 + 6 * i, 10 + 5 * i))
    # slots and cut-outs: one callout for each kind, then one for each arc size of the odd shapes (rule 81a)
    words = {}; cut_said = two_dims; kinds = {}; arcs = {}; arc_c = {}
    for c, t in sm.get('_cut_words') or []:
        q = next((k for k in cuts if own_blank and k.poly.centroid.distance(_spt(low + np.array(c.poly.centroid.coords[0]))) < .05), None)
        words.update({id(k): t for k in ([q] if q else [k for k in cuts if k.name == c.name and not own_blank])})
    for c in cuts:
        t = words.get(id(c), c.text); end = deep.get(id(c), '')
        if end and not t and not c.radii:                  # a pocket with sharp corners: its depth alone
            t = end
        kinds.setdefault(t, []).append(c)
        for r, q in [] if c.kind == 'slot' and id(c) in words else c.radii:      # the engineer's own words size this slot: no radius callout beside them
            with dwg.placed(view='flat pattern', name='cutout'):
                arcs.setdefault(dlen(r, kind='radius') + (f' {end}' if end and not t else ''), []).append(on(q))      # a pocket's depth goes with its radius, as a blind slot's does (rule 53)
                arc_c.setdefault(tuple(np.round(on(q), 4)), (c.arc_center.get(tuple(q)), r * s))
    for t, cc in ((t, cc) for t, cc in kinds.items() if t):
        n = len(cc); cut_said.append(dict(text=t, qty=n))
        put_callout([on(q) for c in sorted(cc, key=lambda c: c.poly.centroid.coords[0][::-1]) for q in c.tips()], 0, (f"{n}X " if n > 1 else '') + t, sm.get('callout_off', {}).get(t), (14, 12))
    for t, pts in arcs.items():
        ctr, rp = arc_c[tuple(np.round(pts[0], 4))]      # the dimensioned radius shows its centre (rule 54b)
        if ctr is not None and not any(np.linalg.norm(on(ctr) - q) < .5 for q, _ in dots):
            dwg.radius_mark(sh, on(ctr), rp)
        put_callout(pts, 0, (f"{len(pts)}X " if len(pts) > 1 else '') + f"R{t}", sm.get('callout_off', {}).get(f"R{t}"), (8, 8)); cut_said.append(dict(text=f"R{t}", qty=len(pts)))
    for t in texts:                                        # engraved text: its line, and the callout the formed view gives it (rule 50d)
        if t['near']:
            text_line(sh, t, on); put_callout([on(q) for q in t['tips']], 0, t['callout'], sm.get('callout_off', {}).get(t['text']), (14, 12))
    # ordinates from the bottom-left corner (flat_ordinates)
    far_ = [[r for r in rows[k] if r['far']] for k in (0, 1)]
    for b in bends:                          # its tag at the line's right end (level) or top end: its place reads at the other end, left or below, with every other place
        p, q = P(*b['p0']), P(*b['p1']); d = (q - p) / max(np.linalg.norm(q - p), 1e-9); horiz = abs(d[0]) > abs(d[1])
        if d[0 if horiz else 1] > 0:         # a supplied bend line can run either way
            p, d = q, -d
        lab = p - d * (6 if horiz else 7); i, room = (1, 2.2) if horiz else (0, .5 + _tw(b['id'], 2.6) / 2)
        lab[i] = _clear_place(lab[i], [r['pt'][i] for r in far_[1 if horiz else 0]], room)
        sh.txt(lab[0], lab[1], b['id'], h=2.6, bold=True, ha='left' if horiz else 'center')
    edges = V.drawn_lines()
    for k, axis, at in ((0, 'x', (y0 - 12, y1 + 10)), (1, 'y', (x0 - 12, x1 + 12))):
        for far in (0, 1):
            rr = [r for r in rows[k] if r['far'] == far]
            if rr:
                ordinate(sh, [r['pt'] for r in rr], axis, org, at[far], [dwg.counted(r['n'], r['text']) for r in rr], h=2.4, lines=edges, centers={i for i, r in enumerate(rr) if r['centre']}, pitch=VALUE_PITCH)
    dwg.break_at_text(sh)
    sh.txt(x0 - 3, y0 - 3, zero, h=2.2, ha='right', va='top')
    if sm.get('grain'):                                    # only a direction the engineer set (rule 85)
        grain_arrow(sh, x0 + 10, y0 - 36, sm['grain'])
    for dt in sm.get('details', []):
        with dwg.placed(across=across):
            _P.draw_detail(sh, V, _P.snapped_detail(flat, dt))
    if behind or far_text:
        if here and of_at:
            other = dict(draw(sh, of_at), sheet=sheet_no)
        else:
            other = dict(sheet='own' if want in (None, 'own', sheet_no) else want, at=None if here else of_at, draw=draw, features=len(behind) + len(far_text))
    notes = sm.get('flat_notes') or [
        f"FLAT PATTERN FOR CUTTING ONLY; FORMED DIMENSIONS ON {sheets_text(formed)} GOVERN." + (f" {_openings(any(k == 'hole' for *_, k in marks), cuts, 'S')} ARE SIZED AND PLACED HERE, BEFORE BENDING." if cuts or marks else ''),
        "BEND LINES ARE BEND CENTER LINES (THIN DASHED)."]
    if any(c.mark is not None for c in cuts) and not sm.get('flat_notes'):
        notes[0] += ' SLOTS ARE LOCATED BY THEIR CENTERS.'
    if any(c.sharp and c.kind == 'shape' for c in cuts) and not sm.get('flat_notes'):
        notes[0] += ' ROUNDED CORNERS ARE LOCATED AS IF SHARP.'
    if sm.get('_after') and not sm.get('flat_notes'):
        n = len(sm['_after']); notes.append(f"{n} HOLE{'S' if n > 1 else ''} MADE AFTER BENDING {'ARE' if n > 1 else 'IS'} NOT IN THIS BLANK; SEE SHEET {callout_sheet}.")
    if not seen and not sm.get('flat_notes'):
        notes.append(f"THE SIDE OF THE PART SHOWN HERE IS NOT CONFIRMED; THE FORMED VIEWS ON SHEET {top_sheet} GOVERN.")
    if other and other['sheet'] != sheet_no and not sm.get('flat_notes'):
        n = len(behind) + len(far_text); k = sheet_no + 1 if other['sheet'] == 'own' else other['sheet']
        notes.append(f"{n} FEATURE{'S' if n > 1 else ''} CUT FROM THE OTHER FACE {'ARE' if n > 1 else 'IS'} SIZED ON SHEET {k}.")
    if off0 and not sm.get('flat_notes'):
        c = off0['corner']
        notes.append('0,0 IS OFF THE PART, WHERE ITS LEFTMOST AND BOTTOM EDGES WOULD MEET.'
                     + (f" TO ZERO ON METAL USE THE CORNER AT X {dlen(c[0])}, Y {dlen(c[1])}." if c else ''))
    notes = edit_notes(notes, sm.get('flat_notes_edit'), sm.get('flat_notes_add'))
    yb = notes_block(sh, 14, 64, notes, h=2.3, width=128)
    probs = (sm.get('_problems') or []) if sm.get('_mode') == 'draft' else []
    acc = (sm.get('_accepted') or []) if sm.get('_mode') != 'override' else []       # an override claims no standard at all
    if probs or acc:                                      # one run of numbers: open problems first, then the accepted ones
        problem_flags(sh, P, probs + acc, s)
        blocks = [(t, ls, i0) for t, ls, i0 in (
            ('MODEL PROBLEMS TO FIX BEFORE RELEASE:', [problem_text(p, units) for p in probs], 1),
            ('ACCEPTED AS DESIGNED:', [accepted_text(p, units) for p in acc], len(probs) + 1)) if ls]

        def put(sheet, x, y):
            for t, ls, i0 in blocks:
                y = notes_block(sheet, x, y, ls, h=2.3, title=t, width=128, start=i0, anchor=False) - 3
            return y + 3
        tall = -put(Sheet(), 0, 0); at = (14, yb - 3)
        if at[1] - tall < dwg.FRAME_M + 1:            # a long list would run off the sheet under the notes: beside them, above the strip
            at = (150, max(64, 24 + tall))
        put(sh, *sm.get('problems_at', at))
    return dict(blank=[round(W / IN, 3), round(H / IN, 3)], flat_scale=scale_str(s), bends=[b['id'] for b in bends],
                bend_line_style='dashed', side=seen or 'unknown', origin_on_part=off0 is None, formed_sheets=list(formed), view=V, hole_callouts=said, holes_see_sheet=sorted(see),
                other_face=other, pockets=dict(near=sum(q['near'] for q in pk), far=len(behind)), pockets_not_sized=[f"at X {dlen(q['c'][0] - low[0])}, Y {dlen(q['c'][1] - low[1])}" for q in unsized],
                engraved_text=[dict(text=t['text'], near=t['near'], callout=t['callout']) for t in texts], cutout_callouts=cut_said, cutouts_not_sized=[f"at X {dlen(q[0])}, Y {dlen(q[1])}" for c in cuts if c.odd for q in [np.array(c.poly.centroid.coords[0]) - low]])


def flat_texts(sm, flat):
    """the engraved texts of the part as they lie on its blank (rule 50d; the owner, 2027-01-01: "Anything with engraved text gets it"):
    [{'text', 'near': in the face the flat pattern shows, 'callout', 'area': the box round its letters, 'line': the two ends of the line it
    stands on, 'ends': which of them are placed, 'tips': where its leader may point}], in the blank's XY. Only on a blank unfolded here."""
    if flat is not sm.get('_unfolded') or not sm.get('_model') or not sm['_model'].texts:
        return []
    import feat, lettering, part as _P
    from types import SimpleNamespace
    from shapely.ops import unary_union
    body, rows_ = sm['_texts']; out = []
    for i, q in sorted(sm['_model'].texts.items()):
        row = rows_[i]; got = feat.text_faces(body, row['box']); vn = _P.TEXT_VIEW[got['axis'], got['side']]
        c, u = (np.array(v, float) for v in dwg.VIEWDIR[vn]); r = np.cross(u, c)
        v = SimpleNamespace(name=vn, r=r, u=u, uv=lambda p, r=r, u=u: np.array([np.asarray(p, float) @ r, np.asarray(p, float) @ u]))
        line = [q['to'](r * e[0] + u * e[1]) for e in lettering.line(body, row, v)]; flatly = min(abs(line[1] - line[0])) < 1e-3
        with dwg.placed(view='flat pattern', name='text'):
            t = lettering.words(row, dlen(got['depth'], kind='depth'), got['raised'], dwg.UNITS)
        out.append(dict(text=row['text'], near=q['near'], callout=t, area=unary_union(q['polys']).envelope, letters=q['polys'], line=line, ends=line[:1] if flatly else line,
                        tips=[max((np.array(p) for p in g.exterior.coords), key=lambda p: p @ w) for g in q['polys'] for w in np.array([[1, .6], [-1, .6], [1, -.6], [-1, -.6]])]))
    return out


def text_line(sh, t, on):
    """the line an engraved text stands on, from the point that is placed to a little past the last letter (rule 50d)."""
    a, b = (on(q) for q in t['line']); d = (b - a) / np.linalg.norm(b - a); sh.line(a, b + d * dwg.EXT_OVER, 'dim')


def _deep(q):
    """a pocket's depth as its callout ends: the depth symbol and the size ('' when it has no flat floor)."""
    with dwg.placed(view='flat pattern', name='cutout'):
        return '' if q['depth'] is None else f"↧{dlen(q['depth'], kind='depth')}"


def _pocket_words(q, d, callouts, own, low):
    """the callout of a round pocket of the blank (rule 81b): the words the formed part's blind hole has (a thread, typed words),
    else its diameter and depth."""
    alike = [c for c in callouts if c.get('blind') and abs(c['d'] - d) < .02]
    c = next((c for c in alike if own and c['xy'] and c['far'] != q['near'] and math.dist((low[0] + c['xy'][0], low[1] + c['xy'][1]), q['c']) < .05), None)
    if c is None and not own and alike and len({k['text'] for k in alike}) == 1:
        c = alike[0]
    if c:
        return c['text']
    with dwg.placed(view='flat pattern', at=lambda p: False):
        return f"⌀{dlen(d, kind='diameter')} {_deep(q)}".strip()


def _item_boxes(items):
    """the page boxes of drawn lines, text and arrowheads."""
    out = []
    for it in items:
        if it[0] in ('pl', 'tri') and len(it[1]):
            a = np.asarray(it[1], float); out.append((a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()))
        elif it[0] == 'tx' and str(it[3]).strip():
            out.append(tuple(dwg._text_box(it)))
    return out


def _drawn_box(draw, gap=6.0):
    """(left, bottom, right, top) of what draw(sheet, at) draws, from `at`, with `gap` of clear room round it. Tried in the middle
    of a page, where a callout finds the same place as on the sheet (off the page its finder has other room)."""
    trial = Sheet(); at = (PW / 2, 150.); draw(trial, at); a = np.array(_item_boxes(trial.items))
    return (a[:, 0].min() - gap - at[0], a[:, 1].min() - gap - at[1], a[:, 2].max() + gap - at[0], a[:, 3].max() + gap - at[1])


def other_face(sh, flat, bends, s, at, far, words_of, units=None, across=None, zero='0,0', scale_label=False, texts=()):
    """the view of the blank's other face (rule 81b, the owner 2026-12-29): the blank turned over left to right, so it stands in
    line with the flat pattern as a projected view does. It sizes and places only what is cut from this face (far, from pockets()):
    a round one by its callout (words_of) and its centre, another by its sides, radii and depth, all from the flat pattern's own
    0,0 corner, which is bottom right here. at: the page place of its middle (None: the middle of an own sheet). scale_label: it
    stands on a sheet of another scale, so its label gives its own.
    Returns {'callouts': [{'text', 'qty'}], 'not_sized': [...], 'at'}."""
    import cutouts
    at = at if at is not None else (PW / 2 - 10, 150.)
    bb = flat.bounding_box(); low = np.array([bb.min.X, bb.min.Y]); V = View(flat, 'bottom', s)
    V.r, V.u = -V.r, -V.u                                  # the bottom view turned half round: over left to right, up stays up
    V.vis, V.hid, V.tan = ([-q for q in ls] for ls in (V.vis, V.hid, V.tan))
    V.umin, V.umax, V.vmin, V.vmax = -V.umax, -V.umin, -V.vmax, -V.vmin
    V.place(*at); V.draw(sh); x0, y0, x1, y1 = V.bbox()
    P = lambda X, Y: V.P((X, Y, bb.min.Z)); on = lambda q: P(*q); org = P(*low)
    sh.txt((x0 + x1) / 2, y1 + 23, 'FLAT PATTERN, OTHER FACE', h=3.8, bold=True)
    sh.txt((x0 + x1) / 2, y1 + 18, '(BLANK TURNED OVER, LEFT TO RIGHT)' + (f'  SCALE {scale_str(s)}' if scale_label else ''), h=2.4)      # on a sheet of another scale the view's label gives its own (rule 44a)
    taken = [_sbox((x0 + x1) / 2 - 45, y1 + 16, (x0 + x1) / 2 + 45, y1 + 28)]; leads = []
    sty = bend_style(units); lines_ = [(P(*b['p0']), P(*b['p1'])) for b in bends]
    for p, q in lines_:
        d = (q - p) / max(np.linalg.norm(q - p), 1e-9); sh.line(p - d * 4, q + d * 4, sty)
    with dwg.placed(view='flat pattern', name='cutout'):
        shapes = [(q, cutouts.Cut(q['wire'])) for q in far if not q['round']]
    rounds = [(q, np.array(q['c']), q['d']) for q in far if q['round']] + [(q, c.mark, c.d) for q, c in shapes if c.kind == 'round']
    shapes = [(q, c) for q, c in shapes if c.kind != 'round']
    for q, c, d in rounds:
        centermark(sh, on(c), d * s / 2)
    for q, c in shapes:
        if c.ends:
            dwg.slot_marks(sh, *map(on, c.ends), c.segs[[k.kind for k in c.segs].index('arc')].r * s); continue
        for k, r in [(c.mark, min(c.poly.exterior.distance(_spt(c.mark)), 99))] if c.mark is not None else c.centers:
            centermark(sh, on(k), r * s, arc=True)
        for a, b in c.meet:
            sh.line(on(a), on(b), 'dim')
    # its places, from the same 0,0: across below the view, up on its right, beside that corner
    rows = []; edges = V.drawn_lines()
    for k in (0, 1):
        spots = [(float(c[k] - low[k]), float(c[1 - k] - low[1 - k]), True, id(q)) for q, c, _ in rounds]
        spots += [(float(a - low[k]), float(b - low[1 - k]), m, id(q)) for q, c in shapes for a, b, m in c.anchors(k)]
        got = [dict(v=0., text=dwg.size_at('flat pattern', 'XY'[k], 0.), q=0., centre=False, n=1)]
        spots += [(float(q[k] - low[k]), float(q[1 - k] - low[1 - k]), False, 'text ' + t['text']) for t in texts for q in t['ends']]
        for sp in sorted(spots):
            bent = bool(across and across((sp[0], sp[1]) if k == 0 else (sp[1], sp[0]))[k])
            t = dwg.size_at('flat pattern', 'XY'[k], sp[0], exact=not bent)
            if got[-1]['v'] > 0 and (sp[0] - got[-1]['v'] <= .05 or float(t) == float(got[-1]['text'])):
                r_ = got[-1]; r_['own'].add(sp[3]); r_['n'] = len(r_['own']); r_['qs'].append((sp[1], sp[2]))
            elif sp[0] > .05:
                got.append(dict(v=sp[0], text=t, n=1, own={sp[3]}, qs=[(sp[1], sp[2])]))
        for r_ in got:                                     # its line stops at the first feature, the one nearest its value (62b)
            r_['q'], r_['centre'] = min(r_.get('qs') or [(0., False)])      # every place reads beside the 0,0 corner: below, and on the right (the owner, 2027-01-01)
            r_['pt'] = on(low + (np.array([r_['v'], r_['q']]) if k == 0 else np.array([r_['q'], r_['v']])))
        rows.append(got)
    wide = lambda r_: _tw(dwg.counted(r_['n'], r_['text']), 2.4)
    ords = [((r_['pt'][0], y0), (r_['pt'][0], y0 - 12 - wide(r_))) for r_ in rows[0]] + [((x1, r_['pt'][1]), (x1 + 14 + wide(r_), r_['pt'][1])) for r_ in rows[1]]
    runs = [(tuple(r_['pt']), (r_['pt'][0], y0) if k == 0 else (x1, r_['pt'][1])) for k in (0, 1) for r_ in rows[k]]
    taken += [_sbox(x1 + 2, y0 - 8, x1 + 4 + _tw(zero, 2.2), y0 - 2)]
    for b, (p, q) in zip(bends, lines_):                   # the bend's tag, away from the places: at its left end (level) or its top end
        d = (q - p) / max(np.linalg.norm(q - p), 1e-9); horiz = abs(d[0]) > abs(d[1])
        if (d[0] < 0) if horiz else (d[1] > 0):
            p, d = q, -d
        lab = p - d * (6 if horiz else 7)
        sh.txt(lab[0], lab[1], b['id'], h=2.6, bold=True, ha='right' if horiz else 'center')
        w = _tw(b['id'], 2.6, True); taken.append(_sbox(lab[0] - 7 - w, lab[1] - 5, lab[0] + 1, lab[1] + 5) if horiz else _sbox(lab[0] - w / 2 - 4, lab[1] - 4, lab[0] + w / 2 + 4, lab[1] + 4))
    # callouts: one for each size of round pocket, then the other shapes' words, radii and depths
    ring = [tuple(P(v.X, v.Y)) for v in _blank_ring(flat)]; cut = list(zip(ring, ring[1:] + ring[:1]))
    dots = [(on(c), d * s / 2) for _, c, d in rounds] + [(on(h['c']), h['d'] * s / 2) for h in _flat_holes(cutouts.bottom(flat)) if h['round'] and not any(math.dist(h['c'], q['c']) < .05 for q in far)] + [(on(k), 2.5) for _, c in shapes for k in [k for k, _ in c.centers] + list(c.ends or [])]
    openings = [_page_poly(q, on) for q in [c.poly for _, c in shapes] + [g for t in texts for g in t['letters']] + [h['poly'] for h in _flat_holes(cutouts.bottom(flat)) if not any(math.dist(h['c'], q['c']) < .05 for q in far)]]; said = []; not_sized = []

    def put(pts, r, txt, usual):
        find = lambda **kw: _callout_spot(pts, r, txt, usual, (x0, y0, x1, y1), lines_, dots, ords=ords, taken=taken, leads=leads, outline=cut, openings=openings, **kw)
        tip, off = find(outside=True, soft=runs, floor=68.) or find(clear_only=True, soft=runs) or find()
        leader(sh, tip, tip + np.asarray(off[:2], float), txt, h=2.5, side=_side(off), r=r)
        taken.append(_callout_box(tip, off, txt, 2.5)); leads.append(list(_callout_lead(tip, off, r).coords))
    groups = {}
    for q, c, d in rounds:
        t = words_of(q, d); groups.setdefault(next((k for k in groups if k[1] == t and abs(k[0] - d) < 1e-3), (d, t)), []).append(on(c))
        if q['depth'] is None:
            not_sized.append(t)
    for i, ((d, t), pts) in enumerate(sorted(groups.items())):
        pts = sorted(pts, key=lambda p: (p[1], p[0])); said.append(dict(text=t, qty=len(pts)))
        put(pts, d * s / 2, dwg.counted(len(pts), t), (12 + 6 * i, 10 + 5 * i))
    kinds = {}; arcs = {}
    for q, c in shapes:
        end = _deep(q); t = c.text.replace('CUTOUT THRU', f'POCKET {end}'.strip()).replace('THRU', end).strip()
        if c.dims:                                         # two dimensions are for the flat pattern's own view: here the callout
            t = cutouts.slot_text(c.sizes[0] / 2, on(c.ends[1]) - on(c.ends[0]), end)
        if not t and not c.radii:
            t = end
        if not end:
            not_sized.append(t or c.name)
        kinds.setdefault(t, []).append(c)
        for r, k in c.radii:
            with dwg.placed(view='flat pattern', name='cutout'):
                arcs.setdefault(f"R{dlen(r, kind='radius')}" + (f' {end}' if end and not t else ''), []).append(on(k))
    for t, cc in ((t, cc) for t, cc in kinds.items() if t):
        said.append(dict(text=t, qty=len(cc)))
        put([on(k) for c in sorted(cc, key=lambda c: c.poly.centroid.coords[0][::-1]) for k in c.tips()], 0, dwg.counted(len(cc), t), (14, 12))
    for t, pts in arcs.items():
        said.append(dict(text=t, qty=len(pts))); put(pts, 0, dwg.counted(len(pts), t), (8, 8))
    for t in texts:
        text_line(sh, t, on); said.append(dict(text=t['callout'], qty=1)); put([on(q) for q in t['tips']], 0, t['callout'], (14, 12))
    for k, axis, where in ((0, 'x', y0 - 12), (1, 'y', x1 + 12)):
        if rr := rows[k]:
            ordinate(sh, [r_['pt'] for r_ in rr], axis, org, where, [dwg.counted(r_['n'], r_['text']) for r_ in rr], h=2.4, lines=edges, centers={i for i, r_ in enumerate(rr) if r_['centre']}, pitch=VALUE_PITCH)
    dwg.break_at_text(sh)
    sh.txt(x1 + 3, y0 - 3, zero, h=2.2, ha='left', va='top')
    return dict(callouts=said, not_sized=not_sized, at=tuple(map(float, at)), features=len(far) + len(texts))


def _clear_place(at, lines, room):
    """the nearest place to `at` that is `room` off every line; midway between two lines a little closer than that counts too."""
    zs = sorted(lines); gap = lambda z: min((abs(z - q) for q in zs), default=99)
    mids = [(a + b) / 2 for a, b in zip(zs, zs[1:]) if 2 * room > b - a >= 1.8 * room]
    return next((z for z in sorted([at, *(q + k * room for q in zs for k in (1, -1)), *mids], key=lambda z: abs(z - at)) if gap(z) >= room - 1e-6 or z in mids), at)


def _side(off):
    """which side of its place a callout's words go: 1 right, -1 left; off = (across, up) leads away from the hole, a third number says it."""
    return off[2] if len(off) > 2 else 1 if off[0] >= 0 else -1


def _callout_box(tip, off, txt, h):
    """the room a callout's text takes (every line of it), written `off` from the hole."""
    from shapely.geometry import box as sbox
    x, y = np.asarray(tip, float) + np.asarray(off[:2], float); ls = txt.split('\n')
    w = max(_tw(q, h) for q in ls) + 1; up = h / 2 + .5 + .8 * h * (len(ls) - 1)
    return sbox(*((x, y - up, x + w, y + up) if _side(off) > 0 else (x - w, y - up, x, y + up)))


def _sline(a, b):
    from shapely.geometry import LineString
    return LineString([tuple(a), tuple(b)])


def _spt(p):
    from shapely.geometry import Point
    return Point(tuple(p))


def _flip(g):
    """a shape with its across and up swapped."""
    import shapely
    return shapely.transform(g, lambda q: q[:, ::-1])


def _sbox(*b):
    from shapely.geometry import box
    return box(*b)


def _page_poly(poly, on):
    """a cut-out's shape on the page."""
    from shapely.geometry import Polygon
    return Polygon([tuple(on(p)) for p in poly.exterior.coords])


def _openings(holes, cuts, plural=''):
    return ' AND '.join(w + plural for w, k in (('HOLE', holes), ('CUTOUT', cuts)) if k)


def _callout_lead(tip, off, r):
    """the callout's leader, from the hole's edge (r: its radius; 0: tip is on the edge already, as on a cut-out) out to its text."""
    from shapely.geometry import LineString as SLine
    return SLine(dwg.bent(tip, np.asarray(tip, float) + np.asarray(off[:2], float), _side(off), r))


def _callout_spot(pts, r, txt, off, box, bends, holes, h=2.5, ords=(), taken=(), leads=(), outline=(), openings=(), clear_only=False, soft=(), least=False, back=False, outside=False, floor=0., bands=(), keep=dwg.HOLE_GAP):
    """(hole, text offset) for a flat pattern hole callout: the first hole with the usual offset, unless its text would sit
    on a hole, a bend line (or that line's ordinate), an edge of the blank (outline) or a callout already there (taken), or cross
    that one's leader (leads), or its text sit on an ordinate's line (soft) or on a cut-out (openings) or its leader cross one. Then the nearest clear spot above the blank, else right of it, else on it, from any of the equal
    holes. When nothing is clear, the one that crosses the least (clear_only: None).
    back: only places where the words lie over the hole's own side and the leader bends back to it (off's third number).
    least: of the clear places, the one whose text breaks the fewest of the ordinates' lines.
    outside: only places where the words stand off the blank, on any side of it and above `floor` (DRAWING-RULES 108b): the one with the
    shortest leader, a leader counted 20 mm longer for each bend line or ordinate line it crosses, and 10 mm longer in bands, the strips where
    the ordinates' values stand; None when no side has room.
    keep: how far the leader stays from every hole that is not its own (DRAWING-RULES 27b)."""
    from shapely.geometry import LineString as SLine, Point as SPoint, box as sbox
    x0, y0, x1, y1 = box
    lines = list(taken) + [SLine(o).buffer(1.5) for o in ords]          # the bend ordinates with their text
    folds = []
    for p, q in bends:
        p, q = np.asarray(p, float), np.asarray(q, float)
        lines.append(SLine([tuple(p), tuple(q)]))
        folds.append(lines[-1])
        if abs(p[0] - q[0]) < 1e-6:                  # its ordinate: from the view's top or right edge out through the value
            lines.append(SLine([(p[0], y1), (p[0], y1 + 26)]))
        elif abs(p[1] - q[1]) < 1e-6:
            lines.append(SLine([(x1, p[1]), (x1 + 28, p[1])]))
    text = lambda tip, o: _callout_box(tip, o, txt, h); soft = [SLine(q).buffer(.8) for q in soft if math.dist(*q) > .1]
    runs_ = soft
    dots = [SPoint(tuple(c)).buffer(rr + .3) for c, rr in holes]
    edges = [SLine(e) for e in outline]; leads = [SLine(q) for q in leads]; lines += leads
    openings = list(openings); room = [q.buffer(.8) for q in openings]
    inner = [(q.buffer(-.1), q.exterior.buffer(.4)) for q in openings]      # not across one, and not along its edge
    through = lambda tip, o: any(q.intersects(_callout_lead(tip, o, r)) or e.intersection(_callout_lead(tip, o, r)).length > 1.5 for q, e in inner)
    near_by = lambda tip: [(SPoint(tuple(c)), rr + keep * (np.linalg.norm(c - tip) > rr + keep)) for c, rr in holes if np.linalg.norm(c - tip) > 1e-6]      # one the tip is that close to already: off the hole itself
    grazes = lambda tip, o: any(_callout_lead(tip, o, r).distance(q) < d - 1e-6 for q, d in near_by(tip))
    blank = sbox(x0, y0, x1, y1)
    if outside:
        b = text((0., 0.), (0., 0., 1)).bounds; up = (b[3] - b[1]) / 2; solid = [l for l in lines if not any(l is f for f in folds)]

        def cost(tip, o):
            t = text(tip, o); tb = t.bounds
            if blank.intersects(t.buffer(1.5)) or tb[0] < dwg.FRAME_M + 2 or tb[2] > dwg.PW - dwg.FRAME_M - 2 or tb[1] < floor or tb[3] > dwg.PH - dwg.FRAME_M - 2:
                return None
            lead = _callout_lead(tip, o, r)
            if dwg.lead_problem(lead.coords) or through(tip, o) or any(l.intersects(t) for l in lines + dots + edges) or any(l.intersects(lead) for l in solid):
                return None
            if grazes(tip, o):
                return None
            return math.hypot(*o[:2]) + 20 * (sum(f.intersects(lead) for f in folds) + sum(q.intersects(lead) for q in runs_)) + 2 * dwg.lead_cost(np.array(lead.coords)) + 10 * any(q.intersects(t) for q in bands)
        tips = list({id(p): p for k in (0, 1) for sg in (1, -1) for p in sorted(pts, key=lambda p: sg * p[k])[:3]}.values())      # the ones nearest each side
        places = []
        for tip in tips:
            for g in (4, 8, 14, 24, 40):
                for a in range(-48, 49, 4):
                    places += [(tip, (x1 + g - tip[0], a, 1)), (tip, (x0 - g - tip[0], a, -1))]
                    if abs(a) > 5:
                        places += [(tip, (a, y1 + g + up - tip[1])), (tip, (a, y0 - g - up - tip[1]))]
        best = None
        for tip, o in sorted(places, key=lambda q: math.hypot(*q[1][:2])):
            if best and math.hypot(*o[:2]) >= best[0]:
                break
            c = cost(tip, o)
            if c is not None and (best is None or c < best[0]):
                best = (c, tip, o)
        return best and best[1:]
    if (not dwg.lead_problem(_callout_lead(pts[0], off, r).coords) and not any(l.intersects(text(pts[0], off)) for l in lines + dots + edges + room + soft) and not any(l.intersects(_callout_lead(pts[0], off, r)) for l in leads)
            and not through(pts[0], off) and not grazes(pts[0], off)):
        return pts[0], off

    if least:
        soft_, soft = soft, []

    def clear(tip, o):
        t = text(tip, o); lead = _callout_lead(tip, o, r)
        if dwg.lead_problem(lead.coords) or any(e.intersects(t) for e in edges + room + soft) or through(tip, o):
            return False
        return (not any(l.intersects(t) or l.intersects(lead) for l in lines) and not any(q.intersects(t) for q in dots)
                and not grazes(tip, o)
                and t.bounds[0] > dwg.FRAME_M + 2 and t.bounds[2] < dwg.PW - dwg.FRAME_M - 2)
    high = sorted(pts, key=lambda p: -p[1])[:8 if least else None]
    grid, fine = (sorted(((dx, dy) for dx in range(-60, 61, n) for dy in range(-48, 49, 4) if abs(dx) > 5), key=lambda o: math.hypot(*o)) for n in (6, 2))

    def near(places):                                # any clear place, the shortest leader first
        return next(((tip, o) for o in places for tip in high if clear(tip, o) and (blank.contains(text(tip, o)) or not blank.intersects(text(tip, o)) and text(tip, o).bounds[1] > y0)), None)
    if least:
        ok = lambda tip, o: clear(tip, o) and (blank.contains(text(tip, o)) or not blank.intersects(text(tip, o)) and text(tip, o).bounds[1] > y0)
        got = [(sum(q.intersects(text(tip, o)) for q in soft_), math.hypot(*o), i, tip, o) for i, (tip, o) in enumerate((tip, o) for o in grid for tip in high) if ok(tip, o)]
        return min(got)[3:] if got else None
    if back:
        room_ = lambda tip, o: _callout_lead(tip, o, r).distance(SPoint(tuple(tip + o[:2]))) < 1e-6 and not text(tip, o).buffer(-.6).buffer(.5).intersects(SLine(list(_callout_lead(tip, o, r).coords)[:2]))      # its leader keeps off its own words
        return near([(dx, dy, w) for dx, dy in sorted(((dx, dy) for dx in range(-16, 17, 2) for dy in (*range(-30, -7, 2), *range(8, 31, 2))), key=lambda o: math.hypot(*o)) for w in (1, -1) if room_(high[0], (dx, dy, w))])
    if not r and (got := near([o for o in grid if math.hypot(*o) < 26])):      # a cut-out: its own size close by
        return got
    for up in (6, 11, 16):
        for tip in high:
            for dx in (12, -12, 20, -20, 6, -6):
                o = (dx, y1 + up - tip[1])
                if clear(tip, o) and not text(tip, o).intersects(blank):
                    return tip, o
    for far in (False, True):                        # or right of it, from the hole nearest that edge; a long way off only when nothing near is clear
        for dy in (6, 12, -6, -12, 20, -20):
            for tip in sorted(pts, key=lambda p: -p[0]):
                o = (x1 + 8 - tip[0], dy)
                if (far or o[0] < 60) and clear(tip, o) and y0 < tip[1] + dy < y1:
                    return tip, o
        if not far and (got := near(grid)):
            return got
    for d in range(10, 46, 5):                       # no room above: the nearest clear place on the blank
        for tip in high:
            for o in ((d, d * .6), (-d, d * .6), (d, d * .3), (-d, d * .3), (d, -d * .6), (-d, -d * .6)):
                if clear(tip, o) and blank.contains(text(tip, o)):
                    return tip, o
    if got := near(grid) or near(fine):
        return got
    if clear_only:
        return None
    bad = lambda tip, o: (9 * bool(dwg.lead_problem(_callout_lead(tip, o, r).coords)) + sum(q.intersects(text(tip, o)) for q in lines + dots + edges + room) + 2 * through(tip, o) + grazes(tip, o)
                          + sum(q.intersects(_callout_lead(tip, o, r)) for q in leads))
    return min(((pts[0], off), *((tip, o) for o in grid[:60] for tip in pts[:8])), key=lambda q: bad(*q))      # nothing is clear: the least crossed


def _blank_ring(flat):
    """points round the blank's outer edge, on its top face."""
    w = max(flat.faces(), key=lambda f: f.center().Z).outer_wire(); n = max(100, int(w.length / 2))
    return [w.position_at(i / n) for i in range(n)]


def part_setup(spec):
    """fill a part spec's sheet_metal settings (rules 74-77) from the model: material (sheet_metal['material'], else the
    user picks from MATERIAL_CHOICES), gauge from the flat model's thickness (a named gauge must agree with it), cut
    process (else the user picks), inside radius, MATERIAL line, tolerance block and notes (unless the spec sets its
    own). Raises SheetMetalQuestion when the user must answer first. Returns the gauge row."""
    sm = spec['sheet_metal']
    set_units(spec.get('units'))           # printed sizes in the notes follow the drawing's units (make_part set them from the model)
    mk = material_key(sm.get('material'))
    if sm.get('cut') not in CUT_PROCESSES:
        raise SheetMetalQuestion('The model does not say how the blank is cut.', 'cut', list(CUT_PROCESSES))
    unfold_model(spec, sm, mk)
    t_mm = sm.get('thickness_mm')
    if t_mm is None and sm.get('flat') is not None:
        bb = load_flat(sm).bounding_box(); t_mm = min(bb.size.X, bb.size.Y, bb.size.Z)
    ns = sm.get('nonstandard')
    stock = sm.get('stock') or ('bar' if sm['cut'] == 'saw' else None)
    if stock is None and not MATERIALS[mk]['table']:
        raise SheetMetalQuestion(f"The model does not say what the {MATERIALS[mk]['name']} blank is cut from.", 'stock',
                                 ['bar (flat bar: thickness and width from the model)', 'sheet'])
    if stock not in (None,) + STOCK_KINDS:
        raise ValueError(f"sheet_metal['stock'] must be one of {STOCK_KINDS}, got {stock!r} (rule 75)")
    sm['_stock'] = stock or 'sheet'
    if stock == 'bar':
        if t_mm is None or (sm.get('flat') is None and sm.get('stock_width_mm') is None):
            raise GaugeError('bar stock takes its thickness and width from the flat model: set sheet_metal[\'flat\'] (rule 75)')
        width = sm.get('stock_width_mm')
        g = bar_row(sm['material'], t_mm, width if width is not None else bar_width(load_flat(sm), sm.get('bends')), sm.get('spec'))
    elif ns:
        ns = ns if isinstance(ns, dict) else {}
        g = nonstandard_row(sm['material'], t_mm if t_mm is not None else ns['t_in'] * IN, ns.get('tol_in'))
    elif t_mm is not None:
        g = gauge_from_model(sm['material'], t_mm, sm.get('gauge'))
    else:
        g = gauge(sm['material'], sm.get('gauge'))
    k, src, at = part_k(spec, sm, mk, g['t_mm'])
    sm['_k_problem'] = k_not_looked_for(sm, src)
    g.update(k=k, k_given=src in ('engineer', 'model'), k_from=src, k_table=at)
    for b in sm.get('bends') or []:
        if b.get('angle') is None:
            raise GaugeError(f"bend {b.get('id', '?')} has no angle: take each bend's angle from the model (rule 78)")
    if sm.get('radius') is None and g['ri_mm'] is None:
        raise GaugeError(f"{MATERIALS[mk]['name']} {sm['_stock']} has no standard inside radius: set sheet_metal['radius'] (mm) from the model (rule 78)")
    if g['k'] is None:
        raise GaugeError(f"{MATERIALS[mk]['name']} has no default K: set sheet_metal['k'] to the K factor the model's flat pattern was unfolded with, or add a row for it to your K factor table (rules 83, 83a)")
    sm['_g'] = g
    sm['_r'] = sm.get('radius')                            # None: nobody read it, and none is made up (rule 78)
    sm['_warnings'] = stock_warnings(g)
    unread = [b['id'] for b in sm.get('bends') or [] if b.get('r', sm['_r']) is None]
    if unread:
        sm['_warnings'].append(f"no inside radius was read for {', '.join(unread)}, so the drawing says {NOT_READ}: set sheet_metal['radius'] (mm) from the model")
    sm['_problems'], sm['_accepted'], sm['_unused'] = split_accepted(sm, model_problems(sm, g, spec.get('units')), spec.get('units'))
    sm['_unfold'] = unfold_report(sm, g, spec.get('units'))
    mode = sm.get('mode')
    if mode not in (None, 'draft', 'override'):
        raise ValueError(f"sheet_metal['mode'] must be 'draft' or 'override', got {mode!r} (rule 99)")
    if sm['_problems'] and mode is None:
        lines = '; '.join(f"{i}. {problem_text(p, spec.get('units'))}" + (f" at {p['where']}" if p.get('where') else '')
                          for i, p in enumerate(sm['_problems'], 1))
        raise SheetMetalQuestion(f"The model fails {len(sm['_problems'])} sheet metal check(s): {lines}. Tell the user what "
                                 "to change in the model; the drawing never fixes the model. Or the owner accepts a hole, flange or "
                                 "relief limit by name, one at a time: sheet_metal['accepted'] (rule 99).", 'mode', MODE_CHOICES)
    sm['_mode'] = mode if sm['_problems'] else None      # a fixed model draws normally, whatever mode was set before
    over = sm['_mode'] == 'override'
    if not spec.get('material'):
        spec['material'] = spec['_material_line'] = material_line(sm['material'], g, spec.get('units'), tol=not over)
    if over:
        spec['tol'] = dwg.NO_TOL_TEXT
    elif not spec.get('tol'):
        spec['tol'] = sheet_tol_block(spec.get('units'), g['t_mm'], sm.get('long_bends', False), sm['cut'],
                                      process=spec.get('process'))
    if not spec.get('notes'):
        import cutouts
        spec['notes'] = default_part_notes(g, sm['_r'], spec.get('units'), sm.get('bends'), override=over,
                                          holes=sm.get('flat') is not None and any(h['round'] for h in _flat_holes(max(load_flat(sm).faces(), key=lambda f: f.center().Z))),
                                          cuts=sm.get('flat') is not None and any(c.kind != 'round' for c in cutouts.of(cutouts.top(load_flat(sm)))))
    spec['notes'] = edit_notes(spec['notes'], spec.get('notes_edit'), spec.get('notes_add'))
    spec.pop('notes_edit', None); spec.pop('notes_add', None)     # applied once
    if over:
        spec['notes'] = [n for n in spec['notes'] if 'TOLERANC' not in n.upper()] + [OVERRIDE_NOTE]
    elif sm['_mode'] == 'draft':
        spec['notes'] = list(spec['notes']) + [DRAFT_NOTE]
    return g


# ---------------------------------------------------------------- which K (rules 83, 83a)
class _NoK(Exception):
    pass


def k_not_looked_for(sm, src):
    """[what is open] when the blank is worked out with a K that is not the model's and nobody looked for the model's (rule 83b; the
    owner, 2027-01-02: "It must come from the model by default if it's there"). A STEP file does not carry K, so the job reads it in the CAD
    program and passes sheet_metal['model_k'], None when the model has none."""
    if src in ('engineer', 'model') or 'model_k' in sm or (sm.get('bends') is not None and not len(sm['bends'])):
        return []
    return [{'table': 'the K used is from the K factor table', 'assumed': "the K used is the metal's usual one"}[src] + ", and the model's own K was not looked for"]


def part_k(spec, sm, mk, t_mm):
    """(K, where it came from, the table row or None) for one part, first match wins (rule 83a): 'engineer' the K given
    for this part (sheet_metal['k']); 'model' the model's own K when the job passes it (sheet_metal['model_k'], e.g. the
    K of the Fusion sheet metal rule or the SOLIDWORKS Sheet-Metal feature); 'table' the user's own K factor table
    (ktable.py); 'assumed' the usual K of the metal, None for a metal that has none."""
    import ktable
    for key, src in (('k', 'engineer'), ('model_k', 'model')):
        if sm.get(key) is not None:
            k = float(sm[key])
            if not 0 < k < 1:
                raise GaugeError(f"sheet_metal[{key!r}] = {sm[key]!r} is not a K factor: it is a number between 0 and 1 (rule 83)")
            return k, src, None
    try:
        row = ktable.k_for(spec, mk, t_mm)
    except ktable.KTableError as e:
        raise GaugeError(f"{e} (rule 83a)") from e
    if row:
        return row[0], 'table', f"{row[1]} line {row[2]}"
    return MATERIALS[mk]['k'], 'assumed', None


# ---------------------------------------------------------------- the blank from the formed model (rule 86a)
def unfold_model(spec, sm, mk):
    """the flat pattern, bend list and inside radius from the formed model (spec 'file'), when the spec supplies no flat
    (rule 86a). A supplied flat is used as it is, and the model is unfolded only to check it. A model that can't be unfolded
    and has no supplied flat raises GaugeError with the reason: the blank is never guessed."""
    import part as _P
    import unfold as U
    own = sm.get('flat') is not None and sm['flat'] is sm.get('_unfolded')      # this spec's last run made it: make it again
    supplied = sm.get('flat') is not None and not own
    sm['_model'] = sm['_model_error'] = sm['_after'] = None; sm['_unfolded'] = None
    if not spec.get('file'):
        return
    if not supplied and not own and sm.get('bends'):
        raise GaugeError("sheet_metal['bends'] is set without its flat pattern: leave both out to unfold the model, or give both (rule 86a)")
    def k(t_mm):                                          # the same K part_setup prints, picked once the thickness is read
        v = part_k(spec, sm, mk, t_mm)[0]
        if v is None:
            raise _NoK
        return v
    try:
        body = _P._load_solid(dict(spec)); sm['_after'] = after_bend(body, sm.get('after_bend'))
        import lettering
        r = U.unfold(without_holes(body, sm['_after']), k, [q['box'] for q in lettering.rows(spec)])
    except _NoK:
        if supplied:
            return                                        # part_setup asks for K
        raise GaugeError(f"{MATERIALS[mk]['name']} has no default K: set sheet_metal['k'] to unfold the model, or add a row for it to your K factor table (rules 83, 83a)") from None
    except U.UnfoldError as e:
        if not supplied:
            raise GaugeError(f"The formed model could not be unfolded: {e}. Fix the model, or supply its flat pattern: sheet_metal['flat'] "
                             "(a STEP or solid, thickness along Z) with sheet_metal['bends'] (rule 86a)") from e
        sm['_model_error'] = str(e); return
    sm['_model'] = r
    if supplied:
        one = {round(b['r'], 3) for b in r.bends}
        if sm.get('radius') is None and len(one) == 1:     # the model's own radius, for a flat that came without one
            sm['radius'] = r.radius_mm
        return
    given = None if own else sm.get('radius')
    if given is not None and r.radius_mm is not None and abs(given - r.radius_mm) > .01:
        r.warnings.append(f"sheet_metal['radius'] says R{given:g} mm, the model has R{r.radius_mm:g} mm: the model's is used")
    sm.update(flat=r.flat, _flat=r.flat, _unfolded=r.flat, bends=r.bends, _texts=(body, lettering.rows(spec)))
    if r.radius_mm is not None:
        sm['radius'] = r.radius_mm


FLAT_SIDES = ('same', 'opposite')
_FLIP = {'UP': 'DOWN', 'DOWN': 'UP'}


def _angles(bends, flip=False):
    """[(angle, direction), ...] of a bend list, sorted; flip: as seen from the other face. A bend with no direction keeps
    'NO DIRECTION', which matches nothing."""
    d = lambda b: b.get('dir') or 'NO DIRECTION'
    return sorted((round(float(b['angle']), 1), _FLIP.get(d(b), d(b)) if flip else d(b)) for b in bends)


def flat_side(face, bends, model_face, model_bends):
    """'same' when a supplied flat's near face is the top view's side of the model, 'opposite' when it shows the other face
    (a mirror image, UP and DOWN swapped), None when it can't be told. The outline with its holes decides, at any quarter
    turn; a blank whose outline is the same from both faces is told by where its bends are and which way they go."""
    from shapely import affinity
    from shapely.geometry import Polygon as SPoly
    def norm(f, bs):
        p = SPoly(_outline(f.outer_wire()), [_outline(w) for w in f.inner_wires()]).buffer(0)
        x0, y0, x1, y1 = p.bounds; c = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
        return affinity.translate(p, *-c), [((np.asarray(b['p0'][:2]) + np.asarray(b['p1'][:2])) / 2 - c, a) for b, a in zip(bs, (_angles([b])[0] for b in bs))]
    (a, ab), (b, bb) = norm(face, bends), norm(model_face, model_bends)
    miss, fits = [], []
    for flip in (False, True):
        m = affinity.scale(a, -1, 1, origin=(0, 0)) if flip else a; mb = [(c * (-1 if flip else 1, 1), k) for c, k in ab]
        ds = []
        for q in range(4):
            r = np.linalg.matrix_power(np.array([[0, -1], [1, 0]]), q)
            left = list(bb)
            for c, (ang, d) in mb:                     # each bend finds its own, within what another K moves it
                k = (ang, _FLIP.get(d, d) if flip else d)
                hit = next((i for i, (o, ok) in enumerate(left) if ok == k and np.linalg.norm(r @ c - o) < 2), None)
                if hit is None:
                    break
                left.pop(hit)
            else:
                left = left or None
            ds.append((affinity.rotate(m, 90 * q, origin=(0, 0)).symmetric_difference(b).area, left is None))
        miss.append(min(d for d, _ in ds)); fits.append(ds)
    lim = .002 * b.area                                # the same limit as the outline difference in unfold_report
    if min(miss) > .05 * b.area:
        return None
    if abs(miss[0] - miss[1]) > lim:
        return FLAT_SIDES[miss[1] < miss[0]]
    fits = [any(ok for d, ok in ds if d <= min(miss) + lim) for ds in fits]
    return 'same' if fits[0] else 'opposite' if fits[1] else None


def unfold_report(sm, g, units=None):
    """where the blank came from, for the check report: {'source': 'model' | 'supplied', 'checked_against_model', 'reason',
    'warnings', 'differences'}. A supplied flat is compared with the unfolded model: size, cut area, holes, bends, and
    bend reliefs the formed model does not have. Also settles which side the flat pattern is seen from (sm['_flat_side'],
    rule 80): the model's own blank always shows the top view's side; a supplied flat is looked at, else sheet_metal
    ['flat_side'] says. None when neither can tell: the sheet then names no side and no bend directions."""
    named = sm.get('flat_side')
    if named not in (None,) + FLAT_SIDES:
        raise ValueError(f"sheet_metal['flat_side'] must be one of {FLAT_SIDES}, got {named!r} (rule 80)")
    r = sm.get('_model'); supplied = sm.get('flat') is not None and sm['flat'] is not sm.get('_unfolded')
    out = dict(source='supplied' if supplied else 'model' if r else None, checked_against_model=bool(r), reason=sm.get('_model_error'),
               warnings=list(r.warnings) if r else [], differences=[])
    sm['_flat_side'] = named if supplied else 'same'
    no_side = ("nobody can tell which side the supplied flat pattern shows, so its sheet names no side and no bend "
               "directions: look, and set sheet_metal['flat_side'] to 'same' or 'opposite'")
    no_dir = [b['id'] for b in sm.get('bends') or [] if not b.get('dir')] if supplied else []
    if no_dir:
        out['warnings'].append(f"no direction was given for {', '.join(no_dir)}, so the bend table prints none: set 'dir' to 'UP' (toward the "
                               "viewer of the flat pattern) or 'DOWN'")
    if supplied and not r and named is None:
        out['warnings'].append(no_side)
    if not (supplied and r):
        return out
    flat = load_flat(sm); diff = out['differences']; bends = list(sm.get('bends') or [])
    size = lambda s: sorted((s.bounding_box().size.X, s.bounding_box().size.Y), reverse=True)
    a, b = size(flat), size(r.flat)
    if max(abs(x - y) for x, y in zip(a, b)) > .1:
        diff.append(f"blank {bend_len(a[0])} x {bend_len(a[1])}, the model unfolds to {bend_len(b[0])} x {bend_len(b[1])}")
    top = lambda s: max(s.faces(), key=lambda f: f.center().Z)
    fa, fb = top(flat), top(r.flat)
    if len(fa.inner_wires()) != len(fb.inner_wires()):
        diff.append(f"{len(fa.inner_wires())} holes, the model has {len(fb.inner_wires())}")
    elif not diff and abs(fa.area - fb.area) > .002 * fb.area:
        diff.append('the cut outline or a hole size is not the same')
    seen = flat_side(fa, bends, fb, r.bends)
    if seen is None and named is None:
        out['warnings'].append(no_side)
    elif seen and named and seen != named:
        diff.append(f"sheet_metal['flat_side'] says {named}, but the flat pattern shows the {'opposite side to' if seen == 'opposite' else 'same side as'} the top view")
    sm['_flat_side'] = seen or named
    flip = sm['_flat_side'] == 'opposite'                  # UP and DOWN are read from the side the flat pattern shows
    have, want = _angles(bends), _angles(r.bends, flip)
    if have != want and (sm['_flat_side'] or have != _angles(r.bends, True)):      # side unknown: right from either side will do
        say = lambda bs: ', '.join(f"{n}X {a:g}° {d}" for (a, d), n in sorted(Counter(bs).items())) or 'none'
        diff.append(f"bends {say(have)}, the model has {say(want)}" + (' seen from the side the flat pattern shows' if flip else ''))
    relief = lambda f, bs, rad: [problem_text(p, units) for p in flat_problems(f, bs, g, rad) if p.get('past') is not None]
    formed = relief(r.flat, r.bends, r.radius_mm)
    if len(formed) > len(relief(flat, bends, sm['_r'])):
        diff.append('the formed model itself fails the relief check: ' + '; '.join(formed))
    return out


# ---------------------------------------------------------------- model problems: draft or override (rule 99)
MODE_CHOICES = ['fix the model first (no drawing)', 'draft', 'override']
DRAFT_STAMP = dwg.DRAFT_STAMP
DRAFT_NOTE = 'DRAFT: THE MODEL FAILS SHEET METAL CHECKS. FIX THE NUMBERED PROBLEMS ON THE FLAT PATTERN SHEET, THEN REDRAW.'
OVERRIDE_NOTE = ('DRAWN AS MODELED ON REQUEST: NOT CHECKED TO SHEET METAL STANDARDS. '
                 'NO TOLERANCES OR STANDARDS APPLY.')


def model_problems(sm, g, units=None):
    """everything about a user's model that fails the sheet metal checks (rules 75, 86): flat-pattern limits
    (holes, flanges, reliefs), bend angles outside 0-180°, and a blank that fits no standard sheet (or its bar). Nothing tied to
    one shop's tooling (die-based limits, the model's bend radius) is checked (the owner, 2026-12-21). [{'what', 'where' (flat XY mm or None), 'value', 'min'}], inches."""
    out = []
    for b in sm.get('bends') or []:
        a = float(b['angle'])
        if not 0 < a <= 180:
            out.append(dict(what=f"bend {b.get('id', '?')} angle {a:g}° is not 0 to 180°", where=None, value=a, min=None))
    if sm.get('flat') is not None:
        flat = load_flat(sm)
        if out and any(p['what'].startswith('bend ') and 'angle' in p['what'] for p in out):
            return out                                   # a bad angle breaks the flat-pattern math below
        bb = flat.bounding_box()
        if g.get('bar'):
            if bar_width(flat, sm.get('bends')) > g['width_mm'] + BAR_SLOP_IN * IN:
                out.append(dict(what=f"flat blank is wider than the {bar_size(g, units)} bar", where=None, value=None, min=None))
        elif stock_fit(bb.size.X, bb.size.Y, units) is None:
            out.append(dict(what='flat blank fits no standard sheet', where=None, value=None, min=None))
        out += flat_problems(flat, list(sm.get('bends') or []), g, sm['radius'] if sm.get('radius') is not None else g['ri_mm'])
    return out


def problem_text(p, units=None, accepted=False):
    """one printed line for a model problem: what, then the model's value and the limit, in the sheet's units. An accepted
    one (rule 99) states the limit and never tells the shop to change the part."""
    u = units_key(units or dwg.UNITS)
    v = lambda x: (places_text(x * IN, 2) if u == 'mm' else _tol_txt(float(places_text(x, 3, 7)), 'in'))
    t = p['what'].upper()
    if p.get('past') is not None:
        verb = 'ADD ONE' if t.startswith('NO ') else 'MAKE IT'
        if p.get('value') is not None:
            r = p['reach']; zone = f"{v(max(r, 0) + 0.0)} PAST" if r > -5e-4 else f"ENDS {v(-r)} INSIDE"
            t += f" ({v(p['value'])} WIDE, {zone} THE BEND ZONE)"
        if accepted:
            return f"{t} (MIN {v(p['min'])} WIDE, {v(p['past'])} PAST THE BEND ZONE)"
        return f"{t}: {verb} AT LEAST {v(p['min'])} WIDE, RUNNING {v(p['past'])} PAST THE BEND ZONE"
    if 'angle' in p['what'] or p['min'] is None:
        return t
    if p['value'] is None:
        return f"{t} (MIN {v(p['min'])})"
    return f"{t}: {v(p['value'])} (MIN {v(p['min'])})" if 'radius' not in p['what'] else \
        f"{t}: MODEL R{v(p['value'])}"


def split_accepted(sm, problems, units=None):
    """rule 99 (the owner, 2026-12-23): (still open, accepted, unused entries). sheet_metal['accepted'] lists the shape
    limits the owner accepted by name: [{'check', 'where', 'by', 'date', 'reason'}]. `check` is the problem's whole printed
    line, its measured value included, and `where` its spot on the flat: an entry covers that one problem as it was
    measured, so a changed value or place stops the drawing again."""
    import datetime
    import settings
    norm = lambda s: ' '.join(str(s).upper().split())
    entries = []
    for i, a in enumerate(sm.get('accepted') or [], 1):
        bad = [k for k in ('check', 'where', 'by', 'date', 'reason') if not a.get(k)]
        if bad:
            raise ValueError(f"sheet_metal['accepted'] entry {i} has no {', '.join(bad)} (rule 99)")
        if len(a['where']) != 2:
            raise ValueError(f"sheet_metal['accepted'] entry {i}: where must be [x, y] on the flat, got {a['where']!r} (rule 99)")
        try:
            day = datetime.date.fromisoformat(str(a['date']))
        except ValueError:
            raise ValueError(f"sheet_metal['accepted'] entry {i}: date must be YYYY-MM-DD, got {a['date']!r} (rule 99)") from None
        if day > datetime.date.today() + datetime.timedelta(days=1):        # one day of slack for time zones
            raise ValueError(f"sheet_metal['accepted'] entry {i}: date {a['date']} is in the future (rule 99)")
        entries.append(dict(a, by=settings.check_initials(a['by']), date=day.isoformat()))
    left, taken, used = [], [], set()
    for p in problems:
        names = {norm(problem_text(p, units)), norm(problem_text(p, units, accepted=True))}
        hit = next((i for i, a in enumerate(entries) if p.get('where') and norm(a['check']) in names
                    and max(abs(float(x) - y) for x, y in zip(a['where'], p['where'])) <= .05), None)
        if hit is None:
            left.append(p)
        else:
            used.add(hit); taken.append(dict(p, **{k: entries[hit][k] for k in ('by', 'date', 'reason')}))
    return left, taken, [a for i, a in enumerate(entries) if i not in used]


def accepted_text(p, units=None):
    return f"{problem_text(p, units, accepted=True)}. ACCEPTED {p['by']} {p['date']}"


def problem_flags(sh, P, problems, s):
    """numbered circles on the flat view at each located problem, matching the MODEL PROBLEMS list (rule 99). Each goes up
    and right of its problem, or to the next spot round it where the circle and its leader miss all text and earlier flags,
    and the circle misses the lines of the hole callouts."""
    from shapely.geometry import LineString as SLine, Point as SPoint, box as sbox
    taken = [sbox(*dwg._text_box(it)) for it in sh.items if it[0] == 'tx' and str(it[3]).strip()]
    lines = [SLine(ld.path) for ld in sh.leaders]
    spots = [np.array([dx * (k + 6), dy * k]) for k in (6.0, 10.0, 15.0) for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1))]
    for i, p in enumerate(problems, 1):
        if not p.get('where'):
            continue
        tip = np.asarray(P(*p['where']), float); rr = 2.8
        lead = lambda o: _circle_lead(tip, tip + o, rr)

        def clear(o):
            ring = SPoint(*(tip + o)).buffer(rr + .4); both = ring.union(SLine(lead(o)))
            return not any(both.intersects(b) for b in taken) and not any(ring.intersects(ln) for ln in lines)
        off = next((o for o in spots if clear(o)), spots[0])
        c = tip + off; taken.append(SPoint(*c).buffer(rr + .4))
        sh.leader(lead(off), name=f'problem flag {i}')       # arrowhead on the problem (DRAWING-RULES 108)
        sh.circle(tuple(c), rr, 'thin'); sh.txt(c[0], c[1], str(i), h=2.6, bold=True)


@dwg.placed(view='bend table')
def bend_note(r_mm, bends=None):
    """the bend note (rule 78): angles come from the model, never assumed. One angle on every bend:
    'ALL BENDS 90°, R.071 INSIDE UNLESS NOTED.'; mixed angles: 'BEND ANGLES PER BEND TABLE. ALL BENDS R.071 INSIDE ...'."""
    angs = sorted({round(float(b['angle']), 3) for b in (bends or [])})
    if r_mm is None:                                       # never a made-up radius
        if not angs:
            return ''
        each = all(b.get('r') is not None for b in bends)
        return (f"ALL BENDS {dwg.dang(angs[0])}. " if len(angs) == 1 else 'BEND ANGLES PER BEND TABLE. ') + \
            ('INSIDE RADII PER BEND TABLE.' if each else 'INSIDE RADIUS NOT READ FROM THE MODEL.')
    if len(angs) == 1:
        return f"ALL BENDS {dwg.dang(angs[0])}, {bend_radius(r_mm)} INSIDE UNLESS NOTED."
    head = 'BEND ANGLES PER BEND TABLE. ' if angs else ''
    return f"{head}ALL BENDS {bend_radius(r_mm)} INSIDE UNLESS NOTED."


def default_part_notes(g, r_mm, units=None, bends=None, override=False, holes=False, cuts=False):
    """MATERIAL, the bends, and where the blank is drawn. Only what the model or the engineer said (rule 79)."""
    bent = bends is None or len(bends) > 0
    note = bend_note(r_mm, bends) if bent else ''
    return [f"MATERIAL: {material_line(g['material'], g, units, tol=not override).replace(chr(10), ', ')}.",
            (note + ' ' if note else '') + "FORMED DIMENSIONS ARE TO OUTSIDE (MOLD LINE) SURFACES AND GOVERN.",
            f"{_openings(holes, cuts) + ' SIZES AND LOCATIONS, ' if holes or cuts else ''}FLAT PATTERN AND BEND TABLE ON THE FLAT PATTERN SHEET."]


edit_notes = dwg.edit_notes


def load_flat(sm):
    if sm.get('_flat') is not None:
        return sm['_flat']
    f = sm['flat']
    if isinstance(f, str):
        from build123d import import_step
        f = import_step(f)
    sols = f.solids() if hasattr(f, 'solids') else [f]
    sm['_flat'] = sols[0] if sols else f
    return sm['_flat']


# ---------------------------------------------------------------- weld symbols (ISO 2553:2019 system B)
WELD_LETTERS = ('a', 'z', 's')


class WeldSymbolError(ValueError):
    """a weld symbol that breaks rules 87-90 (size letter, system)."""


def _weld_len(val, units=None, kind=None):
    """a weld leg or root gap, as given (z.125, not z.13); one worked out from mm keeps 3 places in inches (rule 88)."""
    return dlen(val, u=units, kind=kind, least=3 if units_key(units or dwg.UNITS) == 'in' else 1)


def weld_size(size, units=None):
    """'z' + size: size is ('z', mm) / ('a', mm) / 'z.12' text. Inch sheets take z (leg) only (rule 88)."""
    if size in (None, ''):
        return ''
    if isinstance(size, str):
        letter, rest = size[:1], size[1:]
        txt = size
    else:
        letter, val = size
        rest = _weld_len(val, units); txt = letter + rest
    if letter not in WELD_LETTERS:
        raise WeldSymbolError(f"weld size {size!r}: ISO 2553 sizes start with their letter (z leg, a throat)")
    if units_key(units or dwg.UNITS) == 'in' and letter != 'z':
        raise WeldSymbolError(f"weld size {size!r}: inch drawings give fillet sizes as leg length z (DRAWING-RULES 88)")
    return txt


GROOVE_GAP_H = 2.0        # the root gap inside a butt weld symbol, the groove angle beyond its open end (DRAWING-RULES 90a)
GROOVE_ANGLE_H = 2.3
GROOVE_CLEAR = 0.6        # between those numbers and the symbol's own lines, and between the angle and the symbol's open end


def weld_groove(kind, side, angle=None, gap=None, other_angle=None, units=None):
    """the groove angle and root gap a butt weld symbol carries (DRAWING-RULES 90a): ({-1: arrow side angle, 1: other side
    angle}, gap text or ''). The angle prints on each side that is welded, the root gap once. A fillet has neither and a
    square butt no angle."""
    has = [k for k, v in (('angle', angle), ('other_angle', other_angle), ('gap', gap)) if v is not None]
    if kind == 'fillet' and has:
        raise WeldSymbolError(f"a fillet weld has no groove angle or root gap ({', '.join(has)}): they belong to a square, V or bevel butt weld (DRAWING-RULES 90a)")
    if kind == 'square' and (angle is not None or other_angle is not None):
        raise WeldSymbolError("a square butt weld has no groove angle; it can carry a root gap (DRAWING-RULES 90a)")
    if other_angle is not None and side != 'both':
        raise WeldSymbolError("other_angle is the other side's groove angle of a weld on both sides; one side takes angle (DRAWING-RULES 90a)")
    deg = lambda v: f"{float(v):g}°"
    sides = {'arrow': [-1], 'other': [1], 'both': [-1, 1]}[side]
    angs = {sg: deg(other_angle if sg == 1 and other_angle is not None else angle) for sg in sides} if angle is not None else {}
    if angle is None and other_angle is not None:
        raise WeldSymbolError("other_angle needs angle, the arrow side's groove angle (DRAWING-RULES 90a)")
    return angs, (_weld_len(gap, units) if gap is not None else '')


def weld_symbol(sh, tip, start, kind='fillet', side='arrow', size=None, length='', all_around=False, field=False,
                tail='', contour=None, ref_len=28.0, direction=1, other_size=None, units=None, tail_box=False,
                angle=None, gap=None, other_angle=None):
    """ISO 2553 system B: one reference line; symbol below = arrow side, above = other side, both = both sides.
    kind: fillet | square | V | bevel. tail_box frames the tail text (the weld number W1 ... of a weld table, rule 103).
    angle (groove, deg), gap (root, mm), other_angle (a weld on both sides with two angles): on the symbol itself
    (rule 90a), the gap inside it and the angle beyond its open end. A symbol with a gap is drawn as large as the
    number inside it needs. Returns the bounding box (page mm)."""
    tip = np.asarray(tip, float); s = np.asarray(start, float)
    h = 3.4
    if kind not in ('fillet', 'square', 'V', 'bevel'):
        raise WeldSymbolError(f"weld kind {kind!r}: use fillet, square, V or bevel")
    sz = weld_size(size, units); osz = weld_size(other_size, units) if other_size else sz
    angs, gp = weld_groove(kind, side, angle, gap, other_angle, units)
    c = GROOVE_CLEAR; wg = _tw(gp, GROOVE_GAP_H) if gp else 0.0
    hs = h; half0 = half = {'fillet': h / 2, 'square': 0.8, 'V': h * 0.55, 'bevel': h / 2}[kind]
    if gp:      # the symbol grows until the gap's number stands inside it clear of its lines
        if kind == 'square':
            half = max(half0, wg / 2 + c)
        elif kind == 'V':
            hs = max(h, (wg + 2 * c * 1.15) / 1.1 + GROOVE_GAP_H); half = hs * 0.55
        else:
            hs = max(h, wg + c + c * 1.42 + GROOVE_GAP_H); half = hs / 2
    grow = half - half0
    wa = max((_tw(a, GROOVE_ANGLE_H) for a in angs.values()), default=0.0)
    room = max(2.6 + max(_tw(sz, 2.3), _tw(osz, 2.3)) + h / 2 + grow + 1.0,     # size text clears the all-around circle and arrow line
               (wa / 2 + (4.4 if field else 2.4)) if angs else 0.0)             # and the angle the field flag
    xm = s[0] + direction * max(ref_len * 0.5, room)
    ref_len = max(ref_len, abs(xm - s[0]) + h / 2 + grow + 4 + (_tw(length, 2.3) + 1 if length else 0), abs(xm - s[0]) + wa / 2 + 2)
    e = s + [direction * ref_len, 0]
    sh.leader([tip, s], name=f'weld symbol {tail or sz}', on=e)      # the arrow line: the one leader arrowhead (DRAWING-RULES 108); the reference line is its level part (108a)
    sh.line(s, e, 'vis')
    sides = {'arrow': [-1], 'other': [1], 'both': [-1, 1]}[side]
    for sg in sides:
        y = s[1]
        if kind == 'fillet':      # vertical leg always on the left
            sh.pl([(xm - h / 2, y), (xm - h / 2, y + sg * h), (xm + h / 2, y)], 'vis')
        elif kind == 'square':
            sh.line((xm - half, y), (xm - half, y + sg * hs), 'vis'); sh.line((xm + half, y), (xm + half, y + sg * hs), 'vis')
        elif kind == 'V':
            sh.pl([(xm - half, y + sg * hs), (xm, y), (xm + half, y + sg * hs)], 'vis')
        else:
            sh.pl([(xm - half, y + sg * hs), (xm - half, y), (xm + half, y + sg * hs)], 'vis')
        out = hs      # how far this side reaches from the reference line
        if contour == 'flat':
            out = hs + 1.0; sh.line((xm - h * 0.7 - grow, y + sg * out), (xm + h * 0.7 + grow, y + sg * out), 'vis')
        if gp and sg == sides[-1]:      # once: on the other side of a weld on both sides
            gx = xm if kind != 'bevel' else xm - half + c + wg / 2
            gy = hs - GROOVE_GAP_H / 2 if kind != 'square' else c + GROOVE_GAP_H / 2
            sh.txt(gx, y + sg * gy, gp, h=GROOVE_GAP_H)
        if sg in angs:
            sh.txt(xm, y + sg * (out + c + GROOVE_ANGLE_H / 2), angs[sg], h=GROOVE_ANGLE_H)
            out += c + GROOVE_ANGLE_H
        t = sz if sg == -1 else osz
        if t:
            sh.txt(xm - h / 2 - grow - 1.0, y + sg * h / 2, t, h=2.3, ha='right')
        if length:
            sh.txt(xm + h / 2 + grow + 1.0, y + sg * h / 2, length, h=2.3, ha='left')
    if all_around:
        sh.circle(s, 1.4, 'vis')
    if field:
        sh.line(s, s + [0, 5], 'vis'); sh.tri([s + [0, 5], s + [direction * 3.2, 4.0], s + [0, 3.0]])
    if tail:
        sh.line(e, e + [direction * 2.2, 2.2], 'vis'); sh.line(e, e + [direction * 2.2, -2.2], 'vis')
        sh.txt(e[0] + direction * 3.2, e[1], tail, h=2.2, ha='left' if direction > 0 else 'right', bold=tail_box)
        if tail_box:
            a = e[0] + direction * 2.6; b = e[0] + direction * (3.8 + _tw(tail, 2.2) * 1.2)
            sh.pl([(a, e[1] - 2.0), (b, e[1] - 2.0), (b, e[1] + 2.0), (a, e[1] + 2.0)], 'vis', closed=True)
    xs = [s[0], e[0] + direction * (3.2 + _tw(tail, 2.2) if tail else 0), tip[0]]
    far = max(5.0, hs + (1.0 if contour == 'flat' else 0) + (c + GROOVE_ANGLE_H if angs else 0) + 0.5)
    return (min(xs), min(s[1], tip[1]) - far, max(xs), max(s[1], tip[1]) + far)


def weld_key(sh, x, y, units=None):
    """the small weld symbol key (rule 94): arrow side, other side, intermittent. It explains the symbols and names no process."""
    mm = units_key(units or dwg.UNITS) == 'mm'
    z = 'z' + _weld_len(3.0 if mm else .125 * IN, units, 'sample')
    il = '3 x ' + dlen(25.0 if mm else IN, u=units, kind='sample') + ' (' + dlen(50.0 if mm else 2 * IN, u=units, kind='sample') + ')'
    sh.txt(x, y + 9, 'WELD SYMBOL KEY (ISO 2553 SYSTEM B)', h=2.3, ha='left', bold=True)
    kx = x + 25
    weld_symbol(sh, (kx - 8, y - 6), (kx, y), 'fillet', 'arrow', z, ref_len=26, units=units)
    sh.txt(kx + 8, y - 9, 'ARROW SIDE', h=2.0, ha='left')
    weld_symbol(sh, (kx + 56, y - 6), (kx + 64, y), 'fillet', 'other', z, ref_len=26, units=units)
    sh.txt(kx + 72, y - 9, 'OTHER SIDE', h=2.0, ha='left')
    weld_symbol(sh, (kx - 8, y - 24), (kx, y - 18), 'fillet', 'arrow', z, length=il, ref_len=40, units=units)
    sh.txt(kx + 6, y - 27, 'INTERMITTENT: n x l (e), e = GAP', h=2.0, ha='left')


# ---------------------------------------------------------------- cut list and weldment drawing
CUT_COLS = (10, 9, 42, 70, 16, 14, 14)


def cut_rows(items, units=None):
    rows = []
    for it in items:
        L = it.get('length')
        a = it.get('angles')
        with dwg.placed(view='cut list', name=str(it['item'])):
            cut = dlen(L, u=units) if L else '-'
        rows.append([str(it['item']), str(it.get('qty', 1)), it.get('desc', ''), it.get('stock', ''), cut, f"{a[0]:g}°" if a else '-', f"{a[1]:g}°" if a else '-'])
    return rows


CUT_READS = ('up', 'down')


def cut_reads(spec):
    """which way this drawing's cut list reads (rule 93): up unless the drawing's own spec says `cut_list_reads: 'down'`."""
    r = spec.get('cut_list_reads') or 'up'
    if r not in CUT_READS:
        raise ValueError(f"{spec.get('pn')}: cut_list_reads is 'up' (the default) or 'down', not {r!r} (DRAWING-RULES 93)")
    return r


def cut_list(sh, x0, ytop, items, units=None, reads='up'):
    """ITEM | QTY | DESCRIPTION | MATERIAL / STOCK | LENGTH | ANGLE 1 | ANGLE 2 (rule 93). It reads from the bottom up like
    the parts list (the owner, 2026-12-26): headings at the bottom, item 1 just above them. reads 'down': one drawing's
    own setting, headings on top. The box and the CUT LIST title on top of it are the same either way."""
    y = table(sh, x0, ytop, CUT_COLS, ['ITEM', 'QTY', 'DESCRIPTION', 'MATERIAL / STOCK', 'LENGTH', 'ANGLE 1', 'ANGLE 2'],
              cut_rows(items, units), title='CUT LIST', h=2.0, reads=reads, row_at=sh.anch.setdefault('cut', {}))
    sh.txt(x0, ytop + 1.5, 'LENGTH = LONG POINT TO LONG POINT. ANGLE = CUT ANGLE FROM SQUARE (0° = SQUARE).', h=2.0, ha='left', va='bottom')
    return y


PROCESS_NAMES = {'135': 'MAG', '141': 'TIG'}               # ISO 4063 numbers read from the standard's own list


def weld_notes(processes=(), quality=None):
    """the weldment notes (rules 89, 91): how to read the symbols. processes and quality print only when the engineer gave them."""
    nos = [str(p) for p in dict.fromkeys(processes) if str(p).isdigit()]
    known = ', '.join(f"{p} = {PROCESS_NAMES[p]}" for p in nos if p in PROCESS_NAMES)
    return ['WELD SYMBOLS PER ISO 2553:2019, SYSTEM B: SYMBOL BELOW THE REFERENCE LINE = ARROW SIDE, ABOVE = OTHER SIDE.',
            'FILLET SIZES ARE LEG LENGTH (z).' + (f" PROCESS NUMBERS PER ISO 4063{f' ({known})' if known else ''}." if nos else '')
            + (f" WELD QUALITY {quality}." if quality else ''),
            'GENERAL TOLERANCES FOR THE WELDED ASSEMBLY: SEE TOLERANCE BLOCK.']


def _circle_lead(tip, c, r):
    """the leader of a balloon or problem flag: off the part at an angle, then level into the circle's near side (DRAWING-RULES 108a)."""
    s = 1 if c[0] >= tip[0] else -1
    return dwg.bent(tip, (c[0] - s * r, c[1]), s)


def _balloon(sh, n, c, tip):
    c = np.asarray(c, float); r = 3.6
    sh.circle(c, r, 'vis'); sh.leader(_circle_lead(tip, c, r), name=f'balloon {n}')       # arrowhead on the item, never a dot (DRAWING-RULES 108)
    sh.txt(c[0], c[1], str(n), h=3.0, bold=True)


WELD_KINDS = {'fillet': 'FILLET', 'square': 'SQUARE BUTT', 'V': 'SINGLE V', 'bevel': 'SINGLE BEVEL'}
WELD_COLS = (12, 36, 14, 15, 13, 9, 15)        # 114 mm, right column above the cut list (rule 103)


def _weld_key(w, process=None):
    return (w.get('kind', 'fillet'), w.get('side', 'arrow'), repr(w.get('size')), repr(w.get('other_size')),
            str(w.get('length', '')), w.get('process', process), w.get('angle'), w.get('gap'), w.get('other_angle'), w.get('contour'),
            bool(w.get('all_around')), bool(w.get('field')))


def weld_rows(welds, process=None, units=None):
    """the weld table (rule 103): identical welds share one number W1, W2 ... (in order of first appearance) and one row;
    QTY adds up their places; PROCESS is '-' until the engineer gives one. Groove angle and root gap are on the symbol, not
    here (rule 90a); welds that differ only in those still get their own number. Returns (numbers per weld, rows)."""
    keys, rows, nums = {}, [], []
    for w in welds:
        k = _weld_key(w, process)
        if k not in keys:
            keys[k] = len(rows)
            sz = weld_size(w.get('size'), units); osz = weld_size(w.get('other_size'), units) if w.get('other_size') else sz
            side = w.get('side', 'arrow')
            typ = WELD_KINDS[w.get('kind', 'fillet')] + (', FLUSH' if w.get('contour') == 'flat' else '') + \
                (', ALL AROUND' if w.get('all_around') else '') + (', FIELD' if w.get('field') else '')
            rows.append([f"W{len(rows) + 1}", typ, {'arrow': 'ARROW', 'other': 'OTHER', 'both': 'BOTH'}[side],
                         (f"{sz}/{osz}" if side == 'both' and osz != sz else sz) or '-', str(w.get('length') or 'FULL'), 0,
                         str(w.get('process', process) or '-')])
        i = keys[k]; rows[i][5] += int(w.get('places') or 1); nums.append(rows[i][0])
    for rw in rows:
        rw[5] = str(rw[5])
    return nums, rows


def weld_table(sh, x0, ytop, rows):
    """WELD | TYPE | SIDE | SIZE | LENGTH | QTY | PROCESS (rule 103). Returns the bottom y."""
    y = table(sh, x0, ytop, WELD_COLS, ['WELD', 'TYPE', 'SIDE', 'SIZE', 'LENGTH', 'QTY', 'PROCESS'], rows, title='WELD TABLE', h=2.0)
    sh.txt(x0, ytop + 1.5, 'WELD NO. IN EACH SYMBOL TAIL. QTY = PLACES.', h=2.0, ha='left', va='bottom')
    return y


TABLE_LINE = 5.0           # the line of small text over the cut list and the weld table
PICTURE_MIN = 50.0         # the trimetric view gets at least this much height before the weld table moves beside the cut list
BESIDE_TOP = 116.0         # a table left of the cut list stays under the front view and its sizes


def weldment_tables(n_cut, n_weld=None):
    """where a weldment sheet's tables go (rule 93a; the owner, 2026-12-31 and 2027-01-01: in the parts list's place, with the same small
    gap, "or where it fits"): the cut list against the right border, KEEP_GAP above the title block; the weld table the same gap
    above it. When that leaves the trimetric view too little room, the weld table stands left of the cut list instead.
    Returns dict(cut=(x0, ytop), weld=(x0, ytop) or None, top=highest y used at the right, notes_w=width left for the notes)."""
    right = PW - dwg.FRAME_M; tall = lambda n: (n + 2) * 4.6      # title, headings and n rows
    cx = right - sum(CUT_COLS); base = dwg.floor_under(cx, right, PH, dwg.keepouts(1)); ct = base + tall(n_cut); out = dict(cut=(cx, ct), weld=None, top=ct + TABLE_LINE, notes_w=128)
    if n_weld is not None:
        wt = ct + TABLE_LINE + dwg.KEEP_GAP + tall(n_weld); wx = right - sum(WELD_COLS)
        bx = cx - dwg.KEEP_GAP - sum(WELD_COLS); bt = base + tall(n_weld)
        if PH - 40 - (wt + TABLE_LINE + 8) < PICTURE_MIN and bt + TABLE_LINE <= BESIDE_TOP:
            out.update(weld=(bx, bt), notes_w=bx - 14 - dwg.KEEP_GAP - 9)      # 9: what the numbers in front of the notes take
        else:
            out.update(weld=(wx, wt), top=wt + TABLE_LINE)
    return out


def _text_problems(spec, sh):
    """text over text, or a line through text, on the weldment sheet (rule 13a), as on every other drawing (rule 109)."""
    import draftcheck
    try:
        out = [dict(w, sheet=1) for w in draftcheck.text_overlaps(sh)]
    except Exception as e:      # never lose a drawing over the check itself
        out = [dict(draftcheck.failed(e), sheet=1)]
    if out:
        print(f"WARNING: {spec['pn']}: {len(out)} drafting-practice problem(s) (DRAWING-RULES 109): {[(w['problem'], w['dim']) for w in out[:8]]}")
    return out


def make_weldment(spec, out_pdf, png_prefix=None):
    """Weldment drawing; every size prints the model's own number (DRAWING-RULES 50a). See _make_weldment."""
    import typed
    dwg.old_keys(spec)
    with dwg.printed_sizes(typed.load(spec), typed.added(spec), typed.shown(spec)):
        return _make_weldment(spec, out_pdf, png_prefix)


def _make_weldment(spec, out_pdf, png_prefix=None):
    """Weldment drawing (rules 87-97, CAD-RULES 31): front, top, right and a trimetric of the welded pieces, weld symbols
    (ISO 2553 system B), balloons, cut list, weld symbol key, weld notes and the weldment tolerance block.
    spec: pn, title, file (source model name), units, weld_process and weld_quality (the engineer's, e.g. '135' and 'ISO 5817-C'; left out, neither prints),
    items [{item, qty, desc, stock, length (mm), angles (a1, a2), shapes [solids], balloon (x, y, z), balloon_off (dx, dy)}],
    welds [{view, at (x, y, z), ref (dx, dy) page offset of the reference line start from the tip, kind, side, size (('z', mm)),
    other_size, length, all_around, field, places, process, contour, angle (groove, deg), gap (root, mm) and other_angle (the other
    side's, a weld on both sides with two angles): on the symbol itself, rule 90a}],
    weld_table (True: number the welds W1 ... in the symbol tails and list them in a weld table, rule 103),
    dims [(orient, view, p1, p2, offset_mm, text?)], notes."""
    from build123d import Compound
    dwg.scales.load(spec)      # scales a person typed, '1:12' (DRAWING-RULES 44b)
    units = dwg.apply_units(spec, spec.get('file'))   # follows the model's STEP file, else spec 'units' (DRAWING-RULES 43)
    if units is None:
        raise dwg.UnitsUnknown(f"{spec.get('pn')}: weldment drawing needs the model's units (weld sizes, cut lengths); "
                               "set the model's units or spec 'units' after checking the model (DRAWING-RULES 43)")
    proj = dwg.projection_key(spec.get('projection'))   # third (default) or first (DRAWING-RULES 46); raises BadProjection
    dwg.refuse_angled(spec['pn'], [f"a dimension on the {d[1]} view" for d in spec.get('dims') or [] if not dwg.square_view(d[1])]
                      + [f"a weld symbol on the {w['view']} view" for w in spec.get('welds') or [] if not dwg.square_view(w.get('view', 'front'))])
    dwg.refuse_two_sets(spec)
    check_tol(spec.get('tol'), spec.get('units'))
    src = source_name(spec.get('source') or spec.get('file', ''))
    import bomcheck, revcompare
    bomcheck.check_own(spec); bomcheck.check(spec['pn'], spec['items'], numbers=False)   # every piece has a description (DRAWING-RULES 102)
    reads = cut_reads(spec)                                # bottom up unless this drawing says 'down' (rule 93)
    process = spec.get('weld_process')                     # the engineer's, for every weld that has none of its own (rule 89)
    revrows, rev, revsrc = resolve_revlog(spec, spec.get('file'))
    proc_ck = dwg.check_process(spec, 'weldment', rev)   # asked before the first drawing (DRAWING-RULES 58a)
    import threads
    dwg.REAL_FACETS[0] = bool(spec.get('real_facets')); threads.forget(); dwg.forget_solids()
    import meshparts
    its, mesh_parts = meshparts.ready(spec['pn'], spec['items'])      # never held (DRAWING-RULES 16g)
    items_, thr, thr_left = threads.swapped(dict(items=its))      # modeled threads draw as the thread symbol (DRAWING-RULES 16b)
    shapes = [s for it in items_['items'] for s in (it.get('shapes') or [])]
    asm = Compound(children=shapes)
    bb = asm.bounding_box(); W, D, H = bb.size.X, bb.size.Y, bb.size.Z
    items = sorted(its, key=lambda it: int(it['item']))
    welds = list(spec.get('welds', []))
    wt = bool(spec.get('weld_table'))
    for w in welds:      # before the heavy work: a fillet with a groove angle, a square butt with one (rule 90a)
        weld_groove(w.get('kind', 'fillet'), w.get('side', 'arrow'), w.get('angle'), w.get('gap'), w.get('other_angle'), units)
    wnums, wrows = weld_rows(welds, process, units) if wt else ([], [])
    place = weldment_tables(len(items), len(wrows) if wt else None); top = place['top']
    room = min(170 / max(W + D, 1), (262 - 122 - 38) / max(H + D, 1)); s = spec.get('scale') or pick_scale(room)
    cr = dwg.company_row(spec)   # whose design (DRAWING-RULES 43)
    info = dict(title=spec['title'], pn=spec['pn'], material='SEE CUT LIST', units=units, source=src, rev=dwg.rev_box(spec, rev),
                revlog=revrows, company=cr['company'], logo=cr['logo'], drawn=spec['_drawn'], approved=spec.get('approved'), date=spec['_approval']['date'],
                scale=scale_str(s), tol=spec.get('tol') or weldment_tol_block(units, spec.get('process')), projection=proj)
    sh = Sheet(); frame(sh, info, 1, 1)
    # same box either way: third angle puts the top view above the front and the right view to its right; first angle
    # puts the top view below the front and the right view to its left (DRAWING-RULES 46)
    if proj == 'first':
        fx = 40 + D * s + 70 + W * s / 2; fy = 122 + D * s + 30 + H * s / 2
        V = {'front': View(asm, 'front', s).place(fx, fy)}
        V['top'] = View(asm, 'top', s).place(fx, 122 + D * s / 2)
        V['right'] = View(asm, 'right', s).place(40 + D * s / 2, fy)
    else:
        fx = 40 + W * s / 2; fy = 122 + H * s / 2
        V = {'front': View(asm, 'front', s).place(fx, fy)}
        V['top'] = View(asm, 'top', s).place(fx, fy + H * s / 2 + 30 + D * s / 2)
        V['right'] = View(asm, 'right', s).place(fx + W * s / 2 + 70 + D * s / 2, fy)
    iso = View(asm, 'iso', 1.0)
    box_w, box_h = 150, (PH - 10 - 30) - (top + 8)
    iroom = min(box_w / iso.w, box_h / iso.h); isc = spec.get('iso_scale') or pick_scale(iroom)
    V['iso'] = View(asm, 'iso', isc).place(345, top + 8 + box_h / 2)
    for v in V.values():
        v.draw(sh)
    dwg.scales.note(sh, 'SHEET', s, [V[k].bbox() for k in ('front', 'top', 'right')], room, (0, 99 if spec.get('notes') or welds else 0, PW, PH))
    dwg.scales.note(sh, 'TRIMETRIC', isc, [V['iso'].bbox()], iroom)
    if isc != s:
        x0, y0, x1, y1 = V['iso'].bbox(); sh.txt((x0 + x1) / 2, y0 - 4, f"SCALE {scale_str(isc)}", h=2.6, va='top')
    from part import model_points
    at_model = model_points(asm) if spec.get('dims') else None      # a hand-typed point goes to the model's own (rule 50a)
    for d in spec.get('dims', []):
        orient, vn, p1, p2, off = d[:5]; p1, p2 = at_model(p1), at_model(p2)
        a, b = V[vn].P(p1), V[vn].P(p2)
        at = (min(a[1], b[1]) + off if off < 0 else max(a[1], b[1]) + off) if orient == 'h' else \
             (min(a[0], b[0]) + off if off < 0 else max(a[0], b[0]) + off)
        L = abs((V[vn].uv(p2) - V[vn].uv(p1))[0 if orient == 'h' else 1])      # from the model, not the page
        own = dwg.size_at(vn, 'X' if orient == 'h' else 'Y', L); t = d[5] if len(d) > 5 else own
        if w := dwg.typed_differs(t, [L]):
            dwg.note_wrong(t, w, own)
        dim_lin(sh, a, b, orient, at, t)
    boxes = []
    for i, w in enumerate(welds):
        tip = V[w.get('view', 'front')].P(w['at']); st = tip + np.asarray(w['ref'], float)
        tail = wnums[i] if wt else \
            ' '.join(x for x in (str(w.get('process', process) or ''), f"{w['places']} PL" if w.get('places') else '') if x)
        boxes.append(weld_symbol(sh, tip, st, w.get('kind', 'fillet'), w.get('side', 'arrow'), w.get('size'),
                                 w.get('length', ''), w.get('all_around', False), w.get('field', False), tail,
                                 w.get('contour'), w.get('ref_len', 28.0), w.get('direction', 1), w.get('other_size'), units,
                                 tail_box=wt, angle=w.get('angle'), gap=w.get('gap'), other_angle=w.get('other_angle')))
    nb = 0
    for it in items:
        if it.get('balloon') is not None:
            tip = V['iso'].P(it['balloon']); _balloon(sh, it['item'], tip + np.asarray(it.get('balloon_off', (20, 10)), float), tip); nb += 1
    cut_list(sh, *place['cut'], items, units, reads)
    if wt:
        weld_table(sh, *place['weld'], wrows)
    notes = edit_notes(list(spec.get('notes') or weld_notes([p for p in (w.get('process', process) for w in welds) if p], spec.get('weld_quality'))), spec.get('notes_edit'), spec.get('notes_add'))
    from part import trim_notes
    notes, refused, trimmed = trim_notes(spec['pn'], notes)      # no edge-break or deburr wording (DRAWING-RULES 19)
    notes = dwg.made_from_note(dict(spec, notes=notes))      # the second of two drawings names the first (DRAWING-RULES 58b)
    notes = dwg.finish_note(dict(spec, notes=notes))      # the finish is a note (DRAWING-RULES 43)
    notes_block(sh, 14, 98, notes, h=2.3, width=place['notes_w'])
    weld_key(sh, 15, 45, units)
    lay = layout_problems(sh, 1); tsc = dwg.typed_scales([sh], lay)
    dwg.check_typed(spec['pn'], [sh])
    render([sh], out_pdf, None, png_prefix)
    extra = dict(sheets=1, projection=proj, weld_system='ISO 2553:2019 system B', welds=len(welds),
                 weld_table=wrows if wt else None, weld_numbers=wnums if wt else None,
                 cut_list=cut_rows(items, units), cut_list_reads=reads, cut_list_order_problems=bomcheck.cut_order_problems(sh, reads), balloons=nb, not_ballooned_items=[it['item'] for it in items if it.get('balloon') is None],
                 layout_overlaps=lay, **tsc, revlog_date_problems=spec.get('_revlog_date_problems', []), approval=spec.get('_approval'),
                 company_row=cr['report'], notes_refused=refused, notes_trimmed=trimmed, threads=[t.row() for t in thr], thread_warnings=thr_left,
                 mesh_parts=mesh_parts, **gate.from_spec(spec, 'weldment'), drafting_warnings=_text_problems(spec, sh), **dwg.size_checks([sh], info['tol']), **proc_ck)
    extra.update(revcompare.report(out_pdf, spec, rev, info['tol'], extra.get('added_tolerances'), notes, items, triangles=False))      # a weldment sheet has no triangles yet
    spec['_checks'] = write_checks(out_pdf, spec['pn'], None, notes, info['tol'], extra)
    if lay:
        raise LayoutOverlap(f"{spec['pn']}: {len(lay)} item(s) touch the title block, tolerance block, rev log or border: {lay[:3]}" + dwg.scales.hint(tsc))
    revcompare.raise_if_problems(spec['pn'], spec['_checks'])
    return s
