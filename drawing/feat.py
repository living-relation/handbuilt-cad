import math, numpy as np
from collections import defaultdict
from build123d import *
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Cone
from OCP.BRepTools import BRepTools

AX={'X':np.array([1.,0,0]),'Y':np.array([0,1.,0]),'Z':np.array([0,0,1.])}
def axname(d):
    for k,v in AX.items():
        if abs(abs(d@v)-1)<1e-4: return k
    return None

TEXT=[]      # [(part, [(low corner, high corner)])]: where a part's engraved or raised text sits (spec 'engraved', DRAWING-RULES 50d)

def in_text(solid):
    """a test for the faces and edges of a part's text: its letters are given by one note, never sized as holes, steps or radii."""
    boxes=[b for s,bs in TEXT if s.wrapped.IsSame(solid.wrapped) for b in bs]
    if not boxes: return lambda q: False
    return lambda q: any(in_box(q,b) for b in boxes)

def in_box(f,box):
    """does a face lie inside a box (low corner, high corner)?"""
    bb=f.bounding_box(); lo,hi=(np.array([p.X,p.Y,p.Z]) for p in (bb.min,bb.max))
    return bool((lo>=box[0]-.01).all() and (hi<=box[1]+.01).all())

def text_faces(solid,box):
    """the text in a box, from the model: its axis, the way the letters face (+1 or -1), its depth in mm, raised or not, how many faces, and
    the flat faces that make the letters. In a face not square to X, Y or Z axis and side are None and 'n' is the way it faces. None when
    no flat letter face lies in the box."""
    fs=[]; flat=defaultdict(float); on=defaultdict(list); mine=[]
    for f in solid.faces():
        if not in_box(f,box): continue
        bb=f.bounding_box(); lo,hi=(np.array([p.X,p.Y,p.Z]) for p in (bb.min,bb.max)); fs.append((lo,hi)); mine.append(f)
        k=int(np.argmin(hi-lo))
        if hi[k]-lo[k]<1e-4 and f.geom_type==GeomType.PLANE:
            n=float(np.array(tuple(f.normal_at(f.position_at(.5,.5))))[k]); key=(k,1 if n>0 else -1,round(float(lo[k]),3)); flat[key]+=f.area; on[key].append(f)
        elif f.geom_type==GeomType.PLANE:
            n=np.array(tuple(f.normal_at(f.position_at(.5,.5)))); key=(tuple((n+0.).round(4)),None,round(float(np.array(tuple(f.position_at(.5,.5)))@n),3)); flat[key]+=f.area; on[key].append(f)
    if not flat: return None
    k,s,at=key=max(flat,key=flat.get)
    if s is None:      # not square to X, Y or Z: measured along the way it looks
        n=np.array(tuple(on[key][0].normal_at(on[key][0].position_at(.5,.5)))); d=[np.array(tuple(v.center()))@n for f in mine for v in f.vertices()]; lo,hi=min(d),max(d)
        return dict(axis=None,side=None,n=n,depth=float(hi-lo),raised=bool(hi-at<at-lo),faces=len(mine),flats=on[key],lo=lo,hi=hi) if hi-lo>=1e-3 else None
    lo=min(q[0][k] for q in fs); hi=max(q[1][k] for q in fs)
    if hi-lo<1e-3: return None
    return dict(axis='XYZ'[k],side=s,depth=float(hi-lo),raised=bool(abs(at-(hi if s>0 else lo))<abs(at-(lo if s>0 else hi))),faces=len(fs),flats=on[key])

def open_bores(radii):
    """the round cuts that are open to one side: hollow arcs of 150 degrees or more that are not one end of a slot."""
    arcs=[]
    for r in radii:
        if not r['concave'] or r['span']<math.radians(150): continue
        d=r['d']; m=np.zeros(3)
        for f in r['faces']:
            q=np.array(tuple(f.position_at(.5,.5)))-r['base']; q-=(q@d)*d; m+=q/(np.linalg.norm(q)+1e-9)*f.area
        arcs.append((r,min(r['segs']),-m/(np.linalg.norm(m)+1e-9)))
    def ends_slot(r,rad,o):
        for q,rad2,o2 in arcs:
            w=q['base']-r['base']; n=np.linalg.norm(w)
            if q is not r and q['axis']==r['axis'] and abs(rad-rad2)<.01 and n>1e-6 and w@o>.99*n and o@o2<-.99: return True
        return False
    return [r for r,rad,o in arcs if not ends_slot(r,rad,o)]

