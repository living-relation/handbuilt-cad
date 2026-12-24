"""Draw the sheet metal sample (SM-101, 2 sheets), the bent copper bar sample (CB-102, 2 sheets) and the weldment sample
(WM-201) with the drawing engine.

    $CAD_PY examples/sheetmetal/make_sample.py OUT_DIR

Writes SM-101.step (its flat pattern and bend list are unfolded from it, DRAWING-RULES 86a), CB-102.step, CB-102-FLAT.step, WM-201.step (models stay in OUT_DIR, never in git), the PDFs, PNGs and
<pdf>.checks.json. The drawer's initials come from DRAWING_INITIALS or ~/.drawing-initials (DRAWING-RULES 32).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'drawing'))
from build123d import export_step  # noqa: E402

import geom as G  # noqa: E402
import part  # noqa: E402
import sheetmetal  # noqa: E402

IN = 25.4


def _revs():
    """Rev A by the person running the sample (rev, description, date, by); none when no initials are set."""
    import settings
    try:
        who = settings.requester_initials()
    except settings.InitialsMissing:
        return None
    return [('A', 'Initial', '2026-12-21', who)]


def sm101_spec(out):
    step = os.path.join(out, 'SM-101.step'); export_step(G.bracket(), step)   # build123d writes mm STEP files; the part is designed in inches:
    # model_units carries the design unit, as Fusion's design unit would (DRAWING-RULES 43)
    return dict(file=step, pn='SM-101', title='MOUNT BRACKET, 16 GA', process='laser, press_brake', process_confirmed=True, model_units='in',
                revs=_revs(),
                hole_callouts=False, ordinates=False, radii=False, auto_align=False,
                dims=[('lin', 'front', (G.W / 2 - G.TR, 0, 0), (G.TX1 - G.W / 2, 0, G.HT), 'v', 'right')],      # the back tab's height; the part is centred in X and Y
                sheet_metal=dict(material='steel_hr', gauge='16 GA', cut='laser', grain='x', order='B3, B1, B2',
                                 bend_table_at=(262, 106),
                                 details=[dict(label='A', center=(G.fx(G.TX1) + G.RW / 2, G.D - 2, G.T), radius=7, scale=4,
                                               at=(318, 205),
                                               dims=[('lin', (G.fx(G.TX1), G.D - G.TR - G.REX, G.T),
                                                      (G.fx(G.TX1) + G.RW, G.D - G.TR - G.REX, G.T), 'h', -6, f'2X {(G.RW / IN):.2f} RELIEF'.replace('0.', '.')),
                                                     ('lin', (G.fx(G.TX1) + G.RW, G.D - G.TR - G.REX, G.T),
                                                      (G.fx(G.TX1) + G.RW, G.D, G.T), 'v', 8, f'{((G.TR + G.REX) / IN):.2f}'.replace('0.', '.'))])]))


def cb102_spec(out):
    """a part bent from copper flat bar: sawn to length and drilled, so no sheet and no gauge (DRAWING-RULES 75, 77)."""
    flat, bends = G.copper_flat(); xm = (G.CL1 - G.CT + G.CL2) / 2      # the engine centres the part in X and Y
    step = os.path.join(out, 'CB-102.step'); export_step(G.copper_bar(), step); export_step(flat, os.path.join(out, 'CB-102-FLAT.step'))
    return dict(file=step, pn='CB-102', title='BENT BAR, 3 x 15', process='saw, press_brake', process_confirmed=True, model_units='mm',
                revs=_revs(), dims=[('lin', 'front', (-xm, 0, 0), (G.CL1 - xm, 0, 0), 'h', 'below', dict(name='LOWER LEG'))],
                sheet_metal=dict(material='copper', stock='bar', cut='saw', flat=flat, bends=bends, radius=G.CR, k=G.CK, order='B1, B2'))


def wm201_spec(out):
    P = G.weldment()
    from build123d import Compound
    step = os.path.join(out, 'WM-201.step'); export_step(Compound(children=list(P.values())), step)
    tube = 'SQ TUBE 1 x 1 x .083 WALL, A500 GR B'
    items = [dict(item=1, qty=1, desc='BASE PLATE 6.00 x 5.00', stock='PL .250 STEEL, A36 (TOL PER ASTM A6)',
                  shapes=[P['plate']], balloon=(G.PLW * 0.8, G.PLD * 0.2, G.PT), balloon_off=(25, -12)),
             dict(item=2, qty=2, desc='UPRIGHT', stock=tube, length=G.ZT - G.PT, angles=(0, 45),
                  shapes=[P['up_l'], P['up_r']], balloon=(G.UX[0], G.YC - G.TS / 2, G.PT + 60), balloon_off=(-24, 8)),
             dict(item=3, qty=1, desc='TOP RAIL', stock=tube, length=G.UX[1] + G.TS - G.UX[0], angles=(45, 45),
                  shapes=[P['rail']], balloon=((G.UX[0] + G.UX[1]) / 2 + 10, G.YC - G.TS / 2, G.ZT - 10), balloon_off=(14, 22)),
             dict(item=4, qty=2, desc='GUSSET 1.00 x 1.00', stock=sheetmetal.material_line('steel', '10 GA').split('\n')[0]
                  .replace('STEEL', 'STEEL, HR, A1011 CS'), shapes=[P['g_l'], P['g_r']],
                  balloon=(G.UX[0] + G.TS + G.G * 0.25, G.YC - G.GT / 2, G.PT + G.G * 0.3), balloon_off=(-22, -16))]
    xr = G.UX[1] + G.TS
    welds = [dict(at=(xr, 0, G.PT), ref=(14, 14), kind='fillet', size=('z', .08 * IN), all_around=True, places=2),
             dict(at=(G.UX[1] + G.TS / 2, 0, G.ZT - G.TS / 2), ref=(14, 18), kind='square', all_around=True, places=2),
             dict(at=(G.UX[1], 0, G.PT + G.G * 0.35), ref=(30, 22), kind='fillet', side='both', size=('z', .08 * IN), places=4)]
    dims = [('h', 'front', (0, 0, 0), (G.PLW, 0, 0), -9), ('v', 'front', (0, 0, 0), (0, 0, G.ZT), -9),
            ('h', 'front', (G.UX[0], 0, G.ZT), (xr, 0, G.ZT), 8), ('h', 'front', (0, 0, 0), (G.UX[0], 0, G.PT), -18),
            ('v', 'top', (G.PLW, 0, G.PT), (G.PLW, G.PLD, G.PT), 9),
            ('v', 'top', (G.PLW, 0, G.PT), (G.PLW, G.YC - G.TS / 2, G.ZT), 19)]
    return dict(file=step, pn='WM-201', title='BASE FRAME WELDMENT', model_units='in', material='steel', items=items, revs=_revs(),
                process='laser cut, welded', process_confirmed=True,   # asked before the first drawing (DRAWING-RULES 58a)
                welds=welds, dims=dims)


def main(out):
    os.makedirs(out, exist_ok=True)
    sp = sm101_spec(out)
    part.make_part(sp, os.path.join(out, 'SM-101.pdf'), png_prefix=os.path.join(out, 'SM-101'))
    part.make_part(cb102_spec(out), os.path.join(out, 'CB-102.pdf'), png_prefix=os.path.join(out, 'CB-102'))
    sheetmetal.make_weldment(wm201_spec(out), os.path.join(out, 'WM-201.pdf'), png_prefix=os.path.join(out, 'WM-201'))
    print('wrote', out)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'out'))
