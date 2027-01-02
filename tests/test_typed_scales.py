"""Scales for an assembly of any size, and a scale typed by a person (the owner, 2026-12-26: "we need enough scale sizes to allow
Giant or Assemblies of any size to be able to be displayed we also need the ability to allow users to enter manual scales as
needed"; DRAWING-RULES 44a, 44b)."""
import copy
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Align, Box, Cylinder, Pos, export_step  # noqa: E402
import asm  # noqa: E402
import dwg  # noqa: E402
import gate  # noqa: E402
import part  # noqa: E402
import scales  # noqa: E402

UP = (Align.CENTER, Align.CENTER, Align.MIN)


# ---- the list
def test_the_list_never_ends_and_keeps_its_steps():
    assert [scales.scale_str(scales.pick_scale(1 / d)) for d in (200, 201, 700, 5001, 10000, 10001, 20001, 60000, 10 ** 7)] == [
        '1:200', '1:500', '1:1000', '1:10000', '1:10000', '1:20000', '1:50000', '1:100000', '1:10000000']


def test_only_iso_5455_scales_are_picked():
    """the steps between (1:2.5, 1:3, 1:4) are for exceptional cases in ISO 5455, so only a person types them (DRAWING-RULES 44a)."""
    old = [10, 5, 2, 1, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01, 0.005]
    for room in (12, 9.9, 1.49, .7, .34, .21, .19, .07, .0101, .005):
        assert scales.pick_scale(room) == next(s for s in old if s <= room + 1e-9)


def test_no_room_does_not_hang():
    assert scales.pick_scale(0) == scales.pick_scale(-3) == scales.STD_SCALES[-1]


# ---- reading what was typed
@pytest.mark.parametrize('typed, number, prints', [('1:12', 1 / 12, '1:12'), ('3:4', .75, '3:4'), ('2:4', .5, '2:4'), ('1/12', 1 / 12, '1:12'),
                                                   (' 1 : 12.5 ', .08, '1:12.5'), ('7:1', 7, '7:1'), ('1:1234567', 1 / 1234567, '1:1234567')])
def test_a_typed_ratio_prints_as_typed(typed, number, prints):
    s = scales.read(typed)
    assert float(s) == pytest.approx(number) and scales.scale_str(s) == prints and scales.scale_str(copy.deepcopy(s)) == prints
    dwg.frame(sh := dwg.Sheet(), dict(title='T', pn='P', drawn='DG', scale=scales.scale_str(s)), 1, 1)
    assert next(c[2] for c in sh.cells if c[0] == 'SCALE').replace('\n', '') == prints


@pytest.mark.parametrize('bad', ['AS SHOWN', 'one to two', '0:5', '1:0', '12', '', '-1:2', 0, -2, True])
def test_a_typing_mistake_stops_the_drawing(bad):
    for spec in (dict(scale=bad), dict(iso_scale=bad), dict(aux_scale={'A': bad}), dict(details=[dict(label='B', scale=bad)]), dict(extra_sheets=[dict(scale=bad)]),
                 dict(stage_sheets=[[dict(no=1, scale=bad)]]), dict(exploded=dict(scale=bad)), dict(label_views=[dict(scale=bad)]), dict(sheet_metal=dict(flat_scale=bad))):
        with pytest.raises(ValueError, match='type it as a ratio'):
            scales.load(spec)


def test_a_number_and_a_blank_stay_as_they_were():
    spec = dict(scale=.5, iso_scale=None, details=[dict(label='A', scale=4)])
    assert scales.load(copy.deepcopy(spec)) == spec


# ---- assemblies
def _ship(L, **kw):
    k = L / 1000; box = lambda x, y, z, a, c: Pos(a * k, 0, c * k) * Box(x * k, y * k, z * k, align=UP)
    items = [dict(item=1, qty=1, pn='G-1', desc='DECK', mat='STEEL', shapes=[box(1000, 300, 40, 0, 0)]),
             dict(item=2, qty=1, pn='G-2', desc='HOUSE', mat='STEEL', shapes=[box(200, 240, 120, -350, 40)]),
             dict(item=3, qty=1, pn='G-3', desc='TANK', mat='STEEL', shapes=[Pos(300 * k, 0, 40 * k) * Cylinder(80 * k, 90 * k, align=UP)])]
    up = lambda i: (i, (0, 0, 150 * k))
    return dict(dict(title='SHIP', pn='G-100', units='mm', items=items, exploded=dict(move=[up(2), up(3)]),
                     asked_for=dict(build_steps='TP'), stage_sheets=[[dict(no=1, title='SET THE HOUSE', base=[1], move=[up(2)]), dict(no=2, title='SET THE TANK', base=[1, 2], move=[up(3)])]]), **kw)


