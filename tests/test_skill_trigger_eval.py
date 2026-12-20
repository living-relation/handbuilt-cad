"""scripts/skill_trigger_eval.py: the parts that need no signed-in CLI (split, trigger detection)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("skill_trigger_eval", ROOT / "scripts" / "skill_trigger_eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


def _call(name, **args):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": args}]}}


def test_skill_call_and_skill_read_count_as_triggered():
    assert ev.triggered([_call("Skill", skill="handbuilt-cad:cad-doctor")], "cad-doctor")
    assert ev.triggered([_call("Read", file_path="C:\\x\\skills\\cad-doctor\\SKILL.md")], "cad-doctor")
    assert not ev.triggered([_call("Skill", skill="handbuilt-cad:cad-setup")], "cad-doctor")
    assert not ev.triggered([{"type": "result", "result": "cad-doctor"}], "cad-doctor")


def test_split_is_fixed_disjoint_and_keeps_both_kinds():
    queries = ev.load_queries("cad-setup")
    train = ev.split(queries, "train", 0.6, 1)
    val = ev.split(queries, "validation", 0.6, 1)
    assert train == ev.split(queries, "train", 0.6, 1)
    assert not {q["query"] for q in train} & {q["query"] for q in val}
    assert len(train) + len(val) == len(queries)
    for part in (train, val):
        assert {q["should_trigger"] for q in part} == {True, False}


def test_run_once_survives_bytes_the_locale_cannot_decode(tmp_path):
    # On Windows the child's output held a byte cp1252 can't decode; the run must still be read.
    import json
    import sys
    line = json.dumps(_call("Skill", skill="handbuilt-cad:cad-doctor")).encode() + b"\n"
    fake = tmp_path / "fake_claude.py"
    fake.write_text("import sys\nsys.stdout.buffer.write(b'\\x90\\xff noise\\n' + %r)\n" % line, encoding="utf-8")
    runner = tmp_path / ("claude.cmd" if sys.platform == "win32" else "claude")
    if sys.platform == "win32":
        runner.write_text('@"%s" "%s" %%*\n' % (sys.executable, fake), encoding="utf-8")
    else:
        runner.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, fake), encoding="utf-8")
        runner.chmod(0o755)
    assert ev.run_once(str(runner), "is my CAD setup current?", "cad-doctor", 30, None)


def test_hitting_the_turn_cap_is_not_a_failed_run(tmp_path):
    import json
    import sys
    events = [_call("Skill", skill="handbuilt-cad:cad-setup"),
              {"type": "result", "is_error": True, "subtype": "error_max_turns", "terminal_reason": "max_turns"}]
    body = b"".join(json.dumps(e).encode() + b"\n" for e in events)
    fake = tmp_path / "fake_claude.py"
    fake.write_text("import sys\nsys.stdout.buffer.write(%r)\n" % body, encoding="utf-8")
    runner = tmp_path / ("claude.cmd" if sys.platform == "win32" else "claude")
    if sys.platform == "win32":
        runner.write_text('@"%s" "%s" %%*\n' % (sys.executable, fake), encoding="utf-8")
    else:
        runner.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, fake), encoding="utf-8")
        runner.chmod(0o755)
    assert ev.run_once(str(runner), "set up this PC for CAD", "cad-setup", 30, None)