def cyl_faces(solid):
    out=[]; letter=in_text(solid)
    for i,f in enumerate(solid.faces()):
        a=BRepAdaptor_Surface(f.wrapped)
        t=a.GetType()
        if t not in (GeomAbs_Cylinder,GeomAbs_Cone) or letter(f): continue
        if t==GeomAbs_Cylinder:
            c=a.Cylinder(); ax=c.Axis(); r=c.Radius(); half=None; ends=None
        else:
            c=a.Cone(); ax=c.Axis(); r=c.RefRadius(); half=abs(c.SemiAngle())   # OCC gives the angle a sign by which way the cone opens; a countersink callout needs its size
        loc=np.array([ax.Location().X(),ax.Location().Y(),ax.Location().Z()])
        d=np.array([ax.Direction().X(),ax.Direction().Y(),ax.Direction().Z()])
        n=axname(d)
        if n is None: continue
        d=AX[n]
        u0,u1,v0,v1=BRepTools.UVBounds_s(f.wrapped)
        bb=f.bounding_box()
        pts=np.array([[bb.min.X,bb.min.Y,bb.min.Z],[bb.max.X,bb.max.Y,bb.max.Z]])
        t0,t1=sorted(pts@d)
        # point on axis at t
        base=loc-(loc@d)*d
        try:
            pc=f.position_at(0.5,0.5); nn=np.array(tuple(f.normal_at(pc))); pc=np.array(tuple(pc))
            rad=pc-base-((pc-base)@d)*d if False else None
        except Exception: pc=None
        base0=loc-(loc@d)*d
        if half is not None:      # the cone's radius at its low and high end along the axis: which way it opens, and how wide
            sa=c.SemiAngle(); s=1.0 if ax.Direction().X()*d[0]+ax.Direction().Y()*d[1]+ax.Direction().Z()*d[2]>0 else -1.0
            q=sorted((float(loc@d)+s*v*math.cos(sa),abs(r+v*math.sin(sa))) for v in (v0,v1)); ends=(q[0][1],q[1][1])
        radial=(pc-base0)-((pc-base0)@d)*d
        concave=bool(nn@radial<0)
        out.append(dict(i=i,concave=concave,face=f,kind='cyl' if half is None else 'cone',r=r,axis=n,d=d,base=base,t0=t0,t1=t1,span=u1-u0,half=half,ends=ends,bb=bb))
    return out

CURVE_TURN=20.0     # degrees: a flat face that turns less than this at both of its long edges is part of a curve
PAIR_TURN=15.0      # degrees: two slanted strips meeting flatter than this are two bits of one curve, never a double chamfer

def _side_turns(solid,cands):
    """for each chamfer candidate, [(face it meets along a long edge, the turn between the two outward normals in degrees)].
    Edges are matched by where they are, so a sewn or loosely stitched scan body works too."""
    def key(p): return tuple(np.round(np.array(tuple(p)),3)+0.0)
    want={}
    for i,c in enumerate(cands):
        for e in c['face'].edges():
            q=np.array(tuple(e.position_at(1)))-np.array(tuple(e.position_at(0))); n=np.linalg.norm(q)
            if n>1e-6 and abs(q@AX[c['axis']])/n>0.999: want.setdefault(key(e.position_at(0.5)),[]).append(i)
    turns=[[] for _ in cands]; own=[c['face'] for c in cands]
    if not want: return turns
    for j,f in enumerate(solid.faces()):
        for e in f.edges():
            m=e.position_at(0.5)
            for i in want.get(key(m),()):
                if f.is_same(own[i]): continue
                try: d=float(np.array(tuple(f.normal_at(m)))@np.array(tuple(own[i].normal_at(m))))
                except Exception: continue
                turns[i].append((next((k for k in want[key(m)] if k!=i and f.is_same(own[k])),None),
                                 math.degrees(math.acos(max(-1.0,min(1.0,d))))))
    return turns

