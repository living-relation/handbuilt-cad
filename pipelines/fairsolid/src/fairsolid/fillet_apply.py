"""Fillets last: put each measured fillet on the finished sharp solid (stage 60).

Stage 30 measures a fillet together with the two flats it joins
(`fillet.between_flats`) and its radius (`final.diameter_mm`, snapped to a
standard radius when that stayed within tolerance). Stage 60 builds the solid
sharp, from flats and rounds only, then rounds the edge where those two flats
meet - the same order a person would use in CAD (CAD-RULES.md rule 11, skill
"fillets last").

Fillets are added one at a time. One that OCC cannot make, or that would leave
the solid invalid or a face with crossed edges, is skipped and listed with the reason, and the solid from
before it is kept. Nothing is dropped silently.

Beside filled patches OCC can work on one fillet without end. There each one runs
in a process of its own that is stopped after FILLET_S, and none is started once
FILLETS_S have gone by.
"""
from __future__ import annotations

import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .solid_tidy import Assembled, describe, face_areas

MAX_RADIUS_MM = 1.0e4
FILLET_S = 30.0
FILLETS_S = 180.0
CORNER_GAP_MM = 0.05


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


def _edges(shape):
    """Every edge with the faces it joins, always in the same order."""
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCP.TopoDS import TopoDS
    m = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, m)
    return [(TopoDS.Edge_s(m.FindKey(i)), list(m.FindFromIndex(i))) for i in range(1, m.Extent() + 1)]


def _edge_owners(shape, sources: dict) -> list[set]:
    """The areas of the faces each edge joins, in the order of `_edges`. Slow on a
    part with many faces, so it is asked again only when the solid has changed."""
    from OCP.TopTools import TopTools_IndexedMapOfShape
    faces, areas = TopTools_IndexedMapOfShape(), {}
    for f, aid in face_areas(shape, sources):
        areas[faces.Add(f)] = aid
    return [{areas.get(faces.FindIndex(f)) for f in fs} for _, fs in _edges(shape)]


def _open_corner(before, after) -> float:
    """The widest gap (mm) at a corner the fillet made. OCC only records such a gap as
    a looser tolerance and calls the solid valid; a STEP file does not carry that
    tolerance, and the faces there then cross themselves."""
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_VERTEX
    from OCP.TopExp import TopExp
    from OCP.TopTools import TopTools_IndexedMapOfShape
    from OCP.TopoDS import TopoDS
    old, new = TopTools_IndexedMapOfShape(), TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(before, TopAbs_VERTEX, old)
    TopExp.MapShapes_s(after, TopAbs_VERTEX, new)
    return max((BRep_Tool.Tolerance_s(TopoDS.Vertex_s(new.FindKey(i))) for i in range(1, new.Extent() + 1)
                if not old.Contains(new.FindKey(i))), default=0.0)


def _try_fillet(shape, numbers, radius):
    """(solid, fillet faces) with these edges rounded."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer

    mk = BRepFilletAPI_MakeFillet(shape)
    edges = _edges(shape)
    for i in numbers:
        mk.Add(radius, edges[i][0])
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
    gap = _open_corner(shape, out)
    if gap > CORNER_GAP_MM:
        raise ValueError(f"the fillet left a corner open by {gap:.2f} mm")
    return out, made


def _try_apart(shape, numbers, radius, limit_s: float):
    """The same in a process of its own, stopped when it takes too long."""
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape
    with tempfile.TemporaryDirectory(prefix="fillet_") as tmp:
        src, dst = Path(tmp, "in.bin"), Path(tmp, "out.bin")
        BinTools.Write_s(shape, str(src))
        cmd = [sys.executable, "-m", "fairsolid.fillet_apply", str(src), str(dst), repr(float(radius)),
               *map(str, numbers)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=limit_s)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"OCC was still busy with this fillet after {limit_s:.0f} s") from exc
        if proc.returncode or not dst.is_file():
            said = (proc.stderr or "").strip().splitlines()
            raise ValueError(said[-1] if said else "OCC crashed on this fillet")
        out = TopoDS_Shape()
        BinTools.Read_s(out, str(dst))
    return out, int(proc.stdout.split()[-1])


def main(argv: list[str]) -> int:
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape
    shape = TopoDS_Shape()
    BinTools.Read_s(shape, argv[0])
    try:
        out, made = _try_fillet(shape, [int(i) for i in argv[3:]], float(argv[2]))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    BinTools.Write_s(out, argv[1])
    print(made)
    return 0


def apply_fillets(shape, fillets, sources: dict, *, apart: bool = False) -> Assembled:
    """The solid with every fillet that could be made; the rest listed with reasons.

    `apart` gives each its own process and a time limit, for a solid with patches."""
    start = time.monotonic()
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
            edges = [i for i, areas in enumerate(owners) if areas == set(flats)]
            if not edges:
                raise ValueError(f"flats {list(flats)} have no shared edge on the solid")
            if not apart:
                shape, made = _try_fillet(shape, edges, radius)
            elif time.monotonic() - start < FILLETS_S:
                shape, made = _try_apart(shape, edges, radius, FILLET_S)
            else:
                raise ValueError(f"not tried: the fillets before it took {FILLETS_S:.0f} s")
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


if __name__ == "__main__":
    code = main(sys.argv[1:])
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)                  # OCC can crash while Python shuts down
