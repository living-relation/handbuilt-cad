"""Orchestration: scan file in, parametric STEP out.

The pipeline is split at the one point that genuinely needs a human. Stage 20
can rank orientations but cannot know which one the user considers "the
bottom", so `prepare()` stops there and renders the options, and `finish()`
carries on once a choice exists.

Everything is written into a run directory and every stage is skipped if its
output is already present and newer than its input, so answering the
orientation question does not re-run the 60-second Poisson reconstruction.
"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .fits_csv import write_fits_csv
from .subproc import StageError, run_module


@dataclass
class Run:
    """A single scan's working directory."""

    root: Path

    @property
    def scan(self) -> Path:
        """The copied source scan, keeping its ORIGINAL extension.

        Hard-coding .stl here silently renamed every .ply/.obj/.xyz input,
        and loaders dispatch on extension - a PLY copied to 00_scan.stl is
        parsed as ASCII STL and dies somewhere unhelpful.
        """
        recorded = self.state().get("scan_suffix")
        if recorded:
            return self.root / f"00_scan{recorded}"
        hits = sorted(self.root.glob("00_scan.*"))
        return hits[0] if hits else self.root / "00_scan.stl"
    @property
    def clean(self) -> Path: return self.root / "10_clean.ply"
    @property
    def ideal(self) -> Path: return self.root / "15_ideal.ply"

    @property
    def modelling(self) -> Path:
        """The mesh everything downstream measures and reconstructs from.

        The idealised mesh when stage 15 ran, otherwise the cleaned one. A
        textured cast surface is a poor thing to model from: the roughness was
        never part of the design, and carrying it forward forces every
        downstream tolerance to be loosened to accommodate it.
        """
        return self.ideal if self.ideal.exists() else self.clean
    @property
    def frame(self) -> Path: return self.root / "20_frame.json"
    @property
    def previews(self) -> Path: return self.root / "20_previews"
    @property
    def step_param(self) -> Path: return self.root / "50_part.step"
    @property
    def step_assembled(self) -> Path: return self.root / "60_part.step"
    @property
    def assemble_report(self) -> Path: return self.root / "60_assemble.json"
    @property
    def borders(self) -> Path: return self.root / "60_borders.json"
    @property
    def labels(self) -> Path: return self.root / "30_labels.npy"
    @property
    def mesh_only(self) -> Path: return self.root / "80_mesh_only_NOT_A_SOLID.stl"
    @property
    def failure_note(self) -> Path: return self.root / "FAILED.md"
    @property
    def faceted_fallback(self) -> Path:
        return self.root / "80_part_faceted_NOT_EDITABLE.step"
    @property
    def rejected_attempt(self) -> Path:
        return self.root / "50_rejected_attempt_NOT_A_PART.step"
    @property
    def rejected_assembled(self) -> Path:
        return self.root / "60_rejected_attempt_NOT_A_PART.step"
    @property
    def fit_report(self) -> Path: return self.root / "30_fit.json"
    @property
    def fits_csv(self) -> Path: return self.root / "fits" / "fits.csv"
    @property
    def step_sketch(self) -> Path: return self.root / "55_starter.step"
    @property
    def rejected_sketch(self) -> Path:
        return self.root / "55_rejected_attempt_NOT_A_PART.step"
    @property
    def review(self) -> Path:
        """Pictures of anything that failed or came out marginal."""
        return self.root / "review"
    @property
    def state_file(self) -> Path: return self.root / "state.json"

    def state(self) -> dict:
        if self.state_file.exists():
            return json.loads(self.state_file.read_text())
        return {}

    def save(self, *, drop: tuple[str, ...] = (), **kw) -> dict:
        st = self.state()
        for key in drop:
            st.pop(key, None)
        st.update(kw)
        self.state_file.write_text(json.dumps(st, indent=2))
        return st

    def drop(self, *keys: str) -> dict:
        st = self.state()
        for k in keys:
            st.pop(k, None)
        self.state_file.write_text(json.dumps(st, indent=2))
        return st


