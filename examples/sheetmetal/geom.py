"""Sample sheet metal part, bent copper bar and weldment for the drawing engine (DRAWING-RULES 74-97, 99).

SM-101: a 16 GA mild steel bracket (two side flanges, a back tab with bend reliefs) and its flat pattern.
CB-102: a 3 x 15 mm copper flat bar, sawn to length, drilled and bent twice (one bend up, one down), in mm.
WM-201: a small base-frame weldment (plate, two mitred square-tube uprights, a top rail, two gussets).
SM-101 and WM-201 sizes are in inches, converted to mm (the engine works in mm). make_sample.py draws all three."""
import math
from build123d import *

IN = 25.4
# ---- SM-101: 16 GA CR steel bracket ----
T = 0.0598 * IN          # 16 GA MSG
R = 0.071 * IN           # 16 GA hot rolled standard inside radius (gauge table: 0.15 x the 12 mm V-die)
K = 0.40                 # K-factor default, mild steel air bend
W, D, H = 4.0 * IN, 3.0 * IN, 1.5 * IN      # outside width, depth, flange height
TX0, TX1, HT = 1.0 * IN, 3.0 * IN, 1.0 * IN  # back tab x range, outside height
RW = 0.140 * IN          # relief width (>= t + R = .131)
REX = 0.030 * IN         # relief runs this far past the bend start
TR = T + R
BA = math.pi / 2 * (R + K * T)               # 90 deg bend allowance
BASE_HOLES = [(0.75, 0.75), (3.25, 0.75), (0.75, 2.00), (3.25, 2.00)]   # (x, y) in, dia .201
FL_HOLES = [(0.75, 1.0), (2.25, 1.0)]       # (y, z) in, dia .266, each side flange
TAB_HOLE = (2.0, 0.6)                        # (x, z) in, dia .375
D_BASE, D_FL, D_TAB = 0.201 * IN, 0.266 * IN, 0.375 * IN


def _quarter(center_a, center_z, axis, lo, hi, quadrant):
    """quarter annulus (bend zone) running along +y from lo to hi, centred at (x=center_a, z=center_z)."""
    ring = Cylinder(R + T, hi - lo, align=(Align.CENTER, Align.CENTER, Align.MIN)) - \
        Cylinder(R, hi - lo, align=(Align.CENTER, Align.CENTER, Align.MIN))
    big = 50.0
    qx, qz = quadrant
    box = Box(big, big, hi - lo, align=(Align.MIN if qx > 0 else Align.MAX,
                                         Align.MIN if qz > 0 else Align.MAX, Align.MIN))
    q = ring & box
    q = q.rotate(Axis.X, 90)                        # local y -> world z
    q = q.mirror(Plane.XZ)                          # extrusion along +y
    return q.translate((center_a, lo, center_z))


def bracket(reliefs=True):
    """the formed part; reliefs=False leaves out the tab's bend reliefs, as in flat(reliefs=False)."""
    parts = []
    base = Box(W - 2 * TR, D, T, align=(Align.MIN, Align.MIN, Align.MIN)).translate((TR, 0, 0))
    base -= Box(TX1 - TX0, TR + 1, T + 2, align=(Align.MIN, Align.MIN, Align.MIN)).translate((TX0, D - TR, -1))
    for x0 in (TX0 - RW, TX1) if reliefs else ():
        base -= Box(RW, TR + REX + 1, T + 2, align=(Align.MIN, Align.MIN, Align.MIN)).translate((x0, D - TR - REX, -1))
    parts.append(base)
    parts.append(_quarter(TR, TR, 'y', 0, D, (-1, -1)))
    parts.append(_quarter(W - TR, TR, 'y', 0, D, (1, -1)))
    parts.append(Box(T, D, H - TR, align=(Align.MIN, Align.MIN, Align.MIN)).translate((0, 0, TR)))
    parts.append(Box(T, D, H - TR, align=(Align.MIN, Align.MIN, Align.MIN)).translate((W - T, 0, TR)))
    # back bend: build along y then rotate about z
    bb = _quarter(0, TR, 'y', 0, TX1 - TX0, (1, -1))      # across +x, extrusion +y
    bb = bb.rotate(Axis.Z, 90)                            # across -> +y, extrusion -> -x
    bb = bb.translate((TX1, D - TR, 0))
    parts.append(bb)
    parts.append(Box(TX1 - TX0, T, HT - TR, align=(Align.MIN, Align.MIN, Align.MIN)).translate((TX0, D - T, TR)))
    s = parts[0]
    for p in parts[1:]:
        s = s + p
    for x, y in BASE_HOLES:
        s -= Cylinder(D_BASE / 2, 10).translate((x * IN, y * IN, 0))
    for y, z in FL_HOLES:
        s -= Cylinder(D_FL / 2, W + 10, rotation=(0, 90, 0)).translate((W / 2, y * IN, z * IN))
    s -= Cylinder(D_TAB / 2, 10, rotation=(90, 0, 0)).translate((TAB_HOLE[0] * IN, D, TAB_HOLE[1] * IN))
    return s


