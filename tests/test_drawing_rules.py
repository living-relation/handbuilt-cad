"""Drawing rules added 2026-10-18 (DRAWING-RULES 14, 16, 24-29): view display modes and tangent edges, dotted exploded-view
lines, balloons only on clearly visible parts with no overlap or crowding, note labels next to balloons, wire labels,
and the <pdf>.checks.json report."""
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Box, Cylinder, Location, fillet, Axis  # noqa: E402
import dwg  # noqa: E402
import asm  # noqa: E402


def rounded_block():
    b = Box(40, 30, 10)
    return fillet(b.edges().filter_by(Axis.Z), 4)


def test_tangent_edges_in_every_view():
    """DRAWING-RULES 14 (the owner 2026-12-21): tangent edges show in every view, front/top/right included."""
    s = rounded_block()
    iso = dwg.View(s, "iso", 1.0)
    front = dwg.View(s, "front", 1.0)
    top = dwg.View(s, "top", 1.0)
    assert dwg.is_pictorial("iso") and not dwg.is_pictorial("top")
    assert len(iso.tan) >= 4             # the 4 vertical blends meet the flat sides
    assert len(front.tan) >= 2           # seen from the front: the two front blends' tangent lines
    assert top.tan == []                 # seen down the blend axis they are points, nothing to draw


def test_tangent_lines_dashed_thin_and_shorter_than_hidden():
    sh = dwg.Sheet()
    v = dwg.View(rounded_block(), "iso", 1.0).place(100, 100)
    v.draw(sh)
    stys = {it[2] for it in sh.items if it[0] == "pl"}
    assert {"vis", "tan"} <= stys
    lw_t, da_t = dwg.STY["tan"]; lw_h, da_h = dwg.STY["hid"]
    assert lw_t < dwg.STY["vis"][0] and lw_t < lw_h and da_t is not None and da_t[0] < da_h[0]


def _holed_block():
    from build123d import Hole, BuildPart, Locations
    with BuildPart() as bp:
        Box(40, 30, 10)
        fillet(bp.edges().filter_by(Axis.Z), 4)
        with Locations((0, 0, 5)):
            Hole(4)
    return bp.part


def test_view_modes_like_solidworks():
    """DRAWING-RULES 14: five display modes per view; hidden lines only from the mode; seams never drawn."""
    s = _holed_block()
    got = {}
    for m in dwg.VIEW_MODES:
        sh = dwg.Sheet()
        v = dwg.View(s, "front", 1.0, mode=m).place(100, 100)
        v.draw(sh)
        got[m] = (v, sh, [it[2] for it in sh.items if it[0] == "pl"], [it for it in sh.items if it[0] == "sh"])
    v, sh, st, fills = got["hlr"]
    assert v.hid == [] and "hid" not in st and "tan" in st and not fills          # default: hidden removed
    v, sh, st, fills = got["hlv"]
    assert v.hid and "hid" in st and "tan" in st                                  # the hole's walls dashed
    v, sh, st, fills = got["wire"]
    assert v.hid and "hid" not in st and st.count("vis") > got["hlr"][2].count("vis")   # hidden drawn solid
    v, sh, st, fills = got["shaded_edges"]
    assert fills and "vis" in st and "hid" not in st and "tan" in st
    v, sh, st, fills = got["shaded"]
    assert fills and st == []                                                       # no lines at all
    # hidden lines are real edges only: the hole's two walls (radius 4) and the back corners, nothing in between
    xs = sorted({round(float(p[:, 0].mean()), 2) for p in got["hlv"][0].hid if np.ptp(p[:, 0]) < 1e-6})
    assert xs == [-20.0, -4.0, 4.0, 20.0]
    assert dwg.view_mode(None) == "hlr" and dwg.view_mode("Hidden Lines Visible") == "hlv"
    assert dwg.mode_for({"view_modes": {"front": "wire", "top": "hlv"}, "view_mode": "shaded"}, "top") == "wire"      # as its parent, the front view
    assert dwg.mode_for({"view_mode": "shaded"}, "front") == "shaded"
    with pytest.raises(dwg.BadViewMode):
        dwg.view_mode("sketchy")
    # hidden lines never come on their own: the old 'hidden' argument does nothing
    assert dwg.View(s, "front", 1.0, hidden=True).hid == []


def test_shaded_view_renders_without_mesh_lines(tmp_path):
    sh = dwg.Sheet()
    dwg.View(_holed_block(), "iso", 2.0, mode="shaded").place(150, 150).draw(sh)
    assert not [it for it in sh.items if it[0] == "pl"]
    out = tmp_path / "s.pdf"
    dwg.render([sh], str(out))
    assert out.stat().st_size > 1000


