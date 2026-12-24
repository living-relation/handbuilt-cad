"""automation.yml names real files, and every hook and workflow is in it."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "automation.yml").read_text(encoding="utf-8")


def _listed(text):
    """Every file under a script: or helpers: key (one path or a [list])."""
    out = []
    for value in re.findall(r"^    (?:script|helpers): *(.+)$", text, re.M):
        out += [v.strip().strip("\"'") for v in value.strip("[] ").split(",") if v.strip()]
    return out


def _hook_scripts():
    found = set()
    for name in ("hooks.json", "cursor-hooks.json"):
        text = json.dumps(json.loads((ROOT / "hooks" / name).read_text(encoding="utf-8")))
        found |= {"hooks/" + n for n in re.findall(r"hooks/([\w-]+\.(?:py|sh|ps1))", text)}
    return found


def test_every_listed_file_exists():
    listed = _listed(TEXT)
    assert len(listed) > 20
    assert [p for p in listed if not (ROOT / p).is_file()] == []


def test_every_hook_and_workflow_is_listed():
    listed = set(_listed(TEXT))
    workflows = {p.relative_to(ROOT).as_posix() for p in (ROOT / ".github" / "workflows").glob("*.y*ml")}
    git_hooks = {p.relative_to(ROOT).as_posix() for p in (ROOT / ".githooks").iterdir() if p.is_file()}
    hooks = _hook_scripts()
    assert hooks and workflows and git_hooks
    assert sorted((hooks | workflows | git_hooks) - listed) == []


def test_ids_are_unique():
    ids = re.findall(r"^  - id: (\S+)$", TEXT, re.M)
    assert ids and len(ids) == len(set(ids))