def _clip_error(exc: Exception, limit: int = 4000) -> str:
    """Error text for state.json, keeping the END where the traceback is.

    Keeping the first 2000 characters stored the stage's header and a run of
    deprecation warnings, and cut off the exception that actually killed it -
    the pedal adapter run recorded nothing but warnings for its crash.
    """
    text = str(exc)
    if len(text) <= limit:
        return text
    head = text.splitlines()[0] if text else ""
    return f"{head}\n...[{len(text) - limit} chars cut]...\n{text[-limit:]}"


def _fresh(out: Path, src: Path) -> bool:
    """True when `out` already reflects `src` and can be reused."""
    return out.exists() and src.exists() and out.stat().st_mtime >= src.stat().st_mtime


def prepare(
    scan_path: Path,
    run_dir: Path,
    *,
    target_faces: int = 200_000,
    poisson_depth: int = 10,
    idealize: bool = True,
    smooth_iters: int = 0,
    texture_mm: float | None = None,
    force: bool = False,
) -> dict:
    """Ingest, sanitise, measure, and render the orientation options.

    Stops before committing to a frame. Returns the preview paths and the
    measured features so a human (or Claude) can choose.
    """
    from .stages import s00_ingest

    run = Run(run_dir)
    run.root.mkdir(parents=True, exist_ok=True)

    scan_path = Path(scan_path)
    run.save(scan_suffix=scan_path.suffix.lower())
    if force or not _fresh(run.scan, scan_path):
        shutil.copy2(scan_path, run.scan)

    obj = s00_ingest.load(run.scan)
    info = s00_ingest.describe(obj)

    if force or not _fresh(run.clean, run.scan):
        clean = run_module("fairsolid.stages.s10_sanitize", [
            str(run.scan), str(run.clean),
            "--target-faces", str(target_faces),
            "--poisson-depth", str(poisson_depth),
        ])
    else:
        clean = {"output": str(run.clean), "cached": True}

    ideal = None
    if idealize:
        args = [str(run.clean), str(run.ideal),
                "--smooth-iters", str(smooth_iters)]
        if texture_mm is not None:
            args += ["--texture-mm", str(texture_mm)]
        ideal = run_module("fairsolid.stages.s15_idealize", args)
    elif run.ideal.exists():
        run.ideal.unlink()

    frame = run_module("fairsolid.stages.s20_frame", [
        str(run.modelling), str(run.frame),
        "--choice", "0", "--previews", str(run.previews),
    ])

    return run.save(
        source=str(scan_path), stage="prepared",
        ingest=info, sanitize=clean, idealize=ideal, frame=frame,
    )


PASSING = ("PASS", "MARGINAL")
# A big casting with torn scan can take many rounds; past this it is stopped.
ASSEMBLE_S = 3 * 3600

# Keys finish() owns. Cleared before each finish so a re-run never inherits a
# stale "primary" (or a stale failure) from an earlier attempt. A new
# orientation also voids the fit and the s60 result measured in the old frame.
FINISH_KEYS = (
    "primary", "primary_route", "reconstruct", "reconstruct_error", "deviation",
    "rejected_parametric", "failed", "failure_note", "mesh_only", "rejected_attempt",
    "fallback",
    "review", "review_error",
    "faceted", "faceted_warning", "review_faceted",
    "fit", "assemble", "assemble_error", "assemble_deviation", "rejected_assembled",
    "sketch", "sketch_error", "sketch_deviation", "rejected_sketch",
)

# Keys that only describe "no solid passed". Dropped once a route passes.
FAILURE_KEYS = ("failed", "failure_note", "fallback", "mesh_only")


def pick_primary(candidates: dict[str, dict]) -> str | None:
    """Route whose STEP becomes "primary": the best one that passed s70, else none.

    `candidates` maps a route name to {"step": path, "deviation": s70 result}.
    PASS beats MARGINAL; then the larger share within tolerance; then the
    smaller median. A route that failed, or has no STEP on disk, never wins,
    and neither does the faceted fallback (it is never "primary").
    """
    ok = []
    for name, c in candidates.items():
        dev = c.get("deviation") or {}
        if dev.get("verdict") in PASSING and Path(c.get("step", "")).is_file():
            ok.append((dev["verdict"] != "PASS", -float(dev.get("fraction_within_tol", 0)),
                       float(dev.get("median_mm", float("inf"))), name))
    return min(ok)[3] if ok else None


