# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: living-relation/project-thread-iqm8cz
Last_Verified_SHA: 7c6ec26
Updated: 2026-12-22 -- Claude (owner's plugin-problem handoff HB-1 to HB-7 + HB half of WS-7)

## Current Goal
- Objective: Make the drawing work follow the owner's rules: redlines only for proposals (light marks; overlay is --compare, agent-only), face compare before every issue (tools/checks/step_diff.py), hole table SIZE column, layout check on every part sheet, detail scale warning, rule 32 model picture, small fixes, plain one-item update line.
- Spec_Ref: none

## Active Blocker
- Status: NONE
- Detail: HB-7d (template change mid-set rule) waits on the owner's card V1; not in this PR.

## Next Single Step
- [NEXT] PC check on a real st185 part drawing, then merge when CI is green.

## Pointers
- Branch_States: none
- Backlog: BACKLOG.md
- Latest_ADR: 2026-12-22 Rules the drawing work did not follow, fixed in the plugin (DECISIONS.md)
