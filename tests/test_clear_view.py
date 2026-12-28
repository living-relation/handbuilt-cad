"""DRAWING-RULES 49 and 51 (the owner, 2026-12-22, on ST185-FB-109 rev M): a dimension goes only in a view where its feature
can clearly be seen; two like features lined up behind each other are dimensioned where each can be told apart; an ordinate
name says which edge is meant. The build lists every miss under 'unclear_dims' in <pdf>.checks.json (a warning)."""
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dimview  # noqa: E402


def test_name_needs_an_edge_word():
    assert dimview.name_unclear("NOTCH")
    assert dimview.name_unclear("2X SLOT")
    assert not dimview.name_unclear("NOTCH TOP")
    assert not dimview.name_unclear("SLOT CTR")
    assert not dimview.name_unclear("LIP")          # a face, not a two-edged feature
    assert not dimview.name_unclear("HOLE")
    assert not dimview.name_unclear("NOTCH", feature_words=("SLOT",))
    assert dimview.name_hint("NOTCH", "v") == "NOTCH TOP or NOTCH BOTTOM"


def test_line_along_a_dashed_line():
    dim = [("pl", np.array([[50.0, 20.0], [10.0, 20.0]]), "dim", False)]
    near = [np.array([[0.0, 19.5], [40.0, 19.5]])]           # 0.5 mm away, 30 mm of it inside the view
    cross = [np.array([[30.0, 0.0], [30.0, 40.0]])]          # crosses: only about 1.6 mm inside the zone
    box = (0.0, 0.0, 40.0, 40.0)
    assert dimview._along_dashed(dim, near, box, 0.8, 3.0) == pytest.approx(30.0, abs=0.01)
    assert dimview._along_dashed(dim, cross, box, 0.8, 3.0) < 3.0
    assert dimview._along_dashed(dim, [np.array([[0.0, 18.0], [40.0, 18.0]])], box, 0.8, 3.0) == 0.0