def test_explode_lines_are_dotted():
    lw, dash = dwg.STY["expl"]
    assert dash is not None and dash[0] < 1.0   # short dots, not dashes
    assert dwg.DXF_LAYER["expl"][1] == "DOT"


def test_occluder_ray_test():
    front = Box(20, 2, 20).moved(Location((0, -20, 0)))   # between the camera (front = -Y) and the back block
    back = Box(10, 10, 10)
    occ = asm.Occluder([front, back])
    cam = np.array(dwg.VIEWDIR["front"][0], float)
    assert occ.hidden((0, -5, 0), cam)                      # front face of the back block: behind the plate
    assert not occ.hidden((0, -21.0, 0), cam)                # on the plate's own front face


def _items():
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    cover = Box(80, 60, 20).moved(Location((0, 0, 14)))
    inner = Cylinder(4, 6).moved(Location((0, 0, 7)))        # fully inside the cover
    return [
        dict(item=1, qty=1, pn="P-1", desc="BASE", shapes=[base], primary=True),
        dict(item=2, qty=1, pn="P-2", desc="COVER", shapes=[cover], primary=True),
        dict(item=3, qty=1, pn="P-3", desc="INNER PART", shapes=[inner]),
    ]


def test_hidden_part_not_ballooned_and_reported(tmp_path):
    spec = dict(title="T", pn="T-100", items=_items(), exploded=dict(move=[(1, (0, 0, -40))]), notes=["ONE NOTE"], tol="DIMENSIONS ARE IN MILLIMETERS", units="mm")
    out = str(tmp_path / "t.pdf")
    rep = asm.make_assembly(spec, out)
    assert os.path.exists(str(tmp_path / "t.checks.json"))
    d = json.load(open(tmp_path / "t.checks.json"))
    # the loosest of its parts (nobody said how these are made: bent sheet metal), a spec 'tol' is not used (DRAWING-RULES 58e)
    assert d["notes"] == ["ONE NOTE"] and d["tol_block"] == dwg.tol_block("mm", "press_brake") and len(d["asm_process_missing"]) == 3
    assert d["asm_tol_ignored"] is True
    assert d["not_ballooned"] == ["3"]        # inside the cover: never ballooned in the assembled view
    assert d["ok"] is False and rep["ok"] is False


def test_exploded_view_balloons_the_hidden_part(tmp_path):
    spec = dict(title="T", pn="T-101", items=_items(),
                exploded=dict(label="EXPLODED VIEW", move=[(2, (0, 0, 60)), (3, (0, 0, 35))]))
    rep = asm.make_assembly(spec, str(tmp_path / "t.pdf"))
    assert rep["not_ballooned"] == []
    assert rep["ok"] is True
    ex = [v for v in rep["balloon_views"] if v["view"] == "EXPLODED VIEW"][0]
    assert ex["placed"] >= 1 and ex["overlaps"] == 0


def test_primary_only_in_assembled_view():
    items = _items()
    sel = asm._iso_selection({}, items, "assembled")
    assert [it["item"] for it in sel] == [1, 2]
    sel = asm._iso_selection({"iso_balloons": {"assembled": [2]}}, items, "assembled")
    assert [it["item"] for it in sel] == [2]


def test_balloons_never_overlap_when_crowded():
    sh = dwg.Sheet()
    v = dwg.View(Box(30, 30, 30), "iso", 1.0).place(200, 140)
    anchors = [(i, np.array([200 + 0.3 * i, 140.0])) for i in range(1, 40)]    # 39 tips on one spot
    log = asm.BalloonLog(); log.view("x")
    out = asm.place_balloons(sh, v, anchors, None, margin=9, log=log)
    C = np.array([c for _, c, _ in out])
    d = np.linalg.norm(C[:, None] - C[None], axis=2) + np.eye(len(C)) * 1e9
    assert d.min() >= 2 * 4.0                 # balloon radius 4: circles never touch
    assert log.views[0]["overlaps"] == 0


def test_choose_anchors_spreads_tips():
    c = {1: np.array([[0, 0], [10, 0], [20, 0.]]), 2: np.array([[0, 0.5], [20, 0.5]])}
    a = asm.choose_anchors(c)
    assert np.linalg.norm(a[1] - a[2]) >= asm.TIP_MIN_SEP


