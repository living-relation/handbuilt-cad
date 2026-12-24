"""hooks/auto_update.py (DECISIONS 2026-12-24, automatic update switch): off by default, asked once per repo, on adds one
sentence to the user's Claude settings on a PC with CAD setup, off takes exactly that away again."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'hooks'))
import auto_update  # noqa: E402
import markers  # noqa: E402

SWITCH, CHECK = ROOT / 'hooks' / 'auto_update.py', ROOT / 'hooks' / 'setup_check.py'
MINE = {'model': 'opus', 'permissions': {'allow': ['Bash(ls)']}, 'autoMode': {'environment': ['$defaults', 'Mine: é']}}


@pytest.fixture
def pc(tmp_path):
    """A throwaway PC: its own home, two Claude profiles and a CAD setup stamp that is behind."""
    home, local = tmp_path / 'home', tmp_path / 'local'
    for d in ('.claude', '.claude-personal/plugins'):
        (home / d).mkdir(parents=True)
    (home / '.claude' / 'settings.json').write_text(json.dumps(MINE, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    (local / 'handbuilt-cad').mkdir(parents=True)
    (local / 'handbuilt-cad' / 'setup-id.json').write_text(json.dumps({'setup_id': markers.setup_history()[0], 'clone': 'C:\\x'}))
    env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CONFIG_DIR', 'HBCAD_SETUP_CHECK', 'CURSOR_VERSION')}
    env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(local))
    return tmp_path, home, local, env


def repo(pc, name='work', cad=True, origin=True):
    r = pc[0] / name
    r.mkdir()
    subprocess.run(['git', 'init', '-q', '-b', 'main', str(r)], check=True)
    if origin:
        subprocess.run(['git', '-C', str(r), 'remote', 'add', 'origin', 'https://user:tok@github.com/Me/%s.git' % name], check=True)
    if cad:
        (r / 'cad').mkdir()
        (r / 'cad' / 'part.step').write_text('x')
    return r


def switch(pc, *args, **env):
    return subprocess.run([sys.executable, str(SWITCH), *map(str, args)], capture_output=True, text=True, encoding='utf-8',
                          env={**pc[3], **env}, timeout=60)


def start(pc, cwd, **env):
    p = subprocess.run([sys.executable, str(CHECK)], input=json.dumps({'cwd': str(cwd)}), capture_output=True, text=True,
                       encoding='utf-8', env={**pc[3], **env}, timeout=60)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout) if p.stdout.strip() else {}
    return out.get('systemMessage', ''), out.get('hookSpecificOutput', out).get('additionalContext', out.get('additional_context', ''))


def settings(pc, profile='.claude'):
    p = pc[1] / profile / 'settings.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else None


def allow(pc, profile='.claude'):
    return ((settings(pc, profile) or {}).get('autoMode') or {}).get('allow')


def test_on_off_on_again(pc):
    r = repo(pc)
    before = (pc[1] / '.claude' / 'settings.json').read_bytes()
    for _ in range(2):
        p = switch(pc, 'on', '--repo', r)
        assert p.returncode == 0, p.stderr
        assert json.loads((r / '.handbuilt-cad.json').read_text()) == {'version': 1, 'auto_update': 'on'}
        assert allow(pc) == allow(pc, '.claude-personal') == ['$defaults', auto_update.ALLOW], 'every profile, once'
        shown, text = start(pc, r)
        assert 'without asking' in text and 'do NOT update' not in text
        p = switch(pc, 'off', '--repo', r)
        assert p.returncode == 0, p.stderr
        assert json.loads((r / '.handbuilt-cad.json').read_text())['auto_update'] == 'off'
        assert (pc[1] / '.claude' / 'settings.json').read_bytes() == before, 'the user\'s own settings are as they were'
        assert settings(pc, '.claude-personal') == {}
        shown, text = start(pc, r)
        assert 'do NOT update it by yourself' in text and 'without asking' not in text
        assert 'update the CAD setup' in shown and 'turn automatic CAD updates on' in shown
    assert switch(pc, 'on', '--repo', r).returncode == switch(pc, 'on', '--repo', r).returncode == 0
    assert allow(pc).count(auto_update.ALLOW) == 1, 'on twice adds it once'


def test_never_chosen_counts_as_off_and_is_asked(pc):
    shown, text = start(pc, repo(pc))
    assert 'do NOT update it by yourself' in text
    for words in ('ask them once', 'a) Off (the default)', 'b) On', "'turn automatic CAD updates on' or 'off'",
                  'adds one sentence to Claude\'s settings', '.handbuilt-cad.json'):
        assert words in text, words
    assert allow(pc) is None


def test_the_question_does_not_need_a_behind_setup_and_stops_once_answered(pc):
    r = repo(pc)
    (pc[2] / 'handbuilt-cad' / 'setup-id.json').unlink()
    assert 'AUTOMATIC UPDATES' in start(pc, r)[1]
    p = switch(pc, 'off', '--repo', r)
    assert p.returncode == 0 and start(pc, r) == ('', '')


def test_a_repo_without_cad_work_and_the_plugin_itself_are_not_asked(pc):
    for where in (repo(pc, 'web', cad=False), ROOT, pc[0]):
        shown, text = start(pc, where)
        assert 'AUTOMATIC UPDATES' not in text and 'out of date' in shown


def test_one_repo_on_is_enough_and_the_last_off_takes_the_permission_away(pc):
    a, b, c = repo(pc, 'a'), repo(pc, 'b'), repo(pc, 'c')
    switch(pc, 'on', '--repo', a), switch(pc, 'on', '--repo', b), switch(pc, 'off', '--repo', c)
    assert auto_update.ALLOW in allow(pc)
    assert 'do NOT update' in start(pc, c)[1], 'a repo that is off never starts it'
    p = switch(pc, 'off', '--repo', a)
    assert 'github.com/me/b' in p.stdout and 'tok' not in p.stdout and auto_update.ALLOW in allow(pc)
    switch(pc, 'off', '--repo', b)
    assert allow(pc) is None


def test_a_choice_that_came_with_a_pull_allows_nothing_on_this_pc(pc):
    r = repo(pc)
    (r / '.handbuilt-cad.json').write_text('{"auto_update": "on"}')
    shown, text = start(pc, r)
    assert 'do NOT update it by yourself' in text and 'not allowed on this PC yet' in shown and 'ask them once' not in text
    assert allow(pc) is None
    assert 'without asking' in start(pc, r, CURSOR_VERSION='3')[1], 'Cursor has no such list: the repo choice is enough'


def test_a_computer_without_cad_setup_gets_no_permission(pc):
    r = repo(pc)
    (pc[2] / 'handbuilt-cad' / 'setup-id.json').unlink()
    p = switch(pc, 'on', '--repo', r)
    assert p.returncode == 0 and 'no CAD setup' in p.stdout and allow(pc) is None


def test_choice_is_found_on_the_trunk_and_from_another_branch(pc):
    r = repo(pc)
    git = ['git', '-C', str(r), '-c', 'user.name=t', '-c', 'user.email=t@example.com']
    subprocess.run(git + ['commit', '-q', '--allow-empty', '-m', 'start'], check=True)
    switch(pc, 'off', '--repo', r)
    (r / '.handbuilt-cad.json').unlink()
    assert 'AUTOMATIC UPDATES' not in start(pc, r)[1], 'answered on this PC, pull request not merged yet'
    (pc[2] / 'handbuilt-cad' / 'auto-update.json').unlink()
    assert 'AUTOMATIC UPDATES' in start(pc, r)[1]
    (r / '.handbuilt-cad.json').write_text('{"auto_update": "off"}')
    subprocess.run(git + ['add', '.handbuilt-cad.json'], check=True)
    subprocess.run(git + ['commit', '-q', '-m', 'choice'], check=True)
    subprocess.run(git + ['update-ref', 'refs/remotes/origin/main', 'HEAD'], check=True)
    subprocess.run(git + ['reset', '-q', '--hard', 'HEAD~1'], check=True)
    assert 'AUTOMATIC UPDATES' not in start(pc, r)[1], 'an older branch reads the trunk'


def test_the_users_own_allow_list_stays_as_written(pc):
    r, f = repo(pc), pc[1] / '.claude' / 'settings.json'
    f.write_text(json.dumps({'autoMode': {'allow': ['Deploys are fine']}}))
    switch(pc, 'on', '--repo', r)
    assert allow(pc) == ['Deploys are fine', auto_update.ALLOW]
    switch(pc, 'off', '--repo', r)
    assert allow(pc) == ['Deploys are fine']


def test_broken_settings_are_left_alone_and_said(pc):
    r, f = repo(pc), pc[1] / '.claude' / 'settings.json'
    f.write_text('{"model": ')
    p = switch(pc, 'on', '--repo', r)
    assert p.returncode == 3 and 'PROBLEM' in p.stderr and f.read_text() == '{"model": '
    assert 'not allowed on this PC yet' in start(pc, r)[0]
    (r / '.handbuilt-cad.json').write_text('{"x"')
    assert switch(pc, 'off', '--repo', r).returncode == 1 and (r / '.handbuilt-cad.json').read_text() == '{"x"'


def test_remove_and_status(pc):
    r = repo(pc)
    switch(pc, 'on', '--repo', r)
    out = switch(pc, 'status', '--repo', r).stdout
    assert 'updates are ON' in out and 'is allowed' in out
    assert switch(pc, 'remove').returncode == 0
    assert allow(pc) is None and not (pc[2] / 'handbuilt-cad' / 'auto-update.json').exists()
    assert switch(pc, 'on', '--repo', pc[0]).returncode == 2, 'not a repo'


def test_a_linked_settings_file_stays_a_link(pc):
    if os.name == 'nt':
        pytest.skip('links need rights on Windows')
    r, f = repo(pc), pc[1] / '.claude' / 'settings.json'
    real = pc[0] / 'dotfiles.json'
    f.replace(real)
    f.symlink_to(real)
    switch(pc, 'on', '--repo', r)
    assert f.is_symlink() and auto_update.TAG in real.read_text()
