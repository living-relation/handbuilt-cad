"""The flat pattern the designer's model holds, as files beside its formed STEP (DRAWING-RULES 86a).

A STEP file can't carry a CAD program's flat pattern, bend lines or K, so the export writes two more files:
    BRACKET.step        the formed part
    BRACKET-flat.step   the model's flat pattern
    BRACKET-flat.json   its bend lines, K, inside radius, and which formed part it belongs to
Fusion writes them with sr_cadlib.export_flat (fusion/sr-cadlib). A part built by a script has no CAD program to unfold it; its
maker adds the flat pattern to the model with
    python modelflat.py BRACKET.step --k .44
The drawing finds the files by name; spec sheet_metal 'model_flat' gives another path, or None: looked, and the model has none.
"""
import json
import math
import os

import numpy as np

FORMAT = 'handbuilt-cad flat pattern 1'
SAME = .001             # share the formed part's volume and area may differ and still be the part this flat pattern was exported with


class FlatFileError(ValueError):
    """the flat pattern file can't be read; the message says what to do."""


def beside(step):
    """where the flat pattern of a formed STEP is looked for."""
    return os.path.splitext(step)[0] + '-flat.json'


def find(spec):
    """the path of the model's flat pattern file, or None."""
    sm = spec['sheet_metal']
    if 'model_flat' in sm:
        p = sm['model_flat']
        if p is not None and not os.path.isfile(p):
            raise FlatFileError(f"sheet_metal['model_flat']: there is no file {p} (rule 86a)")
        return p
    p = beside(spec['file']) if isinstance(spec.get('file'), str) else None
    return p if p and os.path.isfile(p) else None


def of_part(rec, body):
    """was this flat pattern exported from the formed part that is drawn? Its volume and its area say so, however it lies."""
    f = rec.get('formed') or {}
    near = lambda a, b: a and abs(a - b) <= SAME * b
    return bool(near(f.get('volume_mm3'), body.volume) and near(f.get('area_mm2'), body.area))


def load(path):
    """the file as a dict; with a flat pattern also 'flat' (a Solid, thickness along +Z, bottom-left at 0,0) and 'bends' in its XY. A
    file whose 'step' is null says that the model has no flat pattern."""
    try:
        with open(path, encoding='utf-8') as f:
            rec = json.load(f)
    except ValueError as e:
        raise FlatFileError(f'{path} is not a flat pattern file: {e}. Export it again (rule 86a)') from e
    if rec.get('format') != FORMAT:
        raise FlatFileError(f"{path} is not a flat pattern file of this version: export it again (rule 86a)")
    if not rec.get('step'):
        return rec
    from build123d import Location, Plane, Vector, import_step
    step = os.path.join(os.path.dirname(os.path.abspath(path)), os.path.basename(rec['step']))
    if not os.path.isfile(step):
        raise FlatFileError(f'{path} names {rec["step"]}, which is not beside it: export both again (rule 86a)')
    sols = import_step(step).solids()
    if len(sols) != 1:
        raise FlatFileError(f'{step} has {len(sols)} solid bodies; a flat pattern is one (rule 86a)')
    s = sols[0]; up = np.array(rec['top'], float); up /= np.linalg.norm(up)
    vec = lambda p: np.array([p.X, p.Y, p.Z])
    top = max((f for f in s.faces() if f.geom_type.name == 'PLANE' and vec(f.normal_at(None)) @ up > .9999), key=lambda f: f.area, default=None)
    if top is None:
        raise FlatFileError(f'{step} has no flat face where its file says the top is: export both again (rule 86a)')
    o = vec(top.center()); ends = [(np.array(b['p0'], float), np.array(b['p1'], float)) for b in rec['bends']]
    runs = sorted(((np.linalg.norm(q - p), tuple((q - p) / np.linalg.norm(q - p))) for p, q in ends), key=lambda r: -r[0])
    # laid square: a bend line that runs along X or Y as the file has it keeps it so; else the longest one is laid along X
    flat_ = lambda v: v - (v @ up) * up
    side = next((v for v in map(flat_, np.eye(3)) if np.linalg.norm(v) > .9), flat_(np.array([1., 0, 0])))
    if runs and not any(min(abs(np.array(d) @ side), np.linalg.norm(np.cross(d, side))) < 1e-4 for _, d in runs):
        side = flat_(np.array(runs[0][1]))
    pl = Plane(Vector(*o), x_dir=Vector(*side), z_dir=Vector(*up)); s = pl.to_local_coords(s); lo = s.bounding_box().min
    s = s.moved(Location((-lo.X, -lo.Y, -lo.Z)))
    at = lambda p: (lambda q: (round(q.X - lo.X, 6), round(q.Y - lo.Y, 6)))(pl.to_local_coords(Vector(*p)))
    bends = []
    for b, (p, q) in zip(rec['bends'], ends):
        p0, p1 = sorted((at(p), at(q)), key=lambda c: tuple(np.round(c, 3)))
        bends.append(dict(p0=p0, p1=p1, dir='UP' if b['up'] else 'DOWN', angle=round(float(b['angle']), 6)))
    slant = lambda b: abs(b['p0'][0] - b['p1'][0]) > .01 and abs(b['p0'][1] - b['p1'][1]) > .01
    bends.sort(key=lambda b: (slant(b), abs(b['p0'][0] - b['p1'][0]) > .01, np.round(b['p0'][0], 3) if abs(b['p0'][0] - b['p1'][0]) < .01 else np.round(b['p0'][1], 3)))
    box = s.bounding_box().size
    for i, b in enumerate(bends, 1):
        b['id'] = f'B{i}'
        for x, y in (b['p0'], b['p1']):
            if not (-.1 < x < box.X + .1 and -.1 < y < box.Y + .1):
                raise FlatFileError(f'{path}: bend line {b["id"]} is off the flat pattern: export both files again (rule 86a)')
    return dict(rec, flat=s, bends=bends)