def test_label_sheet_notes_and_wire_labels(tmp_path):
    items = _items()
    fuse = Box(6, 3, 8).moved(Location((-20, 0, 8)))
    relay = Box(12, 12, 12).moved(Location((20, 10, 10)))
    items += [dict(item=4, qty=2, pn="F", desc="FUSE", shapes=[fuse, fuse.moved(Location((10, 0, 0)))]),
              dict(item=5, qty=1, pn="K", desc="RELAY", shapes=[relay])]
    spec = dict(title="T", pn="T-102", items=items, exploded=dict(move=[(2, (0, 0, 40))]), open_hide=[2],
                label_views=[dict(title="FUSE, RELAY AND WIRE LABELS", view="top", hide=[2],
                                  labels=[dict(item=4, index=0, text="F1 IGN 1"), dict(item=4, index=1, text="F2 FAN"),
                                          dict(item=5, index=0, text="K1 FUEL PUMP RELAY")],
                                  wires=[dict(at=(30, -20, 4), text="Fuel pump relay 87 - pump +12 V")])])
    out = str(tmp_path / "t.pdf")
    rep = asm.make_assembly(spec, out)
    lab = [v for v in rep["balloon_views"] if v["view"].startswith("LABELS")][0]
    assert lab["hidden"] == [] and lab["placed"] == 3 and lab["overlaps"] == 0


def test_part_drawing_with_step_sheet(tmp_path):
    """DRAWING-RULES 31: a part drawing keeps its shop sheet and gains install-step sheets (exploded, dotted lines, balloons + notes)."""
    import part
    from build123d import export_step
    plate = Box(40, 20, 3)
    step = str(tmp_path / 'p.step')
    export_step(plate, step)
    nut = Cylinder(3, 4).moved(Location((10, 0, 3.5)))
    items = [dict(item=1, desc='STRAP', shapes=[plate.moved(Location((0, 0, 1.5)))]), dict(item=2, desc='PEM NUT', shapes=[nut])]
    spec = dict(file=step, pn='T-117', title='T', material='C110', process='machined', process_confirmed=True, notes=['ONE NOTE.'],
                stage_items=items, stage_notes={2: 'PRESS FROM THIS SIDE'},
                asked_for=dict(build_steps='TP'), stage_sheets=[[dict(no=1, title='PRESS THE NUT IN', base=[1], move=[(2, (0, 0, 25))])]])
    out = str(tmp_path / 't.pdf')
    part.make_part(spec, out, None, str(tmp_path / 'pv'))
    assert os.path.exists(str(tmp_path / 'pv_sh2.png'))
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['not_ballooned'] == [] and d['ok'] is True
    assert [v['view'] for v in d['balloon_views']] == ['STEP 1']


def test_wire_label_anchored_on_its_terminal(tmp_path):
    items = _items()
    term = Box(3, 3, 6).moved(Location((25, 0, 3)))
    items[0]['shapes'] = [Box(80, 60, 4).moved(Location((0, 0, -2)))]
    items.append(dict(item=4, qty=1, pn='T', desc='TERMINAL', shapes=[term]))
    spec = dict(title='T', pn='T-103', items=items, exploded=dict(move=[(2, (0, 0, 40))]), open_hide=[2],
                label_views=[dict(view='top', hide=[2, 3], text_h=1.8,
                                  wires=[dict(item=4, at=(25, 0, 6), text='BUS2-12 > Bulkhead A pin 42 (DRB102, RH firewall) - EHPS pump logic enable (pump pin C1)')])])
    rep = asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    lab = [v for v in rep['balloon_views'] if v['view'].startswith('LABELS')][0]
    assert lab['hidden'] == []


def test_projected_lines_outside_the_part_box_are_dropped():
    """An HLR artifact line far outside the part is dropped; every real line of the part is kept."""
    b = Box(20, 10, 5)
    c, r, u = dwg.basis(*dwg.VIEWDIR['front'])
    real = [np.array([[-10.0, -2.5], [10.0, -2.5]]), np.array([[0.0, 0.0], [5.0, 2.0]])]
    spike = np.array([[3.0, 1.0], [-300.0, 400.0], [3.2, 1.1]])
    kept, n = dwg.lines_in_box(real + [spike], b, r, u)
    assert n == 1 and len(kept) == 2


def test_project_keeps_every_line_of_a_normal_part():
    vis, hid, _ = dwg.project(rounded_block(), 'front')
    assert vis and dwg.LAST_PROJECT_STATS['outside_box'] == 0


def test_assembly_ignores_process_and_tol_words():
    """an assembly never takes a part's block from a process note (DRAWING-RULES 58)."""
    assert dwg.tol_block("mm", "assembly") == dwg.tol_block("mm", "machined")
    assert dwg.tol_block("in", "assembly") == dwg.tol_block("in", None)
