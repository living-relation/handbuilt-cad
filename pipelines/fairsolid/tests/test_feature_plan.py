"""Feature list: survey + stage 30 fits -> ordered, named features (55_features.json).

Plan "Auto-sketch and starter script", step 3. Uses the clean CadQuery parts from
test_axis_survey; checks are relations between the plan, the survey and the fits.
"""
import copy
import json
import math
import re

import pytest

from fairsolid.axis_survey import survey
from fairsolid.feature_plan import PlanError, plan_features
from test_axis_survey import TOL, _holes_report, l_block, turned  # noqa: F401

NAME = re.compile(r"[a-z][a-z0-9_]*")


def _l_report():
    rep = _holes_report(([1, 0, 0], [5.0, 0.0, 25.0], 8.0),
                        ([0, 0, 1], [40.0, -10.0, 5.0], 6.0),
                        ([0, 0, 1], [40.0, 10.0, 5.0], 6.0))
    for a, length in zip(rep["areas"], (10.0, 10.0, 10.0)):
        a["fit"] = {"length_mm": length}
    rep["areas"].append({"id": 3, "type": "round", "kind": "fillet", "final": {}, "fit": {}})
    rep["areas"].append({"id": 4, "type": "freeform", "kind": "spline", "final": {}, "fit": {}})
    rep["snaps"] = {"coaxial": []}
    return rep


@pytest.fixture(scope="module")
def l_plan(l_block):
    rep = _l_report()
    return plan_features(survey(l_block, rep, TOL), rep), rep


@pytest.fixture(scope="module")
def t_plan(turned):
    rep = _holes_report(([0, 0, 1], [0, 0, 17.5], 8.0))
    rep["areas"][0]["fit"] = {"length_mm": 35.0}
    rep["snaps"] = {"coaxial": []}
    return plan_features(survey(turned, rep, TOL), rep), rep


def _ops(plan, op):
    return [f for f in plan["features"] if f["op"] == op]


def test_plan_is_plain_json_with_safe_names(l_plan):
    plan, _ = l_plan
    assert json.loads(json.dumps(plan)) == plan
    names = [f["name"] for f in plan["features"]] + list(plan["params"])
    assert len(set(names)) == len(names)
    assert all(NAME.fullmatch(n) for n in names)


def test_l_block_is_one_extrude_along_its_main_axis(l_plan):
    plan, _ = l_plan
    ext = _ops(plan, "extrude")
    assert plan["main_axis"] == "Y" and len(ext) == 1
    assert ext[0]["plane"] == "ZX"
    assert plan["params"][ext[0]["to_param"]] - plan["params"][ext[0]["from_param"]] == pytest.approx(40.0, abs=TOL)


def test_every_measured_hole_is_one_hole_feature(l_plan):
    plan, rep = l_plan
    holes = _ops(plan, "hole")
    measured = [a for a in rep["areas"] if a["kind"] == "hole"]
    assert sorted(h["source_area"] for h in holes) == sorted(a["id"] for a in measured)
    for h in holes:
        a = next(a for a in measured if a["id"] == h["source_area"])
        assert plan["params"][h["diameter_param"]] == a["final"]["diameter_mm"]
        assert h["length_mm"] >= a["fit"]["length_mm"]


def test_equal_holes_share_one_size(l_plan):
    plan, _ = l_plan
    d6 = {h["diameter_param"] for h in _ops(plan, "hole") if plan["params"][h["diameter_param"]] == 6.0}
    assert len(d6) == 1


def test_side_hole_keeps_its_own_axis(l_plan):
    plan, _ = l_plan
    side = [h for h in _ops(plan, "hole") if h["axis"] == [1.0, 0.0, 0.0]]
    assert len(side) == 1


def test_fillets_wait_for_last_and_freeform_waits_for_patches(l_plan):
    plan, _ = l_plan
    assert not _ops(plan, "fillet")
    assert any(f["code"] == "fillets_left_for_last" and 3 in f["areas"] for f in plan["flags"])
    patch = _ops(plan, "freeform_patch")
    assert len(patch) == 1 and patch[0]["source_areas"] == [4] and patch[0]["step_face"] is None


