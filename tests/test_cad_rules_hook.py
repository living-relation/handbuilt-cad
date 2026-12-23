"""The SessionStart CAD rules pointer (hooks/cad_rules_pointer.py, the user's G9 a 2026-11-25)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / 'hooks' / 'cad_rules_pointer.py'


def run(folder=None, payload=None):
    args = [sys.executable, str(HOOK)] + ([str(folder)] if folder else [])
    p = subprocess.run(args, input=json.dumps(payload) if payload else '', capture_output=True, text=True, timeout=30)
    assert p.returncode == 0
    return json.loads(p.stdout)['hookSpecificOutput']


def test_cad_folder_gets_full_pointer(tmp_path):
    (tmp_path / 'cad' / 'box' / 'src').mkdir(parents=True)
    (tmp_path / 'cad' / 'box' / 'MADE-WITH.md').write_text('x')
    out = run(tmp_path)
    assert out['hookEventName'] == 'SessionStart'
    assert 'this folder shows CAD work' in out['additionalContext']
    assert 'CAD-RULES.md' in out['additionalContext'] and 'Fasteners: always SR Fasteners' in out['additionalContext']


def test_model_file_counts(tmp_path):
    (tmp_path / 'part.step').write_text('x')
    assert 'shows CAD work' in run(tmp_path)['additionalContext']


def test_plain_folder_gets_short_line(tmp_path):
    (tmp_path / 'README.md').write_text('x')
    ctx = run(tmp_path)['additionalContext']
    assert ctx.startswith('HANDBUILT-CAD RULES: if this session turns to CAD work')


def test_cwd_from_payload(tmp_path):
    (tmp_path / 'models').mkdir()
    assert 'shows CAD work' in run(payload={'cwd': str(tmp_path), 'hook_event_name': 'SessionStart'})['additionalContext']


def test_skipped_dirs_do_not_count(tmp_path):
    (tmp_path / '.git' / 'x').mkdir(parents=True)
    (tmp_path / '.git' / 'x' / 'a.step').write_text('x')
    assert 'shows CAD work' not in run(tmp_path)['additionalContext']


def test_hooks_json_runs_the_script():
    cfg = json.loads((ROOT / 'hooks' / 'hooks.json').read_text())
    cmds = [h['command'] for g in cfg['hooks']['SessionStart'] for h in g['hooks']]
    assert any('cad_rules_pointer.py' in c and '${CLAUDE_PLUGIN_ROOT}' in c for c in cmds)


def _load_hook():
    import importlib.util
    spec = importlib.util.spec_from_file_location('cad_rules_pointer', HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_numbered_rule_is_listed_and_counted(tmp_path):
    import re
    text = (ROOT / 'CAD-RULES.md').read_text(encoding='utf-8')
    section = text.split('## CAD and drawing rules', 1)[1].split('\n## ', 1)[0]
    numbers = [int(n) for n in re.findall(r'^(\d+)\. ', section, re.M)]
    titles = _load_hook().rule_titles(ROOT / 'CAD-RULES.md')
    assert [n for n, _ in titles] == numbers == list(range(1, len(numbers) + 1))
    (tmp_path / 'part.step').write_text('x')
    ctx = run(tmp_path)['additionalContext']
    assert '%d rules' % len(numbers) in ctx
    assert all(t in ctx for _, t in titles)


def test_no_rule_count_is_typed_into_the_hook():
    import re
    code = HOOK.read_text(encoding='utf-8')
    assert not re.search(r'rules"? \(?1-\d+', code)
    assert not re.search(r'\b(22|28|3[0-9]) (fasteners|rebuild|BOMs|weldments|show)\b', code)


def test_plugin_repo_itself_gets_the_self_line():
    ctx = run(ROOT)['additionalContext']
    assert 'plugin repo itself' in ctx and 'shows CAD work' not in ctx


def test_cad_home_from_env_and_env_file(tmp_path):
    hook = _load_hook()
    assert hook.cad_home({'CAD_HOME': '/x/hb'}) == '/x/hb'
    f = tmp_path / 'env.sh'
    f.write_text('export CAD_HOME="${CAD_HOME:-/home/u/projects/handbuilt-cad}"\n')
    assert hook.cad_home({}, f) == '/home/u/projects/handbuilt-cad'
    assert hook.cad_home({}, tmp_path / 'missing.sh') == ''


def test_plugin_problem_rule_reaches_other_repos(tmp_path):
    (tmp_path / 'part.step').write_text('x')
    plain = tmp_path / 'plain'
    plain.mkdir()
    for ctx in (run(tmp_path)['additionalContext'], run(plain)['additionalContext']):
        assert 'PLUGIN PROBLEMS' in ctx and 'HB and WS Plugins' in ctx and 'do not change or push' in ctx
    assert 'PLUGIN PROBLEMS' not in run(ROOT)['additionalContext']
    rules = (ROOT / 'CAD-RULES.md').read_text(encoding='utf-8')
    assert "## Problems with the handbuilt-cad plugin: report, don't fix" in rules
    assert 'Plugin problem: handbuilt-cad' in rules


def run_raw(payload):
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True, text=True, timeout=30)
    assert p.returncode == 0
    return json.loads(p.stdout)


def test_cursor_gets_additional_context(tmp_path):
    (tmp_path / 'MADE-WITH.md').write_text('x', encoding='utf-8')
    out = run_raw({'cwd': str(tmp_path), 'cursor_version': '1.7'})
    assert set(out) == {'additional_context'}
    assert 'HANDBUILT-CAD RULES: this folder shows CAD work' in out['additional_context']


def test_cursor_payload_without_cwd_uses_the_workspace_root(tmp_path):
    (tmp_path / 'MADE-WITH.md').write_text('x', encoding='utf-8')
    out = run_raw({'workspace_roots': [str(tmp_path)], 'conversation_id': 'c1'})
    assert 'this folder shows CAD work' in out['additional_context']


def test_cursor_hook_list_runs_the_pointer_and_the_setup_check():
    cursor = json.loads((ROOT / 'hooks' / 'cursor-hooks.json').read_text(encoding='utf-8'))['hooks']
    cmds = [h['command'] for h in cursor['sessionStart']]
    assert sum('cad_rules_pointer.py' in c for c in cmds) == 1
    assert sum('setup_check.py' in c for c in cmds) == 1


def test_copy_without_the_rules_points_at_the_clone(tmp_path, monkeypatch):
    hook = _load_hook()
    copy = tmp_path / 'copy'
    clone = tmp_path / 'clone'
    (copy / 'hooks').mkdir(parents=True)
    clone.mkdir()
    (clone / 'CAD-RULES.md').write_text('## CAD and drawing rules\n', encoding='utf-8')
    monkeypatch.setattr(hook, 'PLUGIN', copy)
    assert hook.rules_root(str(clone)) == clone
    assert str(clone / 'CAD-RULES.md') in hook.message([], home=str(clone))
    (copy / 'CAD-RULES.md').write_text('x', encoding='utf-8')
    assert hook.rules_root(str(clone)) == copy
    assert hook.rules_root('') == copy
