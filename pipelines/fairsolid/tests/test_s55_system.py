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
    d, res = l_run
    plan = json.loads(Path(res["features"]).read_text())
    assert Path(res["script"]).exists()
    assert plan["main_axis"] == res["main_axis"]
    report = json.loads((d / "30_fit.json").read_text())
    fitted = [a for a in report["areas"] if a["kind"] == "hole"]
    hole_features = [f for f in plan["features"] if f["op"] == "hole"]
    assert len(hole_features) == 3
    assert sorted(f["source_area"] for f in hole_features if f["source_area"] is not None) == \
        sorted(a["id"] for a in fitted)
    assert Run(d).state()["sketch"]["features"] == res["features"]


def test_side_hole_axis_is_kept(l_run):
    d, res = l_run
    plan = json.loads(Path(res["features"]).read_text())
    axes = {tuple(f["axis"]) for f in plan["features"] if f["op"] == "hole"}
    assert len(axes) >= 2


@needs_cad
def test_starter_builds_one_solid_that_matches_the_scan(l_run):
    d, res = l_run
    assert res["build"]["ok"], res["build"]
    assert res["build"]["solids"] == 1 and res["build"]["valid"]
    assert res["deviation"]["verdict"] in ("PASS", "MARGINAL")
    assert Run(d).state()["primary"] == res["step"]
    assert not (d / "55_failure.md").exists()
    assert not list(d.glob("*faceted*"))


def test_without_cad_python_a_failure_note_is_left(tmp_path, l_run, monkeypatch):
    import shutil
    d, _ = l_run
    for name in ("10_clean.ply", "20_frame.json", "30_fit.json"):
        shutil.copy(d / name, tmp_path / name)
    monkeypatch.delenv("CAD_PY", raising=False)
    res = sketch(tmp_path, cad_py=tmp_path / "no-such-python")
    assert res.get("step") is None and "primary" not in Run(tmp_path).state()
    note = (tmp_path / "55_failure.md").read_text()
    assert "CAD python" in note and "55_starter.py" in note