def _make(tmp_path, monkeypatch, spec):
    got = []; real = asm.render
    monkeypatch.setattr(asm, 'render', lambda sheets, *a, **k: (got.extend(sheets), real(sheets, *a, **k))[1])
    return asm.make_assembly(spec, str(tmp_path / 'a.pdf')), got


def _box(sh):
    return next(c[2] for c in sh.cells if c[0] == 'SCALE')


def _texts(sh):
    return [str(it[3]) for it in sh.items if it[0] == 'tx']


@pytest.mark.parametrize('L', [60e3, 400e3, 30e6])
def test_an_assembly_of_any_size_gets_a_drawing(tmp_path, monkeypatch, L):
    ck, sheets = _make(tmp_path, monkeypatch, _ship(L))
    d = [int(_box(sh).split(':')[1]) for sh in sheets]
    assert ck['ok'] and ck['layout_overlaps'] == [] and ck['not_ballooned'] == [] and ck['typed_scales'] == []
    assert all(x > 200 and str(x).rstrip('0') in ('1', '2', '5') for x in d)
    assert sheets[0].anch['view']['front'].w > 25                       # a view you can read, not a speck


def test_a_typed_sheet_scale_is_drawn_and_printed(tmp_path, monkeypatch):
    ck, sheets = _make(tmp_path, monkeypatch, _ship(4000, scale='1:45', iso_scale='1:48', step_scale='1:70', exploded=dict(move=[(2, (0, 0, 600)), (3, (0, 0, 600))], scale='1:60')))
    V = sheets[0].anch['view']
    assert _box(sheets[0]) == '1:45' and V['front'].w == pytest.approx(4000 / 45) and V['top'].scale == V['right'].scale == V['front'].scale
    assert V['iso'].scale == pytest.approx(1 / 48) and {'SCALE 1:48', 'SCALE 1:60'} <= set(_texts(sheets[0]))       # a view that differs says so
    assert _box(sheets[1]) == '1:70' and ck['typed_scale_problems'] == []
    assert [(r['sheet'], r['view'], r['scale']) for r in ck['typed_scales']] == [
        (1, 'SHEET', '1:45'), (1, 'TRIMETRIC', '1:48'), (1, 'EXPLODED VIEW', '1:60'), (2, 'STEP 1', '1:70'), (2, 'STEP 2', '1:70')]


def test_one_step_at_a_typed_scale(tmp_path, monkeypatch):
    spec = _ship(4000); spec['stage_sheets'][0][1]['scale'] = '1:80'
    ck, sheets = _make(tmp_path, monkeypatch, spec)
    assert [t for t in _texts(sheets[1]) if 'SCALE ' in t] == ['SCALE 1:80'] and _box(sheets[1]) != '1:80'


def test_the_same_scale_written_another_way_needs_no_label(tmp_path, monkeypatch):
    spec = _ship(4000, step_scale='1:80'); spec['stage_sheets'][0][1]['scale'] = '2:160'
    _, sheets = _make(tmp_path, monkeypatch, spec)
    assert not any('SCALE ' in t for t in _texts(sheets[1]))


def test_a_typed_scale_that_is_too_large_is_never_swapped(tmp_path, monkeypatch):
    with pytest.raises(dwg.LayoutOverlap, match=r'SHEET at the typed scale 1:12 does not fit.*there is room for 1:(\d+)') as e:
        _make(tmp_path, monkeypatch, _ship(4000, scale='1:12'))
    room = str(e.value).split('SHEET at')[1].split('room for ')[1].split('.')[0]
    ck, _ = _make(tmp_path, monkeypatch, _ship(4000, scale=room))       # the scale it names does fit
    assert not [p for p in ck['typed_scale_problems'] if 'SHEET' in p['problem']]


def test_sizes_that_run_off_the_sheet_name_the_typed_scale(tmp_path, monkeypatch):
    with pytest.raises(dwg.LayoutOverlap, match='SHEET at the typed scale 1:28 does not fit: it runs into the border with its sizes; there is room for 1:'):
        _make(tmp_path, monkeypatch, _ship(4000, scale='1:28'))


