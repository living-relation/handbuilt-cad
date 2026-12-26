#!/bin/sh
# Runs drawing_ready.py only when the call is about a drawing, so every other command costs next to nothing.
here=$(dirname "$0")
in=$(cat)
case "$in" in
  *"DRAWING READY: "* | *"DRAWING NOT READY: "* | *.pdf* | *.PDF* | *'"Stop"'*)
    printf '%s' "$in" | sh "$here/run-py.sh" "$here/drawing_ready.py" 2>/dev/null ;;
esac
exit 0