def _curve_facets(turns):
    """the candidates that are facets of a curved edge (a scan-fitted or imported outline drawn as many short flats), not
    chamfers: a chamfer cuts one corner, so it turns clearly at one side at least and stands alone (or as a pair, a double
    chamfer). Facets turn a little at both sides, or run on in a chain of three or more."""
    bad={i for i,t in enumerate(turns) if len(t)>1 and max(a for _,a in t)<CURVE_TURN}
    nb={i:{k for k,_ in t if k is not None} for i,t in enumerate(turns)}
    for i,t in enumerate(turns):
        if any(k is not None and a<PAIR_TURN for k,a in t): bad.add(i)
    seen=set()
    for i in nb:
        if i in seen: continue
        chain={i}; todo=[i]
        while todo:
            for k in nb[todo.pop()]-chain: chain.add(k); todo.append(k)
        seen|=chain
        if len(chain)>2: bad|=chain
    return bad

def chamfers(solid,max_w=6.0,facets=None):
    """modeled chamfers: flat faces whose normal lies in a principal plane at a slant (both parts at least 0.2), long
    and narrow (width under max_w mm and under the length). Each: axis (the edge direction, so the view that faces it),
    legs (along the two other axes, mm), the face, its centre. Corner faces (three-axis normals) are left out, and so are
    the short flats of a faceted curve (`_curve_facets`); pass a list as `facets` to get those."""
    from OCP.GeomAbs import GeomAbs_Plane
    out=[]; letter=in_text(solid)
    for f in solid.faces():
        a=BRepAdaptor_Surface(f.wrapped)
        if a.GetType()!=GeomAbs_Plane or letter(f): continue
        d=a.Plane().Axis().Direction(); n=np.array([d.X(),d.Y(),d.Z()])
        big=[k for k,v in AX.items() if abs(n@v)>=0.2]
        if len(big)!=2: continue
        ax=[k for k in AX if k not in big][0]
        if abs(n@AX[ax])>1e-4: continue
        bb=f.bounding_box(); L=float(np.array([bb.size.X,bb.size.Y,bb.size.Z])@AX[ax])
        if L<=1e-6: continue
        w=f.area/L
        if w>=L or w>max_w: continue
        # legs: the slant face of width w runs across the two other axes; leg along axis k = w * |n . other axis|
        legs={big[0]:w*abs(n@AX[big[1]]),big[1]:w*abs(n@AX[big[0]])}
        c=f.center(); out.append(dict(axis=ax,legs=legs,w=w,face=f,c=np.array([c.X,c.Y,c.Z])))
    bad=_curve_facets(_side_turns(solid,out)) if out else set()
    if facets is not None: facets+=[out[i] for i in sorted(bad)]
    return [c for i,c in enumerate(out) if i not in bad]

def steps(solid,min_area=0.5):
    """flat faces square to a principal axis: every face position a drawing has to give a size for (the ends, a step, a
    pocket floor). Each: axis, coord (mm along it), area, face. Faces bounded only by circles (a hole or counterbore floor,
    a boss end ring) are left out: the hole callout gives those."""
    from OCP.GeomAbs import GeomAbs_Plane
    out=[]; letter=in_text(solid)
    for f in solid.faces():
        a=BRepAdaptor_Surface(f.wrapped)
        if a.GetType()!=GeomAbs_Plane or f.area<min_area or letter(f): continue
        d=a.Plane().Axis().Direction(); n=np.array([d.X(),d.Y(),d.Z()])
        ax=[k for k,v in AX.items() if abs(abs(n@v)-1)<1e-6]
        if not ax: continue
        try:
            if all(e.geom_type in (GeomType.CIRCLE,'CIRCLE') for e in f.edges()): continue
        except Exception: pass
        c=f.center(); out.append(dict(axis=ax[0],coord=float(np.array([c.X,c.Y,c.Z])@AX[ax[0]]),area=float(f.area),face=f))
    return out

def inside(solid,p):
    return solid.is_inside(Vector(*p),0.01)

