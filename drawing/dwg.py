"""2D drawing engine: HLR views (build123d/OCCT) -> 11x17 ANSI B sheets -> PDF (+DXF)."""
import collections, contextlib, math, datetime, os, re, sys, json, hashlib, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from settings import title_info, company_text, company_row
import gate, scales, viewjobs
from scales import STD_SCALES, pick_scale, scale_str
from build123d import *
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.path import Path
from matplotlib.patches import PathPatch
import ezdxf
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
_FONTS=[x for x in os.environ.get('STEVECAD_FONTS','').split(os.pathsep) if x]+['/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf','/usr/share/fonts/truetype/libreoffice/opens___.ttf']
for f in _FONTS:
    if not os.path.exists(f): continue  # missing fonts fall back to matplotlib's bundled DejaVu
    try: font_manager.fontManager.addfont(f)
    except Exception: pass
_have={f.name for f in font_manager.fontManager.ttflist}
plt.rcParams['font.family']=[n for n in ('DejaVu Sans','DejaVu Sans Mono','OpenSymbol') if n in _have] or ['DejaVu Sans']
plt.rcParams['lines.scale_dashes']=False
plt.rcParams['hatch.linewidth']=0.35
plt.rcParams['pdf.fonttype']=42
PW,PH=431.8,279.4
MM2PT=72/25.4
STY={'vis':(0.50,None),'hid':(0.25,(3.0,1.5)),'ctr':(0.18,(8,1.5,1.5,1.5)),'thin':(0.18,None),
     'dim':(0.18,None),'border':(0.7,None),'tb':(0.35,None),
     'expl':(0.30,(0.4,1.4)),'cut':(0.6,(10,2,2,2)),'detail':(0.5,(7,1.8)),'tan':(0.18,(1.2,0.9)),'bend':(0.25,(4.0,2.0))}
# 'bend' = a flat pattern's bend lines: thin dashed (DRAWING-RULES 82)
# 'expl' = dotted assembly lines in exploded views; 'tan' = tangent edges, in every view and every line mode: thinner and
# with shorter dashes than hidden lines ('hid') so the two read apart (DRAWING-RULES 14)
DXF_LAYER={'vis':('VISIBLE','CONTINUOUS',7),'hid':('HIDDEN','HIDDEN',8),'ctr':('CENTER','CENTER',1),'thin':('THIN','CONTINUOUS',7),
     'dim':('DIM','CONTINUOUS',3),'border':('BORDER','CONTINUOUS',7),'tb':('TITLE','CONTINUOUS',7),
     'expl':('EXPLODE','DOT',6),'cut':('CUTPLANE','DASHDOT',1),'detail':('DETAIL','DASHED',5),'tan':('TANGENT','DOT',7),'bend':('BEND','DASHED',6)}
TH=3.0  # standard text height mm
# ---------------- units and the "unless otherwise specified" block ----------------
# Units follow the model (DRAWING-RULES 43; the owner 2026-12-21): the STEP file's length unit (or the Fusion design
# unit the agent read, spec 'model_units'), never assumed. A model whose unit cannot be read leaves the UNITS box blank,
# the tolerance block without its unit line and linear rows, and a warning; only the math falls back to mm.
# The engine works in mm inside: only printed length values are converted (dlen).
# The tolerance block is the owner's one simple block for every process (DRAWING-RULES 58, tol_block): .X / .XX /
# .XXX (mm: X.X / X.XX), ANGLES ±1°, ASME Y14.5. A spec's 'tol' replaces the generated block, but never in other units
# than the sheet's (check_tol raises TolUnitsMismatch).
# Edge-break notes do not belong here (docs/CNC-MACHINING-RULES.md CNC-EDGE-BREAK, DRAWING-RULES 19):
# never auto-applied, and only a leader note after the user approves one.
MM_PER_IN=25.4
ANGLE_TOL=1.0
UNITS=None                 # units of the drawing being built (set_units): 'in', 'mm' or None (not readable from the model)
_MM_NAMES=('mm','millimeter','millimeters','millimetre','millimetres','metric','cm','centimeter','centimetre','m','meter','metre')

def units_key(u):
    """'mm' for a metric name, 'in' for inches or feet, None when not set (never assumed, DRAWING-RULES 43)."""
    if u is None or not str(u).strip(): return None
    return 'mm' if str(u).strip().lower() in _MM_NAMES else 'in'

def set_units(u):
    """set the units of the drawing being built; returns 'in', 'mm' or None."""
    global UNITS
    UNITS=units_key(u); return UNITS

def units_label(u=None):
    """value of the title block's UNITS box: 'inches', 'mm', or '' when the model's unit is not known."""
    k=units_key(u) or UNITS
    return {'mm':'mm','in':'inches'}.get(k,'')

class UnitsUnknown(ValueError):
    """a drawing that cannot be made without the model's units (sheet metal gauges)."""

_STEP_INCH=re.compile(r"CONVERSION_BASED_UNIT\s*\(\s*'(INCH|FOOT)'",re.I)
_STEP_SI_LEN=re.compile(r"SI_UNIT\s*\(\s*(\.MILLI\.|\.CENTI\.|\$)\s*,\s*\.METRE\.\s*\)",re.I)

def step_units(path):
    """the length unit a STEP file was written in: 'in' (an INCH or FOOT conversion unit), 'mm' (an SI metre unit:
    mm, cm or m), or None when the file is missing or names no length unit. Reads the text only, no CAD kernel."""
    try:
        with open(path,'r',errors='replace') as f: t=f.read()
    except (OSError,TypeError): return None
    if _STEP_INCH.search(t): return 'in'
    if _STEP_SI_LEN.search(t): return 'mm'
    return None

def resolve_units(spec,model_file=None):
    """the drawing's units, from the model (DRAWING-RULES 43): spec 'model_units' (the Fusion design unit, read by the
    agent from Fusion), else the STEP file's length unit; a spec 'units' that names other units than the model is a
    warning and the model wins; spec 'units' is used only when the model's unit cannot be read. Nothing found: None
    (UNITS box blank, warning). Returns (units, source, warnings)."""
    warn=[]; model=units_key(spec.get('model_units')); src='model_units' if model else None
    if not model and model_file:
        model=step_units(model_file); src='step' if model else None
    want=units_key(spec.get('units'))
    if model:
        if want and want!=model:
            warn.append(f"spec units {units_label(want)!r} differ from the model's {units_label(model)!r}: the drawing follows the model")
        return model,src,warn
    if want: return want,'spec',warn
    warn.append("the model's units could not be read: UNITS box left blank, values printed in mm, no linear tolerance rows; "
                "set the model's units (or spec 'units' after checking the model)")
    return None,None,warn

def apply_units(spec,model_file=None,pn=None):
    """resolve the drawing's units from the model, set them for the build, write them back to spec['units'] and
    remember where they came from (spec['_units_src'], spec['_units_warn']). Returns the units."""
    u,src,warn=resolve_units(spec,model_file)
    for w in warn: print(f"WARNING: {pn or spec.get('pn')}: {w} (DRAWING-RULES 43)")
    spec['units']=u; spec['_units_src']=src; spec['_units_warn']=warn
    return set_units(u)

def model_material(spec):
    """the material the model itself names (DRAWING-RULES 42): spec 'model_material' (read from the model by the program that made
    or read it: a Fusion body's physical material, a build script's own value), else `material` in the `<step name>.bom.json`
    written with this STEP. The STEP alone is not read for it: Fusion writes no material name into one. '' when nothing says."""
    import typed
    m=spec.get('model_material')
    if m is None: m=typed.beside_material(spec)
    return str(m or '').strip()

def resolve_material(spec):
    """what the MATERIAL box prints (DRAWING-RULES 42; the owner, 2026-12-26: "model by default. User may overwrite in drawing
    editor"): the model's own material, unless words are typed for this drawing (spec 'material'), which then print exactly as
    typed, a placeholder such as TBD too. Typed words that differ from the model's, or stand where the model names none, are a
    note in the check report, never a stop. Nothing from either: '' (the box stays blank). The gate lists a blank or placeholder
    material (textcheck.blank_materials). A sheet metal part's model material is its gauge line (rules 74, 76), written later
    by sheetmetal.part_setup when nothing is typed.
    Returns (text, 'model' | 'typed' | None, notes, the model's words)."""
    model=model_material(spec); t=str(spec.get('material') or '').strip()
    if t==spec.get('_material_line'): t=''      # the gauge line an earlier build of this spec wrote, not typing
    key=lambda v: re.sub(r'[^A-Z0-9]','',v.upper())
    if spec.get('sheet_metal'):
        return (t,'typed',[f"MATERIAL prints the typed {t!r}, not the gauge line from the model's material"],model) if t else ('','model',[],model)
    if t and not model: return t,'typed',[f"MATERIAL {t!r} was typed; the model names no material: set it on the part in the model"],''
    if t: return t,'typed',([] if key(t)==key(model) else [f"MATERIAL prints the typed {t!r}; the model says {model!r}"]),model
    return (model,'model',[],model) if model else ('',None,[],'')

def apply_material(spec):
    """resolve the part's material (resolve_material), write what prints back to spec['material'] and remember where it came
    from for the check report (spec['_material_src'], ['_material_notes'], ['_model_material']). Returns the text."""
    text,src,notes,model=resolve_material(spec)
    for n in notes: print(f"NOTE: {spec.get('pn')}: {n} (DRAWING-RULES 42)")
    spec['material']=text; spec['_material_src']=src; spec['_material_notes']=notes; spec['_model_material']=model
    return text

def _tol_num(v,inch):
    s=f"{v:.6f}".rstrip('0').rstrip('.')
    return s[1:] if inch and s.startswith('0.') else s

# DRAWING-RULES 58: the processes a part can name in its process note (spec `process`, several allowed, e.g.
# 'laser, press_brake' or 'PROCESS: MJF, PA12'). key -> (choice label, kind, whole-word pattern). The kind picks the
# tolerance block; the keys are the saved answer to the process question (the same names everywhere).
# Order matters where words overlap: the first pattern that matches at a spot wins ('printed circuit' is a PCB,
# 'laser engraved' a mark, 'CO2 laser' and 'CNC router' not a fiber laser or a mill).
PROCESSES={
    # the tool itself, a punch or die for a press brake, never a part bent on one: before 'punch' and 'press_brake', whose words it holds
    'brake_die':('Press brake punch or die (the tooling itself)','die',r'(?:PRESS[\s_-]?)?BRAKE[\s_-]?(?:DIES?|PUNCH(?:ES)?|TOOL(?:S|ING)?)'),
    'pcb':('Printed circuit board (PCB)','pcb',r'PCBA?|PRINTED[\s-]?CIRCUIT(?:[\s-]?BOARDS?)?|FR[\s-]?4'),
    'harness':('Cable or wire harness','harness',r'(?:WIRE|CABLE)[\s_-]?HARNESS(?:ES)?|HARNESS(?:ES)?|CABLE[\s-]?ASSEMBL(?:Y|IES)'),
    'laser_engrave':('Laser engraving / marking (marks only)','mark',r'LASER[\s_-]?(?:ENGRAV(?:E|ED|ING)|MARK(?:ED|ING)?)|ENGRAV(?:E|ED|ING)'),
    'co2_laser':('CO2 laser cut (non-metals)','cut',r'(?:CNC[\s-]+)?(?:CO2[\s_-]?LASER(?:[\s-]?CUT)?|CO2)'),
    'router':('CNC router cut (non-ferrous sheet, plastics, wood)','cut',r'(?:CNC[\s-]?)?ROUT(?:ER|ED|ING)(?:[\s-]?CUT)?'),
    'plasma':('Plasma cut','cut',r'(?:CNC[\s-]+)?PLASMA(?:[\s-]?CUT)?'),
    'laser':('Fiber laser cut (metal)','cut',r'(?:CNC[\s-]+)?(?:FIBER[\s-]?)?LASER(?:[\s-]?CUT)?'),
    'waterjet':('Waterjet cut','cut',r'(?:CNC[\s-]+)?WATER[\s-]?JET(?:[\s-]?CUT)?'),
    'punch':('Punched (turret punch)','cut',r'(?:CNC[\s-]+)?PUNCH(?:ED)?'),
    'press_brake':('Press brake (cut and bent sheet metal)','bent',r'PRESS[\s_-]?BRAKE(?:D)?|BRAKE[\s-]?FORMED|BENT'),
    'welded_sheet':('Welded sheet metal: cut, bent and welded','welded',r'WELDED[\s_-]?SHEET(?:[\s_-]?METAL)?|SHEET[\s_-]?METAL[\s_-]?WELDMENTS?'),
    'large_weldment':('Large weldment','welded',r'LARGE[\s_-]?WELDMENTS?'),
    # welded, kind not said: never a choice and never a block of its own; the user is asked which of the two above
    'weldment':('Welded, kind not said','welded',r'(?:HAND[\s-]?)?WELD(?:ED|MENT|MENTS|ING)?'),
    'fdm':('3D print, FDM / FFF','printed',r'FDM|FFF'),
    'mjf':('3D print, MJF','printed',r'MJF|(?:HP[\s-]?)?MULTI[\s-]?JET(?:[\s-]?FUSION)?'),
    'sls':('3D print, SLS','printed',r'SLS'),
    'sla':('3D print, SLA resin','printed',r'SLA'),
    'printed':('3D print, process not named','printed',r'3D[\s-]?PRINT(?:ED|ING)?|PA[\s-]?12|PRINTED'),
    'turn':('CNC turning (lathe)','machined',r'TURN(?:ED|ING)?|LATHE'),
    'mill':('CNC milling, 3- to 5-axis','machined',r'(?:CNC[\s-]?)?MILL(?:ED|ING)?|MULTI[\s-]?AXIS|[345][\s-]?AXIS|MACHIN(?:ED|ING)|CNC'),
    'saw':('Sawn to length and drilled (bar, tube)','machined',r'SAW(?:N|ED|ING)?(?:[\s-]?CUT)?'),
    'generic':('Generic (assemblies, anything that fits no other)','generic',r'GENERIC|ASSEMBL(?:Y|IES)'),
}
_BRAKE_DIE=re.compile(rf"(?<![A-Za-z0-9])(?:{PROCESSES['brake_die'][2]})(?![A-Za-z0-9])",re.I)
_PROC_RE=re.compile('|'.join(f'(?P<{k}>{v[2]})' for k,v in PROCESSES.items()).join(('(?<![A-Za-z0-9])(?:',')(?![A-Za-z0-9])')),re.I)
# when a note names several, the template follows the strongest kind (a cut, bent and welded part is a weldment)
_KIND_ORDER=('welded','bent','pcb','harness','printed','cut','machined','generic')

def process_keys(process=None):
    """the PROCESSES keys a process note names, in the order written, each once ([] when none)."""
    out=[]
    for m in _PROC_RE.finditer(str(process or '')):
        k=m.lastgroup
        if k not in out: out.append(k)
    return out

# a cut note that also names machining (machined, CNC, milled, turned ...) or a tube is not a flat part that is only
# cut: it keeps the machined block. CNC right before a cutting word ('CNC PLASMA CUT', 'CNC laser', 'CNC router')
# names a CNC cutting table, so it stays a cut (the cutting patterns take that CNC in).
_TUBE=re.compile(r'(?<![A-Za-z0-9])TUB(?:E|ES|ING)(?![A-Za-z0-9])',re.I)

def _machined_cut(process,keys):
    kinds={PROCESSES[k][1] for k in keys}
    return 'cut' in kinds and ('machined' in kinds or bool(_TUBE.search(str(process or ''))))

def process_kind(process=None):
    """the part type a spec `process` (a key, a word or the whole process note) names (DRAWING-RULES 58): 'welded',
    'bent', 'pcb', 'harness', 'printed', 'cut', 'machined' or 'generic' (the strongest when several are named; a note
    with only marks is 'generic'), else the text itself, lowered (e.g. 'purchased'), '' when not set."""
    keys=process_keys(process); kinds={PROCESSES[k][1] for k in keys}
    if _machined_cut(process,keys): kinds.discard('cut'); kinds.add('machined')
    for k in _KIND_ORDER:
        if k in kinds: return k
    if 'die' in kinds: return 'machined'      # a die that names no other step is milled and ground
    if 'mark' in kinds: return 'generic'
    return str(process or '').strip().lower()

_BOUGHT=re.compile(r'(?<![A-Z0-9])(PURCHASED|BOUGHT(?:[ -]OUT)?|OFF[ -]THE[ -]SHELF|COTS|VENDOR PART|CATALOG(?:UE)? PART)(?![A-Z0-9])',re.I)

def bought(process=None):
    """does the process note say nobody here makes this part, and name no step that does?"""
    return not process_keys(process) and bool(_BOUGHT.search(str(process or '')))

_CUT_KEYS=('co2_laser','router','plasma','laser','waterjet','punch')

def cut_process(process=None):
    """the cutting process a process note names ('laser', 'co2_laser', 'router', 'plasma', 'waterjet', 'punch'), or
    None. A flat part that is only cut (no bends) gets the sheet metal block without its bend rows (DRAWING-RULES 58).
    None too when the note also names machining or a tube: not a flat part only cut."""
    if _machined_cut(process,process_keys(process)): return None
    for k in process_keys(process):
        if k in _CUT_KEYS: return k
    return None

def printed_process(process=None):
    """the 3D printing process a note names ('fdm', 'mjf', 'sls', 'sla', 'printed' when not named), or None."""
    for k in process_keys(process):
        if PROCESSES[k][1]=='printed' and k!='printed': return k
    return 'printed' if 'printed' in process_keys(process) else None

# material families where accepted practice differs (DRAWING-RULES 58): machined plastics and wood hold looser than metal
_PLASTIC=re.compile(r'(?<![A-Za-z0-9])(PLASTIC|ABS|PLA|PETG|ASA|NYLON|PA[\s-]?\d{1,2}|POM|ACETAL|DELRIN|UHMW(?:PE)?|HDPE|LDPE|'
                    r'POLY\w*|PTFE|TEFLON|PEEK|PEI|ULTEM|PC|ACRYLIC|PMMA|PVC|G[\s-]?10|FR[\s-]?4|GAROLITE|PHENOLIC|TPU|NORYL)(?![A-Za-z0-9])',re.I)
_WOOD=re.compile(r'(?<![A-Za-z0-9])(WOOD|PLYWOOD|MDF|HDF|HARDBOARD|BIRCH|OAK|MAPLE|PINE|BAMBOO)(?![A-Za-z0-9])',re.I)

def material_kind(material=None):
    """'plastic', 'wood' or 'metal' (anything else named), None when no material is set."""
    t=str(material or '').strip()
    if not t: return None
    if _WOOD.search(t): return 'wood'
    if _PLASTIC.search(t): return 'plastic'
    return 'metal'

# the owner, 2026-12-22: before a part's first drawing the user is asked how it is made, so the right template and
# tolerance block are used (DRAWING-RULES 58a). Each answer names one route; the label is the card choice.
PROCESS_ROUTES={
    'machined':'machined (CNC milled or turned)',
    'printed':'3D printed (MJF, FDM, SLS, SLA ...)',
    'cut':'cut only, flat (laser, plasma, waterjet or punch)',
    'bent':'cut and bent (sheet metal)',
    'welded':'cut, bent and welded (weldment)',
    'other':'other (generic tolerance block)',
}
_B=r'(?<![A-Za-z0-9])(%s)(?![A-Za-z0-9])'   # whole words; '_' counts as a gap, so spec keys like press_brake match
_WELDED=re.compile(_B%r'WELD(?:ED|ING|MENT)?',re.I)
_BENT=re.compile(_B%r'BENT|BENDS?|BENDING|FORMED|BRAKED?|PRESS[\s_-]?BRAKE|SHEET[\s_-]?METAL',re.I)
_CUT_METHOD=re.compile(_B%r'LASER|PLASMA|WATER[\s_-]?JET|PUNCH(?:ED)?|ROUTER|ROUTED|CO2|ENGRAV(?:E|ED|ING)',re.I)
_CUT_WORD=re.compile(_B%r'CUT',re.I)
_MACHINED_WORD=re.compile(_B%r'MILL|MILLING|MILLED|TURN|TURNING|TURNED|LATHE|MACHINED|CNC|SAW|SAWN|SAWED|SAWING',re.I)
_SAWN=re.compile(_B%r'SAW|SAWN|SAWED|SAWING',re.I)   # 'saw cut' is sawn, not cut from sheet
# the cut methods a cut-only part names (same keys as the per-process tolerance blocks)
CUT_METHODS=('router','plasma','laser','co2_laser','laser_engrave','waterjet','punch')

class ProcessQuestion(ValueError):
    """the drawing cannot go on until the user says how the part is made (DRAWING-RULES 58a): ask on a decision card,
    best guess first, then re-run with the answer in spec 'process' and spec 'process_confirmed': True.
    .key = the spec key the answer goes in; .choices = the card's choices."""
    def __init__(self,msg,choices,key='process'):
        super().__init__(msg+' Ask the user (decision card, best guess first), then set spec '+repr(key)
                         +" and spec 'process_confirmed': True. Choices: "+'; '.join(map(str,choices)))
        self.key=key; self.choices=list(choices)

class ProcessMismatch(ValueError):
    """the confirmed process note names another template than the one being drawn (DRAWING-RULES 58a)."""

def process_route(process=None):
    """which template a process note (spec `process`) picks: 'welded' (cut, bent and welded: the weldment template),
    'bent' (cut and bent: the sheet metal template), 'cut' (flat, only cut), 'printed', 'machined', 'other' (any other
    words: the generic block), or None when the note is empty (DRAWING-RULES 58a)."""
    t=str(process or '').strip()
    if not t: return None
    if 'brake_die' in process_keys(t):      # its own words (PRESS BRAKE, PUNCH) name no bend and no cut; the other steps count as always
        t=_BRAKE_DIE.sub(' ',t); return process_route(t) if process_keys(t) else 'machined'
    if _WELDED.search(t): return 'welded'
    if _BENT.search(t): return 'bent'
    if process_kind(t)=='printed': return 'printed'
    if _CUT_METHOD.search(t) or (_CUT_WORD.search(t) and not _SAWN.search(t)): return 'cut'
    if _MACHINED_WORD.search(t): return 'machined'
    return 'other'

# what each drawing call draws: 'part' (make_part, no sheet_metal), 'sheet_metal' (make_part with sheet_metal),
# 'weldment' (sheetmetal.make_weldment); the routes each one accepts
_ROUTES_FOR={'part':('machined','printed','cut','other'),'sheet_metal':('bent',),'weldment':('welded',)}
_DRAW_WITH={'machined':"part.make_part",'printed':"part.make_part",'cut':"part.make_part",'other':"part.make_part",
            'bent':"part.make_part with a 'sheet_metal' spec",'welded':"sheetmetal.make_weldment"}

def first_drawing(rev=None):
    """True when the part has no released letter past A yet, so this may be its first drawing (DRAWING-RULES 58a)."""
    r=str(rev or '').strip().upper().split('.')[0]
    return r in ('','-','A','1')

def process_choices():
    """the first-drawing question's choices: every PROCESSES key with its label, e.g. 'laser (Fiber laser cut
    (metal))'. The answer saves the key(s) in spec 'process', several allowed ('laser, press_brake')."""
    return [f"{k} ({v[0]})" for k,v in PROCESSES.items() if k!='weldment']

def check_process(spec,template,rev=None):
    """DRAWING-RULES 58a. Before a part's first drawing the user says how it is made (spec 'process', with
    'process_confirmed': True once the user answered), so the right template and tolerance block are used.
    A first drawing with no confirmed process raises ProcessQuestion. A confirmed process must fit the template being
    drawn (ProcessMismatch otherwise); a cut-only part must name its cut method. A later drawing of a part never asked
    goes on with a warning. Assemblies are never asked: their block comes from their parts (58e).
    Returns dict(process_route, process_confirmed) for the check report."""
    pn=spec.get('pn'); p=spec.get('process'); route=process_route(p)
    ok=bool(spec.get('process_confirmed'))
    choices=process_choices()
    if not ok:
        if first_drawing(rev):
            raise ProcessQuestion(f"{pn}: how is this part made? The answer picks its template and tolerance block "
                                  f"(process note now: {p!r}; save the key, several allowed, e.g. 'laser, press_brake').",choices)
        print(f"WARNING: {pn}: process not confirmed by the user (process note {p!r}); later drawing, going on "
              "(DRAWING-RULES 58a)")
        return dict(process_route=route,process_confirmed=False)
    if route is None:
        raise ProcessQuestion(f"{pn}: 'process_confirmed' is set but the process note is empty.",choices)
    if route not in _ROUTES_FOR[template]:
        raise ProcessMismatch(f"{pn}: the process note {p!r} means {PROCESS_ROUTES[route]}; draw it with "
                              f"{_DRAW_WITH[route]}, not this template (DRAWING-RULES 58a)")
    q=weld_kind_question(p,pn)   # welded: which of the two kinds picks the block
    if q: raise q
    if route=='cut' and template=='part' and not _CUT_METHOD.search(str(p)):
        raise ProcessQuestion(f"{pn}: cut only, but the process note {p!r} names no cut method.",CUT_METHODS)
    return dict(process_route=route,process_confirmed=True)

