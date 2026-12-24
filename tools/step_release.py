#!/usr/bin/env python3
"""Write a release assembly: one AP242 STEP that references part STEPs in Parts/.

OCCT's multifile writer (STEPCAFControl_Writer.Transfer theIsMulti) writes
AP242 external references. It first writes the part files as AP214; this
module rewrites those part files as AP242. Re-reading the root STEP resolves
the Parts/ files (build123d import_step).

    .venv/bin/python tools/step_release.py bracket.step leg.brep plate.brep

The part arguments are existing STEP files, one part each, already where they
belong in the assembly. Names become Parts/<stem>.stp.

A finished assembly exported as one STEP file (Fusion's export holds every body in
one file) is split instead:

    .venv/bin/python tools/step_release.py --from-export fusion.step <version folder>/bracket.step

That keeps the tree, every placement and every repeat. Each part and subassembly
becomes one file in Parts/, and SR Fasteners bodies stay inside the assembly or
subassembly that holds them (CAD-RULES 21-22).
"""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path
from typing import NamedTuple

from OCP.BRep import BRep_Builder
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepGProp import BRepGProp
from OCP.Bnd import Bnd_Box
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Controller, STEPControl_Reader, STEPControl_Writer
from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
from OCP.STEPConstruct import STEPConstruct_ExternRefs
from OCP.StepBasic import StepBasic_Product, StepBasic_ProductDefinition
from OCP.TCollection import TCollection_ExtendedString, TCollection_HAsciiString
from OCP.TDF import TDF_Label
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS_Compound
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_Editor, XCAFDoc_ShapeTool
from OCP.collections import Sequence_TDF_Label
from OCP.gp import gp_Pnt, gp_Trsf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drawing"))
from fasteners import sr_body_name  # noqa: E402

SCHEMA = "AP242DIS"


class StepReleaseError(RuntimeError):
    pass


def use_ap242() -> None:
    STEPControl_Controller.Init_s()
    if not Interface_Static.SetCVal_s("write.step.schema", SCHEMA):
        raise StepReleaseError("OCCT rejected write.step.schema AP242DIS")


def _wrapped(shape):
    return getattr(shape, "wrapped", shape)


def read_shape(path: Path):
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        raise StepReleaseError(f"cannot read {path}")
    reader.TransferRoots()
    return reader.OneShape()


def write_shape(shape, path: Path) -> None:
    """One solid (or compound) as a single AP242 STEP."""
    use_ap242()
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    if not writer.Transfer(_wrapped(shape), STEPControl_AsIs):
        raise StepReleaseError(f"cannot transfer {path.name}")
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise StepReleaseError(f"cannot write {path}")


def write_assembly(root: Path, parts: list[tuple[str, object]]) -> list[Path]:
    """Write root AP242 STEP plus Parts/<stem>.stp for each (stem, shape).

    Stems are the external file names. Shapes may be OCCT shapes or build123d
    shapes. Part files are rewritten to AP242 after OCCT's multifile pass.
    """
    if len(parts) < 1:
        raise StepReleaseError("an assembly needs at least one external part")
    root = Path(root)
    root.parent.mkdir(parents=True, exist_ok=True)
    (root.parent / "Parts").mkdir(exist_ok=True)
    use_ap242()

    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    doc, = app.NewDocument(TCollection_ExtendedString("MDTV-XCAF"), doc)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    labels = []
    for stem, shape in parts:
        lab = tool.AddShape(_wrapped(shape), False)
        TDataStd_Name.Set_s(lab, TCollection_ExtendedString(stem, True))
        labels.append(lab)
    assembly = tool.NewShape()
    TDataStd_Name.Set_s(assembly, TCollection_ExtendedString(root.stem, True))
    for lab in labels:
        # Identity location: each part keeps the placement its shape already has.
        tool.AddComponent(assembly, lab, TopLoc_Location(gp_Trsf()))
    tool.UpdateAssemblies()

    writer = STEPCAFControl_Writer()
    if not writer.Transfer(doc, STEPControl_AsIs, "Parts/"):
        raise StepReleaseError("assembly transfer failed")
    if writer.Write(str(root)) != IFSelect_RetDone:
        raise StepReleaseError(f"cannot write {root} (Parts/ must exist)")

    written = []
    for stem, shape in parts:
        path = root.parent / "Parts" / f"{stem}.stp"
        if not path.is_file():
            raise StepReleaseError(f"writer did not emit {path}")
        write_shape(shape, path)  # replace the AP214 extern file with AP242
        written.append(path)
    return written


