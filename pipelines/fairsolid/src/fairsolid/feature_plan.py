"""Feature list: turn a three-axis survey and the stage 30 fits into named CAD features.

Plan "Auto-sketch and starter script", step 3. The output (`55_features.json`) is the
interface between measuring and modelling: the starter-script writer reads it, the
closed-solid work can seed its topology from it, and the freeform work fills in its
`freeform_patch` entries. It holds no mesh data, only named features and sizes.

Rules it follows:

* Bodies first, then cuts: extrudes or one revolve along the main axis, then holes.
* Every measured hole (any axis) is one hole feature with the exact stage 30 size. A slice
  loop that is a measured hole is left to that hole feature, never drawn twice.
* Shared sizes are shared named values: equal hole diameters, the boundary between two
  layers, a revolve step radius. That is how constraints are kept without a solver.
* Fillets come last (CAD rule 11), so fitted fillets are flagged, not modelled here.
* Freeform areas become `freeform_patch` placeholders; their surface comes from the
  freeform work. Bosses on a side axis are flagged for the agent.
* Thin layers the survey added to join a loose island (its `bridges`) are flagged, and so
  is a stack that still falls into several pieces.
"""
from __future__ import annotations

import math
from pathlib import Path

from .axis_survey import AXES, PLANES, PERMUTE

AXIS_PARALLEL = 0.999
SAME_SIZE_MM = 1e-6


class PlanError(ValueError):
    """The survey or report can't be turned into a feature list."""


def _num(v, where: str, *, positive: bool = False) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise PlanError(f"{where} is not a finite number")
    if positive and v <= 0:
        raise PlanError(f"{where} must be above zero")
    return float(v)


def _vec(v, where: str) -> list[float]:
    if not isinstance(v, list) or len(v) != 3:
        raise PlanError(f"{where} is not a 3-vector")
    return [_num(x, where) for x in v]


class _Params:
    def __init__(self):
        self.values: dict[str, float] = {}
        self.counts: dict[str, int] = {}

    def new(self, stem: str, value: float) -> str:
        self.counts[stem] = self.counts.get(stem, 0) + 1
        name = f"{stem}_{self.counts[stem]}"
        self.values[name] = value
        return name

    def shared(self, stem: str, value: float) -> str:
        for name, v in self.values.items():
            if name.rsplit("_", 1)[0] == stem and abs(v - value) <= SAME_SIZE_MM:
                return name
        return self.new(stem, value)


def _check_survey(s) -> dict:
    if not isinstance(s, dict) or s.get("main_axis") not in AXES:
        raise PlanError("survey has no main axis")
    axes = s.get("axes")
    if not isinstance(axes, dict) or any(a not in axes for a in AXES):
        raise PlanError("survey is missing an axis")
    main = axes[s["main_axis"]]
    if not isinstance(main.get("layers"), list) or not main["layers"]:
        raise PlanError("main axis has no layers")
    return main


def _bounds(params: _Params, axis: str, layers: list[dict]) -> list[str]:
    stem = axis.lower()
    edges = [_num(layers[0]["from_mm"], "layer start")]
    for layer in layers:
        edges.append(_num(layer["to_mm"], "layer end"))
    return [params.new(stem, e) for e in edges]


def _hole_holes(island: dict) -> list[dict]:
    return [h for h in island["holes"] if h.get("circle_source") is None]


def _bodies(params: _Params, axis: str, main: dict) -> list[dict]:
    layers = main["layers"]
    names = _bounds(params, axis, layers)
    if main.get("coaxial_circles") is not None:
        steps = []
        for i, layer in enumerate(layers):
            r = _num(layer["islands"][0]["outer"]["circle"][2], "revolve radius", positive=True)
            steps.append({"from_param": names[i], "to_param": names[i + 1],
                          "radius_param": params.shared("r_step", r)})
        return [{"op": "revolve", "name": "turned_body", "axis": axis, "plane": PLANES[axis],
                 "center": list(main["coaxial_circles"]), "steps": steps,
                 "inner": [h for layer in layers for h in _hole_holes(layer["islands"][0])]}]
    out = []
    for i, layer in enumerate(layers):
        for j, island in enumerate(layer["islands"]):
            out.append({"op": "extrude", "name": f"layer{i + 1}_body{j + 1}", "axis": axis,
                        "plane": PLANES[axis], "from_param": names[i], "to_param": names[i + 1],
                        "sketch": island["outer"], "inner": _hole_holes(island)})
    return out


