"""Solids only: a failed build delivers no part, and a mesh only when asked.

Owner decisions 2026-12-08: C2 c (no faceted fallback), mesh only on request,
K2 a (try every build direction, keep the best), C3 a (heatmap scale fixed to
the tolerance). These drive finish() with a stubbed stage runner, so they
check the delivery rules in seconds without a scan.
"""
from pathlib import Path

import numpy as np
import pytest
import trimesh

from fairsolid import pipeline
from fairsolid.geom import Frame
from fairsolid.pipeline import Run, finish


def _dev(verdict, within, median=0.05):
    return {"verdict": verdict, "fraction_within_tol": within, "tolerance_mm": 0.15,
            "median_mm": median, "p95_mm": median * 3, "max_mm": median * 6}


def _stub(monkeypatch, verdicts, calls):
    """Stage runner: stage 50 writes a STEP stand-in, stage 70 grades it per axis."""
    def fake(module, args, **_kw):
        calls.append((module, list(args)))
        if module.endswith("s20_frame"):
            return {"n_options": 2}
        if module.endswith("s50_reconstruct"):
            axis = args[args.index("--axis") + 1]
            if verdicts[axis] == "ERROR":
                raise RuntimeError(f"no layers along {axis}")
            Path(args[2]).write_text(f"solid built along {axis}")
            return {"axis": axis, "n_layers": 2, "layers": [], "step": args[2]}
        if module.endswith("s70_deviate"):
            axis = Path(args[0]).stem.rsplit("-", 1)[-1]
            return _dev(*verdicts[axis])
        if module.endswith("s75_review"):
            return {"images": []}
        if module.endswith("s80_export") and "--faceted" in args:
            Path(args[2]).write_text("faceted")
            return {"step": args[2], "is_solid": True, "fragment_warning": False}
        if module.endswith("s80_export"):
            Path(args[2]).write_text("mesh")
            return {"label": "MESH ONLY - NOT A SOLID BODY", "stl": args[2],
                    "is_solid": False}
        raise AssertionError(f"unexpected stage {module}")
    monkeypatch.setattr(pipeline, "run_module", fake)


@pytest.fixture
def run_dir(tmp_path):
    (tmp_path / "10_clean.ply").write_text("stand-in")
    return tmp_path


def _modules(calls):
    return [m.rsplit(".", 1)[-1] for m, _ in calls]


def test_failed_build_has_no_primary_and_writes_a_note(monkeypatch, run_dir):
    calls = []
    fail = ("FAIL", 0.40, 0.8)
    _stub(monkeypatch, {"z": fail, "x": fail, "y": fail}, calls)
    st = finish(run_dir, faceted_fallback=False)
    assert "primary" not in st
    assert st["failed"] is True
    note = Path(st["failure_note"]).read_text()
    assert "no solid body" in note.lower() and "0.800" in note
    assert "s80_export" not in _modules(calls)
    assert "fallback" not in st
    assert not list(run_dir.glob("*.stl")) and not list(run_dir.glob("80_*"))
    kept = sorted(p.name for p in run_dir.glob("*.step"))
    assert kept == ["50_rejected_attempt_NOT_A_PART.step"], kept
    assert st["rejected_attempt"].endswith("NOT_A_PART.step")
    assert "never hand it over" in note


def test_failed_build_writes_a_labelled_faceted_fallback_never_primary(monkeypatch, run_dir):
    fail = ("FAIL", 0.40)
    _stub(monkeypatch, {"z": fail, "x": fail, "y": fail}, [])
    st = finish(run_dir)
    assert "primary" not in st
    fb = Path(st["fallback"]["step"])
    assert fb.name == "80_part_faceted_NOT_EDITABLE.step" and fb.exists()
    assert "not editable" in st["fallback"]["kind"]
    note = Path(st["failure_note"]).read_text()
    assert fb.name in note and "not editable" in note


def test_passing_build_writes_no_faceted_fallback(monkeypatch, run_dir):
    calls = []
    _stub(monkeypatch, {"z": ("PASS", 0.99), "x": ("PASS", 1.0), "y": ("PASS", 1.0)}, calls)
    st = finish(run_dir)
    assert "fallback" not in st and "s80_export" not in _modules(calls)
    assert not Run(run_dir).faceted_fallback.exists()


def test_mesh_only_when_asked_and_never_a_step(monkeypatch, run_dir):
    calls = []
    fail = ("FAIL", 0.40)
    _stub(monkeypatch, {"z": fail, "x": fail, "y": fail}, calls)
    st = finish(run_dir, mesh_fallback=True, faceted_fallback=False)
    assert "primary" not in st
    out = Path(st["mesh_only"]["stl"])
    assert out.suffix == ".stl" and "NOT_A_SOLID" in out.name
    assert st["mesh_only"]["is_solid"] is False
    assert "NOT A SOLID" in Path(st["failure_note"]).read_text()


