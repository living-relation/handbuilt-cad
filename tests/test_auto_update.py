"""hooks/auto_update.py (DECISIONS 2026-12-24, one switch per PC): the PC's CAD setup and a repo's copy of the drawing template
have a switch each, both off by default and asked once; only the PC's own switch touches the user's Claude settings."""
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
    env = {k: v for k, v in os.environ.items() if k not in ('CLAUDE_CONFIG_DIR', 'HBCAD_SETUP_CHECK', 'CURSOR_VERSION', 'WSL_DISTRO_NAME')}
    env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(local))
    return tmp_path, home, local, env


def repo(pc, name='work', cad=True, origin=True, copy=False):
    r = pc[0] / name
    r.mkdir()
    subprocess.run(['git', 'init', '-q', '-b', 'main', str(r)], check=True)
    if origin:
        subprocess.run(['git', '-C', str(r), 'remote', 'add', 'origin', 'https://user:tok@github.com/Me/%s.git' % name], check=True)
    if cad:
        (r / 'cad').mkdir()
        (r / 'cad' / 'part.step').write_text('x')
    if copy:
        (r / 'hb-drawing-template.json').write_text('{}')
    return r


def switch(pc, *args, **env):
    return subprocess.run([sys.executable, str(SWITCH), *map(str, args)], capture_output=True, text=True, encoding='utf-8',
                          env={**pc[3], **env}, timeout=60)


def start(pc, cwd, session='s1', **env):
    p = subprocess.run([sys.executable, str(CHECK)], input=json.dumps({'cwd': str(cwd), 'session_id': session}), capture_output=True, text=True,
                       encoding='utf-8', env={**pc[3], **env}, timeout=60)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout) if p.stdout.strip() else {}
    return out.get('systemMessage', ''), out.get('hookSpecificOutput', out).get('additionalContext', out.get('additional_context', ''))


def settings(pc, profile='.claude'):
    p = pc[1] / profile / 'settings.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else None


def allow(pc, profile='.claude'):
    return ((settings(pc, profile) or {}).get('autoMode') or {}).get('allow')


ASK_PC, ASK_REPO = 'QUESTION FOR THIS PC', 'QUESTION FOR THIS REPO'


def record(pc):
    return pc[2] / 'handbuilt-cad' / 'auto-update.json'


def test_pc_on_off_on_again(pc):
    r = repo(pc)
    before = (pc[1] / '.claude' / 'settings.json').read_bytes()
    for _ in range(2):
        p = switch(pc, 'on', '--pc')
        assert p.returncode == 0, p.stderr
        assert allow(pc) == allow(pc, '.claude-personal') == ['$defaults', auto_update.ALLOW], 'every profile, once'
        assert 'without asking' in start(pc, r)[1] and 'do NOT update' not in start(pc, r)[1]
        p = switch(pc, 'off', '--pc')
        assert p.returncode == 0, p.stderr
        assert (pc[1] / '.claude' / 'settings.json').read_bytes() == before, 'the user\'s own settings are as they were'
        assert settings(pc, '.claude-personal') == {}
        shown, text = start(pc, r)
        assert 'do NOT update it by yourself' in text and 'without asking' not in text and ASK_PC not in text
        assert 'update the CAD setup' in shown and 'turn automatic CAD updates on for this PC' in shown
    assert switch(pc, 'on', '--pc').returncode == switch(pc, 'on', '--pc').returncode == 0
    assert allow(pc).count(auto_update.ALLOW) == 1, 'on twice adds it once'
    assert not (r / '.handbuilt-cad.json').exists(), 'the PC switch writes nothing in a repo'


def test_a_repo_switch_never_touches_the_pc(pc):
    a, b = repo(pc, 'a'), repo(pc, 'b')
    for value, mark in (('on', 'ON'), ('off', 'OFF')):
        p = switch(pc, value, '--repo', a)
        assert p.returncode == 0 and mark in p.stdout and 'tok' not in p.stdout, p.stderr
        assert json.loads((a / '.handbuilt-cad.json').read_text()) == {'version': 1, 'auto_update': value}
        assert allow(pc) is None and 'do NOT update it by yourself' in start(pc, a)[1]
    switch(pc, 'on', '--pc')
    switch(pc, 'off', '--repo', b)
    for r in (a, b, repo(pc, 'web', cad=False)):
        assert 'without asking' in start(pc, r)[1], 'every repo sees the same PC'
    assert auto_update.ALLOW in allow(pc)


