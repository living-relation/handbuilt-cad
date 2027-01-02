"""The sheet shows the flat pattern the designer's model holds (DRAWING-RULES 86a; the owner, 2027-01-02: "flat patterns are contained in
the model. Every bent part gets a flat pattern in the model which must be shown in the drawing")."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("drawing", "tools", os.path.join("tools", "checks"), os.path.join("examples", "sheetmetal"))]
sys.path.insert(0, HERE)
from build123d import Box, Cylinder, Location, Pos, Rot, export_step, import_step  # noqa: E402
import gate  # noqa: E402
import geom as G  # noqa: E402
import modelflat as MF  # noqa: E402
import sheetmetal as SM  # noqa: E402
from test_unfold import K, UPZ, _spec, tray  # noqa: E402

STUD = Pos(50, 40, 1.5) * Cylinder(4, 12, align=UPZ)       # fused to the sheet: the program can't unfold such a part


def _with_flat(tmp_path, solid, k=K, shown=None, edit=None, **sm):
    """a spec whose STEP is `shown` (else solid), with the flat pattern of `solid` beside it as its CAD program would export it."""
    sp = _spec(tmp_path, solid, **sm); path = MF.save(sp['file'], k); rec = json.load(open(path))
    if shown is not None:
        export_step(shown, sp['file']); rec['formed'] = dict(volume_mm3=shown.volume, area_mm2=shown.area)
    if edit:
        edit(rec)
    json.dump(rec, open(path, 'w'))
    return sp, path


def _open(sm):
    return gate.found(dict(sheet_metal=dict(flat_not_the_models=sm['_flat_problem'])))


def test_the_models_flat_and_its_k_are_found_beside_the_step(tmp_path):
    sp, _ = _with_flat(tmp_path, tray(), .47); g = SM.part_setup(sp); sm = sp['sheet_metal']
    assert sm['_unfold'] == dict(source='model_flat', file='part-flat.json', checked_against_model=True, reason=None, warnings=[])
    assert g['k'] == .47 and g['k_from'] == 'model' and sm['_k_problem'] == [] and _open(sm) == []
    SM.part_setup(sp)                                      # drawn twice: read again, the same
    assert sm['_unfold']['source'] == 'model_flat' and len(sm['bends']) == 3


def test_a_part_the_program_cannot_unfold_shows_the_models_flat(tmp_path):
    """before: the formed part alone, and the flat pattern sheet left out."""
    import fitz
    import part
    sp, _ = _with_flat(tmp_path, tray(), shown=tray() + STUD); pdf = str(tmp_path / 's.pdf'); part.make_part(sp, pdf)
    ck = json.load(open(tmp_path / 's.checks.json')); txt = fitz.open(pdf)[1].get_text()
    assert ck['sheets'] == 2 and ck['layout_overlaps'] == [] and 'FLAT PATTERN' in txt and 'BEND TABLE' in txt and '3× ⌀0.24 THRU' in txt
    assert ck['sheet_metal']['unfold']['source'] == 'model_flat' and ck['sheet_metal']['unfold']['reason'] is None
    plain = _spec(tmp_path, tray(), k=K); SM.part_setup(plain); own = plain['sheet_metal']['_model']; sm = sp['sheet_metal']
    for p in ((30, 30), (0, 60), (100, 90), (60, 2), (150, 100)):      # which places hang on a bend, as the program's own unfolding says
        assert sm['_across'](p) == own.across(p), p


def test_the_models_flat_wins_over_the_one_worked_out_here(tmp_path):
    """a bend table in the CAD program can make another blank than the K formula: the model's is the one drawn."""
    sp = _spec(tmp_path, tray()); path = MF.save(sp['file'], .30)
    rec = json.load(open(path)); rec['k'] = .44; json.dump(rec, open(path, 'w')); SM.part_setup(sp); sm = sp['sheet_metal']
    want = import_step(str(tmp_path / 'part-flat.step')).bounding_box().size
    assert SM.load_flat(sm).bounding_box().size.X == pytest.approx(want.X, abs=1e-6)
    assert sm['_unfold']['source'] == 'model_flat' and 'the model unfolds to' in sm['_unfold']['differs'][0] and _open(sm) == []


