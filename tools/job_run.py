#!/usr/bin/env python3
"""Run one CAD job in its own run folder, with its own log and a capped thread count.

Why: two builds that wrote the same gate files clobbered each other, and heavy numeric jobs ate every
core while the user was also running Fusion. Each job here gets:
  - its own folder   <runs_home>/<job>-<YYYYMMDD-HHMMSS>/   (tools/paths.py runs_home)
  - its own log      job.log   (stdout + stderr of the command, plus start/end lines)
  - its own status   status.json  (running / ok / failed, exit code, times)
  - a thread cap     OMP_NUM_THREADS and the other math-library variables, sized at launch from the
                     computer (tools/job_budget.py): cores and free memory on Linux and, under WSL, on
                     Windows too, minus headroom for the host and for jobs already running; a job that
                     does not fit waits and is checked again, so nothing is oversubscribed
  - an out/ folder   the command writes its finished files there; HBCAD_RUN_DIR names the run folder

    python tools/job_run.py start <job> [--weight light|heavy] [--ram-gb N] [--threads N] [--wait SEC]
                                [--move-to DIR] [--stamp S] -- <command ...>
    python tools/job_run.py budget                  # what a new job could get right now
    python tools/job_run.py list [--older-than DAYS]
    python tools/job_run.py remove <run-name> --yes
    python tools/job_run.py env [--threads N]       # shell lines that apply a thread cap

On success with --move-to, every file in out/ is copied to DIR, byte-checked (sha256), and only then
is the whole run folder deleted. On failure, or when a copy does not verify, the folder is kept for a
retry until the user says to remove it. Without --move-to nothing is deleted. The tool never touches
a folder outside runs_home and never deletes on its own timer; stale runs are reviewed with `list`
and `tools/cad_sweep.py --root <runs_home>` (report first, typed yes).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import job_budget  # noqa: E402
import paths  # noqa: E402

DEFAULT_THREADS = 3  # only for `env` with no budget
THREAD_VARS = (
    "OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "BLIS_NUM_THREADS", "TBB_NUM_THREADS",
    "NUMBA_NUM_THREADS", "RAYON_NUM_THREADS",
)


def thread_env(n: int = DEFAULT_THREADS) -> dict:
    return {k: str(n) for k in THREAD_VARS}


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def make_run_dir(job: str, runs_home: Path, stamp: str | None = None) -> Path:
    if not job or any(c in job for c in '/\\:*?"<>| ') or job in (".", ".."):
        raise SystemExit(f"job_run: bad job name {job!r} (no spaces, slashes or other path characters)")
    if paths.in_git(runs_home):
        raise SystemExit(f"job_run: runs home {runs_home} is inside a git repo; set HBCAD_RUNS_HOME outside it")
    base = f"{job}-{stamp or time.strftime('%Y%m%d-%H%M%S')}"
    runs_home.mkdir(parents=True, exist_ok=True)
    for i in range(100):  # two starts in the same second must not share a folder
        d = runs_home / (base if i == 0 else f"{base}-{i}")
        try:
            d.mkdir()
        except FileExistsError:
            continue
        (d / "out").mkdir()
        return d
    raise SystemExit(f"job_run: cannot make a fresh folder for {base}")


def _write_status(d: Path, **kw):
    f = d / "status.json"
    cur = json.loads(f.read_text()) if f.exists() else {}
    cur.update(kw)
    tmp = d / "status.json.tmp"
    tmp.write_text(json.dumps(cur, indent=1))
    os.replace(tmp, f)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def move_out(run: Path, dest: Path) -> list[str]:
    """Copy run/out/** to dest, verify each by hash, never overwrite a different file. Returns names moved."""
    src = run / "out"
    files = sorted(p for p in src.rglob("*") if p.is_file())
    if not files:
        raise RuntimeError("out/ is empty: the job wrote no finished files")
    dest.mkdir(parents=True, exist_ok=True)
    plan = []
    for f in files:
        t = dest / f.relative_to(src)
        h = _sha(f)
        if t.exists() and _sha(t) != h:
            raise RuntimeError(f"{t} already exists with different bytes; not overwriting")
        plan.append((f, t, h))
    for f, t, h in plan:
        t.parent.mkdir(parents=True, exist_ok=True)
        if not t.exists():
            shutil.copy2(f, t)
        if _sha(t) != h:
            raise RuntimeError(f"copy of {f.name} did not verify")
    return [str(t) for _, t, _ in plan]


def _running(runs_home: Path):
    """Live jobs started by this tool: (count, threads, ram bytes)."""
    n = th = ram = 0
    for d in _runs(runs_home):
        try:
            st = json.loads((d / "status.json").read_text())
        except (OSError, ValueError):
            continue
        pid = st.get("pid")
        if st.get("state") != "running" or not pid:
            continue
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            continue
        except OSError:
            pass
        n += 1; th += int(st.get("threads") or 0); ram += int(st.get("ram_bytes") or 0)
    return n, th, ram


class _Lock:
    """One admission at a time, so two starts cannot both see the same free cores."""
    def __init__(self, runs_home: Path):
        runs_home.mkdir(parents=True, exist_ok=True)
        self.f = open(runs_home / ".admit.lock", "a")
    def __enter__(self):
        try:
            import fcntl
            fcntl.flock(self.f, fcntl.LOCK_EX)
        except ImportError:
            pass
        return self
    def __exit__(self, *a):
        self.f.close()


def start(job, cmd, runs_home, move_to=None, threads=None, stamp=None, heavy=False, ram_gb=None,
          wait=1800, poll=15, probe=None) -> int:
    """probe(own_threads) -> job_budget.Snapshot, replaceable in tests."""
    probe = probe or (lambda own: job_budget.snapshot(own))
    ram_est = int((ram_gb if ram_gb is not None else (8 if heavy else 2)) * job_budget.GB)
    deadline = time.time() + wait
    while True:
        with _Lock(runs_home):  # decide and reserve under one lock
            n, th, ram = _running(runs_home)
            b = job_budget.compute(probe(th), th, ram)
            t, why = job_budget.admit(b, heavy, ram_est, n, threads)
            if t:
                d = make_run_dir(job, runs_home, stamp)
                _write_status(d, job=job, state="running", started=_now(), pid=os.getpid(), threads=t,
                              ram_bytes=ram_est, heavy=heavy, command=cmd,
                              move_to=str(move_to) if move_to else None, budget=b.note)
                break
        if time.time() >= deadline:
            print(f"job_run: no room for {job} after waiting ({why}). Not started; nothing was created.")
            return 75
        print(f"job_run: waiting: {why}", flush=True)
        time.sleep(poll)
    env = {**os.environ, **thread_env(t), "HBCAD_RUN_DIR": str(d), "HBCAD_JOB": job,
           "PYTHONUNBUFFERED": "1"}
    print(f"job_run: {d} ({t} thread(s))")
    rc = 1
    with open(d / "job.log", "a", buffering=1, encoding="utf-8") as lf:
        lf.write(f"[{_now()}] start {job} threads={t} ram_est={ram_est / job_budget.GB:.1f}GB {b.note} dir={d}\n"
                 f"[{_now()}] cmd: {' '.join(cmd)}\n")
        try:  # nice 10: the job yields to the user's own programs
            rc = subprocess.run(cmd, cwd=d, env=env, stdout=lf, stderr=subprocess.STDOUT,
                                preexec_fn=(lambda: os.nice(10)) if hasattr(os, "nice") else None).returncode
        except OSError as e:
            lf.write(f"job_run: cannot start command: {e}\n")
            rc = 127
        lf.write(f"[{_now()}] command exit {rc}\n")
        if rc == 0 and move_to:
            try:
                moved = move_out(d, Path(move_to))
                lf.write(f"[{_now()}] moved {len(moved)} file(s) to {move_to}, hashes verified\n")
            except Exception as e:  # keep the folder: nothing is deleted when the move is not proven
                rc = 3
                lf.write(f"[{_now()}] MOVE FAILED: {e}. Run folder kept.\n")
    if rc == 0 and move_to:
        shutil.rmtree(d)
        print(f"job_run: ok, files moved to {move_to}, run folder removed")
        return 0
    if rc == 0:
        _write_status(d, state="ok", ended=_now(), exit=0)
        print(f"job_run: ok, kept {d} (no --move-to)")
        return 0
    _write_status(d, state="failed", ended=_now(), exit=rc)
    print(f"job_run: FAILED exit {rc}; kept {d} (see job.log). Remove only when the user says so.")
    return rc


def _size(d: Path) -> int:
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file())


def _runs(runs_home: Path):
    if not runs_home.is_dir():
        return
    for d in sorted(runs_home.iterdir()):
        if d.is_dir() and not d.is_symlink() and (d / "status.json").exists():
            yield d


def listing(runs_home: Path, older_than: float | None = None) -> list[dict]:
    rows = []
    for d in _runs(runs_home):
        st = json.loads((d / "status.json").read_text())
        files = [f.stat().st_mtime for f in d.rglob("*") if f.is_file()]
        age = (time.time() - max(files, default=d.stat().st_mtime)) / 86400
        if older_than is not None and age < older_than:
            continue
        rows.append({"name": d.name, "state": st.get("state"), "exit": st.get("exit"),
                     "mb": round(_size(d) / 1e6, 1), "age_days": round(age, 1)})
    return rows


def remove(runs_home: Path, name: str) -> None:
    d = (runs_home / name)
    if d.parent.resolve() != runs_home.resolve() or d.is_symlink() or not (d / "status.json").exists():
        raise SystemExit(f"job_run: {name} is not a run folder under {runs_home}")
    shutil.rmtree(d)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs-home", help="override $HBCAD_RUNS_HOME / [paths] runs_home")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("job"); s.add_argument("--move-to")
    s.add_argument("--threads", type=int, help="ask for at most N threads (still limited by the share)")
    s.add_argument("--weight", choices=["light", "heavy"], default="light")
    s.add_argument("--ram-gb", type=float, help="memory the job needs (default 2 light, 8 heavy)")
    s.add_argument("--wait", type=int, default=1800, help="seconds to wait for room (exit 75 if none)")
    s.add_argument("--stamp")
    l = sub.add_parser("list"); l.add_argument("--older-than", type=float)
    r = sub.add_parser("remove"); r.add_argument("name"); r.add_argument("--yes", action="store_true")
    sub.add_parser("budget")
    e = sub.add_parser("env"); e.add_argument("--threads", type=int, default=DEFAULT_THREADS)
    argv = list(sys.argv[1:] if argv is None else argv)
    tail = []
    if "--" in argv:  # the job's own command is everything after the first --
        i = argv.index("--"); argv, tail = argv[:i], argv[i + 1:]
    a = ap.parse_args(argv)
    home = Path(a.runs_home) if a.runs_home else paths.runs_home()
    if a.cmd == "start":
        cmd = tail
        if not cmd:
            raise SystemExit("job_run: give a command after --")
        return start(a.job, cmd, home, a.move_to, a.threads, a.stamp, a.weight == "heavy", a.ram_gb, a.wait)
    if a.cmd == "list":
        rows = listing(home, a.older_than)
        for x in rows:
            print(f"{x['name']:50} {x['state']:8} exit={x['exit']!s:4} {x['mb']:9.1f} MB {x['age_days']:6.1f} d")
        print(f"{len(rows)} run(s) in {home}. Nothing deleted.")
        return 0
    if a.cmd == "remove":
        if not a.yes:
            raise SystemExit("job_run: remove deletes the folder; run again with --yes only after the user said so")
        remove(home, a.name); print(f"removed {a.name}"); return 0
    if a.cmd == "budget":
        n, th, ram = _running(home)
        sn = job_budget.snapshot(th)
        print(json.dumps({"running_jobs": n, "snapshot": job_budget.asdict(sn),
                          "budget": job_budget.asdict(job_budget.compute(sn, th, ram))}, indent=1))
        return 0
    for k, v in thread_env(a.threads).items():
        print(f"export {k}={v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
