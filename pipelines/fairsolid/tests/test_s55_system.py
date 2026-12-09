"""System: a scan-like L-block (side hole on a second axis) through fit and stage 55.

Plan "Auto-sketch and starter script". The part is made in CadQuery, given scan-like noise,
averaged by the real stage 10, fitted by the real stage 30, then sketched, written, built in
the CAD python and graded against the cleaned scan. Without CAD_PY the build checks skip.
"""
import json
import os
from pathlib import Path

import numpy as np
import pytest
import trimesh

from fairsolid.geom import Frame
from fairsolid.pipeline import Run, fit, sketch
from fairsolid.subproc import run_module

CAD_PY = os.environ.get("CAD_PY")
needs_cad = pytest.mark.skipif(not CAD_PY or not Path(CAD_PY).exists(),
                               reason="CAD_PY (the CAD toolkit's python with build123d) is not set")


@pytest.fixture(scope="module")
def l_run(tmp_path_factory):
    import cadquery as cq

    d = tmp_path_factory.mktemp("s55_lblock")
    base = cq.Workplane("XY").box(60, 40, 10, centered=(False, True, False))
    part = base.union(cq.Workplane("XY").box(10, 40, 40, centered=(False, True, False)))
    part = part.cut(cq.Workplane("YZ").workplane(offset=-1).center(0, 25).circle(4).extrude(12))
    for y in (-10, 10):
        part = part.cut(cq.Workplane("XY").workplane(offset=-1).center(40, y).circle(3).extrude(12))
    cq.exporters.export(part, str(d / "nominal.stl"), tolerance=0.01, angularTolerance=0.1)
    mesh = trimesh.load(d / "nominal.stl", force="mesh", process=True).subdivide_to_size(max_edge=1.0)
    mesh.vertices = mesh.vertices + np.random.default_rng(7).normal(0, 0.03, mesh.vertices.shape)
    mesh.export(d / "scan.ply")
    run_module("fairsolid.stages.s10_sanitize", [
        str(d / "scan.ply"), str(d / "10_clean.ply"), "--poisson-depth", "8", "--target-faces", "60000"])
    Frame(notes=["identity test frame"]).save(d / "20_frame.json")
    fit(d)
    return d, sketch(d)


def test_feature_list_and_script_are_written(l_run):
    d, st = l_run
    sk = st["sketch"]
    plan = json.loads(Path(sk["features"]).read_text())
    assert Path(sk["script"]).exists()
    assert plan["main_axis"] == sk["main_axis"]
    report = json.loads((d / "30_fit.json").read_text())
    fitted = [a for a in report["areas"] if a["kind"] == "hole"]
    hole_features = [f for f in plan["features"] if f["op"] == "hole"]
    assert len(hole_features) == 3
    assert sorted(f["source_area"] for f in hole_features if f["source_area"] is not None) == \
        sorted(a["id"] for a in fitted)
    assert Run(d).state()["sketch"]["features"] == sk["features"]


def test_side_hole_axis_is_kept(l_run):
    d, st = l_run
    plan = json.loads(Path(st["sketch"]["features"]).read_text())
    axes = {tuple(f["axis"]) for f in plan["features"] if f["op"] == "hole"}
    assert len(axes) >= 2


@needs_cad
def test_starter_builds_one_solid_that_matches_the_scan(l_run):
    d, st = l_run
    build = st["sketch"]["build"]
    assert build["ok"], build
    assert build["solids"] == 1 and build["valid"]
    assert st["sketch_deviation"]["verdict"] in ("PASS", "MARGINAL")
    assert st["primary"] == str(d / "55_starter.step") and st["primary_route"] == "s55"
    assert not (d / "FAILED.md").exists() and "failed" not in st
    assert not list(d.glob("*NOT_A_PART*"))


def _copy_fit(d, to):
    import shutil
    for name in ("10_clean.ply", "20_frame.json", "30_fit.json"):
        shutil.copy(d / name, to / name)


def test_without_cad_python_the_failure_points_at_the_draft(tmp_path, l_run, monkeypatch):
    d, _ = l_run
    _copy_fit(d, tmp_path)
    monkeypatch.delenv("CAD_PY", raising=False)
    st = sketch(tmp_path, cad_py=tmp_path / "no-such-python")
    assert "primary" not in st and st["failed"]
    assert "CAD python" in st["sketch"]["build"]["error"]
    note = (tmp_path / "FAILED.md").read_text()
    assert "55_starter.py" in note and "did not build" in note
    assert not list(tmp_path.glob("55_*.step"))