def test_the_pc_question_is_asked_by_one_session_only(pc):
    a, b = repo(pc, 'a'), repo(pc, 'b')
    shown, text = start(pc, a, 's1')
    for words in ('ask them once', 'not per project', 'a) \u2b50 Off (the default)', 'b) On', 'one sentence to Claude\'s settings',
                  "'turn automatic CAD updates on for this PC' or 'off'", 'on --pc', 'If Claude is not allowed', 'yourself, once',
                  'try nothing else'):
        assert words in text, words
    assert '"%s" "%s" on --pc' % (sys.executable, ROOT / 'hooks' / 'auto_update.py') in text, 'the fallback line has real paths'
    assert ASK_PC not in start(pc, b, 's2')[1], 'another repo does not ask it too'
    assert ASK_PC in start(pc, a, 's1')[1], 'the same session after a resume'
    asked = pc[2] / 'handbuilt-cad' / 'auto-update-asked.txt'
    os.utime(asked, (1, 1))
    assert ASK_PC in start(pc, b, 's3')[1] and ASK_PC not in start(pc, a, 's1')[1], 'nobody answered for a week: once more'
    os.utime(asked, (1, 1))
    assert switch(pc, 'off', '--pc').returncode == 0
    assert ASK_PC not in start(pc, a, 's4')[1], 'answered'


def test_the_pc_question_does_not_need_a_behind_setup(pc):
    r = repo(pc)
    (pc[2] / 'handbuilt-cad' / 'setup-id.json').write_text(json.dumps({'setup_id': markers.setup_id()}))
    assert ASK_PC in start(pc, r)[1]
    switch(pc, 'off', '--pc')
    assert start(pc, r) == ('', '')


def test_who_is_never_asked_about_the_pc(pc):
    for where in (repo(pc, 'web', cad=False), ROOT, pc[0]):
        shown, text = start(pc, where)
        assert ASK_PC not in text and 'out of date' in shown
    r = repo(pc)
    assert ASK_PC not in start(pc, r, WSL_DISTRO_NAME='Ubuntu')[1], 'the Windows side asks'
    (pc[2] / 'handbuilt-cad' / 'setup-id.json').unlink()
    assert start(pc, r) == ('', ''), 'no CAD setup here (a cloud session too): nothing to ask'
    p = switch(pc, 'on', '--pc')
    assert p.returncode == 2 and 'no CAD setup' in p.stderr and allow(pc) is None


def test_the_repo_question_is_about_the_template_copy_only(pc):
    switch(pc, 'off', '--pc')
    assert ASK_REPO not in start(pc, repo(pc, 'plain'))[1], 'no copy, nothing to choose'
    r = repo(pc, 'drawing', copy=True)
    text = start(pc, r)[1]
    question = text[text.index('"Should this repo'):text.index('Then run')]
    for words in ('a) \u2b50 Off (the default)', 'b) On', "'turn automatic CAD updates on for this repo' or 'off'"):
        assert words in question, words
    assert 'PC' not in question and 'setup' not in question and 'settings' not in question
    switch(pc, 'off', '--repo', r)
    assert ASK_REPO not in start(pc, r)[1]


@pytest.mark.parametrize('old, want', [
    ({'repos': {'x': 'on', 'y': 'off'}, 'settings': {'p': 'autoMode'}}, 'on'),
    ({'repos': {'x': 'off'}, 'settings': {}}, 'off'),
    ({'repos': {'x': 'on'}, 'settings': {}}, ''),
    ({}, '')])
def test_an_answer_from_before_the_pc_had_its_own_switch_is_kept(pc, old, want):
    record(pc).write_text(json.dumps(old))
    r = repo(pc)
    assert (ASK_PC in start(pc, r)[1]) == (want == '')
    switch(pc, 'on', '--repo', r)  # writes the record in its new shape: a repo's answer no longer counts for the PC
    assert json.loads(record(pc).read_text())['pc'] == want


