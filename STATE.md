# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: main
Last_Verified_SHA: 038e16b
Updated: 2026-12-18 -- Claude (part drawing rules 44-73 from the owner's drawing reviews: multi-sheet part drawings, named ordinates, hole tables, redline); also on main: Cursor copy refreshes itself from main

## Current Goal
- Objective: Keep the toolkit current and ship it as the handbuilt-cad plugin. Rules: CAD-RULES.md (CAD), CONTRIBUTING.md (plugin dev); decisions: DECISIONS.md; history: archives/. The plugin says when a PC's setup is behind (SETUP-ID, cad-doctor). The Cursor copy refreshes itself from main (sessionStart hook).
- Spec_Ref: none

## Active Blocker
- Status: NONE
- Detail: none

## Next Single Step
- [NEXT] Re-run setup and install-plugins once on each PC (PyMuPDF for the redline tool; Cursor gets the slash commands); then scan-to-parametric follow-ups from BACKLOG.md (freeform phase B) on their own branches.

## Pointers
- Branch_States: none
- Backlog: BACKLOG.md
- Latest_ADR: 2026-12-18 part drawings follow the owner's drawing reviews (DECISIONS.md)
- Kept_Branches: none
- Last_Cleanup: 2026-12-09 @ pending (deep clean PR)
