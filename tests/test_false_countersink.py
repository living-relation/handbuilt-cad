"""A cone on a hole's axis is a countersink only when it faces inward (2026-12-22, SR Drawing fix): an outside
chamfer on a boss around a plain hole must not print a countersink callout."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from build123d import *
import part as P
import dwg
import pytest


@pytest.fixture(autouse=True)
def _metric():
    dwg.set_units('mm')
    yield
    dwg.set_units('in')


def _chamfered_boss_and_csk():
    """plate 60x30x5, a 20 mm boss 10 tall with a 2 mm outside chamfer round a plain 12.7 mm (.500) hole,
    and one real 90 degree countersunk 5 mm hole elsewhere in the plate."""
    plate = Box(60, 30, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    boss = Cylinder(10, 10, align=(Align.CENTER, Align.CENTER, Align.MIN)).locate(Location((-15, 0, 5)))
    boss = chamfer(boss.edges().group_by(Axis.Z)[-1], 2)
    body = plate + boss
    body -= Cylinder(6.35, 30, align=(Align.CENTER, Align.CENTER, Align.MIN)).locate(Location((-15, 0, -5)))
    body -= Cylinder(2.5, 20, align=(Align.CENTER, Align.CENTER, Align.MIN)).locate(Location((15, 0, -5)))
    # 90 degree countersink: cone from radius 5 at the top face down to radius 2.5
    csk = Solid.make_cone(5, 2.5, 2.5, Plane((15, 0, 5), z_dir=(0, 0, -1)))
    body -= csk
    return body


def test_outside_chamfer_on_a_boss_is_no_countersink():
    groups, rgroups, flags = P.hole_callouts(_chamfered_boss_and_csk(), 'printed', {})
    texts = [txt for (ax, txt) in groups]
    assert len([t for t in texts if '⌵' in t]) == 1, texts      # only the real countersink
    boss_hole = [t for t in texts if '⌀12.7' in t]
    assert boss_hole and '⌵' not in boss_hole[0]
    csk = [t for t in texts if '⌵' in t][0]
    assert '⌀5' in csk and '90°' in csk


def test_real_countersink_still_prints():
    plate = Box(30, 30, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    plate -= Cylinder(2.5, 20, align=(Align.CENTER, Align.CENTER, Align.MIN)).locate(Location((0, 0, -5)))
    plate -= Solid.make_cone(5, 2.5, 2.5, Plane((0, 0, 5), z_dir=(0, 0, -1)))
    groups, _, _ = P.hole_callouts(plate, 'machined', {})
    texts = [txt for (ax, txt) in groups]
    assert len(texts) == 1 and '⌵ ⌀10.0 X 90°' in texts[0], texts


def test_build123d_countersink_hole_prints_once():
    plate = Box(30, 30, 5, align=(Align.CENTER, Align.CENTER, Align.MIN))
    with BuildPart() as bp:
        add(plate)
        with Locations((0, 0, 5)):
            CounterSinkHole(radius=2.5, counter_sink_radius=5, counter_sink_angle=90)
    groups, _, _ = P.hole_callouts(bp.part, 'machined', {})
    texts = [txt for (ax, txt) in groups]
    assert len(texts) == 1 and '⌵ ⌀10.0 X 90°' in texts[0], texts
