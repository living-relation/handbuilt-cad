"""hooks/drawing_copy_check.py (DECISIONS 2026-12-22, copies follow HB): a repo that keeps its own copy of HB's drawing
template is told when HB's template is newer than its stamp, and stays quiet otherwise."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / 'hooks' / 'drawing_copy_check.py'

LOG = """# Drawing template log

intro

- cccccccccccc 2026-12-22: Third change, a typo fixed (no copy change) (PR 3)
- bbbbbbbbbbbb 2026-12-22: Second change: tolerance rows (DRAWING-RULES 58) (PR 2)
- aaaaaaaaaaaa 2026-12-21: First change: center marks (DRAWING-RULES 15) (PR 1)
"""


def plugin(tmp_path, log=LOG):
    p = tmp_path / 'plugin'
    (p / 'drawing').mkdir(parents=True)
    (p / 'drawing' / 'TEMPLATE-LOG.md').write_text(log, encoding='utf-8')
    (p / 'drawing' / 'DRAWING-RULES.md').write_text('rules\n', encoding='utf-8')
    (p / 'drawing' / 'template-copies.json').write_text(json.dumps(
        {'copies': [{'repo': 'sr-tools', 'what': 'SR Drawing'}]}), encoding='utf-8')
    return p


def repo(tmp_path, name='work', origin=None, stamp=None, at='SRDrawing', matched=None):
    r = tmp_path / name
    r.mkdir()
    subprocess.run(['git', 'init', '-q', str(r)], check=True)
    if origin:
        subprocess.run(['git', '-C', str(r), 'remote', 'add', 'origin', origin], check=True)
    if stamp is not None:
        d = r / at if at else r
        d.mkdir(parents=True, exist_ok=True)
        (d / 'hb-drawing-template.json').write_text(json.dumps(
            {'template_id': stamp, **({'matched': matched} if matched else {})}), encoding='utf-8')
    return r


def run(tmp_path, plug, cwd, event='SessionStart', session='s1', **payload_extra):
    env = {k: v for k, v in os.environ.items() if k != 'HBCAD_DRAWING_COPY_CHECK'}
    env['HBCAD_DRAWING_COPY_PLUGIN'] = str(plug)
    env['CLAUDE_CONFIG_DIR'] = str(tmp_path / 'config')
    env['LOCALAPPDATA'] = str(tmp_path / 'local')
    payload = {'cwd': str(cwd), 'hook_event_name': event, 'session_id': session, **payload_extra}
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True, text=True,
                       env=env, timeout=30)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout) if p.stdout.strip() else None


def context(out):
    return out['hookSpecificOutput']['additionalContext']


def test_behind_copy_is_told_what_changed(tmp_path):
    out = run(tmp_path, plugin(tmp_path), repo(tmp_path, stamp='aaaaaaaaaaaa'))
    text = context(out)
    assert out['hookSpecificOutput']['hookEventName'] == 'SessionStart'
    assert 'SRDrawing/hb-drawing-template.json' in text
    assert 'Second change: tolerance rows' in text and 'Third change' in text
    assert 'First change' not in text, 'only lines newer than the stamp'
    assert 'Bring the copy up to date yourself, without asking the user' in text and 'cccccccccccc' in text
    for words in ('open pull requests', 'tell the main chat', 'leave that part as it is', 'waits for the owner'):
        assert words in text, words
    for words in ('Update it now?', 'Ask the user', '10 minutes'):
        assert words not in text, words
    assert 'ask' not in out['systemMessage'] and 'stay as they are' in out['systemMessage']


def test_one_session_updates_per_version_and_a_no_holds(tmp_path):
    """DECISIONS 2026-12-27, a template copy updates without a question."""
    plug = plugin(tmp_path)
    r = repo(tmp_path, stamp='aaaaaaaaaaaa', origin='https://github.com/x/work')
    (r / '.handbuilt-cad.json').write_text('{"auto_update": "on"}', encoding='utf-8')   # a leftover choice counts for nothing
    text = context(run(tmp_path, plug, r, session='s1'))
    assert 'without asking' in text and 'Take an `auto_update` line out' in text
    assert run(tmp_path, plug, r, session='s2') is None, 'another session has the job'
    assert run(tmp_path, plug, r, session='s1') is not None, 'the same session after a resume'
    (r / '.handbuilt-cad.json').write_text('{"not_now": "cccccccccccc"}', encoding='utf-8')
    assert run(tmp_path, plug, r, session='s1') is None, 'the user said no to this version'
    (plug / 'drawing' / 'TEMPLATE-LOG.md').write_text(LOG.replace('intro\n\n', 'intro\n\n- dddddddddddd 2026-12-25: Fourth (PR 4)\n'), encoding='utf-8')
    assert run(tmp_path, plug, r, session='s3') is not None, 'the next version is told once'


def test_current_copy_and_no_copy_change_lines_are_quiet(tmp_path):
    plug = plugin(tmp_path)
    assert run(tmp_path, plug, repo(tmp_path, 'a', stamp='cccccccccccc')) is None
    assert run(tmp_path, plug, repo(tmp_path, 'b', stamp='bbbbbbbbbbbb')) is None, 'only a (no copy change) line is newer'


def test_unknown_stamp_id_compares_the_whole_copy(tmp_path):
    text = context(run(tmp_path, plugin(tmp_path), repo(tmp_path, stamp='0123456789ab', at='')))
    assert 'not in HB\'s log' in text and 'First change' in text


def test_a_copy_newer_than_the_plugin_is_never_sent_back(tmp_path):
    """reported from SR Drawing 2026-12-24: the installed plugin was older than HB main, so its log lacked the copy's id, and
    the notice told the agent to set the stamp back. A day can't tell ahead from mistyped, so it says neither."""
    plug = plugin(tmp_path)
    for i, day in enumerate(('2026-12-22', '2026-12-24')):                       # the log's newest day, and later
        r = repo(tmp_path, 'r%d' % i, stamp='0123456789ab', matched=day)
        out = run(tmp_path, plug, r, 'UserPromptSubmit', session='s%d' % i); text = context(out)
        assert 'Do not set the stamp or the copy back to cccccccccccc' in text and 'TEMPLATE-LOG.md' in text
        assert 'it is behind' not in text and 'set `template_id`' not in text and 'Bring the copy up to date now' not in text
        assert 'a mistyped id would look the same' in text, 'not reported as up to date either'
        assert 'behind' not in out['systemMessage']
        assert run(tmp_path, plug, r, 'UserPromptSubmit', session='s%d' % i) is None, 'once per change'


