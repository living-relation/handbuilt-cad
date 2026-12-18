# STATE (max 30 lines, overwrite only)
Repo: handbuilt-cad
Branch: claude/project-thread-98hjna
Last_Verified_SHA: 038e16b
Updated: 2026-12-18 -- Claude (no-clone PC setup, every part optional, small-PC block)

## Current Goal
- Objective: PC setup runs from the plugin copy or a download into the package home (no clone), every part optional, claude.ai sync the only plugin channel, setup refuses a do-not-install PC or a small disk.
- Spec_Ref: DECISIONS.md 2026-12-18 (PC setup needs no clone, one plugin channel)

## Active Blocker
- Status: NONE
- Detail: none

## Next Single Step
- [NEXT] PC check on a Windows PC: setup.ps1 -WhatIf from the synced plugin copy, a real run with chosen parts (package home, WSL link), the handbuilt-cad setup shortcut, retire-cli-copy on both Claude configs; do-not-install marker on the small laptop; then merge.

## Pointers
- Branch_States: none
- Backlog: BACKLOG.md
- Latest_ADR: 2026-12-18 PC setup needs no clone (DECISIONS.md)
- Kept_Branches: none
- Last_Cleanup: 2026-12-09 @ pending (deep clean PR)