def _grade(run: Run, step: Path, tol: float) -> dict:
    """s70 against the CLEANED scan, never the idealised one.

    Grading a model against a mesh we already smoothed to match it would be
    marking our own homework.
    """
    return run_module("fairsolid.stages.s70_deviate", [
        str(step), str(run.clean), str(run.frame), "--tol", str(tol),
    ])


def _set_primary(run: Run) -> dict:
    """Re-pick primary from s50, s55 and s60. Once a solid passes, the failure files go."""
    st = run.state()
    cands = {}
    if "reconstruct" in st:
        cands["s50"] = {"step": str(run.step_param), "deviation": st.get("deviation")}
    if "assemble" in st:
        cands["s60"] = {"step": str(run.step_assembled),
                        "deviation": st.get("assemble_deviation")}
    if "sketch" in st:
        cands["s55"] = {"step": str(run.step_sketch), "deviation": st.get("sketch_deviation")}
    best = pick_primary(cands)
    if best is None:
        return run.drop("primary", "primary_route")
    for stale in (run.failure_note, run.faceted_fallback, run.mesh_only):
        stale.unlink(missing_ok=True)
    return run.save(drop=FAILURE_KEYS, primary=cands[best]["step"], primary_route=best)


def finish(
    run_dir: Path,
    *,
    choice: int = 0,
    tol: float = 0.15,
    mesh_fallback: bool = False,
    faceted_fallback: bool = True,
    mesh_budget: int = 8_000,
) -> dict:
    """Commit to an orientation, run the prismatic rebuild (s50), grade it.

    Only a passing solid is ever "primary". When the parametric solid fails
    its accuracy check the run writes FAILED.md (where and by how much it
    missed), keeps the rejected build, and by default writes a clearly
    labelled faceted fallback: the scan triangles sewn into a STEP, openable
    but not editable, recorded under "fallback" and never "primary" (owner,
    2026-12-09). The agent decides per part whether that fallback is
    acceptable. `faceted_fallback=False` skips it; `mesh_fallback=True` also
    writes a labelled STL.
    """
    run = Run(run_dir)
    if not run.clean.exists():
        raise FileNotFoundError(f"run {run_dir} not prepared yet")
    for stale in (run.step_param, run.step_assembled, run.assemble_report, run.borders,
                  run.fit_report, run.labels, run.failure_note, run.mesh_only,
                  run.rejected_attempt, run.rejected_assembled, run.faceted_fallback,
                  run.step_sketch, run.rejected_sketch,
                  run.root / "80_part_faceted.step"):
        stale.unlink(missing_ok=True)
    run.drop(*FINISH_KEYS)
    mesh = run.modelling

    frame = run_module("fairsolid.stages.s20_frame", [
        str(mesh), str(run.frame),
        "--choice", str(choice), "--previews", str(run.previews),
    ])

    out: dict = {"stage": "finished", "choice": choice, "frame": frame}

    try:
        recon, dev = _reconstruct_best_axis(run, mesh, tol)
        out["reconstruct"] = recon
        out["deviation"] = dev
        if dev["verdict"] != "PASS":
            out.update(_review_step(run, run.step_param, tol, "50", dev["verdict"]))
        # Only promote the parametric result if it actually matches the scan.
        # Not raising is not the same as being right: a FAIL verdict once
        # shipped a 7%-accurate sliver of a real casting as a success.
        if dev["verdict"] in PASSING:
            out["primary"] = str(run.step_param)
            out["primary_route"] = "s50"
        else:
            out["rejected_parametric"] = (
                f"verdict {dev['verdict']}: only "
                f"{dev['fraction_within_tol'] * 100:.1f}% of the surface within "
                f"{dev['tolerance_mm']} mm (median {dev['median_mm']:.3f} mm)"
            )
    except Exception as exc:
        out["reconstruct_error"] = _clip_error(exc)
    if "primary" not in out:
        out.update(_record_failure(run, out, tol, mesh, faceted_fallback=faceted_fallback,
                                   mesh_fallback=mesh_fallback, mesh_budget=mesh_budget))
    return run.save(drop=FINISH_KEYS, **out)