# One simple tolerance block for every process (DRAWING-RULES 58): .X / .XX / .XXX rows (mm: X / X.X / X.XX),
# ANGLES ±1°, ASME Y14.5; angles in whole degrees only.
# The owner, 2026-12-26: defaults by decimal places, whatever the part size, in the numbers people normally use, looser
# only where a process cannot hold them. Each row has a named shop or engineering source (the table in DRAWING-DETAILS
# 58); this replaces the 2026-12-22 rule that every row is a value from an ISO general-tolerance class.
# How a row was filled from its source: from a range, .XX takes the looser end and .XXX the tighter; from one number,
# .XXX takes it and .XX is the next looser two-decimal step; .X is the smallest one-decimal value still looser than .XX.
# The owner, 2026-12-28 and 2026-12-29: ±2 on a whole mm is far too loose; the rows match what other shops publish. So a
# whole mm takes ±1 where the shops' numbers are under 1 mm, and ±0.5 on the CAD and nylon XY rows (his numbers, which shops
# hold). Each value is kept here in mm; the inch block prints it converted and rounded to the row's decimals, never under
# ±.1 on .X, because the next one-decimal step down is ±0.
TOL_STD={   # mm: (X, X.X, X.XX)                 inch .X / .XX / .XXX
    'CAD':(0.5,0.25,0.13),           # .1 / .01 / .005   machined metal, unnamed; router, thin laser, thin punch
    'CUT .010':(1.0,0.5,0.25),       # .1 / .02 / .010   laser 1/4 in and up, waterjet, saw, machined plastic or wood
    'PUNCH .015':(1.0,0.5,0.38),     # .1 / .02 / .015   punch over .13 in
    'BENT':(1.0,0.5,0.25),           # .1 / .02 / .010   sheet metal and bar bent on a press brake with a die
    'ROUGH':(2.0,1.5,0.76),          # .1 / .06 / .030   welded sheet metal, plasma
    'LARGE WELDMENT':(5.0,3.2,1.6),  # .2 / .13 / .063   large weldments
    # 3D prints, one block per print method (the owner, 2026-12-26): width and length (XY, within a layer) and height
    # (Z, across the layers, the build direction) hold differently. PRINT_Z gives each method's height row.
    'NYLON Z':(1.0,0.6,0.42),        # .1 / .02 / .017   nylon by SLS, or with no method named: height
    'PRINT XY':(0.5,0.4,0.3),        # .1 / .02 / .012   SLS, SLA, and nylon with no method named: width and length
    'FDM XY':(1.0,0.8,0.5),          # .1 / .03 / .020   FDM and a print whose method is not named: width and length
    'SLA Z':(2.0,0.8,0.64),          # .1 / .03 / .025   SLA: height
    'MJF':(0.5,0.4,0.3),             # .1 / .02 / .012   MJF in any material, the same in every direction, or a percent of the size (the owner, 2027-01-01)
    'LAYER Z':(2.0,1.0,0.89),        # .1 / .04 / .035   SLS, FDM and unnamed: height (FDM's is an estimate, no source)
}
# Which row each process takes. Another tolerance is the engineer's to put beside its own dimension, never the program's.
TOL_CLASS={
    'generic':'CAD',              # anything that names no process; an assembly takes its parts' loosest rows (asm_rows)
    'mill':'CAD','turn':'CAD',    # machined metal
    'router':'CAD','laser':'CAD','co2_laser':'CAD','punch':'CAD',   # laser and punch: thin stock, see THICK_CUT
    'pcb':'CAD',                  # as an assembly of parts that name no process: board drawings show assembled boards, not bare ones (the owner, 2026-12-30)
    'brake_die':'CAD',            # machined metal; its ground surfaces: GROUND_TOL
    'waterjet':'CUT .010',
    'press_brake':'BENT',
    'welded_sheet':'ROUGH','plasma':'ROUGH',
    'saw':'CUT .010',             # the same numbers as bent: a sawn and bent bar is bent metal like any other (the owner, 2027-01-01)
    'large_weldment':'LARGE WELDMENT',
    'mjf':'MJF','sls':'PRINT XY','sla':'PRINT XY','fdm':'FDM XY','printed':'FDM XY',   # width and length; height: PRINT_Z
}
PRINT_Z={'mjf':'MJF','sls':'LAYER Z','sla':'SLA Z','fdm':'LAYER Z','printed':'LAYER Z'}
SOFT_CLASS='CUT .010'         # machined plastics and wood
NYLON_KEYS=('sls','printed')   # prints that take NYLON Z (and PRINT XY) when the material or the note says nylon
PRINT_PERCENT={'MJF':0.3,'PRINT XY':0.3,'FDM XY':0.5}   # a print's tolerance grows with its size: this percent of it, when that is more than the row
_NYLON=re.compile(r'(?<![A-Za-z0-9])(?:NYLON|POLYAMIDE|PA[\s-]?\d{1,2})(?![0-9])',re.I)
# thicker stock: key -> (thickness in inches, True when that thickness itself is already the thicker row, the row).
# Laser and CO2 laser change at 1/4 in (1/4 itself is thicker); punch changes over .13 in. Waterjet, plasma and a
# router keep their row at any thickness.
THICK_CUT={'laser':(0.25,True,'CUT .010'),'co2_laser':(0.25,True,'CUT .010'),'punch':(0.13,False,'PUNCH .015')}
ANGLE_TOL_LONG=2.0            # sheet metal bends longer than 24 in (spec long_bends)
_DEC_SKIP=('laser_engrave','harness')   # marks only / harness block of its own
WELD_KINDS=('welded_sheet','large_weldment')

def weld_kind_question(process=None,pn=None):
    """a ProcessQuestion when the process note says welded but not which kind (DRAWING-RULES 58a): welded sheet metal and
    large weldments have different tolerance blocks, and the program never guesses which one a part is. None otherwise."""
    keys=process_keys(process)
    if 'weldment' not in keys or any(k in keys for k in WELD_KINDS): return None
    return ProcessQuestion(f"{pn+': ' if pn else ''}the process note {process!r} says welded, but not which kind: welded sheet metal or a "
                           "large weldment. They have different tolerance blocks.",[f"{k} ({PROCESSES[k][0]})" for k in WELD_KINDS])

def print_keys(process=None):
    """the 3D print methods a process note names, for the block's rows: the method itself ('mjf', 'sls', 'sla', 'fdm'), and
    'printed' only when no method is named ('PROCESS: MJF, PA12' is MJF, not also an unnamed print)."""
    ks=[k for k in process_keys(process) if k in PRINT_Z]
    return [k for k in ks if k!='printed'] or ks

def tol_classes(process=None,material=None,t_mm=None,axis='z'):
    """the TOL_STD rows a process note's block is made from (DRAWING-RULES 58), in TOL_STD order: one per named process
    (none named: the generic one), one more for machined plastic or wood and for a laser or punch cut in thicker stock.
    A 3D print gives its height row (axis 'z', the looser one, so right for any size when the build direction is not
    known) or its width and length row (axis 'xy'). A note that says welded without the kind raises ProcessQuestion."""
    q=weld_kind_question(process)
    if q: raise q
    pk=print_keys(process)
    keys=[k for k in process_keys(process) if k in TOL_CLASS and (k not in PRINT_Z or k in pk)]
    nylon=bool(_NYLON.search(f'{material or ""} {process or ""}'))
    def row(k):
        if k in NYLON_KEYS and nylon: return 'NYLON Z' if axis=='z' else 'PRINT XY'
        return PRINT_Z[k] if k in PRINT_Z and axis=='z' else TOL_CLASS[k]
    cls={row(k) for k in keys} or {TOL_CLASS['generic']}
    if material_kind(material) in ('plastic','wood') and process_kind(process) in ('machined','generic',''):
        cls.add(SOFT_CLASS)
    for k in keys:
        if t_mm is not None and k in THICK_CUT:
            lim,incl,row=THICK_CUT[k]; lim*=MM_PER_IN
            if t_mm>lim+1e-9 or (incl and t_mm>=lim-1e-6): cls.add(row)
    return tuple(c for c in TOL_STD if c in cls)

def mm_rows(process=None,material=None,t_mm=None,axis='z'):
    """the mm block's (X, X.X, X.XX) values, from TOL_STD; several processes: the loosest of each row, so no
    step is held tighter than it can make. axis: a 3D print's height ('z') or width and length ('xy') rows."""
    rows=[TOL_STD[c] for c in tol_classes(process,material,t_mm,axis)]
    return tuple(max(r[i] for r in rows) for i in range(3))

ASM_UNKNOWN='press_brake'      # an assembly's made part with no process given counts as bent sheet metal, never as the tightest row

_BOUGHT_ROW=re.compile(_BOUGHT.pattern+r'|(?<![A-Z0-9])OTS(?![A-Z0-9])|OFF.THE.SHELF',re.I)

def asm_part(it):
    """how a BOM row's part is made, for its assembly's tolerance block: (process, material); process None when nobody said. None for
    a row that sets no tolerance: a fastener, a bought part (its maker's own tolerance) and a harness (its own length block). The word
    assembly says what it is, not how it is made."""
    import fasteners
    pr=it.get('process'); pr=', '.join(map(str,pr)) if isinstance(pr,(list,tuple)) else str(pr or '').strip()
    mat=str(it.get('mat') or '').strip()
    if not pr:
        if fasteners.is_fastener(it) or str(it.get('mfr') or '').strip() or _BOUGHT_ROW.search(mat): return None
        if process_keys(mat): pr=mat      # the material says it: 'PA12, MJF'
    keys=process_keys(pr)
    if keys and all(k in _DEC_SKIP for k in keys) or not keys and _BOUGHT_ROW.search(pr): return None
    if keys==['generic'] and not re.search('GENERIC',pr,re.I): return None,mat or None      # 'ASSEMBLY': nobody said how its parts are made
    q=weld_kind_question(pr,it.get('pn'))
    if q: raise q
    return (pr if any(k in TOL_CLASS for k in keys) else None),mat or None

_OWN_ROW=re.compile(r'(?<![\w.])(X?)(?:\.(X{1,3}))?\s*(?:±|\+/-)\s*(\d*\.?\d+)(?!\s*°)')

def own_rows(tol,pn=None):
    """the mm (X, X.X, X.XX) values of an engineer's own block text (a BOM row's 'tol', the same text as on the part's drawing),
    inches converted (.X, .XX, .XXX). A row it leaves out takes the next coarser one it has, else the finest. No readable row stops."""
    u=tol_units(tol); inch=u=={'in'}; got={}
    for whole,dec,v in _OWN_ROW.findall(str(tol).upper()):
        if not (whole or dec): continue
        i=len(dec)-(1 if inch else 0)
        if inch and i==0 and float(v)<=.1: continue      # ±.1 is the smallest step one decimal of an inch has, not a mm number
        if 0<=i<3: got[i]=float(v)*(MM_PER_IN if inch else 1)
    if not got or len(u)!=1:
        raise ValueError(f"{pn}: the BOM row's 'tol' has no readable rows or units; give the block as it is on the part's drawing (DRAWING-RULES 58e)")
    return tuple(next((got[j] for j in range(i,-1,-1) if j in got),max(got.values())) for i in range(3))

def asm_rows(items):
    """an assembly's mm rows: each the loosest of the parts in it, so the assembly never asks for more than a part in it holds
    (the owner, 2027-01-01; DRAWING-RULES 58e). A laser or punch cut counts as thick stock, because the parts list gives no
    thickness. No made part: the generic row."""
    rows=[TOL_STD[TOL_CLASS['generic']]]
    for it in items or []:
        if it.get('tol'): rows.append(own_rows(it['tol'],it.get('pn'))); continue      # the engineer's own block on that part
        p=asm_part(it)
        if p: rows.append(mm_rows(p[0] or ASM_UNKNOWN,p[1],1000.0))
    return tuple(max(r[i] for r in rows) for i in range(3))

def asm_unknown(items):
    """the BOM rows whose part is made but nobody said how: their tolerance is a guess (ASM_UNKNOWN)."""
    return [dict(item=it.get('item'),pn=it.get('pn')) for it in items or [] if not it.get('tol') and (asm_part(it) or ('x',))[0] is None]

def _in_rows(mm):
    """mm rows as the inch block prints them: converted and rounded (half up) to 1, 2 and 3 decimals, .X never under .1."""
    x,xx,xxx=(math.floor(v/MM_PER_IN*10**d+0.5+1e-9)/10**d for v,d in zip(mm,(1,2,3)))
    return max(x,.1),xx,xxx

def dec_rows(process=None,material=None,t_mm=None,axis='z'):
    """the inch block's (.X, .XX, .XXX) values: the mm rows converted and rounded (half up) to 1, 2 and 3 decimals,
    so both blocks allow the same amount per row; .X is never under .1 (a whole mm holds ±0.5, one decimal of an inch cannot)."""
    return _in_rows(mm_rows(process,material,t_mm,axis))

def _mm_tol(v,d):
    """a mm tolerance with its row's decimals, or more when the value needs them (±0.5 on the X row, ±0.25 on X.X)."""
    return f"±{v:.{max(d,len(f'{v:g}'.partition('.')[2]))}f}"

# harness wire / cable length: plus only (never short); bands: up to (in, mm), plus (in, mm); last band is a percent
HARNESS_LEN=(((12,300),(1.0,25)),((60,1500),(2.0,50)),((120,3000),(4.0,100)),((300,7500),(6.0,150)),(None,(5,5)))
# breakouts, labels, ties and other positions along a run: ± half the length band (same total spread)
HARNESS_POS=(((12,300),(.50,13)),((60,1500),(1.0,25)),(None,(2.0,50)))
GROUND_TOL=(.0008,0.02)   # a press brake punch or die: its ground surfaces (DRAWING-RULES 58d)
ENGRAVE_POS=(.020,0.5)    # laser engraved / marked text and logos: position of the mark

def _shop_num(v,k,dec=3):
    """a shop-block value: inches with dec decimals and no leading zero (.020, .50), mm as typed (0.08, 1.0)."""
    if k=='in': return f"{v:.{dec}f}".lstrip('0') if v<1 else f"{v:.{dec}f}"
    s=_tol_num(v,False); return s if '.' in s else s+'.0'

def _rows(title,rows,head):
    return '\n'.join([head,title]+rows+["INTERPRET PER ASME Y14.5-2018"])

def harness_tol_block(k):
    """harness block (DRAWING-RULES 58): wire / cable length plus only (never short) by length band, positions along
    a run ± half the length tolerance; short, like the other blocks."""
    i=0 if k=='in' else 1; n=lambda v:f"{v:g}"
    ln=[f"TO {n(up[i])} +{n(tol[i])}" if up else f"OVER {n(lo[i])} +{n(tol[i])}%" for (up,tol),lo in
        zip(HARNESS_LEN,[None]+[u for u,_ in HARNESS_LEN[:-1]])]
    return _rows("HARNESS TOLERANCES:",["  LENGTH (NEVER SHORT): "+'  '.join(ln[:2]),'    '+'  '.join(ln[2:]),
                                        "  POSITIONS: ± HALF THE LENGTH TOLERANCE"],_UNIT_HEAD[k])

def engrave_line(k):
    return f"ENGRAVED MARKS: POSITION ±{_shop_num(ENGRAVE_POS[0 if k=='in' else 1],k)}"

_UNIT_HEAD={'in':"DIMENSIONS ARE IN INCHES",'mm':"DIMENSIONS ARE IN MILLIMETERS"}

def with_engrave(block,process=None,u=None):
    """add the engraved-marks line (before the ASME line) when the process note names laser engraving / marking."""
    k=units_key(u) or UNITS
    if k is None or 'laser_engrave' not in process_keys(process) or 'ENGRAVED MARKS' in block: return block
    lines=block.split('\n'); at=len(lines)-1 if lines[-1].startswith('INTERPRET') else len(lines)
    return '\n'.join(lines[:at]+[engrave_line(k)]+lines[at:])

def is_brake_die(process=None):
    """True when the part is a press brake punch or die itself, not a part whose note only says which die bends it."""
    return 'brake_die' in process_keys(process) and process_route(process) in ('machined','cut')

def ground_line(k):
    return f"GROUND SURFACES ±{_shop_num(GROUND_TOL[0 if k=='in' else 1],k,4)}"

def with_ground(block,process=None,u=None):
    """add the ground-surfaces line (before the angle row) when the process note names a press brake punch or die (DRAWING-RULES 58d)."""
    k=units_key(u) or UNITS
    if k is None or not is_brake_die(process): return block
    lines=block.split('\n'); at=next(i for i,l in enumerate(lines) if l.strip().startswith('ANGLES'))
    return '\n'.join(lines[:at]+['  '+ground_line(k)]+lines[at:])

def die_notes_missing(process,notes):
    """what a press brake punch or die's notes do not say, in plain words (DRAWING-RULES 58d): the hardness, which surfaces are
    ground, the largest load. Only the engineer has the values, so the drawing never fills them in. [] for any other part."""
    if not is_brake_die(process): return []
    t=' '.join(str(n) for n in notes or []).upper()
    return [w for w,q in (('its hardness',r'\bHRC\b|\bRC\b|HARDNESS|HARDEN'),('which surfaces are ground',r'\bGR(?:IND|OUND)\b'),
                          ('its largest load',r'\bMAX(?:IMUM)?\.? LOAD|\bLOAD (?:LIMIT|RATING)|\bTONS?\b|\bKN\b')) if not re.search(q,t)]

def refuse_two_sets(spec):
    """a spec that still asks for the old MACHINED (MACH) column stops: every part has one set of tolerances, so a dimension marked as
    machined would print with the looser one and nobody would know (DRAWING-RULES 58b)."""
    dims=[d for s in [spec]+list(spec.get('extra_sheets') or []) for d in s.get('dims') or []]
    if spec.get('tol_sets') in (None,'shared') and not any(isinstance(o,dict) and o.get('mach') for d in dims for o in d): return
    raise ValueError(f"{spec.get('pn')}: spec 'tol_sets' and 'mach' are gone: the block has one set of tolerances, the looser of the part's processes. "
                     "Take them out; where a size must be tighter, the engineer types its tolerance beside it (DRAWING-RULES 58b)")

def made_from_note(spec):
    """the notes with 'MADE FROM <part number>.' added when the engineer splits a part over two drawings and this is the second
    (spec 'made_from': the part number of the first, the flat pattern or first process; DRAWING-RULES 58b)."""
    notes=list(spec.get('notes') or []); mf=str(spec.get('made_from') or '').strip()
    line=f"MADE FROM {mf}."
    return notes+[line] if mf and not any(line.rstrip('.') in str(n).upper() for n in notes) else notes

def finish_note(spec):
    """the notes with 'FINISH: <finish>.' added from spec 'finish': one picked from the finish list (finishes.py) or the engineer's own
    words, only when the engineer asked for it (DRAWING-RULES 43a; the finish is a note, the title block has no line for it). A FINISH
    note typed by hand stays; one that says something else stops."""
    from revcompare import finish_of
    import asked, finishes
    if spec.get('finish'): asked.need(spec,'finish')
    notes=list(spec.get('notes') or []); fin=finishes.text(spec.get('finish')).rstrip('.')
    typed=finish_of({},notes)
    if fin and typed and fin.upper() not in ' '.join(typed.split()).upper():
        raise ValueError(f"{spec.get('pn')}: the finish is {fin!r} but a note says FINISH: {typed!r}: one of them is wrong (DRAWING-RULES 43)")
    return notes+[f"FINISH: {fin}."] if fin and not typed else notes

def _pad(t,x):
    """t with spaces added until it is x mm wide at 1 mm text height, so columns line up in the sheet's font."""
    while _tw(t+' ',1.0)<=x: t+=' '
    return t

BUILD_AXES={'X':(1,0,0),'Y':(0,1,0),'Z':(0,0,1)}

def build_direction(spec):
    """the model direction a 3D print is built up in, from spec 'build_direction' ('+Z', 'Z', '-Y' ... a model axis, the
    engineer's word), as a unit vector; None when the spec gives none. The program never picks one (DRAWING-RULES 58c)."""
    v=(spec or {}).get('build_direction')
    if v in (None,''): return None
    m=re.fullmatch(r'\s*([+-]?)\s*([XYZ])\s*',str(v),re.I)
    if not m: raise ValueError(f"{(spec or {}).get('pn')}: spec 'build_direction' must be a model axis such as '+Z' or '-Y', got {v!r} (DRAWING-RULES 58c)")
    return np.array(BUILD_AXES[m.group(2).upper()],float)*(-1 if m.group(1)=='-' else 1)

_OWN_PERCENT=re.compile(r'(?:±|\+/-)\s*(\d*\.?\d+)\s*%')

def percent_line(parts):
    """the line under the rows for a print whose tolerance grows with its size, the loosest of the (process, material) pairs; [] when
    none does (DRAWING-RULES 58c). An assembly passes all its parts; one with the engineer's own block passes that text, which says it
    or doesn't (58e)."""
    p=[float(m) for q in parts if isinstance(q,str) for m in _OWN_PERCENT.findall(q)]
    p+=[PRINT_PERCENT[c] for q in parts if not isinstance(q,str) for c in tol_classes(*q,axis='xy') if c in PRINT_PERCENT]
    return [f"  OR ±{max(p):g}% OF SIZE IF LARGER"] if p else []

def print_columns(process=None,build_dir=False):
    """True when the block shows a 3D print's two columns, XY and Z: the note names a print that holds
    its height differently (not MJF) and the build direction is given."""
    return bool(build_dir) and any(PRINT_Z[k]!=TOL_CLASS[k] for k in print_keys(process))

def tol_block(u=None,process=None,material=None,t_mm=None,angle=None,build_dir=False,items=None):
    """the tolerance block for units u ('in' or 'mm'), the process note, the material and the thickness of a cut
    part (DRAWING-RULES 58): one simple block, .X / .XX / .XXX (mm: X / X.X / X.XX) with the values of each process
    (mm_rows, dec_rows), ANGLES ±1°, INTERPRET PER ASME Y14.5-2018. Harness: its own length block. Laser engraving adds a
    mark-position line. A press brake punch or die adds a ground-surfaces line (58d). Units not known: no unit line and no linear rows, only angles and the ASME line.
    A part made by more than one process gets one set, each row the loosest of its processes (DRAWING-RULES 58b).
    A 3D print whose build direction is given (build_dir) gets two columns, XY (width and length) and Z (height, along the
    build direction); with no build direction it gets one column, the height values (DRAWING-RULES 58c).
    An assembly (items: its BOM rows) takes the loosest of its parts in every row and in the angle (asm_rows, DRAWING-RULES 58e)."""
    if items and any(it.get('long_bends') for it in items): angle=max(angle or 0,ANGLE_TOL_LONG)
    k=units_key(u) or UNITS
    ang=f"  ANGLES ±{_tol_num(angle or ANGLE_TOL,False)}°"
    if k is None:
        return '\n'.join(["UNITS NOT SET: SEE MODEL","TOLERANCES:",ang,"INTERPRET PER ASME Y14.5-2018"])
    if process_kind(process)=='harness': return harness_tol_block(k)
    pct=percent_line([p for p in (str(it['tol']) if it.get('tol') else asm_part(it) for it in items) if p] if items is not None else [(process,material)])
    if print_columns(process,build_dir):   # a 3D print with its build direction: width and length, and height
        if k=='mm':
            cells=[(n,_mm_tol(a,d),_mm_tol(b,d)) for n,d,a,b in zip(('X','X.X','X.XX'),(0,1,2),mm_rows(process,material,t_mm,'xy'),mm_rows(process,material,t_mm,'z'))]
        else:
            f=lambda v,d:f"±{v:.{d}f}".replace('±0.','±.')
            cells=[(n,f(a,d),f(b,d)) for n,d,a,b in zip(('.X','.XX','.XXX'),(1,2,3),dec_rows(process,material,t_mm,'xy'),dec_rows(process,material,t_mm,'z'))]
        c1=_tw("TOLERANCES:",1.0)+1.6; c2=c1+max(_tw(a,1.0) for _,a,_b in cells)+2.4
        rows=[_pad(_pad('  '+n,c1)+a,c2)+b for n,a,b in cells]
        return with_engrave('\n'.join([_UNIT_HEAD[k],_pad(_pad("TOLERANCES:",c1)+'XY',c2)+'Z']+rows+pct+[ang,"INTERPRET PER ASME Y14.5-2018"]),process,k)
    mm=asm_rows(items) if items is not None else mm_rows(process,material,t_mm)
    x,xx,xxx=_in_rows(mm)
    if k=='mm':
        a,b,c=mm
        rows=[f"  X     {_mm_tol(a,0)}",f"  X.X   {_mm_tol(b,1)}",f"  X.XX  {_mm_tol(c,2)}"]
        head="DIMENSIONS ARE IN MILLIMETERS"
    else:
        rows=[f"  {p:<6}±{v:.{len(p)-1}f}".replace('±0.','±.') for p,v in (('.X',x),('.XX',xx),('.XXX',xxx))]
        head="DIMENSIONS ARE IN INCHES"
    return with_engrave(with_ground('\n'.join([head,"TOLERANCES:"]+rows+pct+[ang,"INTERPRET PER ASME Y14.5-2018"]),process,k),process,k)

DEFAULT_TOL=tol_block('in')   # the default block (inches); a metric drawing uses tol_block('mm', process)

class TolUnitsMismatch(ValueError):
    """a spec 'tol' block names other units than the sheet's."""

_TOL_MM=re.compile(r'MILLIMET|\bMM\b|ISO\s*2768',re.I)
_TOL_IN=re.compile(r'\bINCH(ES)?\b|\d\s*"',re.I)

def tol_units(text):
    """the units a tolerance block names: {'mm'}, {'in'}, both, or none (ISO 2768 counts as mm, unless the block
    says its rows are in inches)."""
    t=str(text or '')
    if re.search(r'ISO\s*2768-\w\s*\(IN INCHES\)',t,re.I) and not re.search(r'MILLIMET|\bMM\b',t,re.I): return {'in'}
    return ({'mm'} if _TOL_MM.search(t) else set())|({'in'} if _TOL_IN.search(t) else set())


def check_tol(tol,u=None):
    """raise TolUnitsMismatch when a spec 'tol' names other units than the sheet's (u); returns tol."""
    want=units_key(u) or UNITS; named=tol_units(tol)
    if want and named-{want}:
        raise TolUnitsMismatch(f"spec 'tol' names {'/'.join(units_label(x) for x in sorted(named-{want}))} but the sheet is in {units_label(want)}; "
                               f"fix the spec 'tol' or 'units' (DRAWING-RULES 43)")
    return tol

class BadSource(ValueError):
    """the spec 'source' is not a model file name."""

_SOURCE_OK=re.compile(r'^[^\s].*\.[A-Za-z0-9]{1,8}$')

def source_name(src):
    """the SOURCE box value: the model file's name and extension only (folders dropped). '' stays ''.
    Raises BadSource for text that is not a file name, e.g. extra words after the extension."""
    s=re.split(r'[\\/]',str(src or '').strip())[-1].strip()
    if s and not _SOURCE_OK.match(s):
        raise BadSource(f"spec 'source' must be the model file name with its extension (e.g. bracket.step), got {src!r}")
    return s

# ---- printed sizes (DRAWING-RULES 50a): the drawing never picks a precision. A size prints the model's own number.
NORMAL_PLACES={'in':2,'mm':1}    # what a size with no exact number is rounded to; never a fill: 10 prints 10 (the owner, 2026-12-25)
EXACT_PLACES={'in':4,'mm':3}     # the most decimals a model size is read as an exact number with
ROW_PLACES={'in':3,'mm':2}       # the finest row of the simple tolerance block (DRAWING-RULES 58)
TYPED=[]        # the sizes typed by the engineer, for the drawing being made (typed.py); [] when nothing says
SHOWN={}        # how the CAD program shows sizes in this model (typed.shown): {} when nothing says
PRINTED={}      # every size printed, {text: decimals}: size_checks lists the ones the tolerance block has no row for
PLAIN=set()     # sizes whose source says nothing about decimals: printed with no zero added, and listed
SHOWN_LESS={}   # {printed: the model's or the typed number}, where the program shows fewer decimals than that
TYPED_CLASH=set()   # sizes typed twice with different decimals: the fewer are printed
ADDED=[]        # the zeros the engineer adds on this drawing (typed.added)
PLACE={}        # the dimension being printed: view, axis, name, at (placed)
SEEN={}         # every size printed so far, {(sign, text): (value, clean)}, to say what the model has instead
WARNED=[]       # what the build warned about that has no report entry of its own: {rule, text, when} (warned)
WRONG={}        # hand-typed sizes that are not the model's, {(text, typed): the model's}: they stop the drawing (check_typed)

@contextlib.contextmanager
def printed_sizes(typed=(),more=(),shown=None):
    """what one drawing's numbers are looked up in: the typed sizes, the zeros the engineer adds on it (typed.added), how the CAD
    program shows sizes (typed.shown); and the lists its checks report. Put back after it."""
    lists,sets=(TYPED,ADDED,WARNED),(SHOWN,PRINTED,PLAIN,SHOWN_LESS,TYPED_CLASH,SEEN,WRONG); old=[x.copy() for x in lists+sets]
    TYPED[:]=typed; ADDED[:]=more; WARNED[:]=[]
    for live in sets: live.clear()
    SHOWN.update(shown or {})
    try: yield
    finally:
        for live,was in zip(lists,old): live[:]=was
        for live,was in zip(sets,old[len(lists):]): live.clear(); live.update(was)

def warned(rule,text,pn=None,when='review'):
    """print a WARNING and put it in the check report, so the gate (drawing/gate.py, DRAWING-RULES 111) counts it. A warning that
    has its own list in the report is only printed. when: 'review', or 'release' for what only has to be right before release."""
    print(f"WARNING: {pn+': ' if pn else ''}{text} (DRAWING-RULES {rule})")
    w=dict(rule=str(rule),text=str(text),when=when)
    if w not in WARNED: WARNED.append(w)

@contextlib.contextmanager
def placed(**where):
    """which dimension the sizes printed inside are for (view, axis, name, at: point -> bool), so added zeros can pick one."""
    old=dict(PLACE); PLACE.update(where)
    try: yield
    finally: PLACE.clear(); PLACE.update(old)