def slots(solid):
    """full-round slots: two half-round ends of one radius, facing each other across a gap. Each: axis, r, the two end centres and
    the middle (mm), t0 and t1 (its low and high end along the axis), through, open_hi, depth (from the face it is cut from) and
    faces (those of each end). Ends facing the wrong way (a rib between two U notches) and arcs under a half circle are left out."""
    ends={}
    for c in cyl_faces(solid):                    # a half circle may be cut into several faces
        if c['kind']!='cyl' or not c['concave'] or c['r']<.6: continue
        k=(c['axis'],round(c['r'],3),tuple(np.round(c['base'],2)),round(c['t0'],1),round(c['t1'],1))
        e=ends.setdefault(k,dict(c,sweep=0.0,faces=[])); e['sweep']+=c['span']; e['faces'].append(c['face'])
    E=[e for e in ends.values() if abs(e['sweep']-math.pi)<.05]
    out=[]; used=set()
    for i,a in enumerate(E):
        best=None
        for j,b in enumerate(E):
            if j<=i or i in used or j in used or a['axis']!=b['axis'] or abs(a['r']-b['r'])>1e-3: continue
            lo,hi=max(a['t0'],b['t0']),min(a['t1'],b['t1']); g=b['base']-a['base']; L=float(np.linalg.norm(g))
            if hi-lo<.05 or L<.05: continue
            t=(lo+hi)/2*a['d']; u=g/L; n=np.cross(a['d'],u); mid=(a['base']+b['base'])/2+t; r=a['r']
            air=[mid,mid+.95*r*n,mid-.95*r*n,a['base']+t-.95*r*u,b['base']+t+.95*r*u]
            wall=[mid+(r+.05)*n,mid-(r+.05)*n,a['base']+t-(r+.05)*u,b['base']+t+(r+.05)*u]
            if any(inside(solid,p) for p in air) or not all(inside(solid,p) for p in wall): continue
            if best is None or L<best[0]: best=(L,j,mid,lo,hi,air)
        if best:
            _,j,mid,lo,hi,air=best; used|={i,j}; d=a['d']; m=(lo+hi)/2
            shut=[sum(inside(solid,p+(x-m)*d) for p in air)>2 for x in (lo-.05,hi+.05)]      # a floor at its low end, at its high end
            out.append(dict(axis=a['axis'],r=a['r'],ends=[a['base'],E[j]['base']],mid=mid,t0=lo,t1=hi,through=not any(shut),open_hi=not shut[1],faces=[a['faces'],E[j]['faces']]))
    for s in out:      # a narrow slot in the floor of a wide one: its depth counts from the face the wide one is cut from
        a,b=s['t0'],s['t1']; up=s['open_hi']; k='XYZ'.index(s['axis'])
        for q in sorted((q for q in out if q['axis']==s['axis'] and q['r']>s['r'] and np.linalg.norm(np.delete(q['mid']-s['mid'],k))<.05),key=lambda q:q['t0'] if up else -q['t1']):
            if up and abs(q['t0']-b)<.05: b=q['t1']
            if not up and abs(q['t1']-a)<.05: a=q['t0']
        s['depth']=float(b-a)
    return out

def _sinks(cones):
    """the cones of one axis, a cone cut into several faces (a STEP file often holds two halves) joined into one. Each:
    t0, t1 (its ends along the axis), r0, r1 (its radius at each end), half (deg, half its angle), up (it opens toward
    the high end), span (rad round the axis)."""
    out=[]
    for c in cones:
        q=dict(t0=c['t0'],t1=c['t1'],r0=c['ends'][0],r1=c['ends'][1],half=math.degrees(c['half']),up=c['ends'][1]>c['ends'][0],span=c['span'])
        o=next((o for o in out if o['up']==q['up'] and all(abs(o[k]-q[k])<0.01 for k in ('t0','t1','r0','r1'))),None)
        if o: o['span']+=q['span']
        else: out.append(q)
    return out

def lone_cones(solid):
    """full round cones that face inward and have no straight bore on their axis (a countersink that takes up the whole
    sheet, a spot-drilled point): analyze() finds no hole there. Each: axis, base, and the keys of _sinks."""
    groups=[]
    for c in cyl_faces(solid):
        if not c['concave']: continue
        g=next((g for g in groups if g[0]['axis']==c['axis'] and np.linalg.norm(g[0]['base']-c['base'])<0.01),None)
        if g is None: groups.append([c])
        else: g.append(c)
    return [dict(k,axis=g[0]['axis'],base=g[0]['base']) for g in groups if all(c['kind']=='cone' for c in g)
            for k in _sinks(g) if k['span']>2*math.pi-0.05]

