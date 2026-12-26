#!/usr/bin/env python3
"""Keep the rule lists short, in one place and held by a check (the owner, 2026-12-26: "we need to go through and make sure
that the rules aren't so long that I keep repeating", "we should probably convert a lot of them into hooks or scripts rather
than just words").

Two lists: drawing/DRAWING-RULES.md (numbered, 13a and so on) and CAD-RULES.md "CAD and drawing rules". Each has a details
file with the same numbers. A list fails when

- a rule has no tag, or a tag names a test file, a gate key or a kind that does not exist;
- a gate key (drawing/gate.py) belongs to a rule that does not name it, so a check always has its rule;
- a rule is longer than MAX_RULE characters, its tags not counted (a rule may have up to MAX_POINTS points under it);
- a number is there twice, or is in the list and not in the details file, or the other way round;
- a rule points at a rule that does not exist;
- a skill in SKILLS says never, always or must with no rule number on that line (a rule only a skill has).

    python scripts/rule_list_check.py            # exit 1 when anything is wrong
    python scripts/rule_list_check.py --table    # every rule and what holds it, as a Markdown table
    python scripts/rule_list_check.py --look     # only what a person or an agent must look at

Standard library only.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_RULE, MAX_POINTS = 460, 6
RULE = re.compile(r"^(\d+[a-z]?)\. \*\*(.+?)\*\*")
TAG = re.compile(r"\[([a-z]+)(?:: ([^\]]*))?\](?!\()")
TESTED, KINDS = ("build", "release", "hook"), ("gate", "build", "release", "hook", "look", "person")
SKILLS = ("skills/cad-drawing/SKILL.md",)
SKILL_FREE = ("## Where it runs",)          # about the PC and its folders, no drawing rule
ORDER = re.compile(r"\b(never|always|must)\b", re.I)
CITES = re.compile(r"\b(?:rules?|RULES) \d|\(\d+[a-z]?[,)]")
LISTS = {
    "DRAWING-RULES": ("drawing/DRAWING-RULES.md", "drawing/DRAWING-DETAILS.md", None),
    "CAD-RULES": ("CAD-RULES.md", "docs/CAD-RULES-DETAILS.md", "## CAD and drawing rules"),
}


def section(text: str, head: str | None) -> str:
    return text if head is None else text.split(head, 1)[1].split("\n## ", 1)[0]


def rules(text: str, head: str | None = None) -> list[dict]:
    """[{n, title, text, points, tags: [(kind, name)]}] in file order; a rule runs to the next rule, heading or blank line."""
    out: list[dict] = []
    cur = None
    for line in section(text, head).splitlines():
        m = RULE.match(line)
        if m:
            cur = dict(n=m[1], title=m[2].rstrip(".:,;"), text=line, points=[])
            out.append(cur)
        elif cur and line.startswith("    - "):
            cur["points"].append(line.strip())
        elif not line.strip() or line.startswith("#"):
            cur = None
        elif cur:
            cur["text"] += " " + line.strip()
    for r in out:
        whole = " ".join([r["text"], *r["points"]])
        r["tags"] = [(k, name.strip()) for k, names in TAG.findall(whole) for name in (names.split(",") if names else [""])]
    return out


def gate_keys(root: Path = ROOT) -> dict[str, str]:
    """{key: rule number} of every open item the gate can give."""
    sys.path.insert(0, str(root / "drawing"))
    import gate
    keys = {k: v[0] for t in (gate.GATED, gate.SHEET_METAL) for k, v in t.items()}
    code = (root / "drawing" / "gate.py").read_text(encoding="utf-8")
    keys.update({k: n for n, k in re.findall(r"\badd\('(\w+)', '(\w+)'", code)})
    keys.update({k: n for n, k in re.findall(r"rule='(\w+)', key='(\w+)'", code)})
    return keys


def check_list(name: str, text: str, details: str, head: str | None, known: dict[str, set[str]], keys: dict[str, str], tests: set[str]) -> list[str]:
    bad = []
    rs = rules(text, head)
    nums = [r["n"] for r in rs]
    bad += [f"{name} {n}: the number is there twice" for n in sorted({n for n in nums if nums.count(n) > 1})]
    more = set(re.findall(r"^(\d+[a-z]?)\. ", details, re.M))
    bad += [f"{name} {n}: in the list, not in its details file" for n in nums if n not in more]
    bad += [f"{name} {n}: in the details file, not in the list" for n in sorted(more - set(nums))]
    for r in rs:
        who = f"{name} {r['n']}"
        if not r["tags"]:
            bad.append(f"{who}: nothing says what holds this rule; add a check, or [look] / [person]")
        for kind, what in r["tags"]:
            if kind not in KINDS or (kind in ("look", "person")) == bool(what):
                bad.append(f"{who}: tag [{kind}{': ' + what if what else ''}] is not one of the kinds at the top of the file")
            elif kind == "gate" and what not in keys:
                bad.append(f"{who}: drawing/gate.py has no key {what}")
            elif kind in TESTED and what not in tests:
                bad.append(f"{who}: no test file tests/{what}.py")
        for part in [r["text"], *r["points"]]:
            size = len(TAG.sub("", part).strip())
            if size > MAX_RULE:
                bad.append(f"{who}: {size} characters, {MAX_RULE} at most; move the history and numbers to the details file")
        if len(r["points"]) > MAX_POINTS:
            bad.append(f"{who}: {len(r['points'])} points, {MAX_POINTS} at most")
        plain = TAG.sub("", " ".join([r["text"], *r["points"]]))
        for where, refs in re.findall(r"(CAD-RULES|DRAWING-RULES|\b[Ss]ee) (\d+[a-z]?(?:(?:, | and |-)\d+[a-z]?)*)", plain):
            other = name if where.lower() == "see" else where
            bad += [f"{who}: points at {other} {n}, which does not exist" for n in re.findall(r"\d+[a-z]?", refs) if n not in known[other]]
    return bad


def skill_orders(text: str) -> list[str]:
    """lines of a skill that give an order with no rule number: such a rule is seen by no checker and by no copy of the lists."""
    out, head = [], ""
    for line in text.split("---", 2)[-1].splitlines():
        head = line if line.startswith("## ") else head
        if head not in SKILL_FREE and ORDER.search(line) and not CITES.search(line):
            out.append(line.strip()[:90])
    return out


def check(root: Path = ROOT) -> list[str]:
    keys, tests = gate_keys(root), {p.stem for p in (root / "tests").glob("test_*.py")}
    texts = {n: ((root / f).read_text(encoding="utf-8"), (root / d).read_text(encoding="utf-8"), h) for n, (f, d, h) in LISTS.items()}
    known = {n: {r["n"] for r in rules(t, h)} for n, (t, _, h) in texts.items()}
    bad = [b for n, (t, d, h) in texts.items() for b in check_list(n, t, d, h, known, keys, tests)]
    held = {r["n"]: {w for k, w in r["tags"] if k == "gate"} for r in rules(texts["DRAWING-RULES"][0])}
    bad += [f"drawing/gate.py {k}: rule {n} does not name it; add [gate: {k}] to the rule" for k, n in sorted(keys.items()) if k not in held.get(n, set())]
    for s in SKILLS:
        bad += [f"{s}: an order with no rule number: {o}" for o in skill_orders((root / s).read_text(encoding="utf-8"))]
    return bad


def table(root: Path = ROOT, look: bool = False) -> str:
    out = []
    for name, (f, _, head) in LISTS.items():
        rs = rules((root / f).read_text(encoding="utf-8"), head)
        script = [r for r in rs if any(k in TESTED + ("gate",) for k, _ in r["tags"])]
        eyes = [r for r in rs if any(k in ("look", "person") for k, _ in r["tags"])]
        both = len(script) + len(eyes) - len(rs)
        out += [f"## {name}: {len(rs)} rules", "",
                f"{len(script)} held by a script ({both} of them need a look too), {len(rs) - len(script)} by a person or a look alone.", "",
                "| Rule | What it says | Held by |", "|---|---|---|"]
        for r in eyes if look else rs:
            by = [k if not w else f"{k}: {w}" for k, w in r["tags"]]
            out.append(f"| {r['n']} | {r['title']} | {', '.join(by)} |")
        out.append("")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--table", action="store_true", help="print every rule and what holds it")
    ap.add_argument("--look", action="store_true", help="print only the rules a person or an agent must look at")
    a = ap.parse_args(argv)
    if a.table or a.look:
        print(table(look=a.look))
        return 0
    bad = check()
    print("\n".join(bad) if bad else "rule lists OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
