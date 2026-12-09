"""Hard-point table: 30_fit.json -> fits/fits.csv (plan: "Auto-sketch and starter script", step 1).

The sample report is the stepped part's real stage 30 report (70 x 70 x 8 plate on a d30 boss,
d12 bore), trimmed, plus one fillet and one chamfer blend added by hand. Checks are relations
between the table and its report, not fixed numbers.
"""
import copy
import csv
import json
import math
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from fairsolid import fits_csv
from fairsolid.cli import app
from fairsolid.fits_csv import FIELDS, ReportError, rows_from_report, write_fits_csv

SAMPLE = Path(__file__).parent / "data" / "fit_report_sample.json"


@pytest.fixture()
def report() -> dict:
    return json.loads(SAMPLE.read_text())


def _by_area(rows):
    return {int(r["area_id"]): r for r in rows}


def _tol(report):
    return report["tolerance"]["value_mm"]


# -- one row per fitted area ---------------------------------------------------

def test_one_row_per_area_in_report_order(report):
    rows = rows_from_report(report)
    assert [int(r["area_id"]) for r in rows] == [a["id"] for a in report["areas"]]


def test_every_row_has_every_field(report):
    for r in rows_from_report(report):
        assert set(r) == set(FIELDS)


def test_names_are_unique_and_plain(report):
    names = [r["name"] for r in rows_from_report(report)]
    assert len(set(names)) == len(names)
    assert all(re.fullmatch(r"[a-z]+(_[a-z]+)*_\d+", n) for n in names)


# -- measured vs nominal -------------------------------------------------------

def test_snapped_hole_keeps_measured_and_nominal_apart(report):
    rows = _by_area(rows_from_report(report))
    holes = [a for a in report["areas"] if a["kind"] == "hole"]
    assert holes
    for a in holes:
        r = rows[a["id"]]
        assert r["size_name"] == "diameter"
        assert float(r["measured_mm"]) == pytest.approx(a["fit"]["diameter_mm"])
        assert float(r["nominal_mm"]) == pytest.approx(a["standard_size"]["diameter_mm"])
        assert abs(float(r["nominal_mm"]) - float(r["measured_mm"])) <= _tol(report)


def test_table_snaps_are_never_a_cited_source(report):
    for r in rows_from_report(report):
        assert r["nominal_source"]
        assert r["nominal_source"].startswith("TBD")
        if r["nominal_mm"]:
            assert "nominal_not_cited" in r["flags"].split(";")


def test_unsnapped_boss_has_no_nominal(report):
    rows = _by_area(rows_from_report(report))
    for a in report["areas"]:
        if a["kind"] == "boss":
            assert rows[a["id"]]["nominal_mm"] == ""
            assert float(rows[a["id"]]["measured_mm"]) == pytest.approx(a["final"]["diameter_mm"])


def test_fillet_reports_radius(report):
    rows = _by_area(rows_from_report(report))
    fil = [a for a in report["areas"] if a["kind"] == "fillet"]
    assert fil
    for a in fil:
        r = rows[a["id"]]
        assert r["size_name"] == "radius"
        assert float(r["measured_mm"]) == pytest.approx(a["fillet"]["radius_mm"])
        assert abs(float(r["nominal_mm"]) - float(r["measured_mm"])) <= _tol(report)


def test_flat_reports_offset_and_direction(report):
    rows = _by_area(rows_from_report(report))
    for a in report["areas"]:
        if a["type"] == "flat":
            r = rows[a["id"]]
            assert r["size_name"] == "offset"
            assert float(r["measured_mm"]) == pytest.approx(a["final"]["offset_mm"])
            assert re.fullmatch(r"[XYZ][+-]|\(.*\)", r["direction"])


def test_axis_aligned_directions_get_axis_labels(report):
    rows = _by_area(rows_from_report(report))
    for a in report["areas"]:
        vec = a["final"].get("normal") or a["final"].get("axis")
        if vec and max(abs(v) for v in vec) == 1.0:
            axis = "XYZ"[[abs(v) for v in vec].index(1.0)]
            sign = "+" if vec["XYZ".index(axis)] > 0 else "-"
            assert rows[a["id"]]["direction"] == axis + sign


def test_freeform_rows_are_flagged_not_sized(report):
    rows = _by_area(rows_from_report(report))
    free = [a for a in report["areas"] if a["type"] == "freeform"]
    assert free
    for a in free:
        r = rows[a["id"]]
        assert r["size_name"] == "" and r["measured_mm"] == ""
        assert "freeform" in r["flags"].split(";")


