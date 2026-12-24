#!/usr/bin/env python3
"""Trigger eval: does Claude pick a skill for the queries in skills/<name>/evals/trigger_queries.json?

Manual, not CI: it needs the Claude Code CLI signed in, and every run costs model calls.

For each query it runs `claude -p <query>` N times (default 3) with this plugin loaded (--plugin-dir <repo>),
reads the event stream (--output-format stream-json --verbose; plain json gives only the final result, with no
tool calls) and counts a run as triggered when Claude calls the Skill tool for this skill (handbuilt-cad:<name>)
or reads its SKILL.md. The trigger rate is triggered runs / runs. A should_trigger query passes at a rate of at
least --threshold (default 0.5); a should-not query passes below it.

Runs are kept short and harmless: --max-turns 2, the Skill tool only, no MCP servers or connectors
(--strict-mcp-config), no saved session, started in an empty folder. With connectors a query like "file this
revision" could act for real; with file tools a run spends its turns looking for "this bracket" on the PC before it
picks a skill, which reads as a miss. On the CLI's default model a run costs far more than on a small one: screen
with --model haiku first.

    python scripts/skill_trigger_eval.py cad-doctor                  # every query, 3 runs each
    python scripts/skill_trigger_eval.py cad-setup --runs 5 --split train
    python scripts/skill_trigger_eval.py --split validation --json out.json   # every skill with queries

--split train / validation takes a fixed, seeded part of each skill's queries (--train-fraction, default 0.6,
same share of should and should-not queries in each part): tune a description on train, then check it once on
validation so the wording is not fitted to the test queries. Exit 0 when every query passes, 1 when any fails,
2 when the CLI cannot run (not signed in, missing, timed out).
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "handbuilt-cad"
ONLY_TOOLS = "Skill"   # an allow list: a run can pick a skill, and nothing else


def load_queries(skill: str) -> list[dict]:
    path = ROOT / "skills" / skill / "evals" / "trigger_queries.json"
    return json.loads(path.read_text(encoding="utf-8"))


def split(queries: list[dict], part: str, fraction: float, seed: int) -> list[dict]:
    """A fixed train or validation part, the same share of should and should-not queries in each."""
    if part == "all":
        return queries
    picked = []
    for flag in (True, False):
        group = [q for q in queries if q["should_trigger"] is flag]
        random.Random(f"{seed}-{flag}").shuffle(group)
        cut = round(len(group) * fraction)
        picked += group[:cut] if part == "train" else group[cut:]
    return picked


def triggered(events: list[dict], skill: str) -> bool:
    """True when an assistant message calls the Skill tool for this skill or reads its SKILL.md."""
    for ev in events:
        msg = ev.get("message") if isinstance(ev, dict) else None
        for block in (msg or {}).get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            args = block.get("input") or {}
            if block.get("name") == "Skill" and str(args.get("skill", "")).split(":")[-1] == skill:
                return True
            if block.get("name") == "Read" and str(args.get("file_path", "")).replace("\\", "/").endswith(
                    f"skills/{skill}/SKILL.md"):
                return True
    return False


def run_once(claude: str, query: str, skill: str, timeout: int, model: str | None) -> bool:
    cmd = [claude, "-p", query, "--output-format", "stream-json", "--verbose", "--max-turns", "2",
           "--plugin-dir", str(ROOT), "--no-session-persistence", "--strict-mcp-config", "--tools", ONLY_TOOLS]
    if model:
        cmd += ["--model", model]
    with tempfile.TemporaryDirectory(prefix="trigger-eval-", ignore_cleanup_errors=True) as empty:
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                             cwd=empty, stdin=subprocess.DEVNULL, check=False)
    events = []
    for line in (out.stdout or "").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    if not events:
        raise RuntimeError(f"claude printed no events (exit {out.returncode}): {out.stderr.strip()[:300]}")
    for ev in events:
        if ev.get("type") == "result" and ev.get("is_error"):
            if ev.get("subtype") == "error_max_turns" or "max_turns" in str(ev.get("terminal_reason") or ""):
                continue  # the turn cap is on purpose: the skill choice is made in the first turn
            raise RuntimeError(f"claude run failed: {str(ev.get('result') or ev.get('terminal_reason'))[:300]}")
    return triggered(events, skill)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("skills", nargs="*", help="skill names (default: every skill with evals/trigger_queries.json)")
    ap.add_argument("--runs", type=int, default=3, help="runs per query (default 3)")
    ap.add_argument("--threshold", type=float, default=0.5, help="trigger rate that counts as triggered (default 0.5)")
    ap.add_argument("--split", choices=["all", "train", "validation"], default="all")
    ap.add_argument("--train-fraction", type=float, default=0.6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--model", help="model for the runs (default: the CLI's own)")
    ap.add_argument("--timeout", type=int, default=180, help="seconds per run (default 180)")
    ap.add_argument("--claude", default=shutil.which("claude") or "claude", help="path to the claude CLI")
    ap.add_argument("--json", type=Path, help="also write the results to this file")
    a = ap.parse_args(argv)

    skills = a.skills or sorted(p.parent.parent.name for p in (ROOT / "skills").glob("*/evals/trigger_queries.json"))
    results, failed = [], 0
    for skill in skills:
        queries = split(load_queries(skill), a.split, a.train_fraction, a.seed)
        print(f"== {skill} ({len(queries)} queries, {a.split}, {a.runs} runs each)")
        for q in queries:
            try:
                hits = sum(run_once(a.claude, q["query"], skill, a.timeout, a.model) for _ in range(a.runs))
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                print(f"STOP: {e}", file=sys.stderr)
                return 2
            rate = hits / a.runs
            ok = (rate >= a.threshold) == q["should_trigger"]
            failed += not ok
            want = "should" if q["should_trigger"] else "should not"
            print(f"  {'PASS' if ok else 'FAIL'} {rate:4.0%} ({want} trigger) {q['query']}")
            results.append({"skill": skill, **q, "trigger_rate": rate, "pass": ok})
    print(f"{len(results) - failed} of {len(results)} queries pass")
    if a.json:
        a.json.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
