"""Stage 60 - assemble the stage-30 fits into one closed solid.

The automatic step from "fitted surfaces" to "a solid CAD can open":

  1. Read the fits (30_fit.json) and which scan face belongs to which area
     (30_labels.npy), in the stage-20 frame.
  2. Grow each flat and round a margin past its own scan points (fillets
     widen the margin of the flats they join) and turn it into an OCC face.
     A "freeform" area whose points all lie within tolerance of one plane is
     used as that plane (stage 30 sometimes files small flats as freeform).
  3. Let OCC cut space into closed cells along those faces.
  4. Vote each cell part or air against the cleaned scan; fuse the part cells
     and merge faces that lie on one fitted surface.
  5. Add the measured fillets last; any that fail are listed.
  6. Refuse anything that is not one valid, closed solid. Only then write
     60_part.step (AP242) and 60_assemble.json.

No faceted stand-in is ever written: a stage that cannot make a proper solid
fails and leaves no STEP behind. Level blends and freeform areas are listed,
not filled, until real B-spline patches exist for them.

Run standalone:
    python -m fairsolid.stages.s60_assemble MESH FRAME FIT LABELS OUT.step
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import trimesh

from ..area_graph import build_area_graph
from ..cell_pick import pick_cells
from ..cell_split import make_cells
from ..fillet_apply import apply_fillets
from ..geom import Frame
from ..occ_surfaces import (BUILT_KINDS, UnsupportedArea, area_margins, face_for_area,
                            flat_stand_in)
from ..solid_tidy import AssemblyError, fuse_cells
from ..subproc import emit

# Base margin, mm: how far past its own points a surface is grown. It has to
# bridge stage 30's unlabelled edge band (a face or two of the cleaned scan)
# without reaching across the part. Scaled up with the tolerance on rough parts.
MARGIN_MIN_MM = 2.0
MARGIN_TOL_FACTOR = 10.0

# Largest share of the part volume the kept cells may differ from the scan
# volume by before the stage refuses its own result. s70 then grades shape.
MAX_VOLUME_ERROR = 0.10

# Smallest share of the scan's size (per axis, 1st-99th percentile of its
# points) the solid must span. Catches a scrap solid from an open scan, where
# the volume check above cannot run.
MIN_EXTENT_SHARE = 0.90

STEP_SCHEMA = "AP242DIS"


def _load_scan(mesh_path: Path, frame: Frame) -> trimesh.Trimesh:
    src = trimesh.load(mesh_path, force="mesh", process=False)
    verts = frame.to_canonical(np.asarray(src.vertices, float))
    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(src.faces), process=False)
    if mesh.is_watertight and mesh.volume < 0:
        mesh.invert()
    return mesh


def _support_points(mesh: trimesh.Trimesh, labels: np.ndarray, aid: int) -> np.ndarray:
    faces = np.asarray(mesh.faces)[labels == aid]
    return np.asarray(mesh.vertices)[np.unique(faces)]


def extent_share(shape, points: np.ndarray) -> float:
    """Smallest, over the three axes, of solid size / scan size."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    lo_x, lo_y, lo_z, hi_x, hi_y, hi_z = box.Get()
    solid_size = np.array([hi_x - lo_x, hi_y - lo_y, hi_z - lo_z])
    lo, hi = np.percentile(np.asarray(points, float), [1, 99], axis=0)
    scan_size = np.maximum(hi - lo, 1e-9)
    return float(np.min(solid_size / scan_size))


def _write_step(shape, out_step: Path) -> None:
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Controller, STEPControl_Writer

    STEPControl_Controller.Init_s()
    if not (Interface_Static.SetCVal_s("write.step.schema", STEP_SCHEMA)
            and Interface_Static.SetCVal_s("write.step.unit", "MM")):
        raise AssemblyError("could not set the AP242 STEP schema")
    w = STEPControl_Writer()
    w.Transfer(shape, STEPControl_AsIs)
    out_step.parent.mkdir(parents=True, exist_ok=True)
    if w.Write(str(out_step)) != IFSelect_RetDone:
        raise AssemblyError(f"could not write {out_step}")


