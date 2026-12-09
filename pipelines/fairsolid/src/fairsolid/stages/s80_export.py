"""Stage 80 - world placement, and the opt-in mesh-only export.

Two helpers:

  place_solid()      takes a solid that a parametric stage already produced
                     (in unit-cube space) and moves it into world coordinates.

  export_mesh_only() writes the aligned, true-scale scan as an STL, and only
                     when the user explicitly asks for it (`choose
                     --mesh-fallback`). It is a MESH, not a solid: it is never
                     written as STEP, never named "part", and never becomes the
                     run's "primary" deliverable.

The old faceted fallback (sewing triangles into a STEP "solid" and promoting it
to primary when reconstruction failed) was removed on 2026-12-08 by the
owner's decision: deliverables are smooth solid bodies only, and a failed run
writes a failure note instead of a disguised mesh.

Run standalone:
    python -m fairsolid.stages.s80_export MESH FRAME OUT.stl [--faces N]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import trimesh

from ..geom import Frame
from ..subproc import emit

# Triangle budget for the opt-in mesh-only STL. Matches the old fallback's
# budget: ~0.1 mm of shape on a 100 mm part, small enough for slicers and CAD.
DEFAULT_MESH_BUDGET = 8_000

MESH_ONLY_LABEL = "MESH ONLY - NOT A SOLID BODY"


def align_mesh(mesh: trimesh.Trimesh, frame: Frame) -> trimesh.Trimesh:
    """Move a scan-space mesh into canonical CAD coordinates, in real mm."""
    out = mesh.copy()
    out.vertices = frame.to_canonical(np.asarray(out.vertices, dtype=float))
    return out


def _decimate(mesh: trimesh.Trimesh, budget: int) -> trimesh.Trimesh:
    """Decimate while KEEPING the mesh watertight.

    Stage 10 already decimates with pymeshlab and `preservetopology=True`,
    which is why its output is a single watertight body. This used trimesh's
    `simplify_quadric_decimation` instead, and that offers no topological
    guarantee: taking the idealised knuckle from 200k to 8k faces turned one
    watertight body into 25 components - the part plus two dozen scraps of
    2-22 faces - and the main body stopped being watertight. Sewing that
    produced a solid which imported but failed isValid().

    Using the same decimator in both places fixes it at the source, rather
    than trying to heal the damage afterwards.
    """
    import pymeshlab

    ms = pymeshlab.MeshSet()
    ms.add_mesh(pymeshlab.Mesh(
        vertex_matrix=np.asarray(mesh.vertices, dtype=float),
        face_matrix=np.asarray(mesh.faces, dtype=np.int32)))
    ms.apply_filter("meshing_decimation_quadric_edge_collapse",
                    targetfacenum=budget, preserveboundary=True,
                    preservenormal=True, preservetopology=True,
                    planarquadric=True, autoclean=True)
    # Drop any debris the collapse still leaves behind.
    ms.apply_filter("meshing_remove_connected_component_by_face_number",
                    mincomponentsize=max(50, budget // 100))
    m = ms.current_mesh()
    out = trimesh.Trimesh(m.vertex_matrix(), m.face_matrix(), process=False)
    if not out.is_watertight:
        out.fill_holes()
        out.remove_unreferenced_vertices()
    return out


def export_mesh_only(
    mesh_path: Path,
    frame_path: Path,
    out_stl: Path,
    *,
    face_budget: int = DEFAULT_MESH_BUDGET,
) -> dict:
    """Aligned, true-scale STL of the scan. Opt-in only; never a solid."""
    if out_stl.suffix.lower() != ".stl":
        raise ValueError(f"mesh-only output must be .stl, got {out_stl.name}")
    frame = Frame.load(frame_path)
    mesh = trimesh.load(mesh_path, force="mesh", process=False)
    aligned = align_mesh(mesh, frame)

    faces_before = len(aligned.faces)
    if faces_before > face_budget:
        aligned = _decimate(aligned, face_budget)

    out_stl.parent.mkdir(parents=True, exist_ok=True)
    aligned.export(str(out_stl))
    return {
        "label": MESH_ONLY_LABEL,
        "stl": str(out_stl),
        "is_solid": False,
        "faces_before": faces_before,
        "faces_exported": int(len(aligned.faces)),
        "watertight": bool(aligned.is_watertight),
        "extents_mm": (aligned.bounds[1] - aligned.bounds[0]).astype(float).tolist(),
        "bytes": out_stl.stat().st_size if out_stl.exists() else 0,
    }


def place_solid(solid, frame: Frame):
    """Move a unit-cube-space CadQuery solid into world mm.

    This is the inverse no published scan-to-CAD model performs. Applied as a
    single transform on the B-Rep rather than per-vertex, so exact analytic
    surfaces stay exact.
    """
    import cadquery as cq

    wp = cq.Workplane(obj=solid) if not isinstance(solid, cq.Workplane) else solid
    # Undo normalisation only. The frame rotation is intentionally NOT undone:
    # the deliverable should sit on the global planes, not back at the
    # scanner's arbitrary pose.
    return (wp.val()
            .scale(1.0 / frame.scale)
            .translate(cq.Vector(*frame.centre)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mesh", type=Path)
    ap.add_argument("frame", type=Path)
    ap.add_argument("out_stl", type=Path)
    ap.add_argument("--faces", type=int, default=DEFAULT_MESH_BUDGET)
    a = ap.parse_args()
    emit(export_mesh_only(a.mesh, a.frame, a.out_stl, face_budget=a.faces))


if __name__ == "__main__":
    main()
