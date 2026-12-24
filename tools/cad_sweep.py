#!/usr/bin/env python3
"""Sweep old CAD working files (run folders). Report first; deletes only with --apply.

Each child folder of a root is one run. Default roots: every <parts_home>/<job>/runs/ and the Fairsolid
runs folder (FAIRSOLID_RUNS / [paths] fairsolid_runs). --root adds others (for example an archived
Fairsolid checkout). The models folder, a folder that holds it, and anything git tracks are never
swept: finished STEP and drawings live there and are pruned only by tools/rev.py --prune.

A run is DELETED when one of these holds, and it is not protected:
- it carries an ABANDONED or REJECTED marker file (the user gave up on it, or it is a blob / nowhere near
  the part): goes at once;
- every STEP / F3D in it has a byte-identical copy in the models folder (published) and it is older than
  keep_published_days;
- otherwise (failed or unfinished) it is older than keep_days. Failed runs keep their files for a retry
  until then (the user's M1 a, 2026-12-09).
Age is the newest file in the run, not the folder date.

Protected (KEPT whatever its age): a KEEP marker; a link or junction (never followed); a run in a git
repo that is not git-ignored; the only copy of a 3D scan (CAD rule 19: never delete a scan; a scan copy counts as safe only when
a byte-identical file exists at its Fairsolid source path or in a scan_library folder); a passed Fairsolid
result (non-faceted primary) that is not in the models folder yet; a run whose state.json cannot be read.

    python tools/cad_sweep.py                          # report: every run, size, age, verdict, reason
    python tools/cad_sweep.py --root D:/old/runs       # add a root
    python tools/cad_sweep.py --apply                  # delete what the report lists, after a typed "yes"
    python tools/cad_sweep.py --mark ABANDONED <run> --why "gave up on the knuckle"

Knobs: [cleanup] keep_days, keep_published_days, scan_library (';'-separated) in local.toml, or
HBCAD_KEEP_DAYS, HBCAD_KEEP_PUBLISHED_DAYS, HBCAD_SCAN_LIBRARY; flags win.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
import rev  # noqa: E402

MARKERS = ("KEEP", "ABANDONED", "REJECTED")
MODEL_SUFFIXES = {".step", ".stp", ".f3d"}
GENERIC_SCAN_SUFFIXES = rev.SCAN_SUFFIXES
FAIRSOLID_SCAN_PREFIX = "00_scan"
DEFAULT_KEEP_DAYS = 90
DEFAULT_KEEP_PUBLISHED_DAYS = 14
DAY = 86400


@dataclass
class Config:
    keep_days: int = DEFAULT_KEEP_DAYS
    keep_published_days: int = DEFAULT_KEEP_PUBLISHED_DAYS
    scan_library: list = field(default_factory=list)
    models_dir: Path | None = None


@dataclass
class Verdict:
    path: Path
    delete: bool
    reason: str
    size: int = 0
    age_days: float = 0.0


def load_config(env=None, toml=None) -> Config:
    env = os.environ if env is None else env

    def knob(name, key, default):
        v = env.get(name) or paths._local(key, toml, section="cleanup")
        return v if v else default

    lib = knob("HBCAD_SCAN_LIBRARY", "scan_library", "")
    models = env.get("MODELS_DIR") or paths._local("models_dir", toml)
    return Config(
        keep_days=int(knob("HBCAD_KEEP_DAYS", "keep_days", DEFAULT_KEEP_DAYS)),
        keep_published_days=int(knob("HBCAD_KEEP_PUBLISHED_DAYS", "keep_published_days", DEFAULT_KEEP_PUBLISHED_DAYS)),
        scan_library=[Path(os.path.expanduser(p.strip())) for p in lib.split(";") if p.strip()],
        models_dir=Path(os.path.expanduser(models)) if models else None,
    )


def default_roots(env=None, toml=None) -> list[Path]:
    env = os.environ if env is None else env
    home = paths.parts_home(env, toml)
    roots = sorted(p for p in home.glob("*/runs") if p.is_dir()) if home.is_dir() else []
    fs = env.get("FAIRSOLID_RUNS") or paths._local("fairsolid_runs", toml)
    if fs and Path(os.path.expanduser(fs)).is_dir():
        roots.append(Path(os.path.expanduser(fs)))
    return roots


def is_link(p: Path) -> bool:
    if p.is_symlink():
        return True
    junction = getattr(os.path, "isjunction", None)
    return bool(junction and junction(p))


def git_ignored_untracked(p: Path) -> bool:
    """True only when git ignores the folder and tracks nothing in it (a runs/ folder in .gitignore)."""
    try:
        ignored = subprocess.run(["git", "-C", str(p.parent), "check-ignore", "-q", p.name], capture_output=True)
        tracked = subprocess.run(["git", "-C", str(p), "ls-files"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return False
    return ignored.returncode == 0 and tracked.returncode == 0 and not tracked.stdout.strip()


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class CopyFinder:
    """Finds byte-identical copies in a set of folders: size first (no read), hash only on a size match."""

    def __init__(self, folders, suffixes=None):
        self.by_size: dict[int, list[Path]] = {}
        for folder in folders:
            if not folder or not Path(folder).is_dir():
                continue
            for p in Path(folder).rglob("*"):
                if p.is_file() and not p.is_symlink() and (suffixes is None or p.suffix.lower() in suffixes):
                    self.by_size.setdefault(p.stat().st_size, []).append(p)
        self.hashes: dict[Path, str] = {}

    def _hash(self, p: Path) -> str:
        if p not in self.hashes:
            self.hashes[p] = sha256(p)
        return self.hashes[p]

    def has_copy(self, f: Path) -> bool:
        candidates = [c for c in self.by_size.get(f.stat().st_size, []) if c.resolve() != f.resolve()]
        if not candidates:
            return False
        h = self._hash(f)
        return any(self._hash(c) == h for c in candidates)


def same_file_at(f: Path, other: Path) -> bool:
    try:
        return other.is_file() and other.stat().st_size == f.stat().st_size and sha256(other) == sha256(f)
    except OSError:
        return False


def inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def check_root(root: Path, c: Config):
    if c.models_dir and (inside(root, c.models_dir) or inside(c.models_dir, root)):
        raise SystemExit(f"cad_sweep: {root} is or holds the models folder; finished models are pruned only by "
                         "tools/rev.py --prune")


def judge(run: Path, c: Config, models: CopyFinder, scans: CopyFinder) -> Verdict:
    if is_link(run):
        return Verdict(run, False, "link or junction: never followed")
    files = [p for p in run.rglob("*") if p.is_file() and not p.is_symlink()]
    size = sum(p.stat().st_size for p in files)
    newest = max((p.stat().st_mtime for p in files), default=run.stat().st_mtime)
    age = (time.time() - newest) / DAY
    v = lambda delete, why: Verdict(run, delete, why, size, age)  # noqa: E731
    if paths.in_git(run) and not git_ignored_untracked(run):
        return v(False, "inside a git repo and not git-ignored: tracked work is never swept")
    marks = {m for m in MARKERS if (run / m).is_file()}
    if "KEEP" in marks:
        return v(False, "marked KEEP")

    state = None
    if (run / "state.json").is_file():
        try:
            state = json.loads((run / "state.json").read_text(errors="replace"))
            if not isinstance(state, dict):
                raise ValueError("state.json is not an object")
        except (ValueError, OSError):
            return v(False, "state.json unreadable: kept to be safe")

    if state is not None:
        scan_files = [p for p in files if p.parent == run and p.name.startswith(FAIRSOLID_SCAN_PREFIX)]
    else:
        scan_files = [p for p in files if p.suffix.lower() in GENERIC_SCAN_SUFFIXES]
    source = Path(state["source"]) if state and isinstance(state.get("source"), str) else None
    for s in scan_files:
        if not ((source and source.is_absolute() and same_file_at(s, source)) or scans.has_copy(s)):
            return v(False, f"only copy of a 3D scan ({s.name}): move it to the scan library first")

    model_files = [p for p in files if p.suffix.lower() in MODEL_SUFFIXES]
    published = bool(model_files) and all(models.has_copy(p) for p in model_files)
    if state is not None and not published:
        primary = str(state.get("primary") or "")
        status = str((state.get("fit") or {}).get("status", "")).upper() if isinstance(state.get("fit"), dict) else ""
        if primary and "faceted" not in primary.lower() and status not in {"FAIL", "STOPPED"}:
            target = run / Path(primary.replace("\\", "/")).name
            if target.is_file() and not models.has_copy(target) and not marks:
                return v(False, f"passed result {target.name} not in the models folder: publish it or mark ABANDONED")

    for m in ("REJECTED", "ABANDONED"):
        if m in marks:
            return v(True, f"marked {m}")
    if published:
        if age >= c.keep_published_days:
            return v(True, f"published (models folder holds every STEP), untouched {age:.0f} days")
        return v(False, f"published, still recent ({age:.0f} < {c.keep_published_days} days)")
    if age >= c.keep_days:
        return v(True, f"failed or unfinished, untouched {age:.0f} days: retry window ({c.keep_days} days) over")
    return v(False, f"kept for retry ({age:.0f} < {c.keep_days} days)")


def survey(roots, c: Config) -> list[Verdict]:
    for r in roots:
        check_root(Path(r), c)
    models = CopyFinder([c.models_dir] if c.models_dir else [], MODEL_SUFFIXES)
    scans = CopyFinder(c.scan_library)
    out = []
    for r in roots:
        r = Path(r)
        if not r.is_dir():
            continue
        for run in sorted(r.iterdir()):
            if run.is_dir():
                try:
                    out.append(judge(run, c, models, scans))
                except OSError as e:
                    out.append(Verdict(run, False, f"could not read ({e.__class__.__name__}): kept to be safe"))
    return out


def mb(n: int) -> str:
    return f"{n / 1e6:,.1f} MB"


def report(verdicts) -> str:
    lines = []
    for v in sorted(verdicts, key=lambda v: (not v.delete, str(v.path))):
        lines.append(f"{'DELETE' if v.delete else 'keep  '}  {mb(v.size):>12}  {v.age_days:6.0f} d  {v.path}  ({v.reason})")
    gone = [v for v in verdicts if v.delete]
    lines.append(f"\n{len(gone)} of {len(verdicts)} runs would be deleted, {mb(sum(v.size for v in gone))} freed.")
    return "\n".join(lines)


def _force_writable(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def delete(verdicts, roots, log: Path):
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        for v in verdicts:
            if not v.delete or is_link(v.path) or not any(v.path.parent.resolve() == Path(r).resolve() for r in roots):
                continue
            shutil.rmtree(v.path, onerror=_force_writable)
            f.write(json.dumps({"deleted": _dt.datetime.now().isoformat(timespec="seconds"), "path": str(v.path),
                                "bytes": v.size, "reason": v.reason}) + "\n")


def mark(run: Path, marker: str, why: str):
    if marker not in MARKERS:
        raise SystemExit(f"cad_sweep: marker must be one of {', '.join(MARKERS)}")
    if not run.is_dir() or is_link(run):
        raise SystemExit(f"cad_sweep: {run} is not a run folder")
    (run / marker).write_text(f"{_dt.date.today().isoformat()} {why}\n".strip() + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", action="append", type=Path, default=[], help="extra folder whose children are runs")
    ap.add_argument("--only", action="store_true", help="sweep only the --root folders, not the default roots")
    ap.add_argument("--models-dir", type=Path)
    ap.add_argument("--keep-days", type=int)
    ap.add_argument("--keep-published-days", type=int)
    ap.add_argument("--scan-library", action="append", type=Path, default=[])
    ap.add_argument("--apply", action="store_true", help="delete the runs the report marks DELETE")
    ap.add_argument("--yes", action="store_true", help="with --apply: skip the typed confirmation")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--log", type=Path, help="deletion log (default <parts_home>/cleanup-log.jsonl)")
    ap.add_argument("--mark", metavar="MARKER", help="write KEEP, ABANDONED or REJECTED into RUN")
    ap.add_argument("run", nargs="?", type=Path)
    ap.add_argument("--why", default="")
    a = ap.parse_args(argv)

    if a.mark:
        if not a.run:
            raise SystemExit("cad_sweep: --mark needs a run folder")
        mark(a.run, a.mark, a.why)
        print(f"{a.mark} -> {a.run}")
        return 0

    c = load_config()
    if a.models_dir:
        c.models_dir = a.models_dir
    if a.keep_days is not None:
        c.keep_days = a.keep_days
    if a.keep_published_days is not None:
        c.keep_published_days = a.keep_published_days
    c.scan_library += a.scan_library
    roots = list(a.root) if a.only else default_roots() + list(a.root)
    verdicts = survey(roots, c)
    if a.json:
        print(json.dumps([{"path": str(v.path), "delete": v.delete, "reason": v.reason, "bytes": v.size,
                           "age_days": round(v.age_days, 1)} for v in verdicts], indent=1))
    else:
        print(report(verdicts))
    if not a.apply or not any(v.delete for v in verdicts):
        return 0
    if not a.yes and input("Type yes to delete the runs marked DELETE: ").strip().lower() != "yes":
        print("Nothing deleted.")
        return 0
    delete(verdicts, roots, a.log or paths.parts_home() / "cleanup-log.jsonl")
    print("Deleted. Log:", a.log or paths.parts_home() / "cleanup-log.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
