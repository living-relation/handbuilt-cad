"""Build a job pack: one zip that holds everything needed to share a part or design.

A job pack is for anyone: a teammate, a machine shop, a reviewer or another AI assistant. It holds the
model (STEP), the drawings, the test and check results, and the scripts that rebuild the model, with a
README that says how to open, rebuild and check it, and a MANIFEST that lists every file with its hash.

  python tools/job_pack.py --job <job> --out <folder> [--project <cad/<job> folder in the project repo>]
  python tools/job_pack.py --name <name> --add <folder> [--add <folder> ...] --out <folder>

--job looks in the standard places (each one is optional, but at least one must exist):
  * --project            the job's folder in the project repo: build scripts, specs, notes
  * <parts home>/<job>/src            older build scripts
  * <parts home>/<job>/runs/<newest>  working outputs: meshes, solver files, check reports
  * <models folder>/<Claude project>/<job>/<newest version>   the released STEP and drawing
--add puts any other folder or file in the pack (repeat it). "--add PATH=label" picks its folder name.
--models-project names the Claude project when two projects have a part of the same name.

Where a folder holds version folders (revA, revB, rev7 ...) only the newest goes in; --all-versions takes all.
--with-fairsolid adds the Fairsolid scan pipeline source, for scan-based jobs someone must re-run.

The pack is refused when it holds no STEP file (--allow-no-model to override), when it is over --max-mb,
or when a text file holds something that looks like a secret or a path into a user profile.
The zip is never written inside a git repo. Standard library only.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
import rev  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PACK_FILES = Path(__file__).resolve().parent / "job_pack_files"
FAIRSOLID = ROOT / "pipelines" / "fairsolid"
DEFAULT_MAX_MB = 200
SKIP_PARTS = {"__pycache__", ".venv", ".venv-cad", ".pytest_cache", ".git", ".tools", "node_modules"}
SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY|(api[_-]?key|secret|passwd|password|bearer)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,})",
    re.I)
PROFILE_RE = re.compile(r"C:[\\/]+Users[\\/]|/Users/[A-Za-z]|/home/[a-z]+/\.", re.I)
TEXT_EXT = {".md", ".txt", ".py", ".json", ".csv", ".toml", ".sh", ".ps1", ".html", ".cfg", ".log", ".yml", ".yaml"}
MAX_TEXT_SCAN = 5_000_000

KINDS = (
    ("model", {".step", ".stp"}, "Exact solid model. Open it in any CAD program."),
    ("native CAD", {".f3d", ".f3z", ".fcstd", ".sldprt", ".sldasm"}, "Native CAD file."),
    ("mesh", {".stl", ".3mf", ".obj", ".ply"}, "Mesh: a scan, a print file or a display copy. Not the model of record."),
    ("drawing", {".pdf", ".dxf", ".svg"}, "Drawing."),
    ("picture", {".png", ".jpg", ".jpeg"}, "Picture: a render, a check view or a photo."),
    ("script", {".py", ".sh", ".ps1"}, "Script: rebuilds or checks the model."),
    ("data", {".json", ".csv", ".txt", ".log", ".toml", ".yaml", ".yml", ".inp", ".frd", ".dat", ".msh", ".vtu"},
     "Test, check or input data."),
    ("notes", {".md"}, "Notes."),
)
FIXED_WHY = {
    "README.md": "Start here: what is in the pack and how to open, rebuild and check it.",
    "MANIFEST.md": "This file: every file in the pack, its size, hash and purpose.",
    "CAD-RULES.md": "The CAD rules this job was built under.",
    "tools/check_step.py": "Checks a STEP file: one valid solid, volume, bounding box.",
    "tools/render_views.py": "Renders a bottom view and a trimetric view from STEP or STL files.",
    "env/pyproject.toml": "The Python packages the build scripts need, with versions.",
    "env/uv.lock": "Exact locked versions of every package (for uv).",
}


def kind_of(arc: str):
    if arc in FIXED_WHY:
        return "pack", FIXED_WHY[arc]
    if arc.startswith("fairsolid/"):
        return "pipeline", "Fairsolid scan pipeline source."
    ext = Path(arc).suffix.lower()
    for kind, exts, why in KINDS:
        if ext in exts:
            return kind, why
    return "other", "Supporting file."


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def newest_version(folder: Path):
    """The newest version folder inside `folder` (revB over revA, rev7 over rev6), or None when it holds none."""
    model, _clerical = rev.versions(folder)
    return model[-1] if model else None


def newest_run(runs: Path):
    stamps = sorted(p for p in runs.iterdir() if p.is_dir()) if runs.is_dir() else []
    return stamps[-1] if stamps else None


def walk(src: Path, label: str, all_versions: bool, skip):
    """Yield (arcname, path) for a source file or folder. Version folders: newest only unless all_versions."""
    if src.is_file():
        yield f"{label}/{src.name}", src
        return
    newest = None if all_versions else newest_version(src)
    version_names = {p.name for p in rev.versions(src)[0]} if newest else set()
    for f in sorted(src.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(src)
        if SKIP_PARTS & set(rel.parts):
            continue
        if newest and rel.parts[0] in version_names and rel.parts[0] != newest.name:
            continue
        arc = f"{label}/{rel.as_posix()}"
        if any(fnmatch.fnmatch(arc, pat) or fnmatch.fnmatch(f.name, pat) for pat in skip):
            continue
        yield arc, f


def job_sources(job: str, project, models_project=None):
    """The standard places a job's files live. Only the ones that exist are returned."""
    found = []
    if project:
        found.append((Path(project), "project"))
    src = paths.job_src(job)
    if src.is_dir():
        found.append((src, "scripts"))
    run = newest_run(paths.parts_home() / job / "runs")
    if run:
        found.append((run, f"run/{run.name}"))
    try:
        models_home = paths.models_dir()
    except SystemExit:
        models_home = None
    try:
        models = rev.find_existing(models_home, job, models_project) if models_home else None
    except rev.RevError as e:
        raise SystemExit(f"job_pack.py: {str(e).replace('--project', '--models-project')}")
    if models:
        found.append((models, "model"))
    return found


