"""The rule lists stay short, stand once and are held by a check (scripts/rule_list_check.py; the owner, 2026-12-26)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import rule_list_check as rl  # noqa: E402

GOOD = '## Head\n1. **One size, once.** See 2. [gate: sizes]\n2. **Two.** [build: test_x]\n    - a point [look]\n'
DETAILS = '1. **One.** Long story.\n2. Two, long story.\n'


def found(text=GOOD, details=DETAILS):
    return rl.check_list('DRAWING-RULES', text, details, None, {'DRAWING-RULES': {'1', '2'}, 'CAD-RULES': {'7'}}, {'sizes': '1'}, {'test_x'})


def test_the_rule_lists_are_in_order():
    assert rl.check() == [], 'run python scripts/rule_list_check.py'


def test_a_good_list_passes():
    assert found() == []


@pytest.mark.parametrize('text, why', [
    (GOOD.replace(' [gate: sizes]', ''), 'nothing says what holds'),
    (GOOD.replace('gate: sizes', 'gate: size'), 'has no key size'),
    (GOOD.replace('build: test_x', 'build: test_y'), 'no test file'),
    (GOOD.replace('[look]', '[maybe]'), 'not one of the kinds'),
    (GOOD.replace('[look]', '[gate]'), 'not one of the kinds'),
    (GOOD.replace('See 2', 'Long ' * 100), 'characters'),
    (GOOD.replace('See 2', 'See 3'), 'points at DRAWING-RULES 3'),
    (GOOD.replace('See 2', 'CAD-RULES 7, 8'), 'points at CAD-RULES 8'),
    (GOOD.replace('2. **', '1. **'), 'there twice'),
    (GOOD + '3. **Three.** [look]\n', 'not in its details'),
    (GOOD.replace('    - a point [look]\n', '    - a point [look]\n' * 7), 'points, 6 at most'),
])
def test_a_bad_rule_is_named(text, why):
    assert any(why in b for b in found(text)), found(text)


def test_a_detail_with_no_rule_is_named():
    assert found(details=DETAILS + '9. Nine.\n') == ['DRAWING-RULES 9: in the details file, not in the list']


def test_every_check_of_the_gate_has_its_rule(monkeypatch):
    keys = rl.gate_keys()
    assert {'unclear_dims', 'approval', 'report', 'pdf_sha', 'radius_not_read'} <= set(keys)
    monkeypatch.setattr(rl, 'gate_keys', lambda root=rl.ROOT: dict(keys, new_check='49'))
    assert rl.check() == ['drawing/gate.py new_check: rule 49 does not name it; add [gate: new_check] to the rule']


def test_a_rule_only_a_skill_has_is_named():
    skill = '---\nname: x\n---\n## Steps\n- Never explode it again in the parent.\n- Never explode it again (rule 25a).\n## Where it runs\n- Never in the cloud.\n'
    assert rl.skill_orders(skill) == ['- Never explode it again in the parent.']


def test_the_table_lists_every_rule():
    n = len(rl.rules((ROOT / 'drawing/DRAWING-RULES.md').read_text(encoding='utf-8')))
    text = rl.table()
    assert n > 130 and text.count('\n| ') >= n + 35 and f'DRAWING-RULES: {n} rules' in text
