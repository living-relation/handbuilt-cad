"""The sheet template sets the paper size, with SolidWorks' own sizes (DRAWING-RULES 43b; the owner, 2027-01-02, answer M5)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import dwg
import part


@pytest.fixture(autouse=True)
def _back_to_b(monkeypatch):
    monkeypatch.setattr('settings.read_local', lambda *a: {})
    yield
    dwg.set_sheet({'sheet_size': 'B'})


@pytest.fixture(scope='module')
def block(tmp_path_factory):
    from build123d import Box, Cylinder, Pos, export_step
    f = str(tmp_path_factory.mktemp('s') / 'block.step')
    export_step((Box(80, 50, 20) - Pos(20, 10, 0) * Cylinder(4, 40) - Pos(-20, 10, 0) * Cylinder(4, 40)).solids()[0], f); return f


def test_the_size_is_the_spec_s_then_the_pc_s_then_11_x_17(monkeypatch):
    assert dwg.set_sheet({}) == 'B' and (dwg.PW, dwg.PH) == (431.8, 279.4)
    monkeypatch.setattr('settings.read_local', lambda *a: {'drawing': {'sheet_size': 'a3'}})
    assert dwg.set_sheet({}) == 'A3' and dwg.PW == 420 and dwg.set_sheet({'sheet_size': 'A4 (ISO) Portrait'}) == 'A4 PORTRAIT' and dwg.PW == 210
    with pytest.raises(ValueError, match='pick one of A, A PORTRAIT, B'): dwg.set_sheet({'sheet_size': 'F'})


def test_what_needs_tables_beside_its_views_is_never_refused(capsys):
    assert dwg.set_sheet({'sheet_size': 'A'}, 'a weldment') == 'B' and dwg.set_sheet({'sheet_size': 'A4 portrait'}, 'an assembly') == 'A3' and 'drawn on A3' in capsys.readouterr().out
    assert dwg.set_sheet({'sheet_size': 'D'}, 'an assembly') == 'D'


@pytest.mark.parametrize('size', list(dwg.SHEET_SIZES))
def test_the_frame_s_blocks_fit_every_size(size):
    dwg.set_sheet({'sheet_size': size}); m = dwg.FRAME_M; info = dict(title='T', pn='P-1', material='STEEL', scale='1:1', source='p.step', rev='A', company='ACME', drawn='DG', units='in')
    for no in (1, 2):
        sh = dwg.Sheet(); dwg.frame(sh, info, no, 2); assert dict((c[0], c[2]) for c in sh.cells)['SIZE'] == size.split()[0]
        rects = [r for _, r in dwg.keepouts(no)]; assert all(r[0] >= m - 1e-6 and r[2] <= dwg.PW - m + 1e-6 and r[3] < dwg.PH / 2 for r in rects)
        assert no == 2 or rects[0][0] >= rects[1][2] - 1e-6 or rects[1][1] >= rects[0][3] - 1e-6      # the two blocks never lie on each other
    assert dwg.tol_text_h(dwg.tol_block('in').split('\n')) >= dwg.TOL_TEXT_MIN


@pytest.mark.parametrize('size', ['A', 'A PORTRAIT', 'A4', 'A4 PORTRAIT', 'A3', 'C', 'A0'])
def test_a_part_is_drawn_on_it(size, block, tmp_path):
    import fitz
    out = str(tmp_path / 'p.pdf')
    part.make_part(dict(file=block, pn='P-1', title='BLOCK', process='cnc_mill', process_confirmed=True, model_units='mm', material='6061-T6', drawn='DG', sheet_size=size, notes=['BEAD BLAST ALL OVER.', 'MASK BOTH HOLES.']), out)
    page = fitz.open(out)[0].rect; assert (page.width / 72 * 25.4, page.height / 72 * 25.4) == pytest.approx(dwg.SHEET_SIZES[size], abs=.1)
    ck = json.load(open(out[:-4] + '.checks.json')); assert ck['sheet_size'] == size and not ck['layout_overlaps']
