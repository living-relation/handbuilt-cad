"""The owner's 2026-12-22 markup of the HB-101 sample: no edge notes for what is not modeled, modeled chamfers dimensioned
(or one approved break-all-edges note), a radius leader only on an arc that is drawn, one dimension method (ordinates
only, x ordinates along the bottom), inch values to the model's own decimals, and the BOM on top of the
title block, away from the rev log (DRAWING-RULES 19, 50, 50a, 54, 102a)."""
import json
import math
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import asm  # noqa: E402
import dwg  # noqa: E402
import part  # noqa: E402
from build123d import (Axis, Box, BuildPart, Cylinder, GridLocations, Hole, Location, Locations, Pos, chamfer,  # noqa: E402
                       export_step, fillet, import_step)


@pytest.fixture
def capture(monkeypatch):
    got = []
    for mod in (part, asm):
        real = mod.render

        def render(sheets, *a, _real=real, **k):
            got.extend(sheets)
            return _real(sheets, *a, **k)
        monkeypatch.setattr(mod, 'render', render)
    return got


def _texts(sh):
    return [str(it[3]) for it in sh.items if it[0] == 'tx']


def _bracket(tmp_path):
    """the HB-101 sample: a base with R8 corners, four holes, a square upright on its left end that covers the two left
    corners from above, and a bore through the upright."""
    with BuildPart() as bp:
        Box(100, 60, 12)
        fillet(bp.edges().filter_by(Axis.Z), 8)
        with Locations((0, 0, 6)):
            with GridLocations(70, 36, 2, 2):
                Hole(4)
        with Locations((-50 + 6, 0, 6 + 25)):
            Box(12, 60, 50)
    s = bp.part - Cylinder(8, 20, rotation=(0, 90, 0)).moved(Location((-44, 0, 38)))
    f = str(tmp_path / 'HB-101.step')
    export_step(s, f)
    return f


def _chamfered(tmp_path):
    p = chamfer(Box(60, 30, 10).edges().filter_by(Axis.Z), 1.0)
    f = str(tmp_path / 'ch.step')
    export_step(p, f)
    return f


def _spec(f, **kw):
    d = dict(file=f, pn='HB-101', title='HB-101 MOTOR BRACKET', material='6061-T6 ALUMINUM', process='mill',
             process_confirmed=True, model_units='in')
    d.update(kw)
    return d


def test_edge_notes_are_never_added(tmp_path, capture):
    notes = ['BREAK SHARP EDGES ONLY WHERE MODELED.', 'DEBURR ALL HOLES.', 'ANODIZE CLEAR.']
    part.make_part(_spec(_bracket(tmp_path), notes=notes), str(tmp_path / 'a.pdf'))
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['notes_refused'] == notes[:2]
    t = ' '.join(_texts(capture[0]))
    assert 'ANODIZE CLEAR.' in t and 'DEBURR' not in t and 'SHARP' not in t
    # a break-all-edges answer with no modeled chamfer is refused too
    part.make_part(_spec(_bracket(tmp_path), break_edges='BREAK ALL EDGES .02'), str(tmp_path / 'b.pdf'))
    assert json.load(open(tmp_path / 'b.checks.json'))['notes_refused'] == ['BREAK ALL EDGES .02']


def test_only_the_edge_sentence_leaves_a_note(tmp_path, capture):
    """The owner's 2026-12-22 report: FB-114's note lost 'DO NOT REMOVE THE TIN' with its deburr sentence. Only the
    sentence or step that names the edge work is left off; every other instruction stays, in the user's words."""
    note = 'SAW TO LENGTH, DRILL. DEBURR EVERY HOLE AND EDGE. DO NOT REMOVE THE TIN.'
    part.make_part(_spec(_bracket(tmp_path), notes=[note, 'ANODIZE CLEAR.']), str(tmp_path / 'a.pdf'))
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['notes_refused'] == ['DEBURR EVERY HOLE AND EDGE.']
    assert ck['notes_trimmed'] == [dict(note=note, left_off=['DEBURR EVERY HOLE AND EDGE.'],
                                        kept='SAW TO LENGTH, DRILL. DO NOT REMOVE THE TIN.')]
    t = ' '.join(_texts(capture[0]))
    assert 'DO NOT REMOVE' in t and 'SAW TO LENGTH, DRILL.' in t and 'DEBURR' not in t and 'ANODIZE CLEAR.' in t