def _record_failure(run: Run, out: dict, tol: float, mesh: Path, *,
                    faceted_fallback: bool = True, mesh_fallback: bool = False,
                    mesh_budget: int = 8_000) -> dict:
    """No solid passed: keep the rejected build, write the fallback and FAILED.md."""
    rec: dict = {"failed": True}
    # Kept so the part can be retried or improved (owner decision M1 a,
    # 2026-12-09), but renamed so nothing takes it for the part. Throw the
    # run out only when it is a blob or nowhere near the intended part.
    if run.step_param.exists():
        run.step_param.replace(run.rejected_attempt)
        rec["rejected_attempt"] = str(run.rejected_attempt)
    if faceted_fallback:
        fac = run_module("fairsolid.stages.s80_export", [
            str(mesh), str(run.frame), str(run.faceted_fallback),
            "--faces", str(mesh_budget), "--faceted",
        ])
        rec["fallback"] = dict(fac, kind="faceted mesh in STEP, not editable",
                               step=str(run.faceted_fallback))
    if mesh_fallback:
        rec["mesh_only"] = run_module("fairsolid.stages.s80_export", [
            str(mesh), str(run.frame), str(run.mesh_only),
            "--faces", str(mesh_budget),
        ])
    rec["failure_note"] = str(write_failure_note(run, {**out, **rec}, tol))
    return rec


def assemble(run_dir: Path, *, tol: float | None = None, margin: float | None = None) -> dict:
    """Stage 60: one closed solid from the stage-30 fits, graded, primary re-picked.

    Needs `fit` first (30_fit.json and 30_labels.npy in the chosen frame). The
    better passing result of s50 and s60 becomes primary (owner's J1 a). An s60
    solid that fails its accuracy check is kept, renamed so nothing takes it
    for the part (M1 a); a refused s60 writes no STEP at all.
    """
    run = Run(run_dir)
    if not (run.fit_report.exists() and run.labels.exists() and run.frame.exists()):
        raise FileNotFoundError(f"run {run_dir} needs `fit` before `assemble`")
    st = run.state()
    if tol is None:
        tol = float((st.get("deviation") or {}).get("tolerance_mm", 0.15))
    for stale in (run.step_assembled, run.assemble_report, run.borders, run.rejected_assembled):
        stale.unlink(missing_ok=True)
    run.drop("assemble", "assemble_error", "assemble_deviation", "rejected_assembled")
    args = [str(run.clean), str(run.frame), str(run.fit_report), str(run.labels),
            str(run.step_assembled)]
    if margin is not None:
        args += ["--margin", str(margin)]
    out: dict = {}
    try:
        out["assemble"] = run_module("fairsolid.stages.s60_assemble", args, timeout=ASSEMBLE_S)
        out["assemble_deviation"] = _grade(run, run.step_assembled, tol)
    except Exception as exc:
        out["assemble_error"] = _clip_error(exc)
    if (out.get("assemble_deviation") or {}).get("verdict") not in PASSING \
            and run.step_assembled.exists():
        run.step_assembled.replace(run.rejected_assembled)
        out["rejected_assembled"] = str(run.rejected_assembled)
    run.save(**out)
    return _set_primary(run)


VERDICT_RANK = {"PASS": 2, "MARGINAL": 1, "FAIL": 0}
BUILD_AXES = ("z", "x", "y")


def _axis_score(dev: dict) -> tuple:
    return (VERDICT_RANK.get(dev["verdict"], -1), dev["fraction_within_tol"],
            -dev["median_mm"])