def _new_doc():
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    return doc, XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())


def _name(label) -> str:
    attr = TDataStd_Name()
    return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ""


def _named(label, name: str):
    TDataStd_Name.Set_s(label, TCollection_ExtendedString(name, True))
    return label


def _entities(model, kind):
    return [e for e in (model.Value(i) for i in range(1, model.NbEntities() + 1)) if isinstance(e, kind)]


def _text(handle) -> str:
    return handle.ToCString() if handle is not None else ""


def _components(label):
    """[(part or subassembly label, placement)] of an assembly label."""
    seq = Sequence_TDF_Label()
    XCAFDoc_ShapeTool.GetComponents_s(label, seq)
    out = []
    for i in range(1, seq.Length() + 1):
        part = TDF_Label()
        XCAFDoc_ShapeTool.GetReferredShape_s(seq.Value(i), part)
        out.append((part, XCAFDoc_ShapeTool.GetLocation_s(seq.Value(i))))
    return out


def _read_tree(path: Path):
    """(document, its one top label, {product name: description}) with names and colors."""
    doc, tool = _new_doc()
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    reader.SetColorMode(True)
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.Transfer(doc):
        raise StepReleaseError(f"cannot read {path}")
    free = Sequence_TDF_Label()
    tool.GetFreeShapes(free)
    if free.Length() != 1:
        raise StepReleaseError(f"{path.name}: {free.Length()} top items, expected one assembly")
    products = _entities(reader.ChangeReader().Model(), StepBasic_Product)
    return doc, free.Value(1), {_text(p.Name()) or _text(p.Id()): _text(p.Description()) for p in products}


class Body(NamedTuple):
    """One solid of an assembly: its part's name, its measures, and four corners of its size box where it sits (mm).

    Four corners fix the place, the turn and the size at once.
    """
    name: str
    volume: float
    area: float
    faces: int
    corners: tuple[tuple[float, float, float], ...]

    def at(self) -> str:
        """The middle of the size box, for messages (the first corner is opposite the middle of the other three)."""
        near, *others = self.corners
        return "({:.2f}, {:.2f}, {:.2f})".format(*((sum(c) - n) / 2 for n, *c in zip(near, *others)))


# How far a body may differ after it is written and read back. A maker's file can promise no more than 0.01 mm, and its trim
# edges are laid again within that when it is read: face count and size box stay, the volume and area move a little. The
# volume limit is a skin shift (volume change / area), because a small knurled insert has much skin around little volume:
# ruthex's own inserts moved by up to 0.06 % of the volume, a skin shift of 0.0002 mm; 0.0003 mm in a Fusion export.
PLACE_MM = 0.01
SKIN_MM = 0.001
AREA_SHARE = 0.005


def _measure(solid):
    """(volume, area, face count, four size box corners) of a solid in its part's own frame."""
    volume, area, box = GProp_GProps(), GProp_GProps(), Bnd_Box()
    BRepGProp.VolumeProperties_s(solid, volume)
    BRepGProp.SurfaceProperties_s(solid, area)
    BRepBndLib.AddOptimal_s(solid, box, False, False)   # the exact box: the quick one follows the file's tolerances
    faces, walk = 0, TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        faces += 1
        walk.Next()
    lo, hi = box.CornerMin(), box.CornerMax()
    corners = [gp_Pnt(*c) for c in ((lo.X(), lo.Y(), lo.Z()), (hi.X(), lo.Y(), lo.Z()),
                                    (lo.X(), hi.Y(), lo.Z()), (lo.X(), lo.Y(), hi.Z()))]
    return volume.Mass(), area.Mass(), faces, corners