@pytest.mark.parametrize('note,kept,off', [
    ('SAW TO LENGTH, DEBURR, DRILL.', 'SAW TO LENGTH, DRILL.', ['DEBURR']),
    ('DEBURR AND PAINT BLACK.', 'PAINT BLACK.', ['DEBURR']),
    ('PAINT BLACK AND DEBURR.', 'PAINT BLACK.', ['DEBURR.']),
    ('BREAK EDGES .02 MAX. DO NOT REMOVE THE TIN.', 'DO NOT REMOVE THE TIN.', ['BREAK EDGES .02 MAX.']),
    ('BREAK EDGES .02 MAX. TYP.', '', ['BREAK EDGES .02 MAX. TYP.']),           # a tail stays with its step
    ('BREAK ALL EDGES, .010 MAX', '', ['BREAK ALL EDGES, .010 MAX']),
    ('BREAK ALL EDGES R.5 TYP. ALL HOLES THRU.', 'ALL HOLES THRU.', ['BREAK ALL EDGES R.5 TYP.']),
    ('REMOVE ALL BURRS; MASK THREADS', 'MASK THREADS', ['REMOVE ALL BURRS;']),
    ('DEBURR\nDO NOT REMOVE THE TIN', 'DO NOT REMOVE THE TIN', ['DEBURR']),
    ('1. DEBURR. 2. PAINT', '2. PAINT', ['1. DEBURR.']),
    ('BREAK THE SEAL. CLEAN EDGES.', 'BREAK THE SEAL. CLEAN EDGES.', []),     # no sentence is edge work on its own
    ('DEBURR EVERY HOLE AND EDGE.', '', ['DEBURR EVERY HOLE AND EDGE.']),     # AND EDGE is not a new step
])
def test_trim_edge_note(note, kept, off):
    assert part.trim_edge_note(note) == (kept, off)


def test_modeled_chamfers_are_dimensioned_or_one_approved_note(tmp_path, capture):
    f = _chamfered(tmp_path)
    part.make_part(_spec(f, pn='T-1', title='T-1 PLATE'), str(tmp_path / 'a.pdf'))
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['chamfers'] and ck['chamfers'][0]['view'] == 'top' and ck['chamfers'][0]['count'] == 4
    assert '4X 0.04 X 45°' in _texts(capture[0])
    capture.clear()
    part.make_part(_spec(f, pn='T-1', title='T-1 PLATE', break_edges='BREAK ALL EDGES .04 X 45°'), str(tmp_path / 'b.pdf'))
    t = _texts(capture[0])
    assert not any('X 45°' in x and x.startswith('4X') for x in t)
    assert any('BREAK ALL EDGES .04 X 45°' in x for x in t)


def _calls(sh, word):
    """{view the leader lands in: callout} for the callouts with this word, on one sheet"""
    out = {}
    for it in sh.items:
        if it[0] == 'tx' and word in str(it[3]):
            near = min(sh.anch['view'].items(), key=lambda kv: math.hypot(it[1] - kv[1].cx, it[2] - kv[1].cy) if kv[0] != 'iso' else 1e9)
            out[near[0]] = str(it[3])
    return out


def test_a_radius_count_goes_in_the_view_that_shows_them_all(tmp_path, capture):
    """the owner, 2026-12-26: "Anytime you use a 2x or 3x on a dimension call out, everything that it's calling out has to be
    visible in that view normal to the screen. You can't do it for things that can't be seen in that view." The two left
    corners are under the square upright, so the top view shows two of four; the view from below shows all four."""
    part.make_part(_spec(_bracket(tmp_path)), str(tmp_path / 'a.pdf'))
    assert [_calls(sh, 'R0.31') for sh in capture] == [{}, {'bottom': '4X R0.31'}]      # 1:5 would fit it on sheet 1, too small to read
    assert json.load(open(tmp_path / 'a.checks.json'))['radii_not_shown'] == []


def test_radii_no_one_view_shows_are_counted_once_each_in_their_own_view(tmp_path, capture):
    b = import_step(_bracket(tmp_path)) + Pos(44, 0, -12) * Box(12, 60, 12)          # a square foot under the two right corners
    f = str(tmp_path / 'HB-102.step'); export_step(b, f)
    part.make_part(_spec(f, pn='HB-102'), str(tmp_path / 'a.pdf'))
    assert [_calls(sh, 'R0.31') for sh in capture] == [{'top': '2X R0.31'}, {'bottom': '2X R0.31'}]
    assert json.load(open(tmp_path / 'a.checks.json'))['radii_not_shown'] == []


def test_a_chamfer_count_goes_in_the_view_that_shows_them_all(tmp_path, capture):
    with BuildPart() as bp:
        Box(100, 60, 12)
        chamfer(bp.edges().filter_by(Axis.Z), 3)
        with Locations((-44, 0, 31)):
            Box(12, 60, 50)
    f = str(tmp_path / 'HB-103.step'); export_step(bp.part, f)
    part.make_part(_spec(f, pn='HB-103'), str(tmp_path / 'a.pdf'))
    assert [_calls(sh, 'X 45°') for sh in capture] == [{}, {'bottom': '4X 0.12 X 45°'}]
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert not [w for w in ck['drafting_warnings'] if w['problem'] == 'chamfer_not_shown']


