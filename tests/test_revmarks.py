"""Revision triangles (DRAWING-RULES 33): declared per rev, accumulate by default, placed on free spots, counted in the checks report."""
import json
import os
import sys

import pytest
from build123d import Box, Location

_d = os.path.join(os.path.dirname(__file__), '..', 'drawing')
sys.path.insert(0, _d)
import asm  # noqa: E402
import dwg  # noqa: E402
import revmarks as RM  # noqa: E402


def M(rev, **k):
    return dict(rev=rev, **k)


def test_accumulate_default_keeps_old_letters():
    marks = [M('B', item=1), M('C', item=2), M('D', item=3)]
    assert RM.ACCUMULATE_DEFAULT is True
    assert [m['rev'] for m in RM.select(marks, 'C')] == ['B', 'C']            # D is newer than the drawing: ignored
    assert [m['rev'] for m in RM.select(marks, 'C.01')] == ['B', 'C']         # a clerical rev draws its letter's marks
    assert [m['rev'] for m in RM.select(marks, 'C', accumulate=False)] == ['C']


def test_load_file_and_spec_and_setting(tmp_path):
    log = tmp_path / 'T-1.REVLOG.md'
    log.write_text('| Rev | Description | By | Date |\n|---|---|---|---|\n| A | Initial | DG | 19/10/26 |\n')
    (tmp_path / 'T-1.REVMARKS.json').write_text(json.dumps({'accumulate': False, 'marks': [M('B', item=1)]}))
    marks, acc = RM.load(dict(pn='T-1', rev_marks=[M('C', bom=2)]), str(log))
    assert [m['rev'] for m in marks] == ['B', 'C'] and acc is False
    _, acc = RM.load(dict(pn='T-1', rev_marks_accumulate=True), str(log))
    assert acc is True                                                          # the spec overrides the file
    _, acc = RM.load(dict(pn='T-2'), None)
    assert acc is True                                                          # default
    with pytest.raises(ValueError):
        RM.load(dict(pn='T-1', rev_marks=[M('C.01', item=1)]), None)            # clerical revs never get a triangle
    with pytest.raises(ValueError):
        RM.load(dict(pn='T-1', rev_marks=[M('C')]), None)                       # nothing to point at


def _sheet():
    sh = dwg.Sheet()
    sh.pl([(100, 100), (200, 100), (200, 160), (100, 160)], 'vis', closed=True)          # a part outline
    sh.circle((150, 175), 4.0, 'tb')
    sh.txt(150, 175, '5', h=3.2)
    sh.anch['balloon'][5] = [((150, 175), 4.0)]
    sh.anch['bom'][5] = (300, 200, 400, 208)
    sh.pl([(300, 200), (400, 200), (400, 208), (300, 208)], 'thin', closed=True)
    sh.anch['note'][2] = (20, 60, 100, 66)
    return sh


def _clear(sh, rect, polys):
    from shapely.geometry import Polygon
    return True


def test_triangle_is_near_its_anchor_and_touches_nothing():
    sh = _sheet()
    n0 = len(sh.items)
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', item=5), M('B', bom=5), M('B', note=2), M('B', page=[150, 130])]), [sh], 'B')
    assert rep['rev_marks'] == {'B': 4} and rep['rev_marks_unplaced'] == []
    assert len(sh.items) > n0
    obs = RM._Obstacles(dwg.Sheet(), dwg.PW, dwg.PH)
    # every drawn triangle (a closed 'dim' polygon with 3 corners) stays clear of the part outline and the balloon ring
    from shapely.geometry import LineString, Polygon
    tris = [Polygon(map(tuple, it[1])) for it in sh.items if it[0] == 'pl' and it[2] == 'dim' and it[3] and len(it[1]) == 3]
    assert len(tris) == 4
    outline = LineString([(100, 100), (200, 100), (200, 160), (100, 160), (100, 100)])
    ring = LineString([(150 + 4 * __import__('math').cos(t / 10), 175 + 4 * __import__('math').sin(t / 10)) for t in range(64)])
    for t in tris:
        assert not t.intersects(outline) and not t.intersects(ring)
    assert not tris[0].intersects(tris[1]) and obs is not None
    # the balloon one sits within a short distance of the balloon, the BOM one left of the BOM row
    assert tris[0].distance(ring) < 12
    assert tris[1].centroid.x < 300


