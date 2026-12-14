"""Slash commands: one thin wrapper in commands/ per skill, same name and description.

Cursor shows commands/<name>.md in its / menu by default folder discovery, so neither
plugin.json names a commands path.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, f"{path} has no frontmatter"
    out, key = {}, None
    for line in m.group(1).splitlines():
        if line.startswith("  ") and key:
            out[key] = (out[key] + " " + line.strip()).strip()
            continue
        key, _, value = line.partition(":")
        value = value.strip()
        out[key] = "" if value in (">-", ">") else value
    return out


def _skills():
    return sorted(p.name for p in (ROOT / "skills").iterdir() if (p / "SKILL.md").is_file())


def test_every_skill_has_one_command_and_nothing_else():
    commands = sorted(p.stem for p in (ROOT / "commands").glob("*.md"))
    assert commands == _skills()


def test_command_matches_its_skill():
    for name in _skills():
        cmd = ROOT / "commands" / f"{name}.md"
        meta = _frontmatter(cmd)
        skill = _frontmatter(ROOT / "skills" / name / "SKILL.md")
        assert set(meta) == {"name", "description"}, cmd
        assert meta["name"] == name
        assert " ".join(meta["description"].split()) == " ".join(skill["description"].split()), cmd
        body = cmd.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()
        assert body == f"Read and follow skills/{name}/SKILL.md"


def test_manifests_name_no_commands_path():
    for rel in (".cursor-plugin/plugin.json", ".claude-plugin/plugin.json"):
        data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        assert "commands" not in data, rel
