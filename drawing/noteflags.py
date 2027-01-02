"""Numbered note flags (DRAWING-RULES 101; the owner 2026-12-21).

A note flag is a flag pentagon (a box holding the note number, with a point on the end the leader leaves from) and a
leader whose tip sits on the thing the note is about: a feature, edge or part in a view. The number is one note in the
NOTES block on the SAME sheet. A flag never points at a note and never names a note on another sheet. Every annotation
type has its own shape: balloons are circles, revision marks are triangles, note flags are flag pentagons.

Declare flags in `spec['note_flags']`, one entry per flag:

    {"note": 3, "view": "front", "at": [x, y, z]}   a model point (mm) as seen in that view (front/top/right/iso)
    {"note": 3, "page": [x, y]}                     a page point (mm)
    optional: "sheet": 2 (default 1; part drawings count their extra sheets from 2), "side": "NE" (preferred side)

The flag goes in the nearest free spot round its tip (the revision-mark placer: it touches no line, text, triangle, the
frame or the title block). `apply()` returns the report for `<pdf>.checks.json`: `note_flags` (placed count) and
`note_flag_problems` (a number with no such note on that sheet, a tip that is not on the sheet, no free spot). Any
problem makes `ok` false and the build raises NoteFlagError.
"""
import math

import numpy as np
from shapely.geometry import LineString, Polygon

import dwg
import revmarks as RM

FLAG_H = 5.0       # pentagon height, mm
FLAG_PT = 2.2      # length of the point, mm
TEXT_H = 2.6


class NoteFlagError(ValueError):
    """a note flag that names no note on its sheet, has no tip on the sheet, or found no free spot."""


def flag_shape(cx, cy, number, point_left=True):
    """the pentagon's corners round its centre: a box wide enough for the number, the point on the leader's end."""
    w = max(4.4, len(str(number)) * TEXT_H * 0.82 + 2.2)
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - FLAG_H / 2, cy + FLAG_H / 2
    if point_left:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0 - FLAG_PT, cy)]
    return [(x0, y0), (x1, y0), (x1 + FLAG_PT, cy), (x1, y1), (x0, y1)]


def flag_lead(tip, centre, number):
    """the flag's leader: off the feature at an angle, then level into the pentagon's point (DRAWING-RULES 108a)."""
    left = tip[0] < centre[0]
    return dwg.bent(tip, flag_shape(centre[0], centre[1], number, left)[4 if left else 2], 1 if left else -1)


def draw_flag(sh, tip, centre, number):
    """a flag pentagon at `centre` with its leader from the point to `tip` (arrowhead on the tip)."""
    left = tip[0] < centre[0]
    pts = flag_shape(centre[0], centre[1], number, left)
    sh.pl(pts, 'dim', closed=True)
    sh.txt(centre[0], centre[1] - 0.1, str(number), h=TEXT_H, bold=True)
    sh.leader(flag_lead(tip, centre, number), name=f'note flag {number}')      # the one leader arrowhead on the tip (DRAWING-RULES 108)
    return pts


def _tip(sh, m):
    if 'page' in m:
        return np.asarray(m['page'], float)
    v = (getattr(sh, 'anch', {}).get('view') or {}).get(m.get('view'))
    if v is None:
        return None
    return np.asarray(v.P(m['at']), float)


def _spot(obs, tip, number, pref):
    """nearest free flag centre 9..40 mm from the tip whose leader has room for its angled and its level part and does not double back."""
    best = None
    for d in np.arange(9.0, 40.0, 1.5):
        for k, a in enumerate(RM._dirs(pref)):
            ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
            c = (tip[0] + ca * d, tip[1] + sa * d)
            poly = Polygon(flag_shape(c[0], c[1], number, tip[0] < c[0]))
            lead = flag_lead(tip, c, number)
            cost = d + dwg.lead_cost(lead) + .3 * k
            if not dwg.lead_problem(lead) and (best is None or cost < best[0]) and obs.free(poly):
                best = (cost, c, poly)
    return best and best[1:]


def apply(spec, sheets, PW=None, PH=None):
    """place every spec['note_flags'] entry on its sheet. Returns the check-report fields."""
    PW, PH = PW or dwg.PW, PH or dwg.PH
    flags = list(spec.get('note_flags') or [])
    rep = dict(note_flags=0, note_flag_problems=[])
    if not flags:
        return rep
    obs_by = {}
    for i, m in enumerate(flags, 1):
        sn = int(m.get('sheet', 1))
        n = m.get('note')
        if sn < 1 or sn > len(sheets):
            rep['note_flag_problems'].append(f"flag {i} (note {n}): no sheet {sn}")
            continue
        sh = sheets[sn - 1]
        notes = getattr(sh, 'anch', {}).get('note', {})
        if n is None or int(n) not in notes:
            rep['note_flag_problems'].append(f"flag {i}: sheet {sn} has no note {n} (a flag names a note on its own sheet)")
            continue
        tip = _tip(sh, m)
        if tip is None:
            rep['note_flag_problems'].append(f"flag {i} (note {n}): view {m.get('view')!r} is not on sheet {sn}")
            continue
        obs = obs_by.get(sn) or obs_by.setdefault(sn, RM._Obstacles(sh, PW, PH))
        got = _spot(obs, tip, int(n), m.get('side', 'NE'))
        if got is None:
            rep['note_flag_problems'].append(f"flag {i} (note {n}): no free spot near its tip on sheet {sn}")
            continue
        c, poly = got
        draw_flag(sh, tip, c, int(n))
        obs.placed.append(poly)
        obs.placed.append(LineString(flag_lead(tip, c, int(n))).buffer(0.3))
        sh.anch.setdefault('flag', {})[i] = (tip, c)
        rep['note_flags'] += 1
    return rep


def raise_if_problems(pn, rep):
    if rep.get('note_flag_problems'):
        raise NoteFlagError(f"{pn}: note flags (DRAWING-RULES 101): {rep['note_flag_problems']}")
