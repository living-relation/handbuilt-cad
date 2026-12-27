---
name: cad-job-runner
description: >-
  Use when a long or heavy CAD job (scan fit, mesh check, clash or thin-wall
  scan, renders, FEA) must run on the user's PC beside other programs such as
  Fusion, or when several jobs run at once. Runs on the user's machine.
---
Paths: `$CAD_HOME` is the CAD toolkit folder that setup made (the session hook names it; on Windows `%LOCALAPPDATA%\handbuilt-cad\package`, or the clone on a clone PC). When it is empty, setup has not run here: read the files in this plugin's folder (`${CLAUDE_PLUGIN_ROOT}`; outside Claude Code, two folders above this skill) and run the cad-setup skill before any tool.

## When to use
- Any job that can run longer than a minute or use many cores, on Windows + WSL or on Linux.
- Two or more jobs at the same time, or a job while the user is working in Fusion or another CAD program.

## What the runner does (`$CAD_HOME/tools/job_run.py`)
- One run folder per job, `<runs_home>/<job>-<YYYYMMDD-HHMMSS>/`, with its own `job.log` and `status.json`. Nothing is shared between jobs; write every output under the folder (`$HBCAD_RUN_DIR`), finished files into `out/`.
- Sizes itself from the computer at each start (`$CAD_HOME/tools/job_budget.py`): cores and free memory on Linux and, under WSL, on Windows too. It keeps a firm reserve for the host (the larger of 2 cores or 25%; the larger of 4 GB or 15% memory) and lets all its jobs together use at most 40% of what is free beyond that. A busy PC shrinks the share. On a cloud session's own machine, where no user programs run, it keeps 1 core and the same memory reserve, and its jobs may use the rest. A job that does not fit waits, then is checked again; after `--wait` seconds (default 1800) it exits 75 and creates nothing. It never raises WSL limits and never edits `.wslconfig`.
- Sets `OMP_NUM_THREADS` and the other math-library thread variables to the job's share, and runs the job at lower priority.
- `--weight light` (default; up to 2 threads, several side by side) or `--weight heavy` (the whole share, alone). Use heavy for the carriage mesh check. `--ram-gb N` states the memory the job needs (default 2 light, 8 heavy).

## Gotchas
- A caller can kill its child processes after about 70 seconds. On Windows, start long jobs with `launch_job.ps1`: it uses `Invoke-CimMethod Win32_Process Create`, so the job outlives the caller.
- `launch_job.ps1` takes the command with no `--` before it; PowerShell reads `--` as an option.
- In WSL, `env.sh` from setup points `UV_PROJECT_ENVIRONMENT` at the CAD venv in every login shell. Run jobs with `$CAD_PY`; a `uv sync` or `uv pip` you run there for another project changes the CAD venv.

## Steps
1. See the room: `$CAD_PY $CAD_HOME/tools/job_run.py budget`.
2. Start: `$CAD_PY $CAD_HOME/tools/job_run.py start <job> --move-to <models-or-final-folder> -- <command>`. The command writes finished files to `$HBCAD_RUN_DIR/out/`.
3. On success the files in `out/` are copied to `--move-to`, byte-checked, and only then the run folder is deleted. A failed run, or a copy that does not verify, keeps its folder for a retry. Never delete a failed run's folder until the user says so (`$CAD_PY $CAD_HOME/tools/job_run.py remove <name> --yes`).
4. Long jobs on Windows: start detached with `$CAD_HOME/tools/launch_job.ps1 -Job <job> -RunsHome <folder> -MoveTo <folder> <command>` (see Gotchas). Runs home should be on a Windows drive (`HBCAD_RUNS_HOME`) so job.log is readable there. Poll `job.log` and `status.json`.
5. Stale runs: `$CAD_PY $CAD_HOME/tools/job_run.py list --older-than 14` shows them. Delete nothing until the user says yes; `$CAD_PY $CAD_HOME/tools/cad_sweep.py --root <runs_home>` reports and deletes with a typed yes (cad-cleanup skill).

## Meshes for slow checks (`$CAD_HOME/tools/light_mesh.py`)
- Final print files stay STEP. Make the working mesh from the STEP at slicer-default tolerance (`--lin 0.003 --ang 0.5`, the default) inside the run folder; it is deleted with the folder. Fine tolerance (0.001 / 0.01) on a STEP over 50 MB is refused (the 187 MB carriage).
- The CAD venv's trimesh has no embree, manifold3d or fcl. Use `light_mesh.closest_points` (chunks of 4000 points) and keep ray counts at or below 60,000 (`light_mesh.ray_sample`).
- Per-cover checks and renders are light jobs; run them in parallel. Run the carriage mesh check alone (heavy).
