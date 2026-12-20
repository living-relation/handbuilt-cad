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
