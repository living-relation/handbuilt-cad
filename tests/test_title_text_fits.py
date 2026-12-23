"""Title block and sheet 2+ strip text stays inside its own box (plugin-problem report from ST185, 2026-12-23: 'AS SHOWN'
ran over both lines of the strip's SCALE box and the layout check said nothing). Widths are the font's own."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402

LONG = dict(title='FUSE BOX LOWER HOUSING ASSEMBLY, LEFT HAND, WITH COVER', pn='ST185-FB-100P-LONGER-NUMBER',
            material='HP 3D HR CB PA 12 (with HP Jet Fusion 580 Color 3D Printer)', scale='AS SHOWN',
            source='a-very-long-model-file-name-for-the-fuse-box-lower-housing-assembly-left-hand-rev-c.step', rev='AB',
            company='SPARK ROBOTIC CUSTOM MANUFACTURING', drawn='DGW', units='mm', approved='DGW 2026-12-22', date='2026-12-22')
USUAL = dict(title='BRACKET', pn='ST185-FB-119', material='6061-T6', scale='AS SHOWN', source='fb-119.step', rev='A',
             company='SPARK ROBOTIC', drawn='DG', units='in')


def rendered_width(t, h, bold=False):
    """the width matplotlib draws t at, in mm (the same size rule as dwg.render)."""
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(8, 2), dpi=300)
    tx = fig.text(0.1, 0.5, t, fontsize=h * dwg.MM2PT / 0.72, fontweight='bold' if bold else 'normal')
    fig.canvas.draw(); w = tx.get_window_extent().width / 300 * 25.4
    plt.close(fig); return w


@pytest.mark.parametrize('t,bold', [('AS SHOWN', False), ('SPARK ROBOTIC', True), ('ST185-FB-119', True), ('12 OF 14', False),
                                    ('TOLERANCES + NOTES: SEE SHEET 1', False), ('bracket, lower case', False)])
def test_width_estimate_matches_the_drawn_text(t, bold):
    assert dwg._tw(t, 3.2, bold) == pytest.approx(rendered_width(t, 3.2, bold), rel=0.04)
    assert dwg._tw('AS SHOWN', 3.2) > 18 - dwg.CELL_PAD     # the old flat estimate said it nearly fit an 18 mm box


@pytest.mark.parametrize('info', [USUAL, LONG])
@pytest.mark.parametrize('sheet_no', [1, 2, 12])
def test_every_title_and_strip_value_fits_its_box(info, sheet_no):
    sh = dwg.Sheet(); dwg.frame(sh, dict(info), sheet_no, 14)
    assert sh.cells and dwg.cell_problems(sh) == [] and dwg.layout_problems(sh, sheet_no) == []
    for label, (a, b, c, d), val, vh, bold, cy in sh.cells:
        assert dwg._tw(val, vh, bold) <= c - a - dwg.CELL_PAD + 1e-6, (label, val)
        assert dwg._tw(label, 1.8) <= c - a - 1.0, label


def test_usual_strip_values_print_at_the_standard_size():
    sh = dwg.Sheet(); dwg.frame(sh, dict(USUAL), 2, 6)
    assert {c[0]: c[3] for c in sh.cells if c[2]} == {c[0]: dwg.VALUE_H for c in sh.cells if c[2]}
    assert sum(w for _l, w in dwg.CONT_COLS) == pytest.approx(dwg.TOL_W + dwg.TB_W)


def test_layout_check_fails_on_text_that_leaves_its_box():
    sh = dwg.Sheet(); dwg.frame(sh, dict(USUAL), 2, 6)
    i = next(k for k, c in enumerate(sh.cells) if c[0] == 'SCALE')
    label, rect, val, vh, bold, cy = sh.cells[i]
    sh.cells[i] = (label, rect, val, dwg.VALUE_H * 1.2, bold, cy)      # the text as the old estimate let it print, and larger
    p = dwg.layout_problems(sh, 2)
    assert len(p) == 1 and p[0]['kind'] == 'title text' and p[0]['hits'] == ['its own box'] and 'AS SHOWN' in p[0]['what']
    assert p[0]['width'] > p[0]['room']


@pytest.mark.parametrize('mat', ['3.00 x 15.00 COPPER C110 FLAT BAR\nASTM B187', '16 GA (.060 ±.005) STEEL\nHR, ASTM A1011 CS TYPE B, PICKLED AND OILED',
                                 '11 GA (.120) STEEL\nHR, ASTM A1011\nCS TYPE B', 'A VERY LONG MATERIAL NAME ON ONE LINE THAT HAS TO SHRINK'])
def test_a_value_never_prints_over_its_own_label(mat):
    """ST185, 2026-12-23: a long first line of a two-line MATERIAL printed over the word MATERIAL."""
    sh = dwg.Sheet(); dwg.frame(sh, dict(USUAL, material=mat), 1, 1)
    label, (a, b, c, d), val, vh, bold, cy = next(x for x in sh.cells if x[0] == 'MATERIAL')
    assert dwg.cell_problems(sh) == []
    top, bottom = cy + dwg._th(val, vh) / 2, cy - dwg._th(val, vh) / 2
    left = (a + c) / 2 - dwg._tw(val.split('\n')[0], vh, bold) / 2
    assert bottom >= b + 0.5 and (top <= d - dwg.LABEL_ROOM + 1e-6 or left >= a + 1 + dwg._tw(label, 1.8) + 0.5)
    sh.cells = [(l, r, v, 2.6, bo, (r[1] + r[3]) / 2) if l == 'MATERIAL' and '\n' in v else (l, r, v, h, bo, y) for l, r, v, h, bo, y in sh.cells]
    if '\n' in val and left < a + 1 + dwg._tw(label, 1.8) + 0.5:
        assert [p['hits'] for p in dwg.cell_problems(sh)][:1] == [['its own label']]


# ---- the owner, 2026-12-23: text wraps or shrinks if and only if it is too long for its box; a box never changes
# with its text; the same boxes, size and font on every drawing template ----
STD = {'DESCRIPTION': dwg.TITLE_H, 'SOURCE': dwg.SOURCE_H}
INFOS = [USUAL, LONG, dict(USUAL, units='mm', process='weldment', scale='1:2'), dict(USUAL, draft=True),
         dict(USUAL, tol=dwg.NO_TOL_TEXT), dict(USUAL, title='', material='16 GA (.060 ±.005) STEEL\nHR, ASTM A1011 CS TYPE B'),
         dict(LONG, company='A', pn='X', approved='', projection='first')]


def cells(info, sheet_no, n=14):
    sh = dwg.Sheet(); dwg.frame(sh, dict(info), sheet_no, n); return sh


@pytest.mark.parametrize('sheet_no', [1, 2])
def test_boxes_never_move_or_resize_with_their_text(sheet_no):
    want = [(c[0].split(':')[0], c[1]) for c in cells(USUAL, sheet_no).cells]
    for info in INFOS:
        sh = cells(info, sheet_no)
        got = [(c[0].split(':')[0], c[1]) for c in sh.cells]
        if sheet_no != 1: got = [(l if k else want[0][0], r) for k, (l, r) in enumerate(got)]   # the strip's first label names its state
        assert got == want, info
        assert dwg.cell_problems(sh) == []


@pytest.mark.parametrize('sheet_no', [1, 2, 9])
def test_usual_values_print_at_the_one_standard_size(sheet_no):
    for info in (USUAL, dict(USUAL, units='mm', scale='1:2', pn='HB-101', company='HANDBUILT'), dict(USUAL, scale='2:1', date='2026-12-23')):
        for label, rect, val, vh, bold, cy in cells(info, sheet_no).cells:
            if label == 'SIZE' and sheet_no == 1: assert val == 'B (11x17)'; continue   # longer than its 20 mm box: the same smaller size on every drawing
            if val: assert '\n' not in val and vh == STD.get(label, dwg.VALUE_H), (label, val, vh)


@pytest.mark.parametrize('sheet_no', [1, 2])
def test_text_changes_only_when_it_is_too_long_for_its_box(sheet_no):
    asked = dict(LONG, material='6061-T6')
    flat = {k: str(v) for k, v in asked.items()}
    changed = 0
    for label, (a, b, c, d), val, vh, bold, cy in cells(asked, sheet_no).cells:
        if not val: continue
        std = STD.get(label, dwg.VALUE_H); one = val.replace('\n', ' ')
        fits = dwg._tw(one, std, bold) <= c - a - dwg.CELL_PAD + 1e-6
        if fits: assert vh == std and '\n' not in val, (label, val)          # fits: untouched
        else:
            changed += 1; assert vh < std or '\n' in val, (label, val)        # too long: wrapped or smaller, and inside
            assert dwg._tw(val, vh, bold) <= c - a - dwg.CELL_PAD + 1e-6
    assert changed >= 2 and flat


def test_a_long_value_wraps_when_that_prints_larger_than_shrinking():
    rect = (0, 0, 46, 10)
    t, h, cy = dwg.cell_text('COMPANY', rect, 'SPARK ROBOTIC CUSTOM MANUFACTURING', dwg.VALUE_H, True)
    one = dwg._place('COMPANY', rect, 'SPARK ROBOTIC CUSTOM MANUFACTURING', dwg.VALUE_H, True)[0]
    assert t == 'SPARK ROBOTIC CUSTOM\nMANUFACTURING' and h > one * 1.15
    assert dwg.cell_text('COMPANY', rect, 'SPARK ROBOTIC', dwg.VALUE_H, True)[:2] == ('SPARK ROBOTIC', dwg.VALUE_H)
    strip = next(c for c in cells(LONG, 2).cells if c[0] == 'COMPANY')
    assert '\n' in strip[2] and strip[5] + dwg._th(strip[2], strip[3]) / 2 <= strip[1][3] - dwg.LABEL_ROOM + 1e-6   # under its label
    lab = dwg.cell_text('DESCRIPTION', (0, 0, 60, 14), 'LOWER HOUSING ASSEMBLY LEFT HAND', dwg.TITLE_H, True)
    assert '\n' in lab[0] and lab[2] + dwg._th(lab[0], lab[1]) / 2 <= 14 - dwg.LABEL_ROOM + 1e-6   # two lines sit under the label
    assert dwg.cell_text('PART / DWG NO.', (0, 0, 48, 10), 'ST185-FB-100P-LONGER-NUMBER', dwg.VALUE_H, True)[0].count('\n') == 0   # no space: shrinks
    assert dwg.cell_text('X', (0, 0, 30, 10), 'LINE ONE\nLINE TWO AND MORE', dwg.VALUE_H)[0] == 'LINE ONE\nLINE TWO AND MORE'   # the user's breaks stay
    assert dwg.material_value('HP 3D HR CB PA 12 (with HP Jet Fusion 580 Color 3D Printer)', dwg.TB_W - 110)[0].split('\n')[1].startswith('(')


def test_every_template_draws_the_one_title_block():
    """part, assembly, sheet metal and weldment drawings all call dwg.frame; none draws title boxes of its own."""
    d = os.path.join(HERE, '..', 'drawing')
    for f in ('part.py', 'asm.py', 'sheetmetal.py'):
        src = open(os.path.join(d, f), encoding='utf-8').read()
        assert 'frame(sh' in src, f
        for own in ("'PART / DWG NO.'", "'DRAWN BY'", "'APPROVED BY'", 'VALUE_H=', 'TITLE_H=', 'CONT_COLS='):
            assert own not in src, (f, own)
