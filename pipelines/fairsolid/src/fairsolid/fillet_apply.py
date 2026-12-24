"""Fillets last: put each measured fillet on the finished sharp solid (stage 60).

Stage 30 measures a fillet together with the two flats it joins
(`fillet.between_flats`) and its radius (`final.diameter_mm`, snapped to a
standard radius when that stayed within tolerance). Stage 60 builds the solid
sharp, from flats and rounds only, then rounds the edge where those two flats
meet - the same order a person would use in CAD (CAD-RULES.md rule 11, skill
"fillets last").

Fillets are added one at a time. One that OCC cannot make, or that would leave
the solid invalid, is skipped and listed with the reason, and the solid from
before it is kept. Nothing is dropped silently.
"""
from __future__ import annotations

import math

from .solid_tidy import Assembled, describe, face_areas

MAX_RADIUS_MM = 1.0e4


def _radius(rec: dict) -> float:
    try:
        r = float(rec["final"]["diameter_mm"]) / 2.0
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("no fitted radius") from exc
    if not math.isfinite(r) or r <= 0 or r > MAX_RADIUS_MM:
        raise ValueError("fitted radius is not a positive, sane value")
    return r


def _flats(rec: dict) -> tuple[int, int]:
    try:
        pair = [int(x) for x in rec["fillet"]["between_flats"]]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("no between_flats record") from exc
    if len(pair) != 2 or pair[0] == pair[1]:
        raise ValueError("between_flats must name two different flats")
    return pair[0], pair[1]


def _edge_owners(shape, sources: dict) -> list[tuple[object, set]]:
    """Every edge with the areas of the faces it joins. Slow on a part with many
    faces, so it is asked again only when the solid has changed."""
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape, TopTools_IndexedMapOfShape
    from OCP.TopoDS import TopoDS
    faces, areas = TopTools_IndexedMapOfShape(), {}
    for f, aid in face_areas(shape, sources):
        areas[faces.Add(f)] = aid
    m = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, m)
    return [(TopoDS.Edge_s(m.FindKey(i)), {areas.get(faces.FindIndex(f)) for f in m.FindFromIndex(i)})
            for i in range(1, m.Extent() + 1)]


def _try_fillet(shape, edges, radius):
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer

    mk = BRepFilletAPI_MakeFillet(shape)
    for e in edges:
        mk.Add(radius, e)
    try:
        mk.Build()
    except Exception as exc:
        raise ValueError(f"OCC fillet failed: {exc}") from exc
    if not mk.IsDone():
        raise ValueError("OCC could not build this fillet")
    out = mk.Shape()
    made = int(mk.NbSurfaces())
    n = 0
    ex = TopExp_Explorer(out, TopAbs_SOLID)
    while ex.More():
        n += 1
        ex.Next()
    if n != 1 or not BRepCheck_Analyzer(out).IsValid():
        raise ValueError("the fillet left the solid invalid")
    return out, made


def apply_fillets(shape, fillets, sources: dict) -> Assembled:
    """The solid with every fillet that could be made; the rest listed with reasons."""
    applied, skipped, fillet_faces, owners = [], [], 0, None
    for rec in fillets:
        aid = rec.get("id")
        try:
            radius = _radius(rec)
            flats = _flats(rec)
            missing = [f for f in flats if f not in sources]
            if missing:
                raise ValueError(f"flat(s) {missing} are not in the solid")
            if owners is None:
                owners = _edge_owners(shape, sources)
            edges = [e for e, areas in owners if areas == set(flats)]
            if not edges:
                raise ValueError(f"flats {list(flats)} have no shared edge on the solid")
            shape, made = _try_fillet(shape, edges, radius)
            owners = None
            fillet_faces += made
            applied.append(aid)
        except ValueError as exc:
            skipped.append({"area": aid, "reason": str(exc)})
    report = describe(shape, sources)
    report["fillet_faces"] = fillet_faces
    report["faces_without_area"] = max(0, report["faces_without_area"] - fillet_faces)
    report["applied"] = sorted(applied)
    report["skipped"] = skipped
    return Assembled(shape=shape, report=report)
