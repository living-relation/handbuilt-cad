"""Dimension style and balloon order (the owner's markup, 2026-12-22): the value sits in a broken dimension line
(DRAWING-RULES 62), extension lines start 1.0 mm from the real edge and end 1.0 mm past the arrow (62), overall
dimensions take the side whose extension lines stay out of the part (62), and the assembled trimetric gets balloons
only for what no other view can show (26)."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402


def _dim_lines(sh):
    return [it[1] for it in sh.items if it[0] == 'pl' and it[2] == 'dim']


def test_level_dimension_value_sits_in_a_broken_line():
    sh = dwg.Sheet()
    dwg.dim_lin(sh, (100, 100), (160, 100), 'h', 90, '60.0')
    t = [it for it in sh.items if it[0] == 'tx'][0]
    assert (t[1], t[2], t[5], t[6]) == (130, 90, 'center', 'center')   # centred on the line, both ways
    on = [p for p in _dim_lines(sh) if np.allclose(p[:, 1], 90)]
    assert len(on) == 2                                              # two pieces, the value between them
    tw = dwg._tw('60.0', dwg.TH)
    left, right = sorted(on, key=lambda p: p[:, 0].min())
    assert left[:, 0].max() == pytest.approx(130 - tw / 2 - dwg.TEXT_GAP)
    assert right[:, 0].min() == pytest.approx(130 + tw / 2 + dwg.TEXT_GAP)


def test_upright_dimension_breaks_round_a_tolerance_block():
    sh = dwg.Sheet()
    txt = '2.50\n+.01/-.00'
    dwg.dim_lin(sh, (100, 100), (100, 160), 'v', 90, txt)
    on = sorted([p for p in _dim_lines(sh) if np.allclose(p[:, 0], 90)], key=lambda p: p[:, 1].min())
    assert len(on) == 2
    _, th = dwg.dim_text_box(txt)
    assert on[1][:, 1].min() - on[0][:, 1].max() == pytest.approx(th + 2 * dwg.TEXT_GAP)


def test_short_dimension_puts_the_value_outside():
    sh = dwg.Sheet()
    dwg.dim_lin(sh, (100, 100), (106, 100), 'h', 90, '0.236')
    t = [it for it in sh.items if it[0] == 'tx'][0]
    assert t[1] > 106 and t[5] == 'left'


def test_value_stays_between_the_extension_lines_when_only_the_arrows_do_not_fit():
    """the owner, 2027-01-02: "Dim centered between extension lines."""
    for draw in (lambda sh: dwg.dim_lin(sh, (100, 100), (114, 100), 'h', 90, '(70)'), lambda sh: dwg.dim_aligned(sh, (100, 100), (114, 100), (0, -10), '(70)')):
        sh = dwg.Sheet(); draw(sh); t = [it for it in sh.items if it[0] == 'tx'][0]
        assert (t[1], t[2], t[5]) == (107, 90, 'center')
        on = [p for p in _dim_lines(sh) if np.allclose(p[:, 1], 90)]
        assert len(on) == 2 and all(p[:, 0].max() <= 100 or p[:, 0].min() >= 114 for p in on)      # no line through the value


def test_extension_lines_one_mm_from_the_edge_and_past_the_arrow():
    sh = dwg.Sheet()
    dwg.dim_lin(sh, (100, 100), (160, 104), 'h', 90, '60.0')
    ext = [p for p in _dim_lines(sh) if np.allclose(p[:, 0], p[0, 0]) and p[0, 0] in (100, 160)]
    a = [p for p in ext if p[0, 0] == 100][0]
    b = [p for p in ext if p[0, 0] == 160][0]
    assert a[:, 1].max() == pytest.approx(100 - dwg.EXT_GAP) and a[:, 1].min() == pytest.approx(90 - dwg.EXT_OVER)
    assert b[:, 1].max() == pytest.approx(104 - dwg.EXT_GAP)


def _tee():
    from build123d import Box, Location
    return Box(120, 40, 15).moved(Location((0, 0, 52.5))) + Box(30, 40, 45).moved(Location((0, 0, 22.5)))


def test_overall_width_of_a_tee_goes_above_from_the_real_edges():
    """wide top, narrow base: the width's extension lines would run down beside the base, so it goes above; both start
    1.0 mm from drawn lines (the flange's top corners), not from the box corner."""
    v = dwg.View(_tee(), 'front', 1.0).place(200, 150)
    sh = dwg.Sheet(); v.draw(sh)
    x0, y0, x1, y1 = v.bbox()
    at = lambda sd, pr: {'below': y0 - 9, 'above': y1 + 9}[sd]
    rep = []
    assert dwg.overall_dim(sh, v, 'h', '120', ('below', 'above'), at, rep) == 'above'
    assert rep == []
    ext = [p for p in _dim_lines(sh) if np.allclose(p[:, 0], p[0, 0])]
    assert {round(p[0, 0], 3) for p in ext} == {round(x0, 3), round(x1, 3)}
    for p in ext:
        assert p[:, 1].min() == pytest.approx(y1 + dwg.EXT_GAP) and p[:, 1].max() == pytest.approx(y1 + 9 + dwg.EXT_OVER)


