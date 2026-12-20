#!/usr/bin/env python3
"""Check every skills/*/SKILL.md against the Agent Skills spec (agentskills.io/specification) and this repo's rules.

Checks, per skill folder:
- the official validator (PyPI `skills-ref`, pinned 0.1.1): YAML header, name (matches the folder, lowercase,
  hyphens), description (non-empty, at most 1024 characters), only spec fields. Claude Code also reads `model`
  and `effort`, and this repo uses them, so those two are allowed too; any other unknown field fails;
- `allowed-tools`, if present, is one space-separated string (no commas between tools);
- the description says when to use the skill: it starts with "Use";
- the body (after the header) is at most 500 lines and about 5000 tokens (estimated as characters / 4);
- every markdown link to a file points at a file that exists, relative to the skill folder;
- no bare path into a top-level folder of this repo (tools/, drawing/, scripts/, hooks/, templates/,
  pipelines/, docs/, sim/, tests/): a bare path is read as relative to the skill folder, which is wrong here.
  Write $CAD_HOME/<path> for a file of the CAD toolkit that setup made (tools, rules, docs), and
  ${CLAUDE_PLUGIN_ROOT}/<path> for a plugin file used before setup (setup.ps1, setup.sh, scripts/doctor.py);
- evals/trigger_queries.json and evals/evals.json, when present, have the right shape.

    python scripts/check_skills.py            # every skill in this repo
    python scripts/check_skills.py skills/cad-doctor skills/cad-setup

Exit 0 when every skill passes, 1 when any check fails, 2 when skills-ref is not installed.
Install the checker's one dependency with: python -m pip install skills-ref==0.1.1
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_CODE_FIELDS = {"model", "effort"}  # Claude Code skill fields this repo uses; the spec does not list them
MAX_LINES = 500
MAX_TOKENS = 5000
TOP_FOLDERS = ("tools", "drawing", "scripts", "hooks", "templates", "pipelines", "docs", "sim", "tests")
BARE_PATH = re.compile(r"(?<![\w$}/\\.~-])(?:%s)[/\\][\w.<*-]" % "|".join(TOP_FOLDERS))
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _split(text: str) -> tuple[str, str]:
    """(header, body) of a SKILL.md; body is everything after the closing ---."""
    parts = text.split("---", 2)
    return (parts[1], parts[2]) if text.startswith("---") and len(parts) == 3 else ("", text)


def _commas_outside_parens(value: str) -> bool:
    depth = 0
    for ch in value:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            return True
    return False


def check_frontmatter(skill: Path, meta: dict) -> list[str]:
    from skills_ref.validator import validate_metadata

    errors = validate_metadata({k: v for k, v in meta.items() if k not in CLAUDE_CODE_FIELDS}, skill)
    tools = meta.get("allowed-tools")
    if tools is not None and (not isinstance(tools, str) or _commas_outside_parens(tools)):
        errors.append("allowed-tools must be one space-separated string, e.g. 'Read Bash(git:*)', not a list "
                      "or comma-separated")
    desc = meta.get("description")
    if isinstance(desc, str) and not desc.strip().startswith("Use"):
        errors.append("description must say when to use the skill and start with 'Use' (e.g. 'Use when ...')")
    return errors


def check_body(skill: Path, body: str, first_line: int = 1) -> list[str]:
    """Body checks; first_line is the file line number where the body starts, for the messages."""
    errors = []
    lines = body.strip("\n").splitlines()
    first_line += len(body) - len(body.lstrip("\n")) - (1 if body.startswith("\n") else 0)
    tokens = len(body.strip()) // 4
    if len(lines) > MAX_LINES:
        errors.append(f"body is {len(lines)} lines; keep it at most {MAX_LINES} (move detail to a side file)")
    if tokens > MAX_TOKENS:
        errors.append(f"body is about {tokens} tokens (characters / 4); keep it at most {MAX_TOKENS} "
                      "(move detail to a side file)")
    for n, line in enumerate(lines, first_line):
        for target in LINK.findall(line):
            if re.match(r"[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#") or "$" in target:
                continue
            path = target.split("#", 1)[0]
            if path and not (skill / path).exists():
                errors.append(f"SKILL.md line {n}: link to '{target}', which does not exist in the skill folder")
        for m in BARE_PATH.finditer(line):
            frag = re.split(r"[\s`'\"(),;]", line[m.start():])[0].rstrip(".:")
            errors.append(f"SKILL.md line {n}: bare path '{frag}' reads as inside the skill folder; write "
                          "$CAD_HOME/... (CAD toolkit file) or ${CLAUDE_PLUGIN_ROOT}/... (plugin file used before setup)")
    return errors


def check_trigger_queries(path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"{path.name}: not valid JSON ({e})"]
    if not isinstance(data, list) or not data:
        return [f"{path.name}: must be a non-empty list of {{\"query\": str, \"should_trigger\": bool}}"]
    errors = []
    for i, item in enumerate(data):
        if (not isinstance(item, dict) or set(item) != {"query", "should_trigger"}
                or not isinstance(item["query"], str) or not item["query"].strip()
                or not isinstance(item["should_trigger"], bool)):
            errors.append(f"{path.name}[{i}]: needs exactly a non-empty 'query' string and a 'should_trigger' bool")
    flags = [item.get("should_trigger") for item in data if isinstance(item, dict)]
    if True not in flags or False not in flags:
        errors.append(f"{path.name}: needs queries that should trigger and queries that should not")
    return errors


def check_evals(skill: Path, path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"{path.name}: not valid JSON ({e})"]
    if not isinstance(data, dict) or data.get("skill_name") != skill.name or not isinstance(data.get("evals"), list):
        return [f"{path.name}: must be {{\"skill_name\": \"{skill.name}\", \"evals\": [...]}}"]
    errors, ids = [], set()
    for i, case in enumerate(data["evals"]):
        where = f"{path.name} evals[{i}]"
        if not isinstance(case, dict):
            errors.append(f"{where}: must be an object")
            continue
        if not isinstance(case.get("id"), int) or case["id"] in ids:
            errors.append(f"{where}: needs a unique integer 'id'")
        ids.add(case.get("id"))
        for key in ("prompt", "expected_output"):
            if not isinstance(case.get(key), str) or not case[key].strip():
                errors.append(f"{where}: needs a non-empty '{key}' string")
        for key in ("files", "assertions"):
            if key in case and (not isinstance(case[key], list) or not all(isinstance(s, str) and s for s in case[key])):
                errors.append(f"{where}: '{key}' must be a list of strings")
        for f in case.get("files") or []:
            if isinstance(f, str) and not (skill / f).exists():
                errors.append(f"{where}: file '{f}' does not exist in the skill folder")
        unknown = set(case) - {"id", "prompt", "expected_output", "files", "assertions"}
        if unknown:
            errors.append(f"{where}: unknown keys {sorted(unknown)}")
    if not data["evals"]:
        errors.append(f"{path.name}: 'evals' is empty")
    return errors


def check_skill(skill: Path) -> list[str]:
    from skills_ref.errors import ParseError
    from skills_ref.parser import parse_frontmatter

    md = skill / "SKILL.md"
    if not md.is_file():
        return ["missing SKILL.md"]
    text = md.read_text(encoding="utf-8")
    try:
        meta, _ = parse_frontmatter(text)
    except ParseError as e:
        return [f"{e} (a description with ': ' in it needs a '>-' block or quotes)"]
    header, body = _split(text)
    errors = check_frontmatter(skill, meta) + check_body(skill, body, header.count("\n") + 2)
    evals = skill / "evals"
    if (evals / "trigger_queries.json").is_file():
        errors += check_trigger_queries(evals / "trigger_queries.json")
    if (evals / "evals.json").is_file():
        errors += check_evals(skill, evals / "evals.json")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Body size: lines are counted after the header; tokens are estimated as characters / 4. "
               "Needs skills-ref==0.1.1 (python -m pip install skills-ref==0.1.1).",
    )
    ap.add_argument("skills", nargs="*", type=Path, help="skill folders to check (default: every skills/*/)")
    args = ap.parse_args(argv)
    try:
        import skills_ref.validator  # noqa: F401
    except ImportError:
        print("skills-ref is not installed: python -m pip install skills-ref==0.1.1", file=sys.stderr)
        return 2
    skills = args.skills or sorted(p.parent for p in (ROOT / "skills").glob("*/SKILL.md"))
    failed = 0
    for skill in skills:
        skill = skill.resolve()
        errors = check_skill(skill)
        if errors:
            failed += 1
            print(f"FAIL {skill.name}")
            for e in errors:
                print(f"  - {e}")
        else:
            print(f"OK   {skill.name}")
    print(f"{len(skills) - failed} of {len(skills)} skills pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
