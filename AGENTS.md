# Agent guide (Claude, Cursor and any other agent)

## Read first
1. This file, then `DECISIONS.md` (what was decided and why) and `CONTRIBUTING.md` (how to change this plugin).
2. `STATE.md`, and your branch's `STATE-<slug>.md` if there is one: where the work stands.
3. If a file here already answers a question, act on it and name the file. Ask only what is still open.

This repo holds the CAD plugin only. No file, rule, check or hook of another plugin is copied in here
(DECISIONS 2026-12-24); `tests/test_no_shared_pieces.py` fails when one gets in.

## Where things are (role table)
| Role | Location | Read when |
|---|---|---|
| Router | `AGENTS.md` (this file) | every session, first |
| Decisions (why) | `DECISIONS.md` | every session, and before changing behavior |
| Rules (how) | `CONTRIBUTING.md` (working on this plugin), `CAD-RULES.md` and `drawing/DRAWING-RULES.md` (what the plugin gives projects; background by number in `docs/CAD-RULES-DETAILS.md` and `drawing/DRAWING-DETAILS.md`) | before any edit or commit |
| SPEC (done criteria) | `pipelines/fairsolid/docs/SURFACE_FIT_PLAN.md` (Fairsolid pipeline only; the rest of the repo has none) | before changing Fairsolid |
| Data (values) | `cad-tools.lock.yaml` (tool pins) | before changing a pinned tool |
| Live state | `STATE.md` (trunk), `STATE-<slug>.md` (committed on its branch), `archives/` | every session; `archives/` only for history |
| Goal and finish list | `GOAL.md` (the owner's words; only the owner changes them) | starting new work: say which finish line it serves |
| Backlog | `BACKLOG.md` | picking the next task, or recording an after-merge step |
| Automation registry | `automation.yml` | before adding or changing a script, hook or CI job (`tests/test_automation_list.py` checks it) |
| Branch checklist | `TASK.md` at the worktree root, git-ignored | while working the branch |
| Repo profile | `repo-profile.json` | branch mode and clean-up settings; only the owner changes the mode |

## Working on this plugin
This repo is the handbuilt-cad plugin. How to change it (branches, setup, what never goes in git, checks before a PR,
uninstall) is in [`CONTRIBUTING.md`](CONTRIBUTING.md). What the plugin gives other projects is in `CAD-RULES.md`,
`skills/` and `hooks/`.
