import json, os, shutil, subprocess, sys, time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cad_sweep

DAY = 86400


def age(p: Path, days: float):
    t = time.time() - days * DAY
    for f in [p, *p.rglob("*")]:
        os.utime(f, (t, t))


def run(root: Path, name: str, files: dict, days: float, state: dict | None = None) -> Path:
    d = root / name
    d.mkdir(parents=True)
    for rel, data in files.items():
        f = d / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data if isinstance(data, bytes) else data.encode())
    if state is not None:
        (d / "state.json").write_text(json.dumps(state))
    age(d, days)
    return d


def cfg(tmp_path, **kw):
    base = dict(keep_days=90, keep_published_days=14, scan_library=[], models_dir=tmp_path / "models")
    base.update(kw)
    (tmp_path / "models").mkdir(exist_ok=True)
    return cad_sweep.Config(**base)


def verdicts(roots, c):
    return {r.path.name: r for r in cad_sweep.survey(roots, c)}


def test_recent_failed_run_is_kept_for_retry(tmp_path):
    runs = tmp_path / "runs"
    run(runs, "new", {"iter.step": "ISO-10303-21; a", "mesh.stl": "x"}, days=10)
    v = verdicts([runs], cfg(tmp_path))["new"]
    assert not v.delete and "retry" in v.reason


def test_old_failed_run_goes_after_retry_window(tmp_path):
    runs = tmp_path / "runs"
    run(runs, "old", {"iter.step": "ISO-10303-21; a", "mesh.stl": "x" * 1000}, days=120)
    v = verdicts([runs], cfg(tmp_path))["old"]
    assert v.delete and v.size >= 1000


def test_published_run_goes_sooner(tmp_path):
    runs = tmp_path / "runs"
    c = cfg(tmp_path)
    (c.models_dir / "job" / "revA").mkdir(parents=True)
    (c.models_dir / "job" / "revA" / "job.step").write_text("ISO-10303-21; same")
    run(runs, "pub", {"job.step": "ISO-10303-21; same", "render.png": "p"}, days=20)
    run(runs, "unpub", {"job.step": "ISO-10303-21; other", "render.png": "p"}, days=20)
    v = verdicts([runs], c)
    assert v["pub"].delete and "published" in v["pub"].reason
    assert not v["unpub"].delete


def test_same_size_different_bytes_is_not_published(tmp_path):
    runs = tmp_path / "runs"
    c = cfg(tmp_path)
    (c.models_dir / "j").mkdir(parents=True)
    (c.models_dir / "j" / "a.step").write_text("AAAA")
    run(runs, "r", {"a.step": "BBBB"}, days=20)
    assert not verdicts([runs], c)["r"].delete


def test_keep_marker_wins_over_age_and_abandoned(tmp_path):
    runs = tmp_path / "runs"
    run(runs, "k", {"KEEP": "", "ABANDONED": "", "a.step": "x"}, days=400)
    assert not verdicts([runs], cfg(tmp_path))["k"].delete


@pytest.mark.parametrize("marker", ["ABANDONED", "REJECTED"])
def test_marked_runs_go_at_once(tmp_path, marker):
    runs = tmp_path / "runs"
    run(runs, "m", {marker: "blob", "a.step": "x"}, days=0)
    v = verdicts([runs], cfg(tmp_path))["m"]
    assert v.delete and marker.lower() in v.reason.lower()


def test_only_copy_of_scan_keeps_the_run(tmp_path):
    runs = tmp_path / "runs"
    run(runs, "s", {"raw.ply": "scan", "a.step": "x"}, days=400)
    v = verdicts([runs], cfg(tmp_path))["s"]
    assert not v.delete and "scan" in v.reason


