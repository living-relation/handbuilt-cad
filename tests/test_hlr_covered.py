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
