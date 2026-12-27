# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: main
Last_Verified_SHA: c6a59eb
Updated: 2026-12-26 -- Claude (screws of one BOM row may go in at two install steps, DRAWING-RULES 31a)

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
- Latest_ADR: 2026-12-26 The install step check counts the copies of a BOM row, not only its item number; 2026-12-26 THRU means all the way through and a hole is called out only where it is seen; 2026-12-26 The Cursor copy of the plugin carries the app lock script (DECISIONS.md)
- Kept_Branches: none
- Last_Cleanup: 2026-12-23 @ 6df327f (PR 179: stale install and wiki docs fixed; GitHub and both PCs: main only, no stray worktrees or stashes; PC leftovers listed on card P1)
