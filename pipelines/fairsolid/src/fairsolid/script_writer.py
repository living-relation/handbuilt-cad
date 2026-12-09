"""Starter script: write a build123d model from the feature list, and run it.

Plan "Auto-sketch and starter script", step 4. The script is the agent's starting point
and, when it passes the deviation check, the run's result. It follows the toolkit's
build123d style: every size is a named constant at the top (change one, run again, get a
new STEP), bodies first, then cuts, and no fillets (CAD rule 11: fillets go last).

The feature list is untrusted input. Names must be plain identifiers and values plain
numbers; free text (flag notes) is written only as Python string literals. Anything else
raises ScriptError and no script is written.

The script runs in the CAD toolkit's own environment (CAD_PY), never Fairsolid's - the two
OCP builds clash. It reports success only for exactly one valid solid; valid solids that are
not one piece are still exported, as an attempt to compare against, never as the part. It
always prints one JSON line saying what it built.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path

from .axis_survey import PERMUTE

NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
DIGITS = 6
RUN_TIMEOUT_S = 900
THRU_FACTOR = 2.0


class ScriptError(ValueError):
    """The feature list can't be written as a safe script."""


def _name(n) -> str:
    if not isinstance(n, str) or not NAME.fullmatch(n):
        raise ScriptError(f"not a plain name: {n!r}")
    return n


