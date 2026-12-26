"""Nothing is drawn over a table (custom-pdm report 2026-12-25: joint views ran over the last BOM row of a BOM sheet and
`layout_overlaps` stayed empty with ok true). The layout check treats every table as solid, its own lines and text excepted."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
from build123d import Box, Location  # noqa: E402
import asm  # noqa: E402
import dwg  # noqa: E402
from test_bom_overflow import _items  # noqa: E402


def _table(sh):
    """a three-row BOM column drawn by the engine's own table code."""
    rs = [(dict(item=i), [[str(i)], ['1'], [f'P-{i}'], ['PART'], [''], ['']], 5.0) for i in range(1, 4)]
    asm.bom_draw(sh, rs, 5.0, 300.0, 200.0)
    return sh.tables[-1]


def test_a_table_alone_is_clean_and_a_view_over_it_is_found():
    sh = dwg.Sheet(); dwg.frame(sh, dict(title='T', pn='T', drawn='TP', scale='1:1', revlog=[]), 2, 2)
    x0, y0, x1, y1 = _table(sh)
    assert dwg.layout_problems(sh, 2) == []
    v = dwg.View(Box(40, 30, 10), 'top', 1.0).place((x0 + x1) / 2, y0)       # a view across the table's last row
    v.draw(sh)
    p = dwg.layout_problems(sh, 2)
    assert p and all(q['hits'] == ['table'] for q in p) and {q['kind'] for q in p} == {'line'}


def test_text_and_lines_beside_a_table_are_fine_and_over_it_are_not():
    sh = dwg.Sheet(); dwg.frame(sh, dict(title='T', pn='T', drawn='TP', scale='1:1', revlog=[]), 2, 2)
    x0, y0, x1, y1 = _table(sh)
    sh.txt(x0 - 30, y0 - 10, 'A NOTE BESIDE THE TABLE', h=2.5); sh.line((x0 - 40, y0 - 20), (x0 - 5, y0 - 20), 'thin')
    sh.line((x0, y1 + 2), (x1, y1 + 2), 'thin')
    assert dwg.layout_problems(sh, 2) == []
    sh.txt((x0 + x1) / 2, (y0 + y1) / 2, 'NOTE OVER THE TABLE', h=3.0)
    assert [(q['kind'], q['hits']) for q in dwg.layout_problems(sh, 2)] == [('text', ['table'])]


def test_the_engines_own_views_keep_clear_of_the_bom(tmp_path):
    """HB's own placements: sheet 1 views beside the BOM, and the size views on the BOM sheet (ortho_sheet 'bom')."""
    for k, extra in enumerate((dict(), dict(ortho_sheet='bom'))):
        rep = asm.make_assembly(dict(dict(title='T', pn=f'T-4{k}', items=_items(60), exploded=dict(move=[(2, (0, 0, 40))])), **extra), str(tmp_path / f'{k}.pdf'))
        assert rep['layout_overlaps'] == [] and rep['ok'] is True


def test_a_view_over_a_bom_row_fails_the_build(tmp_path, monkeypatch):
    real_lp = asm.layout_problems

    def with_view(sh, no, *a, **k):
        if no == 2 and sh.tables and not getattr(sh, '_spoiled', False):
            x0, y0, x1, y1 = sh.tables[0]; sh._spoiled = True
            dwg.View(Box(40, 30, 10).moved(Location((0, 0, 0))), 'top', 1.0).place((x0 + x1) / 2, y0).draw(sh)
        return real_lp(sh, no, *a, **k)
    monkeypatch.setattr(asm, 'layout_problems', with_view)
    with pytest.raises(dwg.LayoutOverlap):
        asm.make_assembly(dict(title='T', pn='T-42', items=_items(60)), str(tmp_path / 't.pdf'))
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['ok'] is False and any(q['hits'] == ['table'] and q['sheet'] == 2 for q in d['layout_overlaps'])
