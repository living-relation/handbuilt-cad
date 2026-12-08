"""Known test parts for stage 60, built from CAD so the true solid is exact.

Each part gives the true solid, a fine mesh of it (stands in for the cleaned
scan) and stage-30-style area records with their support points. Support
points are the mesh samples that lie on each area's surface, so the areas end
where the real faces end - exactly what stage 30 hands over on a clean scan.
"""
from __future__ import annotations

import numpy as np
import trimesh


def _plane(i, n, d):
    return {"id": i, "type": "flat", "kind": "plane",
            "final": {"normal": list(map(float, n)), "offset_mm": float(d)}}


def _round(i, kind, axis, point, dia):
    return {"id": i, "type": "round", "kind": kind,
            "final": {"axis": list(map(float, axis)), "point_mm": list(map(float, point)),
                      "diameter_mm": float(dia)}}


def _residual(area, pts):
    f = area["final"]
    if area["kind"] == "plane":
        return pts @ np.asarray(f["normal"]) - f["offset_mm"]
    a = np.asarray(f["axis"])
    rel = pts - np.asarray(f["point_mm"])
    perp = rel - np.outer(rel @ a, a)
    return np.linalg.norm(perp, axis=1) - f["diameter_mm"] / 2


def _mesh(solid) -> trimesh.Trimesh:
    verts, faces = solid.tessellate(0.01, 0.1)
    m = trimesh.Trimesh(np.array([[v.x, v.y, v.z] for v in verts]), np.array(faces))
    if m.volume < 0:
        m.invert()
    return m


def _support(mesh, areas, n=60_000, tol=1e-3):
    pts, _ = trimesh.sample.sample_surface_even(mesh, n, seed=1)
    out = {}
    for a in areas:
        on = np.abs(_residual(a, pts)) < tol
        out[a["id"]] = pts[on]
    return out


def plate_with_boss_and_bore():
    import cadquery as cq
    solid = (cq.Workplane("XY").box(80, 50, 12, centered=(True, True, False))
             .faces(">Z").workplane().circle(13).extrude(10)
             .faces(">Z").workplane().hole(16).val())
    areas = [_plane(0, (0, 0, 1), 0), _plane(1, (0, 0, 1), 12), _plane(2, (0, 0, 1), 22),
             _plane(3, (1, 0, 0), -40), _plane(4, (1, 0, 0), 40),
             _plane(5, (0, 1, 0), -25), _plane(6, (0, 1, 0), 25),
             _round(7, "boss", (0, 0, 1), (0, 0, 0), 26), _round(8, "hole", (0, 0, 1), (0, 0, 0), 16)]
    mesh = _mesh(solid)
    return solid, mesh, areas, _support(mesh, areas)


def l_block_with_side_hole():
    import cadquery as cq
    base = cq.Workplane("XY").box(60, 40, 10, centered=(False, False, False))
    wall = cq.Workplane("XY").box(10, 40, 40, centered=(False, False, False))
    solid = base.union(wall)
    hole = (cq.Workplane("YZ").workplane(offset=-1).center(20, 25).circle(4).extrude(12))
    solid = solid.cut(hole).val()
    areas = [_plane(0, (0, 0, 1), 0), _plane(1, (0, 0, 1), 10), _plane(2, (0, 0, 1), 40),
             _plane(3, (1, 0, 0), 0), _plane(4, (1, 0, 0), 10), _plane(5, (1, 0, 0), 60),
             _plane(6, (0, 1, 0), 0), _plane(7, (0, 1, 0), 40),
             _round(8, "hole", (1, 0, 0), (0, 20, 25), 8)]
    mesh = _mesh(solid)
    return solid, mesh, areas, _support(mesh, areas)


def stepped_part():
    import cadquery as cq
    plate = cq.Workplane("XY").box(90, 60, 8, centered=(True, True, False)).translate((0, 0, 20))
    boss = cq.Workplane("XY").box(40, 30, 20, centered=(True, True, False))
    solid = plate.union(boss).val()
    areas = [_plane(0, (0, 0, 1), 0), _plane(1, (0, 0, 1), 20), _plane(2, (0, 0, 1), 28),
             _plane(3, (1, 0, 0), -45), _plane(4, (1, 0, 0), 45),
             _plane(5, (0, 1, 0), -30), _plane(6, (0, 1, 0), 30),
             _plane(7, (1, 0, 0), -20), _plane(8, (1, 0, 0), 20),
             _plane(9, (0, 1, 0), -15), _plane(10, (0, 1, 0), 15)]
    mesh = _mesh(solid)
    return solid, mesh, areas, _support(mesh, areas)


PARTS = {"plate": plate_with_boss_and_bore, "l_block": l_block_with_side_hole,
         "stepped": stepped_part}