_STOCK_TOL=re.compile(r'^\s*(\d+\s*GA\b|AL\s*\d{4}).*\(?\.\d+ ±',re.I)      # a stock line gives the mill's own thickness tolerance (rule 76), not a dimension's
SIGNS={None:'','distance':'','diameter':'⌀','radius':'R','depth':'↧','angle':'°'}
def added_places(v,n,kind,clean=5):
    """the decimals of a size v (in the drawing's units) that prints with n, after the zeros the engineer adds to it (DRAWING-RULES
    50c). Only the model's own number written longer is taken: a request it is not is left over, and check_typed stops the drawing."""
    sign=SIGNS.get(kind)
    if sign is None: return n
    SEEN[sign,places_text(v,n,clean)]=(v,clean)
    for r in ADDED:
        if r['sign']==sign and r['places']>=n and float(places_text(v,r['places'],clean))==r['value'] and all(
                (PLACE['at'](r['at']) if 'at' in PLACE else False) if k=='at' else PLACE.get(k)==r[k] for k in ('view','axis','name','at') if r.get(k) is not None):
            r['used']=True; n=max(n,r['places'])
    return n

def places_text(v,n,clean=5):
    """v with n decimals, rounded once; a half goes up (6.775 -> 6.78), as in the tolerance block and the gauge sizes. A CAD
    kernel gives 6.775 as 6.77499997, so what is under a hundred-thousandth of a mm is cleaned off first (clean: decimals kept,
    5 for mm, 7 for inches): two equal sizes never print differently."""
    from decimal import Decimal, ROUND_HALF_UP
    return str(Decimal(repr(round(float(v),clean))).quantize(Decimal(1).scaleb(-n),ROUND_HALF_UP))

def exact_places(x_mm,k):
    """how many decimals the model's size needs in unit k ('in' or 'mm') to be printed whole, or None when it has no exact
    number there (worked out from an angle or a bend, or made in the other unit). A fraction of an inch down to 1/64 takes 4
    places, as shop decimal charts print it (9/32 = .2813).
    Numbers finer than the tolerance block's last row are held to a millionth of a mm, so a worked-out size is not taken for
    one by luck."""
    per=MM_PER_IN if k=='in' else 1.0; v=float(x_mm)/per
    for n in range(EXACT_PLACES[k]+1):
        if abs(v-round(v,n))*per<(1e-5 if n<=ROW_PLACES[k] else 1e-6): return n
    if k=='in' and abs(v*64-round(v*64))*per/64<1e-6: return 4
    return None

def _as_shown(v,rule,clean=5):
    """decimals of v under a program's display setting {'decimals', 'zeros', 'min'}: all of them, or when it hides ending zeros
    only as many as v needs once rounded, never fewer than `min`."""
    d=int(rule['decimals'])
    return d if rule.get('zeros',True) else max(min(int(rule.get('min') or 0),d),len(places_text(v,d,clean).rstrip('0').partition('.')[2]) if d else 0)

def said_places(x_mm,k,kind=None):
    """decimals the source gives this size, in unit k, or None when it says nothing (DRAWING-RULES 50a), first that applies: as the
    program shows that dimension, as the engineer typed it (both a row in TYPED), the program's display setting (SHOWN). A size
    given in the other unit keeps its tolerance row (X.XX mm is .XXX in; finer: the finest row)."""
    v,clean=(round(float(x_mm),5)/MM_PER_IN,7) if k=='in' else (float(x_mm),5); own=exact_places(x_mm,k); shift=1 if k=='in' else -1; t=None
    row=lambda n,u:n if u==k else max(min(n+shift,ROW_PLACES[k]),NORMAL_PLACES[k] if own is None else own)
    if TYPED:
        import typed
        t=typed.places(TYPED,x_mm,kind)
        if t and t['clash']: TYPED_CLASH.add(places_text(v,own or 0,clean) if own is not None else places_text(v,NORMAL_PLACES[k],clean))
    full=max(own or 0,row(t['decimals'],t['unit']) if t and t.get('decimals') is not None else 0)
    if t and t.get('shown') is None: return max(full,NORMAL_PLACES[k] if own is None else 0)
    if t: n=row(t['shown'],t['unit'])
    elif SHOWN.get('decimals') is not None: n=row(_as_shown(float(x_mm)/(MM_PER_IN if SHOWN['unit']=='in' else 1),SHOWN),SHOWN['unit'])
    else: return None
    if n<full: SHOWN_LESS[places_text(v,n,clean)]=places_text(v,full,clean)
    return n

def size_places(x_mm,u=None,kind=None):
    """decimals a model size prints with (DRAWING-RULES 50a), first that applies: what the source shows or the engineer typed
    (said_places); all of the model's own number and no zero more, 10 -> 10; with no exact number the normal places, a number
    exact in the other unit its tolerance row there. kind: what is measured, to find it among the typed ones."""
    k=units_key(u) or UNITS or 'mm'; o='mm' if k=='in' else 'in'; shift=1 if k=='in' else -1
    n=said_places(x_mm,k,kind)
    if n is None: n=exact_places(x_mm,k)
    if n is None:
        q=exact_places(x_mm,o); n=max(NORMAL_PLACES[k],min(q+shift,ROW_PLACES[k]) if q is not None else 0)
    return n

def dlen(x_mm,u=None,kind=None,least=0,worked_out=False,exact=True):
    """a printed length from a value in mm, in the drawing's units, with the decimals of size_places: 2.15 -> 2.15, 50 -> 50;
    inches without a leading zero (ASME Y14.5), .1875, .5. Give it the model's own value, never one already rounded.
    least: the fewest places for a size with no exact number (a bend radius, a weld leg). worked_out: a number the drawing works
    out itself (a bend allowance), never read as exact. exact False: a place on a blank that depends on one: the normal places
    too, but it is a dimension, so the engineer can add decimals to it (DRAWING-RULES 50c)."""
    k=units_key(u) or UNITS or 'mm'; ours=worked_out or not exact; said=None if ours else said_places(x_mm,k,kind)
    n=NORMAL_PLACES[k] if ours else size_places(x_mm,k,kind)
    if worked_out or (said is None and exact_places(x_mm,k) is None): n=max(least,n)
    own=n
    if not worked_out: n=added_places(round(float(x_mm),5)/MM_PER_IN if k=='in' else x_mm,n,kind,7 if k=='in' else 5)
    s=places_text(round(float(x_mm),5)/MM_PER_IN,n,7) if k=='in' else places_text(x_mm,n)
    if k=='in':
        if s.startswith('0.'): s=s[1:]
        elif s.startswith('-0.'): s='-'+s[2:]
    s=s[1:] if s.startswith('-') and not s.strip('-.0') else s
    if not worked_out and s.strip('.0'):       # the 0 a dimension starts from has no tolerance
        PRINTED[s]=n
        if not ours and said is None and n==own: PLAIN.add(s)
    return s

def dang(deg):
    """a printed angle: as the program shows it, else the model's own number up to 2 decimals (22.5°, 90°), else the nearest whole degree."""
    if SHOWN.get('angle') is not None: n=_as_shown(deg,dict(SHOWN,decimals=SHOWN['angle'],min=0))
    else: n=next((n for n in range(3) if abs(deg-round(deg,n))<(1e-3 if n<2 else 1e-5)),0)
    return places_text(deg,added_places(deg,n,'angle'))+'°'

_TN=r"(?:\d+(?:[.,]\d+)?|[.,]\d+)"      # a number as typed in a tolerance: .1, 0.08, 0,1, 0
_DEC=r"(?:\d*[.,]\d+)"
_MINUS="[-\u2212\u2013]"
ADDED_TOL=re.compile("|".join((
    rf"[±∓]\s*{_TN}", rf"\+\s*/?\s*{_MINUS}\s*{_TN}",                    # ±.1, +/-.1, +-.1
    rf"(?<![\w.])\+\s*{_TN}", rf"(?<=\d)\+{_TN}",                        # +.1/-0, +0.08/0, 0/+.1, +.2 on its own
    rf"(?<=[\s/(,]){_MINUS}{_DEC}(?![\d.])", rf"{_TN}\s*/\s*{_MINUS}\s*{_TN}",   # 0/-.1, -.05 on its own
    rf"\bTOL(?:ERANCE)?\b\.?\s*[:=]?\s*{_TN}")))
_LEAD_SIZE=rf"^\s*(?:\d+X\s+)?[⌀R↧]?\s*({_TN})"
_FIT=re.compile(rf"⌀\s*{_TN}\s*(?:(?:[DEFGHKNPS]|JS|[defghjkmnprsu]|js)\d{{1,2}}|[JMR]7)(?![\w.])")      # ⌀9 H7, ⌀9g6; M6 is a thread
_ELEC=(r"(?:[mkµμ]?V(?:DC|AC)?|(?:[mµμ]A|A(?:DC|AC)|AMPS?)|(?:[mk]W|WATTS?)|[mk]?Hz|[°º]\s*[CF]|℃|℉|AWG|GA)(?![\w-])"
       r"(?!\s*(?:GROOVE|NOTCH|CUT)\b)")      # units no size on a drawing has
_SGN=rf"(?:[±∓]|\+\s*/?\s*{_MINUS}|\+|{_MINUS})"
NOT_A_SIZE=re.compile(rf"(?<![\w.]){_SGN}\s*{_TN}(?:\s*(?:/|TO\b)\s*{_SGN}?\s*{_TN})*\s*{_ELEC}"      # Switched +12 V, ±15 VDC, +12/-12 V, -40 TO +85 °C
                      r"|(?<![\w.])(?<!\d\s)\+\s*\d+\s*[AW](?![\w-])",re.I)      # FUSED +10 A; behind a size or with ± an A or W may be a datum or a width
def added_tolerance(text):
    """does this hand-typed text put a tolerance beside a size, however it is written: ±.05, +.003/-.000, +0.08/0, limits (9.98/10.02,
    10.2 MAX), a fit (⌀9 H7)? It is the engineer's to give, never the program's or an agent's (DRAWING-RULES 58). A voltage,
    current, frequency, temperature or wire size with a sign (Switched +12 V) is no size, so it is no tolerance."""
    t=NOT_A_SIZE.sub(' ',str(text or ''))
    if ADDED_TOL.search(t) or _FIT.search(t): return True
    for m in re.finditer(_LEAD_SIZE,t,re.M):
        rest=t[m.end():]
        if m.start()==0 and re.match(r'\s*(MAX|MIN)\b(?!\.)',rest,re.I): return True      # not the last words of a note's line
        lim=re.match(rf'\s*(?:/|{_MINUS}|TO\b|\n)\s*[⌀R]?\s*({_TN})(?![\d/.]|\s*X\b)',rest,re.I)
        if lim and re.search('[.,]',m[1]+lim[1]):
            lo,hi=sorted(float(q.replace(',','.')) for q in (m[1],lim[1]))
            if .9*hi<=lo<hi: return True      # two sizes this close are the two limits of one
    return False

OLD_KEYS={'tight_holes':'nothing gets more decimals or a tolerance by its size','inch_places':"a size prints the model's own number",
          'mm_places':"a size prints the model's own number"}
def old_keys(spec):
    """a WARNING for spec keys that picked decimals or named what goes in a hole: they do nothing any more (DRAWING-RULES 50a, 86b)."""
    for k,why in OLD_KEYS.items():
        if spec.get(k) is not None: print(f"WARNING: {spec.get('pn')}: spec '{k}' is not used any more: {why} (DRAWING-RULES 50a)")
    for k in ('mode','accepted'):
        if (spec.get('sheet_metal') or {}).get(k): print(f"NOTE: {spec.get('pn')}: sheet_metal {k!r} is not used any more: the drawing shows the model as it is and checks it against no design guideline (DRAWING-RULES 86)")
    if (spec.get('sheet_metal') or {}).get('flat_side'): print(f"NOTE: {spec.get('pn')}: sheet_metal 'flat_side' is not used any more: a supplied flat pattern is compared with the model, which says its side (DRAWING-RULES 86a)")
    if (spec.get('sheet_metal') or {}).get('hardware'):
        print(f"WARNING: {spec.get('pn')}: sheet_metal 'hardware' is not used any more: a part drawing shows the holes as modeled; the hardware "
              "goes on the assembly drawing and its parts list (DRAWING-RULES 86b)")

_NUM=r'(\d+\.?\d*|\.\d+)'
_LIMIT=re.compile(r'\s*(?:/|-|–|TO\b|\n)\s*[⌀R]?\s*'+_NUM+r'(?![\d/])',re.I)      # 9.98/10.02: the engineer's own limits
def typed_differs(text,sizes_mm,sign=''):
    """the hand-typed size in `text` when it is not the model's own number (one of sizes_mm), else None: zeros may be added to it,
    nothing else (DRAWING-RULES 50c). sign: the symbol in front of the size ('⌀', 'R', '↧'), or '°' behind it; '' = the text starts
    with it, after a count ('2X '). A tolerance is the engineer's to type: what follows the size is not looked at, and limits
    (9.98/10.02, 10.2 MAX) only have to hold the model's size."""
    t=str(text); end=r'(?![\d.])'
    m=(re.search(_NUM+r'\s*°',t) if sign=='°' else re.search(re.escape(sign)+r'\s*'+_NUM+end,t) if sign
       else re.match(r'\(?\s*(?:\d+X\s+)?(?:(?:(\d+)[ -])?(\d+)/(\d+)(?![\d.])|'+_NUM+r'(?![\d.]|X\s))',t))
    if not m: return None
    inch=UNITS=='in'; per=MM_PER_IN if inch and sign!='°' else 1.0; clean=7 if inch and sign!='°' else 5; vals=[float(s)/per for s in sizes_mm]
    if not sign and m[2]:      # a fraction, 3/16 or 1 1/2
        q=int(m[1] or 0)+int(m[2])/max(1,int(m[3])); return None if any(abs(q-v)*per<2e-5 for v in vals) else t[m.start(2 if m[1] is None else 1):m.end(3)]
    x=m[m.lastindex]; q=float(x); n=len(x.partition('.')[2]); rest=t[m.end():]
    if (lim:=_LIMIT.match(rest)) and ('.' in x or '.' in lim[1]):
        lo,hi=sorted((q,float(lim[1])))
        if any(lo-1e-5<=v<=hi+1e-5 for v in vals): return None
    if (one:=re.match(r'\s*(MAX|MIN)\b',rest,re.I)) and any((v<=q+1e-5) if one[1].upper()=='MAX' else (v>=q-1e-5) for v in vals): return None
    for v,s in zip(vals,sizes_mm):
        own=next((k for k in range(3) if abs(v-round(v,k))<(1e-3 if k<2 else 1e-5)),0) if sign=='°' else size_places(s)
        if float(places_text(v,own,clean))==q or (n>=own and float(places_text(v,n,clean))==q): return None
    return x

def across(p,q=(0,0)):
    """(across, up): is the size between two points of a blank worked out from a bend (Unfolded.across, set by placed)?"""
    f=PLACE.get('across'); return f(p,q) if f else (False,False)

def size_at(view,axis,v,name=None,exact=True):
    """the printed length v (mm) of the dimension at this place, for added zeros (placed)."""
    with placed(view=view,axis=axis,name=name): return dlen(v,kind='distance',exact=exact)

def note_wrong(text,typed,model):
    """a hand-typed size that is not the model's: kept until the sheets are done, so one message names them all."""
    WRONG[str(text).replace('\n',' '),typed]=model

class SizeNotTheModels(ValueError):
    """a size typed for the drawing changes the model's own digits, or zeros were asked for on a size it does not have (DRAWING-RULES 50c)."""

def check_typed(pn,sheets):
    """stop before anything is written when a typed size is not the model's own, or added zeros found no dimension."""
    texts=[str(it[3]) for sh in sheets for it in sh.items if it[0]=='tx']; out=[]
    for (text,typed),model in WRONG.items(): out.append(f"{text!r}: the model's size is {model}, not {typed}")
    for r in ADDED:
        if r.get('used') and any(re.search(r'(?<![\d.])'+re.escape(r['text'])+r'(?![\d.])',t) for t in texts): continue
        own=min(((abs(v-r['value']),v,c,s) for (g,s),(v,c) in SEEN.items() if g==r['sign']),default=None)
        say=lambda n:(lambda q:q+'°' if r['sign']=='°' else r['sign']+q)(n); why='no dimension on this drawing prints that size'
        if own and own[0]<=.06*max(1,abs(r['value'])):
            _,v,c,s=own; why=f"the model's size is {say(s)}"
            if float(s)==r['value']:
                full=places_text(v,r['places'],c)
                why=(f"it already prints {say(s)}, and a zero can't be taken away" if r['places']<len(s.partition('.')[2]) else
                     f"at {r['places']} decimals the model's size is {say(full)}" if float(full)!=r['value'] else 'no dimension of that size is where the request says')
        out.append(f"{r['asked']!r}: {why}")
    if out:
        raise SizeNotTheModels(f"{pn}: no drawing was made. Only zeros can be added to a size: a digit that changes it has to be changed in the model. "+'; '.join(out)+' (DRAWING-RULES 50c)')

def size_checks(sheets,tol=None):
    """for <pdf>.checks.json: no_tolerance_row: sizes whose decimals have no row in the tolerance block (10 or .1875 on an inch
    sheet), so the drawing gives them no tolerance; decimals_not_given: sizes whose source does not say how many decimals it shows
    (a bare STEP), printed with no zero added; shown_decimals_fewer: sizes the program shows with fewer decimals than the model or
    the engineer typed; typed_decimals_differ: sizes typed twice with different decimals; added_tolerances: every tolerance beside
    a size. Each of those must be the engineer's own word (DRAWING-RULES 50a, 58). leaders_not_bent, leader_crossings: see those functions (108a, 27a).
    callouts_on_part: the callouts whose words found no room off their view, a warning (108b)."""
    texts=[]; names=[]      # names: the part numbers in the BOM, never read as a size with a tolerance
    for i,sh in enumerate(sheets,1):
        f0,f1=getattr(sh,'frame_span',(0,0)); pn=sh.pn_cells
        for j,it in enumerate(sh.items):
            if it[0]=='tx' and not f0<=j<f1: (names if j in pn else texts).append((i,str(it[3])))
    rows={len(m[1].partition('.')[2]) for m in re.finditer(r'(?<![\w.])(X?\.X+|X)(?![\w.°])',str(tol or ''))}
    on=lambda s:sorted({i for i,t in texts+names if re.search(r'(?<![\d.(:/#A-QS-Z-])'+re.escape(s)+r'(?![\d)°:/X]|\.\d)',t)})       # not a count (2X), a scale or a tag
    listed=lambda sizes:[dict(sheet=i,size=s) for i,s in sorted((i,s) for s in sizes for i in on(s))]
    no_row=listed(s for s,n in PRINTED.items() if rows and n not in rows)
    added=[dict(sheet=i,text=t.replace('\n',' ')[:80]) for i,t in texts if added_tolerance(t) and 'MATERIAL:' not in t and not _STOCK_TOL.search(t)]
    return dict(leaders_not_bent=leaders_not_bent(sheets),leader_crossings=leader_crossings(sheets),callouts_on_part=[dict(sheet=i,text=str(t).replace('\n',' ')) for i,sh in enumerate(sheets,1) for t in getattr(sh,'on_part',[])],no_tolerance_row=no_row,decimals_not_given=listed(PLAIN),
                shown_decimals_fewer=[dict(q,model=SHOWN_LESS[q['size']]) for q in listed(SHOWN_LESS)],typed_decimals_differ=sorted(TYPED_CLASH),added_tolerances=added)

ARROW_L,ARROW_W=3.0,1.0   # the one arrowhead (length x width, mm): dimension lines and every annotation leader (DRAWING-RULES 108)

# a leader's shape (DRAWING-RULES 108a; the owner, 2026-12-26): off the feature at an angle, then level into the text or balloon
LEAD_LEVEL=4.0            # its level part (mm); longer where the angled part would come out too flat
LEAD_LEVEL_MIN=1.5        # shorter than this does not read as a level end
LEAD_LEG_MIN=ARROW_L+1.0  # its angled part: the arrowhead and at least 1 mm of line
LEAD_LEG=8.0              # what the placers give it where there is room
LEAD_FLAT,LEAD_STEEP=15.0,80.0   # degrees from level: a leg outside these reads as a level or an upright line, not as a bend
LEAD_GOOD=(30.0,65.0)     # what the placers look for first
LEAD_GAP=0.5              # two leaders closer than this touch or lie on each other: counted like a crossing (mm, DRAWING-RULES 27a)
Lead=collections.namedtuple('Lead','tip frm path name')   # one leader of a sheet: its tip, the next point, all its points, what it belongs to

def lead_angle(a,b):
    """degrees between the line a-b and level, 0 to 90."""
    return math.degrees(math.atan2(abs(b[1]-a[1]),abs(b[0]-a[0])))

def bent(tip,end,side,r=0.0,level=LEAD_LEVEL):
    """[tip, knee, end] of a leader (DRAWING-RULES 108a): an angled part off the feature, then a level part that ends at `end`, where
    the text or balloon starts. side: 1 when that lies right of `end`, -1 left. r: page radius of a hole whose centre is `tip`: the
    leader then ends on its edge and points at its centre. An angled part flatter than 30 degrees gets its bend moved nearer the feature,
    so the level part grows. No height between tip and end leaves no angled part: lead_problem says so."""
    c=np.asarray(tip,float); e=np.asarray(end,float); knee=e-[side*level,0]; dx=(knee[0]-c[0])*side; dy=abs(knee[1]-c[1])
    if dx>0 and dy>1e-6 and lead_angle(c,knee)<LEAD_GOOD[0]:
        knee[0]=c[0]+side*dy/math.tan(min(math.radians(45),math.asin(min(1.0,dy/(r+LEAD_LEG_MIN)))))
        if (e[0]-knee[0])*side<level: knee[0]=e[0]-side*level
    d=knee-c; L=np.linalg.norm(d)
    return np.array([c+d/L*min(r,L) if r and L else c,knee,e])

def lead_problem(path):
    """what is wrong with a leader's shape, in words, or None (DRAWING-RULES 108a)."""
    p=[np.asarray(q,float) for q in path]; p=[q for i,q in enumerate(p) if i==0 or np.linalg.norm(q-p[i-1])>1e-6]
    if len(p)<2 or abs(p[-1][1]-p[-2][1])>0.01: return 'no level part at its text or balloon'
    a=lead_angle(p[0],p[1])
    if len(p)<3 or a<LEAD_FLAT: return 'no bend: it runs level into the feature'
    if a>LEAD_STEEP: return 'it runs upright into the feature, not at an angle'
    if abs(p[-1][0]-p[-2][0])<LEAD_LEVEL_MIN-1e-6: return 'its level part is too short to see'
    if np.linalg.norm(p[1]-p[0])<LEAD_LEG_MIN-1e-6: return 'its angled part is too short to see'
    return None

def doubles_back(path):
    """True when the level part goes back over the angled one, like a hook: allowed, but never the first choice."""
    return (path[1][0]-path[0][0])*(path[-1][0]-path[1][0])<0

def lead_cost(path):
    """how far a leader's shape is from what reads best, in mm of extra length a placer trades for it: an angle in LEAD_GOOD, an angled
    part of LEAD_LEG or more, no doubling back."""
    a=lead_angle(path[0],path[1]); lo,hi=LEAD_GOOD
    return 0.5*max(lo-a,a-hi,0)+3*max(0.0,LEAD_LEG-float(np.linalg.norm(path[1]-path[0])))+60*doubles_back(path)

def leaders_not_bent(sheets):
    """every leader of the drawing that does not leave its feature at an angle and end level (DRAWING-RULES 108a), for the checks report."""
    return [dict(leader=ld.name or 'leader',sheet=i,at=[round(float(q),1) for q in ld.tip],problem=w)
            for i,sh in enumerate(sheets,1) for ld in sh.leaders if (w:=lead_problem(ld.path))]

def leader_lines(sh):
    """{number in sh.items: Lead} of the lines that are annotation leaders."""
    key=lambda p:np.round(np.asarray(p,float),5).tobytes()
    own={key(p):ld for ld in sh.leaders for p in (ld.path,ld.path[:-1]) if len(p)>1}      # a weld symbol's last point is on a line of its own
    return {i:own[k] for i,it in enumerate(sh.items) if it[0]=='pl' and not it[3] and (k:=key(it[1])) in own}

def leaders_meet(p,q):
    """two leader paths cross, touch or lie on each other (closer than LEAD_GAP): on paper they read as one line, so all three count
    as a crossing (DRAWING-RULES 27a). Not two that start at one tip or end at one text, which meet on purpose."""
    from shapely.geometry import LineString
    p,q=np.asarray(p,float),np.asarray(q,float); g,h=LineString(p),LineString(q)
    return bool(g.crosses(h)) or (not any(np.linalg.norm(p[e]-q[e])<LEAD_GAP for e in (0,-1)) and g.distance(h)<LEAD_GAP)

def leader_crossings(sheets):
    """every place where a leader runs over a balloon, a text or another leader, or through or within HOLE_GAP of a hole that is not its
    own (27b), for the checks report. A warning, never an open item
    (DRAWING-RULES 27a; the owner, 2026-12-26: "it can't be a blocker"). Two leaders that touch or lie on each other count like two
    that cross (leaders_meet)."""
    from shapely.geometry import LineString,Point
    out=[]
    for no,sh in enumerate(sheets,1):
        f0,f1=getattr(sh,'frame_span',(0,0)); ang=getattr(sh,'ang_texts',[])
        L=[(ld.name or 'leader',LineString(sh.items[i][1]),sh.items[i][1]) for i,ld in leader_lines(sh).items()]
        bal=[(f'balloon {n}',Point(*c).buffer(r)) for n,at in sh.anch['balloon'].items() for c,r in at]
        txt=[(f"text {str(it[3]).split(chr(10))[0]}",text_shape(it,.3*it[4],.2)) for i,it in enumerate(sh.items) if it[0]=='tx' and not f0<=i<f1 and len(str(it[3]).strip())>1
             and not (len(it)>9 and it[9]) and not any(it is q for q in ang) and not any(g.contains(Point(it[1],it[2])) for _,g in bal)]      # a balloon's own number is the balloon
        holes=[(f"hole {t}",np.asarray(q,float),float(r)) for _,q,r,t in getattr(sh,'hole_leaders',[])]
        for k,(n,g,p) in enumerate(L):
            own=lambda q,r,p=p: min(np.linalg.norm(p[0]-q),np.linalg.norm(p[-1]-q))<=r+.6      # the hole it points at
            over=list(dict.fromkeys(h for h,q,r in holes if not own(q,r) and g.distance(Point(*q))<r+HOLE_GAP-.05))
            over+=[b for b,q in bal if b!=n and g.intersection(q).length>0.5]+[t for t,q in txt if g.intersection(q).length>1.0]
            over+=[f'leader of {m}' for m,_,other in L[k+1:] if leaders_meet(p,other)]
            out+=[dict(sheet=no,leader=n,over=o) for o in over]
    return out