def _holes(params: _Params, report: dict) -> list[dict]:
    out = []
    for a in report.get("areas", []):
        if a.get("type") != "round" or a.get("kind") != "hole":
            continue
        f = a.get("final") or {}
        d = _num(f.get("diameter_mm"), f"hole {a.get('id')} diameter", positive=True)
        length = (a.get("fit") or {}).get("length_mm")
        length = _num(length, f"hole {a.get('id')} length", positive=True) if length is not None else None
        tol = _num(report.get("tolerance", {}).get("value_mm", 0.1), "tolerance", positive=True)
        axis = _vec(f.get("axis"), f"hole {a.get('id')} axis")
        axis = [float(round(x)) if abs(abs(x) - 1) <= 1 - AXIS_PARALLEL else x for x in axis]
        out.append({"op": "hole", "name": f"hole_{len(out) + 1}", "source_area": a.get("id"),
                    "axis": axis, "point_mm": _vec(f.get("point_mm"), f"hole {a.get('id')} point"),
                    "diameter_param": params.shared("hole_d", d),
                    "length_mm": None if length is None else length + 2 * tol})
    return out


def _slice_holes(params: _Params, survey: dict, holes: list[dict], tol: float) -> list[dict]:
    found = []
    for axis in AXES:
        if axis == survey["main_axis"]:
            continue
        k = PERMUTE[axis]
        for layer in survey["axes"][axis].get("layers", []):
            for island in layer["islands"]:
                for h in island["holes"]:
                    if h.get("circle") is None or h.get("circle_source") is not None:
                        continue
                    u, v, r = (_num(x, "slice hole") for x in h["circle"])
                    lo, hi = _num(layer["from_mm"], "layer start"), _num(layer["to_mm"], "layer end")
                    for f in found:
                        if (f["axis_name"] == axis and math.dist(f["uv"], (u, v)) <= tol
                                and abs(f["r"] - r) <= tol and lo <= f["hi"] + tol and hi >= f["lo"] - tol):
                            f["lo"], f["hi"] = min(f["lo"], lo), max(f["hi"], hi)
                            break
                    else:
                        found.append({"axis_name": axis, "uv": (u, v), "r": r, "lo": lo, "hi": hi, "k": k})
    out = []
    for f in found:
        point = [0.0, 0.0, 0.0]
        point[f["k"][0]], point[f["k"][1]], point[f["k"][2]] = f["uv"][0], f["uv"][1], (f["lo"] + f["hi"]) / 2
        axis_vec = [0.0, 0.0, 0.0]
        axis_vec[f["k"][2]] = 1.0
        d = 2 * f["r"]
        same = [n for n, v in params.values.items() if n.startswith("hole_d_") and abs(v - d) <= tol]
        out.append({"op": "hole", "name": f"hole_{len(holes) + len(out) + 1}", "source_area": None,
                    "source": "slices", "axis": axis_vec, "point_mm": point,
                    "diameter_param": same[0] if same else params.shared("hole_d", round(d, 4)),
                    "length_mm": f["hi"] - f["lo"] + 2 * tol})
    return out


def _flags_and_patches(report: dict, main_axis: str) -> tuple[list[dict], list[dict]]:
    flags, patches = [], []
    k = "XYZ".index(main_axis)
    fillets = [a["id"] for a in report.get("areas", [])
               if a.get("kind") == "fillet" or a.get("type") == "blend"]
    if fillets:
        flags.append({"code": "fillets_left_for_last", "areas": fillets,
                      "note": "fitted fillets and blends are added last, after every cut (rule 11)"})
    side_bosses = [a["id"] for a in report.get("areas", [])
                   if a.get("kind") == "boss" and abs((a.get("final") or {}).get("axis", [0, 0, 0])[k]) < AXIS_PARALLEL]
    if side_bosses:
        flags.append({"code": "side_boss_not_modelled", "areas": side_bosses,
                      "note": "a boss off the main axis needs a feature written by hand"})
    free = [a for a in report.get("areas", []) if a.get("type") == "freeform"]
    if free:
        surfaces = report.get("freeform_surfaces") if isinstance(report.get("freeform_surfaces"), dict) else {}
        written = [w.get("id") for w in surfaces.get("written") or [] if isinstance(w, dict)]
        fitted = bool(surfaces.get("step")) and all(
            (a.get("surface") or {}).get("step") is True and a["id"] in written for a in free)
        patches.append({"op": "freeform_patch", "name": "freeform_1",
                        "source_areas": [a["id"] for a in free],
                        "step_face": Path(str(surfaces["step"])).name if fitted else None,
                        "faces": [written.index(a["id"]) for a in free] if fitted else [],
                        "status": "fitted" if fitted else "waiting for a fitted surface"})
    return flags, patches


