"""The sample drawings that scripts/drawing_look.py compares: one of each kind of sheet the engine makes.

    python tests/look/samples.py ENGINE_ROOT OUT_DIR [NAME ...]

ENGINE_ROOT is the repo tree whose drawing engine is used, so the same samples can be drawn by two versions of it.
Prints one JSON line: {"built": [names], "failed": {name: why}}. New kinds of sheet get a new sample here.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHEETMETAL = os.path.join(HERE, '..', '..', 'examples', 'sheetmetal')
IN = 25.4


def plate(out):
    """a milled metric plate: screw threads, a counterbore, a slot, an open bore, notes, a section, ordinates, a hole table and engraved text."""
    from build123d import Align, Box, Cylinder, Pos, SlotOverall, Text, export_step, extrude
    import part
    up = (Align.CENTER, Align.CENTER, Align.MIN)
    p = Box(120, 70, 16, align=up) - Pos(20, 10, 0) * extrude(SlotOverall(36, 10), 16) - Pos(-60, 0, 0) * Cylinder(9, 16, align=up)
    for x in (-40, 48):
        for y in (-25, 25): p -= Pos(x, y, 0) * Cylinder(2.5, 16, align=up)
    p -= Pos(0, -18, 0) * Cylinder(3.3, 16, align=up) + Pos(0, -18, 9) * Cylinder(5.5, 7, align=up)
    import matplotlib      # its own font file: the same letters on every machine
    p -= Pos(-20, 16.5, 15.5) * extrude(Text('LOOK', font_size=8, font_path=os.path.join(matplotlib.get_data_path(), 'fonts', 'ttf', 'DejaVuSans.ttf')), 1)
    step = os.path.join(out, 'plate.step'); export_step(p.solids()[0], step)
    part.make_part(dict(file=step, pn='LOOK-1', title='SAMPLE PLATE', material='6061-T6', process='milled', process_confirmed=True, units='mm',
                        revs=[('A', 'Initial', '', 'TP')], notes=['BREAK SHARP EDGES.', 'BEAD BLAST ALL OVER.'],
                        engraved=[dict(text='LOOK', box=((-36, 11, 15), (-4, 22, 17)), font='ARIAL', size=8, color='WHITE, RAL 9003', color_by='paint')],
                        section=dict(slot='right', origin=(0, -18, 8), label='A-A'),
                        dims=[('htable', 'top', (-60, -35, 16), [('A1', (-40, -25, 16), None, '⌀5 THRU'), ('A2', (48, -25, 16), None, '⌀5 THRU')],
                               {'at': (40, 262)})]), os.path.join(out, 'plate.pdf'))


def bearing_housing(out):
    """a bearing housing: the section shows the bore, and a detail enlarges what is too small to read there, the snap ring groove."""
    from build123d import Align, Box, Cylinder, Pos, export_step
    import part
    up = (Align.CENTER, Align.CENTER, Align.MIN)
    h = Box(80, 64, 30, align=up) - Cylinder(13, 30, align=up) - Pos(0, 0, 10) * Cylinder(21, 20, align=up) - Pos(0, 0, 25) * Cylinder(22.25, 1.85, align=up)
    for x in (-32, 32):
        for y in (-24, 24): h -= Pos(x, y, 0) * Cylinder(3.3, 30, align=up)
    step = os.path.join(out, 'bearing_housing.step'); export_step(h.solids()[0], step)
    part.make_part(dict(file=step, pn='LOOK-5', title='SAMPLE BEARING HOUSING', material='6061-T6', process='milled', process_confirmed=True, units='mm', model_units='mm', section=dict(slot='right', origin=(0, 0, 15), label='A-A'),
                        details=[dict(parent='right', center=(0, 21.6, 26.9), radius=4.5, scale=5, label='B', min_pg_r=4, dims=[
                            ('width', (0, 22.25, 25), (0, 22.25, 26.85), 'v', 26), ('from the face', (0, 22.25, 26.85), (0, 21, 30), 'v', 40)])]), os.path.join(out, 'bearing_housing.pdf'))


def inch_block(out):
    """a turned and milled inch part with a second sheet: the inch tolerance block, radii, chamfers and the smaller title strip."""
    from build123d import Align, Axis, Box, Cylinder, Pos, chamfer, export_step, fillet
    import part
    up = (Align.CENTER, Align.CENTER, Align.MIN)
    b = Box(3 * IN, 2 * IN, .5 * IN, align=up); b = fillet(b.edges().filter_by(Axis.Z), .25 * IN)
    b = b + Pos(0, 0, .5 * IN) * Cylinder(.625 * IN, .75 * IN, align=up); b = chamfer(b.edges().sort_by(Axis.Z)[-1], .06 * IN)
    b = b - Cylinder(.25 * IN, 2 * IN, align=up)
    for x in (-1.125, 1.125): b -= Pos(x * IN, 0, 0) * Cylinder(.133 * IN, IN, align=up)
    step = os.path.join(out, 'inch_block.step'); export_step(b.solids()[0], step)
    part.make_part(dict(file=step, pn='LOOK-2', title='SAMPLE HUB', material='1018 STEEL', process='turned, milled', process_confirmed=True, model_units='in',
                        extra_sheets=[dict(views=['front', 'top', 'right'], hide_views=['right'])]), os.path.join(out, 'inch_block.pdf'))


def brake_die(out):
    """a V die for a press brake: the tooling block with its ground-surfaces line, and the end profile large on sheet 2 (rule 58d)."""
    import math
    from build123d import Axis, Plane, Polygon, export_step, extrude, fillet
    import part
    top, half, slot, x = 3.5, .5, .06, 12 * IN
    root = top - half / math.tan(math.radians(44)); neck = root + slot / math.tan(math.radians(44)); floor = neck - .12
    side = [(.25, 0), (.25, .5), (1, .5), (1, top), (half, top), (slot, neck), (slot, floor)]
    pts = [(y * IN, z * IN) for y, z in side + [(-y, z) for y, z in reversed(side)]]
    b = extrude(Plane.YZ * Polygon(*pts, align=None), x)
    b = fillet([e for e in b.edges().filter_by(Axis.X) if abs(e.center().Z - top * IN) < .01 and abs(abs(e.center().Y) - half * IN) < .01], .06 * IN)
    step = os.path.join(out, 'brake_die.step'); export_step(b.solids()[0], step)
    at = lambda y, z: (x, y * IN, z * IN)
    part.make_part(dict(file=step, pn='LOOK-9', title='SAMPLE V DIE, 1.000 V, 88 DEG', material='4140 STEEL', process='brake_die, mill', process_confirmed=True, model_units='in',
                        shown_decimals=dict(unit='in', decimals=3, zeros=True, angle=0), revs=[('A', 'Initial', '', 'TP')],
                        notes=['GRIND TOP FACE, V FACES, SHOULDER RADII, SEATING FACES AND TANG SIDES.', 'HARDEN WORKING SURFACES TO 52 HRC MIN, .079 DEEP MIN.', 'MAX LOAD: TBD BY ENGINEER.'],
                        extra_sheets=[dict(views=['front', 'top', 'right'], hide_views=['front', 'top'], scale='2:1', view_at={'right': (215, 165)}, dims=[
                            ('ord', 'right', 'u', 'below', at(-1, 0), [(at(-half, top), 'V OPENING LEFT'), (at(-.25, 0), 'TANG LEFT'), (at(-slot, floor), 'RELIEF SLOT LEFT'), (at(slot, floor), 'RELIEF SLOT RIGHT'),
                                                                      (at(.25, 0), 'TANG RIGHT'), (at(half, top), 'V OPENING RIGHT'), (at(1, .5), 'BODY')]),
                            ('ord', 'right', 'v', 'left', at(-.25, 0), [(at(-1, .5), 'SEATING FACE'), (at(-slot, floor), 'RELIEF SLOT BOTTOM'), (at(-slot, neck), 'RELIEF SLOT TOP'), (at(-1, top), 'TOP FACE')]),
                            ('ang', 'right', at(0, root), at(-half, top), at(half, top), {'r': 20})])]), os.path.join(out, 'brake_die.pdf'))


def hole_walls(out):
    """a milled U-bracket: a hole through both wings, one through the near wing only, and a base hole counterbored from below, so the
    words for walls (THRU ALL, THRU NEAR SIDE ONLY) and a callout in the view that shows the step are in a sample (rules 21a, 21b)."""
    from build123d import Box, Cylinder, Pos, Rot, export_step
    import part
    u = Box(80, 50, 40) - Pos(0, 0, 6) * Box(60, 50, 40)
    u -= Pos(0, -12, 6) * Rot(0, 90, 0) * Cylinder(4, 100) + Pos(-40, 12, 6) * Rot(0, 90, 0) * Cylinder(3, 30)
    u -= Pos(0, 0, -17) * Cylinder(3, 10) + Pos(0, 0, -19) * Cylinder(5, 2)
    step = os.path.join(out, 'hole_walls.step'); export_step(u.solids()[0], step)
    part.make_part(dict(file=step, pn='LOOK-4', title='SAMPLE U-BRACKET', material='6061-T6', process='milled', process_confirmed=True, units='mm',
                        model_units='mm'), os.path.join(out, 'hole_walls.pdf'))


def assembly(out):
    """an assembly whose parts list runs on to a second sheet, with a rev log, rev triangles, an exploded view and a build step sheet."""
    from build123d import Align, Box, Cylinder, Pos
    import asm
    up = (Align.CENTER, Align.CENTER, Align.MIN)
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', mat='6061-T6', shapes=[Box(100, 70, 5, align=up)]),
             dict(item=2, qty=1, pn='P-2', desc='COVER', mat='6061-T6', shapes=[Pos(0, 0, 5) * Box(90, 60, 25, align=up)]),
             dict(item=3, qty=2, pn='P-3', desc='PIN', mat='STEEL', shapes=[Pos(x, 0, 30) * Cylinder(4, 12, align=up) for x in (-30, 30)])]
    items += [dict(item=i, qty=2, pn=f'HW-{i:03d}', desc=f'HARDWARE ITEM {i}, A LONGER TEXT TO WRAP TWO LINES', mat='STEEL, ZINC PLATED') for i in range(4, 56)]
    log = os.path.join(out, 'LOOK-3.REVLOG.md')
    with open(log, 'w', encoding='utf-8') as f:
        f.write('| Rev | Description | By | Date |\n|---|---|---|---|\n| A | Initial | TP | 01/11/26 |\n| B | Hardware added | TP | 20/11/26 |\n')
    asm.make_assembly(dict(title='SAMPLE ASSEMBLY', pn='LOOK-3', units='mm', items=items, revlog=log, notes=['TORQUE ALL SCREWS TO 5 N·m.'],
                           rev_marks=[dict(rev='B', bom=3), dict(rev='B', bom=50)], exploded=dict(move=[(2, (0, 0, 45)), (3, (0, 0, 75))]),
                           asked_for=dict(build_steps='TP'), stage_sheets=[[dict(no=1, title='SET THE COVER', base=[1], move=[(2, (0, 0, 40))])]]), os.path.join(out, 'assembly.pdf'))


def circuit_board(out):
    """an assembly with a circuit board: a plain board with its main parts, not every component (DRAWING-RULES 16f)."""
    from build123d import Align, Box, Compound, Cylinder, Pos
    import asm
    up = (Align.CENTER, Align.CENTER, Align.MIN)
    board = Box(90, 60, 1.6, align=up)
    for x in (-40, 40):
        for y in (-25, 25): board -= Pos(x, y, 0) * Cylinder(1.6, 1.6, align=up)
    parts = [board.solids()[0], Pos(-15, 0, 1.6) * Box(20, 15, 15, align=up), Pos(41, 0, 1.6) * Box(9, 20, 8, align=up)]
    parts += [Pos(5 + 5 * (i % 5), -12 + 6 * (i // 5), 1.6) * Box(2, 1.2, 0.6, align=up) for i in range(20)]
    items = [dict(item=1, qty=1, pn='P-1', desc='BASE', mat='6061-T6', shapes=[Box(110, 75, 6, align=up)]),
             dict(item=2, qty=1, pn='P-2', desc='CONTROL PCB, ASSEMBLED', mat='FR-4', shapes=[Compound(children=[Pos(0, 0, 6) * p for p in parts])])]
    asm.make_assembly(dict(title='SAMPLE CONTROLLER', pn='LOOK-8', units='mm', items=items, exploded=dict(move=[(2, (0, 0, 40))])),
                      os.path.join(out, 'circuit_board.pdf'))


def sheet_metal(out): _example('sm101_spec', out, 'sheet_metal')
def bent_bar(out): _example('cb102_spec', out, 'bent_bar')
def weldment(out): _example('wm201_spec', out, 'weldment', weld=True)


def _example(spec, out, name, weld=False):
    """the sheet metal, copper bar and weldment samples of examples/sheetmetal."""
    import part
    import sheetmetal
    keep = list(sys.path); sys.path.insert(0, SHEETMETAL)
    import make_sample
    sys.path[:] = keep + [SHEETMETAL]        # make_sample puts its own tree's engine first: the engine under test stays in charge
    (sheetmetal.make_weldment if weld else part.make_part)(getattr(make_sample, spec)(out), os.path.join(out, name + '.pdf'))


SAMPLES = dict(plate=plate, bearing_housing=bearing_housing, inch_block=inch_block, brake_die=brake_die, hole_walls=hole_walls, assembly=assembly, circuit_board=circuit_board, sheet_metal=sheet_metal, bent_bar=bent_bar, weldment=weldment)


def main(engine, out, names):
    os.environ['DRAWING_INITIALS'] = 'TP'
    sys.path.insert(0, os.path.join(os.path.abspath(engine), 'drawing')); os.makedirs(out, exist_ok=True)
    built, failed = [], {}
    for n in names or SAMPLES:
        try: SAMPLES[n](out); built.append(n)
        except Exception as e: failed[n] = f'{type(e).__name__}: {e}'
    print(json.dumps(dict(built=built, failed=failed)))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