def _bodies(top) -> list[Body]:
    """Every solid under an assembly label, where it sits. A part used many times is measured once."""
    out, measured = [], {}

    def visit(label, place) -> None:
        if XCAFDoc_ShapeTool.IsAssembly_s(label):
            for part, location in _components(label):
                visit(part, place.Multiplied(location))
            return
        if label.Tag() not in measured:   # every part label sits side by side under the document's shapes
            measured[label.Tag()] = []
            walk = TopExp_Explorer(XCAFDoc_ShapeTool.GetShape_s(label), TopAbs_SOLID)
            while walk.More():
                measured[label.Tag()].append(_measure(walk.Current()))
                walk.Next()
        for volume, area, faces, corners in measured[label.Tag()]:
            moved = [c.Transformed(place.Transformation()) for c in corners]
            out.append(Body(_name(label), volume, area, faces, tuple((c.X(), c.Y(), c.Z()) for c in moved)))

    visit(top, TopLoc_Location())
    return out


def _changes(old: Body, new: Body) -> list[str]:
    """What differs between a body in the export and the same body read back, in words; empty when it is the same."""
    out = []
    shift = max(math.dist(a, b) for a, b in zip(old.corners, new.corners))
    if shift > PLACE_MM:
        out.append(f"moved, turned or resized by {shift:.3f} mm")
    if old.faces != new.faces:
        out.append(f"faces {old.faces} -> {new.faces}")
    if abs(new.volume - old.volume) > SKIN_MM * old.area:
        out.append(f"volume {old.volume:.3f} -> {new.volume:.3f} mm3")
    if abs(new.area - old.area) > AREA_SHARE * old.area:
        out.append(f"area {old.area:.3f} -> {new.area:.3f} mm2")
    return out


def _differences(before: list[Body], after: list[Body]) -> list[str]:
    """One line for every body that is changed, missing or extra in `after`; empty when both hold the same bodies."""
    left: dict[str, list[Body]] = {}
    for body in after:
        left.setdefault(body.name, []).append(body)
    unmatched = []
    for body in before:   # good matches first, so a changed body never takes the match of a good one
        same = left.get(body.name, [])
        hit = next((i for i, other in enumerate(same) if not _changes(body, other)), None)
        if hit is None:
            unmatched.append(body)
        else:
            same.pop(hit)
    out = []
    for body in unmatched:
        same = left.get(body.name, [])
        if not same:
            out.append(f"'{body.name}' at {body.at()}: missing")
            continue
        near = min(range(len(same)), key=lambda i: math.dist(body.corners[0], same[i].corners[0]))
        out.append(f"'{body.name}' at {body.at()}: {', '.join(_changes(body, same.pop(near)))}")
    return out + [f"'{body.name}' at {body.at()}: not in the export" for same in left.values() for body in same]


def _write_label(label, path: Path, descriptions: dict[str, str], external: dict[str, str]) -> None:
    """One label as an AP242 STEP. `external` maps the product names that are only references to their files."""
    use_ap242()
    writer = STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    if not writer.Transfer(label, STEPControl_AsIs):
        raise StepReleaseError(f"cannot transfer {path.name}")
    model = writer.ChangeWriter().Model(False)
    for product in _entities(model, StepBasic_Product):
        text = descriptions.get(_text(product.Name()))
        if text:
            product.SetDescription(TCollection_HAsciiString(text))
    if external:
        links = STEPConstruct_ExternRefs(writer.ChangeWriter().WS())
        todo = dict(external)
        for definition in _entities(model, StepBasic_ProductDefinition):
            target = todo.pop(_text(definition.Formation().OfProduct().Name()), None)
            if target:
                links.AddExternRef(target, definition, "STEP AP242")
        if todo:
            raise StepReleaseError(f"{path.name}: no reference written for {', '.join(sorted(todo))}")
        links.WriteExternRefs(Interface_Static.IVal_s("write.step.schema"))
    if writer.Write(str(path)) != IFSelect_RetDone:
        raise StepReleaseError(f"cannot write {path}")


