# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: main
Last_Verified_SHA: dc8d7e3
Updated: 2026-12-22 -- Claude (no false countersinks; cut-only block only for plain cut notes)

## Current Goal
- Objective: Keep the toolkit current and ship it as the handbuilt-cad plugin. Rules: CAD-RULES.md (CAD), CONTRIBUTING.md (plugin dev); decisions: DECISIONS.md; history: archives/. The plugin says when a PC's setup is behind (SETUP-ID, cad-doctor). The Cursor copy refreshes itself from main (sessionStart hook). PC setup needs no clone: setup.ps1 runs from the plugin copy (cad-setup skill, handbuilt-cad setup shortcut, INSTALL.md one-liner) into %LOCALAPPDATA%\handbuilt-cad\package, every part optional; a clone PC keeps its clone; it refuses a PC with the do-not-install file or a first setup under 20 GB free. Part cleanup removes the extra command-line plugin copies in Windows and inside WSL. Every plugin update is announced in the chat (one line: HB updated from <old> to <new>); agents never ask the owner to edit a repo file. Every skill follows the Agent Skills spec (scripts/check_skills.py in plugin-validate CI): paths as $CAD_HOME/... or ${CLAUDE_PLUGIN_ROOT}/..., Gotchas sections, trigger and output evals for six skills (scripts/skill_trigger_eval.py, manual). The release check warns on a third model version until the prune and fails four or more; the plugin is MIT licensed. The drawing engine makes sheet metal parts (gauge and material read from the model, hot rolled steel default, bend tables for six materials, MATERIAL stock line, tolerances by cut method, FLAT PATTERN sheet with bend table; bend angles from the model; a user model that fails the checks is flagged, then drawn as a marked draft or an as-modeled override on request) and weldments (ISO 2553 system B welds, cut list, optional weld table W1..., ISO 13920-BF) per DRAWING-RULES 74-97 and 99; generated notes take the user's typed additions and edits (DRAWING-RULES 100). Sheets 2 and later carry one thin continuation strip in place of the full title block (DRAWING-RULES 98). HB's drawing rules are the one template (SR Drawing syncs from merged changes): units from the model (blank and a warning when unreadable), company row (logo or name), DESCRIPTION, five view display modes per view with tangent edges dashed, BOM MFR P/N, note flag pentagons, first angle on request (parts, assemblies, weldments), sparkCAD approval date as the release record, small center-mark crosses inside each circle, tolerance blocks by part type from one table (DRAWING-RULES 58; printed parts found from the process note's words, ISO 2768-c in mm or inches; a cut note that also machines or names a tube gets the machined block), assembly size views on the first BOM sheet on request, revision triangles kept out of every table (beside their BOM row), visible lines under a nearer face dropped after hidden-line removal, a blank company box with company False (DRAWING-RULES 12a, 13c, 14, 15, 33, 43, 46, 101, 102). A redline is only a light markup of a PROPOSED change (redline.py; --compare is the agent's own overlay check); after a change the owner gets the new PDF only. Before every issue the STEP is compared face by face with the last filed one (tools/checks/step_diff.py, CAD-RULES 2). Hole tables carry a SIZE column; only an inward-facing cone is a countersink (an outside chamfer on a boss is not); every part sheet gets the layout check (the fuse box drawings FB-101, 103, 108 and 114 now fail it until that project fixes its specs); detail scale changes are reported; approved drawings keep their template until the next issue (DRAWING-RULES 7a). A PC setup that is behind is re-run at once with the parts chosen last time, no questions (never a first install from a notice). Fastener BOM rows must carry SR Fasteners smart part numbers (SSH-M3-0.5 x 12 ZN); a hand-typed one stops the assembly drawing (DRAWING-RULES 104).
- Spec_Ref: none

## Active Blocker
- Status: NONE
- Detail: none

## Next Single Step
- [NEXT] Re-run setup once on each PC (clone PCs: pull, then the clone's setup.ps1; PyMuPDF for the redline tool), with part cleanup to remove the extra command-line plugin copies; put the do-not-install file on the small laptop; then scan-to-parametric follow-ups from BACKLOG.md (freeform phase B) on their own branches.

## Pointers
- Branch_States: none
- Backlog: BACKLOG.md
- Latest_ADR: 2026-12-22 Fastener BOM rows carry SR Fasteners smart part numbers (DECISIONS.md)
- Kept_Branches: none
- Last_Cleanup: 2026-12-09 @ 100061b (deep clean, PR 118)
