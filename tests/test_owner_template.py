"""The owner's one drawing template (2026-12-21; HB is the master, SR Drawing syncs from it): units follow the model, the
company row, DESCRIPTION, view display modes per view, BOM MFR P/N, numbered note flags (flag pentagon), first-angle
projection on request, and the sparkCAD approval date as the release record (DRAWING-RULES 12a, 14, 43, 46, 101, 102)."""
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import asm  # noqa: E402
import dwg  # noqa: E402
import noteflags  # noqa: E402
import part  # noqa: E402
import revs as R  # noqa: E402
from build123d import Box, Cylinder, Location, export_step  # noqa: E402


def _plate(tmp_path, name='plate.step'):
    p = Box(60, 30, 10)
    for x, y in ((-20, -8), (-20, 8), (20, -8), (20, 8)):
        p = p - Cylinder(2, 10).moved(Location((x, y, 0)))
    f = str(tmp_path / name)
    export_step(p, f)            # build123d writes mm STEP files
    return f


def _spec(f, **kw):
    d = dict(file=f, pn='T-300', title='T-300 PLATE', material='6061-T6', process='machined', process_confirmed=True)
    d.update(kw)
    return d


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


def test_part_units_come_from_the_step_file(tmp_path, capture):
    ck = {}
    part.make_part(_spec(_plate(tmp_path)), str(tmp_path / 'a.pdf'))
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['units'] == 'mm' and ck['units_source'] == 'step' and ck['units_warnings'] == []
    t = _texts(capture[0])
    assert 'mm' in t and dwg.tol_block('mm', 'machined') in t
    assert 'PLATE' in t and 'T-300 PLATE' not in t                     # DESCRIPTION without the part number
    assert 'DESCRIPTION' in t and 'TITLE' not in t


def test_spec_units_against_the_model_warn_and_the_model_wins(tmp_path, capture, capsys):
    part.make_part(_spec(_plate(tmp_path), units='in'), str(tmp_path / 'a.pdf'))
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['units'] == 'mm' and ck['units_warnings'] and 'WARNING' in capsys.readouterr().out
    part.make_part(_spec(_plate(tmp_path), model_units='in'), str(tmp_path / 'b.pdf'))   # Fusion's design unit
    ck = json.load(open(tmp_path / 'b.checks.json'))
    assert ck['units'] == 'in' and ck['units_source'] == 'model_units'


def test_unreadable_units_leave_the_box_blank(tmp_path, capture, monkeypatch):
    f = _plate(tmp_path)
    monkeypatch.setattr(dwg, 'step_units', lambda path: None)          # a STEP that names no length unit
    part.make_part(_spec(f), str(tmp_path / 'a.pdf'))
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['units'] is None and ck['units_source'] is None and 'could not be read' in ck['units_warnings'][0]
    txt = _texts(capture[0])
    assert 'inches' not in txt and 'mm' not in txt and dwg.tol_block(None) in txt
    with pytest.raises(dwg.UnitsUnknown):                                # sheet metal needs a unit: it stops
        part.make_part(_spec(f, process='laser, press_brake', sheet_metal=dict(material='steel', cut='laser')), str(tmp_path / 'b.pdf'))


def test_view_modes_per_view_on_a_part(tmp_path, capture):
    part.make_part(_spec(_plate(tmp_path), view_modes={'front': 'hlv', 'iso': 'shaded_edges'}), str(tmp_path / 'a.pdf'))
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['view_modes'] == {'front': 'hlv', 'top': 'hlv', 'right': 'hlv', 'iso': 'shaded_edges'}      # the front view sets its projected views
    sh = capture[0]
    assert any(it[0] == 'pl' and it[2] == 'hid' for it in sh.items)     # the holes dashed in the front view
    assert any(it[0] == 'sh' for it in sh.items)                        # the shaded trimetric
    with pytest.raises(dwg.BadViewMode):
        part.make_part(_spec(_plate(tmp_path), view_mode='sketch'), str(tmp_path / 'b.pdf'))