def _num(v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ScriptError(f"not a finite number: {v!r}")
    return round(float(v), DIGITS)


def _pt(p, n=2) -> tuple:
    if not isinstance(p, (list, tuple)) or len(p) != n:
        raise ScriptError(f"not a {n}-point: {p!r}")
    return tuple(_num(x) for x in p)


def _loop(sk: dict) -> tuple:
    if not isinstance(sk, dict):
        raise ScriptError("sketch is not an object")
    if sk.get("circle") is not None:
        c = _pt(sk["circle"], 3)
        if c[2] <= 0:
            raise ScriptError("circle radius must be above zero")
        return ("circle", c[:2], c[2])
    segs = []
    for s in sk.get("segments") or []:
        if s.get("kind") == "line":
            segs.append(("line", _pt(s["start"]), _pt(s["end"])))
        elif s.get("kind") == "arc":
            segs.append(("arc", _pt(s["start"]), _pt(s["mid"]), _pt(s["end"])))
        else:
            raise ScriptError(f"unknown segment {s.get('kind')!r}")
    if len(segs) < 2:
        raise ScriptError("an outline needs at least two pieces")
    return ("segments", tuple(segs))


HELPERS = '''
def loop_face(plane, loop):
    with BuildSketch(plane) as sk:
        if loop[0] == "circle":
            with Locations(loop[1]):
                Circle(loop[2])
        else:
            with BuildLine():
                for kind, *pts in loop[1]:
                    if kind == "line":
                        Line(*pts)
                    else:
                        ThreePointArc(*pts)
            make_face()
    return sk.sketch


def layer_body(plane_name, start, end, outer, inner):
    plane = SKETCH_PLANES[plane_name].offset(start)
    face = loop_face(plane, outer)
    for loop in inner:
        face = face - loop_face(plane, loop)
    return extrude(face, amount=end - start)


def axis_frame(axis_name, center):
    order = AXIS_ORDER[axis_name]
    origin = [0.0, 0.0, 0.0]
    origin[order[0]], origin[order[1]] = center
    radial = [0.0, 0.0, 0.0]
    radial[order[0]] = 1.0
    along = [0.0, 0.0, 0.0]
    along[order[2]] = 1.0
    return Vector(*origin), Vector(*radial), Vector(*along)


def turned_body(axis_name, center, steps, inner):
    origin, radial, along = axis_frame(axis_name, center)
    plane = Plane(origin=origin, x_dir=radial, z_dir=radial.cross(along))
    pts = [(0.0, steps[0][0])]
    for start, end, radius in steps:
        pts += [(radius, start), (radius, end)]
    pts.append((0.0, steps[-1][1]))
    with BuildSketch(plane) as sk:
        with BuildLine():
            Polyline(*pts, close=True)
        make_face()
    body = revolve(sk.sketch, axis=Axis(origin, along))
    for loop in inner:
        sketch_plane = SKETCH_PLANES[PLANE_OF_AXIS[axis_name]].offset(steps[0][0])
        body = body - extrude(loop_face(sketch_plane, loop), amount=steps[-1][1] - steps[0][0])
    return body


def hole_cut(part, point, axis, diameter, length):
    span = length if length is not None else THRU_FACTOR * part.bounding_box().diagonal
    return part - Plane(origin=point, z_dir=axis) * Cylinder(diameter / 2, span)


def main():
    part = build()
    solids = part.solids()
    valid = bool(solids) and all(s.is_valid for s in solids)
    ok = len(solids) == 1 and valid
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_suffix(".step")
    if valid:
        export_step(part, str(out))
    print(json.dumps({"ok": ok, "solids": len(solids), "valid": valid,
                      "volume_mm3": sum(s.volume for s in solids), "step": str(out) if ok else None,
                      "attempt": str(out) if valid and not ok else None,
                      "open_items": list(OPEN_ITEMS)}))
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if ok else 2)


if __name__ == "__main__":
    main()
'''


def render_script(plan: dict) -> str:
    """The whole script as text. Raises ScriptError on unsafe or broken input."""
    if not isinstance(plan, dict) or not isinstance(plan.get("features"), list):
        raise ScriptError("feature list has no features")
    params = plan.get("params")
    if not isinstance(params, dict):
        raise ScriptError("feature list has no params")
    consts = [f"{_name(k).upper()} = {_num(v)!r}" for k, v in params.items()]

    def p(ref):
        if ref not in params:
            raise ScriptError(f"unknown size {ref!r}")
        return _name(ref).upper()

    body, cuts = [], []
    for f in plan["features"]:
        op = f.get("op")
        name = _name(f.get("name")).upper()
        if op == "extrude":
            consts.append(f"{name}_OUTER = {_loop(f['sketch'])!r}")
            consts.append(f"{name}_INNER = {tuple(_loop(s) for s in f.get('inner', []))!r}")
            plane = f.get("plane")
            if plane not in ("XY", "YZ", "ZX"):
                raise ScriptError(f"unknown plane {plane!r}")
            body.append(f"layer_body({plane!r}, {p(f['from_param'])}, {p(f['to_param'])}, "
                        f"{name}_OUTER, {name}_INNER)")
        elif op == "revolve":
            axis = f.get("axis")
            if axis not in PERMUTE:
                raise ScriptError(f"unknown axis {axis!r}")
            consts.append(f"{name}_CENTER = {_pt(f['center'])!r}")
            consts.append(f"{name}_INNER = {tuple(_loop(s) for s in f.get('inner', []))!r}")
            steps = ", ".join(f"({p(s['from_param'])}, {p(s['to_param'])}, {p(s['radius_param'])})"
                              for s in f["steps"])
            body.append(f"turned_body({axis!r}, {name}_CENTER, ({steps},), {name}_INNER)")
        elif op == "hole":
            consts.append(f"{name}_POINT = {_pt(f['point_mm'], 3)!r}")
            consts.append(f"{name}_AXIS = {_pt(f['axis'], 3)!r}")
            length = f.get("length_mm")
            consts.append(f"{name}_LENGTH = {None if length is None else _num(length)!r}")
            cuts.append(f"hole_cut(part, {name}_POINT, {name}_AXIS, {p(f['diameter_param'])}, {name}_LENGTH)")
        elif op == "freeform_patch":
            continue
        else:
            raise ScriptError(f"unknown feature {op!r}")
    if not body:
        raise ScriptError("no body feature to start from")

    items = [f"{fl.get('code')}: areas {fl.get('areas')} - {fl.get('note')}" for fl in plan.get("flags", [])]
    items += [f"{f.get('name')}: areas {f.get('source_areas')} - {f.get('status')}"
              + (f"; surface {f.get('step_face')} faces {f.get('faces')}, join by hand" if f.get("step_face") else "")
              for f in plan["features"] if f.get("op") == "freeform_patch"]

    lines = [
        '"""Starter model written by Fairsolid stage 55 from a scan (build123d).',
        "",
        "Every size is a named number below: change one, run again, get a new STEP.",
        "Bodies first, then cuts; fillets are added last, by hand (CAD rule 11).",
        "Run with the CAD toolkit python: $CAD_PY 55_starter.py [out.step]",
        '"""',
        "import json",
        "import os",
        "import sys",
        "from pathlib import Path",
        "",
        "from build123d import *",
        "",
        f"MAIN_AXIS = {plan.get('main_axis')!r}",
        f"THRU_FACTOR = {THRU_FACTOR!r}",
        "SKETCH_PLANES = {'XY': Plane.XY, 'YZ': Plane.YZ, 'ZX': Plane.ZX}",
        f"AXIS_ORDER = {dict((k, tuple(v)) for k, v in PERMUTE.items())!r}",
        "PLANE_OF_AXIS = {'X': 'YZ', 'Y': 'ZX', 'Z': 'XY'}",
        *consts,
        f"OPEN_ITEMS = {tuple(str(i) for i in items)!r}",
        "",
        "",
        "def build():",
        f"    part = {body[0]}",
        *[f"    part = part + {b}" for b in body[1:]],
        *[f"    part = {c}" for c in cuts],
        "    return part",
        "",
        HELPERS,
    ]
    return "\n".join(lines).rstrip() + "\n"


def write_script(plan: dict, out_py: Path) -> dict:
    text = render_script(plan)
    out_py = Path(out_py)
    out_py.parent.mkdir(parents=True, exist_ok=True)
    out_py.write_text(text, encoding="utf-8")
    return {"path": str(out_py), "lines": text.count("\n")}


def run_script(cad_py: Path, script: Path, out_step: Path, *, timeout: int = RUN_TIMEOUT_S) -> dict:
    """Run a starter script with the CAD python; never raises for a failed build."""
    try:
        proc = subprocess.run([str(cad_py), str(script), str(out_step)], capture_output=True,
                              text=True, timeout=timeout, cwd=str(Path(script).parent))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "returncode": None, "error": str(exc)[:2000]}
    res = {"ok": False, "returncode": proc.returncode,
           "stderr_tail": proc.stderr[-2000:], "stdout_tail": proc.stdout[-2000:]}
    for line in reversed(proc.stdout.strip().splitlines()):
        try:
            got = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(got, dict):
            res.update(got)
            res["ok"] = bool(got.get("ok")) and proc.returncode == 0
        break
    return res