def test_a_flat_that_lies_anywhere_in_the_model_is_laid_square(tmp_path):
    loc = Location((30, -20, 55), (90, 0, 37)); flat, _, bends = G.flat()
    at = lambda p: [*(loc * Pos(*p, G.T)).position]
    export_step(flat.moved(loc), str(tmp_path / 'p-flat.step')); top = (loc * Pos(0, 0, 1)).position - loc.position
    rec = dict(format=MF.FORMAT, step='p-flat.step', top=[*top], bends=[dict(p0=at(b['p0']), p1=at(b['p1']), up=b['dir'] == 'UP', angle=b['angle']) for b in bends])
    json.dump(rec, open(tmp_path / 'p-flat.json', 'w')); got = MF.load(str(tmp_path / 'p-flat.json')); a, b = got['flat'].bounding_box(), flat.bounding_box()
    assert sorted((a.size.X, a.size.Y)) == pytest.approx(sorted((b.size.X, b.size.Y)), abs=1e-4) and a.size.Z == pytest.approx(G.T, abs=1e-4)
    assert [*a.min] == pytest.approx([0, 0, 0], abs=1e-6) and len(got['bends']) == 3
    r = SM.flat_side(max(got['flat'].faces(), key=lambda f: f.center().Z), got['bends'], max(flat.faces(), key=lambda f: f.center().Z), bends)
    assert r == 'same'


def test_a_flat_made_from_the_other_face_is_turned_over(tmp_path):
    """in CAD either face can be held still; the sheet is the same (tried in Fusion 2707.1.38: the bends come mirrored, UP as DOWN)."""
    def over(rec):
        t = rec['thickness_mm']; f = tmp_path / 'part-flat.step'; export_step(Location((0, 0, t), (0, 180, 0)) * import_step(str(f)), str(f))
        for b in rec['bends']:
            b.update(up=not b['up'], p0=[-b['p0'][0], b['p0'][1], t], p1=[-b['p1'][0], b['p1'][1], t])
    (tmp_path / 'z').mkdir(); plain, _ = _with_flat(tmp_path / 'z', tray()); SM.part_setup(plain)
    sp, _ = _with_flat(tmp_path, tray(), edit=over); SM.part_setup(sp); sm = sp['sheet_metal']
    assert sm['_unfold']['warnings'] == [] and _open(sm) == [] and sm['bends'] == plain['sheet_metal']['bends']


def test_a_model_without_a_flat_pattern_is_drawn_as_it_is(tmp_path, capsys):
    """the owner, 2027-01-02: "If the model has none, there is nothing for the drawing to ask for"."""
    import fitz
    import part
    sp = _spec(tmp_path, tray(), model_flat=None); pdf = str(tmp_path / 'a.pdf'); part.make_part(sp, pdf); txt = ''.join(p.get_text() for p in fitz.open(pdf))
    ck = json.load(open(tmp_path / 'a.checks.json')); said = capsys.readouterr().out
    assert ck['sheets'] == 1 and 'FLAT PATTERN' not in txt and 'BEND TABLE' not in txt and '⌀0.24' in txt      # its holes are on the formed part
    assert not [o for o in gate.found(ck) if o['rule'] in ('86a', '83b', '78')] and 'ASK' not in said and 'sheet_metal' not in said
    assert ck['sheet_metal']['unfold']['model_has_none'] and ck['sheet_metal']['unfold']['source'] is None
    for sp in (_with_flat(tmp_path, tray(), edit=lambda r: r.update(step=None, why='the model has no flat pattern'))[0],      # the export says so
               _spec(tmp_path, tray(), model_flat=None, flat=G.flat()[0], bends=G.flat()[2])):                                                          # and a typed one stands in for nothing
        for _ in range(2):                                 # drawn twice, the same
            SM.part_setup(sp); sm = sp['sheet_metal']; assert sm['flat'] is None and sm['_no_blank'] == 'the model has no flat pattern' and _open(sm) == []


