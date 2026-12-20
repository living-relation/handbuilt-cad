# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: claude/project-thread-we0kps
Last_Verified_SHA: none
Updated: 2026-12-20 -- Claude (skills follow the Agent Skills spec)

## Current Goal
- Objective: every skill passes the Agent Skills spec check (scripts/check_skills.py in plugin-validate CI), one path style ($CAD_HOME / ${CLAUDE_PLUGIN_ROOT}), Gotchas, user-word descriptions, trigger and output evals for six skills.
- Spec_Ref: DECISIONS.md 2026-12-20 skills spec line

## Active Blocker
- Status: NONE
- Detail: none

## Next Single Step
- [NEXT] Coordinator reviews the branch, pushes it and opens the PR (not pushed by the worker); CI then runs the skills check with skills-ref 0.1.1.

## Pointers
- Backlog: BACKLOG.md (2026-12-20 lines: publish-to-models prune order, trigger eval run, unverified gotchas, README install warning)
- Latest_ADR: 2026-12-20 Skills follow the Agent Skills spec (DECISIONS.md)
