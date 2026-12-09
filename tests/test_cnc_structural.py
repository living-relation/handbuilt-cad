"""tools/cnc_check.py: structural minimum wall (CAD-RULES.md rule 34) and approved thin spots."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "..", "tools", "cnc_check.py")
from build123d import Box, Pos, export_step  # noqa: E402


@pytest.fixture(scope="module")
def web_part(tmp_path_factory):
    """60 x 40 x 20 block with a pocket leaving a 3.0 mm side wall at x = -30..-27 (10 mm elsewhere)."""
    d = tmp_path_factory.mktemp("cncs")
    part = Box(60, 40, 20) - Pos(-2, 0, 5) * Box(50, 20, 10)       # pocket x -27..23
    p = str(d / "web.step")
    export_step(part, p)
    return p


def run(step, *args):
    out = os.path.splitext(step)[0] + "_s" + str(abs(hash(args)) % 100000)
    r = subprocess.run([sys.executable, TOOL, step, "--out", out, *args], capture_output=True, text=True, timeout=300)
    js = json.load(open(out + ".json")) if os.path.exists(out + ".json") else None
    return r, js


def test_floor_alone_passes_the_3mm_wall(web_part):
    r, js = run(web_part)
    assert r.returncode == 0, r.stderr
    assert not js["walls"]["thin_spots"] and "structural" not in js["walls"] and not js["failed"]


def test_structural_minimum_flags_not_fails(web_part):
    r, js = run(web_part, "--structural-min-wall", "6", "--strict")
    st = js["walls"]["structural"]
    assert st["min_mm"] == 6 and st["spots"] and all(s["t_mm"] < 6 for s in st["spots"])
    assert all(s["at"][0] < -25 for s in st["spots"])                 # only the 3 mm web, not the 10 mm walls
    assert js["flagged"] and not js["failed"] and r.returncode == 1   # --strict exits 1 on a flag
    assert "4b. Walls under the structural minimum 6.0 mm" in r.stdout and "FAIL" not in r.stdout


def test_approved_spots_are_listed_not_flagged(web_part, tmp_path):
    r0, js0 = run(web_part, "--structural-min-wall", "6")
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"structural_min_wall_mm": 6, "approved_thin": [
        {"at": s["at"], "r_mm": 1.0, "t_mm": s["t_mm"], "note": "test", "date": "2026-12-07"} for s in js0["walls"]["structural"]["spots"]]}))
    r, js = run(web_part, "--spec", str(spec))
    st = js["walls"]["structural"]
    assert not st["spots"] and len(st["approved"]) == len(js0["walls"]["structural"]["spots"])
    assert "spec structural_min_wall_mm" in st["source"]


def test_structural_minimum_validation(web_part):
    r, _ = run(web_part, "--structural-min-wall", "0")
    assert r.returncode != 0 and "must be > 0" in (r.stderr + r.stdout)
    r, _ = run(web_part, "--min-wall", "2", "--structural-min-wall", "1")
    assert r.returncode != 0 and "under the wall minimum" in (r.stderr + r.stdout)