def test_one_dimension_method_ordinates_along_the_bottom(tmp_path, capture):
    spec = _spec(_bracket(tmp_path), dims=[('lin', 'front', (-50, -30, 0), (-38, -30, 0), 'h', 'below')])
    part.make_part(spec, str(tmp_path / 'a.pdf'))
    sh = capture[0]
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['dims_made_ordinate'] and ck['dims_made_ordinate'][0]['view'] == 'front'
    t = _texts(sh)
    # no linear overall dims: the sizes are ordinate values, 2 places in inches
    for v in ('3.94', '2.44', '2.36', '0.47'):
        assert v in t, v
    assert '3.937' not in t and '0.472' not in t
    # the width's ordinate value sits under the front view (x ordinates along the bottom)
    fv = sh.anch['view']['front']
    xs = [it for it in sh.items if it[0] == 'tx' and str(it[3]) == '3.94']
    assert xs and all(_pos(it)[1] < fv.bbox()[1] for it in xs)


def _pos(it):
    return it[1], it[2]


def test_a_metric_part_on_an_inch_sheet_keeps_its_row(tmp_path, capture):
    """rule 50a: whole mm sizes print 2 places in inches, never more to look exact."""
    part.make_part(_spec(_bracket(tmp_path)), str(tmp_path / 'a.pdf'))
    t = _texts(capture[0])
    assert '4X ⌀0.31 THRU' in t and '⌀0.63 THRU' in t and '1.18' in t and '1.181' not in t


def test_bom_sits_on_the_title_block_away_from_the_rev_log(tmp_path, capture):
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    cover = Box(80, 60, 20).moved(Location((0, 0, 14)))
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base], primary=True),
             dict(item=2, qty=1, pn='P-2', desc='COVER', shapes=[cover], primary=True),
             dict(item=3, qty=4, pn='LBL-3', desc='LABEL')]
    rep = asm.make_assembly(dict(title='T', pn='T-9', items=items, exploded=dict(move=[(2, (0, 0, 40))])), str(tmp_path / 't.pdf'))
    assert rep['layout_overlaps'] == []
    sh = capture[0]
    rows = sh.anch['bom']
    tb = dwg.title_block_rect()
    base_y = min(r[1] for r in rows.values())
    assert base_y >= tb[3] and base_y < tb[3] + 20          # right on top of the title block
    assert rows[1][1] < rows[2][1] < rows[3][1]              # item 1 at the bottom, growing up (DRAWING-RULES 102a)
    rl = dwg.revlog_rect(None)
    assert max(r[3] for r in rows.values()) <= rl[1] - asm.BOM_REV_ROOM


def test_a_step_with_no_ordinate_is_listed(tmp_path):
    """DRAWING-RULES 50b: the base plate's top face and the upright's inner face are drawn but nothing sizes them, so
    both are listed; the overall ends are not. Giving each a dimension (or sizes_ok) clears the list."""
    f = _bracket(tmp_path)
    part.make_part(_spec(f), str(tmp_path / 'a.pdf'))
    miss = json.load(open(tmp_path / 'a.checks.json'))['sizes_missing']
    assert sorted((m['axis'], m['position_mm']) for m in miss) == [('X', -38.0), ('Z', 12.0)]
    assert miss[1]['from_low_side'] == '0.47'
    dims = [('lin', 'front', (-50, -30, 0), (-38, -30, 0), 'h', 'below'),
            ('lin', 'front', (50, -30, 0), (50, -30, 12), 'v', 'left')]
    part.make_part(_spec(f, dims=dims), str(tmp_path / 'b.pdf'))
    assert json.load(open(tmp_path / 'b.checks.json'))['sizes_missing'] == []
    part.make_part(_spec(f, sizes_ok=[('X', -38), ('Z', 12)]), str(tmp_path / 'c.pdf'))
    assert json.load(open(tmp_path / 'c.checks.json'))['sizes_missing'] == []
    part.make_part(_spec(f, ordinates=False), str(tmp_path / 'd.pdf'))   # not an ordinate drawing: no check
    assert json.load(open(tmp_path / 'd.checks.json'))['sizes_missing'] == []


def test_assembly_views_carry_no_caption(tmp_path, capture):
    """DRAWING-RULES 44 on assemblies (the owner, 2026-12-22: "the view labeling isn't needed"): no caption under the
    front / top / right group, the trimetric or the exploded view; a label the spec types itself is still printed."""
    base = Box(120, 80, 8).moved(Location((0, 0, 4)))
    cover = Box(120, 80, 30).moved(Location((0, 0, 23)))
    items = [dict(item=1, qty=1, pn='HB-201', desc='BASE PLATE', shapes=[base], primary=True, mat='6061-T6'),
             dict(item=2, qty=1, pn='HB-202', desc='COVER', shapes=[cover], primary=True, mat='PA12')]
    spec = dict(pn='HB-200', title='SENSOR ENCLOSURE', units='in', items=items, exploded=dict(move=[(2, (0, 0, 30))]))
    asm.make_assembly(spec, str(tmp_path / 'a.pdf'))
    t = _texts(capture[0])
    assert not any('VIEW' in x for x in t) and not any(x.startswith('SCALE ') for x in t)
    del capture[:]
    spec['exploded'] = dict(label='COVER LIFTED', move=[(2, (0, 0, 30))])
    asm.make_assembly(spec, str(tmp_path / 'b.pdf'))
    assert 'COVER LIFTED' in _texts(capture[0])
