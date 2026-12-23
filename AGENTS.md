# Agent guide (Claude, Cursor and any other agent)

## Read first, before starting work or asking
Before starting work or asking the maintainer anything, read in order: (1) this repo's agent guide
(`AGENTS.md`), (2) its binding rules / decisions file if it has one, (3) the project's live state in
this repo: `STATE.md` and this branch's `STATE-<slug>.md` at the repo root, (4) the notes in the
shared store, `<Projects>\_claude\Claude Projects\Working Memory\memory\<project>\INDEX.md` (WSL:
that same folder under the Windows Projects root; preferences, machine facts, gotchas). If a rule or note already answers a question, act on
it and cite it - never ask the maintainer something the rules already answer.
Tiers (decision 2026-11-22): this repo holds the router `AGENTS.md`, SPEC, DECISIONS, rules, data and
live state (`STATE.md`, `STATE-<slug>.md` committed on its branch, `BACKLOG.md`, `archives/`); the
store folder holds notes only; `TASK.md` is the branch checklist at the worktree root, git-ignored.
At 80% context, run `state-closeout` (closeout mode); on-demand handoff: `state-closeout handoff`; no
`HANDOFF` or `handoffs/` files (`STATE-<slug>.md` is the handoff). A PR's last commit archives the
state file. Store unreachable (PC offline, cloud session): live state is still in the repo. Claude desktop online Memory is a
separate account-level list and is not this store.
Project memory: <Projects>\_claude\Claude Projects\Working Memory\memory\handbuilt-cad\INDEX.md

## Where things are (role table)
| Role | Location | Read when |
|---|---|---|
| Router | `AGENTS.md` (this file) | every session, first |
| Decisions (why) | `DECISIONS.md` | every session, and before changing behavior |
| Rules (how) | `.claude/rules/` (Cursor copies generated), `CONTRIBUTING.md` (working on this plugin), `CAD-RULES.md` and `drawing/DRAWING-RULES.md` (what the plugin gives projects) | before any edit or commit |
| SPEC (done criteria) | `pipelines/fairsolid/docs/SURFACE_FIT_PLAN.md` (Fairsolid pipeline only; the rest of the repo has none) | before changing Fairsolid |
| Data (values) | `cad-tools.lock.yaml` (tool pins) | before changing a pinned tool |
| Live state | `STATE.md` (trunk), `STATE-<slug>.md` (committed on its branch), `archives/` | every session; `archives/` only for history |
| Backlog | `BACKLOG.md` | picking the next task, or recording an after-merge step |
| Notes | store `handbuilt-cad/INDEX.md` (path above; preferences, machine facts, gotchas; no status) | before asking the maintainer anything |
| Automation registry | `automation.yml` | before adding or changing a script, hook or CI job |
| Branch checklist | `TASK.md` at the worktree root, git-ignored | while working the branch |
| Repo profile | `repo-profile.json` | when rerunning state-init |

## Working on this plugin
This repo is the handbuilt-cad plugin. How to change it (branches, setup, what never goes in git, checks before a PR,
uninstall) is in [`CONTRIBUTING.md`](CONTRIBUTING.md). What the plugin gives other projects is in `CAD-RULES.md`,
`skills/` and `hooks/`.