def test_on_but_not_allowed_in_this_profile(pc):
    r = repo(pc)
    switch(pc, 'on', '--pc')
    (pc[1] / '.claude' / 'settings.json').write_text('{}')
    shown, text = start(pc, r)
    assert 'do NOT update it by yourself' in text and 'not allowed in this Claude profile yet' in shown and ASK_PC not in text
    assert 'not allowed in this Claude profile yet' in switch(pc, 'status').stdout
    assert 'without asking' in start(pc, r, CURSOR_VERSION='3')[1], 'Cursor has no such list: the PC choice is enough'


def test_choice_is_found_on_the_trunk_and_from_another_branch(pc):
    r = repo(pc, copy=True)
    git = ['git', '-C', str(r), '-c', 'user.name=t', '-c', 'user.email=t@example.com']
    subprocess.run(git + ['commit', '-q', '--allow-empty', '-m', 'start'], check=True)
    switch(pc, 'off', '--repo', r)
    (r / '.handbuilt-cad.json').unlink()
    assert ASK_REPO not in start(pc, r)[1], 'answered on this PC, pull request not merged yet'
    record(pc).unlink()
    assert ASK_REPO in start(pc, r)[1]
    (r / '.handbuilt-cad.json').write_text('{"auto_update": "off"}')
    subprocess.run(git + ['add', '.handbuilt-cad.json'], check=True)
    subprocess.run(git + ['commit', '-q', '-m', 'choice'], check=True)
    subprocess.run(git + ['update-ref', 'refs/remotes/origin/main', 'HEAD'], check=True)
    subprocess.run(git + ['reset', '-q', '--hard', 'HEAD~1'], check=True)
    assert ASK_REPO not in start(pc, r)[1], 'an older branch reads the trunk'


def test_the_users_own_allow_list_stays_as_written(pc):
    f = pc[1] / '.claude' / 'settings.json'
    f.write_text(json.dumps({'autoMode': {'allow': ['Deploys are fine']}}))
    switch(pc, 'on', '--pc')
    assert allow(pc) == ['Deploys are fine', auto_update.ALLOW]
    switch(pc, 'off', '--pc')
    assert allow(pc) == ['Deploys are fine']


def test_broken_settings_are_left_alone_and_said(pc):
    r, f = repo(pc), pc[1] / '.claude' / 'settings.json'
    f.write_text('{"model": ')
    p = switch(pc, 'on', '--pc')
    assert p.returncode == 3 and 'PROBLEM' in p.stderr and f.read_text() == '{"model": '
    assert 'not allowed in this Claude profile yet' in start(pc, r)[0]
    (r / '.handbuilt-cad.json').write_text('{"x"')
    assert switch(pc, 'off', '--repo', r).returncode == 1 and (r / '.handbuilt-cad.json').read_text() == '{"x"'


def test_remove_and_status(pc):
    r = repo(pc)
    start(pc, r)
    switch(pc, 'on', '--repo', r), switch(pc, 'on', '--pc')
    out = switch(pc, 'status', '--repo', r).stdout
    assert 'This repo: automatic CAD updates are ON' in out and 'CAD setup are ON.' in out
    assert switch(pc, 'remove').returncode == 0
    assert allow(pc) is None and [x.name for x in record(pc).parent.iterdir()] == ['setup-id.json']
    assert switch(pc, 'on', '--repo', pc[0]).returncode == 2, 'not a repo'


def test_a_linked_settings_file_stays_a_link(pc):
    if os.name == 'nt':
        pytest.skip('links need rights on Windows')
    f = pc[1] / '.claude' / 'settings.json'
    real = pc[0] / 'dotfiles.json'
    f.replace(real)
    f.symlink_to(real)
    switch(pc, 'on', '--pc')
    assert f.is_symlink() and auto_update.TAG in real.read_text()


def test_the_fallback_line_works_as_pasted_and_goes_away_once_on(pc):
    out = switch(pc, 'status').stdout
    line = out.strip().splitlines()[-1]
    assert line.endswith('on --pc') and 'refused' in out
    assert line.startswith('& "') == (os.name == 'nt'), 'PowerShell needs & before a quoted program'
    shell = ['powershell', '-NoProfile', '-Command', line] if os.name == 'nt' else ['bash', '-c', line]
    p = subprocess.run(shell, capture_output=True, text=True, env=pc[3], timeout=60)
    assert p.returncode == 0, p.stderr
    assert auto_update.ALLOW in allow(pc)
    assert 'refused' not in switch(pc, 'status').stdout
