# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: main
Last_Verified_SHA: c648718
Updated: 2026-12-26 -- Claude (counts cover only what a view shows; a through hole stepped on a far face is sized from the face shown, ending in FAR SIDE; thin wall between facing holes gets a section and detail; DRAWING-RULES 21b 21d 21e 54)

## Current Goal
- Objective: Keep the toolkit current and ship it as the handbuilt-cad plugin. Rules: CAD-RULES.md, drawing/DRAWING-RULES.md, CONTRIBUTING.md; decisions: DECISIONS.md; history: CHANGELOG.md; what the toolkit does today: archives/STATE-goal-detail-20261222.md.
- Spec_Ref: none

## Active Blocker
- Status: NONE
- Detail: none

## Next Single Step
- [NEXT] The owner's answer to Z3 as its own small PR: outside a PDM system no drawing is required; anything filed into one needs a drawing for every made part (CAD-RULES 26, DRAWING-RULES 40).

## Pointers
- Branch_States: none
- Backlog: BACKLOG.md
- Latest_ADR: 2026-12-26 A through hole stepped on a face the sheet does not show is sized from the face shown; 2026-12-26 A count on a radius or chamfer or section covers only what its own view shows; 2026-12-26 A part's material is the model's own and a person may type over it (DECISIONS.md)
- Kept_Branches: none
- Last_Cleanup: 2026-12-23 @ 6df327f (PR 179: stale install and wiki docs fixed; GitHub and both PCs: main only, no stray worktrees or stashes; PC leftovers listed on card P1)