def split_export(export: Path, root: Path) -> list[Path]:
    """Split a one-file assembly STEP (Fusion's export) into root plus Parts/<name>.stp, and return the Parts files.

    Tree, placements, repeats, names, descriptions and colors come from the export. SR Fasteners bodies stay inside the
    file of the assembly that holds them; every other part and every subassembly is its own file. Nothing is overwritten.
    The written release is read back and must hold the same bodies in the same places as the export.
    """
    export, root = Path(export), Path(root)
    _doc, top, descriptions = _read_tree(export)
    if not XCAFDoc_ShapeTool.IsAssembly_s(top):
        raise StepReleaseError(f"{export.name}: one part, not an assembly; nothing to split")
    parts_dir = root.parent / "Parts"

    # name every file first, so a problem stops the job before anything is written
    files: dict[str, tuple[str, TDF_Label]] = {}      # product name -> (file name, label)
    taken = {root.stem.lower(): "the assembly itself"}

    def plan(assembly) -> None:
        for part, _ in _components(assembly):
            name, nested = _name(part), XCAFDoc_ShapeTool.IsAssembly_s(part)
            if name not in descriptions:
                raise StepReleaseError(f"{export.name}: '{_name(assembly)}' holds a loose body ('{name}'); make it its own "
                                       "component, so each part is its own file")
            if not nested and sr_body_name(name):
                continue
            if name in files:
                if not files[name][1].IsEqual(part):
                    raise StepReleaseError(f"{export.name}: two different parts are both named '{name}'")
                continue
            stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", name).strip(" .")
            if not stem or stem.lower() in taken:
                raise StepReleaseError(f"{export.name}: '{name}' needs the same file name as {taken.get(stem.lower(), 'nothing')}")
            taken[stem.lower()] = f"'{name}'"
            files[name] = (f"{stem}.stp", part)
            if nested:
                plan(part)

    plan(top)
    targets = [root] + [parts_dir / f for f, _ in files.values()]
    there = [p.name for p in targets if p.exists()]
    if there:
        raise StepReleaseError(f"already in {root.parent}: {', '.join(there)}; file into a new version folder")
    parts_dir.mkdir(parents=True, exist_ok=True)

    def write_tree(assembly, path: Path, title: str, prefix: str) -> None:
        doc, tool = _new_doc()
        out = _named(tool.NewShape(), title)
        placed: list[tuple[TDF_Label, TDF_Label]] = []   # (label in the export, label here)
        external = {}
        for part, location in _components(assembly):
            here = next((new for old, new in placed if old.IsEqual(part)), None)
            if here is None:
                name = _name(part)
                if name in files:
                    empty = TopoDS_Compound()     # stands in for the part; its shape is in its own file
                    BRep_Builder().MakeCompound(empty)
                    here = _named(tool.AddShape(empty, False), name)
                    external[name] = prefix + files[name][0]
                else:
                    if not XCAFDoc_Editor.Extract_s(part, tool.Label()):
                        raise StepReleaseError(f"cannot copy '{name}' into {path.name}")
                    shapes = Sequence_TDF_Label()
                    tool.GetShapes(shapes)
                    here = shapes.Value(shapes.Length())
                placed.append((part, here))
            tool.AddComponent(out, here, location)
        tool.UpdateAssemblies()
        _write_label(out, path, descriptions, external)

    try:
        for name, (file, part) in files.items():
            if XCAFDoc_ShapeTool.IsAssembly_s(part):
                write_tree(part, parts_dir / file, name, "")   # its parts sit beside it in Parts/
            else:
                _write_label(part, parts_dir / file, descriptions, {})
        write_tree(top, root, root.stem, "Parts/")
        back, back_top, _ = _read_tree(root)   # keep `back`: the labels die with their document
        before, after = _bodies(top), _bodies(back_top)
        wrong = _differences(before, after)
        if wrong:
            more = f"; and {len(wrong) - 10} more" if len(wrong) > 10 else ""
            raise StepReleaseError(f"the release does not match {export.name} when read back ({len(after)} bodies, "
                                   f"{len(before)} in the export); nothing was filed. {len(wrong)} differ: "
                                   f"{'; '.join(wrong[:10])}{more}")
    except StepReleaseError:
        for p in targets:   # none of them was there before this run
            p.unlink(missing_ok=True)
        raise
    return targets[1:]


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    split = args[:1] == ["--from-export"]
    if len(args) != 3 if split else len(args) < 2 or args[0].startswith("-"):
        print("usage: step_release.py <assembly.step> <part.step> [<part.step> ...]\n"
              "       step_release.py --from-export <export.step> <assembly.step>", file=sys.stderr)
        return 2
    root = Path(args[2] if split else args[0])
    try:
        if split:
            written = split_export(Path(args[1]), root)
        else:
            written = write_assembly(root, [(Path(p).stem, read_shape(Path(p))) for p in args[1:]])
    except StepReleaseError as e:
        print(f"step_release.py: {e}", file=sys.stderr)
        return 1
    print(root)
    for p in written:
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
