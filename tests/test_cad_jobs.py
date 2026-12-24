"""Setup never runs under a running CAD job (DECISIONS 2026-12-23): the read-only check finds jobs by the Python
environment they use, setup.ps1 / setup.sh / the shortcut stop with exit 7 before they change anything, and on a clone PC
the shortcut updates the clone and runs its setup."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JOBS_SH = ROOT / "scripts" / "cad-jobs.sh"
PWSH = shutil.which("pwsh")
linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
needs_ps = pytest.mark.skipif(not PWSH, reason="needs PowerShell")


def clean_env(home, **extra):
    drop = ("UV_PROJECT_ENVIRONMENT", "SIM_VENV", "CLAUDE_CONFIG_DIR", "USERPROFILE", "LOCALAPPDATA")
    e = {k: v for k, v in os.environ.items() if k not in drop}
    e.update({"HOME": str(home), "CI": "1", **{k: str(v) for k, v in extra.items()}})
    return e


@pytest.fixture
def job(tmp_path):
    """A program that runs from <venv>/bin/python, like a part build."""
    started = []

    def start(venv: Path, count=1):
        exe = venv / "bin" / "python"
        exe.parent.mkdir(parents=True)
        shutil.copy2(shutil.which("bash"), exe)  # not sleep: some Ubuntus have one coreutils program that looks at its name
        for _ in range(count):
            p = subprocess.Popen([str(exe), "-c", "read -t 60 x; :"], stdin=subprocess.PIPE)
            started.append(p)
        time.sleep(0.2)
        assert p.poll() is None, "the stand-in job runs"
        return p
    yield start
    for p in started:
        p.kill()
        p.wait()


def sh(home, *args):
    return subprocess.run(["bash", str(JOBS_SH), *map(str, args)], capture_output=True, text=True, env=clean_env(home), timeout=60)


@linux
def test_no_job_is_exit_0_and_silent(tmp_path):
    (tmp_path / ".venvs" / "handbuilt-cad").mkdir(parents=True)
    r = sh(tmp_path)
    assert (r.returncode, r.stdout) == (0, ""), r.stdout + r.stderr


@linux
@pytest.mark.parametrize("where", [".venvs/handbuilt-cad", "simvenv", "elsewhere/env"])
def test_a_job_in_a_cad_environment_is_named_and_not_touched(tmp_path, job, where):
    p = job(tmp_path / where)
    r = sh(tmp_path, *([tmp_path / where] if where.startswith("elsewhere") else []))
    assert r.returncode == 7 and f"process {p.pid}:" in r.stdout, r.stdout + r.stderr
    assert p.poll() is None, "the job still runs"


@linux
def test_workers_of_one_job_are_named_once(tmp_path, job):
    """A real build on the home PC showed as 13 equal lines (2026-12-23)."""
    job(tmp_path / ".venvs" / "handbuilt-cad", count=4)
    r = sh(tmp_path)
    assert r.returncode == 7 and len(r.stdout.splitlines()) == 1, r.stdout


@linux
def test_loaded_libraries_count_when_the_name_does_not_show_it(tmp_path):
    """`source activate; python build.py`: the command line says only `python`, but the libraries come from the venv."""
    venv = tmp_path / ".venvs" / "handbuilt-cad"
    venv.mkdir(parents=True)
    lib = venv / "lib.so"
    lib.write_bytes(b"x" * 4096)
    code = "import mmap,sys,time; f=open(sys.stdin.readline().strip(),'rb'); m=mmap.mmap(f.fileno(),0,prot=mmap.PROT_READ); print('up',flush=True); time.sleep(60)"
    p = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        p.stdin.write(f"{lib}\n"); p.stdin.flush(); p.stdout.readline()
        r = sh(tmp_path)
        assert r.returncode == 7 and f"process {p.pid}:" in r.stdout
    finally:
        p.kill(); p.wait()


@linux
def test_setup_sh_stops_before_it_changes_anything(tmp_path, job):
    job(tmp_path / ".venvs" / "handbuilt-cad")
    pkg = tmp_path / "pkg"
    (pkg / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "setup.sh", pkg)
    shutil.copy2(JOBS_SH, pkg / "scripts")
    r = subprocess.run(["bash", str(pkg / "setup.sh")], capture_output=True, text=True, env=clean_env(tmp_path), timeout=60)
    assert r.returncode == 7 and "nothing changed" in r.stderr, r.stdout + r.stderr
    assert sorted(x.name for x in pkg.iterdir()) == ["scripts", "setup.sh"]


def ps(script, env, *args):
    return subprocess.run([PWSH, "-NoProfile", "-File", str(script), *args], capture_output=True, text=True, env=env,
                          timeout=120, stdin=subprocess.DEVNULL)


def local_with_stamp(tmp_path, clone):
    local = tmp_path / "local"
    (local / "handbuilt-cad").mkdir(parents=True)
    (local / "handbuilt-cad" / "setup-id.json").write_text(json.dumps({"setup_id": "x", "clone": str(clone), "pieces": ["venv"]}))
    return local


@linux
@needs_ps
def test_setup_ps1_stops_before_it_changes_anything(tmp_path, job):
    clone = tmp_path / "clone"
    p = job(clone / ".venv")
    local = local_with_stamp(tmp_path, clone)
    env = clean_env(tmp_path, LOCALAPPDATA=local)
    r = ps(ROOT / "setup.ps1", env, "-Pieces", "venv", "-NoPopup")
    assert r.returncode == 7, r.stdout + r.stderr
    assert f"process {p.pid}:" in r.stdout and "nothing changed" in r.stdout
    assert [x.name for x in (local / "handbuilt-cad").iterdir()] == ["setup-id.json"], "no package copied"


def test_setup_ps1_looks_before_the_package_moves():
    text = (ROOT / "setup.ps1").read_text(encoding="utf-8")
    assert text.index("cad-jobs.ps1') -Root") < text.index("Move-Item -LiteralPath $old") < text.index("sync --frozen")


@pytest.fixture
def clone_pc(tmp_path):
    """A PC that runs the toolkit from a clone, one commit behind its origin."""
    def git(*a, cwd=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null",
                        *map(str, a)], cwd=cwd, check=True, capture_output=True)
    src = tmp_path / "origin"
    src.mkdir()
    git("init", "-q", "-b", "main", cwd=src)
    (src / "SETUP-ID").write_text("one\n")
    (src / "setup.ps1").write_text("Write-Host 'ran old'; exit 0\n")
    git("add", ".", cwd=src); git("commit", "-qm", "one", cwd=src)
    clone = tmp_path / "clone"
    git("clone", "-q", src, clone)
    (src / "setup.ps1").write_text("Write-Host 'ran new'; exit 0\n")
    git("commit", "-qam", "two", cwd=src)
    return clone, clean_env(tmp_path, LOCALAPPDATA=local_with_stamp(tmp_path, clone))


@linux
@needs_ps
def test_shortcut_updates_the_clone_and_runs_its_setup(clone_pc):
    clone, env = clone_pc
    r = ps(ROOT / "pc-setup.ps1", env)
    assert r.returncode == 0 and "ran new" in r.stdout, r.stdout + r.stderr


@linux
@needs_ps
def test_shortcut_leaves_a_clone_with_changes_alone(clone_pc):
    clone, env = clone_pc
    (clone / "mine.txt").write_text("x")
    r = ps(ROOT / "pc-setup.ps1", env)
    assert r.returncode == 5 and "uncommitted" in r.stdout and "ran" not in r.stdout.replace("runs", ""), r.stdout
    assert "ran old" in (clone / "setup.ps1").read_text()


@linux
@needs_ps
def test_shortcut_does_not_pull_under_a_running_job(clone_pc, job):
    clone, env = clone_pc
    (clone / ".git" / "info" / "exclude").write_text(".venv\n")
    job(clone / ".venv")
    r = ps(ROOT / "pc-setup.ps1", env)
    assert r.returncode == 7 and "nothing changed" in r.stdout, r.stdout + r.stderr
    assert "ran old" in (clone / "setup.ps1").read_text()


# One setup at a time (DECISIONS 2026-12-24): two sessions can both find this PC's setup behind.

@pytest.fixture
def other_setup(tmp_path):
    """Another process that holds setup.ps1's lock, like a setup that is still running."""
    code = ("$m = New-Object System.Threading.Mutex($false, 'Global\\handbuilt-cad-setup'); [void]$m.WaitOne(0); "
            "[Console]::Out.WriteLine('up'); [void][Console]::In.ReadLine(); $m.ReleaseMutex()")
    p = subprocess.Popen([PWSH, "-NoProfile", "-Command", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                         env=clean_env(tmp_path))  # the same HOME: PowerShell on Linux keeps named locks there
    assert p.stdout.readline().strip() == "up"
    yield p
    p.kill()
    p.wait()


@linux
@needs_ps
def test_a_second_setup_is_skipped_and_changes_nothing(tmp_path, other_setup, clone_pc):
    clone, env = clone_pc
    before = (Path(env["LOCALAPPDATA"]) / "handbuilt-cad" / "setup-id.json").read_bytes()
    for script, args in (("setup.ps1", ("-Pieces", "nope", "-NoRelocate")), ("scripts/cad-jobs.ps1", ()), ("pc-setup.ps1", ())):
        r = ps(ROOT / script, env, *args)
        assert r.returncode == 9 and "running on this PC" in r.stdout, script + r.stdout + r.stderr
    assert "ran old" in (clone / "setup.ps1").read_text(), "no pull under a running setup"
    assert [(x.name, x.read_bytes()) for x in (Path(env["LOCALAPPDATA"]) / "handbuilt-cad").iterdir()] == [("setup-id.json", before)]


@linux
@needs_ps
def test_the_lock_ends_with_the_run_and_a_late_second_run_has_nothing_to_do(tmp_path):
    current, history = (ROOT / "SETUP-ID").read_text().strip(), (ROOT / "SETUP-ID-HISTORY").read_text().split()
    local = local_with_stamp(tmp_path, tmp_path / "gone")
    stamp = local / "handbuilt-cad" / "setup-id.json"
    env = clean_env(tmp_path, LOCALAPPDATA=local)
    for have in (current, "ffffffffffff"):  # just updated by another session; set up by a newer version than this copy
        stamp.write_text(json.dumps({"setup_id": have}))
        r = ps(ROOT / "setup.ps1", env, "-Pieces", "venv", "-NoPopup", "-IfBehind")
        assert r.returncode == 0 and "already up to date" in r.stdout, r.stdout + r.stderr
        assert [x.name for x in stamp.parent.iterdir()] == ["setup-id.json"]
    # behind: it goes on (here to the parts check, which stops it before anything changes); twice in one PowerShell window
    stamp.write_text(json.dumps({"setup_id": history[0]}))
    both = "foreach ($i in 1, 2) { & '%s' -Pieces nope -NoPopup -IfBehind -NoRelocate; \"code $LASTEXITCODE\" }" % (ROOT / "setup.ps1")
    r = subprocess.run([PWSH, "-NoProfile", "-Command", both], capture_output=True, text=True, env=env, timeout=120, stdin=subprocess.DEVNULL)
    assert r.stdout.count("code 2") == 2, r.stdout + r.stderr


@linux
@pytest.mark.skipif(not shutil.which("flock"), reason="needs flock")
def test_setup_sh_runs_one_at_a_time(tmp_path, job):
    job(tmp_path / ".venvs" / "handbuilt-cad")  # the run that gets the lock stops here, before it changes anything
    lock = tmp_path / ".config" / "handbuilt-cad" / "setup.lock"
    lock.parent.mkdir(parents=True)
    run = lambda: subprocess.run(["bash", str(ROOT / "setup.sh")], capture_output=True, text=True, env=clean_env(tmp_path), timeout=60)
    p = subprocess.Popen(["flock", "-o", str(lock), "bash", "-c", "echo up; read x"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "up"
        r = run()
        assert r.returncode == 9 and "SKIPPED" in r.stderr, r.stdout + r.stderr
    finally:
        p.communicate("\n", timeout=10)
    r = run()
    assert r.returncode == 7 and "WAIT" in r.stderr, "the lock went away with the other run"