def test_scan_with_identical_copy_in_library_does_not_block(tmp_path):
    lib = tmp_path / "scans"
    lib.mkdir()
    (lib / "part.ply").write_text("scan-bytes")
    runs = tmp_path / "runs"
    run(runs, "s", {"raw.ply": "scan-bytes"}, days=400)
    assert verdicts([runs], cfg(tmp_path, scan_library=[lib]))["s"].delete


def test_fairsolid_scan_copy_checked_against_its_source(tmp_path):
    src = tmp_path / "orig.stl"
    src.write_text("scan-bytes")
    runs = tmp_path / "runs"
    run(runs, "fs", {"00_scan.stl": "scan-bytes", "10_clean.ply": "derived"}, days=400,
        state={"source": str(src), "stage": "finished", "primary": "runs/fs/80_part_faceted.step"})
    assert verdicts([runs], cfg(tmp_path))["fs"].delete
    src.write_text("changed")
    assert not verdicts([runs], cfg(tmp_path))["fs"].delete


def test_fairsolid_derived_meshes_are_not_scans(tmp_path):
    runs = tmp_path / "runs"
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "x.stl").write_text("scan-bytes")
    run(runs, "fs", {"00_scan.stl": "scan-bytes", "10_clean.ply": "d", "15_ideal.ply": "d"}, days=400,
        state={"stage": "finished"})
    assert verdicts([runs], cfg(tmp_path, scan_library=[lib]))["fs"].delete


def test_passed_unpublished_fairsolid_result_is_kept(tmp_path):
    runs = tmp_path / "runs"
    run(runs, "ok", {"00_scan.stl": "s", "50_part.step": "solid"}, days=400,
        state={"stage": "finished", "primary": "runs/ok/50_part.step", "fit": {"status": "OK"}})
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "s.stl").write_text("s")
    v = verdicts([runs], cfg(tmp_path, scan_library=[lib]))["ok"]
    assert not v.delete and "publish" in v.reason


def test_faceted_primary_is_not_a_finished_result(tmp_path):
    runs = tmp_path / "runs"
    run(runs, "fac", {"80_part_faceted.step": "tri"}, days=400,
        state={"stage": "finished", "primary": "runs/fac/80_part_faceted.step", "fit": {"status": "OK"}})
    assert verdicts([runs], cfg(tmp_path))["fac"].delete


def test_age_uses_newest_file_not_folder(tmp_path):
    runs = tmp_path / "runs"
    d = run(runs, "r", {"a.step": "x", "b.png": "y"}, days=400)
    t = time.time() - 5 * DAY
    os.utime(d / "b.png", (t, t))
    assert not verdicts([runs], cfg(tmp_path))["r"].delete


def test_link_is_never_followed_or_deleted(tmp_path):
    runs = tmp_path / "runs"
    target = run(tmp_path, "elsewhere", {"a.step": "x"}, days=400)
    runs.mkdir()
    try:
        (runs / "lnk").symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("no symlinks here")
    v = verdicts([runs], cfg(tmp_path))["lnk"]
    assert not v.delete and "link" in v.reason


