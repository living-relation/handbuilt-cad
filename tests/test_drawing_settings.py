"""Title-block company (name or logo picture) comes from the spec, env or local.toml [drawing], with a neutral default;
there is no project name any more (DRAWING-RULES 43, the owner 2026-12-21). DRAWN is never defaulted here."""
import importlib.util, os

_p = os.path.join(os.path.dirname(__file__), '..', 'drawing', 'settings.py')
_s = importlib.util.spec_from_file_location('drawing_settings', _p)
S = importlib.util.module_from_spec(_s)
_s.loader.exec_module(S)


def test_neutral_defaults_without_local_toml(tmp_path):
    assert S.title_defaults(str(tmp_path), environ={}) == {'company': 'COMPANY', 'logo': ''}


def test_local_toml_then_env(tmp_path):
    (tmp_path / 'local.toml').write_text('[drawing]\ncompany = "ACME"\nlogo = "art/logo.png"\n')
    d = S.title_defaults(str(tmp_path), environ={})
    assert d == {'company': 'ACME', 'logo': os.path.join(str(tmp_path), 'art/logo.png')}   # relative = from the repo root
    d = S.title_defaults(str(tmp_path), environ={'DRAWING_COMPANY': 'OTHER', 'DRAWING_LOGO': '/x/l.png'})
    assert d == {'company': 'OTHER', 'logo': '/x/l.png'}


def test_spec_values_win(tmp_path):
    (tmp_path / 'local.toml').write_text('[drawing]\ncompany = "ACME"\n')
    i = S.title_info({'title': 'T', 'company': 'JOB CO', 'drawn': None}, str(tmp_path), environ={})
    assert i['company'] == 'JOB CO' and not i.get('drawn') and i['title'] == 'T'
    assert 'project' not in S.title_info({}, str(tmp_path), environ={})


def test_engine_has_no_hardcoded_names():
    root = os.path.join(os.path.dirname(__file__), '..', 'drawing')
    for f in ('dwg.py', 'part.py', 'asm.py'):
        src = open(os.path.join(root, f), encoding='utf-8').read()
        assert 'SteveCAD' not in src and 'ST185' not in src, f


def test_company_false_is_an_explicit_blank(tmp_path):
    """Plugin problem 2026-12-22 (custom-pdm): an empty company printed the placeholder COMPANY. company=False now asks
    for a blank box and stops the lookup; '' and None still mean 'not set' and fall through to the default."""
    env = {'DRAWING_COMPANY': 'ENVCO'}
    assert S.title_info({'company': False}, str(tmp_path), environ={})['company'] is False
    assert S.title_info({'company': False}, str(tmp_path), environ=env)['company'] is False     # spec wins over env
    assert S.title_info({'company': ''}, str(tmp_path), environ={})['company'] == 'COMPANY'
    assert S.title_info({'company': None}, str(tmp_path), environ=env)['company'] == 'ENVCO'
    (tmp_path / 'local.toml').write_text('[drawing]\ncompany = false\n')
    assert S.title_info({}, str(tmp_path), environ={})['company'] is False
    assert S.title_info({}, str(tmp_path), environ=env)['company'] == 'ENVCO'                   # env still beats local.toml
    assert S.company_text({'company': False}) == '' and S.company_text({'company': 'ACME'}) == 'ACME'
