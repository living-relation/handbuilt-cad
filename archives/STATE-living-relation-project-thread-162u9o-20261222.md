# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: living-relation/project-thread-162u9o
Last_Verified_SHA: ec28bfc
Updated: 2026-12-22 -- Claude (custom-pdm plugin problem: rev triangles, hidden lines, blank company)

## Current Goal
- Objective: Fix three drawing engine faults seen on custom-pdm CPDM-ENC-100-F1: revision triangles inside the BOM table, an HLR hidden edge drawn as visible where it lines up with a nearer visible edge, and no way to ask for a blank company box. Done; DansPC check passed (F1 rebuilt and redrawn: triangles beside their rows, no false line under the lid slot, company box blank, checks ok).
- Spec_Ref: none

## Active Blocker
- Status: NONE
- Detail: none

## Next Single Step
- [NEXT] After merge: roll HB out to both PCs; custom-pdm can switch its spec from company=" " to company=False in its own repo.

## Pointers
- Branch_States: none
- Backlog: BACKLOG.md
- Latest_ADR: 2026-12-22 One tolerance block per part type, in one table (DECISIONS.md)
