"""SETUP-ID: the committed id is fresh, the SessionStart check speaks only when a setup stamp differs, doctor reports it."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import markers  # noqa: E402

HOOK = ROOT / 'hooks' / 'setup_check.py'
DOCTOR = ROOT / 'scripts' / 'doctor.py'


def env(home, local=None, **extra):
    e = {k: v for k, v in os.environ.items() if k not in ('LOCALAPPDATA', 'HBCAD_SETUP_CHECK', 'HOME', 'USERPROFILE', 'CURSOR_VERSION')}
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


def stamp(path, setup_id, clone='/clone'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'owner': 'handbuilt-cad setup', 'setup_id': setup_id, 'clone': clone}))


def test_committed_id_is_fresh():
    assert markers.committed() == markers.setup_id(), 'a setup file changed: run python scripts/markers.py write'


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
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', 'old', '/c/clone')
    out = hook(tmp_path)
    text = out['systemMessage']
    assert 'PC setup is behind' in text and 'bash "/c/clone/setup.sh"' in text
    assert 'without asking' in text and 'once per PC' in text and 'Ask the user' not in text
    assert out['hookSpecificOutput']['hookEventName'] == 'SessionStart'


def test_behind_stamp_speaks_on_windows_side(tmp_path):
    local = tmp_path / 'local'
    stamp(local / 'handbuilt-cad' / 'setup-id.json', 'old', 'C:\\hb')
    text = hook(tmp_path, local)['systemMessage']
    assert 'setup.ps1' in text and 'C:\\hb' in text and '-Pieces' in text and '-WhatIf' not in text


def test_cursor_gets_additional_context(tmp_path):
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', 'old', '/c/clone')
    for out in (hook(tmp_path, CURSOR_VERSION='1.7'), hook(tmp_path, payload={'cursor_version': '1.7'}),
                hook(tmp_path, payload={'conversation_id': 'c1'})):
        assert set(out) == {'additional_context'}
        assert 'PC setup is behind' in out['additional_context']
    assert 'systemMessage' in hook(tmp_path, payload={'cwd': str(tmp_path)})


def test_off_switch(tmp_path):
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', 'old')
    assert hook(tmp_path, HBCAD_SETUP_CHECK='off') is None


def test_doctor_reports_behind_and_never_suggests_install_without_a_stamp(tmp_path):
    def run(*a):
        return subprocess.run([sys.executable, str(DOCTOR), *a], capture_output=True, text=True, env=env(tmp_path), timeout=120)
    r = run('--strict')
    assert 'no setup stamp' in r.stdout and 'PC setup: git pull' not in r.stdout
    stamp(tmp_path / '.config' / 'handbuilt-cad' / 'setup-id.json', 'old')
    r = run('--strict')
    assert r.returncode == 1 and 'Not up to date' in r.stdout and 'setup.ps1' in r.stdout