def fairsolid_items():
    tracked = subprocess.run(["git", "ls-files"], cwd=FAIRSOLID, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout
    for rel in tracked.splitlines():
        parts = Path(rel).parts
        if SKIP_PARTS & set(parts) or parts[0] in {"scripts", ".cursor", "mcp"}:
            continue
        if parts[0] == "docs" and Path(rel).suffix.lower() != ".md":
            continue
        if parts[0] == "tests" and (len(parts) != 2 or not rel.endswith(".py")):
            continue
        yield f"fairsolid/{rel}", FAIRSOLID / rel


def build123d_version():
    m = re.search(r'"build123d==([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def check_clean(items):
    problems = []
    for arc, p in items.items():
        if arc.startswith(("tools/", "env/", "fairsolid/")) or arc in FIXED_WHY:
            continue
        if p.suffix.lower() in TEXT_EXT and p.stat().st_size < MAX_TEXT_SCAN:
            txt = p.read_text(encoding="utf-8", errors="replace")
            for rx, what in ((SECRET_RE, "looks like a secret"), (PROFILE_RE, "path into a user profile")):
                m = rx.search(txt)
                if m:
                    problems.append(f"{arc}: {what}: {m.group(0)[:60]!r}")
    return problems


def readme(name, day, items, note):
    by_kind = {}
    for arc in sorted(items):
        by_kind.setdefault(kind_of(arc)[0], []).append(arc)

    def listing(kind, limit=40):
        rows = by_kind.get(kind, [])
        out = [f"- `{a}`" for a in rows[:limit]]
        if len(rows) > limit:
            out.append(f"- and {len(rows) - limit} more (see `MANIFEST.md`)")
        return out or ["- none in this pack"]

    b123 = build123d_version()
    lines = [
        f"# Job pack: {name}",
        "",
        f"Made {day}. This zip holds one part or design, complete: the model, the drawings, the test and check "
        "results, and the scripts that rebuild it. It is for anyone who needs the whole job: a teammate, a shop, "
        "a reviewer or an AI assistant. `MANIFEST.md` lists every file with its size and hash.",
        "",
    ]
    if note:
        lines += [note, ""]
    lines += [
        "## 1. Open the model",
        "",
        "The STEP files are the model of record: exact solid bodies, in millimetres. Open them in any CAD program.",
        "",
        *listing("model"),
        "",
        "Drawings:",
        "",
        *listing("drawing"),
        "",
        "## 2. Rebuild it",
        "",
        "The model is made by the scripts below. Each one writes its own STEP when run.",
        "",
        *listing("script"),
        "",
        "Set up Python once (3.13). `env/pyproject.toml` lists the packages and `env/uv.lock` pins every version:",
        "",
        "```",
        "python -m venv .venv",
        f".venv/bin/python -m pip install build123d=={b123}" if b123 else ".venv/bin/python -m pip install build123d",
        "```",
        "",
        "On Windows the Python is `.venv\\Scripts\\python.exe`, and a short unzip folder (such as `C:\\work`) avoids "
        "long-path errors. Then run a build script with that Python. A rebuilt STEP must pass the check in section 3.",
        "",
        "## 3. Check it",
        "",
        "```",
        ".venv/bin/python tools/check_step.py <file.step> [more.step ...]",
        "```",
        "",
        "`OK` means one valid solid. `BAD` means more than one solid or an invalid one. A part is always one solid; "
        "an assembly is checked part by part. `tools/render_views.py` draws a bottom and a trimetric picture "
        "(it also needs `trimesh`, `numpy` and `matplotlib`).",
        "",
        "Test and check results that came with the job:",
        "",
        *listing("data"),
        "",
        "## 4. Rules",
        "",
        "`CAD-RULES.md` is the rule set the job was built under. A change to the part is a new version, never an "
        "overwrite. Never scale a scan to fit.",
        "",
        "## 5. What is in each folder",
        "",
        "| Folder | Holds |",
        "|---|---|",
        "| `project/` | The job's folder from the project repo: build scripts, specs, notes. |",
        "| `scripts/` | Older build scripts kept outside the project repo. |",
        "| `run/` | The newest working run: meshes, solver files, check reports. |",
        "| `model/` | The released version: STEP files and drawings. |",
        "| `tools/`, `env/` | The checker, the renderer and the package versions. |",
        "| `fairsolid/` | The scan pipeline source (only in packs for scan-based jobs). |",
        "",
        "Folders that this job does not have are left out. Older versions, caches and virtual environments are "
        "never included.",
        "",
    ]
    return "\n".join(lines)


def manifest(name, day, items):
    rows = []
    for arc in sorted(items):
        kind, why = kind_of(arc)
        if arc == "MANIFEST.md":
            rows.append((arc, "(this file)", "", kind, why))
        else:
            rows.append((arc, f"{items[arc].stat().st_size:,}", sha256(items[arc])[:16], kind, why))
    lines = [f"# MANIFEST: {name}", "", f"Made {day}. {len(rows)} files. Hash = first 16 characters of SHA-256.", "",
             "| File | Bytes | Hash | Kind | Why it is here |", "|---|---:|---|---|---|"]
    lines += [f"| `{a}` | {s} | {h} | {k} | {w} |" for a, s, h, k, w in rows]
    return "\n".join(lines) + "\n"


def collect(sources, all_versions, skip, with_fairsolid):
    items = {}
    for src, label in sources:
        if not src.exists():
            raise SystemExit(f"job_pack: not found: {src}")
        for arc, f in walk(src, label, all_versions, skip):
            items[arc] = f
    items["tools/check_step.py"] = PACK_FILES / "check_step.py"
    items["tools/render_views.py"] = PACK_FILES / "render_views.py"
    items["env/pyproject.toml"] = ROOT / "pyproject.toml"
    items["env/uv.lock"] = ROOT / "uv.lock"
    items["CAD-RULES.md"] = ROOT / "CAD-RULES.md"
    if with_fairsolid:
        items.update(fairsolid_items())
    return items


def parse_add(text):
    path, _, label = text.partition("=")
    p = Path(os.path.expanduser(path))
    return p, (label or f"extra/{p.stem if p.is_file() else p.name}").strip("/")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--job", help="job name: looks in the parts home and the models folder")
    ap.add_argument("--project", type=Path, help="the job's folder in the project repo (build scripts, specs, notes)")
    ap.add_argument("--models-project", help="the Claude project whose folder in the models folder holds this job")
    ap.add_argument("--add", action="append", default=[], metavar="PATH[=label]", help="another folder or file to include")
    ap.add_argument("--name", help="pack name (default: the job name)")
    ap.add_argument("--out", type=Path, default=os.environ.get("CAD_STAGING") or None,
                    help="folder the zip is written to, outside every git repo (default: CAD_STAGING)")
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--all-versions", action="store_true", help="include every version folder, not only the newest")
    ap.add_argument("--skip", action="append", default=[], metavar="GLOB", help="leave out files matching this pattern")
    ap.add_argument("--with-fairsolid", action="store_true", help="add the Fairsolid scan pipeline source")
    ap.add_argument("--note", default="", help="one paragraph put at the top of the README")
    ap.add_argument("--max-mb", type=float, default=DEFAULT_MAX_MB)
    ap.add_argument("--allow-no-model", action="store_true", help="build even when the pack holds no STEP file")
    a = ap.parse_args(argv)

    name = a.name or a.job
    if not name:
        raise SystemExit("job_pack: give --job or --name")
    if a.out is None:
        raise SystemExit("job_pack: give --out (or set CAD_STAGING): the folder the zip goes in")
    out = Path(os.path.expanduser(str(a.out))).resolve()
    if paths.in_git(out):
        raise SystemExit(f"job_pack: {out} is inside a git repo; a pack is never written into a repo")
    sources = (job_sources(a.job, a.project, a.models_project) if a.job else ([(a.project, "project")] if a.project else []))
    sources += [parse_add(t) for t in a.add]
    if not sources:
        raise SystemExit(f"job_pack: nothing found for {name}. Give --project or --add, or check the job name.")

    items = collect(sources, a.all_versions, a.skip, a.with_fairsolid)
    if not a.allow_no_model and not any(kind_of(arc)[0] == "model" for arc in items):
        raise SystemExit("job_pack: no STEP file found. A pack carries a solid model; "
                         "add its folder with --add, or pass --allow-no-model.")
    problems = check_clean(items)
    if problems:
        raise SystemExit("job_pack: refusing to build, found:\n  " + "\n  ".join(problems))

    pack = f"{name}-job-pack-{a.date}"
    out.mkdir(parents=True, exist_ok=True)
    work = out / f"_{pack}.work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir()
    zip_path = out / f"{pack}.zip"
    try:
        (work / "README.md").write_text(readme(name, a.date, items, a.note), encoding="utf-8")
        items["README.md"] = work / "README.md"
        items["MANIFEST.md"] = work / "MANIFEST.md"
        (work / "MANIFEST.md").write_text("", encoding="utf-8")
        (work / "MANIFEST.md").write_text(manifest(name, a.date, items), encoding="utf-8")
        tmp = out / f"{pack}.zip.tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for arc in sorted(items):
                z.write(items[arc], f"{pack}/{arc}")
        size = tmp.stat().st_size
        if size > a.max_mb * 1024 * 1024:
            tmp.unlink()
            big = sorted(items, key=lambda k: items[k].stat().st_size, reverse=True)[:8]
            raise SystemExit(f"job_pack: zip is {size / 1e6:.1f} MB, over the {a.max_mb:g} MB limit. Biggest files:\n  "
                             + "\n  ".join(f"{items[k].stat().st_size / 1e6:.1f} MB  {k}" for k in big)
                             + "\nLeave some out with --skip GLOB, or raise --max-mb.")
        tmp.replace(zip_path)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"zip:   {zip_path}")
    print(f"size:  {zip_path.stat().st_size / 1e6:.1f} MB")
    print(f"files: {len(items)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
