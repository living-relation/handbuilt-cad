"""Starter script: feature list -> build123d script with every size named.

Plan "Auto-sketch and starter script", step 4. The script is run in the CAD toolkit's own
environment (CAD_PY), never Fairsolid's; without CAD_PY the run tests are skipped and say so.
"""
import ast
import json
import os
import subprocess
from pathlib import Path

import pytest

from fairsolid.axis_survey import survey
from fairsolid.feature_plan import plan_features
from fairsolid.script_writer import ScriptError, render_script, run_script, write_script
from test_axis_survey import TOL, l_block, turned  # noqa: F401
from test_feature_plan import _l_report

CAD_PY = os.environ.get("CAD_PY")
needs_cad = pytest.mark.skipif(not CAD_PY or not Path(CAD_PY).exists(),
                               reason="CAD_PY (the CAD toolkit's python with build123d) is not set")


@pytest.fixture(scope="module")
def l_plan(l_block):
    rep = _l_report()
    return plan_features(survey(l_block, rep, TOL), rep)


@pytest.fixture(scope="module")
def t_plan(turned):
    from test_axis_survey import _holes_report
    rep = _holes_report(([0, 0, 1], [0, 0, 17.5], 8.0))
    rep["areas"][0]["fit"] = {"length_mm": 35.0}
    return plan_features(survey(turned, rep, TOL), rep)


def _numbers_outside_constants(src: str) -> list:
    tree = ast.parse(src)
    bad = []
    for node in tree.body:
        is_const = (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name) and node.targets[0].id.isupper())
        if is_const:
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and isinstance(sub.value, (int, float)) \
                    and not isinstance(sub.value, bool) and sub.value not in (0, 1, 2):
                bad.append(sub.value)
    return bad


def test_script_parses_and_names_every_size(l_plan):
    src = render_script(l_plan)
    ast.parse(src)
    assert _numbers_outside_constants(src) == []


def test_every_param_is_a_constant(l_plan):
    src = render_script(l_plan)
    for name, value in l_plan["params"].items():
        assert f"{name.upper()} = {value!r}" in src


def test_open_items_carry_the_flags(l_plan):
    src = render_script(l_plan)
    assert "fillets_left_for_last" in src and "freeform_1" in src


def test_same_plan_same_script(l_plan):
    assert render_script(l_plan) == render_script(json.loads(json.dumps(l_plan)))


def test_no_fillets_in_the_starter(l_plan):
    assert "fillet(" not in render_script(l_plan)


def test_hostile_names_never_reach_the_code(l_plan):
    bad = json.loads(json.dumps(l_plan))
    bad["features"][0]["name"] = "x\nimport os; os.system('echo pwned')"
    with pytest.raises(ScriptError):
        render_script(bad)
    bad = json.loads(json.dumps(l_plan))
    bad["params"]["y_1; import os"] = 1.0
    with pytest.raises(ScriptError):
        render_script(bad)
    bad = json.loads(json.dumps(l_plan))
    bad["params"]["y_1"] = "__import__('os')"
    with pytest.raises(ScriptError):
        render_script(bad)


def test_flag_text_is_data_not_code(l_plan):
    bad = json.loads(json.dumps(l_plan))
    bad["flags"].append({"code": "x", "areas": [], "note": "\"\"\"; import os; os.system('x') #"})
    src = render_script(bad)
    tree = ast.parse(src)
    imported = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imported |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            imported.add(n.module)
    assert imported == {"json", "os", "sys", "pathlib", "build123d"}
    assert not any(isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "system" for n in ast.walk(tree))


def test_write_script_puts_the_file_where_asked(tmp_path, l_plan):
    out = write_script(l_plan, tmp_path / "55_starter.py")
    assert Path(out["path"]).read_text() == render_script(l_plan)


# -- run in the CAD environment --------------------------------------------------------

@needs_cad
def test_l_block_script_builds_one_valid_solid(tmp_path, l_plan, l_block):
    script = Path(write_script(l_plan, tmp_path / "55_starter.py")["path"])
    res = run_script(Path(CAD_PY), script, tmp_path / "55_starter.step")
    assert res["ok"], res
    assert res["solids"] == 1 and res["valid"]
    assert abs(res["volume_mm3"] - l_block.volume) <= 0.02 * l_block.volume
    assert (tmp_path / "55_starter.step").exists()


@needs_cad
def test_turned_script_builds_one_valid_solid(tmp_path, t_plan, turned):
    script = Path(write_script(t_plan, tmp_path / "55_starter.py")["path"])
    res = run_script(Path(CAD_PY), script, tmp_path / "55_starter.step")
    assert res["ok"], res
    assert res["solids"] == 1 and res["valid"]
    assert abs(res["volume_mm3"] - turned.volume) <= 0.02 * turned.volume


@needs_cad
def test_changing_a_named_size_changes_the_part(tmp_path, l_plan):
    p = json.loads(json.dumps(l_plan))
    d = next(f["diameter_param"] for f in p["features"] if f["op"] == "hole")
    a = run_script(Path(CAD_PY), Path(write_script(p, tmp_path / "a.py")["path"]), tmp_path / "a.step")
    p["params"][d] = p["params"][d] + 1.0
    b = run_script(Path(CAD_PY), Path(write_script(p, tmp_path / "b.py")["path"]), tmp_path / "b.step")
    assert a["ok"] and b["ok"] and b["volume_mm3"] < a["volume_mm3"]


def test_run_script_reports_a_broken_script(tmp_path):
    import sys
    bad = tmp_path / "bad.py"
    bad.write_text("raise SystemExit(3)\n")
    res = run_script(Path(sys.executable), bad, tmp_path / "bad.step")
    assert not res["ok"] and res["returncode"] == 3


def _shifted(sk, dx):
    if sk.get("circle") is not None:
        c = list(sk["circle"])
        return {**sk, "circle": [c[0] + dx, c[1], c[2]]}
    segs = []
    for sg in sk["segments"]:
        sg = dict(sg)
        for k in ("start", "end", "mid", "center"):
            if sg.get(k) is not None:
                sg[k] = [sg[k][0] + dx, sg[k][1]]
        segs.append(sg)
    return {**sk, "segments": segs}


@needs_cad
def test_two_separate_pieces_are_exported_as_an_attempt_not_a_part(tmp_path, l_plan):
    p = json.loads(json.dumps(l_plan))
    body = next(f for f in p["features"] if f["op"] == "extrude")
    twin = {**json.loads(json.dumps(body)), "name": "far_body",
            "sketch": _shifted(body["sketch"], 500.0), "inner": []}
    p["features"].insert(p["features"].index(body) + 1, twin)
    script = Path(write_script(p, tmp_path / "55_starter.py")["path"])
    res = run_script(Path(CAD_PY), script, tmp_path / "55_starter.step")
    assert not res["ok"] and res["solids"] == 2 and res["valid"]
    assert res["step"] is None and res["attempt"] == str(tmp_path / "55_starter.step")
    assert (tmp_path / "55_starter.step").exists()
