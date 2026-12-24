#!/usr/bin/env bash
# Is a CAD job running on this machine (WSL/Linux side)? Read-only: it lists, it never stops anything.
# Setup and CAD builds share the CAD Python environment, so setup must not change it under a running job.
#   bash scripts/cad-jobs.sh [folder ...]     more Python environments to look at
# Looks for programs that run from, or have files loaded from, the CAD environment or the sim environment, and for the
# solvers setup installs. Prints one line per job. Exit 0: none. Exit 7: at least one is running.
set -u
ENVF="$HOME/.config/handbuilt-cad/env.sh"
# shellcheck disable=SC1090
[ -f "$ENVF" ] && . "$ENVF" >/dev/null 2>&1
dirs=()
for d in "$@" "${UV_PROJECT_ENVIRONMENT:-}" "$HOME/.venvs/handbuilt-cad" "${SIM_VENV:-}" "$HOME/simvenv"; do
  [ -n "$d" ] && [ -d "$d" ] && dirs+=("${d%/}/" "$(readlink -f "$d")/")
done
found=0; seen=$'\n'
for p in /proc/[0-9]*; do
  pid=${p#/proc/}
  [ "$pid" = "$$" ] || [ "$pid" = "$PPID" ] && continue
  args=(); { mapfile -d '' -t args < "$p/cmdline"; } 2>/dev/null
  [ "${#args[@]}" -gt 0 ] || continue
  hit=0
  case "$(cat "$p/comm" 2>/dev/null)" in ccx|ccx_*|gmsh|pvpython|pvbatch|ElmerSolver*|ElmerGrid) hit=1;; esac
  for d in ${dirs[@]+"${dirs[@]}"}; do
    [ "$hit" = 1 ] && break
    case "${args[0]}" in "$d"*) hit=1;; esac                               # started with the environment's own Python
    [ "$hit" = 1 ] || { grep -qF -- "$d" "$p/maps" 2>/dev/null && hit=1; }  # or has its libraries loaded
  done
  [ "$hit" = 1 ] || continue
  found=1
  line="${args[*]}"
  case "$seen" in *$'\n'"$line"$'\n'*) continue;; esac   # workers of one job share its command line: name it once
  seen+="$line"$'\n'
  printf 'CAD job running: process %s: %s\n' "$pid" "${line:0:200}"
done
[ "$found" = 0 ] || exit 7
