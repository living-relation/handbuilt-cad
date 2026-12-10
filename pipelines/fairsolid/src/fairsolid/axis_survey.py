"""Three-axis survey: slice a part along X, Y and Z, find its layers, sketch each layer.

Plan "Auto-sketch and starter script", step 3. Stage 50 only ever sliced along Z. Here each
part axis gets the same treatment - layers found from the slice area, boundaries snapped onto
the flats stage 30 measured - and every layer's outline is redrawn by the sketch fitter.

The slicing and layering are stage 50's own functions, reused by turning the mesh so the
surveyed axis points up. The turns are cyclic, so sketches come back in a right-handed plane:
X is sketched in YZ, Y in ZX, Z in XY.

Which axis a person would extrude along: among the axes whose layer stack reproduces the
part's volume closely, the one with the fewest layers. Each layer is sketched from the slice
with the most material, so a side hole crossing the layer does not notch its outline - side
holes come from stage 30 as their own features.

Input is the part mesh in the canonical frame (stage 20) and the stage 30 report; both are
checked, and a bad input raises SurveyError.
"""
from __future__ import annotations

import math

import numpy as np
import trimesh
from shapely.geometry import Polygon

from .sketch_fit import OutlineError, fit_outline
from .stages.s50_reconstruct import (
    MIN_ISLAND_AREA, _section_polygons, profile_layers, snap_layers,
)

AXES = ("X", "Y", "Z")
PLANES = {"X": "YZ", "Y": "ZX", "Z": "XY"}
PERMUTE = {"X": [1, 2, 0], "Y": [2, 0, 1], "Z": [0, 1, 2]}
PRISMATIC_BAND = 0.05
LAYER_SAMPLES = (0.1, 0.3, 0.5, 0.7, 0.9)
SNAP_REACH_MM = 2.0
AXIS_PARALLEL = 0.999
EDGE_ROUND_MM = 1.5
HOLE_FILL_MAX_FRACTION = 0.2
FLAT_OPENING_TOL_FACTOR = 2.0
BRIDGE_STEP_MM = 0.2
BRIDGE_REACH_MM = 10.0
MAX_BRIDGES = 8


class SurveyError(ValueError):
    """The mesh, report or settings can't be surveyed."""


def _vec(v, where: str) -> np.ndarray:
    try:
        a = np.asarray(v, dtype=float)
    except (TypeError, ValueError):
        raise SurveyError(f"{where} is not numeric") from None
    if a.shape != (3,) or not np.isfinite(a).all():
        raise SurveyError(f"{where} is not a finite 3-vector")
    return a


def _report_parts(report) -> tuple[list[dict], list[dict]]:
    if not isinstance(report, dict) or not isinstance(report.get("areas"), list):
        raise SurveyError("report has no list of areas")
    rounds, flats = [], []
    for a in report["areas"]:
        if not isinstance(a, dict) or not isinstance(a.get("final"), dict):
            raise SurveyError("an area has no final fit")
        f = a["final"]
        if a.get("type") == "round" and a.get("kind") in ("hole", "boss"):
            d = f.get("diameter_mm")
            if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d) or d <= 0:
                raise SurveyError(f"area {a.get('id')} has a bad diameter")
            rounds.append({"id": a.get("id"), "kind": a["kind"],
                           "axis": _vec(f.get("axis"), f"area {a.get('id')} axis"),
                           "point": _vec(f.get("point_mm"), f"area {a.get('id')} point"),
                           "r": float(d) / 2})
        elif a.get("type") == "flat":
            off = f.get("offset_mm")
            if isinstance(off, bool) or not isinstance(off, (int, float)) or not math.isfinite(off):
                raise SurveyError(f"area {a.get('id')} has a bad offset")
            flats.append({"normal": _vec(f.get("normal"), f"area {a.get('id')} normal"),
                          "offset": float(off)})
    return rounds, flats


