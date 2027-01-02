"""export_flat against a small stand-in for a Fusion sheet metal component (real Fusion: see the PR)."""
from __future__ import annotations

import json
import math
from types import SimpleNamespace as NS

import pytest

from sr_cadlib import export_flat, flat


class _Edges(list):
    count = property(len)


def _comp(with_flat=True, rule=True):
    p = lambda x, y, z: NS(x=x, y=y, z=z)
    body = NS(volume=12.5, area=90.0, isSheetMetal=True)
    edge = NS(startVertex=NS(geometry=p(1, 0, .2)), endVertex=NS(geometry=p(1, 5, .2)))
    under = NS(startVertex=NS(geometry=p(1, 0, .05)), endVertex=NS(geometry=p(1, 5, .05)))      # the same line on the other face, as Fusion has it
    top = NS(pointOnFace=p(0, 0, .2), evaluator=NS(getNormalAtPoint=lambda q: (True, p(0, 0, 1))))
    fp = NS(foldedBody=body, flatBody="flat body", topFace=top, bendLinesBody=NS(edges=_Edges([edge, under])),
            getBendInfo=lambda e: (True, True, math.pi / 2))
    return NS(name="Bracket", flatPattern=fp if with_flat else None, bRepBodies=[body],
              activeSheetMetalRule=NS(name="Steel (mm)", kFactor=.44, bendRadius=NS(value=.2), thickness=NS(value=.15)) if rule else None)


@pytest.fixture
def steps(monkeypatch):
    got = []
    monkeypatch.setattr(flat, "_step_of_body", lambda body, path: got.append((body, path)))
    return got


def test_flat_bend_lines_and_k_come_out_in_mm_and_degrees(tmp_path, steps):
    rec = json.load(open(export_flat(_comp(), str(tmp_path / "B.step"))))
    assert rec["bends"] == [dict(p0=[10, 0, 2], p1=[10, 50, 2], up=True, angle=90)] and rec["top"] == [0, 0, 1]
    assert (rec["k"], rec["radius_mm"], rec["thickness_mm"], rec["step"]) == (.44, 2, 1.5, "B-flat.step")
    assert rec["formed"] == dict(volume_mm3=12500, area_mm2=9000)
    assert [p for _, p in steps] == [str(tmp_path / "B.step"), str(tmp_path / "B-flat.step")]


def test_a_model_with_no_flat_or_no_rule_says_so(tmp_path, steps):
    rec = json.load(open(export_flat(_comp(False, False), str(tmp_path / "B.step"))))
    assert rec["step"] is None and rec["k"] is None and "no flat pattern" in rec["why"] and len(steps) == 1
