#!/usr/bin/env python3
"""Check models job folders (the user, 2026-11-20).

    .venv/bin/python tools/checks/release_structure.py <job-or-rev-folder> [...]

A job folder holds version folders `rev<LETTER>/` (clerical `rev<LETTER>.<NN>/`, old numeric
`rev<N>/`). Each version folder is checked; a folder with no version folders is checked as one.
A version holds its assembly AP242 STEP at the root, `Parts/` beside it (made parts, subassemblies
and bought maker STEPs), `drawings/`, `SUMMARY.md` and `REVLOG.md`. Scripts, runs, scans and working
notes stay in the parts home (`tools/paths.py`). Exit 1 on any failure; warnings alone exit 0.

Automated:
- Two or three model versions in a job is a warning: the newest was just filed and the prune is still to come
  (the owner, 2026-12-21, B1 b; three because jobs filed before 2027-01-02 kept two). More than three fails (keep the newest; `tools/rev.py <job> --prune`).
- Model files are AP242 STEP only. Any other model format, a STEP header that is not AP242, or two
  STEP files with the same name in one version fails.
- A made part STEP holds valid solids. More than one solid is a warning, not a failure (the user,
  2026-12-02): the design rule is still one part, one solid, but third-party or reference parts may
  stay multi-body. Bought parts listed under "## Bought parts" in SUMMARY.md
  (`- name: Parts/<file>.stp`) must exist, are exempt from the solid-count warning.
- An assembly STEP (one with external references) must reference parts that exist. Embedded bodies other
  than fasteners (an SR Fasteners part number, or a fastener word in the name) fail. A STEP without external references is a made part: more than one
  solid besides named fastener bodies is a warning. A part in
  `Parts/` that no assembly references fails.
- A script, source file, run, scan, or working note fails.
- Drawings (DRAWING-RULES 111): each PDF the drawing engine made has its `.checks.json` beside it, is the file the engine
  wrote, has no open item left (approval and logo included), and was drawn from the STEP that is filed. An assembly with a
  3D-printed part has its printed parts list (DRAWING-RULES 41). A design that goes into a PDM system has a drawing for every
  made part (DRAWING-RULES 40): a missing one fails. A personal project needs none, so nothing is said there. With no drawing
  filed and no personal mark nothing says whose design it is: a warning. In a job folder the newest version fails; an older one, and
  a PDF from before the gate, is a warning.
- SUMMARY.md with its "Made with" line still blank (CAD-RULES 12) fails the newest version.

Not automated (checklist in skills/publish-to-models): the live Fusion browser, linked-component
opens, and that the one assembly is built from the newest parts.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "drawing"))
import fasteners  # noqa: E402
import gate  # noqa: E402
import settings  # noqa: E402
import rev  # noqa: E402

PRODUCT_RE = re.compile(r"PRODUCT\s*\(\s*'([^']*)'", re.I)
PATH_RE = re.compile(r"'([^']+\.(?:step|stp))'", re.I)
# the STEP entities that lead from a solid to the product (part) it belongs to
BODY_RE = re.compile(
    r"#(\d+)\s*=\s*(MANIFOLD_SOLID_BREP|BREP_WITH_VOIDS|SHAPE_DEFINITION_REPRESENTATION|\w*SHAPE_REPRESENTATION|SHAPE_REPRESENTATION_RELATIONSHIP|"
    r"PRODUCT|PRODUCT_DEFINITION\w*)\s*\(((?:'[^']*'|[^;'])*);", re.I)
STRING_RE = re.compile(r"'([^']*)'")
FASTENER_RE = re.compile(
    r"(?:^|[^A-Za-z0-9])(?:shcs|bhcs|fhcs|screws?|nuts?|washers?|rivets?|helicoil|sr[\s_-]*fastener)(?:[^A-Za-z0-9]|$)",
    re.I)
STEP_SUFFIXES = {".step", ".stp"}
NON_STEP_MODELS = {".fcstd", ".stl", ".iges", ".igs", ".3mf", ".brep", ".sat",
                   ".obj", ".glb", ".jt", ".sldprt", ".sldasm", ".x_t", ".x_b"}
SCRIPT_SUFFIXES = {".py", ".pyw", ".sh", ".ps1", ".bat", ".cmd", ".js", ".ts", ".ipynb"}
SCAN_SUFFIXES = rev.SCAN_SUFFIXES
BLOCK_DIRS = {"src", "runs", "scripts", "script", "scan", "scans"}
ALLOWED_MD = {"readme.md", "agents.md", "summary.md", "revlog.md"}


def is_fastener(name: str) -> bool:
    """A fastener by its words, or by its SR Fasteners part number (drawing/fasteners.py knows the shapes)."""
    return bool(FASTENER_RE.search(name or "")) or fasteners.sr_body_name(name)


def blocked_reason(rel: Path) -> str | None:
    """Why this path must not be in the models folder. None means it may stay."""
    for seg in rel.parts[:-1]:
        if seg.lower() in BLOCK_DIRS:
            return f"{rel.as_posix()}: {seg}/ is agent working files; keep it in the parts home (~/cad-parts)"
    name, suf = rel.name, rel.suffix.lower()
    if suf in SCRIPT_SUFFIXES:
        return f"{rel.as_posix()}: source file; keep it in the parts home (~/cad-parts)"
    if suf in SCAN_SUFFIXES:
        return f"{rel.as_posix()}: scan; keep it in the parts home (~/cad-parts), not the models folder"
    if suf in NON_STEP_MODELS:
        return f"{rel.as_posix()}: models folder is AP242 STEP only (plus a Fusion .f3d when needed); export to STEP"
    if suf == ".md" and name.lower() not in ALLOWED_MD and not name.lower().endswith(".revlog.md"):
        return f"{rel.as_posix()}: working note; a version keeps only SUMMARY.md, REVLOG.md and README"
    return None


def data_text(text: str) -> str:
    """The DATA section (the HEADER names the file itself)."""
    return text.split("DATA;", 1)[-1]


def body_products(data: str) -> list[str]:
    """The product (part) name of every solid held in a STEP's DATA section; "" when the solid belongs to none."""
    ents = {}
    for num, kind, args in BODY_RE.findall(data):
        ents[int(num)] = (kind.upper(), [re.sub(r"[\r\n]", "", s) for s in STRING_RE.findall(args)],
                          [int(n) for n in re.findall(r"#(\d+)", STRING_RE.sub("", args))])
    holds = {}   # representation -> the representations that stand for the same part
    owner = {}   # representation -> product definition shape
    for kind, _, refs in ents.values():
        if kind == "SHAPE_DEFINITION_REPRESENTATION" and len(refs) == 2:
            owner[refs[1]] = refs[0]
        elif kind == "SHAPE_REPRESENTATION_RELATIONSHIP" and len(refs) == 2:
            holds.setdefault(refs[0], set()).add(refs[1])
            holds.setdefault(refs[1], set()).add(refs[0])

    def product(rep: int) -> str:
        seen, todo = set(), [rep]
        while todo:
            at = todo.pop()
            seen.add(at)
            if at in owner:
                step = owner[at]   # shape -> definition -> formation -> product
                while step in ents and ents[step][0] != "PRODUCT" and ents[step][2]:
                    step = ents[step][2][0]
                names = ents[step][1] if step in ents and ents[step][0] == "PRODUCT" else []
                return next((n for n in names[:2] if is_fastener(n)), next((n for n in names[:2] if n), ""))
            todo += holds.get(at, set()) - seen
        return ""

    solids = {n for n, (kind, _, _) in ents.items() if kind in ("MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS")}
    found = {}
    for num, (kind, _, refs) in ents.items():
        if kind.endswith("SHAPE_REPRESENTATION"):
            for n in solids.intersection(refs):
                found[n] = found.get(n) or product(num)
    return [found.get(n, "") for n in sorted(solids)]


