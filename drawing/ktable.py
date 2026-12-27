"""The user's own K factor table (DRAWING-RULES 83a; the owner, 2026-12-26: "stick with a general rule of thumb but
allow the user to change it as needed").

One small text file, `k-factors.csv`, that a person edits by hand (Notepad, Excel):

    material,thickness,k
    any,,0.44                  every metal, every thickness
    steel,,0.42                every steel (hot rolled, cold rolled, galvanized)
    cold rolled,16 GA,0.41     one metal at one gauge
    5052,0.090 in,0.43         a thickness in inches ...
    304,1.5 mm,0.45            ... or in mm
    copper,,0.40               a metal with no usual K gets one here

How SOLIDWORKS and Fusion keep it, and what was copied (help pages read 2026-12-26):
  - SOLIDWORKS: a gauge table is one text or Excel file per material, with one K factor, kept in a folder outside the
    part (`install_dir\\lang\\<language>\\Sheet Metal Gauge Tables`); a K typed on the part or on one bend wins over it.
  - Fusion: a sheet metal rule is a named row (material label, thickness, bend radius, one K factor) in a library shared
    by the team; the built-in rules can't be edited, a copy can.
  So here: one file, one K per row, the row picked by metal and thickness, and a K given for the part wins.

Where the file is looked for, first found wins (one file is used, files are never mixed):
  1. `sheet_metal['k_table']` in the spec: a path (False: use no table for this drawing)
  2. the environment: HBCAD_K_TABLE
  3. the working project: `k-factors.csv` from the drawing script's folder, the current folder or the STEP's folder up
     to the repo's .git (the same walk as handbuilt-cad.toml)
  4. the models home: `<MODELS_DIR>/k-factors.csv` (MODELS_DIR, else local.toml [paths] models_dir)
Never inside this plugin. With no file, nothing changes.

Which row wins for a part: its own metal at its own thickness, its own metal at any thickness, its family (a plain
`steel` or `aluminum` row) at its thickness, its family at any thickness, `any` at its thickness, `any`.
A file that can't be read as above stops the drawing with the line number: a K the user typed is never dropped silently.
"""
import csv
import io
import os
import re

import settings

FILE = 'k-factors.csv'
ENV = 'HBCAD_K_TABLE'
ANY = ('', 'any', 'all', '*')
SLOP_MM = 0.005                                  # number noise between a typed thickness and the model's
FAMILY = {'steel_hr': 'steel', 'steel_cr': 'steel', 'galv': 'steel', 'al6061': 'aluminum'}
TEMPLATE = os.path.join(settings.ROOT, 'templates', FILE)


class KTableError(ValueError):
    """the user's K factor table can't be read; the message names the file and the line."""


def models_home(root=settings.ROOT, environ=None):
    environ = os.environ if environ is None else environ
    v = environ.get('MODELS_DIR') or (settings.read_local(root).get('paths') or {}).get('models_dir')
    return os.path.expanduser(str(v)) if v else None


def find(spec=None, environ=None, root=settings.ROOT, starts=None):
    """the K table file for this drawing, or None. See the module text for the order."""
    environ = os.environ if environ is None else environ
    sm = (spec or {}).get('sheet_metal') or {}
    given = sm.get('k_table')
    if given is False:
        return None
    for p, what in ((given, "sheet_metal['k_table']"), (environ.get(ENV), ENV)):
        if p:
            p = os.path.expanduser(str(p))
            if not os.path.isfile(p):
                raise KTableError(f"{what} names a K factor table that is not there: {p}")
            return p
    p = settings.project_file(spec, starts, name=FILE)
    if p:
        return p
    home = models_home(root, environ)
    p = os.path.join(home, FILE) if home else None
    return p if p and os.path.isfile(p) else None


