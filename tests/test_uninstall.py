"""scripts/uninstall.sh removes only what setup made for the plugin, never outside software or the user's files."""
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="uninstall.sh is the Linux/WSL uninstaller; run this file there")

ROOT = Path(__file__).resolve().parents[1]
MARKER = ".handbuilt-cad-owned"
TAG = "# handbuilt-cad setup"


def _clone(tmp_path):
    clone = tmp_path / "clone"
    (clone / "scripts").mkdir(parents=True)
    (clone / "scripts" / "uninstall.sh").write_text((ROOT / "scripts" / "uninstall.sh").read_text())
    (clone / ".tools").mkdir()
    (clone / ".tools" / "uv").write_text("x")
    (clone / "local.toml").write_text("[paths]\n")
    return clone


def _home(tmp_path, clone):
    home = tmp_path / "home"
    ours = home / ".venvs" / "handbuilt-cad"
    ours.mkdir(parents=True)
    (ours / MARKER).write_text("")
    sim = home / "simvenv"
    sim.mkdir()
    (sim / MARKER).write_text("")
    (home / ".config" / "handbuilt-cad").mkdir(parents=True)
    (home / ".config" / "handbuilt-cad" / "env.sh").write_text("export CAD_HOME=x\n")
    (home / ".profile").write_text(f"export EDITOR=vim\n. env.sh  {TAG}\nexport SIM_VENV=\"$HOME/simvenv\"  {TAG}\nalias ll='ls -l'\n")
    (home / "projects").mkdir()
    (home / "projects" / "handbuilt-cad").symlink_to(clone)
    for keep in ("cad-parts", "sim-runs", ".local/bin"):
        (home / keep).mkdir(parents=True)
    (home / ".local" / "bin" / "uv").write_text("x")
    return home


def _fake_bin(tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    log = tmp_path / "calls.log"
    for name in ("apt-get", "apt", "dpkg", "sudo", "pip", "pip3", "snap", "uv"):
        p = fake / name
        p.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\n')
        p.chmod(0o755)
    return fake, log


def _run(tmp_path, home, clone, *args, extra_env=None):
    fake, log = _fake_bin(tmp_path)
    env = {"HOME": str(home), "PATH": f"{fake}:/usr/bin:/bin"}
    env.update(extra_env or {})
    r = subprocess.run(["bash", str(clone / "scripts" / "uninstall.sh"), *args], env=env, capture_output=True, text=True)
    return r, log


def _snapshot(base):
    return sorted(str(p.relative_to(base)) for p in base.rglob("*"))


def test_preview_changes_nothing(tmp_path):
    clone = _clone(tmp_path)
    home = _home(tmp_path, clone)
    before = _snapshot(home) + _snapshot(clone)
    profile = (home / ".profile").read_text()
    r, log = _run(tmp_path, home, clone)
    assert r.returncode == 0, r.stderr
    assert "PREVIEW" in r.stdout and "would remove" in r.stdout
    assert _snapshot(home) + _snapshot(clone) == before
    assert (home / ".profile").read_text() == profile


def test_apply_removes_only_our_items(tmp_path):
    clone = _clone(tmp_path)
    home = _home(tmp_path, clone)
    r, log = _run(tmp_path, home, clone, "--apply")
    assert r.returncode == 0, r.stderr
    assert not (home / ".venvs").exists()
    assert not (home / "simvenv").exists()
    assert not (home / ".config" / "handbuilt-cad").exists()
    assert not (clone / ".tools").exists()
    assert not (home / "projects" / "handbuilt-cad").is_symlink()
    assert clone.is_dir() and (clone / "local.toml").exists()
    for keep in ("cad-parts", "sim-runs", ".local/bin/uv"):
        assert (home / keep).exists(), keep
    profile = (home / ".profile").read_text()
    assert TAG not in profile
    assert "export EDITOR=vim" in profile and "alias ll='ls -l'" in profile
    assert not list(home.glob(".profile.hbcad-bak-*"))  # no backups


def test_never_calls_a_package_manager(tmp_path):
    clone = _clone(tmp_path)
    home = _home(tmp_path, clone)
    _, log = _run(tmp_path, home, clone, "--apply")
    assert not log.exists() or log.read_text() == ""


def test_unmarked_env_is_left_alone_even_when_named_by_env_vars(tmp_path):
    clone = _clone(tmp_path)
    home = _home(tmp_path, clone)
    shared = tmp_path / "shared-venv"
    shared.mkdir()
    (shared / "keep.txt").write_text("x")
    (home / "simvenv" / MARKER).unlink()
    r, _ = _run(tmp_path, home, clone, "--apply", extra_env={"SIM_VENV": str(shared), "UV_PROJECT_ENVIRONMENT": str(shared)})
    assert r.returncode == 0, r.stderr
    assert (shared / "keep.txt").exists()
    assert (home / "simvenv").exists()
    assert "left alone" in r.stdout


def test_marker_in_a_linked_env_does_not_delete_the_target(tmp_path):
    clone = _clone(tmp_path)
    home = _home(tmp_path, clone)
    real = tmp_path / "real-env"
    real.mkdir()
    (real / MARKER).write_text("")
    (home / "simvenv" / MARKER).unlink()
    os.rmdir(home / "simvenv")
    (home / "simvenv").symlink_to(real)
    r, _ = _run(tmp_path, home, clone, "--apply")
    assert real.is_dir() and (real / MARKER).exists()


def test_link_to_another_folder_is_left_alone(tmp_path):
    clone = _clone(tmp_path)
    home = _home(tmp_path, clone)
    other = tmp_path / "other"
    other.mkdir()
    link = home / "projects" / "handbuilt-cad"
    link.unlink()
    link.symlink_to(other)
    _run(tmp_path, home, clone, "--apply")
    assert link.is_symlink()


def test_unknown_option_is_refused(tmp_path):
    clone = _clone(tmp_path)
    home = _home(tmp_path, clone)
    r, _ = _run(tmp_path, home, clone, "--force")
    assert r.returncode == 2
    assert (home / "simvenv").exists()


def test_setup_marks_only_its_own_default_paths():
    setup = (ROOT / "setup.sh").read_text()
    assert f'case "$VENV" in "$HOME/.venvs/handbuilt-cad"|"$ROOT/.venv") : > "$VENV/{MARKER}"' in setup
    assert f'elif [ "$SIM_VENV" = "$HOME/simvenv" ]; then : > "$SIM_VENV/{MARKER}"' in setup
    assert f"export SIM_VENV=\"$HOME/simvenv\"  {TAG}" in setup


def test_no_pc_specific_package_lists_ship():
    assert not (ROOT / "sim" / "rollback").exists()
    assert not list(ROOT.rglob("*packages-before*.txt"))


def test_uninstallers_never_remove_outside_software():
    for name in ("uninstall.sh", "uninstall.ps1"):
        text = (ROOT / "scripts" / name).read_text()
        for word in ("apt-get purge", "apt-get remove", "autoremove", "pip uninstall", "winget uninstall", "/opt/", "/usr/local"):
            assert word not in text, (name, word)


def test_windows_half_removes_only_unchanged_wrappers():
    text = (ROOT / "scripts" / "uninstall.ps1").read_text()
    assert "Get-FileHash" in text and "-Apply" in text
    assert "Remove-Item -LiteralPath $dst" in text
    assert "a lock is held" in text
