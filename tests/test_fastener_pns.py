"""BOM fastener rows carry SR Fasteners smart part numbers (DRAWING-RULES 104, CAD-RULES 22)."""
import os
import sys

import pytest
from build123d import Box, Location

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "drawing"))
import asm  # noqa: E402
import fasteners as F  # noqa: E402

# the shapes SR Fasteners writes (fastener_core.part_number docstring and catalog samples)
SR_GOOD = ['SSH-M3-0.5 x 12 ZN', 'SSH-M2.5-0.45 x 12 18-8 SS', 'SBH-M3-0.5 x 6 ZN', 'SSH-1/4-20 x 1.5 18-8 SS-BO',
           'SSH-4-40 x 0.25 18-8 SS', 'SLH-M3-0.5 x 16 ALLOY-BO', 'HHB-1/2-13 x 2.5 STL', 'HHB-M8-1.25 x 40 CL10.9',
           'NHX-M5-0.8 18-8 SS', 'NHX-1/4-20 ZN', 'NSF-10-32 18-8 SS', 'WGP-M5 x 10 18-8 SS',
           'WSA-1/4 x 0.734 18-8 SS', 'WSL-8 x 0.293 18-8 SS', 'FHS-M5-12', 'S-M3-1ZI', 'BSOS-M4-20', 'SO-M4-8ZI']
# what a hand-typed BOM had instead (custom-pdm enclosure F1 sheet 2, the owner 2026-12-22)
NOT_SR = ['ISO4762-M3x12', 'ISO7380-M3x6', 'ISO4762-M2.5x12', 'SSH-M3x12', '91292A112', 'M3 x 12 SHCS', '',
          'SSH-M3-0.5 x 12', 'DIN912-M4x10']


@pytest.mark.parametrize('pn', SR_GOOD)
def test_sr_numbers_pass(pn):
    assert F.sr_part_number(pn)


@pytest.mark.parametrize('pn', NOT_SR)
def test_other_numbers_fail(pn):
    assert not F.sr_part_number(pn)


@pytest.mark.parametrize('pn', SR_GOOD + ['SO-3.5M3-8ZI', 'LAS-M4-1MD', 'CLS-M3-00', 'FHS-M5-12 (2)',
                                          'SSH-M3-0.5 x 12 18-8 SS (SR Fastener)', 'SSH-M3-0.5 x 12 18-8 SS (SR Fastener) (1)'])
def test_sr_numbers_pass_as_body_names(pn):
    assert F.sr_body_name(pn)


@pytest.mark.parametrize('name', NOT_SR + ['SS-100-A', 'AS-12-3', 'S-1-2', 'FH-200-B', 'leg (1)', 'bracket (SR Fastener)', None])
def test_ordinary_names_are_not_sr_body_names(name):
    assert not F.sr_body_name(name)


def test_hand_typed_screw_rows_are_caught():
    items = [dict(item=38, pn='ISO4762-M2.5x12', desc='Socket head cap screw ISO 4762 M2.5 x 12'),
             dict(item=48, pn='ISO7380-M3x6', desc='Button head hex-drive screw ISO 7380-1 M3 x 6'),
             dict(item=9, pn='', desc='SCREW, SHCS M4X10', mfr='91292A112')]
    assert [p['item'] for p in F.problems(items)] == [38, 48, 9]


def test_non_fasteners_and_maker_fasteners_pass():
    items = [dict(item=34, pn='HD34-24-21SN', desc='TE DEUTSCH HD30 receptacle, shell 24, 21 way, panel nut mount'),
             dict(item=51, pn='RX-M4x8.1', desc='ruthex heat-set insert M4 x 8.1'),
             dict(item=52, pn='EFC-10S00056', desc='Compression limiter', mfr='10S00056'),
             dict(item=53, pn='SPACER-1', desc='Shoulder screw, M5', fastener_source='maker', mfr='92981A220'),
             dict(item=54, pn='CORD-GRIP', desc='Cord grip nut, M6', fastener=False),
             dict(item=55, pn='SSH-M3-0.5 x 12 ZN', desc='Socket Head Screw, M3 x 0.5, Zinc Plated Steel')]
    assert F.problems(items) == []


def test_sr_row_rules():
    bad = F.problems([dict(item=1, pn='SSH-M3-0.5 x 12 ZN', desc='Socket head cap screw ISO 4762 M3', mfr='X1'),
                      dict(item=2, pn='SHAFT-SCREW', desc='Lead screw, 8 mm', fastener_source='maker')])
    assert [(b['item'], 'MFR' in b['problem'] or 'standard' in b['problem'] or 'maker' in b['problem']) for b in bad] \
        == [(1, True), (1, True), (2, True)]


def test_assembly_drawing_stops_on_a_hand_typed_screw(tmp_path):
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base], primary=True, mat='6061-T6'),
             dict(item=2, qty=4, pn='ISO4762-M3x12', desc='Socket head cap screw ISO 4762 M3 x 12')]
    with pytest.raises(F.FastenerPNError, match="item 2 'ISO4762-M3x12'"):
        asm.make_assembly(dict(title='T-1 FRAME', pn='T-1', items=items, units='mm'), str(tmp_path / 'a.pdf'))
    assert not (tmp_path / 'a.pdf').exists()


def test_the_finish_of_a_fastener_is_the_models(tmp_path):
    """no drawing check looks at it (DRAWING-RULES 111a); stainless stays the default in the model (CAD-RULES 22)."""
    zinc = dict(item=2, qty=4, pn='SSH-M3-0.5 x 12 ZN', desc='Socket Head Screw, M3 x 0.5, Zinc Plated Steel')
    assert F.problems([zinc]) == []
    base = Box(80, 60, 4).moved(Location((0, 0, 2)))
    rows = [dict(item=1, qty=1, pn='P-1', desc='BASE', shapes=[base]), zinc]
    rep = asm.make_assembly(dict(title='T-1 FRAME', pn='T-1', items=rows, units='mm'), str(tmp_path / 'a.pdf'))
    assert rep['ok'] and not [i for i in rep['open_items'] if i['rule'] == '104']
