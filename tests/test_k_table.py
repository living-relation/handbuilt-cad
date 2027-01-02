"""The user's own K factor table (DRAWING-RULES 83a; the owner, 2026-12-26: "stick with a general rule of thumb but allow
the user to change it as needed"): where the file is found, which row wins, the order part K > model K > table > usual
K, and that a drawing with no table and no K reads exactly as before."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402
import ktable as KT  # noqa: E402
import sheetmetal as SM  # noqa: E402

IN = 25.4
T16 = .0598 * IN
BEND = [dict(id='B1', angle=90, p0=(0, 0), p1=(0, 9), dir='UP')]


def _table(tmp_path, text, name=KT.FILE):
    p = tmp_path / name
    p.write_text(text, encoding='utf-8')
    return str(p)


def _spec(tmp_path=None, material='Steel', t=T16, **sm):
    if tmp_path is not None:
        sm.setdefault('k_table', os.path.join(str(tmp_path), KT.FILE))
    else:
        sm.setdefault('k_table', False)
    return dict(units='in', sheet_metal=dict(material=material, cut='laser', thickness_mm=t, bends=BEND, radius=1.5, **sm))


def _run(spec):
    dwg.set_units('in'); SM.part_setup(spec)
    return spec['sheet_metal']['_g'], ' '.join(spec['notes'])


def test_no_table_and_no_k_uses_the_usual_k(tmp_path, monkeypatch):
    monkeypatch.delenv(KT.ENV, raising=False); monkeypatch.delenv('MODELS_DIR', raising=False)
    monkeypatch.chdir(tmp_path)
    spec = dict(units='in', sheet_metal=dict(material='Steel', cut='laser', thickness_mm=T16, bends=BEND, radius=1.5))
    g, said = _run(spec)
    assert g['k'] == .40 and g['k_from'] == 'assumed' and g['k_table'] is None and not g['k_given']
    assert 'K =' not in said and 'ASSUMED' not in said


def test_order_part_k_then_model_k_then_table_then_usual(tmp_path):
    _table(tmp_path, 'material,thickness,k\nsteel,,0.44\n')
    g, said = _run(_spec(tmp_path, k=.33, model_k=.36))
    assert (g['k'], g['k_from'], g['k_given']) == (.33, 'engineer', True)
    g, said = _run(_spec(tmp_path, model_k=.36))
    assert (g['k'], g['k_from'], g['k_given']) == (.36, 'model', True) and 'K =' not in said
    g, said = _run(_spec(tmp_path))
    assert (g['k'], g['k_from']) == (.44, 'table') and g['k_table'].endswith('k-factors.csv line 2')
    g, said = _run(_spec(tmp_path, material='Stainless Steel', t=.0625 * IN))      # no row for stainless
    assert (g['k'], g['k_from'], g['k_table']) == (.45, 'assumed', None)
    g, _ = _run(_spec(None))                                                        # k_table False: no table at all
    assert (g['k'], g['k_from']) == (.40, 'assumed')


def test_the_models_k_is_looked_for_first(tmp_path):
    """rule 83b (the owner, 2027-01-02: "It must come from the model by default if it's there"): a K from the table or the usual K holds the
    drawing until someone has looked in the model; None says that it has none."""
    import gate
    _table(tmp_path, 'steel,,0.44\n')
    def left(**sm):
        spec = _spec(tmp_path, **sm); _run(spec); return spec['sheet_metal']['_k_problem']
    for sm in (dict(model_k=.36), dict(k=.33), dict(model_k=None)):
        assert left(**sm) == []
    got = left(); assert len(got) == 1 and 'K factor table' in got[0]
    assert 'usual one' in left(k_table=False)[0]
    o, = gate.found(dict(sheet_metal=dict(k_not_looked_for=got)))
    assert o['rule'] == '83b' and o['when'] == gate.REVIEW and 'model_k' in o['fix']


def test_closest_row_wins(tmp_path):
    p = _table(tmp_path, '# my shop\nmaterial,thickness,k\nany,,0.30\nany,1.5 mm,0.31\nsteel,,0.32\nsteel,16 GA,0.33\n'
                         'cold rolled,,0.34\ncold rolled,16 GA,0.35\n5052,,0.36\naluminum,0.090 in,0.37\n')
    rows = KT.read(p); k = lambda mk, t: (KT.lookup(rows, mk, t) or {}).get('k')
    assert k('steel_cr', T16) == .35 and k('steel_cr', 3.0) == .34           # its own metal: at its thickness, then any
    assert k('steel_hr', T16) == .33 and k('galv', 2.0) == .32               # plain steel covers the steels
    assert k('stainless', 1.5) == .31 and k('stainless', 2.0) == .30 and k('copper', 3.0) == .30     # any
    assert k('aluminum', .090 * IN) == .37 and k('aluminum', 2.0) == .36
    assert k('al6061', .090 * IN) == .37 and k('al6061', 2.0) == .30         # plain aluminum covers 6061; a 5052 row names a grade, so it does not
    assert k('steel', T16) == .33
    assert KT.lookup(KT.read(_table(tmp_path, 'steel,,0.41\nsteel,,0.43\n', 'b.csv')), 'steel', 1.0)['k'] == .43   # later line


def test_a_metal_with_no_usual_k_takes_the_tables(tmp_path):
    sp = _spec(None, material='Copper', t=3.0, stock='sheet', nonstandard=True); g, _ = _run(sp); sm = sp['sheet_metal']
    assert g['k'] is None and 'no K is known' in sm['_k_problem'][0]           # drawn without an allowance, never a made-up K
    _table(tmp_path, 'copper,,0.40\n')
    g, _ = _run(_spec(tmp_path, material='Copper', t=3.0, stock='sheet', nonstandard=True))
    assert (g['k'], g['k_from']) == (.40, 'table')


def test_excel_shapes_are_read(tmp_path):
    assert KT.read(_table(tmp_path, '\ufeffmaterial;thickness;k\r\n"steel";"16 GA";"0.41"\r\n;;\r\n', 'a.csv'))[0]['k'] == .41
    assert KT.read(_table(tmp_path, 'Material\tThickness\tK\nany\t\t.5\n', 'b.csv'))[0]['material'] is None


@pytest.mark.parametrize('text, says', [
    ('steel,0.06,0.4\n', 'needs its unit'), ('steel,,\n', 'three values'), ('steel,,abc\n', 'not a number'),
    ('steel,,1.2\n', 'out of range'), ('unobtainium,,0.4\n', 'not a metal'), ('any,16 GA,0.4\n', 'needs its metal'),
    ('aluminum,16 GA,0.4\n', 'not a standard')])
def test_a_bad_line_stops_with_its_line_number(tmp_path, text, says):
    p = _table(tmp_path, 'material,thickness,k\n' + text)
    with pytest.raises(KT.KTableError, match=says) as e:
        KT.read(p)
    assert 'line 2' in str(e.value)
    with pytest.raises(SM.GaugeError, match='83a'):                           # and the drawing stops, the K is never dropped
        _run(_spec(tmp_path))


def test_where_the_file_is_found(tmp_path):
    repo = tmp_path / 'proj'; (repo / '.git').mkdir(parents=True); (repo / 'cad').mkdir()
    models = tmp_path / 'models'; models.mkdir()
    env = {'MODELS_DIR': str(models)}; root = str(tmp_path / 'noroot'); starts = [str(repo / 'cad')]
    assert KT.find({}, env, root, starts) is None
    m = _table(models, 'any,,0.4\n'); assert KT.find({}, env, root, starts) == m             # models home
    p = _table(repo, 'any,,0.4\n'); assert KT.find({}, env, root, starts) == os.path.realpath(p)   # the project wins
    e = _table(tmp_path, 'any,,0.4\n', 'shop.csv'); env[KT.ENV] = e
    assert KT.find({}, env, root, starts) == e                                               # then the environment
    s = _table(tmp_path, 'any,,0.4\n', 'job.csv')
    assert KT.find({'sheet_metal': {'k_table': s}}, env, root, starts) == s                  # then the spec
    assert KT.find({'sheet_metal': {'k_table': False}}, env, root, starts) is None
    with pytest.raises(KT.KTableError, match='not there'):
        KT.find({'sheet_metal': {'k_table': str(tmp_path / 'gone.csv')}}, env, root, starts)
    (tmp_path / 'noroot').mkdir(); (tmp_path / 'noroot' / 'local.toml').write_text(f"[paths]\nmodels_dir = '{models}'\n")
    assert KT.find({}, {}, root, [str(tmp_path)]) == m                                       # local.toml [paths] models_dir


def test_never_a_table_inside_the_plugin():
    """the plugin ships only the starter (templates/k-factors.csv, every row a comment); its own folder is never searched."""
    assert KT.read(KT.TEMPLATE) == []
    root = os.path.join(HERE, '..')
    assert not os.path.exists(os.path.join(root, KT.FILE))
    assert KT.find({}, {}, str(root), [os.path.join(root, 'drawing')]) is None


def test_the_model_unfolds_with_the_tables_k(tmp_path):
    """the blank is laid out with the same K the sheet prints: a table row picked by the model's own thickness."""
    import unfold as U
    sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
    import geom as G
    body = G.bracket()
    seen = []
    a = U.unfold(body, .30); b = U.unfold(body, lambda t: seen.append(t) or .50)
    assert seen and seen[0] == pytest.approx(a.t_mm, abs=.01)
    assert b.flat.bounding_box().size.X + b.flat.bounding_box().size.Y > a.flat.bounding_box().size.X + a.flat.bounding_box().size.Y
