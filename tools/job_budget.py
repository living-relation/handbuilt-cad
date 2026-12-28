#!/usr/bin/env python3
"""How much of this computer a CAD job may use right now, without crowding the host or other programs.

Nothing here is tied to one machine. At each job start it reads:
  - the cores and free memory the Linux side (WSL or native) can see;
  - when run under WSL, the Windows side too (CPU busy %, free memory) through powershell.exe, so a
    CAD program running on Windows (Fusion and the like) counts against the budget;
  - the jobs already running from this tool (their thread counts and memory estimates).
It is deliberately modest. A firm reserve is kept for Windows and other programs:
  reserve cores = max(2, 25% of cores)        (HBCAD_RESERVE_CORES overrides)
  reserve memory = max(4 GB, 15% of total)    (HBCAD_RESERVE_RAM_GB overrides)
All our jobs together may use at most SHARE = 40% (HBCAD_SHARE, never above 50%) of the cores and memory
that are free after that reserve and after what other programs are using right now.
  light job: up to LIGHT_CAP (2) threads; several run side by side while the share lasts
  heavy job: the whole share, and only alone
A cloud session's own machine (CLAUDE_CODE_REMOTE=true, no Windows side) is different: nobody has Fusion or anything else
open there and it is thrown away afterwards. There one core and the memory reserve are kept, and our jobs may use the rest
(HBCAD_SHARE and HBCAD_RESERVE_CORES still override). Work already running there still counts against it.
A busy PC shrinks the share, so jobs back off. A job that does not fit waits and is checked again
(job_run.py --wait); nothing is oversubscribed.
It never changes the WSL limits (no .wslconfig change) and never reads or writes outside /proc and the probe.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from dataclasses import dataclass, asdict

LIGHT_CAP = 2
SHARE = 0.4  # fraction of the free cores and free memory all our jobs together may use
GB = 1024 ** 3


@dataclass
class Snapshot:
    cores: int            # cores the job can see (WSL: the VM's share, which the user already set)
    ram_avail: int        # bytes free for new work on the Linux side
    ram_total: int
    load: float           # cores' worth of busy work from outside our own jobs
    host_cores: int | None = None
    host_busy_pct: float | None = None
    host_ram_free: int | None = None
    host_ram_total: int | None = None
    source: str = "linux"
    cloud: bool = False   # a cloud session's throwaway machine: no user and no other programs to keep cores for


def _meminfo() -> tuple[int, int]:
    try:
        d = {}
        for ln in open("/proc/meminfo"):
            k, v = ln.split(":", 1)
            d[k] = int(v.split()[0]) * 1024
        return d.get("MemAvailable", d.get("MemFree", 0)), d.get("MemTotal", 0)
    except OSError:
        try:
            import psutil
            m = psutil.virtual_memory()
            return int(m.available), int(m.total)
        except Exception:
            return 2 * GB, 4 * GB  # unknown: assume a small machine, never a big one


def _host_probe(timeout: float = 20.0) -> dict | None:
    """Windows side from inside WSL. Best effort; None when not under WSL or the call fails."""
    ps = shutil.which("powershell.exe")
    if not ps:
        return None
    cmd = ("$o=Get-CimInstance Win32_OperatingSystem;$c=Get-CimInstance Win32_Processor;"
           "[pscustomobject]@{busy=[double](($c|Measure-Object LoadPercentage -Average).Average);"
           "cores=[int](($c|Measure-Object NumberOfLogicalProcessors -Sum).Sum);"
           "free=[int64]$o.FreePhysicalMemory*1024;total=[int64]$o.TotalVisibleMemorySize*1024}|ConvertTo-Json -Compress")
    try:
        r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", cmd],
                           capture_output=True, text=True, timeout=timeout)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return None


def _is_cloud() -> bool:
    """Only a Claude cloud session's Linux machine. Never Windows and never WSL, whatever the variable says."""
    return (os.environ.get("CLAUDE_CODE_REMOTE") == "true" and os.name == "posix"
            and "microsoft" not in os.uname().release.lower() and not shutil.which("powershell.exe"))