# ---- flat pattern ----
LF = H - TR                  # flange flat length
LB = W - 2 * TR              # base flat length
XT = 2 * LF + 2 * BA + LB    # developed width
XB0 = LF + BA                # base start in flat


def fx(x):
    """formed base x -> flat X"""
    return x - TR + XB0


YT_BEND0 = D - TR            # tab bend starts (flat Y)
YT_TOP = YT_BEND0 + BA + (HT - TR)


def flat(reliefs=True):
    """the blank; reliefs=False leaves out the tab's bend reliefs (a model that fails the checks, for the tests)."""
    f = Rectangle(XT, D, align=(Align.MIN, Align.MIN))
    f += Rectangle(fx(TX1) - fx(TX0), YT_TOP - D, align=(Align.MIN, Align.MIN)).translate((fx(TX0), D))
    for x0 in ((fx(TX0) - RW, fx(TX1)) if reliefs else ()):
        f -= Rectangle(RW, TR + REX + 1, align=(Align.MIN, Align.MIN)).translate((x0, D - TR - REX))
    holes = []
    for x, y in BASE_HOLES:
        holes.append((fx(x * IN), y * IN, D_BASE))
    for y, z in FL_HOLES:
        holes.append((LF - (z * IN - TR), y * IN, D_FL))
        holes.append((XT - LF + (z * IN - TR), y * IN, D_FL))
    holes.append((fx(TAB_HOLE[0] * IN), YT_BEND0 + BA + (TAB_HOLE[1] * IN - TR), D_TAB))
    for x, y, d in holes:
        f -= Circle(d / 2).translate((x, y))
    sol = extrude(f, T)
    bends = [  # bend centre lines in the flat's XY (mm); UP = toward the viewer (the top view's side)
        dict(id='B1', p0=(LF + BA / 2, 0), p1=(LF + BA / 2, D), dir='UP', angle=90),
        dict(id='B2', p0=(XT - LF - BA / 2, 0), p1=(XT - LF - BA / 2, D), dir='UP', angle=90),
        dict(id='B3', p0=(fx(TX0), YT_BEND0 + BA / 2), p1=(fx(TX1), YT_BEND0 + BA / 2), dir='UP', angle=90),
    ]
    return sol, holes, bends


# ---- CB-102: 3 x 15 mm copper flat bar, two 90 deg bends ----
CT, CW, CR = 3.0, 15.0, 3.0           # bar thickness, bar width, inside radius
CK = 0.42                             # the K this sample's flat is unfolded with (a sample value, not a published one)
CL1, CL2, CH = 30.0, 30.0, 40.0       # outside: lower leg, upper leg, height
CE, CD = 12.0, 8.4                    # hole centre from each end, hole diameter
CBA = math.pi / 2 * (CR + CK * CT)
CTR = CT + CR


def copper_bar():
    """formed Z: the lower leg along +x, up at x = CL1, then the upper leg along +x."""
    q = math.sqrt(0.5); ro, ri = CTR, CR
    c1, c2 = (CL1 - CTR, CTR), (CL1 + CR, CH - CTR)        # bend centres (x, z)
    pt = lambda c, rad, a, b: (c[0] + rad * a, c[1] + rad * b)
    xe = CL1 - CT + CL2
    edges = [Line((0, 0), (c1[0], 0)), ThreePointArc((c1[0], 0), pt(c1, ro, q, -q), (CL1, CTR)),
             Line((CL1, CTR), (CL1, c2[1])), ThreePointArc((CL1, c2[1]), pt(c2, ri, -q, q), (c2[0], CH - CT)),
             Line((c2[0], CH - CT), (xe, CH - CT)), Line((xe, CH - CT), (xe, CH)), Line((xe, CH), (c2[0], CH)),
             ThreePointArc((c2[0], CH), pt(c2, ro, -q, q), (CL1 - CT, c2[1])), Line((CL1 - CT, c2[1]), (CL1 - CT, CTR)),
             ThreePointArc((CL1 - CT, CTR), pt(c1, ri, q, -q), (c1[0], CT)), Line((c1[0], CT), (0, CT)), Line((0, CT), (0, 0))]
    s = extrude(make_face(edges), CW).rotate(Axis.X, 90).translate((0, CW, 0))
    for x, z in ((CE, CT / 2), (xe - CE, CH - CT / 2)):
        s -= Cylinder(CD / 2, 2 * CT).translate((x, CW / 2, z))
    return s


