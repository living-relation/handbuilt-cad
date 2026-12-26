"""What a weldment sheet prints (DRAWING-RULES 90, 93, 94): the cut list, the weld symbol key and an intermittent weld."""
import os
import sys

import fitz

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'drawing'), os.path.join(HERE, '..', 'examples', 'sheetmetal')]
import sheetmetal as SM  # noqa: E402


def test_cut_list_key_and_intermittent_weld(tmp_path):
    import make_sample
    s = make_sample.wm201_spec(str(tmp_path))
    s['welds'][2] = dict(s['welds'][2], length='4 x .75 (1.5)', field=True)
    SM.make_weldment(s, str(tmp_path / 'w.pdf'))
    text = ' '.join(' '.join(p.get_text() for p in fitz.open(str(tmp_path / 'w.pdf'))).split())
    for want in ('SEE CUT LIST', 'CUT LIST', 'MATERIAL / STOCK', 'LENGTH = LONG POINT TO LONG POINT',      # 93
                 'WELD SYMBOL KEY', 'ARROW SIDE', 'OTHER SIDE', 'INTERMITTENT: n x l (e), e = GAP',       # 94
                 '4 x .75 (1.5)'):                                                                       # 90
        assert want in text, want
    assert 'MAG' not in text and 'TIG' not in text                                                       # 94: the key names no process