def test_no_free_spot_is_reported_not_drawn_on_top():
    sh = dwg.Sheet()
    for y in range(14, 284, 2):                                  # a sheet full of lines: nowhere to put a 6 mm triangle
        sh.pl([(13, y), (407, y)], 'vis')
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', page=[200, 150])]), [sh], 'B')
    assert rep['rev_marks'] == {} and rep['rev_marks_unplaced'][0]['why'] == 'no free spot'


def test_missing_anchor_is_unplaced():
    sh = _sheet()
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', item=99), M('B', bom=99), M('B', view='nope', at=[0, 0, 0])]), [sh], 'B')
    assert len(rep['rev_marks_unplaced']) == 3 and rep['rev_marks'] == {}


def test_clerical_rev_draws_current_letters_marks_only_for_that_letter():
    sh = _sheet()
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', item=5)]), [sh], 'B.01')
    assert rep['rev_marks'] == {'B': 1}


def test_missing_current_letter():
    assert RM.missing(dict(pn='T'), 'C', dict(rev_marks={})) == ['C']
    assert RM.missing(dict(pn='T'), 'A', dict(rev_marks={})) == []                              # a new drawing: nothing changed
    assert RM.missing(dict(pn='T'), 'C.01', dict(rev_marks={'C': 1})) == []
    assert RM.missing(dict(pn='T', rev_marks_exempt_through='C'), 'C', dict(rev_marks={})) == []  # before the rule
    assert RM.missing(dict(pn='T', rev_marks_exempt_through='C'), 'D.01', dict(rev_marks={})) == ['D']
    assert RM.missing(dict(pn='T'), '-', dict(rev_marks={})) == []


def test_missing_every_logged_letter_when_accumulating():
    """The custom-pdm case: rev F.02 with marks for F only and B..F logged fails for B, C, D and E."""
    logged = ['A', 'B', 'C', 'D', 'E', 'F']
    rep = dict(rev_marks={'F': 2}, rev_marks_accumulate=True)
    assert RM.missing(dict(pn='T'), 'F.02', rep, logged) == ['B', 'C', 'D', 'E']
    assert RM.missing(dict(pn='T', rev_marks_exempt_through='C'), 'F.02', rep, logged) == ['D', 'E']
    assert RM.missing(dict(pn='T'), 'F.02', dict(rep, rev_marks={'B': 1, 'C': 1, 'D': 1, 'E': 1, 'F': 1}), logged) == []
    assert RM.missing(dict(pn='T'), 'F.02', dict(rep, rev_marks_accumulate=False), logged) == []    # only F's are shown
    assert RM.missing(dict(pn='T'), 'D', dict(rep, rev_marks={'D': 1}), logged) == ['B', 'C']        # newer letters ignored


def test_logged_letters_reads_the_whole_log(tmp_path):
    log = tmp_path / 'T.REVLOG.md'
    rows = ''.join(f'| {L} | x | DG | 20/11/26 |\n' for L in 'ABCDEFGH')
    log.write_text('| Rev | Description | By | Date |\n|---|---|---|---|\n' + rows)
    assert RM.logged_letters({}, str(log)) == list('ABCDEFGH')                   # more than the 6 rows the table shows
    assert RM.logged_letters(dict(revs=[('A', 'Initial', '', 'DG'), ('B', 'x', '', 'DG')]), None) == ['A', 'B']


def test_raise_if_problems():
    RM.raise_if_problems('T', dict(rev_marks_missing=[], revlog_date_problems=[]))
    with pytest.raises(RM.RevRecordError, match=r'rev B, C, D, E.*release records: rev B'):
        RM.raise_if_problems('T', dict(rev_marks_missing=['B', 'C', 'D', 'E'],
                                       revlog_date_problems=['rev B: rev log says 22/11/26, release record says 20/11/26 (x)']))


def test_assembly_drawing_gets_triangles_and_report(tmp_path):
    """End to end: balloon, BOM row and note marks land on sheet 1 and are counted in the checks report."""
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    cover = Box(80, 60, 20).moved(Location((0, 0, 14)))
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base], primary=True),
             dict(item=2, qty=1, pn='P-2', desc='COVER', shapes=[cover], primary=True)]
    spec = dict(title='T', pn='T-300', items=items, exploded=dict(move=[(2, (0, 0, 40))]), notes=['ONE NOTE', 'TWO NOTE'], rev='C', rev_marks_exempt_through='C',
                revs=[('A', 'Initial', '2026-10-19', 'DG'), ('B', 'cover taller', '2026-10-19', 'DG'), ('C', 'base added', '2026-10-19', 'DG')],
                rev_marks=[M('B', item=2), M('C', item=1), M('C', bom=1), M('C', note=2)])
    out = str(tmp_path / 't.pdf')
    asm.make_assembly(spec, out)
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['rev_marks'] == {'B': 1, 'C': 3} and d['rev_marks_unplaced'] == [] and d['rev_marks_accumulate'] is True
    spec2 = dict(spec, pn='T-301', rev_marks_accumulate=False)
    asm.make_assembly(spec2, str(tmp_path / 't2.pdf'))
    d2 = json.load(open(tmp_path / 't2.checks.json'))
    assert d2['rev_marks'] == {'C': 3} and d2['rev_marks_accumulate'] is False


