# FreeCAD FEM smoke check. Runs inside FreeCAD's own Python (freecadcmd), not the repo venv.
# Start it with sim/smoke/run_freecad_check.py: that finds freecadcmd from local.toml [paths] freecad_dir (or FREECAD_DIR)
# and chooses where the result goes (FREECAD_CHECK_OUT). Run by hand, the result lands next to this file.
# It meshes a small steel beam with FreeCAD's own Gmsh and solves it with its own CalculiX. Importing the workbench is not
# enough: FreeCAD 26.3 imports fine, but its gmsh.exe does not start (FreeCAD issue 34747).
import os, sys, tempfile, traceback
import FreeCAD, Fem, ObjectsFem  # noqa: F401
from femmesh.gmshtools import GmshTools
from femtools import ccxtools

out = os.environ.get('FREECAD_CHECK_OUT', '')
if not out:
    here = os.path.dirname(os.path.abspath(__file__)) if '__file__' in globals() else os.getcwd()
    out = os.path.join(here, 'freecad_check_result.txt')


def beam_tip(work):
    """Tip movement (mm) of a 100x10x10 mm steel beam, one end fixed, 100 N across the other end."""
    doc = FreeCAD.newDocument('smoke')
    box = doc.addObject('Part::Box', 'Box')
    box.Length, box.Width, box.Height = 100, 10, 10
    doc.recompute()
    ana = ObjectsFem.makeAnalysis(doc, 'Analysis')
    solver = ObjectsFem.makeSolverCalculiXCcxTools(doc, 'Solver')
    mat = ObjectsFem.makeMaterialSolid(doc, 'Steel')
    mat.Material = dict(mat.Material, Name='Steel', YoungsModulus='210000 MPa', PoissonRatio='0.30')
    ends = sorted(range(6), key=lambda i: box.Shape.Faces[i].CenterOfMass.x)
    fixed = ObjectsFem.makeConstraintFixed(doc, 'Fixed')
    fixed.References = [(box, 'Face%d' % (ends[0] + 1))]
    force = ObjectsFem.makeConstraintForce(doc, 'Force')
    force.References = [(box, 'Face%d' % (ends[-1] + 1))]
    force.Force = '100 N'
    force.Direction = (box, ['Edge1'])          # along Z
    mesh = ObjectsFem.makeMeshGmsh(doc, 'Mesh')
    mesh.Shape = box
    mesh.CharacteristicLengthMax = '5 mm'
    mesh.ElementOrder = '2nd'
    for o in (solver, mat, fixed, force, mesh):
        ana.addObject(o)
    doc.recompute()
    GmshTools(mesh).create_mesh()
    if not mesh.FemMesh.VolumeCount:
        raise RuntimeError("Gmsh made no mesh: FreeCAD's own bin/gmsh did not start or failed")
    fea = ccxtools.FemToolsCcx(ana, solver)
    fea.update_objects()
    fea.setup_working_dir(work)
    fea.setup_ccx()
    problem = fea.check_prerequisites()
    if problem:
        raise RuntimeError(problem.strip())
    fea.write_inp_file()
    if fea.ccx_run() != 0:
        raise RuntimeError('CalculiX failed')
    fea.load_results()
    res = [o for o in ana.Group if o.isDerivedFrom('Fem::FemResultObject')]
    if not res:
        raise RuntimeError('CalculiX gave no result')
    return max(res[0].DisplacementLengths)


HAND = 0.192            # mm, Timoshenko hand calculation (sim/smoke/ccx/beam_handcalc.txt)
ver = '.'.join(FreeCAD.Version()[:3])
try:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        tip = beam_tip(work)
    good = abs(tip / HAND - 1) < 0.03
    msg = 'FreeCAD %s FEM %s: beam meshed (Gmsh) and solved (CalculiX), tip %.4f mm, hand calc %.4f mm\n' % (
        ver, 'OK' if good else 'FAIL', tip, HAND)
except Exception as e:  # noqa: BLE001  any failure is the result
    traceback.print_exc()
    good, msg = False, 'FreeCAD %s FEM FAIL: %s\n' % (ver, e)
with open(out, 'w') as f:
    f.write(msg)
print(msg.strip() + ' -> ' + out)
sys.exit(0 if good else 1)