# -- error and flags -----------------------------------------------------------

def test_error_columns_match_the_final_fit(report):
    rows = _by_area(rows_from_report(report))
    for a in report["areas"]:
        r = rows[a["id"]]
        assert float(r["p95_mm"]) == pytest.approx(a["final"]["p95_mm"])
        assert float(r["max_mm"]) >= float(r["p95_mm"])
        assert int(r["n_points"]) == a["final"]["n_points"]


def test_outside_tolerance_is_flagged_and_only_then(report):
    rows = _by_area(rows_from_report(report))
    assert any(not a["within_tol"] for a in report["areas"])
    for a in report["areas"]:
        flagged = "outside_tolerance" in rows[a["id"]]["flags"].split(";")
        assert flagged == (not a["within_tol"])
        assert rows[a["id"]]["within_tol"] == ("yes" if a["within_tol"] else "no")


# -- the file ------------------------------------------------------------------

def test_written_file_reads_back(tmp_path, report):
    out = tmp_path / "fits" / "fits.csv"
    res = write_fits_csv(SAMPLE, out)
    with out.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        back = list(reader)
    assert reader.fieldnames == list(FIELDS)
    assert len(back) == res["rows"] == len(report["areas"])
    assert res["flagged"] == sum(1 for r in back if "outside_tolerance" in r["flags"])


def test_same_report_same_bytes(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    write_fits_csv(SAMPLE, a)
    write_fits_csv(SAMPLE, b)
    assert a.read_bytes() == b.read_bytes()


def test_cli_writes_run_and_copy(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "30_fit.json").write_text(SAMPLE.read_text())
    job = tmp_path / "job" / "fits" / "fits.csv"
    res = CliRunner().invoke(app, ["fits-csv", "--run", str(run), "--out", str(job)])
    assert res.exit_code == 0, res.output
    assert job.exists()
    assert job.read_bytes() == (run / "fits" / "fits.csv").read_bytes()


def test_cli_refuses_a_run_without_a_report(tmp_path):
    res = CliRunner().invoke(app, ["fits-csv", "--run", str(tmp_path)])
    assert res.exit_code != 0


# -- hostile or broken reports: refuse, never write a bad table ----------------

@pytest.mark.parametrize("breaker", [
    lambda r: r.update(stage="refscan"),
    lambda r: r.update(areas="not a list"),
    lambda r: r.pop("areas"),
    lambda r: r.pop("tolerance"),
    lambda r: r["areas"][0].update(type="sphere"),
    lambda r: r["areas"][0].update(id="0; rm -rf"),
    lambda r: r["areas"][1].update(id=r["areas"][0]["id"]),
    lambda r: r["areas"][0]["final"].update(offset_mm=math.nan),
    lambda r: r["areas"][2]["fit"].update(diameter_mm=math.inf),
    lambda r: r["areas"][2]["final"].update(diameter_mm="12"),
    lambda r: r["areas"][3]["standard_size"].update(diameter_mm=-12.0),
    lambda r: r["areas"][0]["final"].update(n_points=-5),
    lambda r: r["areas"][0].update(within_tol="yes"),
])
def test_broken_report_is_refused(report, breaker):
    bad = copy.deepcopy(report)
    breaker(bad)
    with pytest.raises(ReportError):
        rows_from_report(bad)


def test_non_dict_report_is_refused():
    for bad in (None, [], "x", 3):
        with pytest.raises(ReportError):
            rows_from_report(bad)


def test_too_many_areas_is_refused(report, monkeypatch):
    monkeypatch.setattr(fits_csv, "MAX_AREAS", len(report["areas"]) - 1)
    with pytest.raises(ReportError, match="areas"):
        rows_from_report(report)


def test_unreadable_report_file_is_refused(tmp_path):
    bad = tmp_path / "30_fit.json"
    bad.write_text("{not json")
    with pytest.raises(ReportError):
        write_fits_csv(bad, tmp_path / "out.csv")
    assert not (tmp_path / "out.csv").exists()


def test_spreadsheet_formula_text_is_defused(report):
    bad = copy.deepcopy(report)
    bad["areas"][0]["snaps"] = ['=HYPERLINK("http://x","y")', "+1\r\n@SUM(A1)", "\t-2"]
    for r in rows_from_report(bad):
        for v in r.values():
            assert "\n" not in v and "\r" not in v
            assert not v.startswith(("=", "+", "@", "\t")), v
        for v in (r["snaps"], r["name"], r["nominal_source"], r["flags"]):
            assert not v.startswith("-")
