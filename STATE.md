# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: main
Last_Verified_SHA: e9b9a7f
Updated: 2026-12-26 -- Claude (slots read the same on every part; the engineer picks the slot style, DRAWING-RULES 53, 53a)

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
- Latest_ADR: 2026-12-26 A slot reads the same on every part and the engineer may pick another way to size it; 2026-12-26 The Cursor copy of the plugin carries the app lock script; 2026-12-26 Engraved text is called out in full (DECISIONS.md)
- Kept_Branches: none
- Last_Cleanup: 2026-12-23 @ 6df327f (PR 179: stale install and wiki docs fixed; GitHub and both PCs: main only, no stray worktrees or stashes; PC leftovers listed on card P1)