def assemble(mesh_path: Path, frame_path: Path, fit_path: Path, labels_path: Path,
             out_step: Path, *, margin: float | None = None) -> dict:
    frame = Frame.load(frame_path)
    R = frame.R
    if float(np.abs(R @ R.T - np.eye(3)).max()) > 1e-6 or np.linalg.det(R) < 0:
        raise ValueError("frame rotation is not rigid; refusing - the scan must never be rescaled")
    scan = _load_scan(mesh_path, frame)
    fit = json.loads(Path(fit_path).read_text())
    areas = fit.get("areas")
    if not isinstance(areas, list) or not areas:
        raise ValueError("30_fit.json has no areas")
    labels = np.load(labels_path, allow_pickle=False)
    tol = float(fit.get("tolerance", {}).get("value_mm", 0.1))
    base = float(margin) if margin is not None else max(MARGIN_MIN_MM, MARGIN_TOL_FACTOR * tol)

    graph = build_area_graph(scan, labels, expected=[a["id"] for a in areas])
    margins = area_margins(areas, base)

    faces, skipped, promoted = {}, [], []
    for a in areas:
        if a.get("kind") == "fillet":
            continue
        pts = _support_points(scan, labels, a["id"])
        if a.get("kind") not in BUILT_KINDS:
            stand_in = flat_stand_in(a, pts, tol)
            if stand_in is None:
                skipped.append({"area": a.get("id"), "kind": a.get("kind"),
                                "reason": "not filled yet (needs a B-spline patch)"})
                continue
            promoted.append({"area": a.get("id"), "from": a.get("kind"),
                             "p95_mm": stand_in["p95_mm"]})
            a = stand_in
        try:
            faces[a["id"]] = face_for_area(a, pts, margin=margins[a["id"]])
        except UnsupportedArea as exc:
            skipped.append({"area": a.get("id"), "kind": a.get("kind"), "reason": str(exc)})

    cells = make_cells(list(faces.values()))
    picks = pick_cells(cells, scan.contains)
    kept = [c for c, p in zip(cells, picks) if p["keep"]]
    sharp = fuse_cells(kept, sources=faces)
    fillets = [a for a in areas if a.get("kind") == "fillet"]
    done = apply_fillets(sharp.shape, fillets, faces)
    rep = done.report

    if rep["n_solids"] != 1 or not rep["valid"] or not rep["closed"]:
        raise AssemblyError(
            f"not one valid closed solid (solids {rep['n_solids']}, valid {rep['valid']}, "
            f"closed {rep['closed']}); nothing written")
    scan_vol = float(scan.volume) if scan.is_watertight else None
    if scan_vol:
        err = abs(rep["volume_mm3"] / scan_vol - 1.0)
        if err > MAX_VOLUME_ERROR:
            raise AssemblyError(
                f"solid volume {rep['volume_mm3']:.0f} mm^3 is {err * 100:.0f}% off the scan's "
                f"{scan_vol:.0f} mm^3; a surface is probably missing - nothing written")

    share = extent_share(done.shape, scan.vertices)
    if share < MIN_EXTENT_SHARE:
        raise AssemblyError(
            f"solid spans only {share * 100:.0f}% of the scan's size; surfaces are missing "
            f"({len(skipped)} areas not filled) - nothing written")

    _write_step(done.shape, Path(out_step))
    report = {
        "step": str(out_step),
        "margin_mm": round(base, 4),
        "tolerance_mm": tol,
        "scan_watertight": bool(scan.is_watertight),
        "scan_volume_mm3": scan_vol,
        "extent_share": round(share, 4),
        "n_surfaces": len(faces),
        "n_cells": len(cells),
        "n_kept": len(kept),
        "unsure_cells": [p for p in picks if p["unsure"]],
        "surfaces_skipped": skipped,
        "promoted_to_plane": promoted,
        "fillets_applied": rep["applied"],
        "fillets_skipped": rep["skipped"],
        "solid": {k: rep[k] for k in ("n_solids", "valid", "closed", "n_faces", "volume_mm3",
                                      "areas_used", "areas_unused", "faces_without_area")},
        "graph": graph.to_json(),
    }
    Path(out_step).with_name("60_assemble.json").write_text(json.dumps(report, indent=2))
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mesh", type=Path)
    ap.add_argument("frame", type=Path)
    ap.add_argument("fit", type=Path)
    ap.add_argument("labels", type=Path)
    ap.add_argument("out_step", type=Path)
    ap.add_argument("--margin", type=float, default=None, help="base surface margin, mm")
    a = ap.parse_args()
    emit(assemble(a.mesh, a.frame, a.fit, a.labels, a.out_step, margin=a.margin))


if __name__ == "__main__":
    main()
