"""Slow assembly drawings (drawing/viewjobs.py): the user is asked first, and a drawing made with several views at once or from kept
views is the same drawing, line for line, as one made the ordinary way."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'drawing'))
import asm, dwg, viewjobs as VJ  # noqa: E402,E401
from build123d import Align, Axis, Box, Compound, Cylinder, Pos, Rot, chamfer  # noqa: E402

UP = (Align.CENTER, Align.CENTER, Align.MIN)


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setenv('HBCAD_VIEWS_HOME', str(tmp_path / 'kept')); monkeypatch.setenv('DRAWING_INITIALS', 'TP')
    for k in ('HBCAD_DRAW_SPEED', 'HBCAD_RUN_DIR'): monkeypatch.delenv(k, raising=False)


def spec(lid=3, **more):
    """a small enclosure with every kind of view: turned and moved parts, a lid taken off, a label view and install steps."""
    base = Box(120, 80, 30, align=UP) - Pos(0, 0, 3) * Box(114, 74, 30, align=UP) - [Pos(x, 0, 15) * Rot(90, 0, 0) * Cylinder(3, 100) for x in (-40, -20, 0, 20)]
    stud = Cylinder(2, 8, align=UP); stud = chamfer(stud.edges().sort_by(Axis.Z)[-1:], .5)
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', mat='5052', shapes=base.solids()),
             dict(item=2, qty=1, pn='P-2', desc='LID', mat='5052', shapes=(Pos(0, 0, 30) * Box(120, 80, lid, align=UP)).solids()),
             dict(item=3, qty=2, pn='P-3', desc='BOARD', mat='FR4', shapes=[(Pos(x, 5, 3) * Rot(0, 0, 17.3) * Box(30, 40, 2, align=UP)).solids()[0] for x in (-30, 25)]),
             dict(item=4, qty=4, pn='P-4', desc='STUD', mat='STEEL', shapes=[Pos(x, y, 5) * Rot(0, 0, 31) * stud for x in (-40, 40) for y in (-25, 25)])]
    return dict(title='BOX', pn='SPD-1', units='mm', items=items, revs=[('A', 'Initial', '', 'TP')], open_hide=[2], exploded=dict(move=[(2, (0, 0, 60))]),
                label_views=[dict(view='top', hide=[2], labels=[dict(item=3, text='MAIN')])],
                asked_for=dict(build_steps='TP'), stage_sheets=[[dict(no=1, title='BOARDS', base=[1], move=[(3, (0, 0, 50)), (4, (0, 0, 80))]), dict(no=2, title='LID', base=[1, 3, 4], move=[(2, (0, 0, 50))])]], **more)


def drawn(monkeypatch, out, s):
    """(everything on every sheet, the check report) of a build."""
    got = []; real = asm.render
    monkeypatch.setattr(asm, 'render', lambda sheets, *a, **k: (got.extend(list(sh.items) for sh in sheets), real(sheets, *a, **k))[1])
    asm.make_assembly(s, str(out)); monkeypatch.setattr(asm, 'render', real)
    ck = json.loads(out.with_suffix('.checks.json').read_text()); [ck.pop(k, None) for k in ('pdf_sha', 'pdf')]
    return got, ck


def same(a, b):
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray): return np.array_equal(a, b)      # to the last bit
    if isinstance(a, (list, tuple)): return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def pixels(pdf):
    import pymupdf
    with pymupdf.open(pdf) as d: return [p.get_pixmap(dpi=110).samples for p in d]


def test_the_same_drawing_at_once_and_from_kept_views(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(VJ, '_budget', lambda running=0, ram=0: (2, 8 * VJ.GB))
    plain, ck = drawn(monkeypatch, tmp_path / 'plain.pdf', spec(speed='normal')); assert not (tmp_path / 'kept').exists()
    fast, ck1 = drawn(monkeypatch, tmp_path / 'fast.pdf', spec(speed='fast')); said = capsys.readouterr().out
    assert '0 view(s) kept from an earlier build, 9 drawn ahead, up to 2 at once' in said
    # a second build draws nothing: every view, the exploded ones and the install steps too, is found again
    monkeypatch.setattr(dwg, 'project', lambda *a, **k: pytest.fail('drew a view again'))
    again, ck2 = drawn(monkeypatch, tmp_path / 'again.pdf', spec(speed='fast'))
    assert '9 view(s) kept from an earlier build, 0 drawn ahead' in capsys.readouterr().out
    assert same(plain, fast) and same(plain, again) and ck == ck1 == ck2
    assert pixels(tmp_path / 'plain.pdf') == pixels(tmp_path / 'fast.pdf') == pixels(tmp_path / 'again.pdf')


def test_only_views_with_a_changed_part_are_drawn_again(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(VJ, '_budget', lambda running=0, ram=0: (1, 0))      # no room for two: one after the other, still kept
    drawn(monkeypatch, tmp_path / 'a.pdf', spec(speed='fast')); capsys.readouterr()
    n = []; real = dwg.project
    monkeypatch.setattr(dwg, 'project', lambda *a, **k: (n.append(a[1]), real(*a, **k))[1])
    new, _ = drawn(monkeypatch, tmp_path / 'b.pdf', spec(lid=4, speed='fast'))
    assert '3 view(s) kept' in capsys.readouterr().out and len(n) == 6      # lid off, the label view and step 1 have no lid
    plain, _ = drawn(monkeypatch, tmp_path / 'c.pdf', spec(lid=4, speed='normal'))
    assert same(new, plain)


def test_a_slow_drawing_asks_and_a_quick_one_does_not(tmp_path, monkeypatch):
    drawn(monkeypatch, tmp_path / 'quick.pdf', spec()); assert not (tmp_path / 'kept').exists()
    monkeypatch.setattr(VJ, 'ASK_MINUTES', 0); monkeypatch.setattr(VJ, '_budget', lambda running=0, ram=0: (3, 8 * VJ.GB))
    with pytest.raises(VJ.SpeedQuestion) as e: asm.make_assembly(spec(), str(tmp_path / 'slow.pdf'))
    assert e.value.key == 'speed' and e.value.choices[0].startswith('fast (draw up to 3 views at once') and e.value.choices[1].startswith('normal')
    assert not (tmp_path / 'slow.pdf').exists() and len(list((tmp_path / 'kept').glob('*.view'))) == 1 and VJ._RUN is None
    drawn(monkeypatch, tmp_path / 'no.pdf', spec(speed='normal'))      # answered: not asked again
    monkeypatch.setenv('HBCAD_DRAW_SPEED', 'normal'); drawn(monkeypatch, tmp_path / 'env.pdf', spec())
    with pytest.raises(ValueError, match='use one of fast, normal'): asm.make_assembly(spec(speed='turbo'), str(tmp_path / 'x.pdf'))


def test_a_view_that_fails_or_a_damaged_file_is_drawn_the_ordinary_way(tmp_path, monkeypatch, capsys):
    b = Compound(spec()['items'][0]['shapes']); how = VJ._how('iso', dwg.view_defl(b), dwg.SOFT_EDGE_DEG, None); f = VJ.home() / (VJ._name(VJ._brep(b), how) + '.view')
    plain = dwg.View(b, 'iso', 1.0); f.parent.mkdir(parents=True); f.write_bytes(b'PK\x03\x04 cut short')
    monkeypatch.setattr(VJ, '_budget', lambda running=0, ram=0: (2, 8 * VJ.GB)); monkeypatch.setattr(sys, 'executable', '/bin/false' if os.name != 'nt' else sys.executable)
    with VJ.session():
        VJ.start(dict(pn='X', speed='fast'), lambda: [(b, 'iso', None), (b, 'top', None)]); v = dwg.View(b, 'iso', 1.0)
    assert same(plain.vis, v.vis) and same(plain.tan, v.tan) and plain.stats == v.stats and VJ._read(f)
    if os.name != 'nt': assert capsys.readouterr().out.count('did not finish in its own process') == 2


def test_the_memory_limit_stops_the_newest_and_finishes_later(monkeypatch, capsys):
    b = Compound(spec()['items'][0]['shapes']); monkeypatch.setattr(VJ, '_budget', lambda running=0, ram=0: (3, 3 * VJ.GB))
    monkeypatch.setattr(VJ, '_memory', lambda p: 2 * VJ.GB)      # each takes far more than guessed: two are over the limit
    with VJ.session(): VJ.start(dict(pn='X', speed='fast'), lambda: [(b, v, None) for v in ('front', 'top', 'iso')])
    assert '3 drawn ahead' in capsys.readouterr().out and len(list(VJ.home().glob('*.view'))) == 3
    monkeypatch.setattr(VJ, '_budget', lambda running=0, ram=0: (3, .6 * VJ.GB))      # no room for two: nothing is started
    with VJ.session(): VJ.start(dict(pn='X', speed='fast'), lambda: [(b, v, None) for v in ('right', 'left')])
    assert '0 drawn ahead, up to 0 at once' in capsys.readouterr().out


def test_room_comes_from_the_computer_or_the_job(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / 'tools'))
    import job_budget as JB
    monkeypatch.setattr(JB, 'snapshot', lambda own=0, host=True: JB.Snapshot(cores=14, ram_avail=30 * JB.GB, ram_total=32 * JB.GB, load=0.0))
    n, ram = VJ._budget(); assert n == 4 and 9 * JB.GB < ram < 11 * JB.GB      # 40 % of what is left after the reserve
    (tmp_path / 'status.json').write_text(json.dumps(dict(ram_bytes=5 * JB.GB)))
    monkeypatch.setenv('HBCAD_RUN_DIR', str(tmp_path)); monkeypatch.setenv('OMP_NUM_THREADS', '2')
    assert VJ._budget() == (2, 5 * JB.GB)


def test_a_4_core_cloud_machine_draws_views_side_by_side(monkeypatch, capsys):
    """reported 2026-12-27: with a yes to 'fast' such a machine still drew 0 views ahead."""
    sys.path.insert(0, str(ROOT / 'tools'))
    import job_budget as JB
    for k in ('HBCAD_SHARE', 'HBCAD_RESERVE_CORES', 'HBCAD_RESERVE_RAM_GB', 'HBCAD_MAX_THREADS'): monkeypatch.delenv(k, raising=False)
    b = Compound(spec()['items'][0]['shapes']); on = {}
    monkeypatch.setattr(JB, 'snapshot', lambda own=0, host=True: JB.Snapshot(cores=4, ram_avail=15 * JB.GB, ram_total=16 * JB.GB, load=0.0, **on))
    with VJ.session(): VJ.start(dict(pn='X', speed='fast'), lambda: [(b, v, None) for v in ('front', 'top', 'iso')])
    assert '0 drawn ahead, up to 0 at once' in capsys.readouterr().out      # a PC that size: the user's programs keep the cores
    on['cloud'] = True
    with VJ.session(): VJ.start(dict(pn='X', speed='fast'), lambda: [(b, v, None) for v in ('front', 'top', 'iso')])
    assert '3 drawn ahead, up to 3 at once' in capsys.readouterr().out


def test_old_views_go(tmp_path):
    k = tmp_path / 'k'; k.mkdir(); now = 1e9
    for name, days in (('new.view', 1), ('old.view', 90), ('half.tmp', 2), ('mine.txt', 900)):
        (k / name).write_bytes(b'x'); os.utime(k / name, (now - days * 86400,) * 2)
    VJ.prune(k, now); assert sorted(p.name for p in k.iterdir()) == ['mine.txt', 'new.view']


def test_a_part_is_looked_at_once_however_often_it_is_drawn(monkeypatch):
    """the check for mesh bodies and very small parts asks about every solid in every view; copies and moved copies are the same part."""
    n = []; real = dwg.mesh_made; monkeypatch.setattr(dwg, 'mesh_made', lambda s: (n.append(1), real(s))[1])
    stud = chamfer(Cylinder(.5, 2).edges().sort_by(Axis.Z)[-1:], .1); dwg.forget_solids()
    c = Compound([Box(200, 80, 5), *(Pos(x, 0, 9) * stud for x in range(5)), Pos(0, 20, 9) * Rot(0, 0, 30) * stud])
    assert dwg.outline_solids(c) == dwg.outline_solids(c.moved(Pos(0, 0, 50))) == {i: 'small' for i in range(1, 7)}
    assert len(n) == 3      # the plate, the stud, and the stud turned
    dwg.forget_solids(); assert not dwg._MESH_FACTS.d and not dwg._SOLID_FACTS.d
