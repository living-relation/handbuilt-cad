# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: main
Last_Verified_SHA: 75e1b6c
Updated: 2026-12-26 -- Claude (a part made two ways has one set of tolerances, the looser of the two; no MACHINED column, no MACH mark)

## Current Goal
- Objective: Keep the toolkit current and ship it as the handbuilt-cad plugin. Rules: CAD-RULES.md, drawing/DRAWING-RULES.md, CONTRIBUTING.md; decisions: DECISIONS.md; history: CHANGELOG.md; what the toolkit does today: archives/STATE-goal-detail-20261222.md.
- Spec_Ref: none

## Active Blocker
- Status: NONE
- Detail: none

## Next Single Step
- [NEXT] Avoid leader crossings: longer leaders first, then call the item out in a view with more room (DRAWING-RULES 27a).
- [NEXT] Only the model gives a part's material (SR Tools list A6), once the owner answers Z2 (BACKLOG).

## Pointers
- Branch_States: none
- Backlog: BACKLOG.md
- Latest_ADR: 2026-12-26 A part made by more than one process has one set of tolerances again; 2026-12-26 A crossed leader is a warning and never a blocker; 2026-12-26 A PR that changes how a sample drawing comes out needs the owner's own words (DECISIONS.md)
- Kept_Branches: none
- Last_Cleanup: 2026-12-23 @ 6df327f (PR 179: stale install and wiki docs fixed; GitHub and both PCs: main only, no stray worktrees or stashes; PC leftovers listed on card P1)
