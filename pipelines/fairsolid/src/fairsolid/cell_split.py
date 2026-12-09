"""Cut space into closed cells along the fitted surfaces (stage 60).

OCC's volume maker (BOPAlgo_MakerVolume) intersects a set of faces and returns
every closed volume they bound. Fed the grown stage-30 surfaces, each of those
volumes ("cells") lies wholly inside or wholly outside the part, so the part is
a union of cells. Picking whole closed cells is what makes the final solid
watertight by construction.

The cell count grows quickly with the number of crossing surfaces, so it is
capped; a run past the cap stops with a CellError rather than grinding on.
OCC can also crash outright on bad input - the stage runs this in its own
subprocess (see subproc) so a crash fails the stage, not the pipeline.
"""
from __future__ import annotations

# Hard cap on cells. A machined part with ~30 fitted surfaces makes a few
# hundred; thousands means the surfaces are grown far too wide or duplicated.
MAX_CELLS = 5_000

# Fuzzy value handed to OCC, mm: surfaces that miss each other by less than
# this are treated as touching. Stage-30 snapping already makes square and
# coaxial surfaces exact; this only absorbs round-off.
FUZZY_MM = 1e-4


class CellError(RuntimeError):
    """The surfaces could not be cut into a usable set of cells."""


def make_cells(faces, *, max_cells: int = MAX_CELLS, fuzzy: float = FUZZY_MM) -> list:
    """Closed cells bounded by `faces`, as a list of OCC solids."""
    from OCP.BOPAlgo import BOPAlgo_MakerVolume
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_ListOfShape

    faces = list(faces)
    if not faces:
        raise CellError("no surfaces to cut space with")
    args = TopTools_ListOfShape()
    for f in faces:
        args.Append(f)
    mv = BOPAlgo_MakerVolume()
    mv.SetArguments(args)
    mv.SetIntersect(True)
    mv.SetAvoidInternalShapes(True)
    mv.SetFuzzyValue(float(fuzzy))
    mv.SetRunParallel(True)
    mv.Perform()
    if mv.HasErrors():
        raise CellError("OCC volume maker reported errors on these surfaces")

    cells = []
    ex = TopExp_Explorer(mv.Shape(), TopAbs_SOLID)
    while ex.More():
        cells.append(TopoDS.Solid_s(ex.Current()))
        if len(cells) > max_cells:
            raise CellError(f"more than {max_cells} cells; surfaces grown too far or duplicated")
        ex.Next()
    if not cells:
        raise CellError("the surfaces enclose no closed cell; a boundary surface is missing")
    return cells
