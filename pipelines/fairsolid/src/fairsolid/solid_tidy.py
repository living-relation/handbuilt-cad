"""Fuse the kept cells into one solid and tidy it (stage 60).

Kept cells share faces with each other; fusing them removes those inner walls.
The fitted surfaces were split into many pieces by the cell cut, so faces that
lie on the same surface are merged back (ShapeUpgrade_UnifySameDomain): one
fitted plane, one face. The result is checked (valid, one solid, closed) and
every final face is traced back to the stage-30 area whose surface it lies on,
so the report can say which fits made it into the part and which did not.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

STEP_SCHEMA = "AP242DIS"

# A final face belongs to an area when its sample point lies this close to the
# area's surface, mm. The faces come from those very surfaces, so this only
# absorbs round-off.
SOURCE_TOL_MM = 1e-3


class AssemblyError(RuntimeError):
    """The kept cells could not be made into one valid solid."""


@dataclass
class Assembled:
    shape: object
    report: dict


def write_step(shape, out_step: Path, accuracy_mm: float | None = None) -> None:
    """Save as STEP. `accuracy_mm` is how close the borders are held to their faces;
    the file carries it. Without it the file claims 0.005 mm, and a program that opens
    it redraws every border looser than that, now and then up to 0.5 mm wrong."""
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Controller, STEPControl_Writer

    STEPControl_Controller.Init_s()
    if not (Interface_Static.SetCVal_s("write.step.schema", STEP_SCHEMA)
            and Interface_Static.SetCVal_s("write.step.unit", "MM")):
        raise AssemblyError("could not set the AP242 STEP schema")
    # Mode 2: the given value; 0: the solid's own average. Both stay set until changed.
    if not (Interface_Static.SetIVal_s("write.precision.mode", 0 if accuracy_mm is None else 2)
            and (accuracy_mm is None or Interface_Static.SetRVal_s("write.precision.val", accuracy_mm))):
        raise AssemblyError("could not set the accuracy written in the STEP file")
    w = STEPControl_Writer()
    w.Transfer(shape, STEPControl_AsIs)
    out_step.parent.mkdir(parents=True, exist_ok=True)
    if w.Write(str(out_step)) != IFSelect_RetDone:
        raise AssemblyError(f"could not write {out_step}")


def _iter(shape, kind):
    from OCP.TopExp import TopExp_Explorer
    ex = TopExp_Explorer(shape, kind)
    while ex.More():
        yield ex.Current()
        ex.Next()


def _volume(shape) -> float:
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g)
    return float(g.Mass())


def _closed(shape) -> bool:
    """True when the shape has shells, every shell is closed and no edge is free."""
    from OCP.BRep import BRep_Tool
    from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_SHELL
    shells = list(_iter(shape, TopAbs_SHELL))
    if not shells or not all(BRep_Tool.IsClosed_s(sh) for sh in shells):
        return False
    free = ShapeAnalysis_FreeBounds(shape, 1e-6, False, False)
    for wires in (free.GetOpenWires(), free.GetClosedWires()):
        if any(True for _ in _iter(wires, TopAbs_EDGE)):
            return False
    return True


def _face_point(face):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepTools import BRepTools
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.gp import gp_Pnt2d
    from OCP.TopAbs import TopAbs_IN
    import numpy as np
    u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
    surf = BRepAdaptor_Surface(face)
    rng = np.random.default_rng(0)
    for _ in range(200):
        u, v = rng.uniform(u0, u1), rng.uniform(v0, v1)
        if BRepClass_FaceClassifier(face, gp_Pnt2d(u, v), 1e-7).State() == TopAbs_IN:
            return surf.Value(u, v)
    return surf.Value((u0 + u1) / 2, (v0 + v1) / 2)


def face_areas(shape, sources: dict) -> list[tuple[object, int | None]]:
    """Every face of `shape` with the id of the area whose surface it lies on (or None)."""
    from OCP.BRep import BRep_Tool
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    surfs = {aid: BRep_Tool.Surface_s(f) for aid, f in sources.items()}
    out = []
    for f in _iter(shape, TopAbs_FACE):
        face = TopoDS.Face_s(f)
        p = _face_point(face)
        best, best_d = None, float("inf")
        for aid, s in surfs.items():
            proj = GeomAPI_ProjectPointOnSurf(p, s)
            if proj.NbPoints() and proj.LowerDistance() < best_d:
                best, best_d = aid, proj.LowerDistance()
        out.append((face, best if best_d <= SOURCE_TOL_MM else None))
    return out


def _sources(shape, sources: dict) -> tuple[list[int], int]:
    pairs = face_areas(shape, sources)
    used = sorted({aid for _, aid in pairs if aid is not None})
    return used, sum(aid is None for _, aid in pairs)


def describe(shape, sources: dict) -> dict:
    """Validity, closure, size and area use of a finished shape."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    used, orphans = _sources(shape, sources)
    return {
        "n_solids": sum(1 for _ in _iter(shape, TopAbs_SOLID)),
        "valid": bool(BRepCheck_Analyzer(shape).IsValid()),
        "closed": _closed(shape),
        "n_faces": sum(1 for _ in _iter(shape, TopAbs_FACE)),
        "volume_mm3": round(_volume(shape), 6),
        "areas_used": used,
        "areas_unused": sorted(set(sources) - set(used)),
        "faces_without_area": orphans,
    }


def fuse_cells(cells, *, sources: dict) -> Assembled:
    """One tidy solid from the kept cells, plus a report of what it is made of."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.TopTools import TopTools_ListOfShape

    cells = list(cells)
    if not cells:
        raise AssemblyError("no cell was voted part; nothing to build")
    shape = cells[0]
    if len(cells) > 1:
        args, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
        args.Append(cells[0])
        for c in cells[1:]:
            tools.Append(c)
        fuse = BRepAlgoAPI_Fuse()
        fuse.SetArguments(args)
        fuse.SetTools(tools)
        fuse.Build()
        if not fuse.IsDone():
            raise AssemblyError("OCC could not fuse the kept cells")
        shape = fuse.Shape()
    unify = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
    unify.Build()
    shape = unify.Shape()

    report = describe(shape, sources)
    return Assembled(shape=shape, report=report)
