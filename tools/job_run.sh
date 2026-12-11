#!/usr/bin/env bash
# Run a job under tools/job_run.py from WSL/Linux.  Usage: job_run.sh <job> <stamp|-> [--move-to DIR] -- <command...>
# Used by tools/launch_job.ps1 so a long job runs detached from the caller. Uses $CAD_PY or the CAD venv.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${CAD_PY:-$HOME/.venvs/handbuilt-cad/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
job="$1"; stamp="$2"; shift 2
args=(start "$job"); [ "$stamp" != "-" ] && args+=(--stamp "$stamp")
exec "$PY" "$HERE/job_run.py" "${args[@]}" "$@"
