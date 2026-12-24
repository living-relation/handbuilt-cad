"""Every script that reads git or gh output as text says it is UTF-8 (DECISIONS.md 2026-12-23).

With text=True alone, Python on Windows reads the output as cp1252: one byte cp1252 has no letter for kills the reader
thread, the output is lost and the exit code still says 0. This check finds such a call on any OS.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".claude", ".venv", "archives", "node_modules", "__pycache__", "tests"}


def calls_without_encoding(source):
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        named = {k.arg: k.value for k in node.keywords}
        call = ast.unparse(node)
        reads_git = "['git'" in call or "['gh'" in call or "_gh_cmd()" in call
        if getattr(named.get("text"), "value", None) is True and "encoding" not in named and reads_git:
            found.append(node.lineno)
    return found


def test_finds_the_call_that_lost_output():
    assert calls_without_encoding('subprocess.run(["git", "ls-files"], capture_output=True, text=True)') == [1]
    assert not calls_without_encoding('subprocess.run(["git", "ls-files"], text=True, encoding="utf-8")')


def test_every_git_and_gh_call_names_the_encoding():
    bad = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT)
        if SKIP & set(rel.parts) or path.name.startswith("test_"):
            continue
        bad += [f"{rel.as_posix()}:{line}" for line in calls_without_encoding(path.read_text(encoding="utf-8-sig"))]
    assert not bad, 'add encoding="utf-8", errors="replace" to: ' + ", ".join(bad)