def test_a_plain_block_keeps_todays_side():
    from build123d import Box
    v = dwg.View(Box(60, 30, 20), 'front', 1.0).place(200, 150)
    sh = dwg.Sheet(); v.draw(sh)
    x0, y0, x1, y1 = v.bbox()
    at = lambda sd, pr: {'below': y0 - 9, 'above': y1 + 9, 'left': x0 - 9, 'right': x1 + 9}[sd]
    assert dwg.overall_dim(sh, v, 'h', '60', ('below', 'above'), at) == 'below'
    assert dwg.overall_dim(sh, v, 'v', '20', ('left', 'right'), at) == 'left'


def _cross():
    """arms wider than its foot: the width's extension lines run down past the foot, where the height's start."""
    from build123d import Box
    v = dwg.View(Box(114, 30, 60) + Box(60, 30, 200), 'front', .5).place(200, 150); sh = dwg.Sheet(); v.draw(sh); x0, y0, x1, y1 = v.bbox()
    return v, sh, lambda sd, pr: {'below': y0 - 9, 'above': y1 + 9, 'left': x0 - 9, 'right': x1 + 9}[sd]


def test_two_extension_lines_may_cross():
    """reported by another project: 114.0 against (297.3), a warning about nothing."""
    v, sh, at = _cross(); rep = []
    assert dwg.overall_dim(sh, v, 'h', '(114.0)', ('below', 'above'), at, rep) == 'below'
    p = [v.edge_point('v', e, 'left') for e in ('min', 'max')]
    n, ext, _ = dwg.ext_lines_score(sh, v, *p, 'v', at('left', True))
    assert (n, ext) == (0, 1)                                       # they do cross, once
    assert dwg.overall_dim(sh, v, 'v', '(200.0)', ('left', 'right'), at, rep) == 'left' and rep == []


@pytest.mark.parametrize('what', ['dimension line', 'line of the part'])
def test_an_extension_line_over_anything_else_is_still_a_warning(what):
    v, sh, at = _cross(); x0, y0, x1, _ = v.bbox(); rep = []
    if what == 'dimension line':
        for x in (x0 - 4, x1 + 4):
            dwg.dim_lin(sh, (200, y0 - 10), (200, y0 + 50), 'v', x, '60.0', ext_gap=30)
    else:
        for x in (x0 - 4, x1 + 4):
            sh.line((x, y0 - 10), (x, y0 + 10), 'vis')
    dwg.overall_dim(sh, v, 'v', '(200.0)', ('left', 'right'), at, rep)
    assert [(r['dim'], r['crossings']) for r in rep] == [('(200.0)', 1)]


def test_edge_point_is_the_nearest_drawn_point():
    v = dwg.View(_tee(), 'front', 1.0).place(200, 150)
    x0, y0, x1, y1 = v.bbox()
    p = v.edge_point('h', 'min', 'below')
    assert p[0] == pytest.approx(x0) and p[1] == pytest.approx(y1 - 15)   # the flange's lower left corner
    q = v.edge_point('v', 'min', 'left')
    assert q[1] == pytest.approx(y0) and q[0] == pytest.approx(200 - 15)  # the stem's lower left corner


@pytest.fixture
def captured(monkeypatch):
    import asm
    got = {}
    real = asm.render

    def keep(sheets, *a, **k):
        got['sheets'] = sheets
        return real(sheets, *a, **k)
    monkeypatch.setattr(asm, 'render', keep)
    return got


def _enclosure():
    from build123d import Box, Cylinder, Location
    base = Box(120, 80, 8).moved(Location((0, 0, 4)))
    cover = Box(120, 80, 30).moved(Location((0, 0, 23))) - Box(110, 70, 28).moved(Location((0, 0, 22)))
    scr = [Cylinder(2, 12).moved(Location((x, y, 40))) for x in (-52, 52) for y in (-32, 32)]
    return [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base], primary=True),
            dict(item=2, qty=1, pn='P-2', desc='COVER', shapes=[cover], primary=True),
            dict(item=3, qty=4, pn='SSH-M4-0.7 x 12 ZN', desc='SCREW', shapes=scr)]


def _views(rep):
    return {v['view']: v['placed'] for v in rep['balloon_views']}


def test_no_balloons_on_the_assembled_view_with_an_exploded_view(tmp_path, captured):
    import asm
    spec = dict(title='T', pn='T-1', items=_enclosure(), exploded=dict(move=[(3, (0, 0, 40)), (2, (0, 0, 25))]))
    rep = asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    assert rep['not_ballooned'] == [] and rep['ok'] is True and rep['layout_overlaps'] == []
    assert 'TRIMETRIC VIEW' not in _views(rep) and _views(rep)['EXPLODED VIEW'] == 3


def test_iso_balloons_by_hand_still_wins(tmp_path, captured):
    import asm
    spec = dict(title='T', pn='T-2', items=_enclosure(), iso_balloons=dict(assembled=[1, 2]),
                exploded=dict(move=[(3, (0, 0, 40))]))
    rep = asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    assert _views(rep)['TRIMETRIC VIEW'] == 2 and _views(rep)['EXPLODED VIEW'] == 1 and rep['not_ballooned'] == []