def test_an_unknown_id_that_cannot_be_newer_compares_the_whole_copy(tmp_path):
    plug = plugin(tmp_path)
    for i, (stamp, day) in enumerate((('0123456789ab', '2026-12-21'), ('0123456789ab', 'soon'), ('cccccccccccx', '2026-12-24'),
                                      ('', '2026-12-24'))):
        text = context(run(tmp_path, plug, repo(tmp_path, 'r%d' % i, stamp=stamp, matched=day)))
        assert 'not in HB\'s log' in text and 'it is behind' in text


def test_one_stamp_behind_and_one_unknown_each_get_their_own_words(tmp_path):
    r = repo(tmp_path, stamp='aaaaaaaaaaaa')
    (r / 'other').mkdir()
    (r / 'other' / 'hb-drawing-template.json').write_text(json.dumps({'template_id': '0123456789ab', 'matched': '2026-12-23'}), encoding='utf-8')
    text = context(run(tmp_path, plugin(tmp_path), r))
    assert '`other/hb-drawing-template.json` names HB template 0123456789ab, matched 2026-12-23.' in text
    assert '`SRDrawing/hb-drawing-template.json` matched HB template aaaaaaaaaaaa' in text and 'it is behind' in text


def test_repo_without_a_copy_is_quiet(tmp_path):
    plug = plugin(tmp_path)
    assert run(tmp_path, plug, repo(tmp_path, 'plain', origin='https://github.com/someone/other-repo.git')) is None
    plain = tmp_path / 'not-a-repo'
    plain.mkdir()
    assert run(tmp_path, plug, plain) is None


def test_known_copy_without_a_stamp_is_switched_on(tmp_path):
    for i, url in enumerate(('https://github.com/living-relation/sr-tools.git', 'git@github.com:Spark-Robotic/sr-tools')):
        text = context(run(tmp_path, plugin(tmp_path / str(i)), repo(tmp_path, 'r%d' % i, origin=url)))
        assert 'sr-tools: SR Drawing' in text and 'no `hb-drawing-template.json` stamp' in text
        assert '"template_id": "cccccccccccc"' in text


