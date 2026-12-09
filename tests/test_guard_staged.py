"""guard-staged.sh: archives, including skill zips, are blocked."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "scripts" / "guard-staged.sh"


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _repo(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "ci@users.noreply.github.com")
    _git(repo, "config", "user.name", "ci")
    return repo


def _guard(repo):
    return subprocess.run(["sh", str(GUARD)], cwd=repo, capture_output=True, text=True)


def test_guard_blocks_skill_zip_even_when_skill_md_exists(tmp_path):
    repo = _repo(tmp_path)
    (repo / "skills" / "demo-skill").mkdir(parents=True)
    (repo / "skills" / "demo-skill" / "SKILL.md").write_text("---\nname: demo-skill\n---\n")
    (repo / "skills" / "demo-skill.zip").write_bytes(b"PK\x03\x04" + b"\x00" * 32)
    _git(repo, "add", "-f", "skills/demo-skill/SKILL.md", "skills/demo-skill.zip")
    r = _guard(repo)
    assert r.returncode == 1
    assert "demo-skill.zip" in r.stdout


def test_guard_blocks_zip_without_matching_skill(tmp_path):
    repo = _repo(tmp_path)
    (repo / "skills").mkdir()
    (repo / "skills" / "orphan.zip").write_bytes(b"PK\x03\x04" + b"\x00" * 32)
    _git(repo, "add", "-f", "skills/orphan.zip")
    r = _guard(repo)
    assert r.returncode == 1
    assert "orphan.zip" in r.stdout


def test_guard_still_blocks_other_archives(tmp_path):
    repo = _repo(tmp_path)
    (repo / "handoff.zip").write_bytes(b"PK\x03\x04" + b"\x00" * 32)
    _git(repo, "add", "-f", "handoff.zip")
    r = _guard(repo)
    assert r.returncode == 1
    assert "handoff.zip" in r.stdout


def test_guard_blocks_other_cad_formats(tmp_path):
    repo = _repo(tmp_path)
    names = ["a.SLDPRT", "b.sldasm", "c.x_t", "d.x_b", "e.sat", "f.dwg", "g.ipt", "h.iam", "i.f3z", "j.prt"]
    for n in names:
        (repo / n).write_bytes(b"x")
    _git(repo, "add", "-f", *names)
    r = _guard(repo)
    assert r.returncode == 1
    assert all(n in r.stdout for n in names)


def test_guard_allows_plain_source(tmp_path):
    repo = _repo(tmp_path)
    (repo / "part.py").write_text("print(1)\n")
    _git(repo, "add", "part.py")
    assert _guard(repo).returncode == 0