def test_stale_primary_from_an_earlier_run_is_dropped(monkeypatch, run_dir):
    Run(run_dir).save(primary=str(run_dir / "80_part_faceted.step"), faceted={"x": 1})
    (run_dir / "80_part_faceted.step").write_text("old faceted solid")
    fail = ("FAIL", 0.1)
    _stub(monkeypatch, {"z": fail, "x": fail, "y": fail}, [])
    st = finish(run_dir, faceted_fallback=False)
    assert "primary" not in st and "faceted" not in st
    assert not (run_dir / "80_part_faceted.step").exists()


def test_passing_z_build_is_kept_without_trying_other_axes(monkeypatch, run_dir):
    calls = []
    _stub(monkeypatch, {"z": ("PASS", 0.99), "x": ("PASS", 1.0), "y": ("PASS", 1.0)}, calls)
    st = finish(run_dir)
    assert st["primary"] == str(Run(run_dir).step_param)
    assert Path(st["primary"]).read_text() == "solid built along z"
    assert [t["axis"] for t in st["reconstruct"]["axes_tried"]] == ["z"]
    assert "failed" not in st


def test_best_axis_wins_when_z_does_not_pass(monkeypatch, run_dir):
    calls = []
    _stub(monkeypatch, {"z": ("FAIL", 0.5), "x": ("PASS", 0.97), "y": ("MARGINAL", 0.9)}, calls)
    st = finish(run_dir)
    assert Path(st["primary"]).read_text() == "solid built along x"
    assert {t["axis"] for t in st["reconstruct"]["axes_tried"]} == {"z", "x", "y"}
    assert sorted(p.name for p in run_dir.glob("50_part*.step")) == ["50_part.step"]


def test_an_axis_that_errors_does_not_sink_the_others(monkeypatch, run_dir):
    _stub(monkeypatch, {"z": "ERROR", "x": ("FAIL", 0.3), "y": ("MARGINAL", 0.9)}, [])
    st = finish(run_dir)
    assert Path(st["primary"]).read_text() == "solid built along y"
    errors = [t for t in st["reconstruct"]["axes_tried"] if "error" in t]
    assert [t["axis"] for t in errors] == ["z"]


def test_failure_note_names_an_erroring_axis_without_its_traceback(monkeypatch, run_dir):
    _stub(monkeypatch, {"z": "ERROR", "x": ("FAIL", 0.3), "y": ("FAIL", 0.2)}, [])
    note = Path(finish(run_dir)["failure_note"]).read_text()
    assert "z: error" in note and "no layers along" not in note


def test_mesh_only_export_refuses_a_step_name(tmp_path):
    from fairsolid.stages.s80_export import export_mesh_only
    with pytest.raises(ValueError):
        export_mesh_only(tmp_path / "m.ply", tmp_path / "f.json", tmp_path / "part.step")


def test_mesh_only_export_writes_a_true_scale_stl(tmp_path):
    from fairsolid.stages.s80_export import export_mesh_only
    box = trimesh.creation.box(extents=(40.0, 20.0, 10.0))
    box.export(tmp_path / "m.ply")
    frame = tmp_path / "f.json"
    Frame().save(frame)
    res = export_mesh_only(tmp_path / "m.ply", frame, tmp_path / "out.stl")
    assert res["is_solid"] is False and "NOT A SOLID" in res["label"]
    got = trimesh.load(tmp_path / "out.stl")
    assert np.allclose(sorted(got.extents), sorted((40.0, 20.0, 10.0)))


def test_heatmap_scale_is_the_tolerance():
    from fairsolid.stages.s75_review import heatmap_limit
    for tol in (0.05, 0.15, 0.5):
        assert heatmap_limit(tol) == tol
    with pytest.raises(ValueError):
        heatmap_limit(0.0)


@pytest.mark.parametrize("axis", ["x", "y", "z"])
def test_build_axis_round_trip_is_a_proper_rotation(axis):
    import cadquery as cq
    from fairsolid.stages.s50_reconstruct import (
        _build_to_canonical_matrix, from_build_axis, to_build_axis,
    )
    pts = np.random.default_rng(0).random((20, 3))
    assert np.allclose(from_build_axis(to_build_axis(pts, axis), axis), pts)
    built = to_build_axis(pts, axis)
    m = _build_to_canonical_matrix(axis)
    back = np.array([cq.Vector(*p).transform(m).toTuple() for p in built])
    assert np.allclose(back, pts)
    box = cq.Workplane().box(1, 2, 3).val().transformShape(m)
    assert box.isValid() and abs(box.Volume() - 6.0) < 1e-9


