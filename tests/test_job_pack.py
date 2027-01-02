"""tools/job_pack.py: one zip with the model, test data and rebuild scripts of a part, for anyone."""
import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import job_pack  # noqa: E402

STEP = "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"


@pytest.fixture
def job(tmp_path, monkeypatch):
    home = tmp_path / "parts"
    models = tmp_path / "models"
    monkeypatch.setenv("HBCAD_PARTS_HOME", str(home))
    monkeypatch.setenv("MODELS_DIR", str(models))
    monkeypatch.delenv("CAD_STAGING", raising=False)
    (home / "bracket" / "src").mkdir(parents=True)
    (home / "bracket" / "src" / "old_build.py").write_text("print('old')\n")
    for stamp, mass in (("20261201-0900", 1), ("20261205-1400", 2)):
        run = home / "bracket" / "runs" / stamp
        (run / "__pycache__").mkdir(parents=True)
        (run / "__pycache__" / "x.pyc").write_bytes(b"\0")
        (run / "report.json").write_text('{"mass_g": %d}\n' % mass)
        (run / "bracket.stl").write_bytes(b"solid x\nendsolid x\n")
    for version in ("revA", "revB"):
        (models / "bracket" / version).mkdir(parents=True)
        (models / "bracket" / version / "bracket.step").write_text(STEP + f"/* {version} */\n")
    (models / "bracket" / "revB" / "bracket.pdf").write_bytes(b"%PDF-1.4\n")
    project = tmp_path / "repo" / "cad" / "bracket"
    project.mkdir(parents=True)
    (project / "bracket.py").write_text("WIDTH = 40\n")
    (project / "MADE-WITH.md").write_text("build123d script\n")
    return {"project": project, "out": tmp_path / "out", "home": home, "models": models, "tmp": tmp_path}


def build(job, *extra):
    job_pack.main(["--job", "bracket", "--project", str(job["project"]), "--out", str(job["out"]),
                   "--date", "2026-12-09", *extra])
    z = zipfile.ZipFile(job["out"] / "bracket-job-pack-2026-12-09.zip")
    prefix = "bracket-job-pack-2026-12-09/"
    assert all(n.startswith(prefix) for n in z.namelist())
    return z, {n[len(prefix):] for n in z.namelist()}, prefix


def test_pack_holds_model_test_data_and_rebuild_scripts(job):
    z, names, _ = build(job)
    assert {"README.md", "MANIFEST.md", "CAD-RULES.md", "tools/check_step.py", "tools/render_views.py",
            "env/pyproject.toml", "env/uv.lock"} <= names
    assert {"project/bracket.py", "project/MADE-WITH.md", "scripts/old_build.py",
            "model/revB/bracket.step", "model/revB/bracket.pdf",
            "run/20261205-1400/report.json", "run/20261205-1400/bracket.stl"} <= names


def test_only_the_newest_version_and_run_unless_asked(job):
    _, names, _ = build(job)
    assert not any("revA" in n or "20261201-0900" in n or "__pycache__" in n for n in names)
    _, names, _ = build(job, "--all-versions")
    assert "model/revA/bracket.step" in names and "model/revB/bracket.step" in names


def test_manifest_lists_every_file_with_its_hash(job):
    z, names, prefix = build(job)
    text = z.read(prefix + "MANIFEST.md").decode()
    for name in names:
        assert f"`{name}`" in text, name
    digest = hashlib.sha256(z.read(prefix + "model/revB/bracket.step")).hexdigest()[:16]
    assert digest in text


def test_readme_is_for_anyone_and_names_the_real_files(job):
    z, _, prefix = build(job, "--note", "Shop copy for quoting.")
    text = z.read(prefix + "README.md").decode()
    for want in ("model/revB/bracket.step", "project/bracket.py", "run/20261205-1400/report.json",
                 "tools/check_step.py", "Shop copy for quoting."):
        assert want in text, want
    assert "grok" not in text.lower() and "handoff" not in text.lower()


def test_any_folder_can_be_packed_without_a_job_name(job):
    job_pack.main(["--name", "loose", "--add", f"{job['models'] / 'bracket'}=cad", "--out", str(job["out"]),
                   "--date", "2026-12-09"])
    names = zipfile.ZipFile(job["out"] / "loose-job-pack-2026-12-09.zip").namelist()
    assert "loose-job-pack-2026-12-09/cad/revB/bracket.step" in names


def test_refuses_a_pack_with_no_solid_model(job):
    with pytest.raises(SystemExit, match="no STEP file"):
        job_pack.main(["--name", "x", "--add", str(job["project"]), "--out", str(job["out"])])
    job_pack.main(["--name", "x", "--add", str(job["project"]), "--out", str(job["out"]), "--allow-no-model"])


@pytest.mark.parametrize("text, what", [
    ("api" + "_key = '" + "abcdefghij" * 2 + "'\n", "secret"),
    ("log: C:\\Users\\someone\\file\n", "user profile"),
])
def test_refuses_secrets_and_profile_paths(job, text, what):
    (job["project"] / "notes.md").write_text(text)
    with pytest.raises(SystemExit, match=what):
        build(job)
    build(job, "--skip", "notes.md")


def test_refuses_an_oversize_pack_and_leaves_no_zip(job):
    with pytest.raises(SystemExit, match="over the"):
        build(job, "--max-mb", "0.0001")
    assert not list(job["out"].glob("*.zip*")) and not list(job["out"].glob("_*"))


def test_never_writes_inside_a_git_repo(job):
    repo = job["tmp"] / "somerepo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    with pytest.raises(SystemExit, match="inside a git repo"):
        job_pack.main(["--job", "bracket", "--out", str(repo / "packs")])


def test_fairsolid_source_only_when_asked(job):
    _, names, _ = build(job)
    assert not any(n.startswith("fairsolid/") for n in names)
    _, names, _ = build(job, "--with-fairsolid")
    assert "fairsolid/pyproject.toml" in names and "fairsolid/README.md" in names
    assert not any(n.startswith("fairsolid/scripts/") for n in names)


def test_old_grok_handoff_builder_is_gone():
    assert not (ROOT / "pipelines" / "fairsolid" / "scripts" / "make_handoff.py").exists()
    assert not (ROOT / "pipelines" / "fairsolid" / "scripts" / "handoff_templates").exists()


def test_model_is_found_in_its_claude_project_folder(job):
    models = job["models"]
    (models / "ST185").mkdir()
    (models / "bracket").rename(models / "ST185" / "bracket")
    _, names, _ = build(job)
    assert "model/revB/bracket.step" in names
    (models / "Other" / "bracket" / "revC").mkdir(parents=True)
    with pytest.raises(SystemExit, match="--models-project"):
        build(job)
    _, names, _ = build(job, "--models-project", "ST185")
    assert "model/revB/bracket.step" in names