class Sheet:
    def __init__(s): s.items=[]; s.rects=[]; s.tables=[]; s.table_items=[]; s.leaders=[]; s.exts=[]; s.ord_runs=[]; s.covered_unchecked=[]; s.on_part=[]; s.pn_cells=set(); s.anch=dict(balloon={},bom={},note={},view={})
    # anch: where things are, for revmarks; tables: outer rects of tables (BOM, cut list, bend / weld tables) - solid
    # keep-outs for revision triangles, empty cell space included (DRAWING-RULES 33); leaders: a Lead for every
    # annotation leader drawn with Sheet.leader, for the checks (DRAWING-RULES 108, 108a)
    # pn_cells: numbers (in items) of the BOM's part number cells, which are no sizes (DRAWING-RULES 58)
    # on_part: the callouts whose words found no room off their view and stand on the part (DRAWING-RULES 108b)
    def pl(s,pts,sty='thin',closed=False): s.items.append(('pl',np.asarray(pts,float),sty,closed))
    def line(s,a,b,sty='thin'): s.pl([a,b],sty)
    def ext(s,a,b):
        """an extension line; s.exts tells it from a dimension line, which nothing may cross (DRAWING-RULES 62)."""
        s.line(a,b,'dim'); s.exts.append(s.items[-1])
    def circle(s,c,r,sty='thin',n=72):
        t=np.linspace(0,2*np.pi,n+1); s.pl(np.c_[c[0]+r*np.cos(t),c[1]+r*np.sin(t)],sty)
    def txt(s,x,y,t,h=TH,ha='center',va='center',rot=0,bold=False,bg=False,layer='TEXT'):
        s.items.append(('tx',x,y,str(t),h,ha,va,rot,bold,bg,layer))
        t=str(t); w=_tw(t,h,bold); n=t.count('\n')+1; H=n*h*1.6
        if rot==90: w,H=H,w
        x0={'left':x,'right':x-w,'center':x-w/2}[ha] if rot!=90 else ({'bottom':x-w,'top':x,'center':x-w/2}[va] if False else x-w/2)
        y0={'bottom':y,'top':y-H,'center':y-H/2}[va] if rot!=90 else ({'left':y,'right':y-H,'center':y-H/2}[ha] if False else (y if va=='bottom' else y-H))
        s.rects.append((x0,y0,x0+w,y0+H))
    def tri(s,pts): s.items.append(('tri',np.asarray(pts,float)))
    def hatch(s,loops,angle=45): s.items.append(('ha',[np.asarray(l,float) for l in loops],angle))
    def wipe(s,x0,y0,x1,y1): s.items.append(('wipe',x0,y0,x1,y1))
    def raster(s,img,x0,y0,x1,y1): s.items.append(('sh',img,x0,y0,x1,y1))   # shaded view faces: a picture, no edges
    def image(s,path,x0,y0,x1,y1): s.items.append(('img',str(path),x0,y0,x1,y1))   # a picture (the company logo) fitted in the box
    def arrow(s,tip,frm,L=ARROW_L,W=ARROW_W):
        tip=np.asarray(tip,float); d=tip-np.asarray(frm,float); n=np.linalg.norm(d)
        if n<1e-9: return
        d/=n; p=np.array([-d[1],d[0]]); b=tip-d*L
        s.tri([tip,b+p*W/2,b-p*W/2])
    def leader(s,pts,sty='dim',name='',on=None):
        """an annotation leader (DRAWING-RULES 108; the owner, 2026-12-22): the line pts runs from its tip pts[0], on the
        feature, part or point it names, back to the annotation (an item balloon, a note or callout, a note flag, a wire
        label, a problem flag, a weld symbol). The tip always gets the one small closed filled arrowhead (ARROW_L x
        ARROW_W, the same as a dimension arrow), pointing along the leader's first leg: never a dot, a ring or a bare end.
        pts is a path from bent(): an angled part, then a level one (108a). Every annotation leader is drawn here, so a new kind
        of leader gets the arrowhead too; s.leaders keeps it for the checks (leaders_not_bent). name: what it belongs to, for the
        report. on: where a level line that is already drawn takes the leader on to (a weld symbol's reference line)."""
        p=np.asarray(pts,float)
        if len(p)<2: return
        frm=next((q for q in p[1:] if np.linalg.norm(q-p[0])>1e-9),None)
        if frm is None: return
        s.pl(p,sty); s.arrow(p[0],frm)
        s.leaders.append(Lead(p[0].copy(),np.array(frm,float),np.array([*p,on] if on is not None else p,float),str(name).split('\n')[0]))

_ADV={}   # (bold, char) -> advance width in em, read from the font the sheet is drawn with
def _adv(c,bold):
    k=(bool(bold),c)
    if k not in _ADV:
        try:
            if 'f' not in _ADV.setdefault(('font',k[0]),{}):
                try: from matplotlib.ft2font import LoadFlags; ns=LoadFlags.NO_SCALE
                except ImportError:
                    from matplotlib.ft2font import LOAD_NO_SCALE as ns
                fp=font_manager.FontProperties(family=plt.rcParams['font.family'],weight='bold' if k[0] else 'normal')
                _ADV[('font',k[0])].update(f=font_manager.get_font(font_manager.findfont(fp)),ns=ns)
            d=_ADV[('font',k[0])]; f=d['f']
            _ADV[k]=(f.load_char(ord(c),flags=d['ns']).horiAdvance/f.units_per_EM) if f.get_char_index(ord(c)) else 0.62
        except Exception:
            _ADV[k]=0.62   # no font metrics: an average capital
    return _ADV[k]

CELL_PAD=1.0   # a title block / strip value keeps 0.5 mm clear of each side of its box (1 mm made everyday values such as
               # AS SHOWN and the date print a hair smaller than their neighbours; the owner 2026-12-23: one size everywhere)
LABEL_ROOM=4.4 # a box's label (1.8 mm capitals, drawn from 1.4 to 3.6 mm under the box's top line) and 0.8 mm clear under it (0.3 read as touching)

def _th(t,h):
    """height (mm) of text t as drawn at height h: capitals h high, lines 1.74 x h apart (linespacing 1.25 at h / 0.72
    per em), plus 0.15 x h for marks above and below."""
    return ((str(t).count('\n'))*1.736+1.15)*h

def _on_label(label,rect,val,vh,bold,cy):
    """True when a centered box value's top line reaches both down-left corner of its label: the top of the value is
    above the label's underside and its first line starts left of the label's end."""
    a,b,c,d=rect
    if not str(val).strip() or not str(label).strip(): return False
    top=cy+_th(val,vh)/2
    return top>d-LABEL_ROOM+1e-6 and (a+c)/2-_tw(str(val).split('\n')[0],vh,bold)/2<a+1+_tw(label,1.8)+0.5

def _tw(t,h,bold=False):
    """width (mm) of text t at height h as the sheet draws it: the font's own advance widths (text is drawn at
    h / 0.72 mm per em, render()). Was a flat 0.82 x h per character, which ran up to 20% short on capitals
    ('AS SHOWN' left the SCALE box of the sheet 2+ strip)."""
    return max(sum(_adv(c,bold) for c in l) for l in str(t).split('\n'))*h/0.72

def _cell_fit(v,w,h,bold=False):
    """height h, shrunk only when text v would not fit a box w mm wide less CELL_PAD (the font's own widths)."""
    return min(h,h*(w-CELL_PAD)/max(1e-9,_tw(str(v),h,bold)))

def _place(label,rect,val,vh,bold=False,dy=-1.2):
    """(height, centre y) a box value prints at: its standard height vh unless it would leave the box's width or
    height or print over its own label; then it moves under the label and shrinks just enough."""
    a,b,c,d=rect; val=str(val)
    vh=min(vh,_cell_fit(val,c-a,vh,bold))                 # a value never leaves its box: shrunk to the box's width less CELL_PAD
    vh=min(vh,(d-b-1.2)/_th(val,1.0))                # nor its height (a value of several lines)
    cy=max((b+d)/2+dy,b+0.6+_th(val,vh)/2)
    if _on_label(label,rect,val,vh,bold,cy):         # a long top line would print over the label: the value moves
        lo,hi=b+0.5,d-LABEL_ROOM                     # into the room under the label and shrinks to it
        cy=(lo+hi)/2; vh=min(vh,(hi-lo)/_th(val,1.0))
    return vh,cy

def cell_text(label,rect,val,vh,bold=False,dy=-1.2):
    """(text, height, centre y) of a title block or strip value in its box (DRAWING-RULES 43 Text; the owner
    2026-12-23). A value that fits prints on one line at its standard height vh, untouched. Only a value too long
    for its box changes: it is wrapped at a space into two lines (under the box's label) or shrunk on one line, whichever prints larger
    (of equal ones a break before a bracket, else the wrap with the shorter longest line). The box itself never moves or changes size. A value
    the user already broke into lines keeps their breaks."""
    val=str(val); h1,cy1=_place(label,rect,val,vh,bold,dy)
    if h1>=vh-1e-9 or '\n' in val: return val,h1,cy1
    best=(val,h1,cy1); bw=None
    words=val.split(' ')
    for i in range(1,len(words)):
        x=' '.join(words[:i]).strip(); y=' '.join(words[i:]).strip()
        if not x or not y: continue
        t=x+'\n'+y; w=_tw(t,1.0,bold)
        if str(label).strip():   # two lines go in the room under the label, never beside it
            lo,hi=rect[1]+0.5,rect[3]-LABEL_ROOM; h,cy=min(vh,_cell_fit(t,rect[2]-rect[0],vh,bold),(hi-lo)/_th(t,1.0)),(lo+hi)/2
        else: h,cy=_place(label,rect,t,vh,bold,dy)
        if h>best[1]+1e-9 or (bw is not None and abs(h-best[1])<=1e-9 and (_brk(t),-w)>(_brk(best[0]),-bw)): best=(t,h,cy); bw=w
    return best

def _brk(t):
    """True when a wrapped value's second line starts at an opening bracket: the better place to break ('PA 12' stays whole)."""
    return '\n' in t and t.split('\n',1)[1][:1] in '(['

_UNCHECKED={}   # PDF path -> its views with lines the covered-line check could not check (render() -> write_checks())

def render(sheets,pdf_path,dxf_path=None,png_prefix=None):
    from matplotlib.backends.backend_pdf import PdfPages
    _UNCHECKED[os.path.abspath(pdf_path)]=[dict(sheet=i+1,**x) for i,sh in enumerate(sheets) for x in sh.covered_unchecked]
    with PdfPages(pdf_path,metadata=dict(Creator=gate.CREATOR)) as pdf:
        for i,sh in enumerate(sheets):
            fig=plt.figure(figsize=(17,11)); ax=fig.add_axes([0,0,1,1]); ax.set_xlim(0,PW); ax.set_ylim(0,PH); ax.axis('off')
            batch={}   # solid polylines of one style drawn in one call, joined by NaN breaks; dashed ones each on their own so every dash pattern starts at its line's end
            for it in sh.items:
                k=it[0]
                if k=='pl':
                    _,p,sty,cl=it; lw,da=STY[sty]
                    if cl: p=np.vstack([p,p[:1]])
                    if da:
                        ln,=ax.plot(p[:,0],p[:,1],color='k',lw=lw*MM2PT,solid_capstyle='round',solid_joinstyle='round',zorder=2 if sty=='vis' else 3)
                        ln.set_dashes([d*MM2PT for d in da])
                    else: batch.setdefault(sty,[]).append(np.vstack([p,[[np.nan,np.nan]]]))
                elif k=='tri':
                    ax.fill(it[1][:,0],it[1][:,1],color='k',lw=0,zorder=4)
                elif k=='wipe':
                    _,x0,y0,x1,y1=it; ax.fill([x0,x1,x1,x0],[y0,y0,y1,y1],color='w',lw=0,zorder=3.5)
                elif k=='sh':      # shaded faces: a depth-buffered picture, so no mesh line ever shows (DRAWING-RULES 16)
                    _,im,x0,y0,x1,y1=it
                    ax.imshow(im,extent=(x0,x1,y0,y1),zorder=1.5,interpolation='bilinear')
                elif k=='img':
                    _,ip,x0,y0,x1,y1=it
                    try: im=plt.imread(ip)
                    except Exception as e: print(f"WARNING: logo picture {ip} could not be read ({e}); box left empty"); continue
                    ih,iw=im.shape[:2]; bw,bh=x1-x0,y1-y0; sc=min(bw/iw,bh/ih); w,h=iw*sc,ih*sc
                    cx,cy=(x0+x1)/2,(y0+y1)/2
                    ax.imshow(im,extent=(cx-w/2,cx+w/2,cy-h/2,cy+h/2),zorder=4,interpolation='antialiased')
                elif k=='ha':
                    verts=[];codes=[]
                    for l in it[1]:
                        verts+=list(l)+[l[0]]; codes+=[Path.MOVETO]+[Path.LINETO]*(len(l)-1)+[Path.CLOSEPOLY]
                    ax.add_patch(PathPatch(Path(verts,codes),facecolor='none',edgecolor='k',lw=0,hatch='////',zorder=1))
                elif k=='tx':
                    _,x,y,t,h,ha,va,rot,b,bg,_l=it
                    t=t.replace('⌴','⊔').replace('⌵','∨')
                    kw=dict(bbox=dict(fc='w',ec='none',pad=0.6)) if bg else {}
                    ax.text(x,y,t,fontsize=h*MM2PT/0.72,ha=ha,va=va,rotation=rot,fontweight='bold' if b else 'normal',zorder=5,linespacing=1.25,**kw)
            for sty,ps in batch.items():
                lw=STY[sty][0]; p=np.vstack(ps)[:-1]
                ax.plot(p[:,0],p[:,1],color='k',lw=lw*MM2PT,solid_capstyle='round',solid_joinstyle='round',zorder=2 if sty=='vis' else 3)
            ax.set_xlim(0,PW); ax.set_ylim(0,PH); ax.set_aspect('auto')   # a picture (imshow) must not move the sheet
            pdf.savefig(fig)
            if png_prefix: fig.savefig(f"{png_prefix}_sh{i+1}.png",dpi=110)
            plt.close(fig)
    if dxf_path:
        doc=ezdxf.new('R2010',setup=True); doc.units=ezdxf.units.MM
        for sty,(nm,lt,col) in DXF_LAYER.items():
            if nm not in doc.layers: doc.layers.add(nm,color=col,linetype=lt if lt in doc.linetypes else 'CONTINUOUS')
        doc.layers.add('TEXT',color=7); doc.layers.add('HATCH',color=8)
        msp=doc.modelspace()
        for i,sh in enumerate(sheets):
            ox=i*(PW+50)
            for it in sh.items:
                k=it[0]
                if k=='pl':
                    _,p,sty,cl=it; msp.add_lwpolyline([(x+ox,y) for x,y in p],close=cl,dxfattribs={'layer':DXF_LAYER[sty][0]})
                elif k=='tri':
                    p=it[1]; msp.add_solid([(x+ox,y) for x,y in p],dxfattribs={'layer':'DIM'})
                elif k=='ha':
                    h=msp.add_hatch(dxfattribs={'layer':'HATCH'}); h.set_pattern_fill('ANSI31',scale=0.6)
                    for l in it[1]: h.paths.add_polyline_path([(x+ox,y) for x,y in l],is_closed=True)
                elif k=='tx':
                    _,x,y,t,hh,ha,va,rot,b,bg,_l=it
                    t=t.replace('⌀','%%c').replace('°','%%d').replace('±','%%p').replace('↧',' DP ').replace('⌴','CBORE ').replace('⌵','CSK ')
                    al={('left','center'):'MIDDLE_LEFT',('center','center'):'MIDDLE_CENTER',('right','center'):'MIDDLE_RIGHT',
                        ('left','bottom'):'BOTTOM_LEFT',('center','bottom'):'BOTTOM_CENTER',('right','bottom'):'BOTTOM_RIGHT',
                        ('left','top'):'TOP_LEFT',('center','top'):'TOP_CENTER',('right','top'):'TOP_RIGHT'}.get((ha,va),'MIDDLE_LEFT')
                    lines=t.split('\n'); n=len(lines)
                    for j,ln in enumerate(lines):
                        dy=(n-1-j)*hh*1.6 if va=='bottom' else (-j*hh*1.6 if va=='top' else ((n-1)/2-j)*hh*1.6)
                        e=msp.add_text(ln,dxfattribs={'height':hh*0.85,'layer':'TEXT','rotation':rot})
                        e.set_placement((x+ox-math.sin(math.radians(rot))*dy,y+math.cos(math.radians(rot))*dy),align=ezdxf.enums.TextEntityAlignment[al])
        doc.saveas(dxf_path)

# ---------------- projection ----------------
def basis(cam,up=(0,0,1)):
    c=np.asarray(cam,float); c/=np.linalg.norm(c); f=-c
    r=np.cross(f,up); r/=np.linalg.norm(r); u=np.cross(r,f)
    return c,r,u
VIEWDIR={'front':((0,-1,0),(0,0,1)),'top':((0,0,1),(0,1,0)),'right':((1,0,0),(0,0,1)),'left':((-1,0,0),(0,0,1)),
         'back':((0,1,0),(0,0,1)),'bottom':((0,0,-1),(0,-1,0)),'iso':((1,-1.55,1.15),(0,0,1)),'iso2':((-1,-1.55,1.15),(0,0,1))}

class AngledView(ValueError):
    """a size, callout or note on a view that does not look straight at its feature (DRAWING-RULES 49)."""

def square_view(name):
    """does this view look straight along X, Y or Z? A trimetric does not: nothing on it shows at its true size."""
    return name not in VIEWDIR or sum(abs(x)>1e-9 for x in VIEWDIR[name][0])==1

def refuse_angled(pn,found):
    if found: raise AngledView(f"{pn}: a size, callout or note goes only in a view that looks straight at its feature, never on a "
                               f"trimetric (DRAWING-RULES 49): {'; '.join(found)}. Move it to a front, top, right or section view")

def recount(sh,no,n):
    """a sheet was added after this one was drawn: its SHEET box says 'no OF n' again."""
    is_no=lambda t:re.fullmatch(rf'{no} OF \d+',str(t))
    sh.items=[(*it[:3],f'{no} OF {n}',*it[4:]) if it[0]=='tx' and is_no(it[3]) else it for it in sh.items]
    sh.cells=[(c[0],c[1],f'{no} OF {n}',*c[3:]) if c[0]=='SHEET' else c for c in sh.cells]

def edge_pts(e,defl=0.02):
    try:
        a=BRepAdaptor_Curve(e.wrapped); g=GCPnts_QuasiUniformDeflection(a,defl)
        if g.IsDone() and g.NbPoints()>1:
            return np.array([[g.Value(i).X(),g.Value(i).Y()] for i in range(1,g.NbPoints()+1)])
    except Exception: pass
    return np.array([[v.X,v.Y] for v in (e.position_at(t) for t in np.linspace(0,1,12))])

SOFT_EDGE_DEG=8.0   # edges whose two faces meet within this angle are tangent/facet edges, not drawn (unless silhouette)
LAST_PROJECT_STATS={}

def _ocp(mod,*names):
    """first attribute that exists (OCP renamed static methods from X_s to X across versions)."""
    for n in names:
        if hasattr(mod,n): return getattr(mod,n)
    raise AttributeError(names)

class _ByShape:
    """a small dict whose keys are CAD kernel shapes: the same shape at the same place is the same key."""
    def __init__(s): s.d={}
    def get(s,k):
        """[key, value] of k, or None."""
        return next((e for e in s.d.get(hash(k),()) if e[0].IsSame(k)),None)
    def put(s,k,v): s.d.setdefault(hash(k),[]).append([k,v]); return v

class _Surfaces(_ByShape):
    """the surface reader of each face, made once: making one walks round the whole outline of its face, which for the wall of an
    enclosure with hundreds of holes was most of the time of a view when it was done again for every edge."""
    def __call__(s,face):
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        e=s.get(face)
        return e[1] if e else s.put(face,BRepAdaptor_Surface(face))

def _face_normal_on_edge(edge,face,surf=None):
    """outward normal of face at the middle of edge (via the edge's pcurve on that face). surf: a _Surfaces to share."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.GeomAbs import GeomAbs_Plane
    sa=surf(face) if surf else BRepAdaptor_Surface(face)
    if sa.GetType()==GeomAbs_Plane:
        d=sa.Plane().Axis().Direction(); n=np.array([d.X(),d.Y(),d.Z()])
    else:
        n=None
        try:
            r=_ocp(BRep_Tool,'CurveOnSurface_s','CurveOnSurface')(edge,face,0.0,0.0)
            c2d,f,l=(r if isinstance(r,tuple) else (r,None,None))
            if c2d is not None:
                if f is None: f,l=c2d.FirstParameter(),c2d.LastParameter()
                uv=c2d.Value((f+l)/2)
                pr=BRepLProp_SLProps(sa,uv.X(),uv.Y(),1,1e-6)
                if pr.IsNormalDefined(): q=pr.Normal(); n=np.array([q.X(),q.Y(),q.Z()])
        except Exception: n=None
        if n is None:   # fallback: project the edge midpoint onto the face
            try:
                from build123d import Face as _F, Edge as _E
                p=_E(edge).position_at(0.5); q=_F(face).normal_at(p)
                return np.array([q.X,q.Y,q.Z])        # build123d already applies face orientation
            except Exception: return None
    if face.Orientation()==TopAbs_REVERSED: n=-n
    return n

def _edge_face_map(shape):
    from OCP.TopExp import TopExp
    from OCP.TopAbs import TopAbs_EDGE,TopAbs_FACE
    try:
        from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape as _M
    except ImportError:
        from OCP.collections import IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as _M
    m=_M(); _ocp(TopExp,'MapShapesAndAncestors_s','MapShapesAndAncestors')(shape.wrapped,TopAbs_EDGE,TopAbs_FACE,m)
    from OCP.TopoDS import TopoDS
    E=_ocp(TopoDS,'Edge_s','Edge'); F=_ocp(TopoDS,'Face_s','Face')
    n=m.Extent() if hasattr(m,'Extent') else m.Size()
    for i in range(1,n+1):
        lst=m.FindFromIndex(i); fl=[]
        try: fl=[F(x) for x in lst]
        except TypeError:
            if lst.Size()>=1: fl=[F(lst.First())]
            if lst.Size()>=2: fl.append(F(lst.Last()))
        yield E(m.FindKey(i)),fl

def soft_edges(shape,cam,deg=SOFT_EDGE_DEG,kinds=False):
    """3D edges that must not appear as lines in a view looking along -cam:
    seam edges and edges where the two faces meet within `deg` (tangent blends and the facets of a
    polygonised/faceted model), except silhouettes (one face toward the viewer, one away).
    Returns (list of edges, n_planar_facets); with kinds=True the list holds (edge, kind) pairs,
    kind 'seam' | 'facet' (two planes) | 'tangent' (a blend: at least one curved face)."""
    from OCP.BRep import BRep_Tool
    from OCP.GeomAbs import GeomAbs_Plane
    surf=_Surfaces()
    isclosed=_ocp(BRep_Tool,'IsClosed_s','IsClosed')
    c=np.asarray(cam,float); c=c/np.linalg.norm(c); cosd=math.cos(math.radians(deg))
    out=[]; nfacet=0; pairs=list(_edge_face_map(shape))
    if len(pairs)>=18: rows=facet_curves(pairs,surf)      # a curve cut into flats: its lines are facet lines at any angle (DRAWING-RULES 16c)
    else: rows=[]
    in_row=_ByShape()
    for q in rows: in_row.put(q,True)
    row=lambda e: in_row.get(e) is not None
    for e,fl in pairs:
        seam=(len(fl)==1 and isclosed(e,fl[0])) or (len(fl)==2 and fl[0].IsSame(fl[1]))
        if seam:   # seam line of a closed surface: never drawn, unless it lies on the silhouette (HLR's outline sits on it)
            n=_face_normal_on_edge(e,fl[0],surf)
            if n is not None and abs(n@c)>1e-3: out.append((e,'seam'))
            continue
        if len(fl)!=2: continue
        n1=_face_normal_on_edge(e,fl[0],surf); n2=_face_normal_on_edge(e,fl[1],surf)
        if n1 is None or n2 is None or (n1@n2<cosd and not (rows and row(e))): continue
        d1,d2=n1@c,n2@c
        if d1*d2<0 or abs(d1)<1e-6 or abs(d2)<1e-6: continue   # silhouette / edge-on: keep
        if surf(fl[0]).GetType()==GeomAbs_Plane and surf(fl[1]).GetType()==GeomAbs_Plane:
            nfacet+=1; out.append((e,'facet'))
        else: out.append((e,'tangent'))
    return (out if kinds else [e for e,_ in out]),nfacet

def is_pictorial(view):
    """True for a trimetric / isometric view (not looking straight along a model axis)."""
    cam=np.asarray(VIEWDIR[view][0] if isinstance(view,str) else view[0],float); cam=cam/np.linalg.norm(cam)
    return np.sort(np.abs(cam))[-2]>1e-3

def _edge_pts3d(e,defl=0.02):
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    try:
        g=GCPnts_QuasiUniformDeflection(BRepAdaptor_Curve(e),defl)
        if g.IsDone() and g.NbPoints()>1:
            return np.array([[g.Value(i).X(),g.Value(i).Y(),g.Value(i).Z()] for i in range(1,g.NbPoints()+1)])
    except Exception: pass
    return None

def lines_in_box(lines,shape,r,u,pad=1.0):
    """(kept, n_dropped): a projected line can never leave the part's own projected bounding box. OCCT's HLR can turn a tiny curved
    edge seen end-on into a degenerate 2D curve whose sampling runs hundreds of mm off the part (seen on a vendor connector STEP:
    a 0.66 mm edge drew a 600 mm line and pushed the view scale down); any such line is dropped, nothing inside the box is touched."""
    if not lines: return lines,0
    b=shape.bounding_box()
    box=np.array([(x,y,z) for x in (b.min.X,b.max.X) for y in (b.min.Y,b.max.Y) for z in (b.min.Z,b.max.Z)])
    lo=np.array([(box@r).min(),(box@u).min()])-pad; hi=np.array([(box@r).max(),(box@u).max()])+pad
    kept=[p for p in lines if len(p)==0 or bool(((np.asarray(p)>=lo)&(np.asarray(p)<=hi)).all())]
    return kept,len(lines)-len(kept)

# View display modes, set per view as in SOLIDWORKS (DRAWING-RULES 14; the owner 2026-12-21). Every line mode draws
# tangent edges dashed ('tan', thinner and shorter dashes than hidden lines); seams of closed surfaces and mesh facet
# lines are never drawn in any mode. Hidden lines come only from a view's mode, never on their own.
#   hlr           hidden lines removed (default): visible solid, hidden not shown
#   hlv           hidden lines visible:           visible solid, hidden dashed
#   wire          wireframe:                      visible solid, hidden solid
#   shaded_edges  shaded with edges:              faces shaded, visible solid, hidden not shown
#   shaded        shaded:                         faces shaded, no lines at all
VIEW_MODES=('hlr','hlv','wire','shaded_edges','shaded')
VIEW_MODE_NAMES={'hlr':'HIDDEN LINES REMOVED','hlv':'HIDDEN LINES VISIBLE','wire':'WIREFRAME',
                 'shaded_edges':'SHADED WITH EDGES','shaded':'SHADED'}
_MODE_ALIASES={'hidden lines removed':'hlr','hidden_lines_removed':'hlr','hlr':'hlr','default':'hlr',
               'hidden lines visible':'hlv','hidden_lines_visible':'hlv','hlv':'hlv','hidden':'hlv',
               'wireframe':'wire','wire':'wire','shaded with edges':'shaded_edges','shaded_with_edges':'shaded_edges',
               'shaded_edges':'shaded_edges','shaded':'shaded'}

class BadViewMode(ValueError):
    """a view display mode that is not one of VIEW_MODES."""

def view_mode(m):
    """a view's display mode key from its name; None is the default, hidden lines removed."""
    if m is None or m=='': return 'hlr'
    k=_MODE_ALIASES.get(str(m).strip().lower())
    if not k: raise BadViewMode(f"view mode {m!r}: use one of {', '.join(VIEW_MODES)} (DRAWING-RULES 14)")
    return k

FOLLOW_FRONT=('top','right','left','back','bottom')      # projected from the front view: its children (DRAWING-RULES 14)