def mouth(h,hi):
    """(points round the hole's mouth at its high or low end, is that mouth square to the hole). Square: the edges level
    with the end run the whole way round, so a depth or a step's width is the same all round it (DRAWING-RULES 21c)."""
    d=h['d']; end=h['hi'] if hi else h['lo']; e1=np.cross(d,[1,0,0] if abs(d[0])<0.9 else [0,1,0]); e1/=np.linalg.norm(e1); e2=np.cross(d,e1)
    sweep=0.0; rim=[]
    for f in h['all_faces']:
        E=[]
        for e in f.edges():
            p=np.array([tuple(e.position_at(t)) for t in np.linspace(0,1,17)]); t=p@d; q=p-h['base']
            a=np.unwrap(np.arctan2(q@e2,q@e1))
            if abs(a[-1]-a[0])<1e-6 and np.ptp(a)<1e-6: continue            # the seam, or a cut along the hole
            E.append((p,t,np.abs(np.diff(a)).sum()))
        if not E: continue
        lo=min(t.min() for _,t,_ in E); top=max(t.max() for _,t,_ in E)
        if abs((top if hi else lo)-end)>0.05: continue
        for p,t,s in E:
            if np.abs(t-end).max()<0.05: sweep+=s
            if (t.mean()>(lo+top)/2)==hi: rim.append(p)
    return (np.vstack(rim) if rim else np.zeros((0,3))),sweep>2*math.pi-0.1

def entry(solid,h,hi):
    """(t, normal) where the hole's own centre line meets the face it goes into, at its high or low end: t along h['d'], and the face's
    normal there when it is flat, else None. None when the mouth runs over more than one face. This point places a hole that
    goes into its face at an angle, and its depth counts from there (DRAWING-RULES 21c)."""
    from OCP.BRep import BRep_Tool
    from OCP.Geom import Geom_Line
    from OCP.GeomAPI import GeomAPI_IntCS
    from OCP.gp import gp_Dir,gp_Pnt
    d=h['d']; own=h['all_faces']; rim=mouth(h,hi)[0]
    if not len(rim): return None
    t=rim@d; edges=[e for f in own for e in f.edges() if t.min()-.05<=np.dot(tuple(e.position_at(.5)),d)<=t.max()+.05]
    into=[f for f in solid.faces() if not any(f.wrapped.IsSame(o.wrapped) for o in own) and any(a.wrapped.IsSame(b.wrapped) for a in f.edges() for b in edges)]
    if len(into)!=1: return None
    x=GeomAPI_IntCS(Geom_Line(gp_Pnt(*map(float,h['base'])),gp_Dir(*map(float,d))),BRep_Tool.Surface_s(into[0].wrapped))
    pts=[x.Point(i) for i in range(1,x.NbPoints()+1)]
    got=[w for w in (np.dot([q.X(),q.Y(),q.Z()],d) for q in pts) if t.min()-.05<=w<=t.max()+.05]
    if len(got)!=1: return None
    return float(got[0]),np.array(tuple(into[0].normal_at())) if into[0].geom_type==GeomType.PLANE else None

EPS=1e-5       # mm: the kernel's own noise. Metal thicker than this is metal: THRU means all the way through (the owner, 2026-12-26)

