# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: living-relation/project-thread-162u9o
Last_Verified_SHA: 7c6ec26
Updated: 2026-12-22 -- Claude (custom-pdm plugin problem: rev triangles, hidden lines, blank company)

## Current Goal
- Objective: Fix three drawing engine faults seen on custom-pdm CPDM-ENC-100-F1: revision triangles inside the BOM table, an HLR hidden edge drawn as visible where it lines up with a nearer visible edge, and no way to ask for a blank company box.
- Spec_Ref: none

## Active Blocker
- Status: NONE
- Detail: none

## Next Single Step
- [NEXT] PC check on DansPC: rebuild the v2c F1 enclosure and re-draw it with this branch; confirm item 13 triangles beside their row and no line under the 5th lid slot in the sheet 2 top view.

## Pointers
- Branch_States: none
- Backlog: BACKLOG.md
- Latest_ADR: 2026-12-22 One tolerance block per part type, in one table (DECISIONS.md)
