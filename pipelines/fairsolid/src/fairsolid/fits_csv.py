"""Hard-point table: turn a stage 30 report (30_fit.json) into fits/fits.csv.

The scan-to-parametric skill asks for `fits/fits.csv`: one row per fitted surface, with
measured vs nominal size, the nominal's source, and the fit error. Stage 30 already measures
all of it; this module only lays it out, after checking the report is sane.

Two rules from the skill and the CAD rules shape the table:

* A size snapped to a drill or radius table is a guess, not a cited source. Its source is
  written as TBD and the row is flagged, until someone cites a primary source.
* Nothing is invented. A boss or a flat with no nominal gets an empty nominal, not the
  nearest table size.

The report is treated as untrusted input: a broken or hostile report is refused with
ReportError and no table is written. Text cells are defused so a spreadsheet never runs them
as formulas.

Run standalone:
    python -m fairsolid.fits_csv RUN/30_fit.json OUT.csv
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
from pathlib import Path

FIELDS = (
    "name", "area_id", "type", "kind", "size_name", "measured_mm", "nominal_mm",
    "nominal_source", "direction", "location_mm", "rms_mm", "p95_mm", "max_mm",
    "n_points", "within_tol", "flags", "snaps",
)

MAX_AREAS = 5000
MAX_TEXT = 500
AXIS_EXACT = 1e-9

AREA_TYPES = {"flat", "round", "freeform", "blend"}
FORMULA_LEADS = ("=", "+", "-", "@", "\t", "\r")
TBD_TABLE = "TBD: {table} table guess, cite a primary source"
TBD_NONE = "TBD: no nominal yet"


class ReportError(ValueError):
    """The fit report is missing, broken or out of bounds; no table is written."""


def _number(value, where: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReportError(f"{where} is not a number: {value!r}")
    v = float(value)
    if not math.isfinite(v):
        raise ReportError(f"{where} is not finite: {value!r}")
    if positive and v <= 0:
        raise ReportError(f"{where} must be above zero: {value!r}")
    return v


def _count(value, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ReportError(f"{where} is not a count: {value!r}")
    return value


def _vector(value, where: str) -> list[float]:
    if not isinstance(value, list) or len(value) != 3:
        raise ReportError(f"{where} is not a 3-vector")
    return [_number(v, where) for v in value]


def _text(value) -> str:
    s = " ".join(str(value).split())[:MAX_TEXT]
    return "'" + s if s.startswith(FORMULA_LEADS) else s


def _mm(v: float | None) -> str:
    return "" if v is None else f"{v:.4f}"


def _direction(vec: list[float] | None) -> str:
    if vec is None:
        return ""
    for i, axis in enumerate("XYZ"):
        others = [abs(vec[j]) for j in range(3) if j != i]
        if abs(abs(vec[i]) - 1.0) <= AXIS_EXACT and max(others) <= AXIS_EXACT:
            return axis + ("+" if vec[i] > 0 else "-")
    return "(" + " ".join(f"{v:.6f}" for v in vec) + ")"


def _check_report(report) -> list[dict]:
    if not isinstance(report, dict):
        raise ReportError("report is not a JSON object")
    if report.get("stage") != "fit":
        raise ReportError(f"not a stage 30 fit report (stage {report.get('stage')!r})")
    tol = report.get("tolerance")
    if not isinstance(tol, dict):
        raise ReportError("report has no tolerance")
    _number(tol.get("value_mm"), "tolerance", positive=True)
    areas = report.get("areas")
    if not isinstance(areas, list):
        raise ReportError("report areas are not a list")
    if len(areas) > MAX_AREAS:
        raise ReportError(f"report has {len(areas)} areas, more than the {MAX_AREAS} allowed")
    seen = set()
    for a in areas:
        if not isinstance(a, dict):
            raise ReportError("an area is not a JSON object")
        aid = _count(a.get("id"), "area id")
        if aid in seen:
            raise ReportError(f"area id {aid} appears twice")
        seen.add(aid)
        if a.get("type") not in AREA_TYPES:
            raise ReportError(f"area {aid} has unknown type {a.get('type')!r}")
        if not isinstance(a.get("kind"), str) or not a["kind"].isidentifier():
            raise ReportError(f"area {aid} has a bad kind")
        if not isinstance(a.get("within_tol"), bool):
            raise ReportError(f"area {aid} within_tol is not true/false")
        if not isinstance(a.get("final"), dict) or not isinstance(a.get("fit"), dict):
            raise ReportError(f"area {aid} has no fit")
        if not isinstance(a.get("snaps", []), list):
            raise ReportError(f"area {aid} snaps are not a list")
    return areas


def _size(a: dict, table: str) -> tuple[str, float | None, float | None, str]:
    aid, fit, final = a["id"], a["fit"], a["final"]
    std = a.get("standard_size") if isinstance(a.get("standard_size"), dict) else {}
    if a["type"] == "flat":
        return "offset", _number(final.get("offset_mm"), f"area {aid} offset"), None, table
    if a["type"] == "freeform":
        return "", None, None, table
    if a["type"] == "blend":
        size = a.get("blend") if isinstance(a.get("blend"), dict) else final
        if "radius_mm" in size:
            return "radius", _number(size["radius_mm"], f"area {aid} radius", positive=True), None, table
        return "step", _number(size.get("step_mm"), f"area {aid} step", positive=True), None, table
    if a["kind"] == "fillet":
        fil = a.get("fillet") if isinstance(a.get("fillet"), dict) else {}
        measured = _number(fil.get("radius_mm", final.get("diameter_mm", 0) / 2),
                           f"area {aid} radius", positive=True)
        nominal = std.get("radius_mm")
        nominal = None if nominal is None else _number(nominal, f"area {aid} nominal", positive=True)
        return "radius", measured, nominal, std.get("table", table)
    if "diameter_mm" in fit:
        _number(fit["diameter_mm"], f"area {aid} fitted diameter", positive=True)
    nominal = std.get("diameter_mm")
    if nominal is None:
        measured = _number(final.get("diameter_mm"), f"area {aid} diameter", positive=True)
        return "diameter", measured, None, std.get("table", table)
    measured = _number(fit.get("diameter_mm"), f"area {aid} diameter", positive=True)
    _number(final.get("diameter_mm"), f"area {aid} diameter", positive=True)
    return "diameter", measured, _number(nominal, f"area {aid} nominal", positive=True), std.get("table", table)


def _row(a: dict, name: str, table: str) -> dict:
    aid, final = a["id"], a["final"]
    size_name, measured, nominal, used_table = _size(a, table)
    vec = final.get("normal") or final.get("axis")
    vec = None if vec is None else _vector(vec, f"area {aid} direction")
    point = final.get("point_mm")
    point = None if point is None else _vector(point, f"area {aid} point")
    rms = _number(final.get("rms_mm"), f"area {aid} rms")
    p95 = _number(final.get("p95_mm"), f"area {aid} p95")
    mx = _number(final.get("max_mm"), f"area {aid} max")
    n = _count(final.get("n_points"), f"area {aid} n_points")
    flags = []
    if not a["within_tol"]:
        flags.append("outside_tolerance")
    if nominal is not None:
        flags.append("nominal_not_cited")
    if a["type"] == "freeform":
        flags.append("freeform")
    if a.get("partial"):
        flags.append("partial_round")
    return {
        "name": name,
        "area_id": str(aid),
        "type": a["type"],
        "kind": a["kind"],
        "size_name": size_name,
        "measured_mm": _mm(measured),
        "nominal_mm": _mm(nominal),
        "nominal_source": _text(TBD_TABLE.format(table=used_table) if nominal is not None else TBD_NONE),
        "direction": _direction(vec),
        "location_mm": "" if point is None else "(" + " ".join(f"{v:.4f}" for v in point) + ")",
        "rms_mm": f"{rms:.5f}",
        "p95_mm": f"{p95:.5f}",
        "max_mm": f"{mx:.5f}",
        "n_points": str(n),
        "within_tol": "yes" if a["within_tol"] else "no",
        "flags": ";".join(flags),
        "snaps": _text(" | ".join(str(s) for s in a.get("snaps", []))),
    }


def rows_from_report(report) -> list[dict]:
    """One row per area, in report order. Raises ReportError on a bad report."""
    areas = _check_report(report)
    units = report.get("units") if isinstance(report.get("units"), dict) else {}
    table = units.get("table") if units.get("table") in ("metric", "inch") else "size"
    counts: dict[str, int] = {}
    rows = []
    for a in areas:
        counts[a["kind"]] = counts.get(a["kind"], 0) + 1
        rows.append(_row(a, f"{a['kind'].lower()}_{counts[a['kind']]}", table))
    return rows


def render_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def read_report(report_path: Path) -> dict:
    try:
        return json.loads(Path(report_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReportError(f"cannot read {report_path}: {exc}") from None


def write_fits_csv(report_path: Path, out_path: Path) -> dict:
    """Write the table for one report. Nothing is written if the report is refused."""
    rows = rows_from_report(read_report(report_path))
    text = render_csv(rows)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8", newline="")
    return {"path": str(out_path), "rows": len(rows),
            "flagged": sum("outside_tolerance" in r["flags"] for r in rows)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", type=Path)
    ap.add_argument("out", type=Path)
    a = ap.parse_args()
    print(json.dumps(write_fits_csv(a.report, a.out)))


if __name__ == "__main__":
    main()
