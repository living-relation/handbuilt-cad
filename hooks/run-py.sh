#!/bin/sh
# Launcher for the handbuilt-cad Claude hooks: sh run-py.sh <script.py> [args...]
# Finds Python 3.8+ as python, py -3, then python3: PATH folders outside Microsoft\WindowsApps first, then
# WindowsApps (a real Store Python lives there), then command -v. Windows can put a Microsoft Store placeholder
# (AppInstallerPythonRedirector.exe) ahead of a real Python, and on some PCs it never returns, which hung every
# session start. So each try has a time limit (HB_PY_PROBE_SECS, whole seconds, default 5); one that does not
# answer is ended (by its Windows process id under Git Bash) and skipped. stdin, stdout and the exit code pass
# through. No usable Python: exits 127 with no output, so a hooks.json fallback after || still runs.
script="$1"
[ -n "$script" ] || exit 127
shift

probe() {
  limit=${HB_PY_PROBE_SECS:-5}
  case "$limit" in '' | *[!0-9]*) limit=5 ;; esac
  "$@" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' </dev/null >/dev/null 2>&1 &
  pid=$!
  ticks=0
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$ticks" -ge $((limit * 10)) ]; then
      winpid=
      [ -r "/proc/$pid/winpid" ] && winpid=$(cat "/proc/$pid/winpid" 2>/dev/null)
      if [ -n "$winpid" ] && command -v taskkill >/dev/null 2>&1; then
        taskkill //F //T //PID "$winpid" >/dev/null 2>&1
      fi
      kill -9 "$pid" 2>/dev/null
      echo "handbuilt-cad hooks: '$1' did not answer within ${limit}s (a Microsoft Store placeholder?), so it was skipped." >&2
      return 1
    fi
    if sleep 0.1 2>/dev/null; then
      ticks=$((ticks + 1))
    else
      sleep 1
      ticks=$((ticks + 10))
    fi
  done
  wait "$pid"
}

# run_with <exe> <name> [script args...]: runs the script with exe when exe passes the probe.
run_with() {
  py_exe=$1
  args=
  [ "$2" = py ] && args=-3
  shift 2
  # shellcheck disable=SC2086
  probe "$py_exe" $args || return 1
  # shellcheck disable=SC2086
  exec "$py_exe" $args "$script" "$@"
}

tried=
for pass in regular windowsapps; do
  for name in python py python3; do
    old_ifs=$IFS
    IFS=:
    set -f
    for dir in $PATH; do
      IFS=$old_ifs
      set +f
      [ -n "$dir" ] || dir=.
      case "$dir" in
        *[Ww][Ii][Nn][Dd][Oo][Ww][Ss][Aa][Pp][Pp][Ss] | *[Ww][Ii][Nn][Dd][Oo][Ww][Ss][Aa][Pp][Pp][Ss]/)
          [ "$pass" = windowsapps ] || continue ;;
        *) [ "$pass" = regular ] || continue ;;
      esac
      exe=
      for f in "$dir/$name" "$dir/$name.exe"; do
        if [ -f "$f" ] && [ -x "$f" ]; then exe=$f; break; fi
      done
      [ -n "$exe" ] || continue
      tried="$tried|$exe|"
      run_with "$exe" "$name" "$@"
    done
    IFS=$old_ifs
    set +f
  done
done
for name in python py python3; do
  exe=$(command -v "$name" 2>/dev/null) || continue
  case "$tried" in *"|$exe|"*) continue ;; esac
  run_with "$exe" "$name" "$@"
done
exit 127
