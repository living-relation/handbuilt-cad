#!/usr/bin/env python3
"""Compare a part's STEP with its last filed version, face by face (CAD-RULES 2; DRAWING-RULES 4).

    $CAD_PY tools/checks/step_diff.py OLD.step NEW.step [--tol 0.01] [--json OUT.json]

Why: a matching volume, mass or size box says nothing about a notch that moved 1 mm or an engraved label that changed
(the owner's fuse box drawings FB-103, FB-106, FB-107 and FB-109 went out without a new letter that way). Before every
drawing issue the agent compares the new STEP with the latest filed version of the part; any real difference is a model
change: new letter, rev log row and revision triangles in the same issue.

Each face is described by its surface type (plane, cylinder, cone ...), area, centre and its own size or direction (a
plane's normal, a cylinder's, sphere's or cone's radius, a torus's two radii). Faces of the two files are matched in
three passes:
  1. same: same type, area, centre and size or direction (within --tol mm, area within --tol x the face's perimeter
     scale);
  2. moved or reshaped: same type, area and size or direction, but a different centre (the move is printed; a face
     whose outline changed round a moved feature, like the top face round a moved notch, shows here too);
  3. the rest are removed (only in OLD) or added (only in NEW). A resized feature shows as its old faces removed and
     its new faces added.
Both files must be in the same coordinates (the same part origin). Prints one line per difference, writes the same as
JSON with --json, and exits 1 on any difference, 0 when the faces all match, 2 when a file cannot be read.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

KINDS = {'PLANE': 'plane', 'CYLINDER': 'cylinder', 'CONE': 'cone', 'SPHERE': 'sphere', 'TORUS': 'torus',
         'BSPLINE': 'freeform', 'BEZIER': 'freeform', 'REVOLUTION': 'revolved', 'EXTRUSION': 'extruded',
         'OFFSET': 'offset'}


def _r(v, n=4):
    return round(float(v), n)


def face_sig(face):
    """{kind, area, centre (x, y, z), size: radius / radii / half-angle or plane normal} of one build123d face."""
    from build123d import CenterOf
    kind = KINDS.get(face.geom_type.name, face.geom_type.name.lower())
    c = face.center(CenterOf.MASS)
    size = []
    try:
        if kind == 'plane':
            n = face.normal_at()
            size = [_r(n.X), _r(n.Y), _r(n.Z)]
        elif kind in ('cylinder', 'sphere'):
            size = [_r(face.radius)]
        elif kind == 'torus':
            size = [_r(face.major_radius), _r(face.minor_radius)]
        elif kind == 'cone':
            size = [_r(face.semi_angle) if hasattr(face, 'semi_angle') else 0.0]
    except Exception:          # a face type with no simple size: area and centre still describe it
        size = []
    return dict(kind=kind, area=_r(face.area), centre=[_r(c.X), _r(c.Y), _r(c.Z)], size=size)


def read_faces(path):
    from build123d import import_step
    shape = import_step(str(path))
    solids = shape.solids()
    return [face_sig(f) for f in shape.faces()], len(solids), _r(sum(s.volume for s in solids), 3)


def _dist(a, b):
    return math.dist(a, b)


def _same_shape(a, b, tol):
    if a['kind'] != b['kind'] or len(a['size']) != len(b['size']):
        return False
    atol = max(tol * math.sqrt(max(a['area'], b['area'], 1e-9)) * 4.0, 1e-4)   # area tolerance from the face's own size
    if abs(a['area'] - b['area']) > atol:
        return False
    stol = 1e-3 if a['kind'] == 'plane' else tol            # a normal is a unit vector; a radius is in mm
    return all(abs(x - y) <= stol for x, y in zip(a['size'], b['size']))


def diff_faces(old, new, tol=0.01):
    """(same, moved, removed, added): moved = [(old face, new face, (dx, dy, dz))]."""
    old, new = list(old), list(new)
    left_new = list(range(len(new)))
    same, rest_old = [], []
    for a in old:                       # pass 1: identical faces
        best = None
        for j in left_new:
            b = new[j]
            if _same_shape(a, b, tol):
                d = _dist(a['centre'], b['centre'])
                if d <= tol and (best is None or d < best[0]):
                    best = (d, j)
        if best is None:
            rest_old.append(a)
        else:
            left_new.remove(best[1])
            same.append(a)
    moved, removed = [], []
    for a in rest_old:                  # pass 2: same face, other place
        best = None
        for j in left_new:
            b = new[j]
            if _same_shape(a, b, tol):
                d = _dist(a['centre'], b['centre'])
                if best is None or d < best[0]:
                    best = (d, j)
        if best is None:
            removed.append(a)
        else:
            left_new.remove(best[1])
            b = new[best[1]]
            moved.append((a, b, tuple(_r(q - p, 3) for p, q in zip(a['centre'], b['centre']))))
    added = [new[j] for j in left_new]
    return same, moved, removed, added


def _desc(f):
    size = ''
    if f['kind'] in ('cylinder', 'sphere') and f['size']:
        size = ' R%.3f' % f['size'][0]
    elif f['kind'] == 'torus' and f['size']:
        size = ' R%.3f / r%.3f' % tuple(f['size'])
    elif f['kind'] == 'plane' and f['size']:
        size = ' facing (%g, %g, %g)' % tuple(f['size'])
    return '%s%s, area %.3f mm2, centre (%.3f, %.3f, %.3f)' % ((f['kind'], size, f['area']) + tuple(f['centre']))


def compare(old_path, new_path, tol=0.01):
    """dict report of OLD vs NEW; 'changed' is True on any difference."""
    fo, so, vo = read_faces(old_path)
    fn, sn, vn = read_faces(new_path)
    same, moved, removed, added = diff_faces(fo, fn, tol)
    return dict(old=str(old_path), new=str(new_path), tol_mm=tol, solids=[so, sn], volume_mm3=[vo, vn],
                faces=[len(fo), len(fn)], same=len(same),
                moved=[dict(old=a, new=b, by=list(d)) for a, b, d in moved],
                removed=removed, added=added,
                changed=bool(moved or removed or added or so != sn))


def lines(rep):
    out = []
    if rep['solids'][0] != rep['solids'][1]:
        out.append('solids: %d -> %d' % tuple(rep['solids']))
    for m in rep['moved']:
        out.append('moved or reshaped by (%.3f, %.3f, %.3f) mm: %s' % (tuple(m['by']) + (_desc(m['old']),)))
    for f in rep['removed']:
        out.append('removed: ' + _desc(f))
    for f in rep['added']:
        out.append('added:   ' + _desc(f))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description='Compare two STEP files face by face (CAD-RULES 2).')
    ap.add_argument('old', help="the part's latest filed STEP")
    ap.add_argument('new', help='the STEP about to be issued')
    ap.add_argument('--tol', type=float, default=0.01, help='mm; centres and sizes closer than this match (default 0.01)')
    ap.add_argument('--json', help='write the full report here')
    a = ap.parse_args(argv)
    try:
        rep = compare(a.old, a.new, a.tol)
    except Exception as e:                                  # unreadable or missing file
        print('STOP: cannot read the STEP files: %s' % e, file=sys.stderr)
        return 2
    if a.json:
        with open(a.json, 'w') as fh:
            json.dump(rep, fh, indent=1)
    if not rep['changed']:
        print('SAME: %d faces match (volume %.3f mm3); no model change' % (rep['same'], rep['volume_mm3'][1]))
        return 0
    ls = lines(rep)
    print('CHANGED: %d difference(s) (%d of %d old faces match; volume %.3f -> %.3f mm3). A model change needs a new '
          'letter, a rev log row and revision triangles in the same issue (CAD-RULES 2):' % (
              len(ls), rep['same'], rep['faces'][0], rep['volume_mm3'][0], rep['volume_mm3'][1]))
    for ln in ls:
        print('  ' + ln)
    return 1


if __name__ == '__main__':
    sys.exit(main())