def _reconstruct_best_axis(run: Run, mesh: Path, tol: float) -> tuple[dict, dict]:
    """Stage 50 along Z; if that does not PASS, also along X and Y. Keep the best.

    Z (the frame's own up) is tried first and kept outright when it passes, so
    a part that already works costs nothing extra. Each attempt is graded by
    stage 70 against the cleaned scan, never the idealised mesh. The winner is
    written to 50_part.step; the other attempts' files are deleted.
    """
    tried: list[dict] = []
    best = None
    for axis in BUILD_AXES:
        step = run.root / f"50_part_axis-{axis}.step"
        try:
            recon = run_module("fairsolid.stages.s50_reconstruct", [
                str(mesh), str(run.frame), str(step), "--axis", axis,
            ])
            dev = run_module("fairsolid.stages.s70_deviate", [
                str(step), str(run.clean), str(run.frame), "--tol", str(tol),
            ])
        except Exception as exc:
            tried.append({"axis": axis, "error": _clip_error(exc, 300)})
            step.unlink(missing_ok=True)
            continue
        tried.append({"axis": axis, "verdict": dev["verdict"],
                      "fraction_within_tol": dev["fraction_within_tol"],
                      "median_mm": dev["median_mm"]})
        if best is None or _axis_score(dev) > _axis_score(best[1]):
            if best is not None:
                Path(best[2]).unlink(missing_ok=True)
            best = (recon, dev, step)
        else:
            step.unlink(missing_ok=True)
        if axis == "z" and dev["verdict"] == "PASS":
            break
    if best is None:
        raise RuntimeError("stage 50 failed along every axis: "
                           + "; ".join(f"{t['axis']}: {t.get('error', '')[-200:]}"
                                       for t in tried))
    recon, dev, step = best
    run.step_param.unlink(missing_ok=True)
    step.replace(run.step_param)
    recon = dict(recon, step=str(run.step_param), axes_tried=tried)
    dev = dict(dev, step=str(run.step_param))
    return recon, dev


def write_failure_note(run: Run, out: dict, tol: float) -> Path:
    """Plain-language note for a run that produced no solid body."""
    lines = [
        "# Fairsolid: no solid body made",
        "",
        "The automatic build did not produce a solid that matches the scan, so "
        "this run has no deliverable. Nothing here is a finished part.",
        "",
        "## What failed",
    ]
    dev = out.get("deviation")
    if "reconstruct_error" in out:
        last = out["reconstruct_error"].strip().splitlines() or ["(no message)"]
        lines.append(f"- The layered build (stage 50) stopped with an error: {last[-1]}")
    elif dev:
        lines += [
            f"- Accuracy check: {dev['verdict']}. "
            f"{dev['fraction_within_tol'] * 100:.1f}% of the surface is within "
            f"{dev['tolerance_mm']} mm of the scan.",
            f"- Distance from the scan: median {dev['median_mm']:.3f} mm, "
            f"p95 {dev.get('p95_mm', float('nan')):.3f} mm, "
            f"max {dev.get('max_mm', float('nan')):.3f} mm "
            f"(allowed {tol} mm).",
        ]
    if out.get("sketch_error"):
        lines.append(f"- The starter script (stage 55) stopped: {out['sketch_error']}")
    elif out.get("sketch_deviation"):
        sd = out["sketch_deviation"]
        lines.append(f"- The starter script's solid (stage 55): {sd['verdict']}, "
                     f"{sd['fraction_within_tol'] * 100:.1f}% of the surface within "
                     f"{sd['tolerance_mm']} mm.")
    elif (out.get("sketch") or {}).get("build") and not out["sketch"]["build"].get("ok"):
        lines.append(f"- The starter script (stage 55) did not build: "
                     f"{build_failure_reason(out['sketch']['build'])}")
    recon = out.get("reconstruct") or {}
    if recon.get("axis"):
        tried = ", ".join(
            f"{t['axis']}: {t.get('verdict', 'error')}"
            for t in recon.get("axes_tried", []))
        lines.append(f"- Build direction used: {recon['axis']}"
                     + (f" (tried {tried})" if tried else "") + ".")
    review = out.get("review") or []
    if review:
        lines.append("- Miss map (deviation heatmap, full colour = the tolerance) and "
                      "problem-area pictures: " + ", ".join(Path(p).name for p in review)
                      + " (in review/).")
    lines += [
        "",
        "## Kept for another try",
        "- The run's working files stay here so the part can be retried or improved"
        + (f", including the rejected build ({run.rejected_attempt.name})."
           if out.get("rejected_attempt") else ".")
        + (f" The starter script's rejected build is {run.rejected_sketch.name}."
           if out.get("rejected_sketch") else ""),
        "- A rejected build is NOT a part: never hand it over or publish it.",
        "- Delete the run only if the result is a blob or nowhere near the intended part.",
        "",
        "## Next",
        "- Build the part by hand, feature-based from the measured hard points "
        "(scan-to-parametric skill): run `fairsolid fit` and work from 30_fit.json.",
    ]
    sk = out.get("sketch") or {}
    if sk.get("script") and Path(sk["script"]).exists():
        lines.append(f"- Start from the draft {Path(sk['script']).name} (build123d, named sizes, "
                     "run with the CAD python) and its feature list "
                     f"{Path(sk.get('features', '55_features.json')).name}; fix what the open "
                     "items list, then grade it again with `fairsolid sketch`.")
    fb = out.get("fallback")
    if fb:
        warn = " It may be only a fragment of the part." if fb.get("fragment_warning") else ""
        lines.append(f"- Faceted fallback: {run.faceted_fallback.name}. The scan's triangles "
                     "wrapped in a STEP: it opens in CAD but is not editable (no features, "
                     "one flat face per triangle). Use it only where a mesh-in-STEP is "
                     "acceptable for this part, and say so." + warn)
    if out.get("mesh_only"):
        lines.append(f"- Mesh written because it was asked for: {run.mesh_only.name}. "
                     "MESH ONLY, NOT A SOLID BODY. Do not deliver it as a part.")
    else:
        lines.append("- No mesh was written. Ask for one only if you need it "
                     "(`fairsolid choose N --mesh-fallback`): it is an STL, not a solid body.")
    lines.append("")
    run.failure_note.write_text("\n".join(lines), encoding="utf-8")
    return run.failure_note


