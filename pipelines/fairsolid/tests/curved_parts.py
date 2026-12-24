"""Known curved parts for stage 60's boundary fill, built from CAD so the truth is exact.

Each part gives the true solid, a scan-like mesh of it (even triangles, a
little noise) and stage-30-style labels and area records: the flats and rounds
are fitted areas, and what is left is cut into freeform charts by stage 30's
own rule, so the borders are as jagged as on a real scan.
"""
from __future__ import annotations

import numpy as np
import trimesh

from s60_parts import _plane, _residual, _round

EDGE_MM = 0.8
NOISE_MM = 0.01


def _scan_mesh(solid, edge=EDGE_MM, noise=NOISE_MM, seed=0) -> trimesh.Trimesh:
    import pymeshlab
    verts, faces = solid.tessellate(0.005, 0.05)
    m = trimesh.Trimesh(np.array([[v.x, v.y, v.z] for v in verts]), np.array(faces))
    ms = pymeshlab.MeshSet()
    ms.add_mesh(pymeshlab.Mesh(m.vertices, m.faces))
    ms.meshing_isotropic_explicit_remeshing(targetlen=pymeshlab.PureValue(edge), iterations=8,
                                            featuredeg=25)
    c = ms.current_mesh()
    m = trimesh.Trimesh(c.vertex_matrix(), c.face_matrix())
    assert m.is_watertight
    if m.volume < 0:
        m.invert()
    rng = np.random.default_rng(seed)
    m.vertices = m.vertices + m.vertex_normals * rng.normal(0, noise, (len(m.vertices), 1))
    return m


def _labels(mesh, areas, tol=0.06, lean=0.985):
    """Stage-30-style labels: fitted areas where the scan lies on them, charts elsewhere."""
    from fairsolid.stages.s30_fit import freeform_charts
    C, N = mesh.triangles_center, mesh.face_normals
    lab = np.full(len(C), -1)
    for a in areas:
        f = a["final"]
        if a["kind"] == "plane":
            n = np.broadcast_to(np.asarray(f["normal"]), C.shape)
        else:
            rel = C - np.asarray(f["point_mm"])
            ax = np.asarray(f["axis"])
            n = rel - np.outer(rel @ ax, ax)
            n /= np.linalg.norm(n, axis=1)[:, None]
        on = (np.abs(_residual(a, C)) < tol) & (np.abs(np.einsum("ij,ij->i", n, N)) > lean)
        lab[on & (lab < 0)] = a["id"]
    areas = list(areas)
    charts, _ = freeform_charts(lab < 0, mesh.face_adjacency, N, mesh.area_faces, 4.0)
    for faces in charts:
        aid = max(a["id"] for a in areas) + 1
        areas.append({"id": aid, "type": "freeform", "kind": "spline"})
        lab[faces] = aid
    return lab, areas


def rolled_nose_plate():
    """A 10 mm plate whose front end rolls over in a half ellipse: one curved area
    that turns 180 degrees, tangent to the top and to the bottom."""
    import cadquery as cq
    solid = (cq.Workplane("XZ").moveTo(-40, -5).lineTo(0, -5)
             .ellipseArc(9, 5, -90, 90, startAtCurrent=True).lineTo(-40, 5).close()
             .extrude(-24).val())
    flats = [_plane(0, (0, 0, 1), -5), _plane(1, (0, 0, 1), 5), _plane(2, (1, 0, 0), -40),
             _plane(3, (0, 1, 0), 0), _plane(4, (0, 1, 0), 24)]
    mesh = _scan_mesh(solid)
    return (solid, mesh, *_labels(mesh, flats))


def crowned_block():
    """A block with a domed top that meets all four sides in a real edge, and a
    round hole down through the dome."""
    import cadquery as cq
    box = cq.Workplane("XY").box(40, 30, 20, centered=(True, True, False))
    ball = cq.Workplane("XY").sphere(60).translate((0, 0, -44)).val()
    big = cq.Workplane("XY").box(40, 30, 60, centered=(True, True, False)).val()
    solid = box.val().intersect(big.intersect(ball)).cut(cq.Workplane("XY").circle(6).extrude(40).val())
    flats = [_plane(0, (0, 0, 1), 0), _plane(1, (1, 0, 0), -20), _plane(2, (1, 0, 0), 20),
             _plane(3, (0, 1, 0), -15), _plane(4, (0, 1, 0), 15),
             _round(5, "hole", (0, 0, 1), (0, 0, 0), 12)]
    mesh = _scan_mesh(solid)
    return (solid, mesh, *_labels(mesh, flats))


def flared_boss():
    """A round boss that flares into a plate through a curve that is no fillet: a
    ring-shaped curved area, tangent to the plate and to the boss."""
    import cadquery as cq
    prof = (cq.Workplane("XZ").moveTo(0, 6).lineTo(20, 6)
            .spline([(12.5, 8.2), (10, 14)], tangents=[(-1, 0), (0, 1)], includeCurrent=True)
            .lineTo(10, 26).lineTo(0, 26).close().revolve(360, (0, 0, 0), (0, 1, 0)))
    plate = cq.Workplane("XY").box(60, 50, 6, centered=(True, True, False))
    solid = plate.union(prof).clean().val()
    areas = [_plane(0, (0, 0, 1), 0), _plane(1, (0, 0, 1), 6), _plane(2, (0, 0, 1), 26),
             _plane(3, (1, 0, 0), -30), _plane(4, (1, 0, 0), 30),
             _plane(5, (0, 1, 0), -25), _plane(6, (0, 1, 0), 25),
             _round(7, "boss", (0, 0, 1), (0, 0, 0), 20)]
    mesh = _scan_mesh(solid)
    return (solid, mesh, *_labels(mesh, areas))


CURVED_PARTS = {"rolled_nose": rolled_nose_plate, "crowned": crowned_block, "flared_boss": flared_boss}