def test_a_failed_build_keeps_its_working_files(tmp_path, l_run, monkeypatch):
    """User rule M1 a: a failed try keeps the script, feature list and the rejected build
    (renamed NOT_A_PART, never primary) so it can be retried."""
    import fairsolid.pipeline as pipeline
    d, _ = l_run
    _copy_fit(d, tmp_path)
    real = pipeline.run_module

    def fake(module, args, **kw):
        if module.endswith("s55_sketch"):
            res = real(module, [a for a in args if a != "--cad-py"][:4])
            step = tmp_path / "55_starter.step"
            step.write_text("ISO-10303-21;", encoding="utf-8")
            return {**res, "build": {"ok": True, "solids": 1, "valid": True}, "step": str(step)}
        if module.endswith("s70_deviate"):
            return {"verdict": "FAIL", "fraction_within_tol": 0.62, "tolerance_mm": 0.1,
                    "median_mm": 0.2}
        return real(module, args, **kw)
    monkeypatch.setattr(pipeline, "run_module", fake)
    st = sketch(tmp_path, cad_py=tmp_path / "fake-python")
    rejected = tmp_path / "55_rejected_attempt_NOT_A_PART.step"
    assert st["rejected_sketch"] == str(rejected) and rejected.exists()
    assert not (tmp_path / "55_starter.step").exists()
    assert Path(st["sketch"]["script"]).exists() and Path(st["sketch"]["features"]).exists()
    assert "primary" not in st
    note = (tmp_path / "FAILED.md").read_text()
    assert rejected.name in note and "NOT a part" in note and "62.0%" in note


def test_a_passing_starter_clears_an_earlier_failure(tmp_path, l_run, monkeypatch):
    """One failure path: once any route passes, FAILED.md goes and the best passing one is primary."""
    import fairsolid.pipeline as pipeline
    d, _ = l_run
    _copy_fit(d, tmp_path)
    (tmp_path / "FAILED.md").write_text("old", encoding="utf-8")
    Run(tmp_path).save(failed=True, failure_note=str(tmp_path / "FAILED.md"))
    real = pipeline.run_module

    def fake(module, args, **kw):
        if module.endswith("s55_sketch"):
            res = real(module, [a for a in args if a != "--cad-py"][:4])
            step = tmp_path / "55_starter.step"
            step.write_text("ISO-10303-21;", encoding="utf-8")
            return {**res, "step": str(step)}
        if module.endswith("s70_deviate"):
            return {"verdict": "PASS", "fraction_within_tol": 0.97, "tolerance_mm": 0.1,
                    "median_mm": 0.02}
        return real(module, args, **kw)
    monkeypatch.setattr(pipeline, "run_module", fake)
    st = sketch(tmp_path, cad_py=tmp_path / "fake-python")
    assert st["primary_route"] == "s55" and "failed" not in st
    assert not (tmp_path / "FAILED.md").exists()


def test_a_stage_error_is_a_handled_failure(tmp_path, l_run, monkeypatch):
    """A survey refusal (say a large open area) is written into FAILED.md; the fit is kept."""
    import fairsolid.pipeline as pipeline
    from fairsolid.subproc import StageError
    d, _ = l_run
    _copy_fit(d, tmp_path)

    def fake(module, args, **kw):
        raise StageError(f"{module} exited 1\n--- stderr ---\nTraceback...\n"
                         "fairsolid.axis_survey.SurveyError: the scan surface has an open area 90.0 mm around")
    monkeypatch.setattr(pipeline, "run_module", fake)
    st = sketch(tmp_path, cad_py=tmp_path / "fake-python")
    assert "open area" in st["sketch_error"] and "primary" not in st
    note = (tmp_path / "FAILED.md").read_text()
    assert "open area" in note and "30_fit.json" in note
    assert (tmp_path / "30_fit.json").exists()


def test_a_crashed_script_says_why_in_the_failure_note():
    from fairsolid.pipeline import build_failure_reason
    build = {"ok": False, "returncode": 1,
             "stderr_tail": "Traceback...\n  File x\nOCP.OCP.Standard.Standard_TypeMismatch: TopoDS::Face\n"}
    assert build_failure_reason(build) == "OCP.OCP.Standard.Standard_TypeMismatch: TopoDS::Face"
    assert "2 solid" in build_failure_reason({"ok": False, "solids": 2, "valid": True})
    assert build_failure_reason({"ok": False, "error": "no CAD python"}) == "no CAD python"


def test_a_build_in_two_pieces_is_kept_as_a_rejected_attempt(tmp_path, l_run, monkeypatch):
    import fairsolid.pipeline as pipeline
    d, _ = l_run
    _copy_fit(d, tmp_path)
    real = pipeline.run_module

    def fake(module, args, **kw):
        if module.endswith("s55_sketch"):
            res = real(module, [a for a in args if a != "--cad-py"][:4])
            (tmp_path / "55_starter.step").write_text("ISO-10303-21;", encoding="utf-8")
            return {**res, "step": None,
                    "build": {"ok": False, "solids": 2, "valid": True,
                              "attempt": str(tmp_path / "55_starter.step")}}
        if module.endswith("s70_deviate"):
            raise AssertionError("a build that is not one solid is never graded")
        return real(module, args, **kw)
    monkeypatch.setattr(pipeline, "run_module", fake)
    st = sketch(tmp_path, cad_py=tmp_path / "fake-python")
    rejected = tmp_path / "55_rejected_attempt_NOT_A_PART.step"
    assert rejected.exists() and st["rejected_sketch"] == str(rejected) and "primary" not in st
    note = (tmp_path / "FAILED.md").read_text()
    assert "2 solid(s)" in note and rejected.name in note
