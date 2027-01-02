"""DRAWING-RULES 109: the drafting-practice rules a reader had to check by eye (47-50, 53, 54, 62-64, 72, 107) are tested on
every part drawing and listed under 'drafting_warnings' in <pdf>.checks.json: a warning, never a failed build. Each test
draws the fault, then the same drawing with the fault put right. Rule 19's edge-note filter also covers assembly and weldment
drawings."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
import asm  # noqa: E402
import draftcheck  # noqa: E402
import feat  # noqa: E402
import part  # noqa: E402
import sheetmetal as SM  # noqa: E402
from build123d import (Align, Axis, Box, BuildPart, BuildSketch, Cylinder, Locations, Mode, Pos, SlotCenterToCenter,  # noqa: E402
                       export_step, extrude, fillet)

MIN = (Align.CENTER, Align.CENTER, Align.MIN)


@pytest.fixture(scope='module')
def block(tmp_path_factory):
    """100 x 60 x 20: a pocket 30 x 20 x 8 deep at the right, a 6 mm hole at the left, a 1.5 mm step on the right end."""
    s = Box(100, 60, 20, align=MIN) - Pos(25, 0, 12) * Box(30, 20, 8, align=MIN) - Pos(-35, 15, 0) * Cylinder(3, 20, align=MIN)
    s -= Pos(49.25, 0, 10) * Box(1.5, 60, 10, align=MIN)
    f = str(tmp_path_factory.mktemp('b') / 'b.step')
    export_step(s, f)
    return f


def _draw(tmp_path, f, dims=(), **kw):
    spec = dict(file=f, pn='T-109', title='T', material='PA12', process='mjf', process_confirmed=True, model_units='mm', drawn='TT',
                overall=False, hole_callouts=False, ordinates=False, scale=1.0, dims=list(dims), notes=['3D MODEL DEFINES THE REST.'])
    spec.update(kw)
    part.make_part(spec, str(tmp_path / 't.pdf'))
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['ok'] is True                                  # always a warning, never a failed build
    return d['drafting_warnings']


def _kinds(ws):
    return sorted({w['problem'] for w in ws})


def test_clean_drawing_has_no_warnings(tmp_path, block):
    assert _draw(tmp_path, block, [
        ('lin', 'top', (-50, 30, 20), (-35, 15, 20), 'h', 'above'),
        ('lin', 'front', (-50, -30, 0), (50, -30, 0), 'h', 'below'),
        ('note', 'top', (-35, 15, 20), '⌀6.0 THRU', -30, 20)]) == []


def test_dimension_on_the_far_side(tmp_path, block):
    lo = lambda side: ('lin', 'top', (-50, 30, 20), (-35, 15, 20), 'h', side)
    ws = _draw(tmp_path, block, [lo('below')])
    assert _kinds(ws) == ['runs_on_edge'] and ws[0]['rule'] == '62, 107'       # it runs down the whole left edge
    free = lambda side: ('lin', 'top', (-35, 15, 20), (10, 10, 20), 'h', side)
    ws = _draw(tmp_path, block, [free('below')])
    assert _kinds(ws) == ['runs_on_edge']                    # started at the pocket's far corner, along its edge
    ws = _draw(tmp_path, block, [('lin', 'top', (-35, 15, 20), (0, 10, 20), 'h', 'below')])
    assert _kinds(ws) == ['far_side']
    assert _draw(tmp_path, block, [('lin', 'top', (-35, 15, 20), (0, 10, 20), 'h', 'above')]) == []


def test_extension_line_crosses_the_view(tmp_path, block):
    d = lambda side: ('lin', 'top', (-35, 15, 20), (25, 15, 20), 'h', side)
    ws = _draw(tmp_path, block, [d('below')])
    assert [(w['problem'], w['crossings'], w['other_side'], w['sheet'], w['view']) for w in ws] == [('ext_crosses', 4, 2, 1, 'top')]
    assert _draw(tmp_path, block, [d('above')]) == []
    assert _draw(tmp_path, block, [d('below') + ({'draft_ok': True},)]) == []
    assert _draw(tmp_path, block, [d('below')], drafting_ok=['ext_crosses']) == []
    assert _draw(tmp_path, block, [d('below')], drafting_check=False) == []


def test_near_equal_sizes_need_a_detail(tmp_path, block):
    dims = [('lin', 'front', (-50, -30, 0), (50, -30, 0), 'h', 'below'),
            ('lin', 'front', (-50, -30, 20), (48.5, -30, 20), 'h', 'above')]
    ws = _draw(tmp_path, block, dims, scale=0.5)
    assert _kinds(ws) == ['near_equal'] and ws[0]['gap_mm'] == pytest.approx(0.75, abs=0.01)
    assert _draw(tmp_path, block, dims, scale=1.0) == []                    # 1.5 mm apart at 1:1 reads fine
    det = dict(parent='front', center=(49.25, -30, 10), radius=6, scale=2, label='B', dims=[], min_pg_r=2.5)
    assert 'near_equal' not in _kinds(_draw(tmp_path, block, dims, scale=0.5, details=[det]))


def test_longer_dimension_goes_outside(tmp_path, block):
    long, short = (-50, -30, 0), (10, -30, 0)
    a = ('lin', 'front', long, (50, -30, 0), 'h', 'below'); b = ('lin', 'front', long, short, 'h', 'below')
    assert _kinds(_draw(tmp_path, block, [a, b])) == ['order']
    assert _draw(tmp_path, block, [b, a]) == []


def test_same_size_twice(tmp_path, block):
    a = ('lin', 'front', (-50, -30, 0), (50, -30, 0), 'h', 'below')
    b = ('lin', 'top', (-50, -30, 20), (50, -30, 20), 'h', 'below')
    ws = _draw(tmp_path, block, [a, b])
    assert _kinds(ws) == ['duplicate'] and 'sheet 1, front view' in ws[0]['fix']
    o = lambda vn, p, name: ('ord', vn, 'v', 'left', (-50, -30, 0), [(p, name)], {'origin_name': 'BASE'})
    ws = _draw(tmp_path, block, [o('front', (-50, -30, 20), 'TOP'), o('right', (50, -30, 20), 'TOP')])
    assert 'duplicate' in _kinds(ws)
    assert 'duplicate' not in _kinds(_draw(tmp_path, block, [o('front', (-50, -30, 20), 'TOP')]))


def test_ordinates_and_linear_on_one_sheet(tmp_path, block):
    o = ('ord', 'top', 'u', 'below', (-50, -30, 20), [((-35, 15, 20), 'HOLE CTR')], {'origin_name': 'END'})
    l_ = ('lin', 'front', (-50, -30, 0), (50, -30, 0), 'h', 'below')
    assert _kinds(_draw(tmp_path, block, [o, l_])) == ['mixed_methods']
    assert _draw(tmp_path, block, [o]) == []
    # each method on its own sheet is not a mix on one sheet
    assert 'mixed_methods' not in _kinds(_draw(tmp_path, block, [l_], extra_sheets=[dict(dims=[o])]))


def test_leader_ends_on_the_feature_it_names(tmp_path, block):
    n = lambda p, t, dx=-30, dy=30: ('note', 'top', p, t, dx, dy)
    assert _kinds(_draw(tmp_path, block, [n((-60, 35, 20), 'MARK HERE', 30, 20)])) == ['leader_off']
    assert _draw(tmp_path, block, [n((-20, 20, 20), 'MARK HERE')]) == []
    assert _kinds(_draw(tmp_path, block, [n((-20, 20, 20), '⌀6.0 THRU')])) == ['leader_wrong_size']
    assert _draw(tmp_path, block, [n((-35, 15, 20), '⌀6.0 THRU')]) == []
    assert _kinds(_draw(tmp_path, block, [n((25, 10, 20), 'POCKET FLOOR', 5, 40)])) == ['leader_not_floor']
    assert _draw(tmp_path, block, [n((25, 5, 12), 'POCKET FLOOR', 5, 45)]) == []


def test_note_text_on_the_part(tmp_path, block):
    assert _kinds(_draw(tmp_path, block, [('note', 'top', (-35, 15, 20), 'HOLE', 15, -10)])) == ['dim_on_part']


def test_snap_feature_needs_a_detail(tmp_path, block):
    n = ('note', 'top', (-20, 20, 20), 'SNAP TAB', -30, 30)
    assert _kinds(_draw(tmp_path, block, [n])) == ['snap_no_detail']
    det = dict(parent='front', center=(49.25, -30, 10), radius=6, scale=2, label='B', dims=[], min_pg_r=2.5)
    assert _draw(tmp_path, block, [n], details=[det]) == []
    n = ('note', 'top', (-20, 20, 20), '101.0 OVER THE BUMPS', 20, 30)
    assert 'over_bumps' in _kinds(_draw(tmp_path, block, [n], details=[det]))


def test_angle_text_keeps_clear(tmp_path, block):
    ang = ('ang', 'front', (50, -30, 0), (70, -30, 0), (50, -30, 20), {'r': 12, 'text': '90°'})
    # the angle's text sits at 45 deg, 17.8 mm from the corner: put a text on it, then well away from it
    got = []
    real = part.render

    def render(sheets, *a, **k):
        got.append(sheets[0]); return real(sheets, *a, **k)
    part.render = render
    try:
        assert _draw(tmp_path, block, [ang]) == []
        t = got[0].ang_texts[0]; x, y = t[1], t[2]
        assert _kinds(_draw(tmp_path, block, [ang, ('text', x + 3, y + 2, '5.0')])) == ['angle_text_close']
        assert _draw(tmp_path, block, [ang, ('text', x + 12, y + 2, '5.0')]) == []
    finally:
        part.render = real


def _slotted(tmp_path):
    with BuildPart() as bp:
        Box(80, 40, 6, align=MIN)
        with BuildSketch(bp.faces().sort_by(Axis.Z)[-1]):
            with Locations((10, 5)):
                SlotCenterToCenter(20, 8)
        extrude(amount=-6, mode=Mode.SUBTRACT)
    f = str(tmp_path / 's.step')
    export_step(bp.part, f)
    return f, bp.part


def test_slots_need_a_width_and_a_place(tmp_path):
    f, s = _slotted(tmp_path)
    sl = feat.slots(s.solid())
    assert len(sl) == 1 and sl[0]['r'] == pytest.approx(4) and sorted(e[0] for e in sl[0]['ends']) == pytest.approx([0, 20])
    assert _kinds(_draw(tmp_path, f, notes=[])) == ['no_model_note', 'slot_no_width', 'slot_not_located']
    assert _draw(tmp_path, f) == []                         # the note leaves it to the model (rule 64)
    ords = [('ord', 'top', 'u', 'below', (-40, -20, 6), [((0, 5, 6), 'SLOT CTR'), ((20, 5, 6), 'SLOT CTR 2')], {'origin_name': 'END'}),
            ('ord', 'top', 'v', 'left', (-40, -20, 6), [((0, 5, 6), 'SLOT CTR')], {'origin_name': 'EDGE'})]
    assert _kinds(_draw(tmp_path, f, ords, notes=[])) == ['no_model_note', 'slot_no_width']
    assert _draw(tmp_path, f, ords + [('note', 'top', (24, 5, 6), 'R4.0', 30, 25)], notes=[]) == []
    table = ('htable', 'top', (-40, -20, 6), [('A1', (10, 5, 6))], {'at': (300, 140), 'size_of': {'A': 'SLOT 8 X 20 CENTER TO CENTER THRU'}})
    assert _draw(tmp_path, f, [table], notes=[]) == []
    table[4]['size_of']['A'] = 'SLOT 8.0 x 28.0 THRU'      # its overall length (the owner, 2026-12-26)
    assert _kinds(_draw(tmp_path, f, [table], notes=[])) == ['slot_overall']


def test_ribs_and_open_notches_are_not_slots():
    """two U notches back to back, open at the ends: half-round ends that face away from each other."""
    s = Box(60, 20, 5) - Pos(-15, 0, 0) * Cylinder(4, 5) - Pos(-25, 0, 0) * Box(20, 8, 5) \
        - Pos(15, 0, 0) * Cylinder(4, 5) - Pos(25, 0, 0) * Box(20, 8, 5)
    assert feat.slots(s.solid()) == []


def test_inside_and_outside_radius_are_two_callouts(tmp_path, monkeypatch):
    got = []
    real = part.render
    monkeypatch.setattr(part, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    s = fillet(Box(80, 50, 10, align=MIN).edges().filter_by(Axis.Z), 5)
    s -= fillet(Box(50, 25, 10, align=MIN).edges().filter_by(Axis.Z), 5)
    f = str(tmp_path / 'r.step')
    export_step(s, f)
    _draw(tmp_path, f, process='mill', material='6061-T6', hole_callouts=True)
    t = [str(it[3]) for it in got[0].items if it[0] == 'tx']
    assert t.count('4X R5') == 2 and '8X R5' not in t and not any('SIDE' in x for x in t)      # each leader says which, no word does (rule 51)


def test_a_broken_check_is_reported_not_hidden(tmp_path, block, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError('x')
    monkeypatch.setattr(draftcheck, 'silhouette', boom)
    assert _kinds(_draw(tmp_path, block)) == ['check_failed']


# ---------- rule 19 on assembly and weldment drawings ----------
def test_assembly_notes_leave_edge_work_off(tmp_path):
    base = Box(80, 60, 4, align=MIN); top = Pos(0, 0, 4) * Box(60, 40, 10, align=MIN)
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base]), dict(item=2, qty=1, pn='P-2', desc='BLOCK', shapes=[top])]
    notes = ['BOND ITEM 2 TO ITEM 1. DEBURR ALL HOLES.', 'BREAK SHARP EDGES.', 'KEEP DRY.']
    rep = asm.make_assembly(dict(title='T', pn='T-9', items=items, units='mm', notes=notes, stage_notes={2: 'DEBURR, PRESS DOWN'},
                                 asked_for=dict(build_steps='TP'), stage_sheets=[[dict(no=1, title='SET BLOCK', base=[1], move=[(2, (0, 0, 30))], note='REMOVE ALL BURRS.')]]),
                            str(tmp_path / 'a.pdf'))
    assert rep['ok'] and rep['notes'] == ['BOND ITEM 2 TO ITEM 1.', 'KEEP DRY.']
    assert rep['notes_refused'] == ['DEBURR ALL HOLES.', 'BREAK SHARP EDGES.', 'DEBURR', 'REMOVE ALL BURRS.']
    assert [t['kept'] for t in rep['notes_trimmed']] == ['BOND ITEM 2 TO ITEM 1.', 'PRESS DOWN']


def test_weldment_notes_leave_edge_work_off(tmp_path):
    import make_sample
    spec = make_sample.wm201_spec(str(tmp_path))
    plain = list(spec.get('notes') or SM.weld_notes())
    spec['notes_add'] = ['GRIND WELDS FLUSH ON TOP. DEBURR ALL EDGES.', 'BREAK ALL EDGES .02.']
    SM.make_weldment(spec, str(tmp_path / 'w.pdf'))
    ck = json.load(open(tmp_path / 'w.checks.json'))
    assert ck['ok'] and ck['notes'] == plain + ['GRIND WELDS FLUSH ON TOP.']
    assert ck['notes_refused'] == ['DEBURR ALL EDGES.', 'BREAK ALL EDGES .02.']
