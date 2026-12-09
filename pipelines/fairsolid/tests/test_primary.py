"""Which result becomes "primary": the best route that passed s70, or none.

Owner's rules (2026-12-08): s50 and s60 both run and the better passing one
wins (J1 a); a failed route never wins and there is no faceted stand-in
(C2 c).
"""
from fairsolid.pipeline import pick_primary


def _c(tmp_path, name, verdict, within=0.9, median=0.05, exists=True):
    step = tmp_path / f"{name}.step"
    if exists:
        step.write_text("x")
    return {"step": str(step), "deviation": {"verdict": verdict, "fraction_within_tol": within,
                                             "median_mm": median}}


def test_pass_beats_marginal(tmp_path):
    c = {"s50": _c(tmp_path, "a", "MARGINAL", within=0.94), "s60": _c(tmp_path, "b", "PASS", within=0.95)}
    assert pick_primary(c) == "s60"


def test_more_surface_in_tolerance_wins_between_passes(tmp_path):
    c = {"s50": _c(tmp_path, "a", "PASS", within=0.99), "s60": _c(tmp_path, "b", "PASS", within=0.96)}
    assert pick_primary(c) == "s50"


def test_failed_routes_never_win(tmp_path):
    c = {"s50": _c(tmp_path, "a", "FAIL", within=0.7), "s60": _c(tmp_path, "b", "FAIL", within=0.79)}
    assert pick_primary(c) is None


def test_missing_step_file_never_wins(tmp_path):
    c = {"s50": _c(tmp_path, "a", "PASS", exists=False), "s60": _c(tmp_path, "b", "MARGINAL")}
    assert pick_primary(c) == "s60"


def test_missing_or_garbage_deviation_never_wins(tmp_path):
    c = {"s50": {"step": str(tmp_path / "x.step")}, "s60": {"deviation": {"verdict": "PASS"}},
         "s55": {"step": "", "deviation": None}}
    assert pick_primary(c) is None


def test_no_candidates_no_primary():
    assert pick_primary({}) is None
