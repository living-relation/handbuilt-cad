"""Regression tests: dimensional accuracy on a scan with known ground truth.

These assert on RECOVERED SIZE, not just recovered shape. A pipeline that
produces a beautifully shaped part at the wrong scale is the exact failure
this project exists to prevent, and only a dimensional assertion catches it.
"""
from pathlib import Path

import numpy as np
import pytest
import trimesh

from fairsolid.primitives import (
    extract_planes, extract_cylinders, noise_floor, dedupe_cylinders,
)
from fairsolid.stages.s20_frame import candidate_axes

DATA = Path(__file__).parent / "data"
SCAN = DATA / "scan.stl"


@pytest.fixture(scope="module")
def clean_mesh_path(tmp_path_factory):
    """Stage-10 mesh of the fixture scan, made fresh in a temp run.

    (It used to be read from work/clean.ply, a leftover of a manual run that
    other jobs overwrote, so the tests errored on a fresh checkout.)
    """
    if not SCAN.exists():
        pytest.skip("tests/data/scan.stl missing - run tests/make_fixture.py")
    from fairsolid.pipeline import prepare
    run_dir = tmp_path_factory.mktemp("prim_run")
    prepare(SCAN, run_dir)
    return run_dir / "10_clean.ply"


@pytest.fixture(scope="module")
def measured(clean_mesh_path):
    mesh = trimesh.load(clean_mesh_path, force="mesh")
    planes = extract_planes(mesh)
    cands = candidate_axes(planes)
    nf = noise_floor(planes)
    cyls = dedupe_cylinders(extract_cylinders(
        mesh, [c["axis"] for c in cands[:3]], max_rms=3 * nf))
    return planes, cands, cyls, nf


def test_noise_floor_matches_injected_noise(measured):
    """The estimator should recover the 0.04 mm sigma the fixture injected."""
    *_, nf = measured
    assert 0.02 < nf < 0.08, f"noise floor {nf:.4f} implausible"


def test_three_orthogonal_axes_recovered(measured):
    _, cands, _, _ = measured
    assert len(cands) >= 3
    a, b, c = (np.asarray(x["axis"]) for x in cands[:3])
    for u, v in ((a, b), (b, c), (a, c)):
        assert abs(float(np.dot(u, v))) < 0.02, "axes not orthogonal"


@pytest.mark.parametrize("nominal_d, tol", [(16.0, 0.05), (26.0, 0.05), (6.0, 0.05)])
def test_cylinder_diameters(measured, nominal_d, tol):
    _, _, cyls, _ = measured
    diams = [2 * c.radius for c in cyls]
    best = min(diams, key=lambda d: abs(d - nominal_d))
    assert abs(best - nominal_d) < tol, (
        f"nearest diameter to {nominal_d} was {best:.4f}; found {sorted(diams)}"
    )


def test_all_four_corner_holes_found(measured):
    """Guards max_per_axis and the recovery passes in extract_cylinders.

    Was flaky (3 of 4) before the recovery passes: a rejected phantom took a
    corner hole's points with it. Still flaked in CI because the prepare mesh
    differs from run to run (threaded Poisson) and circle triples were drawn
    uniformly from the whole pool, so a 6 mm hole was found by luck. Triples
    are now drawn locally and phantoms no longer eat hole points; see test_corner_holes_found_for_other_seeds.
    """
    _, _, cyls, _ = measured
    corners = [c for c in cyls if abs(2 * c.radius - 6.0) < 0.1]
    assert len(corners) == 4, f"expected 4 corner holes, got {len(corners)}"


@pytest.mark.parametrize("seed", range(1, 7))
def test_corner_holes_found_for_other_seeds(measured, clean_mesh_path, seed):
    """All four corner holes for six more RNG seeds, not just seed 0.

    One seed on one mesh hid the flake. Checked offline on two prepare meshes
    x 20 seeds each: 40 of 40 gave 4 holes (the old code missed on about one
    mesh/seed in 10 at 300 draws and two in three at 100).
    """
    _, cands, _, nf = measured
    mesh = trimesh.load(clean_mesh_path, force="mesh")
    cyls = dedupe_cylinders(extract_cylinders(
        mesh, [c["axis"] for c in cands[:3]], max_rms=3 * nf, seed=seed))
    corners = [c for c in cyls if abs(2 * c.radius - 6.0) < 0.1]
    assert len(corners) == 4, f"seed {seed}: {len(corners)} corner holes"


def _plate_pairs(planes):
    return [a.offset + b.offset for i, a in enumerate(planes[:8]) for b in planes[i + 1:8]
            if np.dot(a.normal, b.normal) < -0.995]


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_plate_dimensions_hold_for_other_seeds(clean_mesh_path, seed):
    """Was 3 misses in 12 (mesh x seed) before local sampling: a narrow end face lost."""
    planes = extract_planes(trimesh.load(clean_mesh_path, force="mesh"), seed=seed)
    got = _plate_pairs(planes)
    for nominal in (80.0, 50.0, 12.0):
        assert min(abs(g - nominal) for g in got) < 0.25, (nominal, sorted(got))


def test_plate_dimensions_from_plane_pairs(measured):
    """80 x 50 x 12 plate, recovered from antiparallel plane offsets."""
    planes, _, _, _ = measured
    got = []
    for i, a in enumerate(planes[:8]):
        for b in planes[i + 1:8]:
            if np.dot(a.normal, b.normal) < -0.995:
                got.append(a.offset + b.offset)
    for nominal in (80.0, 50.0, 12.0):
        best = min(got, key=lambda g: abs(g - nominal))
        assert abs(best - nominal) < 0.25, (
            f"no plane pair near {nominal}; got {sorted(round(g, 3) for g in got)}"
        )
