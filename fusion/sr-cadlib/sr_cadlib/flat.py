"""Export a sheet metal part with the flat pattern its model holds (handbuilt-cad DRAWING-RULES 86a).

``export_flat(comp, step_path)`` writes the formed part's STEP, the flat pattern's STEP beside it and one JSON file with what a STEP
can't carry: the bend lines, the K factor and the inside radius of the sheet metal rule. handbuilt-cad's drawing finds them by name.
A model with no flat pattern gets a JSON that says so: the drawing then shows the formed part alone, and nothing is added to the designer's model.
"""
from __future__ import annotations

import json
import math
import os
from typing import Any

import adsk.core
import adsk.fusion

FORMAT = "handbuilt-cad flat pattern 1"


def _mm(p: Any) -> list[float]:
    return [round(c * 10, 7) for c in (p.x, p.y, p.z)]


def _step_of_body(body: Any, path: str) -> None:
    """Write one body to a STEP through a scratch design, which is closed again without saving.

    Fusion's own STEP export of a flat pattern (createSTEPExportOptionsForFlatPattern, July 2026) is a preview that may still change;
    a copy of the flat body keeps its coordinates, so the bend lines still fit it.
    """
    app = adsk.core.Application.get()
    back = app.activeDocument
    copy = adsk.fusion.TemporaryBRepManager.get().copy(body)
    doc = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
    try:
        des = adsk.fusion.Design.cast(doc.products.itemByProductType("DesignProductType"))
        des.designType = adsk.fusion.DesignTypes.DirectDesignType
        des.rootComponent.bRepBodies.add(copy)
        if not des.exportManager.execute(des.exportManager.createSTEPExportOptions(path, des.rootComponent)):
            raise RuntimeError("Fusion could not write " + path)
    finally:
        doc.close(False)
        if back:
            back.activate()


def sheet_body(comp: Any) -> Any:
    """The component's one sheet metal body."""
    flat = comp.flatPattern
    if flat:
        return flat.foldedBody
    bodies = [b for b in comp.bRepBodies if b.isSheetMetal]
    if len(bodies) != 1:
        raise ValueError("%s has %d sheet metal bodies; a bent part is one" % (comp.name, len(bodies)))
    return bodies[0]


def export_flat(comp: Any, step_path: str) -> str:
    """Write ``<part>.step``, ``<part>-flat.step`` and ``<part>-flat.json``; return the JSON's path."""
    flat = comp.flatPattern
    body = sheet_body(comp)
    rule = comp.activeSheetMetalRule
    stem = os.path.splitext(step_path)[0]
    _step_of_body(body, step_path)
    rec = {
        "format": FORMAT,
        "program": "Fusion",
        "step": None,
        "k": rule.kFactor if rule else None,
        "rule": rule.name if rule else None,
        "radius_mm": round(rule.bendRadius.value * 10, 7) if rule else None,
        "thickness_mm": round(rule.thickness.value * 10, 7) if rule else None,
        "formed": {"volume_mm3": body.volume * 1000, "area_mm2": body.area * 100},
    }
    if flat is None:
        rec["why"] = "the model has no flat pattern"
    else:
        ok, n = flat.topFace.evaluator.getNormalAtPoint(flat.topFace.pointOnFace)
        if not ok:
            raise RuntimeError("Fusion gave no normal for the flat pattern's top face")
        o = flat.topFace.pointOnFace
        on_top = lambda p: abs((p.x - o.x) * n.x + (p.y - o.y) * n.y + (p.z - o.z) * n.z) < 1e-4
        bends = []
        for e in flat.bendLinesBody.edges if flat.bendLinesBody else []:
            if not on_top(e.startVertex.geometry):  # Fusion draws every bend line on both faces of the sheet
                continue
            ok, up, angle = flat.getBendInfo(e)
            if not ok:
                raise RuntimeError("Fusion gave no angle for a bend line of " + comp.name)
            bends.append({"p0": _mm(e.startVertex.geometry), "p1": _mm(e.endVertex.geometry), "up": bool(up),
                          "angle": round(math.degrees(angle), 6)})
        if flat.bendLinesBody and flat.bendLinesBody.edges.count and not bends:
            raise RuntimeError("Fusion has no bend line on the flat pattern's top face: " + comp.name)
        _step_of_body(flat.flatBody, stem + "-flat.step")
        rec.update(step=os.path.basename(stem) + "-flat.step", top=[n.x, n.y, n.z], bends=bends)
    path = stem + "-flat.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1)
    return path
