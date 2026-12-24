"""SETUP-ID: the committed id is fresh, the SessionStart check speaks only when a setup stamp differs, doctor reports it."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'hooks'))
import auto_update  # noqa: E402
import markers  # noqa: E402

HOOK = ROOT / 'hooks' / 'setup_check.py'
DOCTOR = ROOT / 'scripts' / 'doctor.py'
OLD = markers.setup_history()[0]


def env(home, local=None, **extra):
    e = {k: v for k, v in os.environ.items() if k not in ('LOCALAPPDATA', 'HBCAD_SETUP_CHECK', 'CLAUDE_CONFIG_DIR', 'HOME', 'USERPROFILE', 'CURSOR_VERSION')}
    e['HOME'] = str(home)
    e['USERPROFILE'] = str(home)
    if local is not None:
        e['LOCALAPPDATA'] = str(local)
    e.update(extra)
    return e


def hook(home, local=None, payload=None, **extra):
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload) if payload else '', capture_output=True,
                       text=True, env=env(home, local, **extra), timeout=30)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout) if p.stdout.strip() else None


def on(tmp_path):
    """A repo on a PC whose own switch is on, allowed in this Claude profile."""
    repo = tmp_path / 'repo'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    for d in (tmp_path / 'local' / 'handbuilt-cad', tmp_path / '.config' / 'handbuilt-cad'):
        if d.is_dir():
            (d / 'auto-update.json').write_text('{"pc": "on"}')
    (tmp_path / '.claude').mkdir()
    (tmp_path / '.claude' / 'settings.json').write_text(json.dumps({'autoMode': {'allow': ['$defaults', auto_update.ALLOW]}}))
    return {'cwd': str(repo)}


def stamp(path, setup_id, clone='/clone'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'owner': 'handbuilt-cad setup', 'setup_id': setup_id, 'clone': clone}))


def test_committed_id_is_fresh():
    assert markers.committed() == markers.setup_id(), 'a setup file changed: run python scripts/markers.py write'


def test_history_ends_with_the_current_id():
    history = markers.setup_history()
    assert history[-1] == markers.setup_id(), 'run python scripts/markers.py write'
    assert len(history) == len(set(history)), 'each id once'


def test_line_endings_do_not_change_the_id(tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    for d, nl in ((a, b'\n'), (b, b'\r\n')):
        for rel in markers.SETUP_FILES:
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_bytes(b'x' + nl + b'y' + nl)
    assert markers.setup_id(a) == markers.setup_id(b)


def test_content_change_changes_the_id(tmp_path):
    for rel in markers.SETUP_FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text('one\n')
    before = markers.setup_id(tmp_path)
    (tmp_path / 'setup.sh').write_text('two\n')
    assert before != markers.setup_id(tmp_path)


def test_no_stamp_is_silent(tmp_path):
    assert hook(tmp_path) is None


def test_matching_stamp_is_silent(tmp_path):
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', markers.committed())
    assert hook(tmp_path) is None


def test_behind_stamp_speaks_on_linux_side(tmp_path):
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', OLD, '/c/clone')
    out = hook(tmp_path, payload=on(tmp_path))
    text = out['systemMessage']
    assert 'PC setup is behind' in text and 'bash "/c/clone/setup.sh"' in text
    assert 'without asking' in text and 'once per PC' in text and 'Ask the user' not in text
    assert out['hookSpecificOutput']['hookEventName'] == 'SessionStart'


def test_behind_stamp_speaks_on_windows_side(tmp_path):
    local = tmp_path / 'local'
    stamp(local / 'handbuilt-cad' / 'setup-id.json', OLD, 'C:\\hb')
    text = hook(tmp_path, local, on(tmp_path))['systemMessage']
    assert 'setup.ps1' in text and 'C:\\hb' in text and '-Pieces' in text and '-WhatIf' not in text
    assert '-NoPopup -IfBehind' in text and 'another session is already running the setup. Skip it' in text


def test_notice_waits_for_cad_jobs_and_takes_a_refusal_as_the_answer(tmp_path):
    """Auto mode refused the command on two PCs (2026-12-22 and 23) and nobody was told; setup shares Python with builds."""
    local = tmp_path / 'local'
    stamp(local / 'handbuilt-cad' / 'setup-id.json', OLD, str(tmp_path / 'hb'))
    (tmp_path / 'hb' / '.git').mkdir(parents=True)
    text = hook(tmp_path, local, on(tmp_path))['systemMessage']
    assert text.index('cad-jobs.ps1') < text.index('pull --ff-only') < text.index('setup.ps1'), 'jobs, then pull, then setup'
    assert 'Exit 7' in text and 'never stop the job' in text
    assert 'auto mode' in text and 'Do not retry it, reword it' in text and 'nothing changed' in text
    assert 'do not change a permission or auto mode setting' in ' '.join(text.split())
    assert 'pull --ff-only` into PowerShell, then double-click "handbuilt-cad setup" on the Desktop' in text, 'by hand'


def test_pc_set_up_by_a_newer_version_is_left_alone(tmp_path):
    """An older synced copy told sessions a newer PC was behind (work and home PC, 2026-12-22)."""
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', 'ffffffffffff')
    assert hook(tmp_path) is None
    r = subprocess.run([sys.executable, str(DOCTOR)], capture_output=True, text=True, env=env(tmp_path), timeout=120)
    assert 'newer than this plugin copy' in r.stdout and 'PC setup: re-run' not in r.stdout


def test_cursor_gets_additional_context(tmp_path):
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', OLD, '/c/clone')
    for out in (hook(tmp_path, CURSOR_VERSION='1.7'), hook(tmp_path, payload={'cursor_version': '1.7'}),
                hook(tmp_path, payload={'conversation_id': 'c1'})):
        assert set(out) == {'additional_context'}
        assert 'PC setup is behind' in out['additional_context']
    assert 'systemMessage' in hook(tmp_path, payload={'cwd': str(tmp_path)})


def test_off_switch(tmp_path):
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', OLD)
    assert hook(tmp_path, HBCAD_SETUP_CHECK='off') is None


def test_doctor_reports_behind_and_never_suggests_install_without_a_stamp(tmp_path):
    def run(*a):
        return subprocess.run([sys.executable, str(DOCTOR), *a], capture_output=True, text=True, env=env(tmp_path), timeout=120)
    r = run('--strict')
    assert 'no setup stamp' in r.stdout and 'PC setup: git pull' not in r.stdout
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', OLD)
    r = run('--strict')
    assert r.returncode == 1 and 'Not up to date' in r.stdout and 'setup.ps1' in r.stdout
