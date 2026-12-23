"""Background jobs never open a terminal window on Windows (DECISIONS 2026-12-23). A job started with no
console at all (DETACHED_PROCESS) gets a visible window for every console program it runs. The first tests read the
code everywhere; the last ones need Windows and look at the real console window."""
from __future__ import annotations

import ast
import ctypes
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JOBS = sorted(p for p in (ROOT / "hooks").glob("*.py")
              if "def spawn_background" in p.read_text(encoding="utf-8")
              or "def background" in p.read_text(encoding="utf-8"))
SPAWNERS = [p for p in JOBS if "def spawn_background" in p.read_text(encoding="utf-8")]

# The job: runs one console program the careless way, with no window flag. That program notes whether it has a
# window the owner can see, then stays a moment so the desktop can be looked at from outside too.
JOB = '''import subprocess, sys
from pathlib import Path
here = Path(__file__).resolve().parent
subprocess.run([sys.executable, str(here / "child.py"), str(here / "seen.txt")], capture_output=True)
'''
CHILD = '''import ctypes, os, sys, time
k, u = ctypes.windll.kernel32, ctypes.windll.user32
k.GetConsoleWindow.restype = ctypes.c_void_p
time.sleep(1)
h = k.GetConsoleWindow()
shown = bool(h) and bool(u.IsWindowVisible(ctypes.c_void_p(h)))
with open(sys.argv[1] + ".part", "w") as f:
    f.write("visible" if shown else "hidden")
os.replace(sys.argv[1] + ".part", sys.argv[1])
time.sleep(3)
'''


def calls(path: Path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"
                and node.func.attr in ("run", "Popen", "call", "check_call", "check_output")):
            yield node


def test_the_background_jobs_are_found():
    assert SPAWNERS


@pytest.mark.parametrize("path", JOBS, ids=lambda p: p.name)
def test_no_job_is_started_without_a_console(path):
    numbers = {n.value for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
               if isinstance(n, ast.Constant) and isinstance(n.value, int)}
    assert 0x08000000 in numbers, "start the job with CREATE_NO_WINDOW"
    names = {n.attr for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Attribute)}
    assert "DETACHED_PROCESS" not in names and 0x00000008 not in {
        n.left.value for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) and isinstance(n.left, ast.Constant)}


@pytest.mark.parametrize("path", SPAWNERS, ids=lambda p: p.name)
def test_every_program_a_job_runs_is_told_to_open_no_window(path):
    bare = [c.lineno for c in calls(path) if not {"creationflags", "start_new_session"} & {k.arg for k in c.keywords}]
    assert not bare, "%s: no creationflags on line %s" % (path.name, bare)


def load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_") + "_no_window", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def shown_windows() -> set:
    """Every visible terminal window on the desktop (the plain console and Windows Terminal)."""
    u, found = ctypes.windll.user32, set()
    kind = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def each(h, _):
        name = ctypes.create_unicode_buffer(120)
        u.GetClassNameW(ctypes.c_void_p(h), name, 120)
        if u.IsWindowVisible(ctypes.c_void_p(h)) and name.value in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"):
            found.add(h)
        return True
    u.EnumWindows(kind(each), None)
    return found


def look(folder: Path, start) -> tuple[str, set]:
    """Start the job and say what its console program saw, and which terminal windows came up."""
    (folder / "child.py").write_text(CHILD, encoding="utf-8")
    job, note, before = folder / "job.py", folder / "seen.txt", shown_windows()
    job.write_text(JOB, encoding="utf-8")
    start(job)
    new, stop = set(), time.time() + 60
    while time.time() < stop and not note.is_file():
        new |= shown_windows() - before
        time.sleep(0.1)
    new |= shown_windows() - before
    assert note.is_file(), "the job never ran"
    time.sleep(4)  # its program has ended, so no window is left behind
    return note.read_text(), new


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")
class TestRealConsole:
    def test_the_old_way_did_open_a_window(self, tmp_path):
        """Proves that the check below can see the fault."""
        seen, new = look(tmp_path, lambda job: subprocess.Popen(
            [sys.executable, str(job)], creationflags=0x00000008 | 0x00000200, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        assert seen == "visible" or new

    @pytest.mark.parametrize("path", SPAWNERS, ids=lambda p: p.name)
    def test_no_window_opens(self, path, tmp_path, monkeypatch):
        m = load(path)

        def start(job):
            monkeypatch.setattr(m, "__file__", str(job))  # it runs a copy of itself from the folder it is given
            m.spawn_background(tmp_path, tmp_path)
        assert look(tmp_path, start) == ("hidden", set())

    def test_a_long_cad_job_opens_no_window(self, tmp_path):
        """The real starter script, with the command it hands to Windows swapped for a small program."""
        text = (ROOT / "tools" / "launch_job.ps1").read_text(encoding="utf-8")
        assert text.count("$wsl = 'wsl.exe'") == 1

        def start(job):
            swap = text.replace("$wsl = 'wsl.exe'", "$wsl = '\"%s\" \"%s\" \"%s\"'" % (
                sys.executable, tmp_path / "child.py", tmp_path / "seen.txt"))
            script = tmp_path / "launch_job.ps1"
            script.write_text(swap, encoding="utf-8")
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Job", "t",
                                "-RunsHome", str(tmp_path / "runs"), "echo", "hi"], capture_output=True, text=True)
            assert r.returncode == 0 and "pid=" in r.stdout, r.stdout + r.stderr
        assert look(tmp_path, start) == ("hidden", set())