def test_handbuilt_cad_repo_itself_is_quiet(tmp_path):
    r = repo(tmp_path, origin='https://github.com/living-relation/sr-tools.git')
    (r / 'drawing').mkdir()
    (r / 'drawing' / 'TEMPLATE-LOG.md').write_text(LOG, encoding='utf-8')
    assert run(tmp_path, plugin(tmp_path), r) is None


def test_plugin_copy_without_the_log_is_quiet(tmp_path):
    plug = plugin(tmp_path)
    (plug / 'drawing' / 'TEMPLATE-LOG.md').unlink()
    assert run(tmp_path, plug, repo(tmp_path, stamp='aaaaaaaaaaaa')) is None


def test_prompt_speaks_only_when_hb_changes_mid_session(tmp_path):
    plug = plugin(tmp_path)
    r = repo(tmp_path, stamp='aaaaaaaaaaaa')
    assert run(tmp_path, plug, r, 'SessionStart') is not None
    assert run(tmp_path, plug, r, 'UserPromptSubmit') is None, 'already told at session start'
    (plug / 'drawing' / 'TEMPLATE-LOG.md').write_text(
        LOG.replace('intro\n\n', 'intro\n\n- dddddddddddd 2026-12-23: Fourth change (DRAWING-RULES 9) (PR 4)\n'),
        encoding='utf-8')
    out = run(tmp_path, plug, r, 'UserPromptSubmit')
    assert out['hookSpecificOutput']['hookEventName'] == 'UserPromptSubmit' and 'Fourth change' in context(out)
    assert run(tmp_path, plug, r, 'UserPromptSubmit') is None
    assert run(tmp_path, plug, r, 'SessionStart', session='s2') is None, 'one session has the job, not every new one'


def test_prompt_in_a_new_session_without_start_record_speaks(tmp_path):
    out = run(tmp_path, plugin(tmp_path), repo(tmp_path, stamp='aaaaaaaaaaaa'), 'UserPromptSubmit', session='fresh')
    assert out is not None


def test_cursor_gets_additional_context(tmp_path):
    out = run(tmp_path, plugin(tmp_path), repo(tmp_path, stamp='aaaaaaaaaaaa'), 'sessionStart', session='',
              conversation_id='c1')
    assert 'Second change' in out['additional_context']


def test_off_switch(tmp_path):
    env = dict(os.environ, HBCAD_DRAWING_COPY_CHECK='off', HBCAD_DRAWING_COPY_PLUGIN=str(plugin(tmp_path)),
               CLAUDE_CONFIG_DIR=str(tmp_path / 'config'), LOCALAPPDATA=str(tmp_path / 'local'))
    p = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, env=env, timeout=30,
                       input=json.dumps({'cwd': str(repo(tmp_path, stamp='aaaaaaaaaaaa')), 'session_id': 's'}))
    assert p.returncode == 0 and not p.stdout.strip()


def test_bad_input_fails_open(tmp_path):
    p = subprocess.run([sys.executable, str(HOOK)], input='not json', capture_output=True, text=True, timeout=30)
    assert p.returncode == 0 and not p.stdout.strip()


def test_wired_into_both_hook_lists():
    hooks = json.loads((ROOT / 'hooks' / 'hooks.json').read_text(encoding='utf-8'))['hooks']
    for event in ('SessionStart', 'UserPromptSubmit'):
        cmds = [h['command'] for g in hooks[event] for h in g['hooks']]
        assert any('drawing_copy_check.py' in c and 'run-py.sh' in c and c.endswith('|| true') for c in cmds), event
    cursor = json.loads((ROOT / 'hooks' / 'cursor-hooks.json').read_text(encoding='utf-8'))['hooks']
    assert any('drawing_copy_check.py' in h['command'] for h in cursor['sessionStart'])


def test_the_real_plugin_log_reads():
    sys.path.insert(0, str(ROOT / 'hooks'))
    import drawing_copy_check
    lines = drawing_copy_check.log_lines(ROOT)
    assert lines and len(lines[0][0]) == 12