class _Line:
    """where straight lines cross the faces of a solid: exact, so a floor is found however thin."""
    def __init__(self,solid):
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
        self.x=IntCurvesFace_ShapeIntersector(); self.x.Load(solid.wrapped,1e-6)
        self.c=[BRepClass3d_SolidClassifier(s.wrapped) for s in solid.solids() or [solid]]      # one tester per body: a new one per point takes seconds on a plate full of holes
    def inside(self,p):
        """is this point in metal (or on its skin)?"""
        from OCP.gp import gp_Pnt
        from OCP.TopAbs import TopAbs_IN,TopAbs_ON
        q=gp_Pnt(*map(float,p))
        for c in self.c:
            c.Perform(q,1e-6)
            if c.State() in (TopAbs_IN,TopAbs_ON): return True
        return False
    def gaps(self,p,d,t0,t1):
        """[(t, t), ...]: the stretches of air on the line from t0 to t1."""
        ts=[t0,*(t for t,_ in self.cuts(p,d,t0,t1)),t1]
        return [(a,b) for a,b in zip(ts,ts[1:]) if b-a>EPS and not self.inside(p+(a+b)/2*d)]
    def cuts(self,p,d,t0,t1):
        """[(t, face), ...] in order, for the points p+t*d with t from t0 to t1."""
        from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
        self.x.Perform(gp_Lin(gp_Pnt(*map(float,p)),gp_Dir(*map(float,d))),float(t0),float(t1))
        return sorted(((self.x.WParameter(i),self.x.Face(i)) for i in range(1,self.x.NbPnt()+1)),key=lambda q:q[0])
    def metal(self,p,d,t0,t1):
        """is there metal anywhere on the line from t0 to t1? However thin: only the kernel's own noise (EPS) is passed over."""
        ts=[t0,*(t for t,_ in self.cuts(p,d,t0,t1)),t1]
        return any(b-a>EPS and self.inside(p+(a+b)/2*d) for a,b in zip(ts,ts[1:]))

def _apart(line,g):
    """the faces of one axis, parted where solid metal lies across it between two full round holes: two blind holes drilled
    toward each other are two holes, never one through hole. A gap of air (a clevis, a slot, a cross bore) keeps them one."""
    def bored(q): return any(sum(c['span'] for c in q if c['kind']=='cyl' and abs(c['r']-r)<1e-3)>2*math.pi-0.05 for r in {c['r'] for c in q if c['kind']=='cyl'})
    out=[[]]; top=None; order=sorted(g,key=lambda c:c['t0'])
    for k,c in enumerate(order):
        if top is not None and c['t0']>top+EPS and bored(out[-1]) and bored(order[k:]) and line.metal(g[0]['base'],g[0]['d'],top,c['t0']): out.append([])
        out[-1].append(c); top=c['t1'] if top is None else max(top,c['t1'])
    return out

def _air(line,h):
    """(place along the hole, point beside its axis) in the air next to its smallest bore, off any seam; None: metal on both
    sides of that bore, so it is a face buried in the part and no hole. A core may stand in the bore (a ring groove): half
    a radius out can be metal, so it moves out to just inside the wall."""
    d=h['d']; r=min(h['segs']); a,b=max(h['runs'][r],key=lambda q:q[1]-q[0])
    e1=np.cross(d,[1,0,0] if abs(d[0])<0.9 else [0,1,0]); e1/=np.linalg.norm(e1); w=0.8*e1+0.6*np.cross(d,e1)
    for k in (0.5,0.97,0.999):
        p=h['base']+k*r*w
        air=max(line.gaps(p,d,a,b),key=lambda q:q[1]-q[0],default=None)
        if air: return sum(air)/2,p
    return None

def _open(line,h,hi):
    """is a hole open at its high or low end? Followed on a line inside its smallest bore, from the air in it (_air) to a little
    past the end: metal there is a floor, however thin. So is a ball end, which is farther off on that line."""
    from OCP.GeomAbs import GeomAbs_Sphere
    d=h['d'] if hi else -h['d']; r=min(h['segs']); end=h['hi'] if hi else -h['lo']; mid,p=h['air']; mid*=1 if hi else -1
    if line.metal(p,d,mid,end+0.35*r+0.1): return False
    for t,f in line.cuts(p,d,end,end+1.1*r)[:1]:
        s=BRepAdaptor_Surface(f)
        if s.GetType()==GeomAbs_Sphere:
            c=s.Sphere().Location(); q=np.array([c.X(),c.Y(),c.Z()])-h['base']
            if np.linalg.norm(q-(q@d)*d)<0.01: return False
    return True

def _lines(h,p):
    """three lines along the hole, a third of a turn apart, each as far from its axis as the point p."""
    d=h['d']; w=p-h['base']; w=w-(w@d)*d
    return [h['base']+w*math.cos(a)+np.cross(d,w)*math.sin(a) for a in (0,2*math.pi/3,4*math.pi/3)]