def copper_flat():
    """the sawn, drilled blank, thickness along Z, and its bend lines."""
    a, b, c = CL1 - CTR, CH - 2 * CTR, CL2 - CTR           # the straight lengths between the bends
    length = a + b + c + 2 * CBA
    f = Rectangle(length, CW, align=(Align.MIN, Align.MIN))
    for x in (CE, length - CE):
        f -= Circle(CD / 2).translate((x, CW / 2))
    xs = (a + CBA / 2, a + CBA + b + CBA / 2)
    return extrude(f, CT), [dict(id=f'B{i}', p0=(x, 0), p1=(x, CW), dir=d, angle=90) for i, (x, d) in enumerate(zip(xs, ('UP', 'DOWN')), 1)]


# ---- WM-201 weldment ----
PT = 0.25 * IN
PLW, PLD = 6.0 * IN, 5.0 * IN
TS, TW = 1.0 * IN, 0.083 * IN
ZT = PT + 4.0 * IN               # outer top of frame
UX = (0.5 * IN, 4.5 * IN)        # uprights' left x
YC = 2.5 * IN
G = 1.0 * IN                     # gusset legs
GT = 0.1345 * IN                 # 10 GA


def tube_box(x0, x1, y0, y1, z0, z1, along):
    o = Box(x1 - x0, y1 - y0, z1 - z0, align=(Align.MIN,) * 3).translate((x0, y0, z0))
    if along == 'z':
        i = Box(x1 - x0 - 2 * TW, y1 - y0 - 2 * TW, z1 - z0 + 2, align=(Align.MIN,) * 3).translate((x0 + TW, y0 + TW, z0 - 1))
    else:
        i = Box(x1 - x0 + 2, y1 - y0 - 2 * TW, z1 - z0 - 2 * TW, align=(Align.MIN,) * 3).translate((x0 - 1, y0 + TW, z0 + TW))
    return o - i


def weldment():
    pieces = {}
    pieces['plate'] = Box(PLW, PLD, PT, align=(Align.MIN,) * 3)
    y0, y1 = YC - TS / 2, YC + TS / 2
    xl, xr = UX[0], UX[1] + TS
    # left upright, mitred top: keep (x - xl) + (z - ZT) <= 0
    up = tube_box(xl, xl + TS, y0, y1, PT, ZT, 'z')
    up = up.split(Plane((xl, YC, ZT), z_dir=(1, 0, 1)), keep=Keep.BOTTOM)
    pieces['up_l'] = up
    upr = tube_box(UX[1], xr, y0, y1, PT, ZT, 'z')
    upr = upr.split(Plane((xr, YC, ZT), z_dir=(-1, 0, 1)), keep=Keep.BOTTOM)
    pieces['up_r'] = upr
    rail = tube_box(xl, xr, y0, y1, ZT - TS, ZT, 'x')
    rail = rail.split(Plane((xl, YC, ZT), z_dir=(1, 0, 1)), keep=Keep.TOP)
    rail = rail.split(Plane((xr, YC, ZT), z_dir=(-1, 0, 1)), keep=Keep.TOP)
    pieces['rail'] = rail
    g = extrude(Polygon((0, 0), (G, 0), (0, G), align=None), GT)   # in XY, extrude +z
    g = g.rotate(Axis.X, 90).translate((0, GT / 2, 0))             # now in XZ plane, thickness along y centred
    pieces['g_l'] = g.translate((xl + TS, YC, PT))
    pieces['g_r'] = g.mirror(Plane.YZ).translate((UX[1], YC, PT))
    return pieces