def test_assembly_fails_on_missing_old_triangles_and_wrong_dates(tmp_path):
    """Repro of the plugin problem: marks for the newest letter only and one date for B..F. The build must fail,
    checks.json must say ok = false and list the missing letters and the real dates from the version folders."""
    job = tmp_path / 'job'
    real = {'A': '2026-11-19', 'B': '2026-11-20', 'C': '2026-11-20', 'D': '2026-11-21', 'E': '2026-11-21', 'F': '2026-11-22'}
    for L, d in real.items():
        (job / f'rev{L}').mkdir(parents=True)
        (job / f'rev{L}' / 'SUMMARY.md').write_text(f'# job / rev{L}\n\n- Created: {d}\n- Rev: {L}\n')
    log = job / 'revF' / 'T-400.REVLOG.md'
    rows = '| A | Initial | DG | 19/11/26 |\n' + ''.join(f'| {L} | change {L} | DG | 22/11/26 |\n' for L in 'BCDEF')
    log.write_text('| Rev | Description | By | Date |\n|---|---|---|---|\n' + rows)
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[Box(80, 60, 4)], primary=True)]
    spec = dict(title='T', pn='T-400', items=items, rev='F.02', revlog=str(log), rev_marks=[M('F', item=1)])
    with pytest.raises(RM.RevRecordError) as e:
        asm.make_assembly(spec, str(tmp_path / 't.pdf'))
    assert 'rev B, C, D, E' in str(e.value)
    d = json.load(open(tmp_path / 't.checks.json'))
    assert d['ok'] is False and d['rev_marks_missing'] == ['B', 'C', 'D', 'E']
    got = {p.split(':')[0]: p.split('release record says ')[1].split(' ')[0] for p in d['revlog_date_problems']}
    assert got == {'rev B': '20/11/26', 'rev C': '20/11/26', 'rev D': '21/11/26', 'rev E': '21/11/26'}


def _bom_sheet(n=20):
    """a sheet with a real BOM table (asm.bom_table) and view lines hard against the table's left edge."""
    sh = dwg.Sheet()
    items = [dict(item=i, qty=1, pn=f'P-{i}', desc=f'PART {i} WITH A LONG DESCRIPTION', mfr='', mat='')
             for i in range(1, n + 1)]
    ybot = asm.bom_table(sh, items, dwg.PW - dwg.FRAME_M, 250)   # as on sheet 1: no room right of it
    x0 = dwg.PW - dwg.FRAME_M - sum(asm.BOM_COLS)
    for dx in range(1, 15, 2):                                   # a view's lines right next to the table's left edge
        sh.pl([(x0 - dx, ybot), (x0 - dx, 250)], 'vis')
    return sh, sh.tables[-1]


def _tris(sh):
    from shapely.geometry import Polygon
    return [Polygon(map(tuple, it[1])) for it in sh.items if it[0] == 'pl' and it[2] == 'dim' and it[3] and len(it[1]) == 3]


def test_bom_triangles_never_land_inside_the_table():
    """Plugin problem 2026-12-22 (custom-pdm CPDM-ENC-100-F1 item 13): with the margin right beside the row blocked, the
    D and F triangles were put in the empty DESCRIPTION cell. The whole table is a keep-out now; the triangles stack in
    the margin beside their own row."""
    from shapely.geometry import box
    sh, tb = _bom_sheet()
    assert tb in sh.tables
    row = sh.anch['bom'][13]
    rep = RM.apply(dict(pn='T', rev_marks=[M('D', bom=13), M('F', bom=13)]), [sh], 'F')
    assert rep['rev_marks'] == {'D': 1, 'F': 1} and rep['rev_marks_unplaced'] == []
    tris = _tris(sh)
    assert len(tris) == 2
    for t in tris:
        assert not t.intersects(box(*tb))                                  # never inside the table, cells included
        assert row[1] - 1e-6 <= t.centroid.y <= row[3] + 1e-6              # on its own row's line
        assert t.centroid.x < tb[0]                                        # in the margin left of the table
    assert not tris[0].buffer(RM.GAP / 2).intersects(tris[1])             # side by side, not on top of each other
    assert abs(tris[0].centroid.y - tris[1].centroid.y) < 1e-6


