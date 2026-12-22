"""No-clone PC setup (DECISIONS 2026-12-18): setup.ps1 runs from a plugin copy or download, every part is optional,
a small or marked PC is refused, and the extra command-line plugin copy is removed only where the claude.ai copy is
there. PowerShell tests run where pwsh is installed (GitHub's Linux runners have it)."""
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "setup.ps1"
RETIRE = ROOT / "scripts" / "retire-cli-copy.ps1"
LAUNCH = ROOT / "pc-setup.ps1"
PWSH = shutil.which("pwsh") or shutil.which("powershell")
needs_ps = pytest.mark.skipif(not PWSH, reason="needs PowerShell")
PARTS = ("venv", "models", "freecad", "wsl", "sim", "cfd", "cursor", "cleanup")
KEY = "handbuilt-cad@handbuilt-cad-plugins"


def run_ps(script, args, env=None):
    e = os.environ.copy()
    e.pop("CLAUDE_CONFIG_DIR", None)
    e.update(env or {})
    return subprocess.run([PWSH, "-NoProfile", "-File", str(script), *args], capture_output=True, text=True,
                          timeout=60, env=e, cwd=ROOT, stdin=subprocess.DEVNULL)


def fake_config(home: Path, name: str, rows: dict, synced: bool, package: bool = False) -> Path:
    cfg = home / name
    (cfg / "plugins").mkdir(parents=True)
    (cfg / "plugins" / "installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": rows}), encoding="utf-8")
    if synced:
        acc = cfg / "plugins" / "synced" / "acct"
        acc.mkdir(parents=True)
        (acc / "manifest.json").write_text(json.dumps({"plugins": [
            {"name": "handbuilt-cad", "updatedAt": "2026-12-18T00:00:00Z", "generation": 2}]}), encoding="utf-8")
        if package:
            pkg = acc / "handbuilt-cad~g2"
            pkg.mkdir()
            (pkg / "setup.ps1").write_text("exit 0\n", encoding="utf-8")
            (pkg / "SETUP-ID").write_text("x\n", encoding="utf-8")
    return cfg


def claude_shim(folder: Path) -> None:
    folder.mkdir(exist_ok=True)
    shim = folder / "claude"
    shim.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$CLAUDE_LOG\"\nexit 0\n", encoding="utf-8")
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)


def test_every_part_is_optional_and_named():
    ps1 = SETUP.read_text(encoding="utf-8")
    for part in PARTS:
        assert f"\n  {part} " in ps1, part
    assert "[string[]]$Pieces" in ps1 and "[string[]]$Skip" in ps1 and "[switch]$WhatIf" in ps1
    assert "pieces = @($Chosen)" in ps1, "the choice is saved as the next default"
    assert "offered = @($PartText.Keys)" in ps1, "a part added later is switched on for a saved choice"
    assert "if ($WhatIf)" in ps1 and "Dry run only. Nothing was changed." in ps1


def test_package_home_copy_skips_clone_and_lease_folders():
    ps1 = SETUP.read_text(encoding="utf-8")
    assert "Join-Path $StampDir 'package'" in ps1
    assert "'.git', '.in_use', '.venv', '.tools', 'local.toml'" in ps1
    assert "foreach ($keep in '.venv', '.tools', 'local.toml')" in ps1, "the venv survives an update"
    assert "-UsePackageHome" in ps1 and "exit 5" in ps1, "a clone PC is told to update its clone"


def test_hooks_only_in_a_checkout():
    assert "if ($inClone)" in SETUP.read_text(encoding="utf-8")
    sh = (ROOT / "setup.sh").read_text(encoding="utf-8")
    assert "--no-hooks" in sh and '[ "$NO_HOOKS" = 0 ] && [ -e .git ]' in sh


def test_no_command_line_install_anywhere():
    for f in (SETUP, RETIRE, LAUNCH, ROOT / "install-plugins.ps1"):
        text = f.read_text(encoding="utf-8")
        assert "'plugin', 'install'" not in text, f
        assert "'marketplace', 'add'" not in text, f


def test_skill_and_launcher_exist():
    skill = (ROOT / "skills" / "cad-setup" / "SKILL.md").read_text(encoding="utf-8")
    assert "-WhatIf" in skill and "-Pieces" in skill and "handbuilt-cad-no-install" in skill
    launch = LAUNCH.read_text(encoding="utf-8")
    assert "archive/refs/heads/main.zip" in launch and "setup.ps1" in launch
    other = "work" + "station"  # the other toolkit's name never appears in this repo (test_install_methods)
    for f in (LAUNCH, RETIRE, ROOT / "skills" / "cad-setup" / "SKILL.md"):
        assert other not in f.read_text(encoding="utf-8").lower()


@needs_ps
def test_marker_file_refuses(tmp_path):
    (tmp_path / "handbuilt-cad-no-install").write_text("", encoding="utf-8")
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate"], env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 4, p.stdout + p.stderr
    assert "do-not-install" in p.stdout and "Nothing changed." in p.stdout


@needs_ps
def test_small_disk_refuses_first_setup_only(tmp_path):
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "999999"], env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 4, p.stdout + p.stderr
    assert "GB free" in p.stdout
    (tmp_path / "handbuilt-cad").mkdir()
    (tmp_path / "handbuilt-cad" / "setup-id.json").write_text(json.dumps({"setup_id": "x", "pieces": ["venv"], "offered": list(PARTS)}),
                                                                encoding="utf-8")
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "999999"], env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Parts: venv (as chosen last time)" in p.stdout