def test_turned_part_is_one_revolve_with_both_steps(t_plan):
    plan, _ = t_plan
    rev = _ops(plan, "revolve")
    assert len(rev) == 1 and not _ops(plan, "extrude")
    radii = sorted(plan["params"][s["radius_param"]] for s in rev[0]["steps"])
    assert radii == pytest.approx([10.0, 15.0], abs=TOL)
    spans = [plan["params"][s["to_param"]] - plan["params"][s["from_param"]] for s in rev[0]["steps"]]
    assert sum(spans) == pytest.approx(35.0, abs=2 * TOL)


def test_bore_is_a_hole_not_a_sketch_loop(t_plan):
    plan, _ = t_plan
    assert len(_ops(plan, "hole")) == 1


def test_features_are_ordered_bodies_then_cuts(l_plan):
    plan, _ = l_plan
    order = [f["op"] for f in plan["features"]]
    last_body = max(i for i, o in enumerate(order) if o in ("extrude", "revolve"))
    first_cut = min(i for i, o in enumerate(order) if o == "hole")
    assert last_body < first_cut


def test_layer_bounds_are_shared_between_neighbours(t_plan):
    plan, _ = t_plan
    steps = sorted(_ops(plan, "revolve")[0]["steps"], key=lambda s: plan["params"][s["from_param"]])
    for lo, hi in zip(steps, steps[1:]):
        assert lo["to_param"] == hi["from_param"]


@pytest.mark.parametrize("breaker", [
    lambda s: s.pop("main_axis"),
    lambda s: s.update(main_axis="W"),
    lambda s: s["axes"].pop("Y"),
])
def test_bad_survey_is_refused(l_block, breaker):
    rep = _l_report()
    s = survey(l_block, rep, TOL)
    bad = copy.deepcopy(s)
    breaker(bad)
    with pytest.raises(PlanError):
        plan_features(bad, rep)


def test_hole_with_bad_size_is_refused(l_block):
    rep = _l_report()
    s = survey(l_block, rep, TOL)
    rep["areas"][0]["final"]["diameter_mm"] = math.inf
    with pytest.raises(PlanError):
        plan_features(s, rep)


def test_fitted_freeform_surfaces_are_linked(l_block):
    rep = _l_report()
    rep["areas"][4]["surface"] = {"step": True, "trim": "spline"}
    rep["freeform_surfaces"] = {"step": "/runs/x/30_freeform.step",
                                "written": [{"id": 9}, {"id": 4}], "failed": []}
    patch = [f for f in plan_features(survey(l_block, rep, TOL), rep)["features"] if f["op"] == "freeform_patch"][0]
    assert patch["status"] == "fitted" and patch["step_face"] == "30_freeform.step" and patch["faces"] == [1]


def test_failed_freeform_surface_keeps_waiting(l_block):
    rep = _l_report()
    rep["areas"][4]["surface"] = {"step": False, "trim": "failed"}
    rep["freeform_surfaces"] = {"step": "30_freeform.step", "written": [],
                                "failed": [{"id": 4, "reason": "x"}]}
    patch = [f for f in plan_features(survey(l_block, rep, TOL), rep)["features"] if f["op"] == "freeform_patch"][0]
    assert patch["status"].startswith("waiting") and patch["step_face"] is None


def test_left_out_loops_are_an_open_item(l_block):
    rep = _l_report()
    sv = survey(l_block, rep, TOL)
    sv = copy.deepcopy(sv)
    sv["axes"][sv["main_axis"]]["layers"][0]["loops_dropped"] = 2
    plan = plan_features(sv, rep)
    assert any(f["code"] == "small_loops_left_out" and "2 tiny" in f["note"] for f in plan["flags"])


def test_redrawn_outlines_are_an_open_item(l_block):
    rep = _l_report()
    sv = copy.deepcopy(survey(l_block, rep, TOL))
    sv["axes"][sv["main_axis"]]["layers"][0]["islands"][0]["outer"]["fallback"] = "lines"
    plan = plan_features(sv, rep)
    assert any(f["code"] == "outlines_simplified" and f["note"].startswith("1 outline") for f in plan["flags"])
