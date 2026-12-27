"""The app-lock tool ships with the plugin: its rule text, the session note and the PowerShell suites."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "tools" / "app-lock"
NAMES = ("fusion-desktop", "harness-design")


def test_rule_section_covers_both_locks_and_every_verb():
    text = (ROOT / "CAD-RULES.md").read_text(encoding="utf-8")
    section = text[text.index("## App locks"):text.index("## Electrical and design plans")]
    for word in (*NAMES, "acquire", "checkin", "release", "check -Name", "Never delete a lock file by hand",
                 "Waiting line", "leave", "-WaitSec"):
        assert word in section, word


def test_lock_files_live_in_the_plugins_own_folder():
    script = (LOCK / "app-lock.ps1").read_text(encoding="utf-8")
    assert "Join-Path $env:LOCALAPPDATA 'handbuilt-cad'" in script
    assert "paths.ps1" not in script
    for name in NAMES:
        assert f"'{name}.lock'" in script


def test_session_note_names_the_shipped_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("hook", ROOT / "hooks" / "cad_rules_pointer.py")
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    for text in (hook.message([]), hook.message(["file a.step"]), hook.message([], plugin_self=True)):
        assert "APP LOCKS" in text and str(LOCK / "app-lock.ps1") in text
        assert all(name in text for name in NAMES)
    assert (LOCK / "app-lock.ps1").is_file()


def test_the_waiting_line_keeps_the_lock_file_as_it_was():
    """A session with the older script must still read a lock taken by this one: the line has its own file."""
    script = (LOCK / "app-lock.ps1").read_text(encoding="utf-8")
    assert '$QueuePath = Join-Path $LockDir "$Name.queue"' in script
    fields = script[script.index("$new = [ordered]@{"):script.index("Write-Lock $new")]
    for word in ("holder", "kind", "repo", "started", "last_checkin", "files", "pinger_pid", "parent_pid", "computer"):
        assert word in fields, word
    assert "waiting" not in fields and "turn" not in fields


@pytest.mark.parametrize("suite", ["test-fusion-desktop-lock.ps1", "test-harness-lock.ps1", "test-waiting-line.ps1"])
def test_powershell_suites_pass(suite):
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if not shell:
        pytest.skip("no PowerShell on this machine; the suites run on a Windows PC")
    r = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(LOCK / "tests" / suite)],
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and "FAIL" not in r.stdout, r.stdout + r.stderr
