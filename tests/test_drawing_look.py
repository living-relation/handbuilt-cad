"""scripts/drawing_look.py: a change to how drawings come out needs the owner's own words in DECISIONS.md (the owner, 2026-12-26, about
the parts list that was turned over without asking them: "Never make a change like that without my permission")."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import drawing_look as L  # noqa: E402

SAID = 'Drawing look: the rev log header reads CHANGES. The owner, 2026-12-26: "yes, call it changes"'


def test_every_sample_builds(tmp_path):
    r = subprocess.run([sys.executable, str(ROOT / L.SAMPLES), str(ROOT), str(tmp_path)], capture_output=True, text=True)
    got = json.loads(r.stdout.strip().split('\n')[-1])
    assert got['failed'] == {} and len(got['built']) >= 6
    assert json.loads((tmp_path / 'assembly.checks.json').read_text())['sheets'] >= 3      # parts list sheet and build step sheet are in it


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """a small git repo with this drawing engine on its main branch."""
    root = tmp_path / 'repo'
    for p in L.NEEDS: shutil.copytree(ROOT / p, root / p, ignore=shutil.ignore_patterns('__pycache__', 'out'))
    (root / 'DECISIONS.md').write_text('# Decisions\n\n- 2026-12-01: ' + SAID.replace('CHANGES', 'OLD') + '\n', encoding='utf-8')
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    for a in (['init', '-q', '-b', 'main'], ['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-qm', 'base']):
        subprocess.run(['git', *a], cwd=root, check=True, env=env)
    monkeypatch.setattr(L, 'ROOT', root)
    return root


def _run(*a): return L.main(['--base', 'main', '--only', 'plate', *a])


def test_a_changed_look_fails_until_the_owner_is_quoted(repo, tmp_path, capsys):
    f = repo / 'drawing' / 'dwg.py'; s = f.read_text(encoding='utf-8'); assert "'REVISIONS'" in s or '"REVISIONS"' in s
    f.write_text(s.replace('REVISIONS', 'CHANGES'), encoding='utf-8')
    assert _run('--out', str(tmp_path / 'pics')) == 1
    out = capsys.readouterr().out
    assert 'plate sheet 1' in out and 'Ask the owner first' in out      # the older entry on main is no yes for this change
    assert {p.name for p in (tmp_path / 'pics').iterdir()} == {f'plate_sheet1_{k}.png' for k in ('before', 'after', 'marked')}
    d = repo / 'DECISIONS.md'; d.write_text(d.read_text(encoding='utf-8') + '- 2026-12-26: ' + SAID + '\n', encoding='utf-8')
    assert _run() == 0 and 'yes, call it changes' in capsys.readouterr().out


def test_a_change_that_draws_the_same_passes(repo, capsys):
    f = repo / 'drawing' / 'dwg.py'; f.write_text(f.read_text(encoding='utf-8') + '\n# a comment\n', encoding='utf-8')
    assert _run() == 0 and 'comes out the same' in capsys.readouterr().out


def test_a_sample_that_is_refused_now_fails(repo, capsys):
    f = repo / 'drawing' / 'part.py'; f.write_text(f.read_text(encoding='utf-8') + "\ndef make_part(*a, **k): raise ValueError('a new rule')\n", encoding='utf-8')
    assert _run() == 1 and 'is refused now' in capsys.readouterr().out


def test_words_only_need_no_drawing(repo, capsys):
    (repo / 'drawing' / 'README.md').write_text('new words\n', encoding='utf-8')
    assert _run() == 0 and 'no drawing code changed' in capsys.readouterr().out


@pytest.mark.parametrize('line, ok', [
    (SAID, True), (SAID.replace('2026-12-26: ', '2026-12-26 17:43 ET, on the pictures: '), True),
    ('Drawing look: the header. The owner, 2026-12-26: yes', False),                # no quote
    ('Drawing look: the header. The owner: "yes"', False),                          # no date
    ('Drawing look: the header. The coordinator, 2026-12-26: "yes"', False),        # not the owner
    ('The parts list reads down. The owner, 2026-12-26: "yes"', False)])            # does not say it is a change of look
def test_what_counts_as_the_owners_words(line, ok):
    assert bool(L.OK.search(line)) is ok