def _review_step(run: Run, step: Path, tol: float, tag: str, verdict: str) -> dict:
    """Render pictures of a STEP that did not pass (the user's standing request).

    Never allowed to sink the run: a failure to draw is recorded, not raised.
    """
    try:
        rv = run_module("fairsolid.stages.s75_review", [
            str(step), str(run.clean), str(run.frame), str(run.review),
            "--tol", str(tol), "--tag", tag, "--verdict", verdict,
        ])
        return {"review": rv["images"]}
    except Exception as exc:
        return {"review_error": _clip_error(exc)}


def review(run_dir: Path, *, tol: float | None = None) -> dict:
    """Pictures for an existing run's reconstruction, after the fact."""
    run = Run(run_dir)
    st = run.state()
    dev = st.get("deviation", {})
    tol = tol if tol is not None else dev.get("tolerance_mm", 0.15)
    if not run.step_param.exists():
        raise FileNotFoundError(f"no {run.step_param.name} in {run_dir}")
    out = _review_step(run, run.step_param, tol, "50", dev.get("verdict", ""))
    if "review_error" in out:
        raise RuntimeError(out["review_error"])
    run.save(review=out["review"])
    return out


class FitStopped(RuntimeError):
    """Stage 30's overall size check stopped the run."""


def fit(run_dir: Path, *, tol: float | None = None, units: str = "auto") -> dict:
    """Stage 30: area map, least-squares fits, snapping, size check, report.

    Runs after orientation (needs 20_frame.json) and measures only - no
    trimming or knitting. The unit setting picks the hole-size table and
    nothing else. Raises FitStopped when the size check fails; the report
    and review pictures are written first.
    """
    run = Run(run_dir)
    if not run.clean.exists() or not run.frame.exists():
        raise FileNotFoundError(f"run {run_dir} needs prepare (and an orientation) first")
    args = [str(run.clean), str(run.frame), str(run.root), "--units", units]
    if tol is not None:
        args += ["--tol", str(tol)]
    if run.fit_report.exists():
        run.fit_report.unlink()     # never read a stale report as this run's
    try:
        res = run_module("fairsolid.stages.s30_fit", args)
    except StageError as exc:
        if "SIZE CHECK FAILED" in str(exc) and run.fit_report.exists():
            rep = json.loads(run.fit_report.read_text())
            run.save(fit={"status": "STOPPED", "report": str(run.fit_report),
                          "size_check": rep["size_check"],
                          "review": rep.get("review", [])})
            raise FitStopped(rep["size_check"]["message"]) from None
        raise
    res["fits_csv"] = write_fits_csv(run.fit_report, run.fits_csv)
    run.save(fit=res)
    return res


def build_failure_reason(build: dict) -> str:
    """One line on why a starter script did not give one valid solid."""
    if build.get("error"):
        return str(build["error"])[:500]
    tail = [ln.strip() for ln in str(build.get("stderr_tail") or "").splitlines() if ln.strip()]
    if tail:
        return tail[-1][:500]
    if "solids" in build:
        return f"it made {build['solids']} solid(s), valid {build.get('valid')}; one valid solid is needed"
    return "unknown; run the script with the CAD python to see"


