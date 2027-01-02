---
name: toolkit-patch-handoff
description: >-
  Use when the user asks you to improve a shared CAD toolkit repo: edit and
  test only in a separate clone on the user's machine, never commit from the
  worker, hand the reviewer a patch and report.
---
Use this whenever an agent improves tools, docs or scripts in a shared CAD toolkit repo (or the same pattern for another shared repo). All work runs on the user's machine (e.g. in WSL), never on the agent's own computer; if that machine is offline, stop and tell the user. Follow the repo's own rules (AGENTS.md, hooks, CI) throughout; they win over this skill. Hand the reviewer a clean patch plus report; the reviewer pushes a branch and opens a PR, and never commits to main.

**Problems found in the handbuilt-cad plugin itself** while using it in another repo follow CAD-RULES.md "Problems with the handbuilt-cad plugin: report, don't fix": the reviewer is the "HB and WS Plugins" project, never you or another agent in that repo. Stop after step 7, put the plugin-problem block from that rule in your reply (with the scratch folder path if you made a patch), and skip steps 8 and 9. A patch is optional there; the block alone is enough.

## Steps
1. **Separate clone only.** Work in a disposable clone of its own, beside the live ones: `<projects folder>\active\<repo>-<task>`. On the user's PCs a clone goes nowhere else: not the temp folder, `_scratch`, a hidden folder or the WSL home (DECISIONS.md, 2027-01-02). WSL reaches it under `/mnt/c/`. Never edit the user's or another agent's working copy of the repo.
2. **Confirm clean start.** `git status` clean; note the base commit SHA (origin/main). Confirm the live checkouts are still clean and on the expected SHA before you finish.
3. **Small scope.** Touch only the files the task names (tool plus its How-To-Use doc when docs are needed).
4. **Patch, don't commit.** Produce a patch that applies cleanly to the base SHA. No commits and no pushes from the worker.
5. **Test.** Run the repo's full tests and smoke checks plus any task-specific cases, using the repo's own environment (`[python] cad_py` in its `local.toml`, or the venv its setup builds). Capture a short log.
6. **Secrets/path scan.** Grep the diff for home and user paths, cloud-drive paths, personal names, emails, tokens and passwords before handoff. Paths belong in `local.toml`, never in tracked files.
7. **Handoff pack.** Put it in `<scratch_dir>/<task>/` (`scratch_dir` in `local.toml`; plain files, never a clone): `REPORT.md` (what/why/results/limitations), patch + diffstat, test log, and any sheets. Give the reviewer its path, the base SHA, and confirm the live checkouts are untouched.
8. **Reviewer opens a PR.** The reviewer re-reads the report, applies the patch in its own clean clone on a new branch, commits only that change (hooks run normally, never `--no-verify`), pushes the branch and opens a PR. Never commit to main, never force-push.
9. **After merge.** Whoever merged pulls this machine's one clone with `git pull --ff-only` (on Windows + WSL that is the Windows clone; WSL uses it through its link), and stops if it is dirty or diverged.
10. **Cleanup.** After the PR is merged, the agent deletes its own separate clone, handoff pack and temp files without asking. Never anything it did not make. Before the merge, leave it in place.

## Notes
- CAD models stay out of the toolkit repo, apart from small samples when needed.
- Frozen dependencies are not part of this workflow: a project that pins its own environment or run outputs keeps them until the user says otherwise. Never change or repoint them from a toolkit patch.
- Outside services (e.g. a CAD app's MCP server, a harness-design MCP) are outside dependencies; reference them, never vendor them into the repo.
- If a pause or stop cuts a push mid-flight, re-check what was lost before retrying.