def solid_info(path: Path):
    """(solid count, all valid, error). error is set when the file is not a readable STEP."""
    try:
        from build123d import import_step
        solids = list(import_step(str(path)).solids())
    except Exception as e:
        return 0, False, f"not a readable STEP ({e.__class__.__name__})"
    ok = True
    for s in solids:
        v = s.is_valid
        ok = ok and (v() if callable(v) else bool(v))
    return len(solids), ok, None


def schema_failures(path: Path, text: str) -> list[str]:
    if "FILE_SCHEMA" in text and "AP242" not in text.split("DATA;", 1)[0]:
        return [f"{path.name}: STEP schema is not AP242"]
    return []


def bought_files(summary: str, ver: Path) -> tuple[set[Path], list[str]]:
    files, fails, in_sec = set(), [], False
    for line in summary.splitlines():
        if line.startswith("#"):
            in_sec = line.strip().lower() in ("## bought parts", "# bought parts")
            continue
        body = line.strip()
        if not in_sec or not body.startswith("-"):
            continue
        body = body.lstrip("-").strip()
        if not body or body.lower() in ("none", "(none)"):
            continue
        name, _, rel = body.partition(":")
        rel = rel.strip().replace("\\", "/")
        f = ver / rel
        if not rel or not f.is_file() or f.stat().st_size == 0:
            fails.append(f"bought part {name.strip()} has no maker model ({rel or 'no path'})")
        else:
            files.add(f.resolve())
    return files, fails