def test_first_angle_moves_top_below_and_right_to_the_left(tmp_path, capture):
    part.make_part(_spec(_plate(tmp_path)), str(tmp_path / 'a.pdf'))
    v3 = capture[0].anch['view']
    capture.clear()
    part.make_part(_spec(_plate(tmp_path), projection='first'), str(tmp_path / 'b.pdf'))
    v1 = capture[0].anch['view']
    assert v3['top'].cy > v3['front'].cy and v3['right'].cx > v3['front'].cx          # third angle
    assert v1['top'].cy < v1['front'].cy and v1['right'].cx < v1['front'].cx          # first angle
    assert abs(v1['top'].cx - v1['front'].cx) < 1e-6 and abs(v1['right'].cy - v1['front'].cy) < 1e-6
    assert '1ST ANGLE' in _texts(capture[0]) and '3RD ANGLE' not in _texts(capture[0])
    assert json.load(open(tmp_path / 'b.checks.json'))['projection'] == 'first'


def test_note_flag_is_a_pentagon_pointing_at_the_feature(tmp_path, capture):
    spec = _spec(_plate(tmp_path), notes=['ANODIZE BLACK.', 'ANODIZE CLEAR.'],
                 note_flags=[dict(note=2, view='front', at=(0, -15, 10))])
    part.make_part(spec, str(tmp_path / 'a.pdf'))
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['note_flags'] == 1 and ck['note_flag_problems'] == [] and ck['ok']
    sh = capture[0]
    tip, c = sh.anch['flag'][1]
    assert np.allclose(tip, sh.anch['view']['front'].P((0, -15, 10)))
    pent = [it[1] for it in sh.items if it[0] == 'pl' and it[3] and len(it[1]) == 5]
    assert pent, 'a five-sided flag'
    assert '2' in _texts(sh)
    # a flag names a note on its own sheet, never a missing one
    with pytest.raises(noteflags.NoteFlagError):
        part.make_part(_spec(_plate(tmp_path), notes=['ANODIZE CLEAR.'], note_flags=[dict(note=3, view='front', at=(0, -15, 10))]),
                       str(tmp_path / 'b.pdf'))
    assert json.load(open(tmp_path / 'b.checks.json'))['ok'] is False


def test_shapes_are_distinct():
    """balloon = circle, revision mark = triangle, note flag = five-sided flag pentagon."""
    pts = noteflags.flag_shape(0, 0, 12, point_left=True)
    assert len(pts) == 5 and min(p[0] for p in pts) == pts[4][0]          # the point on the leader's end
    pts = noteflags.flag_shape(0, 0, 12, point_left=False)
    assert max(p[0] for p in pts) == pts[2][0]


def test_bom_has_mfr_pn_column(tmp_path, capture):
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base], primary=True, mat='6061-T6'),
             dict(item=2, qty=4, pn='GROMMET-8', desc='GROMMET, 8 MM PANEL', mfr='9307K42', mat='EPDM'),
             dict(item=3, qty=4, pn='SSH-M4-0.7 x 10 18-8 SS', desc='Socket Head Screw, M4 x 0.7, 18-8 Stainless Steel')]
    asm.make_assembly(dict(title='T-1 FRAME', pn='T-1', items=items, units='mm', customer='ACME'), str(tmp_path / 'a.pdf'))
    assert asm.BOM_HEADS == ['ITEM', 'QTY', 'PART NUMBER', 'DESCRIPTION', 'MFR P/N', 'MATERIAL / FINISH']
    t = _texts(capture[0])
    for h in asm.BOM_HEADS + ['9307K42', 'ACME', 'FRAME']:
        assert h in t
    ck = json.load(open(tmp_path / 'a.checks.json'))
    assert ck['units'] == 'mm' and ck['units_source'] == 'spec'


def test_sparkcad_approval_date_is_the_release_record(tmp_path):
    (tmp_path / 'P-1.RELEASES.json').write_text(json.dumps({'A': '2026-11-19', 'B': '2026-11-20'}))
    (tmp_path / 'P-1.APPROVALS.json').write_text(json.dumps({'B': '2026-11-25'}))
    rec = R.release_records(str(tmp_path / 'P-1.REVLOG.md'))
    assert rec['A'][0] == '19/11/26' and rec['B'][0] == '25/11/26'       # one event: approval = release
    rec = R.release_records(str(tmp_path / 'P-1.REVLOG.md'), approvals={'A': '2026-11-18'})
    assert rec['A'] == ('18/11/26', 'sparkCAD approval')
    assert R.release_records(None, approvals={'C': '2026-12-01'}) == {'C': ('01/12/26', 'sparkCAD approval')}
