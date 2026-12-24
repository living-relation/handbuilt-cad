"""The curved-part route of stage 60: fits + scan -> one closed solid.

Flats and rounds keep their fitted surface, curved areas are filled with smooth
patches tied to their neighbours' edges (net_solid.py), fillets go on last. The
report lists every joint that is not as good as asked, every patch off the scan
and every fitted surface that had to be given up, so nothing is silent.
"""
from __future__ import annotations

import numpy as np
import trimesh

from .fillet_apply import apply_fillets
from .label_net import build_net, closed_scan
from .net_joints import _arc_mm, _eval, gap_and_angle, outward_sign
from .net_solid import Patch, build
from .solid_tidy import Assembled

# A smooth joint is reported when its two sides lean further apart than this.
JOINT_ANGLE_REPORT_DEG = 2.0
CORNER_MM = 1.0


def joints(net, en, patches: dict[int, Patch]) -> list[dict]:
    """Every border between two faces: kind, length, measured gap and crease.

    The gap is how far each side's surface really is from the shared edge. The
    crease is given apart for the last CORNER_MM at each end: where three patches
    meet in one point their slopes never agree perfectly."""
    out = []
    sign: dict[int, float] = {}

    def side(rid, i, e):
        s = net.surf[rid]
        if s is not None:
            if rid not in sign:
                sign[rid] = outward_sign(net, rid)
            return e.points - s.signed(e.points)[:, None] * s.normals(e.points), sign[rid] * s.normals(e.points)
        surf = patches[rid].filled.surface
        kn, c = patches[rid].pcurves[i]
        x = (e.params - e.params[0]) / (e.params[-1] - e.params[0])
        uv = _eval(kn, c, x)
        return surf.at(uv), surf.normals(uv)

    for i, e in enumerate(en.edges):
        if e.kind == "seam":
            continue
        (a, na), (b, nb) = side(e.left, i, e), side(e.right, i, e)
        gap, angle = gap_and_angle(a, b, na, nb)
        run = _arc_mm(e.points)
        inner = np.minimum(run, run[-1] - run) > min(CORNER_MM, run[-1] / 4)
        out.append({"between": [int(e.left), int(e.right)],
                    "smooth": bool(e.smooth),
                    "length_mm": round(float(run[-1]), 3),
                    "gap_mm": round(float(gap.max()), 5),
                    "angle_deg": round(float(angle[inner].max()), 2),
                    "corner_angle_deg": round(float(angle[~inner].max()), 2)})
    return out


def assemble_patches(scan: trimesh.Trimesh, labels: np.ndarray, areas: list[dict], *,
                     tol: float, noise_mm: float, min_area: float | None = None) -> tuple[Assembled, dict]:
    """Closed solid of a part with curved areas, and what it is made of.

    Raises AssemblyError (or NetError) with the reason when it cannot be done."""
    from .stages.s30_fit import MIN_PATCH_FRAC, MIN_PATCH_MM2, freeform_charts, texture_limit
    cap = texture_limit(noise_mm)
    if min_area is None:
        min_area = max(MIN_PATCH_MM2, MIN_PATCH_FRAC * float(scan.area))
    mesh, lab, areas, caps = closed_scan(scan, labels, areas, tol)
    adj, farea = np.asarray(mesh.face_adjacency), np.asarray(mesh.area_faces)

    def charts(mask, normals):
        return freeform_charts(mask, adj, normals, farea, min_area)[0]

    net = build_net(mesh, lab, areas, tol, charts=charts, min_area=min_area)
    solid, net, en, patches, faces = build(net, areas, cap=cap, min_area=min_area)
    sources = {}
    for rid, f in faces.items():
        if net.surf[rid] is not None:
            sources.setdefault(net.surf[rid].area, f)
    done = apply_fillets(solid, [a for a in areas if a.get("kind") == "fillet"], sources, apart=True)
    done.report["faces_without_area"] = max(0, done.report["faces_without_area"] - len(patches))
    J = joints(net, en, patches)
    farea = np.asarray(net.mesh.area_faces)          # smoothing and closing tunnels change the scan's copy
    smooth = [j for j in J if j["smooth"]]
    report = {
        "scan_volume_mm3": float(mesh.volume),
        "scan_closed_by": caps,
        "n_patches": len(patches),
        "patch_share_of_area": round(float(sum(farea[net.lab == r].sum() for r in patches) / farea.sum()), 4),
        "patches_off_scan": [{"patch": int(r), "p95_mm": round(p.p95, 4)}
                             for r, p in sorted(patches.items()) if p.p95 > tol],
        "tight_corners": [{"patch": int(r), "at_mm": np.round(p.filled.turn_at, 2).tolist(),
                           "crumple_mm2": round(p.fold_mm2, 3)}
                          for r, p in sorted(patches.items()) if p.fold_mm2 > 0],
        # Faces a print or an STL export may drop, and tips that come close to that.
        "weak_faces_left": net.log.get("weak_faces_left", 0),
        "sharp_tips_left": net.log.get("sharp_tips_left", 0),
        "surfaces_given_up": net.log.get("given_up", []),
        # Bad scan that was smoothed over. The grade still uses the scan as it came.
        "scan_repairs": {k: net.log[k] for k in ("burrs_flattened", "ground_smoothed", "tunnels_closed")
                         if k in net.log},
        "joints": {
            "count": len(J), "smooth": len(smooth),
            "max_gap_mm": max((j["gap_mm"] for j in J), default=0.0),
            "max_smooth_angle_deg": max((j["angle_deg"] for j in smooth), default=0.0),
            "max_corner_angle_deg": max((j["corner_angle_deg"] for j in smooth), default=0.0),
            "smooth_over_%g_deg" % JOINT_ANGLE_REPORT_DEG:
                sum(j["angle_deg"] > JOINT_ANGLE_REPORT_DEG for j in smooth),
        },
        "borders": J,
    }
    return done, report
