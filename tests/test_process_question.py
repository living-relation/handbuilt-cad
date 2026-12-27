"""Before a part's first drawing the user says how it is made, so the right template and tolerance block are used;
assemblies are never asked and always get the generic block (DRAWING-RULES 58a, the owner 2026-12-22)."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import dwg  # noqa: E402


@pytest.mark.parametrize('note,route', [
    ('machined', 'machined'), ('mill', 'machined'), ('turn', 'machined'), ('CNC 6061-T6', 'machined'), ('lathe', 'machined'),
    ('saw', 'machined'), ('saw cut', 'machined'), ('saw, press_brake', 'bent'), ('laser cut, sawn', 'cut'),
    ('PROCESS: MJF, PA12', 'printed'), ('fdm', 'printed'), ('sls', 'printed'), ('sla', 'printed'),
    ('plasma', 'cut'), ('laser', 'cut'), ('co2_laser', 'cut'), ('laser_engrave', 'cut'), ('waterjet', 'cut'),
    ('punch', 'cut'), ('router', 'cut'), ('CNC router', 'cut'), ('PROCESS: PLASMA CUT, A36', 'cut'),
    ('laser, press_brake', 'bent'), ('sheet metal', 'bent'), ('cut and bent', 'bent'), ('press brake', 'bent'),
    ('weldment', 'welded'), ('cut, bent and welded', 'welded'), ('laser, press_brake, weldment', 'welded'),
    ('pcb', 'other'), ('harness', 'other'), ('generic', 'other'), ('purchased', 'other'),
    (None, None), ('', None), ('  ', None)])
def test_process_note_picks_the_template(note, route):
    assert dwg.process_route(note) == route


@pytest.mark.parametrize('template', ['part', 'sheet_metal', 'weldment'])
@pytest.mark.parametrize('rev', [None, '-', 'A', 'A.01'])
def test_first_drawing_without_an_answer_asks(template, rev):
    with pytest.raises(dwg.ProcessQuestion) as q:
        dwg.check_process(dict(pn='T-1', process='machined'), template, rev)
    keys = [k for k in dwg.PROCESSES if k != 'weldment']   # welded with no kind is never a choice: the two kinds are
    assert q.value.key == 'process' and len(q.value.choices) == len(keys)
    assert all(any(c.startswith(k + ' (') for c in q.value.choices) for k in keys)
    assert any('cut, bent and welded' in c for c in q.value.choices)


def test_later_drawing_never_asked_goes_on_with_a_warning(capsys):
    assert dwg.check_process(dict(pn='T-1', process='machined'), 'part', 'C') == \
        dict(process_route='machined', process_confirmed=False)
    assert 'not confirmed' in capsys.readouterr().out


@pytest.mark.parametrize('note,template', [('machined', 'part'), ('mjf', 'part'), ('plasma', 'part'), ('pcb', 'part'),
                                           ('laser, press_brake', 'sheet_metal'), ('welded_sheet', 'weldment'),
                                           ('laser cut, large weldment', 'weldment')])
def test_confirmed_answer_is_saved_and_not_asked_again(note, template):
    ck = dwg.check_process(dict(pn='T-1', process=note, process_confirmed=True), template, 'A')
    assert ck['process_confirmed'] is True and ck['process_route'] == dwg.process_route(note)


@pytest.mark.parametrize('note,template', [('laser, press_brake', 'part'), ('weldment', 'part'),
                                           ('machined', 'sheet_metal'), ('weldment', 'sheet_metal'),
                                           ('laser, press_brake', 'weldment'), ('machined', 'weldment')])
def test_answer_that_needs_another_template_stops(note, template):
    with pytest.raises(dwg.ProcessMismatch):
        dwg.check_process(dict(pn='T-1', process=note, process_confirmed=True), template, 'A')


@pytest.mark.parametrize('note', ['weldment', 'laser cut, welded', 'cut, bent and welded'])
def test_a_weldment_that_does_not_say_which_kind_is_asked(note):
    """welded sheet metal and large weldments have different blocks (DRAWING-RULES 58); never guessed, also on a later drawing."""
    for rev in ('A', 'C'):
        with pytest.raises(dwg.ProcessQuestion, match='welded sheet metal or a large weldment') as q:
            dwg.check_process(dict(pn='T-1', process=note, process_confirmed=True), 'weldment', rev)
        assert q.value.key == 'process' and [c.split(' ')[0] for c in q.value.choices] == ['welded_sheet', 'large_weldment']


def test_cut_only_part_must_name_its_cut_method():
    with pytest.raises(dwg.ProcessQuestion) as q:
        dwg.check_process(dict(pn='T-1', process='cut only', process_confirmed=True), 'part', 'A')
    assert 'plasma' in q.value.choices
    with pytest.raises(dwg.ProcessQuestion):
        dwg.check_process(dict(pn='T-1', process='', process_confirmed=True), 'part', 'A')


def test_part_drawing_asks_before_the_build(tmp_path):
    import part
    from build123d import Box, export_step
    f = str(tmp_path / 'p.step'); export_step(Box(40, 30, 8), f)
    with pytest.raises(dwg.ProcessQuestion):
        part.make_part(dict(file=f, pn='T-600', title='PLATE', material='6061-T6', process='machined'), str(tmp_path / 'p.pdf'))
    assert not os.path.exists(str(tmp_path / 'p.pdf'))


@pytest.mark.parametrize('u', ['in', 'mm'])
def test_assemblies_always_get_the_generic_block(u):
    assert dwg.tol_block(u, 'assembly') == dwg.tol_block(u, 'generic') == dwg.tol_block(u, None)