def test_bom_triangle_goes_right_when_the_left_margin_is_full():
    from shapely.geometry import box
    sh = dwg.Sheet()
    items = [dict(item=i, qty=1, pn=f'P-{i}', desc='PART', mfr='', mat='') for i in range(1, 6)]
    x1 = 260.0
    ybot = asm.bom_table(sh, items, x1, 200)
    x0 = x1 - sum(asm.BOM_COLS)
    for x in range(13, int(x0) - 1, 2):                                    # the whole left margin is busy
        sh.pl([(x, 14), (x, 265)], 'vis')
    RM.apply(dict(pn='T', rev_marks=[M('C', bom=3)]), [sh], 'C')
    (t,) = _tris(sh)
    row = sh.anch['bom'][3]
    assert t.centroid.x > x1 and row[1] <= t.centroid.y <= row[3] and not t.intersects(box(x0, ybot, x1, 200))


def test_any_mark_keeps_out_of_tables():
    """a page mark aimed at the middle of a table is pushed outside it, never into a cell."""
    from shapely.geometry import box
    sh, tb = _bom_sheet(8)
    RM.apply(dict(pn='T', rev_marks=[M('B', page=[(tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2])]), [sh], 'B')
    (t,) = _tris(sh)
    assert not t.intersects(box(*tb))


def test_triangle_inside_a_table_fails_the_check():
    """the guard: a triangle drawn inside a table is listed in rev_marks_in_table and fails the build."""
    sh, tb = _bom_sheet(4)
    RM._draw(sh, RM._tri_poly((tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2), 'D')
    hit = RM.in_tables([sh])
    assert hit and hit[0]['sheet'] == 1 and hit[0]['rev'] == 'D'
    with pytest.raises(RM.RevRecordError, match='inside a table'):
        RM.raise_if_problems('T', dict(rev_marks_in_table=hit))
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', bom=2)]), [_bom_sheet(4)[0]], 'B')
    assert rep['rev_marks_in_table'] == []


def _bom_rows(n):
    sh = dwg.Sheet(); sh.tables.append((300, 100, 400, 100 + 8 * n))
    for i in range(1, n + 1):
        sh.anch['bom'][i] = (300, 100 + 8 * (i - 1), 400, 100 + 8 * i)
    return sh


class _V:
    def __init__(s, box): s.box = box
    def bbox(s): return s.box
    def P(s, p): return (p[0], p[1])


def test_one_triangle_per_item_until_they_crowd():
    """the owner, 2026-12-26: "It's okay to place one triangle per individual changed item until it starts getting crowded and
    then it's better to use a leader or an extended bracket { with a leader to show a group of items changed. A tall { is what I
    would use if many adjacent bom items were changed in a single Rev ... a long row of about three or more of them for the
    same Rev it's probably a good idea to consolidate them into one" (DRAWING-RULES 33)."""
    sh = _bom_rows(6)                                                   # two changed rows: one triangle each, as before
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', bom=1), M('B', bom=2)]), [sh], 'B')
    assert rep['rev_marks'] == {'B': 2} and rep['rev_marks_grouped'] == []
    sh = _bom_rows(6); n = len(sh.items)                                # three neighbouring rows: one triangle and a tall bracket
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', bom=i) for i in (2, 3, 4)] + [M('B', bom=6)]), [sh], 'B')
    assert rep['rev_marks'] == {'B': 2} and rep['rev_marks_grouped'] == [dict(rev='B', marks=3, bracket=True, leader=False)]
    assert rep['rev_marks_unplaced'] == [] and rep['rev_marks_in_table'] == []
    brace = next(it[1] for it in sh.items[n:] if it[0] == 'pl' and not it[3])
    assert brace[:, 1].min() == pytest.approx(108.4) and brace[:, 1].max() == pytest.approx(131.6)      # over rows 2 to 4, no further
    assert brace[:, 0].max() < 300 and brace[:, 0].min() > 296                                              # in the margin, never in the table
    grp = min((p for _, p in sh.revtris), key=lambda p: abs(p.centroid.y - 120))
    assert grp.bounds[2] < brace[:, 0].min() and abs((grp.bounds[1] + grp.bounds[3]) / 2 - 120) < 0.5         # at the bracket's point
    assert grp.bounds[2] - grp.bounds[0] == pytest.approx(RM.TRI) and grp.exterior.is_ccw                  # full size, apex up
    sh = _bom_rows(6)                                                   # rows that are not neighbours stay one each
    assert RM.apply(dict(pn='T', rev_marks=[M('B', bom=i) for i in (1, 3, 5)]), [sh], 'B')['rev_marks'] == {'B': 3}
    sh = _bom_rows(6)                                                   # another letter is another group
    assert RM.apply(dict(pn='T', rev_marks=[M('B', bom=i) for i in (1, 2, 3)] + [M('C', bom=2)]), [sh], 'C')['rev_marks'] == {'B': 1, 'C': 1}
    sh = dwg.Sheet()                                                    # two close together: one each; three: one for the group
    assert RM.apply(dict(pn='T', rev_marks=[M('B', page=[100, 100]), M('B', page=[110, 104])]), [sh], 'B')['rev_marks'] == {'B': 2}
    sh = dwg.Sheet()
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', page=[100, 100]), M('B', page=[110, 104]), M('B', page=[120, 100]), M('B', page=[250, 200])]), [sh], 'B')
    assert rep['rev_marks'] == {'B': 2} and rep['rev_marks_grouped'] == [dict(rev='B', marks=3, bracket=False, leader=True)]
    (ld,) = sh.leaders                                                  # the group's triangle points at the changed area with a bent leader
    assert tuple(ld.tip) == pytest.approx((110, 102)) and dwg.lead_problem(ld.path) is None and dwg.leaders_not_bent([sh]) == []
    grp = min((p for _, p in sh.revtris), key=lambda p: p.centroid.distance(__import__('shapely.geometry').geometry.Point(110, 102)))
    assert grp.distance(__import__('shapely.geometry').geometry.Point(*ld.path[-1])) < 1.0                  # the leader ends at the triangle
    sh = dwg.Sheet()                                                    # rev_marks_area 0: never grouped
    assert RM.apply(dict(pn='T', rev_marks_area=0, rev_marks=[M('B', page=[100 + 5 * i, 100]) for i in range(4)]), [sh], 'B')['rev_marks'] == {'B': 4}


def test_a_view_can_carry_one_triangle_for_all_its_changes():
    """the owner, 2026-12-26: "just put a REV marker on The view tile or whatever envelope it takes up in the drawing sheet rather
    than trying to Mark every single individual feature on The view itself"."""
    sh = dwg.Sheet(); sh.pl([(100, 100), (300, 100), (300, 200), (100, 200)], 'vis', closed=True)
    sh.anch['view']['front'] = _V((100, 100, 300, 200))
    at = lambda x, y: M('B', view='front', at=[x, y, 0])
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', view='front'), at(120, 120), at(280, 180)]), [sh], 'B')     # a whole-view mark takes the rest
    assert rep['rev_marks'] == {'B': 1}
    (_, poly), = sh.revtris; c = poly.centroid
    assert not (100 < c.x < 300 and 100 < c.y < 200)                                                         # on the envelope, not on the part


def test_a_smaller_triangle_where_the_full_size_has_no_room():
    """the owner, 2026-12-26: "You can scale them down if they need to be smaller"."""
    sh = dwg.Sheet()                                                       # a free band only 6.4 mm high across the sheet
    sh.keepout = [('wall', (0, 0, 500, 146.8)), ('wall', (0, 153.2, 500, 300))]
    rep = RM.apply(dict(pn='T', rev_marks=[M('B', page=[200, 150])]), [sh], 'B')
    assert rep['rev_marks'] == {'B': 1} and sh.revtris[0][1].bounds[2] - sh.revtris[0][1].bounds[0] == pytest.approx(RM.SMALL)


def test_a_triangle_keeps_clear_of_dimension_and_extension_lines():
    sh = dwg.Sheet(); sh.ext((100, 150), (200, 150))                     # an extension line right where the triangle would sit
    RM.apply(dict(pn='T', rev_marks=[M('B', page=[150, 144])]), [sh], 'B')
    from shapely.geometry import LineString
    assert sh.revtris[0][1].distance(LineString([(100, 150), (200, 150)])) >= RM.DIM_CLEAR - 1e-6
