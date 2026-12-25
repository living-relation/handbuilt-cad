"""Plugin problem 2026-12-22 (custom-pdm CPDM-ENC-100-F1, sheet 2 top view): OCCT HLR drew an input-board edge as visible
where, seen from above, it lines up exactly with the side of a lid slot nearer the viewer; the line ran on past the slot
across the lid. dwg.drop_covered removes the parts of such a line that lie under a nearer face (exact B-rep ray casts)."""
import os
import sys

import numpy as np
from build123d import Box, Compound, Location

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import dwg  # noqa: E402


def _lid_and_board():
    """the report's numbers: lid top z 66 with a slot whose side is at X 194 (y -42.5 .. -15.5); input board top z 39.28
    with its edge at X 194, y -80.6 .. -14.6."""
    lid = Box(100, 100, 6).moved(Location((200, -50, 63))) - Box(6, 27, 10).moved(Location((197, -29, 63)))
    board = Box(94, 66, 2.28).moved(Location((147, -47.6, 38.14)))
    return Compound([lid, board])


def _top():
    return dwg.basis(*dwg.VIEWDIR['top'])          # uv = (x, y) in the top view


def _ys(lines, x=194.0):
    out = []
    for p in lines:
        p = np.asarray(p)
        if len(p) >= 2 and np.allclose(p[:, 0], x, atol=1e-6):
            out.append((round(float(p[:, 1].min()), 3), round(float(p[:, 1].max()), 3)))
    return sorted(out)


def test_board_edge_under_the_lid_is_dropped_slot_edge_kept():
    shape = _lid_and_board()
    c, r, u = _top()
    slot_side = np.array([(194.0, -42.5), (194.0, -15.5)])
    board_edge = np.array([(194.0, -80.6), (194.0, -14.6)])              # what HLR wrongly called visible
    other = np.array([(150.0, 0.0), (250.0, 0.0)])                        # an unrelated lid edge: untouched
    kept, n = dwg.drop_covered([slot_side, board_edge, other], shape, c, r, u)
    assert n == 2                                                          # the parts past both slot ends
    ys = _ys(kept)
    assert (-42.5, -15.5) in ys                                            # the slot side stays
    assert all(lo >= -42.5 - 1e-3 and hi <= -15.5 + 1e-3 for lo, hi in ys)  # nothing of the board edge past the slot
    assert any(np.allclose(np.asarray(p), other) for p in kept)


def test_real_edges_that_line_up_are_kept():
    """a low wide block beside a tall narrow one sharing the line X 0: the low block's edge past the tall one is a real
    visible edge (its top face on one side, nothing on the other) and must stay."""
    tall = Box(10, 10, 30).moved(Location((-5, 0, 15)))
    low = Box(20, 40, 5).moved(Location((10, 0, 2.5)))
    shape = Compound([tall, low])
    c, r, u = _top()
    tall_edge = np.array([(0.0, -5.0), (0.0, 5.0)])
    low_edge = np.array([(0.0, -20.0), (0.0, 20.0)])
    kept, n = dwg.drop_covered([tall_edge, low_edge], shape, c, r, u)
    assert n == 0 and len(kept) == 2


def test_project_still_clean_on_the_report_geometry():
    """end to end through project(): no board-edge line past the slot in the top view, and the stats count the check."""
    vis, hid, _ = dwg.project(_lid_and_board(), 'top')
    assert all(lo >= -42.5 - 1e-3 and hi <= -15.5 + 1e-3 for lo, hi in _ys(vis))
    assert 'covered' in dwg.LAST_PROJECT_STATS


def test_a_split_off_piece_under_the_lid_is_dropped():
    """what the PC run showed: HLR hands back the board edge's part past the slot as its own line, touching the slot
    side only at its end. It is checked on its own and dropped."""
    shape = _lid_and_board()
    c, r, u = _top()
    slot_side = np.array([(194.0, -42.5), (194.0, -15.5)])
    piece = np.array([(194.0, -80.6), (194.0, -42.5)])
    kept, n = dwg.drop_covered([slot_side, piece], shape, c, r, u)
    assert n == 1 and _ys(kept) == [(-42.5, -15.5)]


def test_every_real_edge_of_a_plain_view_stays():
    vis, hid, (c, r, u) = dwg.project(_lid_and_board(), 'top')
    kept, n = dwg.drop_covered(vis, _lid_and_board(), c, r, u)
    assert n == 0 and len(kept) == len(vis)