def _cover(tmp_path):
    """an open-bottom cover 100 x 40 x 30, wall 2, a notch up from the bottom in each end wall (right end top 20.0, left
    end top 19.4: they line up in the end view, as on ST185-FB-109), and a pocket in the back face only."""
    from build123d import Align, Box, Pos, export_step
    s = Box(100, 40, 30, align=(Align.CENTER, Align.CENTER, Align.MIN)) - Box(96, 36, 28, align=(Align.CENTER, Align.CENTER, Align.MIN))
    s -= Pos(49, 0, 0) * Box(4, 8, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
    s -= Pos(-49, 0, 0) * Box(4, 8, 19.4, align=(Align.CENTER, Align.CENTER, Align.MIN))
    s -= Pos(0, 19.5, 15) * Box(10, 1, 6)
    step = str(tmp_path / "c.step")
    export_step(s, step)
    return step


def _draw(tmp_path, step, dims, **kw):
    import part
    spec = dict(file=step, pn="T-49", title="T", material="PA12", process="machined", process_confirmed=True, drawn="TT", overall=False,
                dims=dims, **kw)
    out = str(tmp_path / "t.pdf")
    part.make_part(spec, out)
    return json.load(open(tmp_path / "t.checks.json"))


def test_unclear_dims_are_listed(tmp_path):
    step = _cover(tmp_path)
    d = _draw(tmp_path, step, [
        ('ord', 'right', 'v', 'left', (50, -20, 0), [((50, 0, 20.0), 'NOTCH')], {'origin_name': 'BOTTOM'}),
        ('ord', 'front', 'u', 'below', (-50, -20, 0), [((-5, 20, 12), 'POCKET LEFT')], {'origin_name': 'END'}),
        ('ord', 'front', 'v', 'left', (-50, -20, 0), [((-50, -20, 30), 'TOP')], {'origin_name': 'BOTTOM'}),
    ])
    got = sorted((x['view'], x['dim'], x['problem']) for x in d['unclear_dims'])
    assert got == [('front', 'POCKET LEFT', 'hidden'),
                   ('right', 'NOTCH', 'behind'), ('right', 'NOTCH', 'name_unclear')]
    b = [x for x in d['unclear_dims'] if x['problem'] == 'behind'][0]
    assert b['gap_mm'] == pytest.approx(0.6, abs=0.05) and b['depth_mm'] == pytest.approx(100.0, abs=0.5)
    assert b['sheet'] == 1 and d['ok'] is True        # a warning, never a failed build


def test_section_shows_both_notch_tops_apart(tmp_path):
    """the fix the owner asked for: each notch top in a section along the cover (an exception), named by its edge."""
    step = _cover(tmp_path)
    d = _draw(tmp_path, step, [
        ('ord', 'front', 'v', 'left', (-50, 0, 0), [((-50, 0, 19.4), 'NOTCH TOP')], {'origin_name': 'BOTTOM'}),
        ('ord', 'front', 'v', 'right', (50, 0, 0), [((50, 0, 20.0), 'NOTCH TOP')], {'origin_name': 'BOTTOM'}),
        ('ord', 'top', 'u', 'below', (-50, -20, 30), [((50, 20, 30), 'END')], {'origin_name': 'END'}),
    ], section=dict(slot='front', origin=(0, 0, 0), label='A-A'))
    assert d['unclear_dims'] == []


def test_accepted_dim_and_switch_off(tmp_path):
    step = _cover(tmp_path)
    hid = ('ord', 'front', 'u', 'below', (-50, -20, 0), [((-5, 20, 12), 'POCKET LEFT')], {'origin_name': 'END'})
    ok = hid[:6] + ({'origin_name': 'END', 'clear_ok': True},)
    assert _draw(tmp_path, step, [ok])['unclear_dims'] == []
    assert _draw(tmp_path, step, [hid], clear_view_check=False)['unclear_dims'] == []


def test_stand_in_without_rec_still_checked(tmp_path, monkeypatch):
    """a project that swaps in its own hole table or ordinates (no rec argument) still draws, and its dims are checked."""
    import partdims
    real = partdims.ords

    def ords(sh, views, dims):
        return real(sh, views, dims)
    monkeypatch.setattr(partdims, "ords", ords)
    step = _cover(tmp_path)
    d = _draw(tmp_path, step, [
        ('ord', 'front', 'u', 'below', (-50, -20, 0), [((-5, 20, 12), 'POCKET LEFT')], {'origin_name': 'END'})])
    assert [(x['dim'], x['problem']) for x in d['unclear_dims']] == [('POCKET LEFT', 'hidden')]


def _box_base(tmp_path):
    """an open box base 307 x 214 x 60, wall 3, a ledge on the outside of its front wall (top at 40) and two ribs across the
    inside, 50 and 150 mm behind the front face, whose tops (39 and 38.6) line up with the ledge but are covered by the wall."""
    from build123d import Align, Box, Pos, export_step
    m = (Align.CENTER, Align.CENTER, Align.MIN)
    s = Box(307, 214, 60, align=m) - Pos(0, 0, 3) * Box(301, 208, 60, align=m)
    s += Pos(0, -108, 0) * Box(100, 4, 40, align=m)
    s += Pos(0, -57, 0) * Box(301, 4, 39, align=m)
    s += Pos(0, 43, 0) * Box(301, 4, 38.6, align=m)
    step = str(tmp_path / "b.step")
    export_step(s, step)
    return step


def test_edges_covered_by_solid_do_not_count(tmp_path):
    """an edge the view does not print can't be read as the measured one (ST185-FB-101, 2026-12-27: no ordinate on the side of
    a box base could pass); the same edge drawn dashed still counts."""
    step = _box_base(tmp_path)
    dims = [('ord', 'front', 'v', 'left', (-153.5, -107, 0), [((-50, -110, 40), 'LEDGE TOP')], {'origin_name': 'BOTTOM'})]
    assert _draw(tmp_path, step, dims)['unclear_dims'] == []
    d = _draw(tmp_path, step, dims, view_mode='hidden lines visible')['unclear_dims']
    assert 'behind' in [x['problem'] for x in d]