def _own_mode(spec,name):
    return view_mode(((spec or {}).get('view_modes') or {}).get(name,(spec or {}).get('view_mode')))

def mode_for(spec,name):
    """the display mode of view `name` from a spec: 'view_modes' {view: mode}, else 'view_mode' (all views), else hlr. A view projected
    from the front view, and a section in its place, always has the front view's mode: the parent drives (DRAWING-RULES 14)."""
    return _own_mode(spec,'front' if name in FOLLOW_FRONT else name)

def view_follow_warnings(spec,sheet=1):
    """a mode the spec gives a projected view that is not its parent's: not used, and said so (DRAWING-RULES 14)."""
    front=_own_mode(spec,'front')
    out=[dict(sheet=sheet,view=n,asked=k,drawn=front) for n in FOLLOW_FRONT if n in ((spec or {}).get('view_modes') or {}) and (k:=_own_mode(spec,n))!=front]
    for w in out: print(f"WARNING: {spec.get('pn')}: the {w['view']} view was asked in mode {w['asked']} but is drawn as its parent, the front view, is ({w['drawn']}): "
                        "set the front view's mode (DRAWING-RULES 14)")
    return out

def _soft_split(lines,tree,buf,kind):
    """split projected lines into (kept hard lines, tangent lines, n dropped): a line covered by seam or facet edges is
    never drawn; a line covered only by tangent edges is a tangent line (always kept, DRAWING-RULES 14)."""
    from shapely.geometry import LineString as _L
    from shapely.ops import unary_union
    keep=[]; tan=[]; dropped=0
    for p in lines:
        if len(p)<2 or tree is None: keep.append(p); continue
        ln=_L(p); ks=list(tree.query(ln))
        if ks and unary_union([buf[k] for k in ks]).covers(ln):
            hard=[buf[k] for k in ks if kind[k]!='tangent']   # seams and facets: never drawn
            if not (hard and unary_union(hard).covers(ln)): tan.append(p)
            else: dropped+=1
            continue
        keep.append(p)
    return keep,tan,dropped

class _NearestFace:
    """the nearest face of `shape` along the view direction through a view-plane point (exact B-rep ray casts). Only the
    faces whose projected box holds the point are tried (an STRtree of the faces' projected boxes). A face the CAD kernel
    can't cast a ray at (it raises, Standard_NullObject on a maker's connector model, or gives no answer) is remembered in
    `bad`; where it could be the nearest one there is no answer (`unsure`), and every other point is answered as usual."""
    def __init__(s,shape,c,r,u):
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopAbs import TopAbs_FACE
        from OCP.TopoDS import TopoDS
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        from shapely.geometry import box as _box
        from shapely.strtree import STRtree
        s.c,s.r,s.u=c,r,u
        s.faces=[]; s.tops=[]; s.bad={}; s.unsure=False; boxes=[]; hi=-1e18
        from OCP.TopAbs import TopAbs_SOLID
        add=_ocp(BRepBndLib,'Add_s','Add'); cast=_ocp(TopoDS,'Face_s','Face')
        s.owner=[]; s.who=None; outline=outline_solids(shape); todo=[]; sx=TopExp_Explorer(shape.wrapped,TopAbs_SOLID); n=0
        while sx.More(): todo.append((TopExp_Explorer(sx.Current(),TopAbs_FACE),n if n in outline else None)); n+=1; sx.Next()
        todo.append((TopExp_Explorer(shape.wrapped,TopAbs_FACE,TopAbs_SOLID),None))      # faces that are in no solid
        for ex,own in todo:
          while ex.More():
            f=cast(ex.Current()); bb=Bnd_Box(); add(f,bb,True)
            if not bb.IsVoid():
                s.owner.append(own)
                m0,m1=bb.CornerMin(),bb.CornerMax(); x0,y0,z0,x1,y1,z1=m0.X(),m0.Y(),m0.Z(),m1.X(),m1.Y(),m1.Z()
                P=np.array([(x,y,z) for x in (x0,x1) for y in (y0,y1) for z in (z0,z1)])
                a_,b_=P@r,P@u; top=float((P@c).max()); hi=max(hi,top)
                s.faces.append(f); s.tops.append(top); boxes.append(_box(a_.min()-1e-3,b_.min()-1e-3,a_.max()+1e-3,b_.max()+1e-3))
            ex.Next()
        s.tree=STRtree(boxes) if boxes else None; s.ix={}; s.top=hi+10.0
    def __call__(s,a,b):
        return s.hit(a,b)[0]
    def height(s,a,b):
        """how far toward the viewer (along c) the nearest face is at view-plane point (a, b); None when the ray hits nothing."""
        f,w=s.hit(a,b)
        return None if f is None else s.top-w
    def hit(s,a,b):
        """(nearest face, ray parameter from s.top) at view-plane point (a, b), or (None, None): nothing there, or `unsure`."""
        from OCP.IntCurvesFace import IntCurvesFace_Intersector
        from OCP.gp import gp_Lin,gp_Pnt,gp_Dir
        from shapely.geometry import Point as _P
        s.unsure=False; s.who=None      # who: the outline-only solid the nearest face is on, if it is on one (DRAWING-RULES 16c)
        if s.tree is None: return None,None
        o=a*s.r+b*s.u+s.top*s.c
        L=gp_Lin(gp_Pnt(*map(float,o)),gp_Dir(*map(float,-s.c)))
        best=None; bw=1e300; unread=[]
        for k in s.tree.query(_P(a,b)):
            k=int(k); ix=s.ix.get(k)
            if k in s.bad: unread.append(k); continue
            try:
                if ix is None: ix=s.ix[k]=IntCurvesFace_Intersector(s.faces[k],1e-6)
                ix.Perform(L,-1e-9,1e12); why='' if ix.IsDone() else 'the CAD kernel gave no answer'
            except Exception as e: why=_why(e)
            if why: s.bad[k]=why; unread.append(k); continue
            for i in range(1,ix.NbPnt()+1):
                w=ix.WParameter(i)
                if w<bw: bw=w; best=s.faces[k]; s.who=s.owner[k]
        if any(s.top-s.tops[k]<bw+1e-6 for k in unread): s.unsure=True; return None,None      # it may be in front; one wholly behind can't be
        return best,(bw if best is not None else None)

SMALL_PART=0.02     # a part under 2 % of the longest side of what its view shows draws as an outline (DRAWING-RULES 16c)
REAL_FACETS=[False]      # spec 'real_facets': this drawing's flats are the design, not a mesh

_SOLID_FACTS=_ByShape()      # solid -> what outline_solids found out about it: every view of a drawing asks again about the same parts
_MESH_FACTS=_ByShape()       # the same solid wherever it was moved to (install steps, the many copies of one screw) -> [(turn, mesh_made)]

def forget_solids():
    """drop what is remembered about solids (each drawing starts with nothing, so a long session does not keep old models)."""
    _SOLID_FACTS.d.clear(); _MESH_FACTS.d.clear()

def _longest_side(s):
    e=_SOLID_FACTS.get(s.wrapped)
    return e[1] if e else _SOLID_FACTS.put(s.wrapped,max(s.bounding_box().size))

def _mesh_made(s):
    """mesh_made of a solid, worked out once per part and turn: it depends on the angles between faces only, not on the place."""
    from OCP.TopLoc import TopLoc_Location
    t=s.wrapped.Location().Transformation(); turn=tuple(t.Value(i,j) for i in (1,2,3) for j in (1,2,3))
    home=s.wrapped.Located(TopLoc_Location()); e=_MESH_FACTS.get(home); known=e[1] if e else _MESH_FACTS.put(home,{})
    if turn not in known: known[turn]=mesh_made(s)
    return known[turn]

def outline_solids(shape):
    """{index: why} of the solids of a view that draw as their outline only: 'mesh' (made of triangles) or 'small'."""
    sols=shape.solids(); out={}
    big=max(shape.bounding_box().size)*SMALL_PART if len(sols)>1 else 0
    for i,s in enumerate(sols):
        if not REAL_FACETS[0] and _mesh_made(s)=='mesh': out[i]='mesh'
        elif big and _longest_side(s)<big: out[i]='small'
    return out

def mesh_made(solid):
    """'mesh' when a solid is a scan or a shape cut into flat triangles (scan_like), 'facets' when only its curves are rows of equal narrow
    flats (12 or more sides to a circle), else None: a real solid, drawn with all its lines (DRAWING-RULES 16c)."""
    fs=solid.faces()
    if len(fs)<12 or REAL_FACETS[0]: return None
    flat=[f for f in fs if f.geom_type==GeomType.PLANE]
    if scan_like(solid): return 'mesh'
    return 'facets' if len(flat)>=6 and facet_curves(_edge_face_map(solid)) else None

def facet_curves(pairs,surf=None):
    """the edges between the flats of a curve that was cut into flats: rows of 6 or more flat faces that turn by the same angle, up to
    31 degrees each and 80 degrees or more together, and face 6 or more ways (14 equal slopes cut from one top face are no curve). [edge]"""
    if REAL_FACETS[0]: return []
    from OCP.GeomAbs import GeomAbs_Plane
    surf=surf or _Surfaces(); turn=[]
    for e,fl in pairs:
        if len(fl)!=2 or fl[0].IsSame(fl[1]) or any(surf(f).GetType()!=GeomAbs_Plane for f in fl): continue
        n1,n2=(_face_normal_on_edge(e,f,surf) for f in fl); a=math.degrees(math.acos(max(-1.0,min(1.0,float(n1@n2)))))
        if .5<a<31: ax=np.cross(n1,n2); turn.append((e,hash(fl[0]),hash(fl[1]),a,ax/np.linalg.norm(ax),n1,n2))
    left=list(turn); out=[]
    while left:
        row=[left.pop(0)]; ends={row[0][1],row[0][2]}; grow=True
        while grow:
            grow=False
            for t in left[:]:
                if (t[1] in ends or t[2] in ends) and abs(t[3]-row[0][3])<.15*row[0][3] and abs(abs(t[4]@row[0][4])-1)<1e-3:
                    row.append(t); ends|={t[1],t[2]}; left.remove(t); grow=True
        ways=[]      # the directions the row's flats face: a curve keeps turning, many equal slopes off one flat face only two or three ways
        for n in (n for t in row for n in t[5:7]):
            if all(float(n@w)<math.cos(math.radians(row[0][3]/2)) for w in ways): ways.append(n)
        if len(row)>=5 and len(ways)>=6 and sum(t[3] for t in row)>=(80 if row[0][3]<=16 else 170): out+=[t[0] for t in row]
    return out

def mesh_warnings(pn,named):
    """[dict(part, kind, faces)] for the bodies that come from a mesh: and how they are drawn; a note, never a hold."""
    out=[]
    for name,shs in named:
        for s in (q for sh in shs for q in sh.solids()):
            k=mesh_made(s)
            if k and not any(w['part']==name and w['kind']==k and w['faces']==len(s.faces()) for w in out): out.append(dict(part=name,kind=k,faces=len(s.faces())))
    for w in out:
        print(f"NOTE: {pn}: {w['part']}: "+(f"a mesh of {w['faces']} flat triangles, so only its outline is drawn" if w['kind']=='mesh' else
              "curves cut into flats, so it draws as the curve, without lines between the flats (spec 'real_facets': True draws them)")+" (DRAWING-RULES 16c)")
    return out

class MeshBody(ValueError):
    """the part to be drawn is a scan or a mesh, not a model: no drawing is made of it (DRAWING-RULES 16d)."""

MESH_FILES=('.stl','.ply','.obj','.3mf','.off','.amf','.glb','.gltf')      # scan and mesh files: never a drawing's model
_REBUILD=("A scan or a mesh only brings a shape into CAD and is never the finished part: rebuild it as a real model first, "
          "then draw that model")