def test_a_view_over_its_neighbour_holds_the_drawing(tmp_path, monkeypatch):
    ck, _ = _make(tmp_path, monkeypatch, _ship(4000, iso_scale='1:14'))
    p = ck['typed_scale_problems']
    assert len(p) == 1 and p[0]['problem'].startswith('TRIMETRIC at the typed scale 1:14 does not fit') and p[0]['room_for'].startswith('1:')
    assert any(i['rule'] == '44b' for i in ck['open_items']) and not ck['ready']


# ---- parts, sheet metal, weldments
def _plate(tmp_path, k=1.0):
    p = Box(120 * k, 70 * k, 16 * k, align=UP) - Pos(20 * k, 0, 0) * Cylinder(4 * k, 16 * k, align=UP)
    f = str(tmp_path / 'p.step'); export_step(p, f)
    return f


def _part(tmp_path, monkeypatch, k=1.0, **kw):
    got = []; real = part.render
    monkeypatch.setattr(part, 'render', lambda sheets, *a, **q: (got.extend(sheets), real(sheets, *a, **q))[1])
    spec = dict(dict(file=_plate(tmp_path, k), pn='P-1', title='PLATE', material='6061-T6', process='milled', process_confirmed=True, units='mm'), **kw)
    part.make_part(spec, str(tmp_path / 'p.pdf'))
    return spec['_checks'], got


def test_a_part_at_a_typed_scale_with_a_view_at_another(tmp_path, monkeypatch):
    ck, sheets = _part(tmp_path, monkeypatch, scale='3:4', iso_scale='1:3', extra_sheets=[dict(views=['front', 'top', 'right'], hide_views=['right'], scale='7:8')],
                       details=[dict(parent='front', center=(20, 0, 16), radius=6, scale='7:2', label='B')])
    assert [_box(s) for s in sheets] == ['3:4', '7:8'] and sheets[0].anch['view']['front'].w == pytest.approx(90)
    assert 'SCALE 1:3' in _texts(sheets[0]) and any('B (7:2)' in t for t in _texts(sheets[0]))
    assert ck['typed_scale_problems'] == [] and len(ck['typed_scales']) == 4


def test_a_typed_detail_scale_is_kept_where_a_number_is_lowered(tmp_path, monkeypatch):
    det = lambda s: [dict(parent='front', center=(20, 0, 16), radius=2, scale=s, label='B')]
    ck, _ = _part(tmp_path, monkeypatch, scale=.5, details=det('8:1'))
    assert ck['detail_scale_changed'] == [] and ck['typed_scales'][0]['scale'] == '8:1'
    ck, _ = _part(tmp_path, monkeypatch, scale=.5, details=det(8))
    assert ck['detail_scale_changed'][0]['asked'] == '8:1'


def test_a_giant_part_gets_a_drawing(tmp_path, monkeypatch):
    ck, sheets = _part(tmp_path, monkeypatch, k=1000)
    assert _box(sheets[0]) in ('1:1000', '1:2000') and ck['layout_overlaps'] == []


def test_the_flat_pattern_and_the_weldment_take_typed_scales(tmp_path):
    sys.path.insert(0, os.path.join(HERE, '..', 'examples', 'sheetmetal'))
    import make_sample
    import sheetmetal
    sp = make_sample.sm101_spec(str(tmp_path)); sp['sheet_metal']['flat_scale'] = '3:5'
    part.make_part(sp, str(tmp_path / 's.pdf'))
    assert sp['_checks']['sheet_metal']['flat_scale'] == '3:5' and [r['view'] for r in sp['_checks']['typed_scales']] == ['FLAT PATTERN']
    wm = make_sample.wm201_spec(str(tmp_path)); wm.update(scale='1:9', iso_scale='1:11')
    sheetmetal.make_weldment(wm, str(tmp_path / 'w.pdf'))
    assert [(r['view'], r['scale']) for r in wm['_checks']['typed_scales']] == [('SHEET', '1:9'), ('TRIMETRIC', '1:11')]


def test_the_gate_knows_the_list():
    assert gate.GATED['typed_scale_problems'][0] == '44b' and 'typed_scales' in gate.NOT_GATED