def test_faceted_fallback_export_is_a_valid_single_shell_solid(tmp_path):
    from fairsolid.stages.s80_export import build_faceted
    trimesh.creation.box(extents=(40.0, 20.0, 10.0)).export(tmp_path / "m.ply")
    frame = tmp_path / "f.json"
    Frame().save(frame)
    res = build_faceted(tmp_path / "m.ply", frame, tmp_path / "fb.step")
    assert res["is_solid"] and res["is_valid"] and res["n_shells"] == 1
    assert res["fragment_warning"] is False


def _fit_files(run_dir):
    for name in ("20_frame.json", "30_fit.json", "30_labels.npy"):
        (run_dir / name).write_text("stand-in")


def _stub_s60(monkeypatch, verdict):
    """On top of _stub: stage 60 writes a solid stand-in, graded with `verdict`."""
    base = pipeline.run_module

    def fake(module, args, **kw):
        if module.endswith("s60_assemble"):
            Path(args[4]).write_text("closed solid")
            return {"solid": {"n_solids": 1}}
        if module.endswith("s70_deviate") and Path(args[0]).name == "60_part.step":
            return _dev(*verdict)
        return base(module, args, **kw)
    monkeypatch.setattr(pipeline, "run_module", fake)


def test_passing_s60_after_failed_s50_becomes_primary_and_clears_the_failure(
        monkeypatch, run_dir):
    fail = ("FAIL", 0.40)
    _stub(monkeypatch, {"z": fail, "x": fail, "y": fail}, [])
    st = finish(run_dir)
    assert Path(st["fallback"]["step"]).exists() and Path(st["failure_note"]).exists()
    _fit_files(run_dir)
    _stub_s60(monkeypatch, ("PASS", 0.98))
    st = pipeline.assemble(run_dir, tol=0.15)
    assert st["primary_route"] == "s60" and st["primary"].endswith("60_part.step")
    for key in ("failed", "failure_note", "fallback"):
        assert key not in st
    assert not (run_dir / "FAILED.md").exists()
    assert not (run_dir / "80_part_faceted_NOT_EDITABLE.step").exists()
    assert (run_dir / "50_rejected_attempt_NOT_A_PART.step").exists()


def test_failed_s60_is_kept_renamed_and_never_primary(monkeypatch, run_dir):
    fail = ("FAIL", 0.40)
    _stub(monkeypatch, {"z": fail, "x": fail, "y": fail}, [])
    finish(run_dir)
    _fit_files(run_dir)
    _stub_s60(monkeypatch, ("FAIL", 0.30))
    st = pipeline.assemble(run_dir, tol=0.15)
    assert "primary" not in st
    assert not (run_dir / "60_part.step").exists()
    assert Path(st["rejected_assembled"]).name == "60_rejected_attempt_NOT_A_PART.step"
    assert Path(st["fallback"]["step"]).exists() and Path(st["failure_note"]).exists()


def test_new_orientation_voids_the_old_fit_and_s60(monkeypatch, run_dir):
    _fit_files(run_dir)
    (run_dir / "60_part.step").write_text("old")
    Run(run_dir).save(fit={"status": "OK"}, assemble={"x": 1}, primary_route="s60")
    _stub(monkeypatch, {"z": ("PASS", 0.99), "x": ("PASS", 1.0), "y": ("PASS", 1.0)}, [])
    st = finish(run_dir)
    assert "fit" not in st and "assemble" not in st and st["primary_route"] == "s50"
    assert not (run_dir / "60_part.step").exists()
    assert not (run_dir / "30_fit.json").exists()


def test_grade_reads_the_whole_surface_and_a_lost_face_is_a_miss(tmp_path, monkeypatch):
    """A face that could not be turned into triangles must never raise the grade."""
    import cadquery as cq
    from fairsolid.stages import s70_deviate
    box = cq.Workplane("XY").box(20, 10, 5).val()
    corners, lost = s70_deviate._triangles(box, 0.1)
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1).sum() / 2
    assert lost == 0.0 and area == pytest.approx(700.0)

    step, scan, frame = tmp_path / "p.step", tmp_path / "s.ply", tmp_path / "f.json"
    cq.exporters.export(cq.Workplane(box), str(step))
    trimesh.creation.box((20, 10, 5)).export(scan)
    Frame().save(frame)
    assert s70_deviate.compare(step, scan, frame)["fraction_within_tol"] == 1.0
    real = s70_deviate._triangles
    monkeypatch.setattr(s70_deviate, "_triangles", lambda solid, tol: (real(solid, tol)[0], 77.0))
    got = s70_deviate.compare(step, scan, frame)
    assert got["not_sampled_mm2"] == 77.0 and got["fraction_within_tol"] == pytest.approx(700 / 777, abs=1e-6)
