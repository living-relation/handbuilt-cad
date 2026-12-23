"""Done-when test for the company-row lock (the owner 2026-12-22, DRAWING-RULES 43): a drawing whose spec names
another company still prints this PC's logo and reports the ignored value; a spec with `customer` prints the
customer's name."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import part  # noqa: E402
from build123d import Box, export_step  # noqa: E402

PNG_1PX = bytes.fromhex('89504e470d0a1a0a0000000d4948445200000001000000010806000000'
                        '1f15c4890000000d49444154789c6360f8cff01f0005000201b1a3d1b30000000049454e44ae426082')


@pytest.fixture
def pc_logo(tmp_path, monkeypatch):
    logo = tmp_path / 'spark-logo.png'
    logo.write_bytes(PNG_1PX)
    monkeypatch.setenv('DRAWING_COMPANY', 'SPARK ROBOTIC')    # this PC's setting (same layer as local.toml [drawing])
    monkeypatch.setenv('DRAWING_LOGO', str(logo))
    return str(logo)


@pytest.fixture
def capture(monkeypatch):
    got = []
    real = part.render

    def render(sheets, *a, **k):
        got.extend(sheets)
        return real(sheets, *a, **k)
    monkeypatch.setattr(part, 'render', render)
    return got


def _spec(tmp_path, **kw):
    f = str(tmp_path / 'plate.step')
    export_step(Box(60, 30, 10), f)
    d = dict(file=f, pn='T-400', title='T-400 PLATE', material='6061-T6', process='machined', process_confirmed=True)
    d.update(kw)
    return d


def _texts(sh):
    return [str(it[3]) for it in sh.items if it[0] == 'tx']


def _imgs(sh):
    return [it[1] for it in sh.items if it[0] == 'img']


def test_other_company_in_spec_still_prints_the_pc_logo(tmp_path, pc_logo, capture, capsys):
    part.make_part(_spec(tmp_path, company='OTHER CO', logo='/elsewhere/other.png'), str(tmp_path / 'a.pdf'))
    assert _imgs(capture[0]) == [pc_logo]
    assert 'OTHER CO' not in _texts(capture[0])
    ck = json.load(open(tmp_path / 'a.checks.json'))['company_row']
    assert ck['owner'] == 'spark' and ck['logo'] == pc_logo
    assert any("'OTHER CO' ignored" in x for x in ck['ignored'])
    assert 'company row' in capsys.readouterr().out


def test_customer_design_prints_the_customer_name(tmp_path, pc_logo, capture):
    part.make_part(_spec(tmp_path, customer='ACME INC'), str(tmp_path / 'b.pdf'))
    assert _imgs(capture[0]) == [] and 'ACME INC' in _texts(capture[0])
    ck = json.load(open(tmp_path / 'b.checks.json'))['company_row']
    assert ck['owner'] == 'customer' and ck['company'] == 'ACME INC'


def test_personal_project_drawing_prints_no_company_logo(tmp_path, pc_logo, capture, monkeypatch):
    """The owner's 2026-12-22 report: a personal-project drawing on the work PC printed the Spark Robotic logo. The
    working repo marked once (handbuilt-cad.toml, [drawing] personal = true) gets no company logo or name."""
    repo = tmp_path / 'personal-repo'
    (repo / '.git').mkdir(parents=True)
    (repo / 'handbuilt-cad.toml').write_text('[drawing]\npersonal = true\n')
    monkeypatch.chdir(repo)
    part.make_part(_spec(tmp_path), str(tmp_path / 'p.pdf'))
    assert _imgs(capture[0]) == [] and 'SPARK ROBOTIC' not in _texts(capture[0])
    ck = json.load(open(tmp_path / 'p.checks.json'))['company_row']
    assert ck['owner'] == 'personal' and ck['company'] is False and ck['personal_from'].endswith('handbuilt-cad.toml')
    # this PC's personal name, when set
    capture.clear()
    monkeypatch.setenv('DRAWING_PERSONAL_COMPANY', 'D. GRIPPIN')
    part.make_part(_spec(tmp_path), str(tmp_path / 'q.pdf'))
    assert 'D. GRIPPIN' in _texts(capture[0]) and _imgs(capture[0]) == []