def facing(holes,wall=math.inf):
    """blind holes along X, Y or Z drilled toward each other on one line: [(hole, hole, the stock between their bottoms in mm,
    the middle of that stock)]. Two holes, never one through hole. wall: only pairs with less stock than this between them."""
    def end(h):      # (the closed end, the direction from it into the stock)
        if h.get('through') or not h.get('axis') or h['open_lo']==h['open_hi']: return None
        return (h['base']+h['hi']*h['d'],h['d']) if h['open_lo'] else (h['base']+h['lo']*h['d'],-h['d'])
    ends=[(h,*e) for h in holes for e in [end(h)] if e]; out=[]
    for i,(a,pa,ua) in enumerate(ends):
        for b,pb,ub in ends[i+1:]:
            w=pb-pa; gap=float(w@ua)
            if ua@ub<-1+1e-6 and EPS<gap<wall and np.linalg.norm(w-gap*ua)<max(min(a['segs']),min(b['segs'])): out.append((a,b,gap,pa+w/2))
    return out

def _past(line,h,hi,box):
    """is more of the part in line with this hole beyond its open end: a wall the hole does not go through (the far wing of a
    U-bracket, the far wall of a tube)? Nothing can be when the hole ends at the outside of the part."""
    k='XYZ'.find(h['axis'] or '?'); end=h['hi'] if hi else h['lo']
    if k>=0 and (end>box[1][k]-0.01 if hi else end<box[0][k]+0.01): return False
    d=h['d'] if hi else -h['d']; t0=(end if hi else -end)+EPS; t1=t0+float(np.linalg.norm(box[1]-box[0]))+1
    return any(line.cuts(q,d,t0,t1) and line.metal(q,d,t0,t1) for q in _lines(h,h['air'][1]))

def _walls(line,h):
    """[(low end, high end)] of each wall this hole goes through: the stretches of bore, parted where the hole crosses open
    space (between the wings of a U-bracket, a slot, a cross bore). A rounded or odd-shaped step inside one wall is no gap:
    open space has air beside the bore, all the way out."""
    runs=sorted([tuple(q) for qs in h['runs'].values() for q in qs]+[tuple(c[:2]) for c in h['cones']]+[tuple(q) for q in h['broken'].values()]); out=[list(runs[0])]
    d=h['d']; e1=np.cross(d,[1,0,0] if abs(d[0])<0.9 else [0,1,0]); e1/=np.linalg.norm(e1); e2=np.cross(d,e1); rr=max(h['segs'])
    for a,b in runs[1:]:
        top=out[-1][1]
        if a>top+0.05 and any(not line.inside(h['base']+(top+a)/2*d+(rr+(a-top))*(math.cos(t)*e1+math.sin(t)*e2)) for t in np.arange(12)*math.pi/6): out.append([a,b])
        else: out[-1][1]=max(top,b)
    return [tuple(q) for q in out]

def _round_at_once(cyls,r):
    """the widest arc this radius makes round its axis at any one place along it (radians). Two half-round grooves in line, one
    behind the other, are half a circle each and never a full one."""
    c=[q for q in cyls if abs(q['r']-r)<1e-3]; cut=sorted({t for q in c for t in (q['t0'],q['t1'])})
    return max((sum(q['span'] for q in c if q['t0']<(a+b)/2<q['t1']) for a,b in zip(cut,cut[1:]) if b-a>EPS),default=0.0)

