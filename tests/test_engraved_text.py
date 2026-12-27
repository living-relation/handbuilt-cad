"""Engraved or raised text (DRAWING-RULES 50d): the line under it and its place, and the callout with the letters, depth, font, size and color."""
import os
import sys

import matplotlib
import numpy as np
import pytest
from build123d import Align, Box, Pos, Rot, Text, export_step, extrude

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'drawing'))
import dwg  # noqa: E402
import feat  # noqa: E402
import lettering  # noqa: E402
import part  # noqa: E402

BLOCK = Box(100, 60, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
BOX = ((-40, -10, 19), (40, 10, 21))
ROW = dict(text='SPARK', box=BOX, font='Arial', size=16)
FONT = os.path.join(matplotlib.get_data_path(), 'fonts', 'ttf', 'DejaVuSans.ttf')      # the same letters on every machine


def cut(text='SPARK', size=16, turn=0, depth=.5):
    return BLOCK - Pos(0, 0, 20 - depth) * Rot(0, 0, turn) * extrude(Text(text, font_size=size, font_path=FONT), depth + 1)


def raised():
    return (BLOCK + Pos(0, 0, 19.9) * extrude(Text('I', font_size=16, font_path=FONT), .9)).solids()[0]


@pytest.fixture
def draw(tmp_path, monkeypatch):
    """build a part drawing: (checks, [(view, axis, printed values)], printed words, thin lines as page points)."""
    def go(solid, row=None, step=None, **kw):
        f = step or str(tmp_path / 'p.step')
        if step is None: export_step(solid.solids()[0], f)
        ords, words, thin = [], [], []; ordinate, txt, line = part.ordinate, dwg.Sheet.txt, dwg.Sheet.line
        monkeypatch.setattr(part, 'ordinate', lambda sh, pts, axis, datum, at, values, *a, **k: (
            ords.append((axis, [str(x) for x in values], [np.array(p) for p in pts])), ordinate(sh, pts, axis, datum, at, values, *a, **k))[1])
        monkeypatch.setattr(dwg.Sheet, 'txt', lambda s, x, y, t, *a, **k: (words.append(str(t)), txt(s, x, y, t, *a, **k))[1])
        monkeypatch.setattr(dwg.Sheet, 'line', lambda s, a, b, sty='thin': (thin.append((np.array(a), np.array(b))), line(s, a, b, sty))[1])
        spec = dict(dict(file=f, pn='P-1', title='PLATE', material='6061', process='milled', process_confirmed=True, engraved=[row] if row else []), **kw)
        part.make_part(spec, str(tmp_path / 'p.pdf'))
        monkeypatch.undo(); monkeypatch.setenv('DRAWING_INITIALS', 'TP')
        return spec['_checks'], ords, words, thin
    yield go
    feat.TEXT[:] = []


def test_the_callout_and_the_line_under_the_text(draw):
    ck, ords, words, thin = draw(cut(), dict(ROW, color='white, RAL 9003', color_by='paint'))
    assert [w for w in words if w.startswith('TEXT "')] == ['TEXT "SPARK" 0.5 DEEP\nFONT: ARIAL, SIZE 16\nPAINT FILL: WHITE, RAL 9003']
    (t,) = ck['engraved_text']; (x0, y0), (x1, y1) = t['line_mm']
    assert t['view'] == 'top' and not t['raised'] and ck['engraved_text_problems'] == [] and ck['ready']
    assert y0 == y1 == pytest.approx(-5.54, abs=.01) and x0 < -24 and x1 > 24          # the feet of P, A, R and K; the S reaches a little lower
    x, y = (next(o for o in ords if o[0] == a and len(o[1]) == 2 and o[1][1] == v) for a, v in (('x', '25.4'), ('y', '24.5')))
    assert np.allclose(x[2][1], y[2][1])                                              # both sizes run to the same end of the line
    assert any(np.allclose(a, x[2][1]) and abs(a[1] - b[1]) < 1e-6 and b[0] - a[0] > 40 for a, b in thin)      # and the line is drawn from there
    assert ck['sizes_missing'] == [] and ck['radii_not_shown'] == [] and not [w for w in words if w.startswith('R') and w[1:2].isdigit()]


def test_raised_text(draw):
    ck, _, words, _ = draw(raised(), dict(ROW, text='I', color='BLACK, RAL 9005', color_by='paint'))
    assert [w for w in words if w.startswith('TEXT "')] == ['TEXT "I" 0.8 HIGH\nFONT: ARIAL, SIZE 16\nPAINT: BLACK, RAL 9005']
    assert ck['engraved_text'][0]['raised'] and [m['text'] for m in ck['sizes_missing']] == ['face at Z = 20 from the low side has no dimension']


def test_font_and_size_are_asked_for_never_guessed(draw):
    ck, _, words, _ = draw(cut(), dict(text='SPARK', box=BOX))
    assert [w for w in words if w.startswith('TEXT "')] == ['TEXT "SPARK" 0.5 DEEP']
    assert [p.split(' is not given')[0] for p in ck['engraved_text_problems']] == ['text "SPARK": its font', 'text "SPARK": its size'] and not ck['ready']


def test_no_ordinates_gives_plain_sizes_to_the_line(draw):
    ck, _, words, _ = draw(cut(), ROW, process='FDM PLA')
    assert '(25.4)' in words and '(24.5)' in words and ck['engraved_text_problems'] == []


def test_text_that_is_not_there_is_an_open_item(draw):
    ck, _, words, _ = draw(BLOCK, ROW)
    assert ck['engraved_text_problems'] == ['text "SPARK": no letter faces of the model lie in its box']
    assert not ck['ready'] and not [w for w in words if 'SPARK' in w]


def test_inches(draw):
    _, _, words, _ = draw(cut(), ROW, model_units='in')
    assert next(w for w in words if w.startswith('TEXT "')).split('\n')[1] == 'FONT: ARIAL, SIZE .6299'


def _view(solid): return dwg.View(solid, 'top', 1.0, name='top')


@pytest.mark.parametrize('text, turn, more, ends', [
    ('Spy ij-1', 0, {}, ((-28.8, -5.54), (28.38, -5.54))),                     # hanging letters and dashes do not move the line
    ('SPARK', 90, dict(up='-X'), ((5.54, -24.61), (5.54, 26))),              # reads up the view: the line is on its right
    ('SPARK', 0, dict(line=((-30, -5, 20), (30, -5, 20))), ((-30, -5), (30, -5)))])      # the engineer's own sketch line
def test_where_the_line_runs(text, turn, more, ends):
    s = cut(text, 16, turn).solids()[0]; row, = lettering.rows(dict(engraved=[dict(ROW, text=text, box=((-49, -29, 19), (49, 29, 21)), **more)]))
    assert np.allclose(lettering.line(s, row, _view(s)), ends, atol=.1) and lettering.missing(s, row, _view(s)) == []


@pytest.mark.parametrize('more, says', [
    (dict(size='36'), 'does not say its unit'), (dict(size=45), 'does not fit letters'), (dict(size='16 PT'), 'does not fit letters'),
    (dict(line=((-30, 8, 20), (30, 8, 20))), 'does not run along the foot'),
    (dict(color='WHITE', color_by='paint'), 'has no number'), (dict(color='WHITE, RAL 9003'), 'how it gets its color')])
def test_what_does_not_add_up_is_said(more, says):
    s = cut().solids()[0]; row, = lettering.rows(dict(engraved=[dict(ROW, **more)])); got = lettering.missing(s, row, _view(s))
    assert len(got) == 1 and says in got[0]


def test_text_up_the_view_asks_which_way_it_reads():
    s = cut(turn=90).solids()[0]; row, = lettering.rows(dict(engraved=[dict(ROW, box=((-49, -29, 19), (49, 29, 21)))]))
    assert any("with 'up'" in w for w in lettering.missing(s, row, _view(s)))


def test_words():
    say = lambda depth='0.5', up=False, units='mm', **kw: lettering.words(dict(text='A', **kw), depth, up, units).split('\n')[1:]
    assert say(font='Arial Bold', size='24 pt') == ['FONT: ARIAL BOLD, SIZE 24 PT'] and say(size=16) == ['FONT SIZE 16'] and say() == []
    assert say(size=12.7, font='x', units='in') == ['FONT: X, SIZE .5']
    assert say(color='BLACK', color_by='laser') == ['LASER MARK: BLACK'] and say(color='white, RAL 9003', color_by='powder', up=True) == ['POWDER COAT: WHITE, RAL 9003']
    assert say(color=False) == []


@pytest.mark.parametrize('row', [dict(text='SPARK'), dict(ROW, sise=3), dict(ROW, up='X'), dict(ROW, color_by='dye'), dict(ROW, size=0), dict(ROW, line=((0, 0, 0), (0, 0, 0)))])
def test_a_wrong_row_stops_the_build(row):
    with pytest.raises(ValueError, match='50d'): lettering.rows(dict(engraved=[row]))


def _colored(path, solid, letters, body):
    """a STEP file whose letter faces have another color than the body."""
    from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool
    doc = TDocStd_Document(TCollection_ExtendedString('t')); tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()); col = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    lab = tool.AddShape(solid.wrapped, False); col.SetColor(lab, Quantity_Color(*body, Quantity_TOC_RGB), XCAFDoc_ColorSurf)
    for f in solid.faces():
        if feat.in_box(f, tuple(np.array(BOX, float))): col.SetColor(tool.AddSubShape(lab, f.wrapped), Quantity_Color(*letters, Quantity_TOC_RGB), XCAFDoc_ColorSurf)
    w = STEPCAFControl_Writer(); w.SetColorMode(True); w.Transfer(doc, STEPControl_AsIs); assert int(w.Write(str(path))) == 1


def test_a_color_in_the_cad_file_is_asked_about(draw, tmp_path):
    f = str(tmp_path / 'c.step'); s = cut().solids()[0]; _colored(f, s, (1, 1, 1), (0, 0, 0))
    ck, _, words, _ = draw(None, ROW, step=f)
    assert len(ck['engraved_text_problems']) == 1 and 'another color than the part' in ck['engraved_text_problems'][0]
    assert not any('WHITE' in w for w in words)                                      # asked about, never guessed
    assert draw(None, dict(ROW, color=False), step=f)[0]['engraved_text_problems'] == []
    _colored(f, s, (0, 0, 0), (0, 0, 0)); assert lettering.cad_colors(f, part._load_solid(dict(file=f, pn='P')), [tuple(np.array(BOX, float))]) == [False]