def test_a_flat_plate_gets_no_flat_pattern(tmp_path, capsys):
    """the owner, 2027-01-02: "A flat plate is a flat plate. Only bent parts gets flat patterns"."""
    import fitz
    import part
    plate = Pos(50, 40, .75) * (Box(100, 80, 1.5) - Pos(20, 0, 0) * Box(30, 20, 9) - Pos(-30, 0, 0) * Cylinder(3, 9))
    sp = _spec(tmp_path, plate); pdf = str(tmp_path / 'f.pdf'); part.make_part(sp, pdf); txt = ' '.join(fitz.open(pdf)[0].get_text().split()); ck = json.load(open(tmp_path / 'f.checks.json'))
    assert ck['sheets'] == 1 and not any(w in txt for w in ('FLAT PATTERN', 'BEND', 'FORMED')) and {'2.17', '3.35', '1.18', '1.97'} <= set(txt.split())
    assert ck['sizes_missing'] == [] and not [o for o in gate.found(ck) if o['rule'] in ('86a', '83b', '78')] and 'export' not in capsys.readouterr().out.lower()
    assert SM.is_flat_plate(Rot(20, 30, 0) * (plate + Pos(50, 40, 1.5) * Cylinder(4, 12, align=UPZ))) and not SM.is_flat_plate(tray())      # a stud is no bend
    bar = _spec(tmp_path, Pos(50, 7.5, 1.5) * Box(100, 15, 3), stock='bar', cut='saw'); SM.part_setup(bar); assert bar['sheet_metal']['_g']['width_mm'] == 15


def test_cut_outs_and_notches_are_sized_on_the_formed_part(tmp_path, monkeypatch):
    """with no flat pattern sheet nothing else gives their places; they were left off and the drawing read ready."""
    import fitz
    import part
    sp = lambda: _spec(tmp_path, tray() - Pos(95, 60, 0) * Box(20, 14, 30), model_flat=None); pdf = str(tmp_path / 'c.pdf')
    missing = lambda: [q for q in json.load(open(tmp_path / 'c.checks.json'))['sizes_missing'] if 'cut edge' in q['text']]
    part.make_part(sp(), pdf); txt = fitz.open(pdf)[0].get_text().split()
    assert {'3.48', '4.27', '2.22', '2.78', '2.26', '2.74', '0.22'} <= set(txt) and missing() == []      # the cut-out's four sides, the notch
    monkeypatch.setattr(SM, 'cut_ordinates', lambda *a: []); part.make_part(sp(), pdf); assert len(missing()) >= 6      # one left off holds the drawing


def test_nobody_looked_for_the_models_flat_stays_open(tmp_path, capsys):
    import part
    sp = _spec(tmp_path, tray(), k=K); part.make_part(sp, str(tmp_path / 'a.pdf')); o, = _open(sp['sheet_metal'])      # drawn all the same
    assert 'nobody looked' in o['text'] and o['when'] == gate.REVIEW and "'model_flat': None" in o['fix'] and 'designer' not in o['fix']
    assert 'ASK' not in capsys.readouterr().out and json.load(open(tmp_path / 'a.checks.json'))['sheet_metal']['flat_not_the_models']
    sp, _ = _with_flat(tmp_path, tray(), shown=tray() + STUD); os.remove(MF.beside(sp['file'])); SM.part_setup(sp)
    assert 'there is no flat pattern on the drawing' in _open(sp['sheet_metal'])[0]['text']


def test_a_flat_of_another_version_is_not_drawn(tmp_path):
    sp, _ = _with_flat(tmp_path, tray()); export_step(tray() - Pos(50, 40, 0) * Cylinder(6, 10), sp['file']); SM.part_setup(sp); sm = sp['sheet_metal']
    assert sm['_unfold']['source'] == 'model' and 'another version' in _open(sm)[0]['text']


def test_a_broken_file_says_so(tmp_path):
    sp, path = _with_flat(tmp_path, tray()); os.remove(tmp_path / 'part-flat.step')
    with pytest.raises(MF.FlatFileError, match='not beside it'):
        SM.part_setup(sp)
    open(path, 'w').write('{')
    with pytest.raises(MF.FlatFileError, match='Export it again'):
        SM.part_setup(sp)
    with pytest.raises(MF.FlatFileError, match='no file'):
        SM.part_setup(_spec(tmp_path, tray(), model_flat=str(tmp_path / 'none.json')))


def test_a_filed_flat_pattern_is_no_part_of_its_own(tmp_path):
    import release_structure as rs
    sp, path = _with_flat(tmp_path, tray()); flat = tmp_path / 'part-flat.step'
    assert rs.flat_of(flat) == tmp_path / 'part.step'
    os.remove(path); assert rs.flat_of(flat) is None