# --- one face the CAD kernel can't read (custom-pdm, 2026-12-25: a maker's USB-C connector, Standard_NullObject) ---

def _with_a_mesh_only_face(z=5.0):
    """the lid and board, plus a small plate far off to the right whose top is a face with a mesh and no surface: the
    kernel really gives no answer there."""
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS_Compound, TopoDS_Face
    top = Box(20, 20, 1).moved(Location((300, 0, z))).faces().sort_by()[-1]
    BRepMesh_IncrementalMesh(top.wrapped, .1)
    f = TopoDS_Face(); c = TopoDS_Compound(); b = BRep_Builder()
    at = TopLoc_Location(); b.MakeFace(f, BRep_Tool.Triangulation_s(top.wrapped, at)); f.Location(at); b.MakeCompound(c)
    b.Add(c, _lid_and_board().wrapped); b.Add(c, f)
    return Compound(c)


SLOT, BOARD = np.array([(194.0, -42.5), (194.0, -15.5)]), np.array([(194.0, -80.6), (194.0, -14.6)])


def test_a_face_that_gives_no_answer_only_leaves_its_own_lines_unchecked():
    over = np.array([(295.0, 0.0), (305.0, 0.0)]); got = {}
    kept, n = dwg.drop_covered([SLOT, BOARD, over], _with_a_mesh_only_face(), *_top(), found=got)
    assert n == 2 and all(lo >= -42.5 - 1e-3 and hi <= -15.5 + 1e-3 for lo, hi in _ys(kept))      # the rest of the view is still checked
    assert any(np.array_equal(p, over) for p in kept) and got == dict(lines=1, faces=1, why='the CAD kernel gave no answer')


def _raising(monkeypatch, z, raise_all=False):
    """the kernel's own error on every face whose top is at height z, as reported (its message is empty)."""
    import OCP.IntCurvesFace as I
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Standard import Standard_NullObject
    monkeypatch.undo(); real = I.IntCurvesFace_Intersector; calls = []

    class Bad:
        def __init__(self, f, tol):
            b = Bnd_Box(); BRepBndLib.Add_s(f, b, True); self.bad = raise_all or abs(b.CornerMax().Z() - z) < .01; self.ix = real(f, tol)

        def Perform(self, *a):
            if self.bad: calls.append(1); raise Standard_NullObject('')
            self.ix.Perform(*a)

        def __getattr__(self, k): return getattr(self.ix, k)
    monkeypatch.setattr(I, 'IntCurvesFace_Intersector', Bad); return calls


def test_a_face_that_raises_is_remembered_and_one_behind_changes_nothing(monkeypatch):
    got = {}; calls = _raising(monkeypatch, 39.28)                                 # the board's top, under the lid
    kept, n = dwg.drop_covered([SLOT, BOARD], _lid_and_board(), *_top(), found=got)
    assert n == 2 and got == {} and calls                                         # the lid is in front, so there is nothing to doubt
    calls = _raising(monkeypatch, 66.0)                                            # now the lid's own top
    kept, n = dwg.drop_covered([SLOT, BOARD], _lid_and_board(), *_top(), found=got)
    assert n == 0 and got['faces'] >= 1 and got['lines'] >= 1 and got['why'] == 'Standard_NullObject' and len(calls) == got['faces']


def test_the_checks_report_says_which_view_was_not_checked(tmp_path, monkeypatch, capsys):
    import json
    import part
    from build123d import export_step
    export_step(Box(60, 40, 8), str(tmp_path / 'p.step')); go = lambda: (part.make_part(dict(
        file=str(tmp_path / 'p.step'), pn='T-1', title='PLATE', process='cnc_mill', process_confirmed=True, model_units='mm', material='6061-T6', drawn='DG'),
        str(tmp_path / 'p.pdf')), json.load(open(tmp_path / 'p.checks.json')))[1]
    assert go()['covered_lines_unchecked'] == [] and 'covered-line' not in capsys.readouterr().out
    _raising(monkeypatch, 0, raise_all=True); monkeypatch.setenv('DRAWING_INITIALS', 'TP'); ck = go(); out = capsys.readouterr().out
    assert {x['view'] for x in ck['covered_lines_unchecked']} >= {'front', 'top', 'right', 'iso'} and all(x['sheet'] == 1 and x['lines'] and x['why'] == 'Standard_NullObject' for x in ck['covered_lines_unchecked'])
    assert ck['ok'] and 'can\'t read (Standard_NullObject)' in out and 'not checked for being behind' in out
