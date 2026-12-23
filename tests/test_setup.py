"""setup.sh / setup.ps1 behaviour that can be checked without running the install."""
import json, os, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = (ROOT / "setup.sh").read_text()


def _block(start, end):
    return SETUP[SETUP.index(start):SETUP.index(end)]


def _toml_paths(tmp_path, toml, key):
    (tmp_path / "local.toml").write_text(toml)
    script = _block("toml_paths() {", "# end toml_paths") + f"\ntoml_paths {key}\n"
    return subprocess.run(["bash", "-c", script], cwd=tmp_path, capture_output=True, text=True, check=True).stdout.strip()


def test_toml_paths_reads_only_paths_section(tmp_path):
    toml = '[other]\nparts_home = "/wrong"\nmodels_dir = "/wrong"\n\n[ paths ]\nparts_home = \'/right parts\'\nmodels_dir = "D:/cad/models"\n[later]\nparts_home = "/late"\n'
    assert _toml_paths(tmp_path, toml, "parts_home") == "/right parts"
    assert _toml_paths(tmp_path, toml, "models_dir") == "D:/cad/models"


def test_toml_paths_missing(tmp_path):
    assert _toml_paths(tmp_path, '[other]\nparts_home = "/wrong"\n', "parts_home") == ""
    assert _toml_paths(tmp_path, '[paths]\nparts_home_x = "/wrong"\n', "parts_home") == ""


