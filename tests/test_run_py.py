"""hooks/run-py.sh never hangs on a Python that does not answer.

Found 2026-12-22 on a Windows Server PC: the Microsoft Store placeholder python3 in
AppData\\Local\\Microsoft\\WindowsApps came first on PATH and never returned, so the handbuilt-cad
session-start hooks hung. run-py.sh tries python, py -3, python3 in folders outside WindowsApps first,
WindowsApps last, with a time limit on each try.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_PY = ROOT / "hooks" / "run-py.sh"
HANG = "#!/bin/sh\nexec /bin/sleep 60\n"


def make_exe(folder, name, body):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(body)
    path.chmod(0o755)
    return path


@unittest.skipIf(os.name == "nt" or not Path("/bin/sleep").exists(), "needs POSIX exec and /bin/sleep")
class RunPyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.store = self.tmp / "AppData" / "Local" / "Microsoft" / "WindowsApps"
        self.real = self.tmp / "AppData" / "Local" / "Python" / "bin"
        self.real.mkdir(parents=True)
        (self.real / "python").symlink_to(sys.executable)
        self.tools = self.tmp / "tools"
        self.tools.mkdir()
        (self.tools / "sleep").symlink_to("/bin/sleep")
        self.hook = self.tmp / "hook.py"
        self.hook.write_text("import sys\nprint('ran', sys.argv[1:], sys.stdin.read())\nsys.exit(3)\n")

    def tearDown(self):
        self._tmp.cleanup()

    def run_py(self, dirs, secs="2"):
        env = {"PATH": os.pathsep.join(str(d) for d in dirs), "HB_PY_PROBE_SECS": secs}
        start = time.monotonic()
        out = subprocess.run(["/bin/sh", str(RUN_PY), str(self.hook), "a", "b"], env=env, input="payload",
                             capture_output=True, text=True, timeout=30)
        return out, time.monotonic() - start

    def test_store_placeholder_ahead_of_real_python_is_skipped_without_waiting(self):
        make_exe(self.store, "python3", HANG)
        make_exe(self.store, "python", HANG)
        out, took = self.run_py([self.store, self.real, self.tools])
        self.assertEqual((out.returncode, out.stdout.strip()), (3, "ran ['a', 'b'] payload"))
        self.assertLess(took, 1.5)

    def test_hanging_python_is_stopped_at_the_time_limit(self):
        odd = make_exe(self.tmp / "odd", "python", HANG).parent
        out, took = self.run_py([odd, self.real, self.tools], secs="1")
        self.assertEqual(out.returncode, 3)
        self.assertIn("did not answer within 1s", out.stderr)
        self.assertLess(took, 6)

    def test_only_a_placeholder_exits_127(self):
        make_exe(self.store, "python3", HANG)
        out, took = self.run_py([self.store, self.tools], secs="1")
        self.assertEqual((out.returncode, out.stdout), (127, ""))
        self.assertLess(took, 6)

    def test_python2_is_skipped(self):
        old = make_exe(self.tmp / "py2", "python", "#!/bin/sh\nexit 1\n").parent
        out, _ = self.run_py([old, self.real, self.tools])
        self.assertEqual(out.returncode, 3)

    def test_py_launcher_gets_dash_3(self):
        launcher = self.tmp / "launcher"
        make_exe(launcher, "py", f'#!/bin/sh\n[ "$1" = -3 ] || exit 1\nshift\nexec "{sys.executable}" "$@"\n')
        out, _ = self.run_py([launcher, self.tools])
        self.assertEqual((out.returncode, out.stdout.strip()), (3, "ran ['a', 'b'] payload"))


def test_hooks_json_uses_the_launcher():
    hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    for groups in hooks.values():
        for group in groups:
            for h in group["hooks"]:
                if re.search(r"/(no_cloud_fusion|drawing_ready)\.sh", h["command"]):     # plain sh: one must block with no Python, one calls run-py.sh itself
                    continue
                assert h["command"].startswith('sh "${CLAUDE_PLUGIN_ROOT}/hooks/run-py.sh" '), h["command"]
                assert "python3 " not in h["command"]


if __name__ == "__main__":
    unittest.main()