def _turned(mesh: trimesh.Trimesh, axis: str) -> trimesh.Trimesh:
    m = mesh.copy()
    m.vertices = np.asarray(mesh.vertices)[:, PERMUTE[axis]]
    return m


def _heights(flats: list[dict], axis: str) -> list[float]:
    k = "XYZ".index(axis)
    out = []
    for f in flats:
        n = f["normal"]
        if abs(n[k]) >= AXIS_PARALLEL:
            out.append(f["offset"] / n[k])
    return sorted(set(round(h, 6) for h in out))


def _known_circles(rounds: list[dict], axis: str) -> list[tuple[float, float, float]]:
    k = "XYZ".index(axis)
    out = []
    for r in rounds:
        if abs(r["axis"][k]) >= AXIS_PARALLEL:
            p = r["point"][PERMUTE[axis]]
            out.append((float(p[0]), float(p[1]), r["r"]))
    return out


def _fullest_slice(turned: trimesh.Trimesh, z0: float, z1: float):
    best, best_area = [], -1.0
    for t in LAYER_SAMPLES:
        polys = [p for p in _section_polygons(turned, z0 + t * (z1 - z0)) if p.area >= MIN_ISLAND_AREA]
        area = sum(p.area for p in polys)
        if area > best_area + 1e-9:
            best, best_area = polys, area
    return best, best_area


def _sketch(ring, tol, known):
    pts = np.asarray(ring.coords, dtype=float)
    try:
        return fit_outline(pts, tol, known_circles=known, sharpen_mm=EDGE_ROUND_MM).to_dict()
    except OutlineError as exc:
        return {"segments": [], "tangent": [], "circle": None, "circle_source": None,
                "max_deviation_mm": None, "error": str(exc)}


def _buildable(sk: dict) -> bool:
    """A loop a CAD sketch can close: a circle, or at least two pieces that enclose an area."""
    if sk.get("error"):
        return False
    if sk.get("circle") is not None:
        return True
    segs = sk.get("segments") or []
    return len(segs) >= 3 or (len(segs) == 2 and any(s.get("kind") == "arc" for s in segs))


def _survey_axis(mesh, axis, rounds, flats, tol, volume) -> dict:
    turned = _turned(mesh, axis)
    try:
        layers = profile_layers(turned)
    except ValueError as exc:
        return {"plane": PLANES[axis], "layers": [], "volume_ratio": 0.0,
                "coaxial_circles": None, "error": str(exc)}
    heights = _heights(flats, axis)
    if heights:
        layers = snap_layers(layers, heights, tol=SNAP_REACH_MM)
    known = _known_circles(rounds, axis)
    out_layers, shapes, stack = [], [], 0.0
    for layer in layers:
        z0, z1 = float(layer["z0"]), float(layer["z1"])
        polys, area = _fullest_slice(turned, z0, z1)
        stack += area * (z1 - z0)
        lay, kept = _layer(z0, z1, polys, tol, known)
        out_layers.append(lay)
        shapes.append(kept)
    return {"plane": PLANES[axis], "layers": out_layers,
            "volume_ratio": stack / volume if volume > 0 else 0.0,
            "coaxial_circles": _coaxial(out_layers, tol), "_shapes": shapes, "_known": known}


def _layer(z0: float, z1: float, polys, tol: float, known) -> tuple[dict, list]:
    """One layer: every slice polygon sketched as an island. Returns the layer and the
    polygons of the islands it kept, in island order (for the overlap checks)."""
    islands, kept, dropped = [], [], 0
    for poly in sorted(polys, key=lambda p: -p.area):
        outer = _sketch(poly.exterior, tol, known)
        if not _buildable(outer):
            dropped += 1
            continue
        holes = []
        for ring in poly.interiors:
            sk = _sketch(ring, tol, known) if Polygon(ring).area >= MIN_ISLAND_AREA else {"error": "tiny"}
            if _buildable(sk):
                holes.append(sk)
            else:
                dropped += 1
        islands.append({"area_mm2": round(float(poly.area), 4), "outer": outer, "holes": holes})
        kept.append(poly)
    return {"from_mm": z0, "to_mm": z1, "islands": islands, "loops_dropped": dropped}, kept