@needs_ps
def test_whatif_lists_parts_and_changes_nothing(tmp_path):
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0", "-Pieces", "venv,wsl,sim", "-Skip", "sim"],
               env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Parts: venv, wsl" in p.stdout and "WOULD venv" in p.stdout and "SKIP  sim" in p.stdout
    assert not any(tmp_path.iterdir()), "a dry run writes nothing"


@needs_ps
def test_unknown_part_stops(tmp_path):
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0", "-Pieces", "venv,bogus"],
               env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 2 and "Unknown part(s): bogus" in p.stdout


@needs_ps
def test_sim_without_wsl_is_skipped(tmp_path):
    p = run_ps(SETUP, ["-WhatIf", "-NoRelocate", "-MinFreeGB", "0", "-Pieces", "venv,sim"],
               env={"LOCALAPPDATA": str(tmp_path), "CI": "1"})
    assert p.returncode == 0 and "Parts: venv" in p.stdout and "part sim runs inside WSL" in p.stdout


@needs_ps
def test_retire_removes_user_copy_only_where_synced_copy_exists(tmp_path):
    fake_config(tmp_path, ".claude", {KEY: [{"scope": "user"}, {"scope": "project", "projectPath": "C:/p/r"}]}, True)
    fake_config(tmp_path, ".claude-personal", {KEY: [{"scope": "user"}]}, False)
    claude_shim(tmp_path / "bin")
    log = tmp_path / "claude.log"
    p = run_ps(RETIRE, ["-UserHome", str(tmp_path)],
               env={"PATH": str(tmp_path / "bin") + os.pathsep + os.environ.get("PATH", ""), "CLAUDE_LOG": str(log)})
    assert p.returncode == 0, p.stdout + p.stderr
    calls = log.read_text(encoding="utf-8").splitlines()
    assert f"plugin uninstall {KEY} --scope user" in calls
    assert len([c for c in calls if "uninstall" in c]) == 1
    assert "--scope project" not in "\n".join(calls)
    assert "SKIP .claude keeps the project-scope copy" in p.stdout
    assert "WARN .claude-personal kept its command-line copy" in p.stdout


@needs_ps
def test_retire_whatif_calls_nothing(tmp_path):
    fake_config(tmp_path, ".claude", {KEY: [{"scope": "user"}]}, True)
    claude_shim(tmp_path / "bin")
    log = tmp_path / "claude.log"
    p = run_ps(RETIRE, ["-UserHome", str(tmp_path), "-WhatIf"],
               env={"PATH": str(tmp_path / "bin") + os.pathsep + os.environ.get("PATH", ""), "CLAUDE_LOG": str(log)})
    assert p.returncode == 0 and not log.exists() and "WOULD .claude: claude plugin uninstall" in p.stdout


@needs_ps
def test_launcher_prefers_the_synced_copy(tmp_path):
    fake_config(tmp_path, ".claude", {}, True, package=True)
    p = run_ps(LAUNCH, ["-Where"], env={"USERPROFILE": str(tmp_path), "HOME": str(tmp_path),
                                         "LOCALAPPDATA": str(tmp_path / "local")})
    assert p.returncode == 0, p.stdout + p.stderr
    assert "claude.ai synced copy" in p.stdout and "handbuilt-cad~g2" in p.stdout


@pytest.mark.skipif(os.name == "nt", reason="the shim is a POSIX script")
def test_linux_and_wsl_cleanup_same_rules(tmp_path):
    """retire-cli-copy.py: the same cleanup on Linux and inside WSL (the Windows script runs it there)."""
    fake_config(tmp_path, ".claude", {KEY: [{"scope": "user"}, {"scope": "project", "projectPath": "/p/r"}]}, True)
    fake_config(tmp_path, ".claude-personal", {KEY: [{"scope": "user"}]}, False)
    claude_shim(tmp_path / "bin")
    log = tmp_path / "claude.log"
    env = os.environ.copy()
    env.pop("CLAUDE_CONFIG_DIR", None)
    env.update({"PATH": str(tmp_path / "bin") + os.pathsep + env.get("PATH", ""), "CLAUDE_LOG": str(log)})

    def run(*extra):
        return subprocess.run(["python3", str(ROOT / "scripts" / "retire-cli-copy.py"), "--home", str(tmp_path), *extra],
                              capture_output=True, text=True, env=env, timeout=60)

    p = run("--dry-run")
    assert p.returncode == 0 and not log.exists() and "WOULD .claude: claude plugin uninstall" in p.stdout
    p = run()
    assert p.returncode == 0, p.stdout + p.stderr
    calls = log.read_text(encoding="utf-8").splitlines()
    assert f"plugin uninstall {KEY} --scope user" in calls
    assert len([c for c in calls if "uninstall" in c]) == 1
    assert "--scope project" not in "\n".join(calls)
    assert "SKIP .claude keeps the project-scope copy" in p.stdout
    assert "WARN .claude-personal kept its command-line copy" in p.stdout


def test_windows_cleanup_also_runs_in_wsl():
    text = RETIRE.read_text(encoding="utf-8")
    assert "retire-cli-copy.py" in text and "[switch]$NoWsl" in text
    assert "if ($NoWsl -or $TestHome) { return }" in text, "tests with -UserHome never reach the real WSL"