def test_toml_paths_matches_paths_py(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import paths
    toml = '[x]\nparts_home = "/a"\n[paths]\nparts_home = "/b"\n'
    assert _toml_paths(tmp_path, toml, "parts_home") == paths._local("parts_home", tmp_path / "local.toml") == "/b"


PLUGIN_OK = "The handbuilt-cad plugin is present on claude.ai."
PLUGIN_MISSING = (
    "WARN: handbuilt-cad plugin not added on claude.ai yet: "
    "add catalog living-relation/handbuilt-cad and turn on handbuilt-cad."
)


def _run_step6(tmp_path):
    home = tmp_path / "home"; home.mkdir(exist_ok=True)
    root = tmp_path / "clone"; (root / "skills" / "demo").mkdir(parents=True)
    (root / "skills" / "demo" / "SKILL.md").write_text("x")
    env = dict(os.environ, HOME=str(home), ROOT=str(root))
    script = "set -euo pipefail\n" + _block("# 6. plugin", "# end 6")
    r = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr + r.stdout
    return home, r.stdout


def test_plugin_missing_does_not_copy_skills(tmp_path):
    home, out = _run_step6(tmp_path)
    assert not (home / ".claude" / "skills").exists()
    assert not (home / ".cursor" / "skills").exists()
    assert PLUGIN_MISSING in out
    assert PLUGIN_OK not in out
    assert "link" not in out.lower()


def test_plugin_present_when_settings_say_so(tmp_path):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text(json.dumps({
        "enabledPlugins": {"handbuilt-cad@handbuilt-cad-plugins": True}
    }))
    _, out = _run_step6(tmp_path)
    assert PLUGIN_OK in out
    assert PLUGIN_MISSING not in out
    assert "link" not in out.lower()


def test_plugin_explicit_off_is_the_missing_line(tmp_path):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text(json.dumps({
        "enabledPlugins": {"handbuilt-cad@handbuilt-cad-plugins": False}
    }))
    _, out = _run_step6(tmp_path)
    assert PLUGIN_MISSING in out
    assert PLUGIN_OK not in out


def test_step6_leaves_existing_skill_dirs_alone(tmp_path):
    home = tmp_path / "home"
    root = tmp_path / "clone"
    d = home / ".claude" / "skills"; d.mkdir(parents=True)
    (d / "gone").symlink_to(root / "skills" / "gone")
    _, out = _run_step6(tmp_path)
    assert (d / "gone").is_symlink()
    assert "link" not in out.lower()


def test_setup_does_not_offer_a_skill_switch():
    assert "--link-skills" not in SETUP and "LINK_SKILLS" not in SETUP and "NO_SKILLS" not in SETUP
    assert "skills: not linked" not in SETUP
    assert PLUGIN_MISSING in SETUP and PLUGIN_OK in SETUP
    ps1 = (ROOT / "setup.ps1").read_text()
    assert "LinkSkills" not in ps1 and "link-skills.ps1" not in ps1 and "NoSkills" not in ps1
    assert "skills: not linked" not in ps1
    assert PLUGIN_MISSING in ps1 and PLUGIN_OK in ps1


def test_ps1_runs_wsl_half():
    ps1 = (ROOT / "setup.ps1").read_text()
    for s in ("[switch]$NoWsl", "wsl.exe -d $WslDistro", "bash setup.sh", "'--no-models'",
              "wsl.exe not found", "Test-WslDistro", "$LASTEXITCODE -ne 0"):
        assert s in ps1, s
    assert "--link-skills" not in ps1 and "LinkSkills" not in ps1
    assert ps1.index("if ($NoWsl)") < ps1.index("wsl.exe -d $WslDistro")


def test_ps1_links_one_clone_into_wsl_never_clones():
    ps1 = (ROOT / "setup.ps1").read_text()
    assert "[string]$WslLink = ''" in ps1 and "WslClone" not in ps1 and "wsl_clone" not in ps1
    assert "@($WslLink, $lc, '~/projects/handbuilt-cad')" in ps1 and "wsl_link" in ps1 and "$sec -eq 'paths'" in ps1
    assert "git clone" not in ps1 and "wslpath -u $(& $sq $Root)" in ps1 and "wsl_link '$link' is not valid" in ps1 and "ln -s" in ps1
    assert "(exists, left as is)" in ps1 and ps1.count("exit 3") == 2 and "Nothing changed" in ps1
    assert ps1.index("[ -L ") < ps1.index("elif [ -e ") < ps1.index("ln -s")  # link check, then real-folder stop, then create
    assert "UV_PROJECT_ENVIRONMENT:-`$HOME/.venvs/handbuilt-cad" in ps1
    inst = (ROOT / "docs" / "wiki" / "Install.md").read_text()
    assert "~/projects/handbuilt-cad" in inst and "one clone" in inst.lower()


def _link_block(tmp_path):
    """The bash link step of setup.ps1 (between 'l=...' and 'export UV_'), with t/l given by the test."""
    ps1 = (ROOT / "setup.ps1").read_text()
    body = ps1[ps1.index('"if [ -L '):ps1.index('"export UV_PROJECT_ENVIRONMENT')]
    parts = [p.strip().rstrip("+").strip() for p in body.splitlines()]
    s = "".join(p[1:-1] for p in parts if p.startswith('"'))
    return s.replace('`"', '"').replace("`$", "$")


def _run_link(tmp_path, prep=None):
    t = tmp_path / "C" / "handbuilt-cad"; t.mkdir(parents=True, exist_ok=True)
    l = tmp_path / "home" / "projects" / "handbuilt-cad"
    if prep: prep(l)
    script = f"set -e; t='{t}'; l='{l}'; " + _link_block(tmp_path)
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    return t, l, r


def test_wsl_link_created_then_idempotent(tmp_path):
    t, l, r = _run_link(tmp_path)
    assert r.returncode == 0, r.stderr + r.stdout
    assert l.is_symlink() and l.resolve() == t.resolve() and "linked" in r.stdout
    _, _, r2 = _run_link(tmp_path)
    assert r2.returncode == 0 and "left as is" in r2.stdout


def test_wsl_link_never_overwrites_real_folder_or_other_link(tmp_path):
    def real(l): l.mkdir(parents=True); (l / "keep.txt").write_text("x")
    _, l, r = _run_link(tmp_path, real)
    assert r.returncode == 3 and "STOP" in r.stdout and (l / "keep.txt").read_text() == "x" and not l.is_symlink()
    other = tmp_path / "other"; other.mkdir()
    def wrong(l): l.parent.mkdir(parents=True); l.symlink_to(other)
    _, l2, r2 = _run_link(tmp_path / "b", wrong)
    assert r2.returncode == 3 and "STOP" in r2.stdout and l2.resolve() == other.resolve()


def test_setup_sh_linux_venv_outside_repo_on_windows_drive():
    assert 'case "$(pwd -P)" in /mnt/[a-z]/*) export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$HOME/.venvs/handbuilt-cad}"' in SETUP
    assert 'VENV="${UV_PROJECT_ENVIRONMENT:-$ROOT/.venv}"' in SETUP and 'export CAD_PY="\\${CAD_PY:-$VENV/bin/python}"' in SETUP
    assert "env -u UV_PROJECT_ENVIRONMENT" in SETUP

def test_ps1_wsl_command_survives_windows_powershell_51():
    """PS 5.1 mangles embedded double quotes in native args, so the bash script goes to wsl.exe base64-encoded."""
    ps1 = (ROOT / "setup.ps1").read_text()
    assert "bash -lc $cmd" not in ps1
    assert "[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(\"exec </dev/null; $cmd\"))" in ps1
    assert 'bash -lc "echo $b64 | base64 -d | bash"' in ps1


def test_setup_installs_sim_by_default_with_opt_out():
    assert "SIM=1;" in SETUP and "--no-sim) SIM=0" in SETUP and "sudo apt-get install -y $need" in SETUP
    assert "Or paste in a terminal:" in SETUP and "sudo -n true" in SETUP
    assert '"$UV" venv "$SIM_VENV" --python "$SIM_PY"' in SETUP and 'SIM_PY="${SIM_PYTHON:-$(cat .python-version)}"' in SETUP
    assert "sudo -n apt-get install -y $need" in SETUP and "setup.ps1 from Windows" in SETUP
    assert 'SIM_VENV="${SIM_VENV:-$HOME/simvenv}"' in SETUP
    assert "python3 " not in SETUP.split("# 2c.")[1].split("# 3.")[0]
    ps1 = (ROOT / "setup.ps1").read_text()
    assert "[switch]$NoSim" in ps1 and "if ($NoSim) { $shArgs += '--no-sim' }" in ps1
    assert "wsl.exe -d $WslDistro -u root -e bash -c" in ps1 and "DEBIAN_FRONTEND=noninteractive apt-get update" in ps1
    assert "-replace '=.*$', ''" in ps1 and ps1.index("-u root") < ps1.index("echo $b64 | base64 -d | bash")


def _sim_venv_check(tmp_path, owned, wrong=True):
    """Run setup.sh's sim venv check on a throwaway folder whose python says it is (or is not) another version."""
    venv = tmp_path / "simvenv"; (venv / "bin").mkdir(parents=True)
    (venv / "bin" / "python").write_text("#!/bin/sh\nexit %d\n" % wrong); (venv / "bin" / "python").chmod(0o755)
    (venv / "mine.txt").write_text("x")
    if owned:
        (venv / ".handbuilt-cad-owned").write_text("")
    script = "set -euo pipefail\nSIM_PY=3.13\nSIM_VENV='%s'\n" % venv.as_posix() + _block('  if [ -x "$SIM_VENV/bin/python" ] && ! ', "  # end sim venv check")
    return venv, subprocess.run(["bash", "-c", script], capture_output=True, text=True)


def test_sim_venv_on_another_python_is_deleted_when_setup_made_it(tmp_path):
    venv, r = _sim_venv_check(tmp_path, owned=True)
    assert r.returncode == 0 and "deleted" in r.stdout, r.stderr
    assert not venv.exists() and not list(tmp_path.iterdir()), "nothing is set aside"


def test_sim_venv_on_another_python_stops_setup_when_it_is_not_ours(tmp_path):
    venv, r = _sim_venv_check(tmp_path, owned=False)
    assert r.returncode == 4 and "STOP" in r.stderr and venv.as_posix() in r.stderr
    assert (venv / "mine.txt").exists() and [p.name for p in tmp_path.iterdir()] == ["simvenv"]


def test_sim_venv_on_the_right_python_is_kept(tmp_path):
    venv, r = _sim_venv_check(tmp_path, owned=True, wrong=False)
    assert r.returncode == 0 and not r.stdout and (venv / "mine.txt").exists()


def test_sim_apt_missing_strips_versions(tmp_path):
    (tmp_path / "apt-sim.txt").write_text("# c\ncalculix-ccx=2.21-1\n\ngmsh=4.14\n")
    bin_ = tmp_path / "bin"; bin_.mkdir()
    (bin_ / "dpkg-query").write_text("#!/bin/sh\n[ \"$3\" = gmsh ] && echo 'install ok installed'; exit 0\n")
    (bin_ / "dpkg-query").chmod(0o755)
    script = _block("  sim_apt_missing() {", "  # end sim_apt_missing") + "\nsim_apt_missing\n"
    env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}")
    r = subprocess.run(["bash", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    assert r.stdout.split() == ["calculix-ccx"]


def test_verify_fails_loudly_with_list(tmp_path):
    home = tmp_path / "home"; home.mkdir()
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "USER": "x"}
    r = subprocess.run(["bash", str(ROOT / "scripts" / "verify-install.sh")], env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "FAILED" in r.stderr
    for s in ("CAD_HOME", "CAD_PY", "MODELS_DIR", "HBCAD_PARTS_HOME", "build123d", "sim venv"):
        assert s in r.stderr, s
    assert "verify-install.sh" in SETUP and "exit 1" in SETUP.split("# 8. verify")[1]


def test_env_file_loads_in_bash_lc(tmp_path):
    home = tmp_path / "home"; home.mkdir()
    (home / ".profile").write_text("# existing\n")
    blk = _block("# 7. env file", "# end 7")
    pre = f"ROOT=/r; VENV=/v; MODELS=/m; PARTS=/p; SIM_VENV={home}/simvenv; PROFILE=1\n"
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    for _ in range(2):  # idempotent
        subprocess.run(["bash", "-c", "set -euo pipefail\n" + pre + blk], env=env, check=True, capture_output=True)
    assert (home / ".profile").read_text().count("handbuilt-cad/env.sh\"  # handbuilt-cad setup") == 1
    assert (home / ".profile").read_text().count("export SIM_VENV=") == 1
    assert all("# handbuilt-cad setup" in l for l in (home / ".profile").read_text().splitlines() if "handbuilt-cad" in l or "SIM_VENV" in l)


def test_profile_keeps_existing_sim_venv_line(tmp_path):
    home = tmp_path / "home"; home.mkdir()
    (home / ".profile").write_text('export SIM_VENV="$HOME/simvenv"\n')
    blk = _block("# 7. env file", "# end 7")
    pre = f"ROOT=/r; VENV=/v; MODELS=/m; PARTS=/p; SIM_VENV={home}/simvenv; PROFILE=1\n"
    subprocess.run(["bash", "-c", "set -euo pipefail\n" + pre + blk], env={"HOME": str(home), "PATH": "/usr/bin:/bin"}, check=True, capture_output=True)
    assert (home / ".profile").read_text().count("export SIM_VENV=") == 1
    out = subprocess.run(["env", "-i", f"HOME={home}", "bash", "-lc", 'echo "$CAD_HOME $CAD_PY $MODELS_DIR $HBCAD_PARTS_HOME $SIM_VENV"'],
                         capture_output=True, text=True).stdout.strip()
    assert out == f"/r /v/bin/python /m /p {home}/simvenv"


def test_install_cmd_is_setup_ps1_wrapper_passthrough():
    """install.cmd runs setup.ps1 with default args and %*; it must not add flags."""
    cmd = (ROOT / "install.cmd").read_text()
    assert "@echo off" in cmd
    assert 'cd /d "%~dp0"' in cmd
    assert "powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1 %*" in cmd
    assert "Exit code:" in cmd and "pause" in cmd
    assert "-NoSim" not in cmd and "-LinkSkills" not in cmd and "-NoWsl" not in cmd
    assert "-NoPopup" not in cmd and "-Quiet" not in cmd
    readme = (ROOT / "README.md").read_text()
    assert "`pull.cmd`" in readme and "`install.cmd`" in readme


def test_no_skill_upload_popup():
    ps1 = (ROOT / "setup.ps1").read_text()
    assert "[switch]$NoPopup" in ps1 and "[switch]$Quiet" in ps1
    assert "skill-upload-popup" not in ps1 and "upload new or changed" not in ps1.lower()
    assert not (ROOT / "scripts" / "skill-upload-popup.ps1").exists()


def test_setup_keeps_an_existing_hooks_path():
    sh = (ROOT / "setup.sh").read_text()
    ps1 = (ROOT / "setup.ps1").read_text()
    assert "git config --get core.hooksPath" in sh and 'if [ -z "$HP" ] || [ "$HP" = .githooks ]' in sh
    assert "git config --get core.hooksPath" in ps1 and "-not $hp -or $hp -eq '.githooks'" in ps1
    for text in (sh, ps1):
        assert text.count("git config core.hooksPath .githooks") == 1
