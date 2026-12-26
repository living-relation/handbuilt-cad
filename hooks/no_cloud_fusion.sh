#!/bin/sh
# PreToolUse hook on start_fusion and invoke_fusion (CAD-RULES 35): always refuses. A cloud Fusion session overwrote the
# owner's Fusion settings (2026-12-23). No Python and no switch on purpose: it can't fail open and an agent can't turn it
# off. It is lifted by a change to this repo, on the owner's word.
cat <<'JSON'
{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"No cloud Fusion (handbuilt-cad CAD-RULES 35). A Fusion session in the cloud saves a nearly empty settings file to the user's account, and the user's own Fusion settings are gone the next time Fusion starts on their PC. Do not look for another way to start it. Use Fusion on the user's work PC instead (take its app lock first), or build the part with build123d. Only the user can lift this, by asking for it to be changed in the handbuilt-cad plugin."}}
JSON
