"""Stage 60 end to end: simulated scan -> prepare -> choose -> fit -> assemble.

The simulated scan (tests/make_fixture.py) is a CAD part with known volume,
put through scanner noise, an arbitrary pose and six occluded patches. Stage
60 must give one valid closed solid whose volume matches the true part far
better than the scan does (the scan's occlusion holes are filled by Poisson,
the fits are not fooled by them), with no faceted file anywhere.
"""
import json
from pathlib import Path

import pytest

from fairsolid.pipeline import Run, assemble, finish, fit, prepare

ROOT = Path(__file__).parent.parent
SCAN = ROOT / "tests" / "data" / "scan.stl"
NOMINAL = ROOT / "tests" / "data" / "nominal.json"


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    if not SCAN.exists():
        pytest.skip("tests/data/scan.stl missing - run tests/make_fixture.py")
    root = tmp_path_factory.mktemp("s60")
    prepare(SCAN, root, target_faces=60_000, poisson_depth=9)
    finish(root, tol=0.15)
    fit(root)
    state = assemble(root, tol=0.15)
    return state, Run(root)


def test_assemble_ran_and_wrote_one_valid_closed_solid(run):
    state, r = run
    assert "assemble_error" not in state, state.get("assemble_error")
    solid = state["assemble"]["solid"]
    assert solid["n_solids"] == 1 and solid["valid"] and solid["closed"]
    assert r.step_assembled.is_file()
    assert json.loads(r.assemble_report.read_text())["solid"] == solid


def test_volume_matches_the_true_part(run):
    state, _ = run
    truth = json.loads(NOMINAL.read_text())["volume"]
    got = state["assemble"]["solid"]["volume_mm3"]
    assert got == pytest.approx(truth, rel=0.005)


def test_fitted_flats_and_rounds_all_made_it_into_the_solid(run):
    """Every flat and round that fits within tolerance is a face of the solid.

    Out-of-tolerance fits (a plane through an occluded, Poisson-filled blob)
    may rightly be cut away by the cell vote, so they are not required.
    """
    state, r = run
    fitted = json.loads(r.fit_report.read_text())["areas"]
    built = {a["id"] for a in fitted
             if a["kind"] in ("plane", "hole", "boss") and a["within_tol"]}
    assert built <= set(state["assemble"]["solid"]["areas_used"])
    assert state["assemble"]["solid"]["faces_without_area"] == 0


def test_graded_and_primary_is_a_passing_route(run):
    state, r = run
    dev = state["assemble_deviation"]
    assert dev["median_mm"] < 0.05
    assert dev["verdict"] in ("PASS", "MARGINAL")
    assert state["primary_route"] in ("s50", "s60")
    assert Path(state["primary"]).is_file()


def test_step_is_ap242(run):
    _, r = run
    head = r.step_assembled.read_text(errors="ignore")[:3000].upper()
    assert "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING" in head


def test_no_faceted_file_anywhere(run):
    state, r = run
    assert not list(r.root.glob("80_*"))
    assert "faceted" not in state


def test_assemble_before_fit_is_refused(tmp_path):
    with pytest.raises(FileNotFoundError):
        assemble(tmp_path)


def test_solid_spans_the_whole_scan(run):
    state, _ = run
    assert state["assemble"]["extent_share"] >= 0.9


def test_a_scrap_solid_is_measured_as_too_small():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    import numpy as np
    from fairsolid.stages.s60_assemble import MIN_EXTENT_SHARE, extent_share

    scan_points = np.random.default_rng(0).uniform(0, 100, size=(5000, 3))
    whole = BRepPrimAPI_MakeBox(100.0, 100.0, 100.0).Shape()
    scrap = BRepPrimAPI_MakeBox(100.0, 100.0, 5.0).Shape()
    assert extent_share(whole, scan_points) >= MIN_EXTENT_SHARE
    assert extent_share(scrap, scan_points) < MIN_EXTENT_SHARE
