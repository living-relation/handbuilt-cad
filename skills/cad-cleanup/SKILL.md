---
name: cad-cleanup
description: >-
  Use when old CAD working files (run folders from part builds, scan-to-CAD
  or Fairsolid runs) should be cleaned up, or the user says clean up CAD
  leftovers. Report first; deletes only after the user's yes.
---
## When to use
- The user asks to clean up old CAD working files, runs or scan-to-CAD leftovers.
- The parts home or Fairsolid runs folder is getting big.
- A run failed and the user gives up on it (mark it ABANDONED), or it came out as a blob or nowhere near the part (mark it REJECTED).

Not for: the models folder (old versions go with `$CAD_HOME/tools/rev.py <job> --prune`, CAD rule 19), or a project repo (git tracks it).

Paths: `$CAD_HOME` is the CAD toolkit folder that setup made (the session hook names it; on Windows `%LOCALAPPDATA%\handbuilt-cad\package`, or the clone on a clone PC). When it is empty, setup has not run here: read the files in this plugin's folder (`${CLAUDE_PLUGIN_ROOT}`; outside Claude Code, two folders above this skill) and run the cad-setup skill before any tool.

## Gotchas
- A run that holds the only copy of a 3D scan is kept whole, every file in it, not just the scan. To free it, the user copies the scan to a `scan_library` folder (or its source path) first; the next report then marks the run by its other rules.
- An ABANDONED or REJECTED marker makes the run go at the next `--apply`, whatever its age. Mark only runs the user named.
- Age is the newest file in the run, not the folder date: a file touched today restarts the run's retry window.

## Steps
1. Report: `$CAD_PY $CAD_HOME/tools/cad_sweep.py` (add `--root <folder>` for an older runs folder, `--only` to sweep just that). It lists every run with size, age, KEEP or DELETE, and why. Nothing is deleted.
2. Show the user the DELETE lines and the total. Say which runs are kept only because they hold the only copy of a scan, or a passed result that was never published; those need the user, not this tool.
3. On the user's yes: `$CAD_PY $CAD_HOME/tools/cad_sweep.py --apply` and type `yes` (`--yes` only when the user said to delete without asking). Each deletion is logged in `<parts_home>/cleanup-log.jsonl`.
4. To retire one run early: `$CAD_PY $CAD_HOME/tools/cad_sweep.py --mark ABANDONED <run> --why "<reason>"` (the user gave up) or `--mark REJECTED` (blob or nowhere near the part). `--mark KEEP` protects a run for good.

## What it keeps and deletes
- Failed or unfinished runs keep their files for a retry (the user's M1 a) until `keep_days` (default 90) pass with no file touched.
- A run whose every STEP / F3D is byte-identical to a file in the models folder is published; it goes after `keep_published_days` (default 14).
- Never deleted: a KEEP run, a link or junction, a run git tracks (a git-ignored `runs/` folder is fine), the only copy of a 3D scan (rule 19; a copy is only safe when the same bytes sit at its source or in `scan_library`), a passed result not yet in the models folder, or a run it cannot read.
- Knobs live in `local.toml` `[cleanup]` (`keep_days`, `keep_published_days`, `scan_library`).