def assembly_failures(step: Path, text: str, ver: Path) -> tuple[list[str], set[Path]]:
    """Failures for one assembly STEP, and the external files it references."""
    data = data_text(text)
    refs = set()
    fails = []
    for raw in PATH_RE.findall(data):
        target = (step.parent / raw.replace("\\", "/")).resolve()
        if not target.is_file():
            target = (ver / raw.replace("\\", "/")).resolve()
        if target.is_file():
            refs.add(target)
        else:
            fails.append(f"{step.name}: references {raw}, which is missing")
    inside = [n for n in body_products(data) if not is_fastener(n)]
    if inside:
        names = ", ".join(sorted({n or "unnamed" for n in inside}))
        fails.append(f"{step.name}: embeds {len(inside)} non-fastener bodies ({names}); each part must be an external "
                     "STEP in Parts/ (SR fastener bodies may stay inside)")
    return fails, refs


def undrawn(made: list[Path], reports: list[dict], pdfs: list[Path]) -> list[Path]:
    """The made parts no drawing in this version shows: none drawn from that STEP, named after it or numbered like it."""
    plain = lambda s: re.sub(r"[^a-z0-9]", "", str(s or "").lower())
    own = [r for r in reports if "balloon_views" not in r]
    names = {plain(Path(str((r.get("model") or {}).get("file") or "")).stem) for r in own} | {plain(r.get("pn")) for r in own}
    files = [plain(p.stem) for p in pdfs]
    return [p for p in made if plain(p.stem) not in names and not any(f.startswith(plain(p.stem)) for f in files)]


