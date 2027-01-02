"""Owner notes (README.md) for every folder the handbuilt-cad layout uses. Strictly add-only: a note is written only when missing, never overwritten.

    .venv/bin/python tools/folder_notes.py [--parts-home DIR] [--models DIR | --no-models] [--quiet] [--dry-run | --check]

--check writes nothing: it lists every layout folder with neither README.md nor AGENTS.md and exits 1 if any.
run() writes a note for every folder --check looks at, so a run followed by --check always passes. With no models folder
(--no-models, MODELS_DIR unset, or the folder missing) only the parts home is written and checked.
Parts-home folders whose names lack the <name>_<MMDD> suffix, and models folders that are none of that, <subject>-rev<current>, or a folder holding rev* version folders, are not treated as jobs; they are reported as warnings, never silently skipped.

Writes (this is the only writer of these notes):
  <parts_home>/AGENTS.md                     owner note (templates/parts-home/AGENTS.md)
  <models>/AGENTS.md, <models>/README.md     owner notes (templates/models-folder/)
and, from templates/notes/*.md:
  <parts_home>/<job>/README.md               the job: src/, runs/, paired models folder
  <parts_home>/<job>/src/README.md           the build scripts, how to run, paired models folder
  <parts_home>/<job>/runs/README.md          working outputs only, cleanup rule
  <models>/<Claude project>/README.md        what a project folder is, when it holds jobs
  <models>/<Claude project>/<job>/README.md  the job, its version folders (one line each from SUMMARY.md), paired parts-home folder
setup.sh runs it; publish-to-models runs it after filing a new job.
"""
import argparse, os, re, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths
import rev

ROOT = Path(__file__).resolve().parents[1]
TPL = ROOT / "templates" / "notes"
LEGACY_JOB_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*_\d{4,6}$")
MODELS_JOB_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*-rev(?:[A-HJ-NP-Z]+(?:\.[0-9]{2})?|[0-9]+[A-Za-z]*)$")


def tpl(name, **kw):
    s = (TPL / name).read_text()
    for k, v in kw.items():
        s = s.replace("@" + k.upper() + "@", v)
    return s


def write_new(p: Path, text, dry, log):
    """Write p only if nothing is there (file, folder or link). Never overwrites, even if p appears meanwhile."""
    if p.exists() or p.is_symlink():
        log.append(f"kept   {p}"); return False
    if not dry:
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(p, "x") as fh:  # exclusive create: fails instead of overwriting
                fh.write(text)
        except FileExistsError:
            log.append(f"kept   {p}"); return False
    log.append(f"added  {p}"); return True


def show(p) -> str:
    """Display a path without the user's home or Windows profile (no personal paths in notes)."""
    s = str(p)
    h = os.path.expanduser("~")
    if s.startswith(h):
        return "~" + s[len(h):]
    return re.sub(r"^(/mnt/[a-z]|[A-Za-z]:)[\\/]Users[\\/][^\\/]+[\\/](.*?)([\\/]Desktop[\\/])", r"<Desktop>/", s).replace("\\", "/")


def part_name(job):
    m = re.match(r"^(?P<s>.+)-rev(?:[A-Z]+(?:\.\d{2})?|\d+[A-Za-z]*)$", job)
    if m:
        return m.group("s")
    return re.sub(r"_\d{4,6}$", "", job)


def paired_parts(parts_home: Path, job_name: str):
    """Parts-home folder for a models job: the same name, or `<subject>` / `<subject>_<MMDD>`."""
    exact = parts_home / job_name
    if exact.is_dir():
        return exact
    stem = part_name(job_name)
    if not parts_home.is_dir():
        return None
    hits = [p for p in parts_home.iterdir() if p.is_dir() and (p.name == stem or re.fullmatch(re.escape(stem) + r"_\d{4,6}", p.name))]
    if not hits:
        return None
    return sorted(hits, key=lambda p: p.name)[-1]


def paired_models(models: Path | None, job_name: str):
    """The models job of a parts-home job, in whatever project folder it is. None: not filed yet, or not clear which."""
    try:
        return rev.find_existing(models, job_name) if models else None
    except rev.RevError:
        return None


def rev_line(rev: Path):
    """One line for a rev folder, from its SUMMARY.md: the heading after 'revX:', else a 'What changed' / 'Was' line, else the model files."""
    s = rev / "SUMMARY.md"
    steps = sorted(p.name for p in rev.glob("*.st*p"))
    if s.exists():
        lines = s.read_text(errors="replace").splitlines()
        h = next((l for l in lines if l.startswith("# ")), "")
        m = re.search(r"rev[\w.-]*(?::|\s+[-\u2013])\s*(.+)$", h)
        if m and m.group(1).strip():
            return m.group(1).strip()
        for l in lines:
            l2 = l.strip("- ").strip()
            if re.match(r"(What changed|Was |Status|Superseded)", l2, re.I):
                return l2[:160]
        txt = "\n".join(lines)
        bits = []
        if re.search(r"Shared / pre-version files", txt): bits.append("shared / pre-version files")
        m = re.search(r"Files \((\d+)\)", txt)
        if m: bits.append(m.group(1) + " files")
        if steps: bits.append("models: " + ", ".join(steps[:3]) + (" ..." if len(steps) > 3 else ""))
        m = re.search(r"Moved here (\d{4}-\d\d-\d\d)", txt)
        if m: bits.append("filed " + m.group(1))
        if bits: return "; ".join(bits)
    return ("model files: " + ", ".join(steps[:4]) + (" ..." if len(steps) > 4 else "")) if steps else "no SUMMARY.md / model file at top level"