def across(flat, bends):
    """f(p, q=(0, 0)) -> (across, up): does a place on the blank depend on a bend's allowance (as Unfolded.across)? The blank is cut along
    its bend lines and the pieces are followed from one to the next; each bend passed moves the next piece square to its line."""
    from shapely.geometry import LineString, Point, Polygon
    from shapely.ops import split
    ring = lambda w: [(p.X, p.Y) for e in w.order_edges() for p in e.positions([i / 12 for i in range(12)])]
    top = max(flat.faces(), key=lambda f: f.center().Z); parts = [Polygon(ring(top.outer_wire()), [ring(w) for w in top.inner_wires()]).buffer(0)]
    unit = lambda b: (np.array(b['p1'], float) - b['p0']) / math.dist(b['p0'], b['p1'])
    for b in bends:
        u = unit(b) * .05; cut = LineString([np.array(b['p0']) - u, np.array(b['p1']) + u])
        parts = [g for p in parts for g in split(p, cut).geoms]
    got = {0: np.zeros(2)}; todo = [0]
    while todo:
        i = todo.pop()
        for j in range(len(parts)):
            if j in got:
                continue
            for b in bends:
                u = unit(b); n = np.array([-u[1], u[0]]); m = (np.array(b['p0'], float) + b['p1']) / 2; line = LineString([b['p0'], b['p1']]).buffer(.01)
                if parts[i].intersection(line).area > 1e-5 and parts[j].intersection(line).area > 1e-5 and parts[i].buffer(.005).intersection(parts[j]).intersection(line).area > 1e-5:
                    c = np.array(parts[j].buffer(-.01).intersection(Point(*m).buffer(1e4)).representative_point().coords[0])
                    near = line.centroid.buffer(math.dist(b['p0'], b['p1']) / 2).intersection(parts[j])      # which side of the line the next piece is on
                    c = np.array(near.representative_point().coords[0]) if not near.is_empty else c
                    got[j] = got[i] + np.sign((c - m) @ n) * n; todo.append(j); break
    lows = [min(range(len(parts)), key=lambda i: parts[i].bounds[k]) for k in (0, 1)]
    zero = np.array([got.get(lows[k], np.full(2, np.nan))[k] for k in (0, 1)])

    def move(p):
        i = min(range(len(parts)), key=lambda i: round(parts[i].distance(Point(float(p[0]), float(p[1]))), 2)); return got.get(i, np.full(2, np.nan)) - zero

    def f(p, q=(0, 0)):
        d = move(p) - (move(q) if any(q) else 0)
        return tuple(bool(not abs(x) < 1e-6) for x in d)
    return f


def save(step, k, program='handbuilt-cad', rotate=None):
    """adds the flat pattern to a part built by a script: unfolds the formed STEP with its K and writes both files beside it. Returns the
    json's path."""
    import sys
    from pathlib import Path
    import unfold as U
    from build123d import Location, import_step
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
    from step_release import write_shape      # AP242, as every filed STEP (CAD-RULES 23)
    body = import_step(step); body = body.moved(Location((0, 0, 0), rotate)) if rotate else body
    r = U.unfold(body, k); path = beside(step); flat = path[:-5] + '.step'
    write_shape(r.flat.wrapped, Path(flat))
    rec = dict(format=FORMAT, program=program, step=os.path.basename(flat), k=k, rule=None, radius_mm=r.radius_mm, thickness_mm=r.t_mm, top=[0, 0, 1],
               bends=[dict(p0=[*b['p0'], r.t_mm], p1=[*b['p1'], r.t_mm], up=b['dir'] == 'UP', angle=b['angle']) for b in r.bends],
               formed=dict(volume_mm3=body.volume, area_mm2=body.area))
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(rec, f, indent=1)
    return path


if __name__ == '__main__':
    import argparse
    a = argparse.ArgumentParser(description='Add the flat pattern to a bent part that a script built. A part from a CAD program is exported there instead.')
    a.add_argument('step'); a.add_argument('--k', type=float, required=True, help='the K factor the part was designed with')
    a.add_argument('--rotate', type=float, nargs=3, help='degrees about X, Y, Z that turn its main face level'); q = a.parse_args()
    print(save(q.step, q.k, rotate=tuple(q.rotate) if q.rotate else None))