def snapshot(own_threads_running: int = 0, host: bool = True) -> Snapshot:
    cores = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    avail, total = _meminfo()
    try:
        load = max(0.0, os.getloadavg()[0] - own_threads_running)  # our own jobs are counted separately
    except (OSError, AttributeError):
        load = 0.0
    s = Snapshot(cores=cores, ram_avail=avail, ram_total=total, load=load)
    s.cloud = _is_cloud()
    if s.cloud:
        s.source = "cloud"
    h = _host_probe() if host else None
    if h:
        s.host_cores = int(h.get("cores") or 0) or None
        s.host_busy_pct = float(h.get("busy") or 0.0)
        s.host_ram_free = int(h.get("free") or 0) or None
        s.host_ram_total = int(h.get("total") or 0) or None
        s.source = "linux+windows"
    return s


@dataclass
class Budget:
    threads_free: int     # threads a new job may take now
    threads_total: int    # the most all our jobs together may use right now
    ram_free: int         # bytes a new job may take now
    reserve_cores: int
    reserve_ram: int
    note: str = ""


def compute(s: Snapshot, running_threads: int = 0, running_ram: int = 0, env=None) -> Budget:
    """Modest, never greedy: all jobs together get at most SHARE (40%, never above 50%) of what is
    free after a firm reserve for the host, and less when the machine is busy. On a cloud session's own
    machine: everything free but one core and the memory reserve."""
    env = os.environ if env is None else env
    share = 1.0 if s.cloud and not env.get("HBCAD_SHARE") else min(0.5, float(env.get("HBCAD_SHARE") or SHARE))
    ref_cores = s.host_cores or s.cores
    reserve_cores = int(env.get("HBCAD_RESERVE_CORES") or (1 if s.cloud else max(2, math.ceil(ref_cores * 0.25))))
    total_ram = s.host_ram_total or s.ram_total
    reserve_ram = int(float(env.get("HBCAD_RESERVE_RAM_GB") or 0) * GB) or max(4 * GB, int(total_ram * 0.15))
    outside = max(0.0, s.load)  # busy cores not ours (Linux side)
    if s.host_busy_pct is not None:
        outside = max(outside, s.host_busy_pct / 100.0 * ref_cores - running_threads)
    pool = s.cores - reserve_cores - outside                    # cores nobody else is using
    cap = int(env.get("HBCAD_MAX_THREADS") or 0)
    total = math.floor(share * pool)
    if cap:
        total = min(total, cap)
    if total < 1 and pool >= 1 and running_threads == 0:
        total = 1                                              # a small PC can still run one single-thread job
    total = max(0, total)
    free = max(0, total - running_threads)
    ram_avail = s.ram_avail if s.host_ram_free is None else min(s.ram_avail, s.host_ram_free)
    ram_pool = max(0, ram_avail + running_ram - reserve_ram)    # what is free, counting our own use as ours
    ram_free = max(0, int(share * ram_pool) - running_ram)
    return Budget(free, total, ram_free, reserve_cores, reserve_ram,
                  f"cores={s.cores} outside_busy={outside:.1f} share={share:.0%} {s.source}")


def admit(b: Budget, heavy: bool, ram_est: int, running_jobs: int, want_threads: int | None = None):
    """Return (threads, reason). threads is 0 when the job must wait."""
    if heavy and running_jobs:
        return 0, "heavy job waits until the other jobs finish"
    if ram_est > b.ram_free:
        return 0, f"needs {ram_est / GB:.1f} GB, only {b.ram_free / GB:.1f} GB within the share"
    if b.threads_free < 1:
        return 0, "no cores within the share (machine busy or other jobs running)"
    cap = want_threads or (b.threads_free if heavy else LIGHT_CAP)
    t = max(1, min(cap, b.threads_free))
    return t, f"{t} thread(s)"


if __name__ == "__main__":
    s = snapshot()
    print(json.dumps({"snapshot": asdict(s), "budget": asdict(compute(s))}, indent=1))
