"""A part that only exists as a mesh, inside an assembly or a weldment (DRAWING-RULES 16g; the owner, 2027-01-01: "It's a part in an
assembly it has to be there. Why would you hold it? Draw it as best as possible or simplify", and "If meshes can't be shown properly in
drawings, leave them out and the model itself will have to be fixed or replaced").

A mesh body draws as its outline (16c). Loose triangles are sewn into a solid first. One that still gives no lines is left out of the views;
its parts list row stays and says so. None of this is a warning and none of it holds the drawing: the model is the engineer's.
"""
import dwg


def _triangles(shape):
    """a shape with faces and no solid, all of them flat triangles."""
    from build123d import GeomType
    fs = shape.faces()
    return bool(fs) and not shape.solids() and all(f.geom_type == GeomType.PLANE and len(f.edges()) == 3 for f in fs)


def sewn(shape):
    """the solid that loose triangles close up to, else None."""
    from build123d import Shell, Solid
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepLib import BRepLib
    from OCP.TopAbs import TopAbs_SHELL
    try:
        sew = BRepBuilderAPI_Sewing(1e-4)
        for f in shape.faces():
            sew.Add(f.wrapped)
        sew.Perform(); got = sew.SewedShape()
        if got.IsNull() or got.ShapeType() != TopAbs_SHELL or not got.Closed():
            return None
        s = BRepBuilderAPI_MakeSolid(Shell.cast(got).wrapped).Solid(); BRepLib.OrientClosedSolid_s(s)
        return Solid(s) if BRepCheck_Analyzer(s).IsValid() else None
    except Exception:
        return None


def draws(shape):
    """does this body give any line in a view?"""
    from build123d import Compound
    try:
        return bool(dwg.View(Compound([shape]), 'iso', 1.0).drawn_lines())
    except Exception:
        return False


def ready(pn, items):
    """(items, [dict(item, body, how)]) with every mesh body either drawable or left out. Items without one come back as they were."""
    out, said = [], []
    for it in items:
        keep = []; new = False
        for k, sh in enumerate(it.get('shapes') or [], 1):
            loose = _triangles(sh)
            if not loose and not any(dwg._mesh_made(s) == 'mesh' for s in sh.solids()):
                keep.append(sh); continue
            body = sewn(sh) if loose else sh
            if body is not None and draws(body):
                keep.append(body); how = 'drawn as its outline' + (', from loose triangles sewn into a solid' if loose else '')
            else:
                how = 'left out of the views: the mesh gives no lines'
            new = new or body is not sh or not (keep and keep[-1] is body)
            said.append(dict(item=it['item'], body=k, how=how))
        out.append(dict(it, shapes=keep) if new else it)
    for w in said:
        print(f"NOTE: {pn}: item {w['item']}: a mesh body, {w['how']} (DRAWING-RULES 16g)")
    return out, said
