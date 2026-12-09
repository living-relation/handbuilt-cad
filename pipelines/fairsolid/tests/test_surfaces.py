"""Freeform patches as real B-spline surfaces (plan part 4, phase A).

The fit itself is unchanged in shape; these tests check that a patch is now
a standard CAD surface: an exact OpenCascade B-spline that matches the fitted
patch, trimmed to the patch's outline and written to STEP as smooth faces,
never triangles. Bad input fails safe with a clear record, never a crash.
"""
import numpy as np

from fairsolid.stages.s30_fit import fit_spline_patch, spline_distance, texture_limit
from fairsolid.surfaces import (
    export_patches_step, patch_outline, patch_surface, trim_patch,
)

NOISE = 0.092
TOL = 0.184
CAP = texture_limit(NOISE)


def _bowl(size=24.0, spacing=0.5, tilt=None, texture=0.0, seed=3):
    g = np.arange(-size / 2, size / 2 + 1e-9, spacing)
    x, y = np.meshgrid(g, g)
    x, y = x.ravel(), y.ravel()
    z = x * x / (2 * 60.0) + y * y / (2 * 90.0)
    z = z + np.random.default_rng(seed).normal(0.0, texture, len(z)) if texture else z
    P = np.column_stack([x, y, z])
    if tilt is not None:
        P = P @ tilt.T
    return P


def _rot(deg):
    a = np.radians(deg)
    return np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])


def _sample_surface(surf, n=9):
    u0, u1, v0, v1 = surf.Bounds()
    out = []
    for u in np.linspace(u0, u1, n):
        for v in np.linspace(v0, v1, n):
            p = surf.Value(float(u), float(v))
            out.append([p.X(), p.Y(), p.Z()])
    return np.asarray(out)


def test_exact_quadratic_is_reproduced():
    P = _bowl()
    fit = fit_spline_patch(P, tol=TOL, cap=CAP)
    assert fit is not None
    assert fit["final"]["max_mm"] < 1e-6


def test_occ_surface_matches_the_fitted_patch_everywhere():
    P = _bowl(tilt=_rot(25.0), texture=0.05)
    fit = fit_spline_patch(P, tol=TOL, cap=CAP)
    surf = patch_surface(fit["frame"])
    S = _sample_surface(surf)
    assert np.abs(spline_distance(S, fit["frame"])).max() < 1e-6


def test_occ_surface_is_a_bspline_with_the_fit_degree():
    fit = fit_spline_patch(_bowl(), tol=TOL, cap=CAP)
    surf = patch_surface(fit["frame"])
    assert surf.UDegree() == fit["degree"] == surf.VDegree()
    assert surf.NbUPoles() * surf.NbVPoles() == fit["n_control"]


def test_outline_covers_the_patch_and_trim_keeps_its_area():
    P = _bowl(texture=0.03)
    fit = fit_spline_patch(P, tol=TOL, cap=CAP)
    outline = patch_outline(P, fit["frame"])
    assert outline is not None and outline.area > 0.9 * 24.0 * 24.0
    face, how = trim_patch(fit["frame"], outline)
    assert how in ("spline", "polyline")
    area = face.Area()
    assert 0.9 * outline.area < area < 1.1 * outline.area
    assert face.geomType() == "BSPLINE"


def test_step_export_holds_only_smooth_faces(tmp_path):
    a = fit_spline_patch(_bowl(), tol=TOL, cap=CAP)
    b = fit_spline_patch(_bowl(tilt=_rot(40.0)) + [0, 0, 40.0], tol=TOL, cap=CAP)
    patches = [{"id": 7, "frame": a["frame"], "points": _bowl()},
               {"id": 9, "frame": b["frame"], "points": _bowl(tilt=_rot(40.0)) + [0, 0, 40.0]}]
    out = tmp_path / "30_freeform.step"
    log = export_patches_step(patches, out)
    assert out.exists()
    assert [r["id"] for r in log["written"]] == [7, 9]
    assert log["failed"] == []
    import cadquery as cq
    shape = cq.importers.importStep(str(out)).val()
    faces = shape.Faces()
    assert len(faces) == 2
    assert all(f.geomType() == "BSPLINE" for f in faces)


def test_bad_points_fail_safe():
    P = _bowl()
    P[5] = np.nan
    assert fit_spline_patch(P, tol=TOL, cap=CAP) is None
    assert fit_spline_patch(P[:4], tol=TOL, cap=CAP) is None


def test_failed_trim_is_listed_not_faked(tmp_path):
    fit = fit_spline_patch(_bowl(), tol=TOL, cap=CAP)
    patches = [{"id": 3, "frame": fit["frame"], "points": np.zeros((3, 3))}]
    out = tmp_path / "30_freeform.step"
    log = export_patches_step(patches, out)
    assert log["written"] == []
    assert [r["id"] for r in log["failed"]] == [3]
    assert not out.exists()


def test_nothing_to_export_writes_nothing(tmp_path):
    out = tmp_path / "30_freeform.step"
    log = export_patches_step([], out)
    assert log == {"written": [], "failed": [], "step": None}
    assert not out.exists()


def test_fit_stage_writes_freeform_step_and_marks_each_area(tmp_path):
    from fairsolid.stages.s30_fit import write_freeform_step
    good = fit_spline_patch(_bowl(), tol=TOL, cap=CAP)
    areas = [{"id": 0, "type": "flat"},
             {"id": 1, "type": "freeform", "_frame": good["frame"], "_pts": _bowl()},
             {"id": 2, "type": "freeform", "_frame": good["frame"], "_pts": np.zeros((2, 3))}]
    out = tmp_path / "30_freeform.step"
    out.write_text("stale")
    log = write_freeform_step(areas, out)
    assert log["step"] == str(out) and out.read_text() != "stale"
    assert areas[1]["surface"] == {"step": True, "trim": log["written"][0]["trim"]}
    assert areas[2]["surface"] == {"step": False, "trim": "failed"}
    assert "surface" not in areas[0]


def test_stale_freeform_step_is_removed_when_nothing_is_written(tmp_path):
    from fairsolid.stages.s30_fit import write_freeform_step
    out = tmp_path / "30_freeform.step"
    out.write_text("stale")
    log = write_freeform_step([{"id": 0, "type": "flat"}], out)
    assert log["step"] is None and not out.exists()


def test_surface_reaches_past_the_patch_so_neighbours_can_cut_it():
    from fairsolid.surfaces import PATCH_MARGIN_MIN_MM
    for size in (6.0, 24.0, 200.0):
        P = _bowl(size=size, spacing=size / 48)
        fit = fit_spline_patch(P, tol=TOL, cap=CAP)
        fr = fit["frame"]
        S = _sample_surface(patch_surface(fr), n=3) - fr["origin"]
        x, y = S @ fr["u"], S @ fr["v"]
        assert x.min() <= fr["x0"] - PATCH_MARGIN_MIN_MM + 1e-6
        assert x.max() >= fr["x0"] + fr["xs"] + PATCH_MARGIN_MIN_MM - 1e-6
        assert y.min() <= fr["y0"] - PATCH_MARGIN_MIN_MM + 1e-6
        assert y.max() >= fr["y0"] + fr["ys"] + PATCH_MARGIN_MIN_MM - 1e-6
