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


def _logo(tmp_path, name='logo.png'):
    p = tmp_path / name
    p.write_bytes(b'\x89PNG\r\n\x1a\n')        # only the name and the file's presence are checked here
    return str(p)


def test_owner_design_is_locked_to_this_pcs_company_and_logo(tmp_path):
    """The owner 2026-12-22: "Title block logo needs to be locked in for spark owned designs". No `customer` = the
    owner's design: a spec company or logo does not win over local.toml, and the ignored value is reported."""
    logo = _logo(tmp_path)
    (tmp_path / 'local.toml').write_text(f'[drawing]\ncompany = "SPARK ROBOTIC"\nlogo = "{os.path.basename(logo)}"\n')
    r = S.company_row({'company': 'OTHER CO', 'logo': '/elsewhere/other.png'}, str(tmp_path), environ={})
    assert r['company'] == 'SPARK ROBOTIC' and r['logo'] == logo
    rep = r['report']
    assert rep['owner'] == 'spark' and rep['problems'] == []
    assert any("'OTHER CO' ignored" in x for x in rep['ignored']) and any('other.png' in x for x in rep['ignored'])
    # the frame's own lookup keeps the locked values
    i = S.title_info({'company': r['company'], 'logo': r['logo']}, str(tmp_path), environ={})
    assert i['company'] == 'SPARK ROBOTIC' and i['logo'] == logo
    # a spec company False (the old blank box) is ignored on an owner's design too
    rep = S.company_row({'company': False}, str(tmp_path), environ={})['report']
    assert rep['owner'] == 'spark' and rep['ignored']
    # the same value as the lock is not "ignored"
    assert S.company_row({'company': 'SPARK ROBOTIC'}, str(tmp_path), environ={})['report']['ignored'] == []


def test_owner_design_without_a_logo_on_this_pc_prints_the_name_and_says_so(tmp_path):
    (tmp_path / 'local.toml').write_text('[drawing]\ncompany = "SPARK ROBOTIC"\n')
    r = S.company_row({}, str(tmp_path), environ={})
    assert r['company'] == 'SPARK ROBOTIC' and r['logo'] is False
    assert any('logo not set on this PC' in x for x in r['report']['problems'])
    assert S.title_info({'company': r['company'], 'logo': r['logo']}, str(tmp_path), environ={})['logo'] is False
    (tmp_path / 'local.toml').write_text('[drawing]\ncompany = "SPARK ROBOTIC"\nlogo = "missing.png"\n')
    assert any('logo not found on this PC' in x for x in S.company_row({}, str(tmp_path), environ={})['report']['problems'])


def test_customer_design_prints_the_customer(tmp_path):
    logo = _logo(tmp_path)
    (tmp_path / 'local.toml').write_text(f'[drawing]\ncompany = "SPARK ROBOTIC"\nlogo = "{os.path.basename(logo)}"\n')
    r = S.company_row({'customer': 'ACME INC', 'company': 'SPARK ROBOTIC'}, str(tmp_path), environ={})
    assert r['company'] == 'ACME INC' and r['logo'] is False                  # never this PC's logo
    assert r['report']['owner'] == 'customer' and r['report']['ignored']
    i = S.title_info({'company': r['company'], 'logo': r['logo']}, str(tmp_path), environ={})
    assert i['company'] == 'ACME INC' and i['logo'] is False
    cl = _logo(tmp_path, 'acme.png')
    r = S.company_row({'customer': 'ACME INC', 'logo': cl}, str(tmp_path), environ={})
    assert r['company'] == 'ACME INC' and r['logo'] == cl and r['report']['problems'] == []


def test_customer_false_is_a_blank_box(tmp_path):
    """Keeps PR 152's blank company box for work that is neither the owner's nor a named customer's."""
    (tmp_path / 'local.toml').write_text('[drawing]\ncompany = "SPARK ROBOTIC"\nlogo = "x.png"\n')
    r = S.company_row({'customer': False}, str(tmp_path), environ={})
    assert r['company'] is False and r['logo'] is False and r['report']['owner'] == 'none'
    assert S.company_text(S.title_info({'company': r['company'], 'logo': r['logo']}, str(tmp_path), environ={})) == ''