def analyze(solid,broken=False):
    """(holes, radii, bosses). broken: a hole stays a hole when a wider step of it runs off an edge or another face; that step
    is left out of 'segs' and listed in 'broken' {r: (t0, t1)} (holes no standard view looks straight at, DRAWING-RULES 21c)."""
    cf=cyl_faces(solid); line=_Line(solid); bb=solid.bounding_box(); box=(np.array([bb.min.X,bb.min.Y,bb.min.Z]),np.array([bb.max.X,bb.max.Y,bb.max.Z]))
    holes=[];radii=[];bosses=[]
    # cluster coaxial
    groups=[]
    for c in cf:
        for g in groups:
            if g[0]['axis']==c['axis'] and np.linalg.norm(g[0]['base']-c['base'])<0.01:
                g.append(c);break
        else: groups.append([c])
    # split convex cylinders out
    newg=[]
    for g in groups:
        # only inward-facing faces belong to a hole: an outside chamfer on a boss is a convex cone and never a
        # countersink (2026-12-22 SR Drawing fix), so a convex cone is left out of the hole's group
        cc=[c for c in g if c['concave']]
        cv=[c for c in g if c['kind']=='cyl' and not c['concave']]
        if cc: newg+=_apart(line,cc)
        for c in cv: newg.append([c])
    groups=newg
    for g in groups:
        full=[c for c in g]
        ang=sum(c['span'] for c in g if c['kind']=='cyl')
        cyls=[c for c in g if c['kind']=='cyl']
        if not cyls: continue
        mid=cyls[0]; tm=(mid['t0']+mid['t1'])/2
        concave = all(c['concave'] for c in cyls)
        # merge cylinders with same radius & overlapping t
        segs={}
        for c in cyls:
            k=next((q for q in segs if abs(q-c['r'])<1e-3),float(c['r'])); s=segs.setdefault(k,[c['t0'],c['t1'],0.0]); s[0]=min(s[0],c['t0']); s[1]=max(s[1],c['t1'])
        for k,s in segs.items(): s[2]=_round_at_once(cyls,k)
        runs={k:[(c['t0'],c['t1']) for c in cyls if abs(c['r']-k)<1e-3] for k in segs}      # each face's own run: equal counterbores on both ends are two
        part={k:v[:2] for k,v in segs.items() if v[2]<=2*math.pi-0.05}
        if broken and concave and len(part)<len(segs): segs={k:v for k,v in segs.items() if k not in part}
        else: part={}
        full_circle = all(v[2]>2*math.pi-0.05 for v in segs.values())
        cones=[c for c in g if c['kind']=='cone' and c['concave']]
        rec=dict(axis=g[0]['axis'],d=g[0]['d'],base=g[0]['base'],segs={k:v[:2] for k,v in segs.items()},runs=runs,cones=[(c['t0'],c['t1'],c['half']) for c in cones],sinks=_sinks(cones),concave=concave,full=full_circle,span=max(v[2] for v in segs.values()),faces=[c['face'] for c in cyls],all_faces=[c['face'] for c in g],broken=part,id=min(c['i'] for c in g))
        if full_circle and concave: holes.append(rec)
        elif full_circle: bosses.append(rec)
        else: radii.append(rec)
    # characterize holes
    for h in holes: h['air']=_air(line,h)
    holes=[h for h in holes if h['air']]
    for h in holes:
        d=h['d']; ks=sorted(h['segs'])  # radii ascending
        rmin=ks[0]; t0,t1=h['segs'][rmin]
        S=[*h['segs'].values(),*h['broken'].values()]; lo=min([v[0] for v in S]+[c[0] for c in h['cones']]); hi=max([v[1] for v in S]+[c[1] for c in h['cones']])
        h['lo']=lo; h['hi']=hi; h['open_lo']=_open(line,h,False); h['open_hi']=_open(line,h,True)
        h['through']=h['open_lo'] and h['open_hi']
        h['dia']=2*rmin; h['len']=t1-t0
        h['walls']=_walls(line,h)                                                             # more than one: it crosses open space
        h['past_lo']=h['open_lo'] and _past(line,h,False,box); h['past_hi']=h['open_hi'] and _past(line,h,True,box)      # a wall it stops short of
    return holes,radii,bosses

if __name__=='__main__':
    import sys
    for f in sys.argv[1:]:
        s=import_step(f); sol=s.solids()[0]
        holes,radii,b=analyze(sol)
        print('==',f, 'bb',sol.bounding_box().min, sol.bounding_box().max)
        for h in sorted(holes,key=lambda h:(h['axis'],h['dia'])):
            print(f" HOLE {h['axis']} dia={h['dia']:.3f} segs={ {round(2*k,3):(round(v[0],2),round(v[1],2)) for k,v in h['segs'].items()} } cones={[(round(a,2),round(b,2),round(math.degrees(c),1)) for a,b,c in h['cones']]} thru={h['through']} walls={len(h['walls'])} past={h['past_lo']},{h['past_hi']} lo/hi open={h['open_lo']},{h['open_hi']} base={np.round(h['base'],2)}")
        from collections import Counter
        print(' RADII',Counter((r['axis'],round(min(r['segs'])  ,2),r['concave']) for r in radii))
        print(' BOSS',[(bb['axis'],round(2*min(bb['segs']),2)) for bb in b])