def scan_like(solid):
    """True when a body of flat triangles (12 or more faces, most of them triangles) is a scan or a shape cut into triangles, and not a
    design of flat faces: at least half of its edges join two flats that turn less than 31 degrees (a curve or a flat cut into
    triangles). A die, a pyramid or a cut gem has a sharp edge almost everywhere and is not. Large bodies are sampled."""
    fs=solid.faces()
    if REAL_FACETS[0] or len(fs)<12 or any(f.geom_type!=GeomType.PLANE for f in fs) or sum(len(f.edges())==3 for f in fs)<.6*len(fs): return False
    pairs=[(e,fl) for e,fl in _edge_face_map(solid) if len(fl)==2 and not fl[0].IsSame(fl[1])]
    pairs=pairs[::max(1,len(pairs)//4000)]
    if not pairs: return True      # loose triangles that share no edge: a scan that was never stitched
    soft=0
    for e,fl in pairs:
        n1,n2=(_face_normal_on_edge(e,f) for f in fl)
        soft+=math.degrees(math.acos(max(-1.0,min(1.0,float(n1@n2)))))<31
    return soft>=.5*len(pairs)

def refuse_mesh_file(pn,path):
    """stop before a scan or mesh file is read as a drawing's model (DRAWING-RULES 16d)."""
    if str(path).lower().endswith(MESH_FILES):
        raise MeshBody(f"{pn}: NO DRAWING MADE: {os.path.basename(str(path))} is a scan or mesh file, not a model. {_REBUILD} (DRAWING-RULES 16d)")

def refuse_mesh(pn,shape):
    """stop when the part a drawing is of is a scan or a mesh (`scan_like`): it is not drawn and not
    dimensioned (DRAWING-RULES 16d). A model with real curves, splines or many small faces passes; so do flats that are
    the design (spec 'real_facets')."""
    for s in (shape.solids() or [shape]):
        if scan_like(s):
            raise MeshBody(f"{pn}: NO DRAWING MADE: this part is a scan or a mesh ({len(s.faces())} flat triangles), not a model, and "
                           f"a mesh can't be dimensioned. {_REBUILD}. When the flat faces are the design, set spec 'real_facets': True "
                           "(DRAWING-RULES 16d)")

def _why(e):
    """an exception in words; the CAD kernel's own often have no message."""
    return f"{type(e).__name__}: {e}".rstrip(': ')

def _same_face(f1,f2):
    return f1 is not None and f2 is not None and f1.IsSame(f2)

def drop_covered(vis,shape,c,r,u,tol=1e-3,eps=0.05,min_len=0.05,found=None):
    """(kept lines, n pieces dropped). OCCT HLR can call an edge visible where it lines up exactly, in the view, with a
    visible edge nearer the viewer (custom-pdm CPDM-ENC-100-F1, 2026-12-22: an input-board edge under a lid slot side
    drew a solid line on past the slot, across the lid). Every visible line is checked with exact ray casts along the
    view direction, just either side of it: when both rays hit the same face first, the line runs across the inside of
    a face nearer the viewer, so it is hidden there and is dropped. A line that partly lines up with another visible
    line is checked part by part (only its parts that line up with nothing). Real edges always have a different face
    (or nothing) on one side, so they stay. Exact B-rep ray casts, never a mesh. A line over a face no ray can be cast at
    stays, and `found` (a dict) then gets lines: how many stayed unchecked, faces: how many faces did it, why."""
    from shapely.geometry import LineString as _L
    from shapely.strtree import STRtree
    from shapely.ops import unary_union
    from shapely import intersection as _meet, length as _lengths
    L=[_L(p) if len(p)>=2 else None for p in vis]
    idx=[i for i,g in enumerate(L) if g is not None and g.length>tol]
    if not idx: return vis,0
    tree=STRtree([L[i] for i in idx]); buf={}
    out=[]; dropped=0; nf=_NearestFace(shape,c,r,u); unchecked=0
    def hidden(q):
        nonlocal unchecked
        for t in (0.5,0.25,0.75):
            d=q.length*t; a=np.array(q.interpolate(d).coords[0])
            a0=np.array(q.interpolate(max(0,d-0.01)).coords[0]); a1=np.array(q.interpolate(min(q.length,d+0.01)).coords[0])
            tv=a1-a0; n=np.linalg.norm(tv)
            if n<1e-12: return False
            nv=np.array([-tv[1],tv[0]])/n*eps
            f1=nf(*(a+nv)); no=nf.unsure; w1=nf.who; f2=nf(*(a-nv))
            if no or nf.unsure: unchecked+=1; return False
            if not _same_face(f1,f2) and (w1 is None or w1!=nf.who): return False      # an outline-only solid keeps no line inside its outline
        return True
    for i,p in enumerate(vis):
        g=L[i]
        if g is None or g.length<=tol: out.append(p); continue
        near=[idx[k] for k in tree.query(g.buffer(tol)) if idx[k]!=i]
        around=[buf[j] if j in buf else buf.setdefault(j,L[j].buffer(tol)) for j in near]
        # lines that only touch this one at an end cover next to nothing even when added up: no need to join their outlines first
        cover=unary_union(around) if near and _lengths(_meet(g,around)).sum()>=min_len*0.99 else None
        if cover is not None and g.intersection(cover).length>=min_len:
            rest=g.difference(cover)
            pieces=[q for q in (rest.geoms if hasattr(rest,'geoms') else [rest]) if isinstance(q,_L) and q.length>=min_len]
        else: pieces=[g]
        bad=[q for q in pieces if hidden(q)]
        if not bad: out.append(p); continue
        dropped+=len(bad)
        if len(bad)==1 and bad[0] is g: continue
        keep=g.difference(unary_union([q.buffer(tol*0.5) for q in bad]))
        for q in (keep.geoms if hasattr(keep,'geoms') else [keep]):
            if isinstance(q,_L) and q.length>tol: out.append(np.asarray(q.coords))
    if unchecked and found is not None: found.update(lines=unchecked,faces=len(nf.bad),why='; '.join(sorted(set(nf.bad.values()))))
    return out,dropped

def project(shape,view,hidden=False,defl=0.02,soft_deg=SOFT_EDGE_DEG,return_tangent=False,mode=None):
    """Exact B-rep hidden-line removal (OCCT HLR) - never a mesh. The view's display mode (view_mode) decides the
    hidden lines: only 'hlv' and 'wire' return them; the `hidden` argument is ignored (hidden lines never come on
    their own). Seam and facet edges (see soft_edges) are filtered out unless they are silhouettes, in every mode.
    Tangent edges (where a blend meets its neighbours) are kept apart in every view, orthographic and pictorial,
    and drawn dashed (DRAWING-RULES 14); there is no switch to drop them (only the Shaded mode hides every line,
    when the view is drawn). Hidden tangent edges join the
    tangent lines when the mode shows hidden lines.
    return_tangent=True returns (vis, hid, basis, tangent_lines); otherwise tangent lines are appended to vis."""
    mode=view_mode(mode)
    cam,up=VIEWDIR[view] if isinstance(view,str) else view
    c,r,u=basis(cam,up)
    v,h=shape.project_to_viewport(tuple(c*5000),tuple(u),(0,0,0))
    vis=[edge_pts(e,defl) for e in v]
    hid=[edge_pts(e,defl) for e in h] if mode in ('hlv','wire') else []
    nsoft=nfacet=0; dropped=0; tan=[]
    if soft_deg and (vis or hid):
        from shapely.geometry import LineString as _L
        from shapely.strtree import STRtree
        se,nfacet=soft_edges(shape,c,soft_deg,kinds=True); nsoft=len(se)
        from OCP.GeomAbs import GeomAbs_Line
        buf=[]; kind=[]
        for e,k in se:
            p=_edge_pts3d(e,defl)
            if p is None or len(p)<2: continue
            q=np.c_[p@r,p@u]
            if np.ptp(q,axis=0).max()<1e-6: continue
            # straight edges project exactly: tiny tolerance so a real silhouette 0.002 mm from a facet line survives;
            # curved soft edges are matched against our own polyline, so allow the sampling deflection
            tol=1e-4 if BRepAdaptor_Curve(e).GetType()==GeomAbs_Line else 1.5*defl
            buf.append(_L(q).buffer(tol)); kind.append(k)
        tree=STRtree(buf) if buf else None
        vis,tan,d1=_soft_split(vis,tree,buf,kind)
        hid,htan,d2=_soft_split(hid,tree,buf,kind)
        tan+=htan; dropped=d1+d2
    vis,out_v=lines_in_box(vis,shape,r,u); tan,out_t=lines_in_box(tan,shape,r,u); hid,out_h=lines_in_box(hid,shape,r,u)
    unread={}
    try:
        vis,covered=drop_covered(vis,shape,c,r,u,found=unread)
        if tan and outline_solids(shape): tan,_=drop_covered(tan,shape,c,r,u)
    except Exception as e:      # never lose a view over the check itself
        covered=0; unread=dict(lines=len(vis),faces=None,why=_why(e))
    if unread:
        print(f"WARNING: covered-line check: {'skipped' if unread['faces'] is None else str(unread['lines'])+' line(s) not checked'} in view {view}"
              +(f", over {unread['faces']} face(s) the CAD kernel can't read" if unread['faces'] else '')+f" ({unread['why']}): look there for a line that should be hidden")
    if covered: print(f"NOTE: {covered} visible line piece(s) under a nearer face dropped in view {view} (HLR coincident-edge fix)")
    if out_v+out_t+out_h: print(f"WARNING: {out_v+out_t+out_h} projected line(s) outside the part's own box dropped in view {view} (HLR artifact)")
    LAST_PROJECT_STATS.clear()
    LAST_PROJECT_STATS.update(view=view,mode=mode,visible=len(vis),hidden=len(hid),soft_3d=nsoft,planar_facets=nfacet,dropped=dropped,
                              tangent=len(tan),outside_box=out_v+out_t+out_h,covered=covered,covered_unchecked=unread)
    if return_tangent: return vis,hid,(c,r,u),tan
    return vis+tan,hid,(c,r,u)

def shade_faces(shape,c,r,u,tol=None):
    """the shaded faces of a view, from the B-rep's own triangulation: (uv triangles (n,3,2), depth (n,3) toward the
    viewer, grey 0..1 per face) with a light just above and left of the viewer. Drawn as a picture with a depth buffer
    (shade_raster), so near faces always hide far ones; no triangle or mesh edge is ever drawn (DRAWING-RULES 16)."""
    bb=shape.bounding_box(); size=max(bb.size.X,bb.size.Y,bb.size.Z,1.0)
    try: pts,tris=shape.tessellate(tol or size/400,0.3)
    except Exception as e:
        print(f"WARNING: shaded view: tessellation failed ({e}); faces left white"); return None
    P=np.array([[p.X,p.Y,p.Z] for p in pts]); T=np.asarray(tris,int)
    if not len(T): return None
    A,B,C=P[T[:,0]],P[T[:,1]],P[T[:,2]]
    n=np.cross(B-A,C-A); ln=np.linalg.norm(n,axis=1); ok=ln>1e-12; n[ok]/=ln[ok,None]
    L=c*0.75+u*0.5-r*0.35; L/=np.linalg.norm(L)
    grey=0.45+0.5*np.abs(n@L)                       # two-sided: STEP face orientation is not trusted
    X=np.stack([A,B,C],axis=1)[ok]
    return np.stack([X@r,X@u],axis=2),X@c,grey[ok]

def shade_raster(data,uv0,uv1,px_per_unit):
    """rasterise shaded faces into an RGBA picture covering uv0..uv1 (white background transparent) with a depth
    buffer: the nearest face wins at every pixel."""
    uvt,dep,grey=data
    W=max(2,min(3000,int((uv1[0]-uv0[0])*px_per_unit)+1)); H=max(2,min(3000,int((uv1[1]-uv0[1])*px_per_unit)+1))
    sx=(W-1)/max(uv1[0]-uv0[0],1e-9); sy=(H-1)/max(uv1[1]-uv0[1],1e-9)
    zb=np.full((H,W),-np.inf); img=np.ones((H,W,4)); img[...,3]=0
    xs=(uvt[:,:,0]-uv0[0])*sx; ys=(uvt[:,:,1]-uv0[1])*sy
    for k in range(len(uvt)):
        x=xs[k]; y=ys[k]; z=dep[k]
        x0=max(int(np.floor(x.min())),0); x1=min(int(np.ceil(x.max())),W-1)
        y0=max(int(np.floor(y.min())),0); y1=min(int(np.ceil(y.max())),H-1)
        if x1<x0 or y1<y0: continue
        gx,gy=np.meshgrid(np.arange(x0,x1+1),np.arange(y0,y1+1))
        d=(y[1]-y[2])*(x[0]-x[2])+(x[2]-x[1])*(y[0]-y[2])
        if abs(d)<1e-12: continue
        w0=((y[1]-y[2])*(gx-x[2])+(x[2]-x[1])*(gy-y[2]))/d
        w1=((y[2]-y[0])*(gx-x[2])+(x[0]-x[2])*(gy-y[2]))/d
        w2=1-w0-w1
        m=(w0>=-1e-3)&(w1>=-1e-3)&(w2>=-1e-3)
        if not m.any(): continue
        zz=w0*z[0]+w1*z[1]+w2*z[2]
        sub=zb[y0:y1+1,x0:x1+1]; m&=zz>sub
        sub[m]=zz[m]
        im=img[y0:y1+1,x0:x1+1]; im[m,0]=im[m,1]=im[m,2]=grey[k]; im[m,3]=1.0
    return img[::-1]

def on_visible(view_obj,pg,tol=0.4):
    """True if page point pg lies on a visible line of the view (so a leader there points at something drawn)."""
    from shapely.geometry import LineString as _L, Point as _P
    P_=_P(pg)
    for p in view_obj.vis:
        if len(p)<2: continue
        q=np.array([view_obj.uv2pg(x) for x in p])
        if (q[:,0].min()-tol>pg[0] or q[:,0].max()+tol<pg[0] or q[:,1].min()-tol>pg[1] or q[:,1].max()+tol<pg[1]): continue
        if _L(q).distance(P_)<tol: return True
    return False

def circle_marks(shape,view_obj,min_sweep_deg=150.0,min_r=0.5):
    """Center marks for holes (full circles) and arcs (sweep >= min_sweep_deg) whose axis is along the
    view direction and which actually show as visible lines in that view. Exact B-rep circles only.
    Returns [(page_xy, page_radius, 'hole'|'arc')], concentric circles merged (smallest radius kept, for the mark)."""
    from OCP.GeomAbs import GeomAbs_Circle
    import feat
    v=view_obj; c=v.c; found={}; letter=feat.in_text(shape)
    vis_lines=[np.array([v.uv2pg(q) for q in p]) for p in v.vis if len(p)>1]
    if not vis_lines: return []
    from shapely.geometry import LineString as _L, Point as _P
    from shapely.strtree import STRtree
    VL=[_L(p) for p in vis_lines]; tree=STRtree(VL)
    for e in shape.edges():
        a=BRepAdaptor_Curve(e.wrapped)
        if a.GetType()!=GeomAbs_Circle: continue
        ci=a.Circle(); ax=ci.Axis().Direction(); ax=np.array([ax.X(),ax.Y(),ax.Z()])
        if abs(abs(ax@c)-1)>1e-4 or letter(e): continue
        R_=ci.Radius()
        if R_<min_r: continue
        sweep=math.degrees(abs(a.LastParameter()-a.FirstParameter()))
        full=sweep>359.0
        if not full and sweep<min_sweep_deg: continue
        loc=ci.Location(); ctr=np.array([loc.X(),loc.Y(),loc.Z()])
        pc=v.P(ctr); rp=R_*v.scale
        # visible? most of the projected curve must lie on visible HLR lines
        ts=np.linspace(a.FirstParameter(),a.LastParameter(),13)
        pts=[v.P(np.array([a.Value(t).X(),a.Value(t).Y(),a.Value(t).Z()])) for t in ts]
        on=0
        for q in pts:
            P_=_P(q); 
            if any(VL[k].distance(P_)<0.05 for k in tree.query(P_.buffer(0.05))): on+=1
        if on<0.6*len(pts): continue
        key=(round(pc[0],1),round(pc[1],1))
        kind='hole' if full else 'arc'
        old=found.get(key)   # concentric circles: one mark, sized to the smallest so it stays inside every one of them
        found[key]=(pc,rp,kind) if old is None else (old[0],min(rp,old[1]),'hole' if 'hole' in (kind,old[2]) else 'arc')
    return list(found.values())

def view_defl(shape,scale=1.0):
    """how close the points of a view's curves follow the curve (mm). Over 100 m a curve needs no more points than one of 100 m: they print the same."""
    bb=shape.bounding_box(optimal=False); return 0.01/max(scale,0.2)*max(1.0,max(*bb.size)/1e5)

class View:
    """A placed view. world->uv via basis; uv->page via center & scale."""
    def __init__(s,shape,view,scale,hidden=False,name='',defl=None,section=None,polys=None,soft_deg=None,mode=None,threads=None):
        import threads as _TH
        s.shape=shape; s._near=None; s.threads=(_TH.of(shape) if shape is not None else []) if threads is None else threads      # drawn as the thread symbol (DRAWING-RULES 16b)
        s.view=view; s.scale=scale; s.name=name; s.hatches=[]; s.tan=[]; s.mode=view_mode(mode); s.shade=None
        s.stats={}
        if polys is not None:  # precomputed
            s.vis,s.hid,(s.c,s.r,s.u)=polys[:3]
            if len(polys)>3: s.tan=list(polys[3])
        else:
            s.vis,s.hid,(s.c,s.r,s.u),s.tan=viewjobs.project(shape,view,hidden,defl or view_defl(shape,scale),
                                                            SOFT_EDGE_DEG if soft_deg is None else soft_deg,s.mode)
            s.stats=dict(LAST_PROJECT_STATS)
            if s.mode in ('shaded','shaded_edges'): s.shade=shade_faces(shape,s.c,s.r,s.u)
        allp=np.vstack(s.vis+s.hid+s.tan) if (s.vis or s.hid or s.tan) else np.zeros((1,2))
        s.umin,s.vmin=allp.min(0); s.umax,s.vmax=allp.max(0)
        s.w=(s.umax-s.umin)*scale; s.h=(s.vmax-s.vmin)*scale
        s.cx=s.cy=0
    def place(s,cx,cy): s.cx,s.cy=cx,cy; return s
    def near(s,q):
        """how far toward the viewer the part's nearest face is at view-plane point q; None where there is none."""
        if s._near is None: s._near=_NearestFace(s.shape,s.c,s.r,s.u)
        return s._near.height(float(q[0]),float(q[1]))
    def lines(s,scale=None):
        """[(view-plane line, style)] as the view's mode draws them, thread symbols included; scale: a detail's own."""
        import threads as _TH
        if s.mode=='shaded': return []
        th,rings=_TH.symbol(s,scale)
        return [(p,sty) for ls,sty in ((s.hid,'vis' if s.mode=='wire' else 'hid'),(s.vis,'vis'),(s.tan,'tan')) for p in ls if not (rings and _TH.covered(p,rings))]+th
    def uv(s,p): p=np.asarray(p,float); return np.array([p@s.r,p@s.u])
    def P(s,p):  # world 3D -> page
        q=s.uv(p); return s.uv2pg(q)
    def uv2pg(s,q): return np.array([s.cx+(q[0]-(s.umin+s.umax)/2)*s.scale, s.cy+(q[1]-(s.vmin+s.vmax)/2)*s.scale])
    def bbox(s): return (s.cx-s.w/2,s.cy-s.h/2,s.cx+s.w/2,s.cy+s.h/2)
    def drawn_lines(s):
        """the view's lines on the page (visible, tangent, and hidden where the mode draws them), for side checks."""
        ls=s.vis+s.tan+(s.hid if s.mode in ('hlv','wire') else [])
        return [np.array([s.uv2pg(q) for q in p]) for p in ls if len(p)>1]
    def edge_point(s,orient,end,side,tol=0.05):
        """the drawn point an overall dimension measures from (DRAWING-RULES 62): orient 'h' takes the leftmost
        (end 'min') or rightmost ('max') drawn points, 'v' the lowest or highest, and of those the one nearest the
        dimension line's side ('below' / 'above' / 'left' / 'right'), so the extension line starts at the real edge,
        not at the corner of the view's box."""
        P=np.vstack(s.drawn_lines() or [np.array([s.bbox()[:2],s.bbox()[2:]])])
        k=0 if orient=='h' else 1
        ex=P[:,k].min() if end=='min' else P[:,k].max()
        Q=P[np.abs(P[:,k]-ex)<=tol]
        j=1-k; pick={'below':Q[:,j].argmin,'left':Q[:,j].argmin,'above':Q[:,j].argmax,'right':Q[:,j].argmax}[side]()
        return np.array([ex,Q[pick,j]] if k==0 else [Q[pick,j],ex])
    def draw(s,sh,label=None,label_scale=True):
        # the view's display mode decides what is drawn (DRAWING-RULES 14): hidden lines only in hlv (dashed) and wire
        # (solid), tangent edges dashed in every line mode, shaded modes fill the faces, plain shaded has no lines at all
        if s.shade is not None:   # shaded faces as a picture under the lines, about 12 px per page mm
            pad=0.5/max(s.scale,1e-9); uv0=(s.umin-pad,s.vmin-pad); uv1=(s.umax+pad,s.vmax+pad)
            img=shade_raster(s.shade,uv0,uv1,12*s.scale)
            a=s.uv2pg(uv0); b=s.uv2pg(uv1); sh.raster(img,a[0],a[1],b[0],b[1])
        for loops in s.hatches: sh.hatch([[s.uv2pg(q) for q in l] for l in loops])
        if s.stats.get('covered_unchecked') and s.mode!='shaded': sh.covered_unchecked.append(dict(view=s.name or (s.view if isinstance(s.view,str) else str(s.view)),**s.stats['covered_unchecked']))
        for p,sty in s.lines(): sh.pl([s.uv2pg(q) for q in p],sty)
        n=s.name or s.view; scales.view_box(sh,f"the {'trimetric' if n=='iso' else n} view" if isinstance(n,str) else 'another view',s.bbox())
        if label:
            x0,y0,x1,y1=s.bbox()
            sh.txt(s.cx,y0-s.lab_off if hasattr(s,'lab_off') else y0-9,label+(f"\nSCALE {scale_str(s.scale)}" if label_scale else ''),h=3.5,va='top',bold=True)

def _require_capped(half):
    """Raise unless every solid of a section cut is closed and valid (a capped section)."""
    from OCP.BRep import BRep_Tool
    sols=half.solids() if half is not None else []
    if not sols:
        raise RuntimeError("section view: nothing left after the cut (or the part is not a solid)")
    for s_ in sols:
        if not s_.is_valid or not all(BRep_Tool.IsClosed_s(sh.wrapped) for sh in s_.shells()):
            raise RuntimeError("section view: cut result is not a closed solid; sections must be capped, never open")

def section_view(solid,view,origin,scale,name,mode=None):
    """cut solid with plane through origin normal to view cam dir; keep far side; hatch cut faces."""
    cam,up=VIEWDIR[view]; c,r,u=basis(cam,up)
    pl=Plane(origin=tuple(origin),z_dir=tuple(c))
    half=solid.split(pl,keep=Keep.BOTTOM)
    _require_capped(half)   # rule: section views are capped solids, never open cut faces (hollow-shell look)
    import threads as _TH
    v=View(half,view,scale,name=name,mode=mode,threads=_TH.of(solid))
    o=np.asarray(origin,float); loops_all=[]
    for f in half.faces():
        if f.geom_type!=GeomType.PLANE: continue
        n=np.array(tuple(f.normal_at())); ctr=np.array(tuple(f.center()))
        if abs(abs(n@c)-1)<1e-4 and abs((ctr-o)@c)<1e-3:
            from shapely.geometry import Polygon as SP
            from shapely.ops import unary_union
            vs,tris=f.tessellate(0.02,0.2)
            uvp=[v.uv(np.array(tuple(p))) for p in vs]
            polys=[SP([uvp[a],uvp[b],uvp[c]]).buffer(1e-4) for a,b,c in tris]
            U=unary_union(polys).buffer(-1e-4)
            geoms=[U] if U.geom_type=='Polygon' else list(U.geoms)
            loops=[]
            for g in geoms:
                if g.is_empty: continue
                loops_all.append([np.array(g.exterior.coords)]+[np.array(i.coords) for i in g.interiors])
            continue
            loops_all.append(loops)
    if not loops_all:
        raise RuntimeError(f"section view {name!r}: no cut face on the section plane (the plane misses the part, or the cut is open); "
                           "sections must be capped")
    v.hatches=loops_all
    return v

# ---------------- dimensions ----------------
def near_same(vals,tol=0.005):
    """the values in order, those within tol of the one before it left out; each kept as the model has it, not rounded."""
    out=[]
    for v in sorted(float(q) for q in vals):
        if not out or v-out[-1]>tol: out.append(v)
    return out

def fmt(x,dec=1):
    s=places_text(x,dec)
    if dec>0: s=s.rstrip('0').rstrip('.') if '.' in s else s
    return s

EXT_GAP=1.0    # extension line: starts this far from the drawn edge it measures (DRAWING-RULES 62; the owner 2026-12-22)
EXT_OVER=1.0   # ... and ends this far past the arrow tip
TEXT_GAP=1.0   # the dimension line stops this far before and after its value (DRAWING-RULES 62)

def dim_text_box(text,h=TH):
    """(width, height) of a dimension's value block on the page: a tolerance under the value counts as part of it."""
    t=str(text); return _tw(t,h),(t.count('\n')+1)*h*1.6

def dim_lin(sh,p1,p2,orient,at,text,ext_gap=EXT_GAP,ext_over=EXT_OVER,h=TH):
    """p1,p2 page pts; orient 'h' measures x-dist with dim line at y=at; 'v' measures y-dist with dim line at x=at.
    The value sits in the middle of the dimension line, centred on it both ways, and the line stops TEXT_GAP before
    and after it (the owner 2026-12-22, DRAWING-RULES 62). When the value does not fit between the arrows, the arrows
    go outside and the value sits just past the far end of the line. Extension lines start ext_gap from the point and
    end ext_over past the dimension line."""
    p1=np.asarray(p1,float); p2=np.asarray(p2,float)
    if orient=='h':
        a=np.array([p1[0],at]); b=np.array([p2[0],at])
        for p in (p1,p2):
            sgn=1 if at>p[1] else -1
            sh.ext((p[0],p[1]+sgn*ext_gap),(p[0],at+sgn*ext_over))
    else:
        a=np.array([at,p1[1]]); b=np.array([at,p2[1]])
        for p in (p1,p2):
            sgn=1 if at>p[0] else -1
            sh.ext((p[0]+sgn*ext_gap,p[1]),(at+sgn*ext_over,p[1]))
    if (b-a)[0 if orient=='h' else 1]<0: a,b=b,a
    L=np.linalg.norm(b-a); m=(a+b)/2; d=(b-a)/max(L,1e-9)
    tw,th=dim_text_box(text,h); along=tw if orient=='h' else th   # the value's size along the dimension line
    sh.rects.append((min(a[0],b[0])-1,min(a[1],b[1])-1,max(a[0],b[0])+1,max(a[1],b[1])+1))
    if L>=along+2*TEXT_GAP+2*ARROW_L+1.0:   # value between the arrows, the line broken round it
        g=along/2+TEXT_GAP
        sh.line(a,m-d*g,'dim'); sh.line(m+d*g,b,'dim'); sh.arrow(a,b); sh.arrow(b,a)
        sh.txt(m[0],m[1],text,h=h)
    else:                                   # too short: arrows outside pointing in, value just past the far end
        sh.line(a-d*7,a,'dim'); sh.line(b,b+d*(4+TEXT_GAP),'dim')
        if L>2*ARROW_L: sh.line(a,b,'dim')
        sh.arrow(a,a-d*3); sh.arrow(b,b+d*3)
        e=b+d*(4+2*TEXT_GAP)
        if orient=='h': sh.txt(e[0],e[1],text,h=h,ha='left')
        else: sh.txt(e[0],e[1],text,h=h,va='bottom')

def ext_lines_score(sh,view,p1,p2,orient,at,gap=EXT_GAP,over=EXT_OVER):
    """(crossings, ext, run) for one placement of a dimension (DRAWING-RULES 62): crossings = drawn lines on the sheet its two
    extension lines cross, a dimension line included; ext = other dimensions' extension lines they cross, which is allowed; run = mm the extension lines run alongside the view, inside its box, before they leave it."""
    from shapely.geometry import LineString
    from shapely.strtree import STRtree
    segs=[]; run=0.0; x0,y0,x1,y1=view.bbox()
    for p in (np.asarray(p1,float),np.asarray(p2,float)):
        if orient=='h':
            sgn=1 if at>p[1] else -1; segs.append(LineString([(p[0],p[1]+sgn*gap),(p[0],at+sgn*over)]))
            run+=max(0.0,(p[1]-y0) if sgn<0 else (y1-p[1]))
        else:
            sgn=1 if at>p[0] else -1; segs.append(LineString([(p[0]+sgn*gap,p[1]),(at+sgn*over,p[1])]))
            run+=max(0.0,(p[0]-x0) if sgn<0 else (x1-p[0]))
    mine={id(it) for it in sh.exts}; its=[it for it in sh.items if it[0]=='pl' and len(it[1])>1 and it[2]!='border']
    lines=[LineString(it[1]) for it in its]; n=[0,0]
    if lines:
        tree=STRtree(lines)
        for s in segs:
            for k in tree.query(s):
                g=s.intersection(lines[k])
                if not g.is_empty: n[id(its[k]) in mine]+=len(getattr(g,'geoms',[g]))
    return *n,round(run,1)

def overall_dim(sh,view,orient,text,sides,at_of,report=None):
    """an overall dimension of a view (DRAWING-RULES 62; the owner 2026-12-22): extension lines start EXT_GAP from the
    nearest drawn point of the measured edge (View.edge_point), and the dimension goes on whichever side in `sides`
    has extension lines crossing the fewest drawn lines, then the fewest other extension lines, then running the
    least alongside the view; a tie keeps the first (today's) side. at_of(side, probe) gives the dimension line's position. A placement that still crosses a
    line is added to `report` (the checks report's dim_crossings); two extension lines may cross, so that is not. Returns the side used."""
    best=None
    for i,side in enumerate(sides):
        p1=view.edge_point(orient,'min',side); p2=view.edge_point(orient,'max',side)
        sc=ext_lines_score(sh,view,p1,p2,orient,at_of(side,True))
        if best is None or sc<best[0]: best=(sc,side,p1,p2)
    (n,*_),side,p1,p2=best
    dim_lin(sh,p1,p2,orient,at_of(side,False),text)
    if n and report is not None: report.append(dict(view=view.name or view.view,dim=str(text),side=side,crossings=n))
    return side

def leader(sh,tip,txtpos,text,h=TH,dot=False,arrow=True,side=None,r=0.0):
    """a note or callout (hole, thread, radius, diameter, chamfer, fillet, any note) with its leader: from the tip on the
    feature at an angle, then level into the text (bent, DRAWING-RULES 108a). r: page radius of a hole whose centre is `tip`. The tip always gets the one leader arrowhead (Sheet.leader,
    DRAWING-RULES 108). side: 1 puts the words right of txtpos, -1 left of it (None: away from the tip). `dot` and `arrow` no longer change that and stay only so older scripts still run."""
    tip=np.asarray(tip,float); tp=np.asarray(txtpos,float)
    right = tp[0]>=tip[0] if side is None else side>0
    sh.leader(bent(tip,tp,1 if right else -1,r),name=text)
    sh.txt(tp[0]+(1 if right else -1),tp[1],text,h=h,ha='left' if right else 'right',va='center')

CMARK_FRAC,CMARK_MAX=0.6,2.5   # center mark arm: 0.6 x the circle's page radius, 2.5 mm at most (DRAWING-RULES 15)

def centermark_arm(r):
    """half-length of a center mark's arms for a circle of page radius r: always inside the circle."""
    return max(0.0,min(CMARK_FRAC*float(r),CMARK_MAX))

def centermark(sh,c,r,arc=False):
    """a small plain cross in the middle of a hole, a full circle or an arc of 150 deg or more (DRAWING-RULES 15):
    thin solid lines, each arm 0.6 x the page radius r and 2.5 mm at most, so it never reaches the circle and
    nothing is drawn outside it. Same cross for arcs and for marks that come with a hole callout. Bolt circle
    centerlines and center lines drawn on purpose are not center marks and keep the 'ctr' style."""
    c=np.asarray(c,float); L=centermark_arm(r)
    if L<=0: return
    sh.line(c-[L,0],c+[L,0],'thin'); sh.line(c-[0,L],c+[0,L],'thin')

RADIUS_CLEAR=2.0           # mm on paper: a smaller radius is called out in a larger view of it, when the drawing has one (DRAWING-RULES 54b)

def radius_mark(sh,c,r):
    """the centre mark of a radius that has a callout (DRAWING-RULES 54b); none where the arc is too small on paper to hold one."""
    if r>=1.0: centermark(sh,c,r,arc=True)

SLOT_STYLES=('radius','center_to_center','overall','separate'); SLOT_MARKS=('all','ends','center')      # the first of each is the default
SLOT={'style':SLOT_STYLES[0],'marks':SLOT_MARKS[0]}      # how the drawing being built sizes its slots (slot_style)

class BadSlotStyle(ValueError):
    """spec 'slot_style' or 'slot_marks' is not one of the ways a slot can be sized or marked (DRAWING-RULES 53a)."""

def slot_style(spec=None):
    """set how this drawing sizes its full-round slots, from spec 'slot_style' and 'slot_marks' (DRAWING-RULES 53a); returns
    (style, marks). One way for the whole drawing, whatever the part is made by, and the same on a flat pattern:
    radius            the end radius (`2X R5`; a blind slot adds its depth) and a place for each radius centre (the default: the
                      way the owner circled as correct, 2026-12-26)
    center_to_center  one callout, width X the distance between the radius centres, placed by its middle
    overall           one callout, width X the overall length, with the word OVERALL, placed by its middle
    separate          the width and the distance between the radius centres as two dimensions on the slot, placed by its middle
    slot_marks, for the three ways that place a slot by its middle: centre marks on both radius centres and the middle ('all',
    the default), on the radius centres ('ends') or on the middle only ('center'). The radius way always marks the two radius
    centres, which it places, and nothing else."""
    key=lambda v:str(v).strip().lower().replace('-','_').replace(' ','_')
    st=key((spec or {}).get('slot_style') or SLOT_STYLES[0]); mk=key((spec or {}).get('slot_marks') or SLOT_MARKS[0])
    st={'centre_to_centre':'center_to_center','combined':'center_to_center'}.get(st,st); mk={'centre':'center'}.get(mk,mk)
    if st not in SLOT_STYLES: raise BadSlotStyle(f"slot_style {(spec or {}).get('slot_style')!r}: use one of {', '.join(SLOT_STYLES)} (DRAWING-RULES 53a)")
    if mk not in SLOT_MARKS: raise BadSlotStyle(f"slot_marks {(spec or {}).get('slot_marks')!r}: use one of {', '.join(SLOT_MARKS)} (DRAWING-RULES 53a)")
    SLOT.update(style=st,marks=mk); return st,mk

def slot_marks(sh,a,b,r):
    """the centre marks of a slot (a, b: its two radius centres on the page; r its page radius): the two radius centres, which
    place it (DRAWING-RULES 53). In the three ways that place it by its middle (53a) the middle is marked too, and spec
    'slot_marks' keeps only the ends or only the middle. A short slot's marks are smaller, so they never touch. Returns the
    points marked."""
    a,b=np.asarray(a,float),np.asarray(b,float); r=min(r,.2*np.linalg.norm(b-a)/CMARK_FRAC)
    pts={'all':(a,(a+b)/2,b),'ends':(a,b),'center':((a+b)/2,)}['ends' if SLOT['style']=='radius' else SLOT['marks']]
    for q in pts: centermark(sh,q,r,arc=True)
    return list(pts)

def dim_aligned(sh,p1,p2,shift,text,start=EXT_GAP,ext_over=EXT_OVER,h=TH,draw=True,tail=4.0):
    """a size dimension between two page points, measured along the line from p1 to p2 at any lean (a slot's width, the distance
    between its radius centres): the dimension line is that line moved by `shift`, square to it. Extension lines start `start`
    from each point and end ext_over past the arrows. The value reads level, in the middle of the line where it fits between
    the arrows, else `tail` past the line's far end with the arrows outside (DRAWING-RULES 62). Returns the page boxes it fills:
    [the value, the dimension line]; draw=False only measures."""
    p1,p2=np.asarray(p1,float),np.asarray(p2,float); L=np.linalg.norm(p2-p1); d=(p2-p1)/max(L,1e-9); n=np.array([-d[1],d[0]])
    off=float(np.asarray(shift,float)@n); sg=1 if off>=0 else -1; a,b=p1+n*off,p2+n*off; m=(a+b)/2
    tw,th=dim_text_box(text,h); along=abs(tw*d[0])+abs(th*d[1]); fits=L>=along+2*TEXT_GAP+2*ARROW_L+1.0
    c=m if fits else b+d*(tail+2*TEXT_GAP+along/2); lo,hi=np.minimum(a,b),np.maximum(a,b)
    boxes=[(c[0]-tw/2,c[1]-th/2,c[0]+tw/2,c[1]+th/2),(lo[0]-1,lo[1]-1,hi[0]+1,hi[1]+1)]
    if not draw: return boxes
    for p in (p1,p2): sh.ext(p+n*sg*start,p+n*(off+sg*ext_over))
    if fits:
        g=along/2+TEXT_GAP; sh.line(a,m-d*g,'dim'); sh.line(m+d*g,b,'dim'); sh.arrow(a,b); sh.arrow(b,a)
    else:
        sh.line(a-d*7,a,'dim'); sh.line(b,b+d*(tail+TEXT_GAP),'dim'); sh.arrow(a,a-d*3); sh.arrow(b,b+d*3)
        if L>2*ARROW_L: sh.line(a,b,'dim')
    sh.txt(c[0],c[1],text,h=h); sh.rects.append(boxes[1])
    return boxes

def slot_dims(sh,a,b,r,width,length,avoid=(),h=TH,inside=None):
    """the 'separate' way of sizing a slot (DRAWING-RULES 53a): the distance between its radius centres (a, b on the page; r its
    page radius) as a dimension beside the slot, and its width as one across it, past an end. Each goes where its value meets no
    text, no drawn line and none of the `avoid` shapes (lines still to come, other openings), and its lines cross the fewest;
    inside: the view's box, which the values stay in where they can. Returns the page boxes they fill."""
    from shapely.geometry import box as B, LineString as LS
    from shapely.strtree import STRtree
    a,b=np.asarray(a,float),np.asarray(b,float); d=(b-a)/max(np.linalg.norm(b-a),1e-9); n=np.array([-d[1],d[0]]); out=[]
    lines=[LS(it[1]) for it in sh.items if it[0]=='pl' and len(it[1])>1 and it[2]!='border']+list(avoid)
    def cost(boxes):
        t,l=B(*boxes[0]).buffer(1.0),B(*boxes[1]); tree=STRtree(lines) if lines else None
        texts=[B(*q) for q in sh.rects if not (q[0]<=a[0]<=q[2] and q[1]<=a[1]<=q[3])]      # not the view's own box
        hit=lambda g:sum(g.intersects(lines[k]) for k in tree.query(g)) if tree else 0
        out_=inside is not None and not B(*inside).contains(t)
        return 20*sum(t.intersects(q) for q in texts)+8*hit(t)+3*sum(l.intersects(q) for q in texts)+hit(l)+4*out_
    plans=[(length,[((a,b),n*sg*(r+k),4.0) for k in (7,11,15) for sg in (1,-1)],r+EXT_GAP),               # beside it, either side
           (width,[(p,w*(r+k),t) for t in (4.0,10.0) for e,w in ((b,d),(a,-d)) for k in (6,10) for p in ((e-n*r,e+n*r),(e+n*r,e-n*r))],EXT_GAP)]      # across it, past either end
    for text,tries,start in plans:
        p,w,t=min(tries,key=lambda t:cost(dim_aligned(sh,*t[0],t[1],text,start=start,h=h,draw=False,tail=t[2])))
        out+=dim_aligned(sh,*p,w,text,start=start,h=h,tail=t); lines+=[LS([(q[0],q[1]),(q[2],q[3])]) for q in out[-1:]]
    return out

def beside(lines,k,c,near,least=1.0):
    """[(from, to), ...] along a straight line at x = c (k 0) or y = c (k 1): where a drawn edge runs along it, no farther off than
    near, for least mm or more."""
    got=[]; j=1-k
    for p in lines:
        if p[:,k].min()>c+near or p[:,k].max()<c-near: continue
        for a,b in zip(p[:-1],p[1:]):
            d=b[k]-a[k]; t0,t1=0.0,1.0
            if abs(d)<1e-9:
                if abs(a[k]-c)>near: continue
            else:
                t0,t1=sorted(((c-near-a[k])/d,(c+near-a[k])/d)); t0,t1=max(t0,0.0),min(t1,1.0)
                if t0>=t1: continue
            got.append(sorted((a[j]+t0*(b[j]-a[j]),a[j]+t1*(b[j]-a[j]))))
    out=[]
    for lo,hi in sorted(got):
        if out and lo<=out[-1][1]+0.05: out[-1][1]=max(out[-1][1],hi)
        else: out.append([lo,hi])
    return [(float(lo),float(hi)) for lo,hi in out if hi-lo>=least]

def ext_runs(lines,k,c,a,e,gap=EXT_GAP):
    """the pieces of the extension line at x = c (k 0) or y = c (k 1) from a to e: never drawn along an edge of the part, and
    EXT_GAP clear of that edge's ends."""
    w=1 if e>a else -1; at=a; out=[]
    for lo,hi in sorted(beside(lines,k,c,0.3),reverse=w<0):
        n,f=(lo-gap,hi+gap) if w>0 else (hi+gap,lo-gap)      # its near and far end on the way
        if w*(f-at)<=0 or w*(e-n)<=0: continue
        if w*(n-at)>0.2: out.append((at,n))
        at=f
    return out+[(at,e)] if w*(e-at)>0 or not out else out

def counted(n,text):
    """a size or a place that n equal features share: the count goes first ('2X 60', '4X ⌀5 THRU'), as SolidWorks prints it."""
    return f"{n}X {text}" if n>1 else text

def spread(cs,near,apart):
    """where values wanted at cs stand: one closer than near to its neighbour is jogged, and the values of such a group stand
    apart from each other, the group centred on where its values belong (the owner, 2027-01-01: "Use additional jog in the
    jogged dim lines"). The lowest value of all never goes below its own place (the 0 at the datum). Returns places in cs's order."""
    cs=[float(c) for c in cs]; groups=[[i] for i in np.argsort(cs,kind='stable')]
    def places(n,g):
        if len(g)==1: return [cs[g[0]]]
        mid=sum(cs[i] for i in g)/len(g); half=(len(g)-1)/2*apart
        if n==0: mid=max(mid,cs[g[0]]+half)
        return [mid+j*apart-half for j in range(len(g))]
    while True:
        at=[places(n,g) for n,g in enumerate(groups)]
        n=next((n for n in range(len(groups)-1) if at[n][-1]+near>at[n+1][0]+1e-9),None)
        if n is None: break
        groups[n:n+2]=[groups[n]+groups[n+1]]
    out=[0.]*len(cs)
    for g,ps in zip(groups,at):
        for i,q in zip(g,ps): out[i]=q
    return out

def jog_end(c,pos):
    """how far before its value a jogged ordinate's straight line stops: a short level end at the value, then a slope no steeper
    than 45 degrees up to 6 mm of jog; 3 mm when the value stands in line."""
    return 3. if abs(pos-c)<1e-6 else 2.+min(max(abs(pos-c),3.),6.)

def ordinate(sh,pts,axis,base_pg,at,vals,h=2.8,lines=(),centers=(),pitch=1.25,jog=None):
    """ordinate dims: pts page points, axis 'x' (vertical ext lines to y=at) or 'y'; a value may be given already
    printed (a string). Each line runs from its point, on the feature, out to its value (DRAWING-RULES 62a): from the centre
    mark itself for a point listed in centers (its index), EXT_GAP off an edge. Its point is the first feature at that place,
    the one nearest the value: the line never runs on to the next one or across the view, and the value carries the count of
    the features that share the place (`counted`, DRAWING-RULES 62b). lines: the view's drawn lines, so an extension line
    breaks where an edge runs along it. pitch: values that would stand closer than pitch x h are moved apart, each on a jogged line.
    jog (near, apart), in text heights: the values of a group closer than near stand apart from each other, centred (spread),
    each on a line with two bends: straight from the feature, a slope, and a short straight end at the value."""
    # base_pg: page coordinate of datum, vals: values
    k=0 if axis=='x' else 1; j=1-k
    order=np.argsort([p[k] for p in pts])
    last=-1e9; put=spread([p[k] for p in pts],h*jog[0],h*jog[1]) if jog else None
    for i in order:
        p=pts[i]; v=vals[i]; c=p[k]
        pos=put[i] if jog else max(c,last+h*pitch); last=pos
        sgn=1 if at>p[j] else -1; bent=bool(jog) and abs(pos-c)>1e-6
        runs=ext_runs(lines,k,c,p[j]+(0 if i in centers else sgn*EXT_GAP),at-sgn*(jog_end(c,pos) if bent else 3))
        for n,(a,e) in enumerate(runs):
            q=[(c,a),(c,e)]+(([(pos,at-sgn*2.)] if bent else [])+[(pos,at-sgn*0.5)] if n==len(runs)-1 else [])
            sh.pl([z if k==0 else z[::-1] for z in q],'dim'); sh.ord_runs.append(sh.items[-1])
        t=v if isinstance(v,str) else dlen(v)
        if k==0: sh.txt(pos,at,t,h=h,rot=90,ha='center',va='bottom' if sgn>0 else 'top')
        else: sh.txt(at,pos,t,h=h,ha='left' if sgn>0 else 'right')
        sh.ord_runs.append(sh.items[-1])

def break_at_text(sh,clear=0.8):
    """an ordinate's extension line stops either side of any words it would run through (DRAWING-RULES 62a). Called when the
    view's callouts are placed."""
    from shapely.geometry import LineString
    mine={id(it) for it in sh.ord_runs}; words=[text_shape(it,.35*it[4]).buffer(clear) for it in sh.items if it[0]=='tx' and id(it) not in mine and str(it[3]).strip()]
    for i,it in enumerate(list(sh.items)):
        g=LineString(it[1]) if it[0]=='pl' and id(it) in mine else None
        hit=[w for w in words if w.intersects(g)] if g is not None else []
        if not hit: continue
        for w in hit: g=g.difference(w)
        left=[np.array(q.coords) for q in getattr(g,'geoms',[g]) if q.length>0.5] or [it[1][-1:].repeat(2,0)]
        new=[('pl',q,*it[2:]) for q in left]; sh.items[i]=new[0]; sh.items+=new[1:]; sh.ord_runs+=new      # the other items keep their numbers (sh.frame_span)

# ---------------- frame ----------------
FRAME_M=10.0               # border inset from the sheet edge
TB_W,TB_H=178.0,52.0       # title block, bottom right inside the border
TOL_W,TOL_H=92.0,40.0      # "unless otherwise specified" block, left of the title block
VALUE_H,TITLE_H,SOURCE_H=3.2,4.6,2.2   # title-block value text: one standard size, the title larger, the source file smaller
HOLE_GAP=1.5               # clear space a hole's leader keeps from every other hole (DRAWING-RULES 27b; the owner, 2027-01-01)
KEEP_GAP=3.0               # clear space a table or note keeps from the title block, tolerance block, rev log and border
CONT_H=10.0                # sheets 2+: one continuation strip this tall replaces both blocks (ASME Y14.1 para 6.3; DRAWING-RULES 98)

def title_block_rect():
    x1=PW-FRAME_M; return (x1-TB_W,FRAME_M,x1,FRAME_M+TB_H)

PROJ_H=8.0                 # the projection box: across the bottom of the tolerance block, level with SOURCE (rule 46)
TOL_TEXT_TOP=34.3          # tolerance rows start this far above the block's bottom, just under the heading ...
TOL_TEXT_MIN=1.8           # ... and never print smaller than this (the owner 2026-12-22)

def tol_text_h(lines):
    """the tolerance rows' text height: 2.2 mm, smaller only when a long block would run past its box or into the
    projection box under it (DRAWING-RULES 46); a block that would need less than TOL_TEXT_MIN prints a WARNING."""
    room=TOL_TEXT_TOP-PROJ_H-0.6   # 1.75 x the text height per row: the rendered line pitch (linespacing 1.25)
    th=int(100*min(2.2,(TOL_W-4)/max(1e-9,_tw('\n'.join(lines),1.0)),room/(len(lines)*1.75)))/100
    if th<TOL_TEXT_MIN: warned('58',f"tolerance block text {th} mm is under {TOL_TEXT_MIN} mm: shorten the block")
    return th

def initials_only(v,box):
    """the value of a DRAWN BY or APPROVED BY box: a person's initials (2-4 letters) and nothing else (the owner,
    2026-12-24; DRAWING-RULES 43, 57). Blank stays blank. Initials followed by a date ('DG 2026-12-22') lose the date
    with a warning: the title block has one date, the DATE box right of APPROVED BY. Anything else (a full name, an
    agent or tool name, two people) stops the drawing."""
    import settings as _S
    s=str(v or '').strip()
    if not s: return ''
    m=re.match(r'^([A-Za-z]{2,4})[\s,;:/(-]+\d[\d\s./)-]*$',s)
    if m:
        print(f"WARNING: {box} {s!r}: initials only, the date is dropped (the DATE box holds the one date; DRAWING-RULES 43)")
        s=m.group(1)
    try: return _S.check_initials(s)
    except ValueError as e:
        raise ValueError(f"{box} box: {e}. It holds a person's initials only; the one date goes in the DATE box (DRAWING-RULES 43, 57)") from None

def BOTTOM_ROW(info,sheet_no,n_sheets):
    """the title block's bottom row, left to right: (label, width mm, value, bold). Same as SR Drawing (rule 43).
    DRAWN BY and APPROVED BY hold initials only; DATE, right of APPROVED BY, is the row's one date: the day the drawing was
    approved, blank until then, never the day it was drawn (the owner, 2026-12-24; approval_stamp)."""
    u=units_label(info.get('units'))
    return [('SCALE',26,str(info.get('scale','-')),False),('UNITS',20,u,False),('SIZE',20,'B',True),
            ('SHEET',26,f"{sheet_no} OF {n_sheets}",False),('DRAWN BY',25,initials_only(info['drawn'],'DRAWN BY'),False),
            ('APPROVED BY',34,initials_only(info.get('approved'),'APPROVED BY'),False),
            ('DATE',27,str(info.get('date') or '') if str(info.get('approved') or '').strip() else '',False)]

def projection_box(sh,a,b,c,d,pk):
    """the projection box (the owner 2026-12-22): a full-width box at the bottom of the tolerance block holding the
    projection symbol and 3RD ANGLE / 1ST ANGLE at the value size. Third angle (default) has the cone's side view left
    of its end view; first angle the end view left of the side view (ISO 128 / ASME Y14.3; DRAWING-RULES 46)."""
    sh.pl([(a,b),(c,b),(c,d),(a,d)],'thin',closed=True)
    t=PROJECTIONS[pk]; tw=_tw(t,VALUE_H,True); gw=19.0; x=(a+c)/2-(gw+3+tw)/2; cy=(b+d)/2
    cone_x,circ_x=(x+1,x+12) if pk=='third' else (x+8.5,x+2.2)
    sh.pl([(cone_x,cy-2.2),(cone_x+4.5,cy-1.2),(cone_x+4.5,cy+1.2),(cone_x,cy+2.2)],'thin',closed=True)
    sh.line((cone_x-1,cy),(cone_x+5.5,cy),'ctr')
    sh.circle((circ_x,cy),2.2,'thin'); sh.circle((circ_x,cy),1.0,'thin')
    sh.txt(x+gw+3,cy,t,h=VALUE_H,ha='left',bold=True)

def tol_block_rect():
    x0=PW-FRAME_M-TB_W; return (x0-TOL_W,FRAME_M,x0,FRAME_M+TOL_H)

def cont_block_rect():
    """the continuation strip of sheets 2+: as wide as title block + tolerance block, CONT_H tall."""
    x1=PW-FRAME_M; return (x1-TB_W-TOL_W,FRAME_M,x1,FRAME_M+CONT_H)

def view_floor(sheet_no=1):
    """lowest y a view cell may use: 4 mm above the blocks (sheet 1: title block, sheets 2+: the strip)."""
    return FRAME_M+(TB_H if sheet_no==1 else CONT_H)+4

def keepouts(sheet_no=1,revlog=None):
    """[(name, rect)] of the frame's own blocks that nothing else may touch: sheet 1 has the title block, tolerance
    block and the rev log; sheets 2+ only the continuation strip (DRAWING-RULES 98)."""
    if sheet_no!=1: return [('title block',cont_block_rect())]
    k=[('title block',title_block_rect()),('tolerance block',tol_block_rect())]
    if sheet_no==1 and revlog is not None: k.append(('rev log',revlog_rect(revlog)))
    return k

def floor_under(x0,x1,ytop,ko=None,gap=KEEP_GAP):
    """lowest y a table spanning x0..x1 and starting at ytop may reach: gap above every keep-out under it
    (title block, tolerance block), else gap above the border."""
    ys=[r[3] for _,r in (ko if ko is not None else keepouts(2)) if r[0]<x1 and r[2]>x0 and r[3]<=ytop]
    return max(ys+[FRAME_M])+gap

PROJECTIONS={'third':'3RD ANGLE','first':'1ST ANGLE'}

class BadProjection(ValueError):
    """a spec 'projection' that is not 'third' or 'first'."""

def projection_key(p):
    """'third' (the default, ASME) or 'first' (ISO first-angle), from a spec 'projection' (DRAWING-RULES 46)."""
    if p is None or p=='': return 'third'
    k={'third':'third','3rd':'third','third angle':'third','3':'third','first':'first','1st':'first','first angle':'first','1':'first'}.get(str(p).strip().lower())
    if not k: raise BadProjection(f"projection {p!r}: use 'third' (default) or 'first' (DRAWING-RULES 46)")
    return k

def description_of(title,pn):
    """the DESCRIPTION box text: the spec title without the part number in it (DRAWING-RULES 43; 'FH-200 Filament
    Holder' with part number FH-200 prints 'Filament Holder'). With no part number the title stays whole; a title
    that is only the part number prints blank."""
    t=str(title or '').strip(); p=str(pn or '').strip()
    if not p: return t
    t2=re.sub(r'(?i)(^|[\s(\[])'+re.escape(p)+r'(?=$|[\s,:;)\]-])','\\1',t)
    t2=re.sub(r'\(\s*\)|\[\s*\]','',t2)
    t2=re.sub(r'^[\s\-:,;_]+|[\s\-:,;_]+$','',re.sub(r'\s{2,}',' ',t2)).strip()
    return t2

def logo_ok(path):
    """True when the logo picture exists and is a PNG or JPG the engine can place."""
    return bool(path) and os.path.isfile(str(path)) and str(path).lower().endswith(('.png','.jpg','.jpeg'))

MAT2_H=2.2   # a two-line MATERIAL value prints this size (DRAWING-RULES 43, 76)

def material_value(mat,w):
    """the title-block MATERIAL text and its size for a box w mm wide (DRAWING-RULES 43). A value that fits on one line
    at the standard size prints as is. A one-line value too long for that is wrapped at a space into two lines before
    it is shrunk (the split that leaves the larger text; of equal ones a break before a bracket, else the shortest
    first line, which keeps it clear of the MATERIAL label), so 'HP 3D HR CB PA 12 (with HP Jet Fusion 580 Color 3D
    Printer)' prints on two lines at 2.2 mm, not one line at 1.4 mm. A value the user broke into lines keeps their
    breaks and prints at the two-line size (or smaller when a line is still too long). Returns (text, height)."""
    fit=lambda v,h: min(h,h*(w-CELL_PAD)/max(1e-9,_tw(str(v),h)))
    mat=str(mat)
    if '\n' in mat: return mat,min(fit(mat,VALUE_H),MAT2_H)
    one=fit(mat,VALUE_H)
    if one>=VALUE_H: return mat,one
    best,bh=mat,one
    words=mat.split(' ')
    for i in range(1,len(words)):
        a=' '.join(words[:i]).strip(); b=' '.join(words[i:]).strip()
        if not a or not b: continue
        t=a+'\n'+b; h=min(fit(t,VALUE_H),MAT2_H)
        if h>bh+1e-9 or (abs(h-bh)<=1e-9 and _brk(t) and not _brk(best)): best,bh=t,h
    return best,bh

def company_box(sh,a,b,c,d,info,fit,label=True):
    """the company cell: the logo picture when set and readable, else the company name in bold (DRAWING-RULES 43)."""
    lg=info.get('logo')
    if lg and not logo_ok(lg): warned('43',f"logo picture {lg!r} not found or not PNG/JPG: company name printed instead",when='release')
    if label: sh.txt(a+1,d-1,'COMPANY',h=1.8,ha='left',va='top')
    if logo_ok(lg):
        top=d-(2.6 if label else 0.6); sh.image(lg,a+14 if label else a+1,b+0.6,c-14 if label else c-1,top)
        sh.rects.append((a,b,c,d))
    else:
        nm=company_text(info)   # '' = blank on purpose (company False) - the cell stays empty
        if nm:
            # too long for the cell: wrapped or shrunk like every other value. The strip passes the cell less its
            # label band (label False): the whole box is put back so the name keeps clear of the COMPANY label
            rect=(a,b,c,d) if label else (a,b,c,d+2.2)
            nm,nh,cy=cell_text('COMPANY',rect,nm,VALUE_H,True,-1.2 if label else -1.1)
            sh.txt((a+c)/2,cy,nm,h=nh,bold=True)
            if hasattr(sh,'cells'): sh.cells.append(('COMPANY',rect,nm,nh,True,cy))

def scale_value(v):
    """the SCALE box's value: the scale that sheet is drawn at, as a ratio ('1:2', '2:1'); 'AS SHOWN', 'AS NOTED', 'NONE', 'NTS'
    or any other words stop the drawing (the owner 2026-12-25, DRAWING-RULES 44a). A view at another scale carries its own
    under it."""
    t=str(v if v is not None else '').strip()
    if not scales.RATIO.match(t):
        raise ValueError(f"title block SCALE is {t!r}: it must be the scale this sheet is drawn at, such as 1:2 (never AS SHOWN or other "
                         "words). A view at another scale gets its scale on its own label (DRAWING-RULES 44a)")
    return t

def frame(sh,info,sheet_no,n_sheets,proj=True):
    info=dict(info,scale=scale_value(info.get('scale')))
    info=title_info(info)   # company / logo: the caller's company_row (DRAWING-RULES 43), else DRAWING_* env, local.toml [drawing], neutral defaults
    i0=len(sh.items)
    m=FRAME_M
    sh.pl([(m,m),(PW-m,m),(PW-m,PH-m),(m,PH-m)],'border',closed=True)
    sh.pl([(5,5),(PW-5,5),(PW-5,PH-5),(5,PH-5)],'thin',closed=True)
    # zones 8 x 4
    for i in range(1,8):
        x=m+i*(PW-2*m)/8; sh.line((x,5),(x,m),'thin'); sh.line((x,PH-5),(x,PH-m),'thin')
    for i in range(8):
        x=m+(i+.5)*(PW-2*m)/8; sh.txt(x,7.5,str(8-i),h=2.5); sh.txt(x,PH-7.5,str(8-i),h=2.5)
    for j in range(1,4):
        y=m+j*(PH-2*m)/4; sh.line((5,y),(m,y),'thin'); sh.line((PW-5,y),(PW-m,y),'thin')
    for j in range(4):
        y=m+(j+.5)*(PH-2*m)/4; L='ABCD'[j]; sh.txt(7.5,y,L,h=2.5); sh.txt(PW-7.5,y,L,h=2.5)
    sh.cells=[]   # every labelled box of the title block or strip: (label, (a,b,c,d), value, value height, bold), for cell_problems
    def box(a,b,c,d,label,val,vh=VALUE_H,bold=False,dy=-1.2):
        # vh = the box's standard text height: the same on every template. The text changes (wrap or shrink) only
        # when it is too long for the box; the box never changes with its text (DRAWING-RULES 43 Text)
        val,vh,cy=cell_text(label,(a,b,c,d),val,vh,bold,dy)
        sh.pl([(a,b),(c,b),(c,d),(a,d)],'thin',closed=True)
        sh.txt(a+1,d-1,label,h=1.8,ha='left',va='top')
        sh.txt((a+c)/2,cy,val,h=vh,bold=bold)
        sh.cells.append((label,(a,b,c,d),val,vh,bold,cy))
    # standard size, shrunk only when it would not fit (real font widths, bold counted)
    fit=lambda v,w,h=VALUE_H,bold=False:_cell_fit(v,w,h,bold)
    if sheet_no!=1:
        _cont_strip(sh,info,sheet_no,n_sheets,box,fit)
        sh.frame_span=(i0,len(sh.items)); sh.sheet_no=sheet_no; sh.keepout=keepouts(sheet_no)
        return
    # title block 178 x 52 at bottom right
    x0,y0,x1,y1=title_block_rect()
    sh.pl([(x0,y0),(x1,y0),(x1,y1),(x0,y1)],'tb',closed=True)
    # rows: the company across the whole top (logo picture or name; no project name), then the description
    sh.pl([(x0,y1-10),(x1,y1-10),(x1,y1),(x0,y1)],'thin',closed=True)
    company_box(sh,x0,y1-10,x1,y1,info,fit)
    desc=description_of(info.get('title'),info.get('pn'))
    box(x0,y1-24,x1,y1-10,'DESCRIPTION',desc,TITLE_H,True)
    box(x0,y1-34,x0+90,y1-24,'PART / DWG NO.',info['pn'],VALUE_H,True)   # part number: always bold
    box(x0+90,y1-34,x0+110,y1-24,'REV',info.get('rev','1'),VALUE_H,True)
    # a two-line MATERIAL (sheet metal: gauge, thickness and tolerance, then the spec, DRAWING-RULES 76; or a long name
    # wrapped at a space before it would shrink, rule 43) sits a size smaller
    mat,mh=material_value(info.get('material','-'),TB_W-110)
    box(x0+110,y1-34,x1,y1-24,'MATERIAL',mat,mh,dy=-1.0 if '\n' in mat else -1.2)
    # one standard value size (VALUE_H) in every box; the title larger, the source file name smaller; part number bold
    # bottom row (the owner 2026-12-22, same order and widths as SR Drawing): SCALE, UNITS, SIZE, SHEET, then DRAWN BY,
    # APPROVED BY (initials only, like DRAWN BY) and DATE last, the one date (DRAWING-RULES 43)
    xs=x0
    for lab,w,val,bold in BOTTOM_ROW(info,sheet_no,n_sheets):
        box(xs,y0+8,xs+w,y1-34,lab,val,VALUE_H,bold)   # APPROVED BY: blank unless named (rules 43, 57)
        xs+=w
    src=source_name(info.get('source',''))
    box(x0,y0,x1,y0+8,'SOURCE',src,SOURCE_H)   # the full width of the title block
    # tolerance block left of title block; the projection box across its bottom (DRAWING-RULES 46)
    tx0,_,tx1,ty1=tol_block_rect()
    sh.pl([(tx0,y0),(tx1,y0),(tx1,ty1),(tx0,ty1)],'tb',closed=True)
    projection_box(sh,tx0,y0,tx1,y0+PROJ_H,projection_key(info.get('projection')))
    tol=check_tol(info.get('tol'),info.get('units')) or tol_block(info.get('units'),info.get('process'))
    sh.txt(tx0+2,y0+38,"UNLESS OTHERWISE SPECIFIED:",h=2.2,ha='left',va='top',bold=True)
    lines=str(tol).split('\n')
    sh.txt(tx0+2,y0+TOL_TEXT_TOP,tol,h=tol_text_h(lines),ha='left',va='top')
    if sheet_no==1 and info.get('revlog') is not None:
        revlog_table(sh,info['revlog'])
    sh.frame_span=(i0,len(sh.items)); sh.sheet_no=sheet_no
    sh.keepout=keepouts(sheet_no,info.get('revlog') if sheet_no==1 else None)

CONT_COLS=(('UNLESS OTHERWISE SPECIFIED',TOL_W-6),('COMPANY',46),('PART / DWG NO.',45),('REV',14),('SIZE',12),
           ('SCALE',27),('UNITS',18),('SHEET',22))   # widths in mm, 270 in all = tolerance block + title block;
# SCALE holds a scale such as '1:12.5' and UNITS 'inches' at the standard size, 1 mm clear. The widths are fixed: no text changes them

def _cont_strip(sh,info,sheet_no,n_sheets,box,fit):
    """sheets 2+ (DRAWING-RULES 98; the owner 2026-12-21, option B): one CONT_H strip with the ASME Y14.1 para 6.3
    minimum (drawing number, scale, company, size, sheet) plus REV and UNITS. Title, material, source, projection,
    date, drawn / approved by and the tolerances stay on sheet 1; the strip points there."""
    x0,y0,x1,y1=cont_block_rect()
    sh.pl([(x0,y0),(x1,y0),(x1,y1),(x0,y1)],'tb',closed=True)
    first=('TOLERANCES + NOTES: SEE SHEET 1',False); lab1='UNLESS OTHERWISE SPECIFIED'
    vals={'UNLESS OTHERWISE SPECIFIED':first,
          'COMPANY':(company_text(info),True),'PART / DWG NO.':(info['pn'],True),
          'REV':(info.get('rev','1'),True),'SIZE':('B',True),'SCALE':(info.get('scale','-'),False),
          'UNITS':(units_label(info.get('units')),False),'SHEET':(f"{sheet_no} OF {n_sheets}",False)}
    x=x0
    for lab,w in CONT_COLS:
        v,b=vals[lab]; v=str(v)
        if lab=='COMPANY':   # logo picture or name, as on sheet 1 (DRAWING-RULES 43, 98)
            sh.pl([(x,y0),(x+w,y0),(x+w,y1),(x,y1)],'thin',closed=True); sh.txt(x+1,y1-1,lab,h=1.8,ha='left',va='top')
            company_box(sh,x,y0,x+w,y1-2.2,info,fit,label=False); x+=w; continue
        box(x,y0,x+w,y1,lab1 if lab=='UNLESS OTHERWISE SPECIFIED' else lab,v,VALUE_H,b); x+=w

# ---------------- rev log (top right, sheet 1) ----------------
REVLOG_PAD=1.0               # clear space each side of the longest text in the ECR, REV, BY and DATE columns (the owner,
                             # 2026-12-26: "The Rev log columns use too much margin on either side of the cell text. That takes up too much space")
REVLOG_ECR='ECR-999999'      # the longest change request number the first column holds on one line: "ECR-" and six digits
REVLOG_COLS=(17,8,58,9,16)   # ECR | Rev | Description | By | Date  (108 mm wide). Each of the four short columns is its longest
                             # text plus REVLOG_PAD each side (ECR-999999, REV, three initials, MM/DD/YYYY); DESCRIPTION takes the rest
REVLOG_DESC=2                # index of the DESCRIPTION column (left-aligned, its own text height); BY is the next one
REVLOG_RH=4.2                # minimum row height; a row grows when its text wraps
REVLOG_H=(1.8,1.7)           # text height: description, other columns
REVLOG_HMIN=1.3              # smallest text height the wrap may shrink to
REVLOG_MAX_H=48.0            # table height cap (mm); past it the text shrinks a step before growing into the views
REVLOG_LP=1.45               # line pitch / text height

def _revs_mod():
    import revs
    return revs

def _wrap(t,w,h):
    """wrap t to column width w (mm) at text height h; never truncates."""
    import textwrap
    nc=max(4,int((w-1.5)/(h*0.82)))
    return textwrap.wrap(str(t),nc,break_long_words=True,break_on_hyphens=False) or ['']

def revlog_layout(rows,max_h=REVLOG_MAX_H):
    """wrapped cell lines and row heights for the rev log. rows: RevEntry list, or an int (row count,
    legacy: one-line rows). Returns (cells, heights, (hd,ho), total_height). The 6-row cap counts releases,
    not lines (revs.table_rows); long Description / By text wraps and the row grows. When the table would pass
    max_h the text shrinks 0.1 mm at a time (down to REVLOG_HMIN) before the table grows further."""
    if isinstance(rows,int): rows=[None]*rows
    hd,ho=REVLOG_H
    while True:
        cells=[];hts=[]
        for e in (rows or [None]):
            c=('','-','(NO REV LOG)','','') if e is None else (getattr(e,'ecr',''),e.rev,e.desc,e.by,_revs_mod().to_mmddyyyy(e.date))
            ls=[_wrap(x,REVLOG_COLS[k],hd if k==REVLOG_DESC else ho) if k in (REVLOG_DESC,REVLOG_DESC+1) else [str(x)] for k,x in enumerate(c)]
            ls[0]=[t for t in re.split(r'[,;\s]+',str(c[0]).strip()) if t] or ['']      # several ECR numbers on a row: one a line, the row grows
            n=max(len(l) for l in ls)
            cells.append(ls); hts.append(max(REVLOG_RH,n*max(hd,ho)*REVLOG_LP+1.4))
        tot=REVLOG_RH*2+sum(hts)
        if tot<=max_h or max(hd,ho)<=REVLOG_HMIN+1e-9: return cells,hts,(hd,ho),tot
        hd=round(max(REVLOG_HMIN,hd-0.1),2); ho=round(max(REVLOG_HMIN,ho-0.1),2)

def revlog_rect(rows,x1=PW-10,y1=PH-10):
    """page rect (x0,y0,x1,y1) the rev log table will occupy: title + header + rows (wrapped heights)."""
    tot=revlog_layout(rows)[3]
    return (x1-sum(REVLOG_COLS),y1-tot,x1,y1)

def _fit(t,w,h,hmin=1.3):
    """shrink text to fit width w (mm); truncate with ... at hmin (not used by the rev log, which wraps)."""
    while _tw(t,h)>w-1.5 and h>hmin: h=round(h-0.1,2)
    if _tw(t,h)>w-1.5:
        n=max(3,int((w-1.5)/(h*0.82))-3); t=t[:n].rstrip()+'...'
    return t,h

def revlog_table(sh,rows,x1=PW-10,y1=PH-10):
    """Rev | Description | By | Date table in the top-right corner of sheet 1. rows: revs.RevEntry list
    (already filtered/capped by revs.table_rows). Same width and corner always; long text wraps, rows grow.
    Returns its rect and reserves it in sh.rects."""
    cells,hts,(hd,ho),tot=revlog_layout(rows)
    x0,y0=x1-sum(REVLOG_COLS),y1-tot; rh=REVLOG_RH
    xs=np.cumsum([x0]+list(REVLOG_COLS))
    sh.pl([(x0,y0),(x1,y0),(x1,y1),(x0,y1)],'tb',closed=True)
    sh.line((x0,y1-rh),(x1,y1-rh),'thin')
    sh.items.append(('tx',(x0+x1)/2,y1-rh/2,'REVISIONS',2.2,'center','center',0,True,False,'TEXT'))
    yt=y1-rh
    for k,hdr in enumerate(('ECR','REV','DESCRIPTION','BY','DATE')):
        sh.items.append(('tx',(xs[k]+xs[k+1])/2,yt-rh/2,hdr,1.8,'center','center',0,True,False,'TEXT'))
    yt-=rh; sh.line((x0,yt),(x1,yt),'thin')
    for ls,r in zip(cells,hts):
        for k,lines in enumerate(ls):
            h=hd if k==REVLOG_DESC else ho; lp=max(hd,ho)*REVLOG_LP
            ytop=yt-r/2+(len(lines)-1)*lp/2
            for i,t in enumerate(lines):
                y=ytop-i*lp
                if k==REVLOG_DESC: sh.items.append(('tx',xs[k]+1,y,t,h,'left','center',0,False,False,'TEXT'))
                else: sh.items.append(('tx',(xs[k]+xs[k+1])/2,y,t,h,'center','center',0,k==REVLOG_DESC-1,False,'TEXT'))
        yt-=r
        if yt>y0+1e-6: sh.line((x0,yt),(x1,yt),'thin')
    for a in xs[1:-1]: sh.line((a,y0),(a,y1-rh),'thin')
    sh.rects.append((x0,y0,x1,y1))
    return (x0,y0,x1,y1)

def _iso_day(v,what):
    """a date as YYYY-MM-DD from a date, 'YYYY-MM-DD' or the rev log's dd/mm/yy; '' for none."""
    import revs as _R
    if v in (None,''): return ''
    try: return datetime.datetime.strptime(_R.to_ddmmyy(v),"%d/%m/%y").date().isoformat()
    except ValueError: raise ValueError(f"{what}: {v!r} is not a date (use YYYY-MM-DD)") from None

def approval_process(spec,revlog_path=None):
    """whether this job has an approval step at all (DRAWING-RULES 57a). Most jobs have none: a personal project, or anyone using
    the toolkit on their own (the owner, 2026-12-26: "in cases where there is no actual approval process and it's just me, you can
    just put the rev on there as soon as it's generated"). A job has one when the spec says so ('approval_process': True / False),
    or when it carries approval records: spec 'approval_dates' or an APPROVALS.json beside the rev log (a part kept in a vault)."""
    import revs as _R
    v=spec.get('approval_process')
    if v is not None: return bool(v)
    if spec.get('approval_dates'): return True
    if revlog_path and os.path.isfile(str(revlog_path)):
        d=os.path.dirname(os.path.abspath(str(revlog_path))); pn=spec.get('pn')
        return any(os.path.isfile(os.path.join(d,n)) for n in ([f"{pn}.{_R.APPROVALS_NAME}"] if pn else [])+[_R.APPROVALS_NAME])
    return False

def rev_box(spec,rev):
    """what the REV box prints: the letter, or nothing while a job with an approval step waits for its approval (DRAWING-RULES 57a).
    The rev log and the revision triangles show the letter either way."""
    return '' if (spec.get('_approval') or {}).get('rev_held') else (rev or '-')

def approval_stamp(spec,rows=(),rev=None,process=True):
    """APPROVED BY and DATE are one stamp, filled together from the engineer's approval (the owner, 2026-12-24: "The person that
    approves it there's initials have to appear in that block and that's the date that gets stamped. There is no date for drawn
    by"; DRAWING-RULES 43, 57). Not approved (no spec 'approved'): both boxes blank. With an approval step (`process`) the drawing is
    then for review, the REV box stays empty (`rev_held`) and a dated rev log row is listed; with none, blank boxes mean nothing
    and nothing is listed (DRAWING-RULES 57a). Approved: the
    date is spec 'approved_date', else this letter's sparkCAD approval (spec 'approval_dates'), else this letter's rev log row;
    none of them: ValueError, never today's date. The rev log row of the revision carries the same date; a row that differs is
    listed. Returns dict(approved, process, rev_held, by, date, revlog_date, problems) for the title block and the check report."""
    import revs as _R
    pn=spec.get('pn'); by=initials_only(spec.get('approved'),'APPROVED BY')
    try: letter=_R.parse_rev(rev)[0] if rev not in (None,'','-') else None
    except ValueError: letter=None
    row=next((r for r in reversed(list(rows or ())) if letter and str(r.rev).split('.')[0]==letter),None)
    row_day=_iso_day(getattr(row,'date',''),f"{pn}: rev log row {letter}") if row is not None else ''
    typed=_iso_day(spec.get('approved_date'),f"{pn}: spec 'approved_date'")
    spark=next((_iso_day(v,f"{pn}: spec 'approval_dates'") for k,v in (spec.get('approval_dates') or {}).items() if letter and str(k).strip().upper()==letter),'')
    if not by:
        probs=["spec 'approved_date' is set but 'approved' (the approver's initials) is not: both boxes stay blank"] if typed else []
        if row_day and process: probs.append(f"rev log row {letter} is dated {row_day} but the drawing is not approved: that date is the approval's, so set "
                                 "'approved' to the approver's initials, or leave the row's date blank until then")
        return dict(approved=False,process=bool(process),rev_held=bool(process and letter),by='',date='',revlog_date=row_day,problems=probs)
    day=typed or spark or row_day
    if not day:
        raise ValueError(f"{pn}: APPROVED BY is {by} but there is no approval date: set spec 'approved_date' to the day {by} approved "
                         "(YYYY-MM-DD). The date is never the day the drawing was made (DRAWING-RULES 43, 57)")
    if day>datetime.date.today().isoformat(): raise ValueError(f"{pn}: approval date {day} is in the future (DRAWING-RULES 57)")
    probs=[]
    if typed and spark and typed!=spark: probs.append(f"spec 'approved_date' {typed} differs from the sparkCAD approval {spark} for rev {letter}")
    if row_day and row_day!=day: probs.append(f"rev log row {letter} says {row_day}, the approval is {day}: the row takes the approval date")
    return dict(approved=True,process=bool(process),rev_held=False,by=by,date=day,revlog_date=row_day,problems=probs)

def resolve_revlog(spec,step_path=None):
    """Rev log rows for a spec: spec['revlog'] path, else REVLOG.md beside the STEP file, else legacy
    spec['revs'] tuples. Clerical revs dropped, capped at revs.REVLOG_MAX_ROWS, newest last.
    Title-block rev is taken from the newest row if the spec has none, and must match it otherwise."""
    import revs as _R
    p=_R.find_revlog(step_path or spec.get('file'),spec.get('revlog'),spec.get('pn'))
    if p: ent=_R.read_revlog(p); src=p
    elif spec.get('revs'): ent=_R.from_spec_revs(spec['revs']); src='spec revs'
    else: ent=[]; src=None
    # initials rule: every BY is a person (the requester), DRAWN is the Rev A BY. No agent / tool names, nothing blank.
    import settings as _S
    bad=_R.initials_problems(ent) if ent else []
    if bad: raise ValueError(f"{spec.get('pn')}: rev log initials ({src}): "+'; '.join(bad)+" - BY is the initials of the person who requested the change")
    spec['_drawn']=_R.drawn_by(ent) or (_S.check_initials(spec['drawn']) if spec.get('drawn') else _S.requester_initials())
    # each letter's date comes from its release record, never a typed guess: the sparkCAD approval date for a part in
    # sparkCAD (spec 'approval_dates' or APPROVALS.json; release and approval are one event), else the version folder's
    # SUMMARY.md or RELEASES.json (DRAWING-RULES 12a)
    spec['_revlog_date_problems']=_R.date_problems(ent,_R.release_records(p,spec.get('pn'),spec.get('approval_dates'))) if p else []
    rows=_R.table_rows(ent,spec.get('revlog_max_rows',_R.REVLOG_MAX_ROWS))
    rev=spec.get('rev')
    if rev in (None,'','1') and rows: rev=rows[-1].rev
    _R.check_letter_matches(rev,rows)
    if not rows: warned('8',f"no rev log for {spec.get('pn')} (add <model>.{_R.REVLOG_NAME} or {_R.REVLOG_NAME} beside the model)",when='release')
    spec['_approval']=approval_stamp(spec,rows,rev,approval_process(spec,p))   # APPROVED BY and DATE: one stamp, from the approval (DRAWING-RULES 57, 57a)
    return rows,rev,src

def overlap_warnings(sh,rect,styles=('vis','dim'),pad=0.5):
    """polylines of the given styles that enter rect (e.g. views running into the rev log)."""
    x0,y0,x1,y1=rect; bad=0
    for it in sh.items:
        if it[0]=='pl' and it[2] in styles:
            p=it[1]
            if ((p[:,0]>x0-pad)&(p[:,0]<x1+pad)&(p[:,1]>y0-pad)&(p[:,1]<y1+pad)).any(): bad+=1
    return bad

class LayoutOverlap(ValueError):
    """a table, note, view, balloon or revision triangle runs into the title block, tolerance block, rev log or border."""

def _text_box(it):
    """page box of a 'tx' item (same size rule as Sheet.txt)."""
    _,x,y,t,h,ha,va,rot=it[:8]
    t=str(t); w=_tw(t,h,len(it)>8 and it[8]); H=(t.count('\n')+1)*h*1.6
    if rot==90: w,H=H,w
    elif rot: a=math.radians(rot); w,H=abs(w*math.cos(a))+abs(H*math.sin(a)),abs(w*math.sin(a))+abs(H*math.cos(a))      # turned text sits on its centre
    x0={'left':x,'right':x-w,'center':x-w/2}.get(ha,x-w/2) if rot!=90 else x-w/2
    y0={'bottom':y,'top':y-H,'center':y-H/2}.get(va,y-H/2) if rot!=90 else (y if va=='bottom' else y-H)
    return (x0,y0,x0+w,y0+H)

def text_shape(it,line=0.0,end=0.0):
    """the outline of a 'tx' item, turned with it (text square to an angled face in an auxiliary view). line, end: trimmed off
    above and below the letters and off both ends."""
    from shapely.geometry import box as sbox
    from shapely.affinity import rotate
    b=_text_box(it); rot=it[7]
    if rot in (0,90): dx,dy=(line,end) if rot else (end,line); return sbox(b[0]+dx,b[1]+dy,b[2]-dx,b[3]-dy)
    w=_tw(it[3],it[4],len(it)>8 and it[8])/2-end; h=(it[3].count('\n')+1)*it[4]*.8-line; x,y=it[1:3]
    return rotate(sbox(x-w,y-h,x+w,y+h),rot,origin=(x,y))

def cell_problems(sh,sheet_no=None,tol=0.05):
    """title block and sheet 2+ strip text that leaves its own box (frame() records every labelled box in sh.cells):
    a value wider than its box less CELL_PAD, a label wider than its box, or a value whose top line prints over
    its own label. Same row shape as layout_problems, so the
    build fails on it the same way (hits: 'its own box'). Widths are the font's own (_tw)."""
    sn=sheet_no if sheet_no is not None else getattr(sh,'sheet_no',None); out=[]
    for label,(a,b,c,d),val,vh,bold,cy in getattr(sh,'cells',[]):
        if val.strip() and (cy-_th(val,vh)/2<b+0.3-tol or cy+_th(val,vh)/2>d-0.3+tol):
            out.append(dict(sheet=sn,kind='title text',what=f"{label}: {val}"[:60].replace('\n',' / '),
                            bbox=[round(float(v),1) for v in (a,b,c,d)],hits=['its own box']))
        if _on_label(label,(a,b,c,d),val,vh,bold,cy):
            out.append(dict(sheet=sn,kind='title text',what=f"{label}: {val}"[:60].replace('\n',' / '),
                            bbox=[round(float(v),1) for v in (a,b,c,d)],hits=['its own label']))
        for what,w,room in ((val,_tw(val,vh,bold),c-a-CELL_PAD),(label,_tw(label,1.8),c-a-1.0)):
            if what.strip() and w>room+tol:
                out.append(dict(sheet=sn,kind='title text',what=f"{label}: {what}"[:60] if what is val else what[:60],
                                bbox=[round(float(v),1) for v in (a,b,c,d)],hits=['its own box'],
                                width=round(float(w),1),room=round(float(room),1)))
    return out

def layout_problems(sh,sheet_no=None,tol=0.05):
    """everything on a sheet that is not the frame itself (frame(), which records sh.frame_span and sh.keepout) and touches
    the title block, the tolerance block, the rev log (sheet 1), a table (BOM, hole, cut, bend or weld table; its own lines
    and text excepted) or lies outside the border. Lines, text (box from its size)
    and filled triangles. Returns [{sheet, kind, what, bbox, hits}]; empty = clean."""
    from shapely.geometry import LineString, Polygon, box as sbox
    span=getattr(sh,'frame_span',(len(sh.items),len(sh.items)))
    ko=[(n,r,sbox(*r).buffer(-tol)) for n,r in getattr(sh,'keepout',[])]
    # a table is solid too: nothing but its own lines and text may be drawn over it (a view ran over a BOM row unnoticed, 2026-12-25)
    tabs=[(r,i0,i1,sbox(*r).buffer(-max(tol,0.3))) for r,i0,i1 in getattr(sh,'table_items',[])]
    m=FRAME_M; area=(m-tol,m-tol,PW-m+tol,PH-m+tol)
    sn=sheet_no if sheet_no is not None else getattr(sh,'sheet_no',None)
    out=[]
    for i,it in enumerate(sh.items):
        if span[0]<=i<span[1]: continue
        if it[0]=='pl':
            p=it[1]
            if len(p)<1: continue
            bb=(p[:,0].min(),p[:,1].min(),p[:,0].max(),p[:,1].max()); what=it[2]
        elif it[0]=='tx':
            if not str(it[3]).strip(): continue
            bb=_text_box(it); what=str(it[3]).split('\n')[0][:40]
        elif it[0]=='tri':
            p=it[1]; bb=(p[:,0].min(),p[:,1].min(),p[:,0].max(),p[:,1].max()); what='arrowhead'
        else: continue
        hits=[]
        if bb[0]<area[0] or bb[1]<area[1] or bb[2]>area[2] or bb[3]>area[3]: hits.append('border')
        for n,r,g in ko:
            if bb[0]>=r[2] or bb[2]<=r[0] or bb[1]>=r[3] or bb[3]<=r[1]: continue       # boxes apart: no shapely needed
            if it[0]=='pl' and len(it[1])>=2:
                q=[tuple(v) for v in (np.vstack([it[1],it[1][:1]]) if it[3] else it[1])]
                geo=LineString(q)
            elif it[0]=='tri': geo=Polygon([tuple(v) for v in it[1]])
            else: geo=text_shape(it)
            if geo.intersects(g): hits.append(n)
        for r,i0,i1,g in tabs:
            if i0<=i<i1 or 'table' in hits: continue
            if bb[0]>=r[2] or bb[2]<=r[0] or bb[1]>=r[3] or bb[3]<=r[1]: continue
            if it[0]=='pl' and len(it[1])>=2: geo=LineString([tuple(v) for v in (np.vstack([it[1],it[1][:1]]) if it[3] else it[1])])
            elif it[0]=='pl': continue
            elif it[0]=='tri': geo=Polygon([tuple(v) for v in it[1]])
            else: geo=text_shape(it)
            if geo.intersects(g): hits.append('table')
        if hits: out.append(dict(sheet=sn,kind={'pl':'line','tx':'text','tri':'arrowhead'}[it[0]],what=what,
                                 bbox=[round(float(v),1) for v in bb],hits=hits))
    return out+cell_problems(sh,sn,tol)

def typed_scales(sheets,layout=()):
    """the scales a person typed and what does not fit at them, for the check report (DRAWING-RULES 44b)."""
    m=FRAME_M; return scales.report(sheets,(m,m,PW-m,PH-m),layout)

# ---------------- feature names by shape (DRAWING-RULES 105-107) ----------------
# Words that name what passes through or sits in a feature, or a mating part, never the feature itself: a part drawing
# names a feature by its own shape (SLOT, NOTCH, POCKET ...). Whole words, any case. Configurable per drawing (spec
# `naming_words` replaces the list, `naming_words_add` adds, `naming_words_ok` drops) or per repo (local.toml [drawing]
# naming_words_add / naming_words_ok).
NAMING_WORDS=('COIL','WIRE','WIRES','LUG','LUGS','CABLE','CABLES','STRAP','STRAPS','RELAY','RELAYS','FUSE','FUSES',
              'BLADE','BLADES','GND','GROUND','POS','NEG','BUSBAR','BUS BAR','HARNESS','TERMINAL','TERMINALS',
              'CONTACT FACE','CONTACT FACES','MATING PART','MATING PARTS','BY FITTING',
              # what goes in a hole (DRAWING-RULES 86b): a hole is only a hole
              'PEM','CLINCH','SELF-CLINCHING','CLEARANCE','TAP DRILL','PRESS FIT','SLIP FIT','HEAT SET','SCREW','SCREWS','BOLT','BOLTS',
              'NUT','NUTS','WASHER','WASHERS','RIVET','RIVETS','DOWEL','DOWELS','INSERT','INSERTS','PIN','PINS')
_NAMING_FINE=re.compile(r'\bBOLT\s+CIRCLE',re.I)      # the round pattern itself, not what goes in it

def naming_words(spec=None,local=None):
    """the banned word list for one part drawing: the default, then local.toml [drawing], then the spec."""
    spec=spec or {}
    if local is None:
        try:
            import settings as _S
            local=(_S.read_local().get('drawing') or {})
        except Exception:
            local={}
    w=[str(x).upper() for x in (spec.get('naming_words') if spec.get('naming_words') is not None else NAMING_WORDS)]
    for src in (local,spec):
        w+=[str(x).upper() for x in (src.get('naming_words_add') or [])]
    ok={str(x).upper() for src in (local,spec) for x in (src.get('naming_words_ok') or [])}
    out=[]
    for x in w:
        if x and x not in ok and x not in out: out.append(x)
    return out

def naming_hits(texts,words):
    """[{word, text}] for every text that uses a banned word as a whole word (any case)."""
    out=[]
    for t in texts:
        t=str(t); seen=_NAMING_FINE.sub('',t)
        for w in words:
            if re.search(r'(?<![A-Z0-9])'+r'\s+'.join(map(re.escape,w.split()))+r'(?![A-Z0-9])',seen,re.I):
                out.append(dict(word=w,text=t.replace('\n',' ')[:80]))
    return out

def naming_problems(sheets,words,first_sheet=1):
    """banned words in the labels and notes of part sheets (frame, title block and rev log left out; their text is the
    title block's own). Returns [{sheet, word, text}] for <pdf>.checks.json 'naming_warnings' (a warning, not a fail)."""
    out=[]
    for i,sh in enumerate(sheets):
        f0,f1=getattr(sh,'frame_span',(0,0))
        tx=[it[3] for j,it in enumerate(sh.items) if it[0]=='tx' and not (f0<=j<f1)]
        out+=[dict(h,sheet=first_sheet+i) for h in naming_hits(tx,words)]
    return out

def edit_notes(notes, edit=None, add=None):
    """the user's own typing on the generated notes (the owner, 2026-12-21; DRAWING-RULES 100): edit = {note number (1-based): new text,
    or '' to drop it}, add = notes typed by the user, appended in order. Generated notes stay the starting point."""
    out = list(notes)
    for k, v in sorted((edit or {}).items(), key=lambda kv: int(kv[0])):
        i = int(k) - 1
        if not 0 <= i < len(out):
            raise ValueError(f"notes_edit: there is no generated note {k} (there are {len(notes)})")
        out[i] = v
    return [n for n in out if n] + [str(n) for n in (add or []) if str(n).strip()]

def notes_block(sh,x,y,notes,h=2.6,title='NOTES:',width=136,start=1,anchor=True):
    """a numbered list under its title, from `start`; returns the y below it. anchor=False: not the sheet's NOTES (a problem
    list), so revision triangles and note flags never land on it."""
    import textwrap
    sh.txt(x,y,title,h=3.0,ha='left',va='top',bold=True)
    yy=y-5
    nc=int(width/(h*0.84))
    notes=[textwrap.fill(n.replace('\n',' '),nc,subsequent_indent='     ') for n in notes]
    for i,n in enumerate(notes,start):
        sh.txt(x,yy,f"{i}.  {n}",h=h,ha='left',va='top')
        nh=h*1.6*(n.count('\n')+1)
        if anchor: sh.anch['note'][i]=(x,yy-nh,x+_tw(f"{i}.  {n}",h),yy)
        yy-=nh+1.0
    return yy

# ---------------- drawing rule report ----------------
def write_checks(out_pdf,pn,log=None,notes=None,tol=None,extra=None):
    """<pdf minus .pdf>.checks.json: what the engine's drawing rules found, plus the printed notes, for project gates."""
    sha=hashlib.sha256(open(out_pdf,'rb').read()).hexdigest()[:16]
    d=dict(pn=pn,pdf_sha=sha,engine_rules='2027-01-02',tangent_edges_in_pictorial=True,tangent_edges_all_views=True,
           dotted_explode_lines=True,notes=list(notes or []),tol_block=tol or tol_block(),units=UNITS)
    if log is not None:
        d['balloon_views']=log.views
        d['not_ballooned']=sorted(map(str,(extra or {}).get('not_ballooned',[])))
        d['ok']=(not d['not_ballooned'] and all(v['overlaps']==0 and v['crowded']==0 for v in log.views)
                 and all(not v['hidden'] for v in log.views if v['view'].startswith('LABELS')))
    else: d['ok']=True
    d.update({k:v for k,v in (extra or {}).items() if k!='not_ballooned'})
    ap=d.get('approval')
    if ap is not None and not ap.get('approved') and ap.get('process'):     # only a job with an approval step (DRAWING-RULES 57a)
        print(f"NOTE: {pn}: not approved yet: REV, APPROVED BY and DATE are blank. The drawing is for review and is not finished until the "
              "engineer approves it (then set spec 'approved' and 'approved_date' and rebuild; DRAWING-RULES 57, 57a)")
    if ap and ap.get('problems'): print(f"WARNING: {pn}: approval stamp (DRAWING-RULES 57): {ap['problems']}")
    if d.get('sheet_ref_problems'):
        d['ok']=False
        print(f"WARNING: {pn}: sheet references (DRAWING-RULES 13b): {d['sheet_ref_problems'][:5]}")
    if d.get('rev_marks_in_table'):
        d['ok']=False
        print(f"WARNING: {pn}: revision triangle inside a table (DRAWING-RULES 33): {d['rev_marks_in_table'][:5]}")
    if d.get('rev_marks_missing') or d.get('revlog_date_problems'):
        d['ok']=False
        print(f"WARNING: {pn}: revision record (DRAWING-RULES 33, 12): no triangle for rev {d.get('rev_marks_missing')}; "
              f"rev log dates vs release records: {d.get('revlog_date_problems')}")
    if d.get('explode_problems') or d.get('bom_row_problems'): d['ok']=False     # DRAWING-RULES 25a-25c, 102b
    if d.get('rev_change_problems'):
        d['ok']=False
        print(f"WARNING: {pn}: changed since the last issue (DRAWING-RULES 4, 5, 33): {d['rev_change_problems'][:5]}")
    if d.get('note_flag_problems'):
        d['ok']=False
        print(f"WARNING: {pn}: note flags (DRAWING-RULES 101): {d['note_flag_problems'][:5]}")
    if d.get('unclear_dims'):     # a warning only: the agent moves each to a view where its feature is seen (DRAWING-RULES 49)
        print(f"WARNING: {pn}: {len(d['unclear_dims'])} dimension(s) on a feature that can't be clearly seen in its view, or "
              f"with an unclear name (DRAWING-RULES 49, 51): "
              f"{[(x['sheet'],x['view'],x['dim'],x['problem']) for x in d['unclear_dims'][:8]]}")
    cr=d.get('company_row') or {}
    if cr.get('ignored') or cr.get('problems'):     # a warning only (DRAWING-RULES 43): the row printed is still the locked one
        print(f"WARNING: {pn}: company row (DRAWING-RULES 43): {cr.get('ignored',[])+cr.get('problems',[])}")
    if d.get('naming_warnings'):     # a warning only: the agent renames the feature by its shape (DRAWING-RULES 105)
        print(f"WARNING: {pn}: {len(d['naming_warnings'])} label(s) or note(s) name what passes through a feature or a "
              f"mating part, not the feature's shape (DRAWING-RULES 105-106): {d['naming_warnings'][:5]}")
    if d.get('no_tolerance_row'):     # a warning only: the engineer adds a tolerance or changes the model (DRAWING-RULES 50a)
        print(f"WARNING: {pn}: size(s) whose number of decimals has no row in the tolerance block, so they have no tolerance: "
              f"{[x['size'] for x in d['no_tolerance_row'][:8]]} (DRAWING-RULES 50a)")
    if d.get('decimals_not_given'):   # a note only: nothing guesses them (DRAWING-RULES 50a)
        print(f"NOTE: {pn}: the model file does not say how many decimals its sizes show, so they print with no zero "
              f"added: {list(dict.fromkeys(x['size'] for x in d['decimals_not_given']))[:12]}. The engineer adds zeros where a size needs a tighter row "
              "(spec 'add_zeros'), or the model's own setting is given (spec 'shown_decimals') (DRAWING-RULES 50a, 50c)")
    if d.get('shown_decimals_fewer'):
        print(f"WARNING: {pn}: the CAD program shows size(s) with fewer decimals than they were made with; they print as shown: "
              f"{[(x['size'],x['model']) for x in d['shown_decimals_fewer'][:8]]} (DRAWING-RULES 50a)")
    if d.get('typed_decimals_differ'):
        print(f"WARNING: {pn}: typed with different decimals in different places, the fewer are printed: {d['typed_decimals_differ'][:8]} (DRAWING-RULES 50a)")
    if d.get('added_tolerances'):
        print(f"NOTE: {pn}: tolerance(s) beside a size, each must be the engineer's own: {[x['text'] for x in d['added_tolerances'][:8]]} (DRAWING-RULES 58)")
    d['covered_lines_unchecked']=_UNCHECKED.pop(os.path.abspath(out_pdf),[])
    if d['covered_lines_unchecked']:     # a warning only: the lines are drawn, somebody looks at them (DRAWING-RULES 16)
        print(f"WARNING: {pn}: view(s) with lines not checked for being behind a nearer face: "
              f"{[(x['sheet'],x['view'],x['lines']) for x in d['covered_lines_unchecked']]} (DRAWING-RULES 16)")
    if d.get('layout_overlaps'):
        d['ok']=False
        print(f"WARNING: {pn}: {len(d['layout_overlaps'])} item(s) touch the title block, tolerance block, rev log or border: "
              f"{d['layout_overlaps'][:5]}")
    for k,when in (('build_warnings','review'),('release_warnings','release')): d[k]=[dict(rule=w['rule'],text=w['text']) for w in WARNED if w['when']==when]
    gate.add_verdict(d)
    p=os.path.splitext(out_pdf)[0]+'.checks.json'
    json.dump(d,open(p,'w'),indent=1)
    bad=[] if d['ok'] else [v for v in d.get('balloon_views',[]) if v['overlaps'] or v['crowded'] or (v['view'].startswith('LABELS') and v['hidden'])]
    if not d['ok']:
        print(f"WARNING: {pn}: drawing rule check failed - not ballooned anywhere: {d.get('not_ballooned')}; views: {bad}")
    print(*gate.verdict(d,out_pdf),sep='\n')      # the last word on this drawing: READY or NOT READY (DRAWING-RULES 111)
    return d