def plan_features(survey: dict, report: dict) -> dict:
    """Build the feature list. Raises PlanError on a bad survey or report."""
    main = _check_survey(survey)
    if not isinstance(report, dict) or not isinstance(report.get("areas"), list):
        raise PlanError("report has no list of areas")
    axis = survey["main_axis"]
    params = _Params()
    bodies = _bodies(params, axis, main)
    holes = _holes(params, report)
    tol = _num(survey.get("tolerance_mm", 0.1), "tolerance", positive=True)
    extra = _slice_holes(params, survey, holes, tol)
    holes += extra
    flags, patches = _flags_and_patches(report, axis)
    if extra:
        flags.append({"code": "holes_from_slices", "areas": [h["name"] for h in extra],
                      "note": "round holes seen in slices that stage 30 did not fit; size not table-snapped"})
    sharp = sum(len(isl["outer"].get("sharpened") or []) for layer in main["layers"] for isl in layer["islands"])
    if sharp:
        flags.append({"code": "corners_sharpened", "areas": [],
                      "note": f"{sharp} small scan-rounded corners made sharp; add real edge rounds last"})
    loops = [sk for layer in main["layers"] for isl in layer["islands"]
             for sk in [isl["outer"], *isl.get("holes", [])]]
    redrawn = sum(1 for sk in loops if sk.get("fallback"))
    if redrawn:
        flags.append({"code": "outlines_simplified", "areas": [],
                      "note": f"{redrawn} outline(s) crossed themselves once fitted and were redrawn "
                              "plainer (no snapping, or straight lines only); tidy them by hand"})
    dropped = sum(int(layer.get("loops_dropped") or 0) for layer in main["layers"])
    if dropped:
        flags.append({"code": "small_loops_left_out", "areas": [],
                      "note": f"{dropped} tiny or unclosable slice loop(s) (scan specks, slivers) "
                              "left out of the sketches; check nothing real is missing"})
    flat_caps = [g for g in survey.get("scan_gaps_capped") or [] if g.get("how") == "flat"]
    if flat_caps:
        flags.append({"code": "scan_opening_capped_flat", "areas": [],
                      "note": f"{len(flat_caps)} flat opening(s) in the scan closed with a flat face "
                              "(the scan was cut off there); check the real part has a face there"})
    bridges = main.get("bridges") or []
    if bridges:
        bands = ", ".join(f"{b['from_mm']:.2f}..{b['to_mm']:.2f}" for b in bridges)
        flags.append({"code": "layers_bridged", "areas": [],
                      "note": f"{len(bridges)} thin layer(s) ({bands} mm along {axis}) sketched from the "
                              "scan to join a loose island to the body; check the joint"})
    if int(main.get("pieces") or 1) > 1:
        flags.append({"code": "loose_pieces", "areas": [],
                      "note": f"the layer stack still builds as {main['pieces']} separate pieces; "
                              "join them by hand (the build is not one part until then)"})
    coax = [{"type": "coaxial", "source_areas": g.get("areas", [])}
            for g in (report.get("snaps") or {}).get("coaxial", []) if g.get("snapped")]
    return {
        "version": 1,
        "units": "mm",
        "frame": "canonical part frame (stage 20)",
        "tolerance_mm": survey.get("tolerance_mm"),
        "main_axis": axis,
        "sketch_plane": PLANES[axis],
        "sketch_axes": ["XYZ"[i] for i in PERMUTE[axis][:2]],
        "volume_ratio": main.get("volume_ratio"),
        "params": params.values,
        "features": bodies + holes + patches,
        "constraints": coax,
        "flags": flags,
    }
