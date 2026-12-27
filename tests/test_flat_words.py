"""The engineer's own words on the flat pattern's location lines (DRAWING-RULES 51, 58, 81): a name, a tolerance or both."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing")); sys.path.insert(0, os.path.join(HERE, "..", "examples", "sheetmetal"))
import make_sample  # noqa: E402
import part  # noqa: E402


def _draw(out, words=None):
    spec = make_sample.cb102_spec(str(out)); spec['sheet_metal']['flat_words'] = words
    import pymupdf
    pdf = str(out / 'q.pdf'); part.make_part(spec, pdf)
    text = [s for ln in pymupdf.open(pdf)[1].get_text().split('\n') if (s := ln.strip())]
    return text, json.loads((out / 'q.checks.json').read_text(encoding='utf-8'))


def test_words_print_after_the_models_number_and_nothing_else_changes(tmp_path):
    plain, _ = _draw(tmp_path)
    text, ck = _draw(tmp_path, [('X', 12, 'HOLE CTR ±.1')])
    assert '12 HOLE CTR ±.1' in text and sorted(text) == sorted(['12 HOLE CTR ±.1' if t == '12' else t for t in plain])
    assert ['12 HOLE CTR ±.1'] == [t['text'] for t in ck['added_tolerances']] and not ck['ready']      # the engineer's own: accepted by initials (rule 58)


def test_a_place_the_blank_does_not_have_stops_the_drawing(tmp_path):
    with pytest.raises(ValueError, match='no place there'):
        _draw(tmp_path, [('X', 7.1, 'HOLE CTR')])


def test_a_name_that_does_not_say_which_edge_is_held(tmp_path):
    _, ck = _draw(tmp_path, [('X', 12, 'SLOT')])
    assert any(i['rule'] == '51' and 'which edge' in i['text'] for i in ck['open_items'])