def _thickness(text, mk, material, where):
    """mm of a typed thickness: '16 GA' (that metal's gauge table), '0.090 in', '1.5 mm'; '' = any (None)."""
    import sheetmetal as SM
    s = ' '.join(str(text).split()).lower()
    if s in ANY:
        return None
    m = re.fullmatch(r'(\d*\.?\d+)\s*(mm|in|inch|")', s)
    if m:
        return float(m.group(1)) * (1.0 if m.group(2) == 'mm' else 25.4)
    if re.fullmatch(r'\d+\s*(ga|gauge)', s):
        if mk is None:
            raise KTableError(f"{where}: a gauge needs its metal ({text!r} is a different thickness in steel, galvanized and stainless); name the material, or give the thickness in mm or in")
        try:
            return SM.gauge(material, s)['t_mm']
        except SM.GaugeError as e:
            raise KTableError(f"{where}: {e}") from e
    raise KTableError(f"{where}: thickness {text!r} needs its unit: write it like '16 GA', '0.090 in' or '1.5 mm', or leave it empty for every thickness")


def read(path):
    """rows of a K table file: [{'material': metal key or None (any), 'family': bool, 't_mm': mm or None (any), 'k', 'line'}]."""
    import sheetmetal as SM
    try:
        with open(path, encoding='utf-8-sig', newline='') as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise KTableError(f"K factor table {path} can't be read: {e}") from e
    first = next((ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith('#')), '')
    delim = ';' if ';' in first and ',' not in first else ('\t' if '\t' in first and ',' not in first else ',')
    rows = []
    for n, cells in enumerate(csv.reader(io.StringIO(text), delimiter=delim), 1):
        cells = [c.strip() for c in cells]
        if not any(cells) or cells[0].startswith('#'):
            continue
        where = f"{path} line {n}"
        if cells[0].lower() == 'material' and not rows:
            continue                                                 # the heading
        if len(cells) < 3 or not cells[2]:
            raise KTableError(f"{where}: needs three values, material,thickness,k (thickness may be empty), got {','.join(cells)!r}")
        mat = ' '.join(cells[0].split())
        if mat.lower() in ANY:
            mk, family = None, False
        else:
            try:
                q = SM.read_material(mat)
            except SM.GaugeError as e:
                raise KTableError(f"{where}: material {mat!r} is not a metal the bend table knows; use one of: any, steel, hot rolled, "
                                  "cold rolled, galvanized, stainless, 304, aluminum, 5052, 6061, copper") from e
            mk = q['key']; family = mk in FAMILY.values() and not q['spec']      # plain 'steel' / 'aluminum', no grade named
        try:
            k = float(cells[2])
        except ValueError:
            raise KTableError(f"{where}: K {cells[2]!r} is not a number") from None
        if not 0 < k < 1:
            raise KTableError(f"{where}: K {cells[2]} is out of range; a K factor is between 0 and 1 (usually .3 to .5)")
        rows.append(dict(material=mk, family=family, t_mm=_thickness(cells[1], mk, mat, where), k=k, line=n))
    return rows


def lookup(rows, mk, t_mm):
    """the row for a metal at a thickness, or None. The order is in the module text; in a tie the later line wins,
    so a person can add a line at the bottom to change a value."""
    def rank(r):
        thick = r['t_mm'] is not None
        if thick and (t_mm is None or abs(r['t_mm'] - t_mm) > SLOP_MM):
            return None
        if r['material'] == mk:
            return (0 if thick else 1)
        if r['material'] is not None and r['family'] and FAMILY.get(mk) == r['material']:
            return (2 if thick else 3)
        if r['material'] is None:
            return (4 if thick else 5)
        return None
    best = None
    for r in rows:
        q = rank(r)
        if q is not None and (best is None or q <= best[0]):
            best = (q, r)
    return best[1] if best else None


def k_for(spec, mk, t_mm, environ=None, root=settings.ROOT):
    """(K, file, line) from the user's table for this drawing's metal and thickness, or None when there is no table or
    no row fits (the usual K is used then)."""
    path = find(spec, environ, root)
    if not path:
        return None
    r = lookup(read(path), mk, t_mm)
    return (r['k'], path, r['line']) if r else None