def test_run_inside_git_repo_is_never_deleted(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    runs = repo / "runs"
    run(runs, "r", {"a.step": "x"}, days=400)
    v = verdicts([runs], cfg(tmp_path))["r"]
    assert not v.delete and "git" in v.reason


def test_git_ignored_runs_folder_can_be_swept(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text("runs/\n")
    runs = repo / "runs"
    run(runs, "old", {"a.step": "x"}, days=400)
    assert verdicts([runs], cfg(tmp_path))["old"].delete


def test_tracked_file_in_ignored_folder_keeps_the_run(tmp_path):
    if not shutil.which("git"):
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    runs = repo / "runs"
    run(runs, "r", {"a.step": "x"}, days=400)
    subprocess.run(["git", "-C", str(repo), "add", "runs/r/a.step"], check=True)
    (repo / ".gitignore").write_text("runs/\n")
    age(runs / "r", 400)
    assert not verdicts([runs], cfg(tmp_path))["r"].delete


def test_models_folder_is_refused_as_a_root(tmp_path):
    c = cfg(tmp_path)
    with pytest.raises(SystemExit):
        cad_sweep.survey([c.models_dir], c)
    with pytest.raises(SystemExit):
        cad_sweep.survey([c.models_dir / "job"], c)


def test_parent_of_models_folder_is_refused_as_a_root(tmp_path):
    c = cfg(tmp_path)
    with pytest.raises(SystemExit):
        cad_sweep.survey([tmp_path], c)


def test_unreadable_state_json_fails_safe(tmp_path):
    runs = tmp_path / "runs"
    d = run(runs, "bad", {"00_scan.stl": "only copy"}, days=400)
    (d / "state.json").write_text("{not json")
    age(d, 400)
    assert not verdicts([runs], cfg(tmp_path))["bad"].delete


def test_dry_run_deletes_nothing(tmp_path):
    runs = tmp_path / "runs"
    d = run(runs, "old", {"a.step": "x"}, days=400)
    assert cad_sweep.main(["--only", "--root", str(runs), "--models-dir", str(tmp_path / "models")]) == 0
    assert d.exists()


def test_apply_with_yes_deletes_only_flagged_and_logs(tmp_path):
    runs = tmp_path / "runs"
    old = run(runs, "old", {"a.step": "x"}, days=400)
    new = run(runs, "new", {"a.step": "x"}, days=1)
    log = tmp_path / "log.jsonl"
    rc = cad_sweep.main(["--only", "--root", str(runs), "--models-dir", str(tmp_path / "models"),
                         "--apply", "--yes", "--log", str(log)])
    assert rc == 0 and not old.exists() and new.exists()
    entries = [json.loads(l) for l in log.read_text().splitlines()]
    assert [Path(e["path"]).name for e in entries] == ["old"]


def test_apply_without_yes_needs_typed_yes(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    old = run(runs, "old", {"a.step": "x"}, days=400)
    monkeypatch.setattr("builtins.input", lambda *_: "no")
    cad_sweep.main(["--only", "--root", str(runs), "--models-dir", str(tmp_path / "models"), "--apply",
                    "--log", str(tmp_path / "l")])
    assert old.exists()


def test_mark_writes_marker(tmp_path):
    d = run(tmp_path / "runs", "r", {"a.step": "x"}, days=0)
    assert cad_sweep.main(["--mark", "REJECTED", str(d), "--why", "nowhere near the part"]) == 0
    assert "nowhere near" in (d / "REJECTED").read_text()


def test_mark_rejects_unknown_marker(tmp_path):
    d = run(tmp_path / "runs", "r", {"a.step": "x"}, days=0)
    with pytest.raises(SystemExit):
        cad_sweep.main(["--mark", "DELETE_ALL", str(d)])


def test_default_roots_are_parts_home_runs_and_fairsolid_runs(tmp_path):
    home = tmp_path / "home"
    (home / "jobA" / "runs" / "20260101-0000").mkdir(parents=True)
    (home / "jobA" / "src").mkdir(parents=True)
    fs = tmp_path / "fs"
    fs.mkdir()
    roots = cad_sweep.default_roots({"HBCAD_PARTS_HOME": str(home), "FAIRSOLID_RUNS": str(fs)},
                                    toml=tmp_path / "none.toml")
    assert home / "jobA" / "runs" in roots and fs in roots
    assert not any(r.name == "src" for r in roots)


def test_config_from_local_toml_cleanup_section(tmp_path):
    t = tmp_path / "local.toml"
    t.write_text('[paths]\nmodels_dir = "%s"\n[cleanup]\nkeep_days = "30"\nscan_library = "%s"\n'
                 % (tmp_path / "m", tmp_path / "lib"))
    c = cad_sweep.load_config({}, toml=t)
    assert c.keep_days == 30 and c.scan_library == [tmp_path / "lib"] and c.keep_published_days > 0
