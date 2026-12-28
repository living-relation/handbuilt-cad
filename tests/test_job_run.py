import json, os, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import job_budget as jb
import job_run
import light_mesh

GB = jb.GB


def snap(cores=16, ram=32, busy=None, load=0.0):
    return jb.Snapshot(cores=cores, ram_avail=ram * GB, ram_total=ram * GB, load=load,
                       host_cores=cores if busy is not None else None, host_busy_pct=busy,
                       host_ram_free=ram * GB if busy is not None else None,
                       host_ram_total=ram * GB if busy is not None else None)


def test_share_is_modest():
    b = jb.compute(snap(16, 32), env={})
    assert b.reserve_cores == 4 and b.threads_total == 4  # 40% of 12 free cores
    assert b.ram_free < 0.5 * 32 * GB


def test_busy_pc_backs_off():
    quiet = jb.compute(snap(16, 32, busy=5), env={}).threads_total
    busy = jb.compute(snap(16, 32, busy=80), env={}).threads_total
    assert busy < quiet


def test_small_pc_still_runs_one():
    b = jb.compute(snap(4, 16), env={})
    assert b.threads_total == 1
    assert jb.admit(b, False, 2 * GB, 0)[0] == 1
    assert jb.admit(jb.compute(snap(4, 16), 1, 2 * GB, env={}), False, 2 * GB, 1)[0] == 0


def test_a_cloud_machine_keeps_one_core_and_a_pc_keeps_its_reserve(monkeypatch):
    cloud = lambda **k: jb.Snapshot(**{**dict(cores=4, ram_avail=15 * GB, ram_total=16 * GB, load=0.0, cloud=True), **k})
    b = jb.compute(cloud(), env={})
    assert b.threads_total == 3 and b.reserve_cores == 1 and b.ram_free == 11 * GB
    assert jb.compute(cloud(load=2.0), env={}).threads_total == 1      # other work there still counts
    assert jb.compute(cloud(), env={"HBCAD_SHARE": "0.4", "HBCAD_RESERVE_CORES": "2"}).threads_total == 1
    assert jb.compute(snap(4, 16), env={}).threads_total == 1          # the same size of PC: as before
    # only a cloud session's own Linux machine counts, never Windows or WSL
    monkeypatch.setattr(jb, "_host_probe", lambda *a: None); monkeypatch.setattr(jb.shutil, "which", lambda n: None)
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False); assert not jb.snapshot().cloud
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    if os.name == "posix":
        kernel = lambda r: monkeypatch.setattr(jb.os, "uname", lambda: os.uname_result(("Linux", "x", r, "", "x86_64")))
        kernel("6.18.44"); assert jb.snapshot().cloud
        kernel("5.15.0-microsoft-standard-WSL2"); assert not jb.snapshot().cloud
        kernel("6.18.44"); monkeypatch.setattr(jb.shutil, "which", lambda n: "/mnt/c/powershell.exe"); assert not jb.snapshot().cloud
    else:
        assert not jb.snapshot().cloud


def test_heavy_runs_alone_light_capped():
    b = jb.compute(snap(32, 64), env={})
    assert jb.admit(b, False, 2 * GB, 0)[0] == min(jb.LIGHT_CAP, b.threads_free)
    assert jb.admit(b, True, 8 * GB, 1)[0] == 0
    assert jb.admit(b, True, 8 * GB, 0)[0] == b.threads_free


def test_ram_gate():
    b = jb.compute(snap(16, 8), env={})
    assert jb.admit(b, False, 6 * GB, 0)[0] == 0


def test_env_overrides_and_share_ceiling():
    b = jb.compute(snap(16, 32), env={"HBCAD_SHARE": "0.9", "HBCAD_MAX_THREADS": "2"})
    assert b.threads_total == 2
    assert "50%" in b.note


def test_start_log_status_and_move(tmp_path):
    runs, dest = tmp_path / "runs", tmp_path / "models"
    probe = lambda own: snap(16, 32)
    script = ("import os,pathlib;d=pathlib.Path(os.environ['HBCAD_RUN_DIR']);"
              "(d/'out'/'a.txt').write_text('hi');print('T',os.environ['OMP_NUM_THREADS'])")
    rc = job_run.start("j1", [sys.executable, "-c", script], runs, dest, probe=probe, wait=0)
    assert rc == 0 and (dest / "a.txt").read_text() == "hi"
    assert not [p for p in runs.iterdir() if p.is_dir()]  # temp folder gone after verified move


def test_failure_keeps_folder(tmp_path):
    runs = tmp_path / "runs"
    rc = job_run.start("bad", [sys.executable, "-c", "print('boom');raise SystemExit(2)"], runs,
                       tmp_path / "m", probe=lambda o: snap(), wait=0)
    assert rc == 2
    (d,) = [p for p in runs.iterdir() if p.is_dir()]
    assert "boom" in (d / "job.log").read_text()
    assert json.loads((d / "status.json").read_text())["state"] == "failed"


def test_move_refuses_to_overwrite_different_file(tmp_path):
    runs, dest = tmp_path / "runs", tmp_path / "m"
    dest.mkdir(); (dest / "a.txt").write_text("OLD")
    rc = job_run.start("j", [sys.executable, "-c",
                       "import os,pathlib;(pathlib.Path(os.environ['HBCAD_RUN_DIR'])/'out'/'a.txt').write_text('NEW')"],
                       runs, dest, probe=lambda o: snap(), wait=0)
    assert rc == 3 and (dest / "a.txt").read_text() == "OLD" and any(runs.iterdir())


def test_no_room_exits_75_and_creates_nothing(tmp_path):
    runs = tmp_path / "runs"
    rc = job_run.start("j", [sys.executable, "-c", "pass"], runs, probe=lambda o: snap(2, 1), wait=0)
    assert rc == 75 and not [p for p in runs.iterdir() if p.is_dir()]


def test_two_jobs_get_own_folders(tmp_path):
    a = job_run.make_run_dir("j", tmp_path, "S"); b = job_run.make_run_dir("j", tmp_path, "S")
    assert a != b


def test_bad_job_name(tmp_path):
    with pytest.raises(SystemExit):
        job_run.make_run_dir("../x", tmp_path)


def test_remove_only_runs(tmp_path):
    (tmp_path / "other").mkdir()
    with pytest.raises(SystemExit):
        job_run.remove(tmp_path, "other")


def test_big_step_fine_tolerance_refused(tmp_path):
    f = tmp_path / "big.step"
    with open(f, "wb") as fh:
        fh.truncate(light_mesh.BIG_STEP_BYTES + 1)
    with pytest.raises(SystemExit):
        light_mesh.check_tolerance(f, 0.001, 0.01)
    light_mesh.check_tolerance(f, 0.003, 0.5)


def test_ray_cap():
    assert light_mesh.ray_sample(10**7) == 60000


def test_cli_options_before_command(tmp_path, monkeypatch):
    monkeypatch.setenv("HBCAD_RESERVE_CORES", "0")
    rc = job_run.main(["--runs-home", str(tmp_path / "r"), "start", "cli", "--stamp", "S1", "--move-to", str(tmp_path / "m"),
                       "--wait", "0", "--", sys.executable, "-c",
                       "import os,pathlib;(pathlib.Path(os.environ['HBCAD_RUN_DIR'])/'out'/'x').write_text('1')"])
    assert rc == 0 and (tmp_path / "m" / "x").exists()
