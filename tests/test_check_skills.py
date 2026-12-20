"""scripts/check_skills.py: every skill passes the Agent Skills spec check, and the check catches what it should.

Needs skills-ref (pinned 0.1.1). The plugin-validate CI job installs it; locally the tests skip without it.
"""
import importlib.util
import json
from pathlib import Path

import pytest

pytest.importorskip("skills_ref.validator")

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_skills", ROOT / "scripts" / "check_skills.py")
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)

GOOD_HEADER = "---\nname: demo\ndescription: >-\n  Use when testing: a demo skill.\n---\n"


def make(tmp_path, header=GOOD_HEADER, body="Run `$CAD_HOME/tools/x.py`.\n", name="demo"):
    d = tmp_path / name
    d.mkdir()
    (d / "SKILL.md").write_text(header.replace("name: demo\n", f"name: {name}\n") + body, encoding="utf-8")
    return d


def test_repo_skills_pass(capsys):
    assert cs.main([]) == 0, capsys.readouterr().out


def test_good_skill_passes(tmp_path):
    assert cs.check_skill(make(tmp_path)) == []


def test_unquoted_colon_in_description_fails(tmp_path):
    d = make(tmp_path, header="---\nname: demo\ndescription: Use when x: then y.\n---\n")
    assert any("Invalid YAML" in e for e in cs.check_skill(d))


def test_claude_code_fields_allowed_others_fail(tmp_path):
    ok = make(tmp_path, header=GOOD_HEADER.replace("---\n", "---\nmodel: sonnet\neffort: medium\n", 1))
    assert cs.check_skill(ok) == []
    bad = make(tmp_path, header=GOOD_HEADER.replace("---\n", "---\ncolor: red\n", 1), name="demo2")
    assert [e for e in cs.check_skill(bad) if "color" in e]


def test_description_must_say_when(tmp_path):
    d = make(tmp_path, header="---\nname: demo\ndescription: A demo skill.\n---\n")
    assert any("start with 'Use'" in e for e in cs.check_skill(d))


def test_allowed_tools_space_separated(tmp_path):
    ok = make(tmp_path, header=GOOD_HEADER.replace("---\n", "---\nallowed-tools: Read Bash(git:*, ls)\n", 1))
    assert cs.check_skill(ok) == []
    bad = make(tmp_path, header=GOOD_HEADER.replace("---\n", "---\nallowed-tools: Read, Bash\n", 1), name="demo2")
    assert any("allowed-tools" in e for e in cs.check_skill(bad))


def test_bare_toolkit_path_fails_prefixed_passes(tmp_path):
    bad = make(tmp_path, body="Run `tools/blend.py` and read drawing/part.py or tools\\launch_job.ps1.\n")
    errors = cs.check_skill(bad)
    assert sum("bare path" in e for e in errors) == 3
    assert "SKILL.md line 6" in errors[0]
    ok = make(tmp_path, name="demo2",
              body="`$CAD_HOME/tools/a.py`, `${CLAUDE_PLUGIN_ROOT}/scripts/doctor.py`, `~/cad-parts/runs/x`.\n")
    assert cs.check_skill(ok) == []


def test_missing_link_target_fails(tmp_path):
    d = make(tmp_path, body="See [ref](reference/gone.md), [web](https://example.com), [here](#steps).\n")
    errors = cs.check_skill(d)
    assert len(errors) == 1 and "reference/gone.md" in errors[0]
    (d / "reference").mkdir()
    (d / "reference" / "gone.md").write_text("x", encoding="utf-8")
    assert cs.check_skill(d) == []


def test_body_size_limits(tmp_path):
    long_body = "line\n" * (cs.MAX_LINES + 1)
    assert any("lines" in e for e in cs.check_skill(make(tmp_path, body=long_body)))
    big_body = "x" * (cs.MAX_TOKENS * 4 + 40) + "\n"
    assert any("tokens" in e for e in cs.check_skill(make(tmp_path, body=big_body, name="demo2")))


def test_eval_files_shape(tmp_path):
    d = make(tmp_path)
    (d / "evals").mkdir()
    queries = d / "evals" / "trigger_queries.json"
    queries.write_text(json.dumps([{"query": "a", "should_trigger": True}, {"query": "b", "should_trigger": False}]))
    evals = d / "evals" / "evals.json"
    evals.write_text(json.dumps({"skill_name": "demo", "evals": [
        {"id": 1, "prompt": "p", "expected_output": "o", "assertions": ["a"]}]}))
    assert cs.check_skill(d) == []
    queries.write_text(json.dumps([{"query": "a", "should_trigger": "yes"}]))
    evals.write_text(json.dumps({"skill_name": "other", "evals": []}))
    errors = cs.check_skill(d)
    assert any("trigger_queries.json[0]" in e for e in errors)
    assert any("evals.json" in e for e in errors)