def _personal_repo(tmp_path, body='[drawing]\npersonal = true\n'):
    """a working repo marked once as the owner's personal project (handbuilt-cad.toml at its root)"""
    repo = tmp_path / 'st185-link-ecu-config'
    (repo / '.git').mkdir(parents=True)
    (repo / 'cad' / 'fusebox').mkdir(parents=True)
    (repo / 'handbuilt-cad.toml').write_text(body)
    return repo


def test_personal_project_never_prints_the_company_logo(tmp_path):
    """The owner's 2026-12-22 report: on the work PC a personal-project drawing printed the Spark Robotic logo unless
    the spec named a customer. A repo marked once as personal prints this PC's personal name / logo, else a blank box."""
    logo = _logo(tmp_path)
    (tmp_path / 'local.toml').write_text(f'[drawing]\ncompany = "SPARK ROBOTIC"\nlogo = "{os.path.basename(logo)}"\n')
    repo = _personal_repo(tmp_path)
    found = S.project_file(starts=[str(repo / 'cad' / 'fusebox')])
    assert found == os.path.realpath(str(repo / 'handbuilt-cad.toml'))
    r = S.company_row({'company': 'SPARK ROBOTIC', 'logo': logo}, str(tmp_path), environ={}, project=found)
    assert r['company'] is False and r['logo'] is False                       # blank box, never the Spark logo
    rep = r['report']
    assert rep['owner'] == 'personal' and rep['personal_from'] == found and len(rep['ignored']) == 2
    assert S.company_text(S.title_info({'company': r['company'], 'logo': r['logo']}, str(tmp_path), environ={})) == ''
    # this PC's personal name (and logo) when set
    (tmp_path / 'local.toml').write_text('[drawing]\ncompany = "SPARK ROBOTIC"\npersonal_company = "D. GRIPPIN"\n')
    r = S.company_row({}, str(tmp_path), environ={}, project=found)
    assert r['company'] == 'D. GRIPPIN' and r['logo'] is False and r['report']['problems'] == []
    pl = _logo(tmp_path, 'me.png')
    r = S.company_row({}, str(tmp_path), environ={'DRAWING_PERSONAL_LOGO': pl}, project=found)
    assert r['logo'] == pl
    # the spec alone marks one drawing; spec personal False keeps one company drawing in a personal repo
    assert S.company_row({'personal': True}, str(tmp_path), environ={}, project=False)['report']['personal_from'] == 'spec'
    (tmp_path / 'local.toml').write_text('[drawing]\ncompany = "SPARK ROBOTIC"\n')
    assert S.company_row({'personal': False}, str(tmp_path), environ={}, project=found)['report']['owner'] == 'spark'
    # a customer still wins
    assert S.company_row({'customer': 'ACME INC'}, str(tmp_path), environ={}, project=found)['company'] == 'ACME INC'
    assert S.company_row({'customer': False}, str(tmp_path), environ={}, project=found)['report']['owner'] == 'none'
    # personal = false, or no mark: the company lock as before
    _personal_repo(tmp_path / 'b', '[drawing]\npersonal = false\n')
    nf = S.project_file(starts=[str(tmp_path / 'b' / 'st185-link-ecu-config')])
    assert S.company_row({}, str(tmp_path), environ={}, project=nf)['report']['owner'] == 'spark'


def test_project_file_stays_inside_the_working_repo(tmp_path):
    """the mark is read only inside a git repo, never from a folder above it, and never from this plugin"""
    (tmp_path / 'handbuilt-cad.toml').write_text('[drawing]\npersonal = true\n')   # above the repo: not its mark
    repo = tmp_path / 'job'
    (repo / '.git').mkdir(parents=True)
    assert S.project_file(starts=[str(repo)]) is None
    loose = tmp_path / 'loose'
    loose.mkdir()
    (loose / 'handbuilt-cad.toml').write_text('[drawing]\npersonal = true\n')      # no .git: not a working repo
    assert S.project_file(starts=[str(loose)]) is None
    assert S.project_file(starts=[S.ROOT]) is None
    assert S.personal_mark({}, project=False) == (False, None)
