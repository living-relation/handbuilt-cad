"""The drawing template log (DECISIONS 2026-12-22, copies follow HB): every change to DRAWING-RULES.md gets a log line
whose id is the rules' fingerprint, so a repo that keeps its own copy can tell how far behind it is."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import markers  # noqa: E402


def test_newest_log_line_matches_the_rules():
    log = markers.drawing_log()
    assert log, 'drawing/TEMPLATE-LOG.md has no log lines'
    assert log[0][0] == markers.drawing_template_id(), (
        'drawing/DRAWING-RULES.md changed without a log line: run python scripts/markers.py drawing-log '
        '"<what changed> (DRAWING-RULES <n>)"')


def test_log_lines_are_unique_dated_newest_first_and_plain():
    log = markers.drawing_log()
    ids = [i for i, _, _ in log]
    assert len(ids) == len(set(ids)), 'a template id appears twice in the log'
    dates = [d for _, d, _ in log]
    assert dates == sorted(dates, reverse=True), 'log lines must be newest first'
    for _, _, text in log:
        assert len(text) >= 10, 'say what changed: %r' % text
    raw = (ROOT / markers.DRAWING_LOG).read_text(encoding='utf-8')
    bad = [l for l in raw.splitlines() if re.match(r'^- [0-9a-f]', l) and not markers.LOG_LINE.match(l)]
    assert not bad, 'log lines must read "- <12-character id> YYYY-MM-DD: <text>": %r' % bad


def test_fingerprint_ignores_line_endings(tmp_path):
    (tmp_path / 'drawing').mkdir()
    (tmp_path / 'drawing' / 'DRAWING-RULES.md').write_bytes(b'a\nb\n')
    a = markers.drawing_template_id(tmp_path)
    (tmp_path / 'drawing' / 'DRAWING-RULES.md').write_bytes(b'a\r\nb\r\n')
    assert markers.drawing_template_id(tmp_path) == a


def test_drawing_log_adds_the_newest_line(tmp_path):
    (tmp_path / 'drawing').mkdir()
    (tmp_path / 'drawing' / 'DRAWING-RULES.md').write_text('rule 1\n', encoding='utf-8')
    (tmp_path / markers.DRAWING_LOG).write_text('# log\n\nintro\n\n- 0123456789ab 2026-12-21: older line here\n',
                                                encoding='utf-8')
    line = markers.add_drawing_log_line('Rule 1 says more (DRAWING-RULES 1)', tmp_path)
    log = markers.drawing_log(tmp_path)
    assert line.startswith('- %s ' % markers.drawing_template_id(tmp_path))
    assert [i for i, _, _ in log] == [markers.drawing_template_id(tmp_path), '0123456789ab']
    assert (tmp_path / markers.DRAWING_LOG).read_text(encoding='utf-8').startswith('# log\n\nintro\n\n- ')
    try:
        markers.add_drawing_log_line('again', tmp_path)
    except SystemExit as e:
        assert 'did not change' in str(e)
    else:
        raise AssertionError('a second line for the same rules must be refused')


def test_known_copies_list_names_sr_tools():
    import json
    data = json.loads((ROOT / 'drawing' / 'template-copies.json').read_text(encoding='utf-8'))
    assert any(c.get('repo') == 'sr-tools' for c in data['copies'])