def _stage_error_reason(text: str) -> str:
    """The last 'SomethingError: message' line of a failed stage, or its last line."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in reversed(lines):
        head = ln.split(":", 1)[0]
        if ":" in ln and head.split(".")[-1].endswith("Error") and " " not in head:
            return ln[:500]
    return (lines[-1] if lines else "stage 55 failed")[:500]


def sketch(run_dir: Path, *, cad_py: Path | None = None, tol: float | None = None) -> dict:
    """Stage 55: feature list + build123d starter script, built and graded against the scan.

    Needs `fit` first. Its solid is one more candidate for "primary" beside s50 and s60: the
    best passing one wins. A solid that fails its accuracy check is kept, renamed NOT_A_PART
    (M1 a); the script and feature list stay as the draft for the hand build (K1 a). When no
    route has passed, FAILED.md is rewritten to include this stage and point at the draft.
    """
    run = Run(run_dir)
    if not run.fit_report.exists():
        raise FileNotFoundError(f"run {run_dir} needs fit first")
    if cad_py is None and os.environ.get("CAD_PY"):
        cad_py = Path(os.environ["CAD_PY"])
    st = run.state()
    if tol is None:
        tol = (st.get("deviation") or {}).get("tolerance_mm")
    for stale in (run.step_sketch, run.rejected_sketch):
        stale.unlink(missing_ok=True)
    run.drop("sketch", "sketch_error", "sketch_deviation", "rejected_sketch")
    args = [str(run.modelling), str(run.frame), str(run.fit_report), str(run.root)]
    if cad_py is not None:
        args += ["--cad-py", str(cad_py)]
    out: dict = {}
    try:
        out["sketch"] = run_module("fairsolid.stages.s55_sketch", args)
        if out["sketch"].get("step"):
            grade_tol = tol if tol is not None else out["sketch"]["tolerance_mm"]
            out["sketch_deviation"] = _grade(run, run.step_sketch, grade_tol)
    except StageError as exc:
        out["sketch_error"] = _stage_error_reason(str(exc))
    if (out.get("sketch_deviation") or {}).get("verdict") not in PASSING \
            and run.step_sketch.exists():
        run.step_sketch.replace(run.rejected_sketch)
        out["rejected_sketch"] = str(run.rejected_sketch)
    run.save(**out)
    st = _set_primary(run)
    if "primary" not in st:
        note_tol = tol if tol is not None else (out.get("sketch") or {}).get("tolerance_mm")
        st = run.save(failed=True,
                      failure_note=str(write_failure_note(run, st, note_tol)))
    return st


def refscan(run_dir: Path, *, cell: float | None = None, knit: bool = False,
            knit_tol: float = 1.0, patch_boxes: list | None = None,
            tidy: bool = True) -> dict:
    """Stage 40, reference scan mode (plan part 10).

    For scans that are not parts (the space a new part has to fit into). Keeps
    open, separate surfaces - never forced into a solid - and adds reference
    geometry. Needs an orientation (20_frame.json) like every other mode; the
    scan is moved into that frame rigidly and never scaled.
    """
    run = Run(Path(run_dir))
    if not run.scan.exists():
        raise FileNotFoundError(f"run {run_dir} has no 00_scan.* - prepare it first")
    if not run.frame.exists():
        raise FileNotFoundError(f"run {run_dir} needs an orientation (20_frame.json) first")
    args = [str(run.scan), str(run.frame), str(run.root)]
    noise = run.state().get("frame", {}).get("noise_floor")
    if noise:
        args += ["--noise", str(noise)]
    if cell is not None:
        args += ["--cell", str(cell)]
    if knit:
        args += ["--knit", "--knit-tol", str(knit_tol)]
    for b in patch_boxes or []:
        args += ["--patch-box", *[str(float(x)) for x in b]]
    if not tidy:
        args += ["--no-tidy"]
    res = run_module("fairsolid.stages.s40_refscan", args, timeout=3600)
    run.save(mode="reference", refscan=res)
    return res
