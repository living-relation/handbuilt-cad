#!/usr/bin/env bash
# handbuilt-cad uninstall for WSL/Linux. Removes only what this plugin's setup made for itself, on any PC.
#   bash scripts/uninstall.sh            preview: lists what would go and what stays, changes nothing
#   bash scripts/uninstall.sh --apply    removes the plugin's own items
# Rule (DECISIONS 2026-12-09): setup may install outside software the plugin needs (apt packages, Python, uv,
# Elmer, OpenFOAM, FreeCAD, ...), but uninstall never removes it. It also never touches your files: the clone,
# local.toml, the models folder, the parts home, scans and sim run folders.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
MARKER=.handbuilt-cad-owned
LINE_TAG='# handbuilt-cad setup'
APPLY=0
for a in "$@"; do case $a in --apply) APPLY=1;; *) echo "unknown option $a (use --apply, or nothing for a preview)"; exit 2;; esac; done
[ "$APPLY" = 1 ] && echo "handbuilt-cad uninstall" || echo "handbuilt-cad uninstall (PREVIEW: nothing will change; add --apply to remove)"

remove_path() {
  local p="${1%% (*}"
  if [ "$APPLY" = 1 ]; then rm -rf -- "$p" && echo "  removed: $1"; else echo "  would remove: $1"; fi
}
keep() { echo "  left alone: $1"; }

remove_marked_env() {
  local d="$1"
  [ -e "$d" ] || return 0
  if [ -L "$d" ]; then keep "$d (a link, not made by setup)"
  elif [ -f "$d/$MARKER" ]; then remove_path "$d"
  else keep "$d (no $MARKER marker, so it may not be ours)"; fi
}

echo "Python environments made by setup (only ones carrying the $MARKER marker):"
SIM_DEFAULT="$HOME/simvenv"
for d in "${UV_PROJECT_ENVIRONMENT:-}" "$HOME/.venvs/handbuilt-cad" "$ROOT/.venv" "${SIM_VENV:-}" "$SIM_DEFAULT" "$SIM_DEFAULT".old-* "${SIM_VENV:-$SIM_DEFAULT}".old-*; do
  [ -n "$d" ] || continue
  case " ${seen:-} " in *" $d "*) continue;; esac; seen="${seen:-} $d"
  remove_marked_env "$d"
done
[ -d "$HOME/.venvs" ] && [ -z "$(ls -A "$HOME/.venvs" 2>/dev/null)" ] && remove_path "$HOME/.venvs"

echo "Tool downloads inside the clone (pinned uv and gitleaks for this repo only):"
if [ -d "$ROOT/.tools" ]; then remove_path "$ROOT/.tools"; else echo "  none"; fi

echo "Update questions and the old automatic-update switch (its sentence in your Claude settings, if one is there):"
if [ "$APPLY" = 1 ]; then python3 "$ROOT/hooks/update_ask.py" remove; else python3 "$ROOT/hooks/update_ask.py" remove --preview; fi \
  || keep "not checked: if autoMode.allow in ~/.claude/settings.json has a line starting 'handbuilt-cad automatic updates:', take it out by hand"

echo "Settings file and login lines:"
[ -d "$HOME/.config/handbuilt-cad" ] && remove_path "$HOME/.config/handbuilt-cad"
for LF in "$HOME/.bash_profile" "$HOME/.bash_login" "$HOME/.profile"; do
  [ -f "$LF" ] || continue
  n=$(grep -cF "$LINE_TAG" "$LF" || true)
  [ "$n" -gt 0 ] || continue
  if [ "$APPLY" = 1 ]; then
    grep -vF "$LINE_TAG" "$LF" > "$LF.hbcad-tmp" && cat "$LF.hbcad-tmp" > "$LF" && rm -f "$LF.hbcad-tmp"
    echo "  removed $n tagged line(s) from $LF (edited in place, no copy kept)"
  else echo "  would remove $n tagged line(s) from $LF"; fi
  if grep -qE '^[[:space:]]*export[[:space:]]+SIM_VENV="\$HOME/simvenv"[[:space:]]*$' "$LF"; then
    keep "an untagged 'export SIM_VENV' line in $LF (older setup; delete it by hand if you want)"; fi
done

echo "Views kept from slow drawings (drawing/viewjobs.py makes them again when needed):"
V="${XDG_CACHE_HOME:-$HOME/.cache}/handbuilt-cad/views"; if [ -d "$V" ]; then remove_path "$V"; else echo "  none"; fi

echo "WSL link to this clone:"
for l in "$HOME/projects/handbuilt-cad"; do
  if [ -L "$l" ] && [ "$(readlink -f "$l")" = "$ROOT" ]; then remove_path "$l (the link only; the clone stays)"
  elif [ -L "$l" ]; then keep "$l (points somewhere else)"
  else echo "  none"; fi
done

echo "Never removed (outside software and your files):"
echo "  apt packages, Python, uv, Elmer, OpenFOAM, FreeCAD and any other program setup installed or checked for;"
echo "  this clone, local.toml, the models folder, the parts home, scans and sim run folders."
[ "$APPLY" = 1 ] || echo "Preview only. Run again with --apply to remove the items marked 'would remove'."