def drawing_failures(ver: Path, warns: list[str], made: list[Path] = ()) -> list[str]:
    """What is still open on the drawings of one version folder (drawing/gate.py), and which of its made parts have none."""
    fails, printed, reports = [], [], []
    pdfs = sorted(p for p in ver.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")
    steps = {p.stem.lower(): p for p in ver.rglob("*") if p.is_file() and p.suffix.lower() in STEP_SUFFIXES}
    for pdf in pdfs:
        rep, rel = Path(gate.report_path(str(pdf))), pdf.relative_to(ver).as_posix()
        who = gate.creator(str(pdf))
        if who == "redline":
            fails.append(f"{rel}: a redline is a markup for approval, not a drawing to file")
            continue
        if who is None and not rep.is_file():
            if not re.search(r"print", pdf.stem, re.I):
                warns.append(f"{rel}: no check report, so nothing says this drawing passed the drawing rules")
            continue
        items = gate.check_pdf(str(pdf), release=True)
        fails += [f"{rel}: rule {i['rule']}: {i['text']}" for i in items]
        if any(i["key"] in ("report", "pdf_sha") for i in items):
            continue
        ck = json.loads(rep.read_text(encoding="utf-8"))
        reports.append(ck)
        if ck.get("process_kind") == "printed":
            printed.append(str(ck.get("pn")))
        drawn = ck.get("model") or {}
        step = steps.get(Path(str(drawn.get("file") or "")).stem.lower())
        if step is not None:
            from build123d import import_step
            if not gate.same_model(drawn, gate.model_print(import_step(str(step)), step)):
                fails.append(f"{rel}: drawn from another model than {step.name} filed here; draw it again from the filed STEP (DRAWING-RULES 6)")
    if printed and any("balloon_views" in ck for ck in reports) and not any(
            re.search(r"print(ed)?[\s_-]*(parts?|list)", p.stem, re.I) for p in pdfs):
        fails.append(f"no printed parts list (a PDF named ...printed-parts...) for {', '.join(printed)} (DRAWING-RULES 41)")
    # a design that goes into a PDM system has a drawing for every made part; a personal project needs none (the owner, 2026-12-26).
    # What says which one this is: whose design its drawings are, else the personal mark of the repo the check is run from. Nothing
    # says: a warning
    owners = {(ck.get("company_row") or {}).get("owner") for ck in reports} - {None}
    if owners != {"personal"} and not (not owners and settings.personal_mark({})[0]):
        for p in undrawn(list(made), reports, pdfs):
            (fails if owners else warns).append(f"{p.name}: made part has no drawing in this version (DRAWING-RULES 40)")
    return fails


def made_with_failures(summary: str, warns: list[str]) -> list[str]:
    """CAD-RULES 12: SUMMARY.md names the tool that made the model. The template's own hint left in place fails."""
    m = re.search(r"Made with:?\**:?[ \t]*(.*)", summary, re.I)
    if m and (not m[1].strip() or m[1].strip().startswith("(tool and version")):
        return ['SUMMARY.md: "Made with" is not filled in; name the tool and its version, else "unconfirmed" (CAD-RULES 12)']
    if summary and not m:
        warns.append('SUMMARY.md: no "Made with" line (CAD-RULES 12)')
    return []


def flat_of(p: Path) -> Path | None:
    """The formed part a flat pattern STEP belongs to (DRAWING-RULES 86a): `X-flat.step` with its `X-flat.json`, beside `X.step`."""
    if not p.stem.lower().endswith("-flat") or not p.with_suffix(".json").is_file():
        return None
    return next((q for q in p.parent.iterdir() if q.suffix.lower() in STEP_SUFFIXES and q.stem == p.stem[:-5]), None)


def check_version(ver: Path, warnings: list[str] | None = None, newest: bool = True) -> list[str]:
    """Failure messages for one version folder. Warnings (multi-solid made parts, an older version's drawings) go to `warnings`."""
    fails = []
    warns = warnings if warnings is not None else []
    for p in sorted(ver.rglob("*")):
        if p.is_file():
            reason = blocked_reason(p.relative_to(ver))
            if reason:
                fails.append(reason)
    summary = (ver / "SUMMARY.md").read_text(errors="replace") if (ver / "SUMMARY.md").is_file() else ""
    bought, bfails = bought_files(summary, ver)
    fails += bfails
    steps = sorted(p for p in ver.rglob("*") if p.is_file() and p.suffix.lower() in STEP_SUFFIXES)
    seen: dict[str, Path] = {}
    for p in steps:
        key = p.stem.lower()
        if key in seen:
            fails.append(f"{p.relative_to(ver)}: duplicate of {seen[key].relative_to(ver)}; keep one STEP per item")
        seen.setdefault(key, p)
    referenced: set[Path] = set()
    made_parts: list[Path] = []
    parts = [p for p in steps if (ver / "Parts") in p.parents]
    for p in steps:
        text = p.read_text(errors="replace")
        fails += schema_failures(p, text)
        data = data_text(text)
        if p.resolve() in bought:
            continue
        if PATH_RE.search(data):
            f, refs = assembly_failures(p, text, ver)
            fails += f
            referenced |= refs
            continue
        n, valid, err = solid_info(p)
        inside = {nm for nm in PRODUCT_RE.findall(data) if is_fastener(nm)}
        made = n - len(inside)
        if made >= 1 and not is_fastener(p.stem) and not flat_of(p):
            made_parts.append(p)
        if err:
            fails.append(f"{p.name}: {err}")
        elif not valid:
            fails.append(f"{p.name}: invalid solid")
        elif made < 1 and any(fasteners.sr_body_name(nm) for nm in inside):
            warns.append(f"{p.name}: only SR Fasteners parts; their bodies belong inside the assembly STEP (CAD-RULES 22)")
        elif made < 1:
            fails.append(f"{p.name}: made part has no solid besides fasteners")
        elif made > 1:
            warns.append(f"{p.name}: made part has {made} solids besides fasteners; a part is one solid. "
                         "Several pieces are an assembly with each part an external STEP in Parts/")
    for p in parts:
        if p.resolve() not in referenced and not flat_of(p):        # a bent part's flat pattern goes with the part, not in the assembly
            fails.append(f"Parts/{p.name}: no assembly references it; link it from the assembly or remove it")
    dfails = made_with_failures(summary, warns) + drawing_failures(ver, warns, made_parts)
    if newest:
        fails += dfails
    else:
        warns += dfails
    return fails


def check_release(folder: Path, warnings: list[str] | None = None) -> list[str]:
    """Failure messages for a job folder (each version) or one version folder. Empty means pass.

    Pass a list as `warnings` to collect flags that do not fail the check (multi-solid made parts).
    """
    warns = warnings if warnings is not None else []
    folder = Path(folder)
    if not folder.is_dir():
        return [f"{folder} is not a folder"]
    model, clerical = rev.versions(folder)
    vers = model + [p for ps in clerical.values() for p in ps]
    if not vers:
        return check_version(folder, warns)
    fails = []
    prune = f"keep only the newest (tools/rev.py {folder.name} --prune)"
    if len(model) in (2, 3):
        warns.append(f"{len(model)} model versions: prune still to come; {prune}")
    elif len(model) > 3:
        fails.append(f"{len(model)} model versions; {prune}")
    newest = model[-1:]      # and the drawing-only revs that belong to it
    last = set(newest) | {p for ps in clerical.values() for p in ps if newest and p.name.startswith(newest[0].name + '.')}
    for v in sorted(vers):
        vw: list[str] = []
        fails += [f"{v.name}/{f}" for f in check_version(v, vw, newest=v in last)]
        warns += [f"{v.name}/{w}" for w in vw]
    return fails


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", nargs="+", help="models job folder or version folder")
    args = ap.parse_args(argv)
    bad = 0
    for raw in args.job:
        warns: list[str] = []
        fails = check_release(Path(raw), warns)
        if fails:
            bad += 1
            print(f"BAD {raw}")
            for f in fails:
                print(f"  - {f}")
        else:
            print(f"OK  {raw}" + (f" ({len(warns)} warnings)" if warns else ""))
        for w in warns:
            print(f"  ! WARN {w}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