def _stack_volume(layers: list[dict], shapes: list[list]) -> float:
    return sum(sum(p.area for p in polys) * (lay["to_mm"] - lay["from_mm"])
               for lay, polys in zip(layers, shapes))


def _overlaps(a, b) -> bool:
    try:
        return a.intersection(b).area >= MIN_ISLAND_AREA
    except Exception:  # noqa: BLE001 - shapely raises several kinds on bad rings
        return a.buffer(0).intersection(b.buffer(0)).area >= MIN_ISLAND_AREA


def pieces(layers: list[dict], shapes: list[list]) -> list[set]:
    """Which islands the stacked extrudes join into one piece: islands in touching layers
    are joined when their outlines overlap. Largest piece (by volume) first."""
    nodes = [(i, j) for i, polys in enumerate(shapes) for j in range(len(polys))]
    parent = {n: n for n in nodes}

    def find(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for i in range(len(shapes) - 1):
        for j, a in enumerate(shapes[i]):
            for k, b in enumerate(shapes[i + 1]):
                if _overlaps(a, b):
                    parent[find((i, j))] = find((i + 1, k))
    groups: dict = {}
    for n in nodes:
        groups.setdefault(find(n), set()).add(n)

    def vol(g):
        return sum(shapes[i][j].area * (layers[i]["to_mm"] - layers[i]["from_mm"]) for i, j in g)

    return sorted(groups.values(), key=lambda g: (-vol(g), min(g)))


def _bridge_probe(turned, layers, shapes, main: set, i: int, j: int, nb: int, step: float):
    """Slices into layer `nb` from the face it shares with layer `i`. Returns the offsets
    (mm from that face) whose slice has one island over both island (i, j) and a main-piece
    island of layer `nb`, with those slices; stops at the first miss after a hit."""
    up = nb > i
    face = layers[i]["to_mm"] if up else layers[i]["from_mm"]
    span = layers[nb]["to_mm"] - layers[nb]["from_mm"]
    reach = min(BRIDGE_REACH_MM, span - step)
    targets = [shapes[nb][k] for k in range(len(shapes[nb])) if (nb, k) in main]
    if not targets:
        return []
    hits, d = [], step
    while d <= reach + 1e-9:
        z = face + d if up else face - d
        polys = [p for p in _section_polygons(turned, z) if p.area >= MIN_ISLAND_AREA]
        if any(_overlaps(p, shapes[i][j]) and any(_overlaps(p, t) for t in targets) for p in polys):
            hits.append((d, polys))
        elif hits:
            break
        d += step
    return hits


def _bridge(turned, layers: list[dict], shapes: list[list], tol: float, known,
            heights: list[float]) -> tuple[list[dict], int]:
    """Join loose pieces of the layer stack (plan "Auto-sketch", follow-up 2026-12-10).

    A layer is sketched from its fullest slice, so a thin flange near its end can be
    missed, and an island below it then floats free (the real pedal adapter built as two
    solids). For each loose island, slice into the next layer from their shared face: when
    the scan there joins the island to the main piece, that band is split off as its own
    thin layer, sketched from the scan, and ends at a measured flat when one is near.
    Returns one record per bridge and the number of pieces left.
    """
    bridges: list[dict] = []
    step = max(2 * tol, BRIDGE_STEP_MM)
    for _ in range(MAX_BRIDGES):
        groups = pieces(layers, shapes)
        if len(groups) <= 1:
            break
        main, done = groups[0], False
        for group in groups[1:]:
            for i, j in sorted(group):
                for nb in (i + 1, i - 1):
                    if not 0 <= nb < len(layers):
                        continue
                    hits = _bridge_probe(turned, layers, shapes, main, i, j, nb, step)
                    if not hits:
                        continue
                    up = nb > i
                    face = layers[i]["to_mm"] if up else layers[i]["from_mm"]
                    depth = min(hits[-1][0] + step / 2, layers[nb]["to_mm"] - layers[nb]["from_mm"] - step)
                    end = face + depth if up else face - depth
                    near = [h for h in heights if abs(h - end) <= step
                            and (h - face) * (1 if up else -1) >= step]
                    if near:
                        end = min(near, key=lambda h: abs(h - end))
                    polys = max(hits, key=lambda h: sum(p.area for p in h[1]))[1]
                    z0, z1 = (face, end) if up else (end, face)
                    thin, kept = _layer(z0, z1, polys, tol, known)
                    rest = dict(layers[nb])
                    if up:
                        rest["from_mm"] = end
                        layers[nb:nb + 1] = [thin, rest]
                        shapes[nb:nb + 1] = [kept, shapes[nb]]
                    else:
                        rest["to_mm"] = end
                        layers[nb:nb + 1] = [rest, thin]
                        shapes[nb:nb + 1] = [shapes[nb], kept]
                    bridges.append({"from_mm": round(z0, 4), "to_mm": round(z1, 4),
                                    "joins_layer": i + 1 if up else i, "islands": len(thin["islands"])})
                    done = True
                    break
                if done:
                    break
            if done:
                break
        if not done:
            break
    return bridges, len(pieces(layers, shapes))


def _coaxial(layers: list[dict], tol: float):
    centres = []
    for layer in layers:
        if len(layer["islands"]) != 1:
            return None
        c = layer["islands"][0]["outer"].get("circle")
        if c is None:
            return None
        centres.append(c[:2])
    if not centres:
        return None
    c = np.mean(np.asarray(centres), axis=0)
    if max(math.dist(c, q) for q in centres) > tol:
        return None
    return [float(c[0]), float(c[1])]


def _pick(axes: dict) -> str:
    good = [a for a in AXES if axes[a]["layers"] and abs(1 - axes[a]["volume_ratio"]) <= PRISMATIC_BAND]
    pool = good or [a for a in AXES if axes[a]["layers"]]
    if not pool:
        raise SurveyError("no axis gives a layer stack; the part is not prismatic or turned")
    return min(pool, key=lambda a: (len(axes[a]["layers"]) if good else 0,
                                    abs(1 - axes[a]["volume_ratio"]), -AXES.index(a)))


def _boundary_loops(mesh: trimesh.Trimesh) -> list[list[tuple[int, int]]]:
    """Open edges of the scan surface, chained into loops of oriented edges."""
    open_rows = trimesh.grouping.group_rows(mesh.edges_sorted, require_count=1)
    if len(open_rows) == 0:
        return []
    nxt: dict[int, tuple[int, int]] = {}
    for a, b in mesh.edges[open_rows]:
        if int(a) in nxt:
            raise SurveyError("the scan surface is pinched at an open edge; repair it in cleanup")
        nxt[int(a)] = (int(a), int(b))
    loops, seen = [], set()
    for start in nxt:
        if start in seen:
            continue
        loop, v = [], start
        while v not in seen:
            if v not in nxt:
                raise SurveyError("an open edge of the scan surface does not form a loop")
            seen.add(v)
            loop.append(nxt[v])
            v = nxt[v][1]
        if v != start:
            raise SurveyError("an open edge of the scan surface does not form a loop")
        loops.append(loop)
    return loops


def _flat_cap(ring: np.ndarray, loop, flat_tol: float) -> np.ndarray | None:
    """Triangles closing a flat opening with its own vertices, or None if it is not flat."""
    import manifold3d

    centre = ring.mean(axis=0)
    _, _, vt = np.linalg.svd(ring - centre)
    if float(np.abs((ring - centre) @ vt[2]).max()) > flat_tol:
        return None
    flat = (ring - centre) @ vt[:2].T
    nxt = np.roll(flat, -1, axis=0)
    if (flat[:, 0] * nxt[:, 1] - nxt[:, 0] * flat[:, 1]).sum() < 0:
        flat = flat[::-1]
        ids = [a for a, _ in loop][::-1]
    else:
        ids = [a for a, _ in loop]
    tris = np.asarray(manifold3d.triangulate([flat]), dtype=np.int64)
    if len(tris) != len(ids) - 2:
        return None
    cap = np.asarray(ids, dtype=np.int64)[tris]
    a, b = loop[0]
    if any(t[i] == a and t[(i + 1) % 3] == b for t in cap for i in range(3)):
        cap = cap[:, ::-1]
    return cap


def close_small_holes(mesh: trimesh.Trimesh, tol: float) -> tuple[trimesh.Trimesh, list[dict]]:
    """Close the gaps a real scan surface keeps after cleanup.

    A pinhole (no longer around than a fifth of the part's diagonal) is capped with a fan
    round its centre. A larger opening is capped only when it is flat to within twice the
    tolerance: that is a face the scan was cut off at, and a flat cap is what the part has.
    Anything else is missing data and is refused rather than guessed. Returns the closed
    mesh and one record per capped opening.
    """
    if mesh.is_watertight:
        return mesh, []
    loops = _boundary_loops(mesh)
    limit = HOLE_FILL_MAX_FRACTION * float(np.linalg.norm(mesh.extents))
    verts = [np.asarray(mesh.vertices, dtype=float)]
    faces = [np.asarray(mesh.faces, dtype=np.int64)]
    capped = []
    n = len(mesh.vertices)
    for loop in loops:
        ring = np.array([mesh.vertices[a] for a, _ in loop], dtype=float)
        perimeter = float(np.linalg.norm(np.roll(ring, -1, axis=0) - ring, axis=1).sum())
        if perimeter <= limit:
            verts.append(ring.mean(axis=0)[None, :])
            faces.append(np.array([[b, a, n] for a, b in loop], dtype=np.int64))
            n += 1
            capped.append({"perimeter_mm": round(perimeter, 3), "how": "pinhole"})
            continue
        cap = _flat_cap(ring, loop, FLAT_OPENING_TOL_FACTOR * tol)
        if cap is None:
            raise SurveyError(f"the scan surface has an open area {perimeter:.1f} mm around that is "
                              "not flat; fill it in cleanup before sketching")
        faces.append(cap)
        capped.append({"perimeter_mm": round(perimeter, 3), "how": "flat",
                       "centre_mm": [round(float(v), 3) for v in ring.mean(axis=0)]})
    closed = trimesh.Trimesh(np.vstack(verts), np.vstack(faces), process=True)
    if not (closed.is_watertight and closed.is_winding_consistent):
        raise SurveyError("mesh is not closed and its gaps could not be capped")
    return closed, capped


def survey(mesh: trimesh.Trimesh, report: dict, tol: float) -> dict:
    """Survey all three axes. Raises SurveyError on bad input."""
    if isinstance(tol, bool) or not isinstance(tol, (int, float)) or not math.isfinite(tol) or tol <= 0:
        raise SurveyError(f"tolerance must be a finite number above zero, not {tol!r}")
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise SurveyError("no mesh")
    rounds, flats = _report_parts(report)
    mesh, capped = close_small_holes(mesh, tol)
    volume = float(abs(mesh.volume))
    axes = {a: _survey_axis(mesh, a, rounds, flats, tol, volume) for a in AXES}
    main = _pick(axes)
    m = axes[main]
    if m["layers"]:
        m["bridges"], m["pieces"] = _bridge(_turned(mesh, main), m["layers"], m["_shapes"], tol,
                                            m["_known"], _heights(flats, main))
        if m["bridges"] and volume > 0:
            m["volume_ratio"] = _stack_volume(m["layers"], m["_shapes"]) / volume
    for a in axes.values():
        a.pop("_shapes", None)
        a.pop("_known", None)
    return {"tolerance_mm": tol, "volume_mm3": volume, "axes": axes, "main_axis": main,
            "scan_gaps_capped": capped}