def jobs(base: Path, warn=None, models=False, depth=rev.GROUP_DEPTH):
    """Job folders under base. Parts home: `<name>_<MMDD>`. Models: that, `<subject>-rev<current>`, or any
    folder that holds `rev*` version folders (existing names are kept). Other visible folders go to warn().
    In the models folder a job may sit in its Claude project's folder (or a group folder inside that)."""
    out = []
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        if LEGACY_JOB_RE.match(d.name) or (models and (MODELS_JOB_RE.match(d.name) or revs(d))):
            out.append(d)
        elif models and depth and (inside := jobs(d, None, True, depth - 1)):
            out += inside
        elif warn and not d.name.startswith(("_", ".")):
            need = "rev* version folders, a _MMDD suffix or <subject>-rev<current>" if models else "a _MMDD suffix, e.g. part_1021"
            warn(f"warning: {d} is not a job folder (name needs {need}); no note written or checked")
    return out


def projects(models: Path):
    """Folders directly in the models folder that hold jobs: one per Claude project."""
    return sorted({models / j.relative_to(models).parts[0] for j in jobs(models, models=True) if j.parent != models})


def _stderr(msg):
    print(msg, file=sys.stderr)


def revs(job_dir: Path):
    rs = [d for d in job_dir.iterdir() if d.is_dir() and d.name.startswith("rev")]
    return sorted(rs, key=lambda d: d.name)


def run(parts_home: Path, models: Path | None, dry=False, warn=_stderr):
    log = []
    if parts_home.is_dir():
        write_new(parts_home / "AGENTS.md", (ROOT / "templates" / "parts-home" / "AGENTS.md").read_text(), dry, log)
        for job in jobs(parts_home, warn):
            mjob = paired_models(models, job.name)
            mpath = f"{show(mjob)} ($MODELS_DIR/{mjob.relative_to(models).as_posix()})" if mjob else "$MODELS_DIR/<Claude project>/" + job.name
            write_new(job / "README.md", tpl("job.md", job=job.name, models=mpath), dry, log)
            write_new(job / "src" / "README.md", tpl("src.md", job=job.name, models=mpath), dry, log)
            write_new(job / "runs" / "README.md", tpl("runs.md", job=job.name), dry, log)
    if models and models.is_dir():
        for n in ("AGENTS.md", "README.md"):
            text = (ROOT / "templates" / "models-folder" / n).read_text()
            write_new(models / n, text, dry, log)
        for p in projects(models):
            write_new(p / "README.md", tpl("models-project.md", project=p.name), dry, log)
        for job in jobs(models, warn, models=True):
            rl = "\n".join(f"- `{r.name}`: {rev_line(r)}" for r in revs(job)) or "- (no rev folders yet)"
            ph = paired_parts(parts_home, job.name)
            pair = f"`{show(ph)}`" if ph is not None else f"none: this job has no parts-home folder (no build scripts were kept in `{show(parts_home)}`); scripts are never kept in the models folder"
            write_new(job / "README.md", tpl("models-job.md", job=job.name, part=part_name(job.name), revs=rl, pair=pair), dry, log)
    return log


def has_note(d: Path):
    return (d / "README.md").exists() or (d / "AGENTS.md").exists()


def layout_dirs(parts_home: Path, models: Path | None, warn=None):
    out = []
    if parts_home.is_dir():
        out += [parts_home]
        for job in jobs(parts_home, warn):
            out += [job, job / "src", job / "runs"]
    if models and models.is_dir():
        out.append(models)
        out += projects(models)
        out += jobs(models, warn, models=True)
    return [d for d in out if d.is_dir()]


def missing(parts_home: Path, models: Path | None, warn=None):
    return [d for d in layout_dirs(parts_home, models, warn) if not has_note(d)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--parts-home"); ap.add_argument("--models"); ap.add_argument("--no-models", action="store_true", help="parts home only")
    ap.add_argument("--quiet", action="store_true", help="print only the summary line and warnings")
    ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    ph = Path(a.parts_home).expanduser() if a.parts_home else paths.parts_home()
    md = None
    if a.models:
        md = Path(a.models).expanduser()
    elif not a.no_models:
        try:
            md = paths.models_dir()
        except SystemExit:
            md = None
    if a.check:
        miss = missing(ph, md, _stderr)
        print("\n".join(f"missing note: {d}" for d in miss) or "every layout folder has a README.md or AGENTS.md")
        sys.exit(1 if miss else 0)
    log = run(ph, md, a.dry_run)
    if not a.quiet:
        print("\n".join(log))
    print("folder notes: " + f"{sum(l.startswith('added') for l in log)} added, {sum(l.startswith('kept') for l in log)} kept")


if __name__ == "__main__":
    main()