import math, os, numpy as np, copy
from collections import Counter, defaultdict
from build123d import *
from shapely.geometry import LineString as SLine, Polygon as SPoly, Point as SPoint, box as sbox
from dwg import *
from dwg import _tw, _text_box
import dwg, feat, auxview, lettering, posts, grooves, troughs

VIEW_FOR_AXIS={'Z':'top','X':'right','Y':'front'}

class Occ:
    def __init__(s): s.rects=[]
    def free(s,r,pad=1.0):
        for q in s.rects:
            if r[0]<q[2]+pad and r[2]>q[0]-pad and r[1]<q[3]+pad and r[3]>q[1]-pad: return False
        return True
    def add(s,r): s.rects.append(r)

def text_rect(x,y,t,h,ha,va):
    w=_tw(t,h); n=t.count('\n')+1; H=n*h*1.6
    x0={'left':x,'right':x-w,'center':x-w/2}[ha]; y0={'bottom':y,'top':y-H,'center':y-H/2}[va]
    return (x0,y0,x0+w,y0+H)


def _lookup_thread_depth(spec, *keys):
    """Actual thread depth from spec['thread_depth'] only. Never invent one. None if unknown."""
    td=spec.get('thread_depth') or {}
    for k in keys:
        if k is None: continue
        if k in td: return float(td[k])
        try: kf=float(k)
        except (TypeError, ValueError): continue
        for kk,vv in td.items():
            try:
                if abs(float(kk)-kf)<0.051: return float(vv)
            except (TypeError, ValueError): pass
    return None

DRILL_DEG=(116.0,142.0)   # drill points: the floor a drill leaves where it steps to a wider bore, never called out
SINK_MIN=0.3              # mm deep or wide: a cone smaller than this both ways is a broken edge (DRAWING-RULES 19)

def _near_hi(ax,spec):
    """True when the view this axis's hole callouts go on looks at the high end of the axis (top and right views do, the
    front view looks at the low Y face). What is on the other face prints FAR SIDE (DRAWING-RULES 21b)."""
    vn=(spec.get('hole_view') or {}).get(ax)
    d=VIEWDIR.get(vn,VIEWDIR[VIEW_FOR_AXIS[ax]])[0]['XYZ'.index(ax)] or VIEWDIR[VIEW_FOR_AXIS[ax]][0]['XYZ'.index(ax)]
    return d>0

OPPOSITE={'front':'back','back':'front','top':'bottom','bottom':'top','right':'left','left':'right'}

TEXT_VIEW={('Z',1):'top',('Z',-1):'bottom',('Y',-1):'front',('Y',1):'back',('X',1):'right',('X',-1):'left'}

def text_notes(sh,V,solid,spec,skip=None):
    """one callout per engraved or raised text, in the view that faces it, and the line the text stands on, drawn under it (DRAWING-RULES 50d).
    [(view, tip, words, to the right, None)] for the leaders placed with the hole callouts; sh.text_lines keeps the lines, to be placed."""
    out=[]
    for row in lettering.rows(spec):
        got=feat.text_faces(solid,row['box'])
        if got is None or got['axis'] is None: continue      # in an angled face: auxview draws the view square to it
        vn=TEXT_VIEW[got['axis'],got['side']]; v=V.get(vn)
        if v is None or vn==skip: continue
        uv=np.sort(np.array([v.uv(b) for b in row['box']]),axis=0); q=[p for l in v.vis for p in np.asarray(l) if (p>=uv[0]-.01).all() and (p<=uv[1]+.01).all()]
        if not q: continue
        tip=max((v.uv2pg(p) for p in q),key=lambda p:(p-np.array([v.cx,v.cy]))@np.array([1,.6]))
        ends=lettering.line(solid,row,v); a,b=(np.asarray(v.uv2pg(e),float) for e in ends); d=(b-a)/np.linalg.norm(b-a)
        sh.line(a,b+d*EXT_OVER,'dim'); sh.text_lines.append((vn,ends))      # it starts at the point that is placed, and runs on a little past the last letter
        with placed(view=vn,name='text'): t=lettering.words(row,dlen(got['depth'],kind='depth'),got['raised'],dwg.UNITS)
        sh.texts.append(dict(text=row['text'],view=vn,depth_mm=round(got['depth'],3),raised=got['raised'],faces=got['faces'],callout=t,line_mm=np.round(ends,3).tolist(),
                             missing=lettering.missing(solid,row,v),unsaid=lettering.unsaid(row))); out.append((v,tip,t,tip[0]>=v.cx,None))
    return out

def text_problems(spec,shown):
    """the engraved rows no sheet calls out, each with the reason, and what does not fit the letters in the callouts of the others.
    A font or size nobody gave yet is a note, never a hold (the owner, 2027-01-01: "How could font be missing?")."""
    solid=_load_solid(dict(spec)); out=[]; rows=lettering.rows(spec)
    for row in rows:
        say=lambda why: out.append(f'text "{row["text"]}": {why}')
        t=next((t for t in shown if t['text']==row['text']),None)
        if t is None:
            got=feat.text_faces(solid,row['box'])
            say('no letter faces of the model lie in its box' if got is None else "no sheet has room for the view square to its angled face, or something hides it there" if got['axis'] is None else f"no sheet shows the {TEXT_VIEW[got['axis'],got['side']]} view that faces it"); continue
        for why in t['missing']: say(why)
        for why in t['unsaid']: print(f"NOTE: {spec.get('pn')}: text \"{row['text']}\": {why} (DRAWING-RULES 50d)")
        fl=(spec.get('sheet_metal') or {}).get('_flat_texts')
        if fl is not None and not t['raised'] and row['text'] not in fl: say("the flat pattern does not show it, so it is called out on the formed view only")
    for t in out: print(f"WARNING: {spec.get('pn')}: {t} (DRAWING-RULES 50d)")
    return out

def zero_corner(v):
    """the view-plane corner a view's own ordinates start at: its bottom left, except where the view runs the other way along the part
    than its partner does (bottom against top, back against front, left against right): then the same edge of the part as the partner's."""
    return np.array([hi if w[int(np.argmax(np.abs(w)))]<0 else lo for w,lo,hi in ((v.r,v.umin,v.umax),(v.u,v.vmin,v.vmax))])

def _covered(spec,solid,p,toward):
    """is there metal between this point and the eye? A rounded corner under a square upright is drawn as the upright's own
    edge, and a point near the arc's end sits on that line at a small scale; the line of sight tells the two apart."""
    got=spec.setdefault('_probe',{})
    if '_line' not in got: got['_line']=feat._Line(solid)
    d=np.asarray(toward,float); return got['_line'].metal(np.asarray(p,float),d/np.linalg.norm(d),1e-3,1e5)

def _probe(spec,solid,vn):
    """the view of that name as it would be drawn, were it on the sheet: once per part and view."""
    from shapely.strtree import STRtree
    got=spec.setdefault('_probe',{})
    if vn not in got: v=View(solid,vn,1.0,name=vn); got[vn]=(v,STRtree([SLine([v.uv2pg(x) for x in q]) for q in v.vis if len(q)>1]))
    return got[vn][0]

def hole_views(V,spec,solid,secslot=None):
    """{hole id: dict(view, hi, want)}: the one view each hole's callout goes on, and which end of the hole that view looks at.
    A hole, counterbore or countersink is called out only where it is seen (DRAWING-RULES 21d): the view of its axis, else the
    one looking the other way. A through hole stepped at one end only goes in the view that looks at that end when the sheet
    has it; else it stays in the view that shows the hole and its step prints FAR SIDE (the owner, 2026-12-26, DRAWING-RULES
    21b). view None: no view on this sheet shows it; want names the views that may ([]: only a section can)."""
    from shapely.strtree import STRtree
    out={}; drawn={}
    for h in feat.analyze(solid)[0]:
        ax=h['axis']
        if not ax: continue
        main=(spec.get('hole_view') or {}).get(ax) or VIEW_FOR_AXIS[ax]
        if main not in V and spec.get('_far_only') is None: continue
        near=_near_hi(ax,spec); sides=[(main,near),(OPPOSITE.get(main),not near)]
        if not h['through']: sides=[q for q in sides if q[1]==h['open_hi']]
        sides=[q for q in sides if q[0]]
        if h['through']:      # a counterbore or countersink on one end only: the view that looks at that end shows it
            ends={q[0] for q in (lambda b,k,_:b+k)(*_hole_steps(h))}
            if len(ends)==1: sides.sort(key=lambda q:q[1] not in ends)
        def seen(vn,hi):      # at least half of the mouth is drawn in visible lines
            v=V[vn]; rim=feat.mouth(h,hi)[0]
            if not len(rim): return True
            if vn not in drawn: drawn[vn]=STRtree([SLine([v.uv2pg(x) for x in q]) for q in v.vis if len(q)>1])
            rim=[SPoint(v.P(p)) for p in rim[::max(1,len(rim)//24)]]
            return len(set(drawn[vn].query(rim,predicate='dwithin',distance=0.4)[0]))>=len(rim)/2
        got=next((q for q in sides if q[0] in V and seen(*q)),None)
        want=[] if got else [vn for vn,_ in sides if vn in VIEWDIR and (vn not in V or vn==secslot)]
        out[h['id']]=dict(view=got[0],hi=got[1],want=[]) if got else dict(view=None,hi=sides[-1][1] if sides else near,want=want)
    return out

def _split_views(gl,where,far):
    """callout groups [((axis, text), holes)] -> [((axis, text), holes, view)] with only the holes that view shows; the others
    go to `far`, for the view that looks at them. A hole on the far face is never covered by the callout of the one in front
    of it (the owner, 2026-12-26: BOTH SIDES is for the steps of one through hole, DRAWING-RULES 21b)."""
    out=[]
    for (ax,t),inst in gl:
        by=defaultdict(list); hid=[i for i in inst if i['hole']['id'] in where and where[i['hole']['id']]['view'] is None]
        for i in inst:
            w=where.get(i['hole']['id'])
            if w is None or w['view'] is None: continue
            by[w['view'],t].append(i)
        out+=[((ax,u),ii,vn) for (vn,u),ii in by.items()]
        for want in dict.fromkeys(tuple(where[q['hole']['id']]['want']) for q in hid):
            far+=[dict(axis=ax,text=t,want=want,holes=[q['hole'] for q in hid if tuple(where[q['hole']['id']]['want'])==want])]
    return out

def _hole_steps(h):
    """the counterbores and countersinks of one hole, by the end they are cut from (DRAWING-RULES 21b):
    (bores, sinks, problems). bores: (hi, dia, depth from that end); sinks: (hi, dia, full angle); problems: (cone or bore
    in words, why it is not called out)."""
    r0=min(h['segs']); t0,t1=h['segs'][r0]; bores=[]; sinks=[]; probs=[]
    steps=[]
    for k in sorted(h['segs'])[1:]:      # equal ones on both ends are two
        ends={}
        for a,b in h['runs'][k]: ends.setdefault(a+b>t0+t1,[]).append((a,b))
        steps+=[(k,hi,min(q[0] for q in ab),max(q[1] for q in ab)) for hi,ab in sorted(ends.items())]
    for k,hi,a,b in steps:
        if a>t0-0.05 and b<t1+0.05: probs.append((f"⌀{dlen(2*k)} bore",'it is inside the hole, not at either end')); continue
        dp=h['hi']-a if hi else b-h['lo']; what=f"⌀{dlen(2*k)} bore"
        if not h['through'] and hi!=h['open_hi']: probs.append((what,'it is at the closed end of a blind hole')); continue
        # narrower above it: an undercut, a snap ring groove near the mouth too
        if any(q[0]==hi and dp>q[2]-0.05 for q in bores) or any(q<k-0.05 and hi==h_ and (d>b+0.05 if hi else c<a-0.05) for q,h_,c,d in steps): probs.append((what,'an undercut: the bore above it is narrower')); continue
        bores.append((hi,2*k,dp))
    for c in h['sinks']:
        hi=c['up']; big,small=(c['r1'],c['r0']) if hi else (c['r0'],c['r1']); tb=c['t1'] if hi else c['t0']
        if small<r0-0.05: continue                                  # the point of a blind hole
        ang=2*c['half']; what=f"⌀{dlen(2*big)} X {dang(ang)} cone"
        meets=[k for k,(a,b) in h['segs'].items() if abs((a if hi else b)-tb)<0.05 and k>big-0.02]     # a wider bore starts where it ends
        if any(k<big+0.02 for k in meets):
            if not DRILL_DEG[0]<=ang<=DRILL_DEG[1]: probs.append((what,'it is the floor of a wider bore'))
        elif not meets and abs(tb-(h['hi'] if hi else h['lo']))>0.05: probs.append((what,'it opens inside the part, not on an outside face'))
        elif max(c['t1']-c['t0'],big-small)<=SINK_MIN: probs.append((what,'broken edge'))
        elif c['span']<math.pi: probs.append((what,'less than half of it is there'))
        else: sinks.append((hi,2*big,ang))
    return bores,sinks,probs

def _seen_once(found):
    """[(feature, its place on the sheet)] with one entry for each place: two features in line with the view are drawn as one, so a count
    takes one of them (the owner, 2026-12-26: "everything that it's calling out has to be visible in that view normal to the screen")."""
    got={}
    for f,q in found: got.setdefault((round(float(q[0]),1),round(float(q[1]),1)),(f,q))
    return list(got.values())

def thru_words(h,entry_hi):
    """THRU, and which walls when more of the part stands in line with the hole (DRAWING-RULES 21a): THRU ALL through every wall
    of several (both wings of a U-bracket); NEAR SIDE ONLY or FAR SIDE ONLY when it stops short of a wall behind or in front."""
    n=len(h['walls']); behind,front=(h['past_lo'],h['past_hi']) if entry_hi else (h['past_hi'],h['past_lo'])
    if not behind and not front: return 'THRU' if n==1 else 'THRU ALL'
    if n>1: return f'THRU {n} WALLS'
    return 'THRU ONE WALL' if behind and front else 'THRU NEAR SIDE ONLY' if behind else 'THRU FAR SIDE ONLY'

def wall_bores(h,entry_hi):
    """[(radius, near wall?)], near first: a through hole of two walls with one plain bore in each, of two sizes (a wide hole in
    one wing of a U-bracket, a small one in the other). Else None."""
    if not h['through'] or len(h['walls'])!=2 or len(h['segs'])!=2 or h['cones'] or h['broken']: return None
    out=[]
    for a,b in h['walls']:
        r=[k for k,(t0,t1) in h['segs'].items() if t0>a-0.05 and t1<b+0.05]
        if len(r)!=1: return None
        out.append((r[0],(a+b>h['lo']+h['hi'])==entry_hi))
    return sorted(out,key=lambda q:not q[1]) if out[0][0]!=out[1][0] else None

def on_axis(h,world=lambda p:p):
    """point -> is it on this hole's axis (a point on it picks one hole of several)."""
    b=np.asarray(world(h['base']),float); a=np.asarray(world(h['base']+h['d']),float)-b
    return lambda p: bool(np.linalg.norm((q:=np.asarray(p,float)-b)-(q@a)*a)<0.1)

def given_thread(threads,h,world=lambda p:p):
    """(thread, depth or None, 'size' or 'place') the engineer gave this hole in spec 'threads', else None. A thread never
    follows from a hole's size (DRAWING-RULES 21a). threads: {bore mm: 'M4x0.7'} for every hole of that size, or
    {bore mm: {'thread': 'M4x0.7', 'depth': 6, 'at': [(x, y, z), ...]}} for the holes at those points only."""
    d=2*min(h['segs']); k=min(threads or [],key=lambda q:abs(q-d),default=None)
    v=None if k is None or abs(k-d)>0.051 else threads[k]
    at=v.get('at') if isinstance(v,dict) else None; dep=v.get('depth') if isinstance(v,dict) else None
    if isinstance(v,dict): v=v.get('thread')
    if isinstance(v,(tuple,list)): v=v[0]
    if not v or v=='plain': return None
    if not isinstance(v,str): raise ValueError(f"spec 'threads' {k}: write the thread out ('M4x0.7'); a hole's size does not say it (DRAWING-RULES 21a)")
    if at and not any(map(on_axis(h,world),at)): return None
    return v,dep,'place' if at else 'size'

def hole_words(text,h,steps=None):
    """check a callout typed by hand for this hole: a ⌀ that starts a line, and the ⌀ after a counterbore or countersink sign, with
    the depth beside it, must be the hole's own (DRAWING-RULES 50c). steps: (depth, bores, sinks), else read here. Every other
    number (a thread, a tolerance, a bolt circle) is the engineer's word."""
    dias=[2*k for k in h['segs']]
    if steps is None: b,k,_=_hole_steps(h); steps=(h['hi']-h['lo'] if h['through'] else None,b,k)
    depth,bores,sinks=steps
    for m in _re.finditer(r'(?:^\s*(?:\d+X\s+)?(?:(?:DRILL|REAM|BORE)\s+)?|([⌴⌵])\s*)(⌀[^⌀⌴⌵\n]*)',str(text),_re.M|_re.I):
        own=[q[1] for q in sinks] if m[1]=='⌵' else [q[1] for q in bores] if m[1] else dias+[q[1] for q in sinks]
        if own and (w:=typed_differs(m[2],own,'⌀')): note_wrong(text,'⌀'+w,' or '.join('⌀'+dlen(d) for d in sorted(set(own))))
        deep=[q[2] for q in bores] if m[1]=='⌴' else [] if m[1] or depth is None or h['through'] else [depth]
        if deep and (w:=typed_differs(m[2],deep,'↧')): note_wrong(text,'↧'+w,' or '.join('↧'+dlen(d) for d in sorted(set(deep))))

def hole_callouts(solid,process,spec,only=None,near=None,world=lambda p:p,seen=None):
    """the callouts of the holes along X, Y and Z. only: hole ids, for holes in angled faces (auxview.py turns the part so
    they run along Z, seen from +Z): just those, and what differs round a mouth that is not square to the hole is not printed
    but listed (DRAWING-RULES 21c). near: {hole id: is the high end of its axis the near side}, for a callout on another view
    (the flat pattern, DRAWING-RULES 81; the view that shows the hole, 21d). world: a point of this solid -> the part's own.
    seen: {hole id: the view its callout is on}."""
    holes,radii,_=feat.analyze(solid,broken=only is not None)
    if only is not None: holes=[h for h in holes if h['axis']=='Z' and h['id'] in only]; radii=[]
    unread=[]     # cones and bores no callout gives: (axis, words, why), one per hole
    groups=defaultdict(list); flags=[]; by_size=Counter(); walls_on=not spec.get('_blank')      # on a blank every hole is through its one sheet
    for h in holes:
      with placed(at=on_axis(h,world),view=(seen or {}).get(h['id'])):      # zeros added to one hole of several
          ks=sorted(h['segs']); r0=ks[0]; d0=2*r0
          t0,t1=h['segs'][r0]
          ax=h['axis']
          # entry side: a through hole is read from the side its callout's view looks at
          look=(near or {}).get(h['id'],_near_hi(ax,spec)); entry_hi=look if h['through'] else h['open_hi']
          key=None; lines=[]
          dk=round(d0,1)
          thr=given_thread(spec.get('threads'),h,world)
          entry=h['hi'] if entry_hi else h['lo']
          # depth of smallest bore from entry
          far = t0 if entry_hi else t1
          depth=abs(entry-far)
          bores,sinks,probs=_hole_steps(h); level=True
          thru=thru_words(h,entry_hi) if walls_on else 'THRU'; two=wall_bores(h,entry_hi) if walls_on and only is None else None
          if two: bores=[]; sinks=[]; probs=[]      # no counterbore: a hole of its own through each wall
          if only is not None:
              sq={e:feat.mouth(h,e)[1] for e in (True,False)}; why='its mouth is not square to the hole or runs off an edge, so it differs round the rim'
              probs+=[(f"⌀{dlen(d)} counterbore",why) for hi,d,_ in bores if not sq[hi]]+[(f"⌀{dlen(d)} X {dang(a_)} countersink",why) for hi,d,a_ in sinks if not sq[hi]]
              probs+=[(f"⌀{dlen(2*r)} "+('counterbore' if r>r0 else 'bore'),why) for r in h['broken']]
              bores=[q for q in bores if sq[q[0]]]; sinks=[q for q in sinks if sq[q[0]]]
              level=h['through'] or sq[entry_hi]
              if not level: probs.append(('depth',why))
          size=lambda v:'⌀'+dlen(v,kind='diameter')
          deep=lambda v:f" ↧{dlen(v,kind='depth')}" if level else ''
          if thr:
              tn,tdep,how=thr
              if how=='size': by_size[tn,dlen(d0)]+=1
              if tdep is None: tdep=_lookup_thread_depth(spec, dk, d0)
              if h['through']:
                  # Through holes: THRU only, no depth (plain or tapped).
                  lines.append(f"{tn} {thru}")
              else:
                  # Blind: always the actual thread depth. Never invented, and never measured against a limit: the model check does that (86).
                  if tdep is None:
                      flags.append(dict(kind='missing_thread_depth',thread=tn,dia=d0,hole_depth=depth,axis=ax))
                      lines.append(tn)
                      lines.append(size(d0)+deep(depth))
                  else:
                      lines.append(f"{tn} ↧{dlen(tdep,kind='depth')}")
                      # When hole depth differs from thread depth, call out both.
                      if dlen(depth)!=dlen(tdep):
                          lines.append(size(d0)+deep(depth))
          else:
              lines.append(size(d0) + (f" {thru}" if h['through'] else deep(depth)))
          if two:      # the wide one in the near wall is seen, and the small one through it
              lines=[(lines[0].rsplit(' THRU',1)[0] if abs(r_-r0)<1e-6 else size(2*r_))+' THRU '+('NEAR' if nr else 'FAR')+' SIDE ONLY' for r_,nr in two]
          for side in (entry_hi,not entry_hi):     # the near side's steps, then the far side's, each named (DRAWING-RULES 21b)
              fs='' if side==entry_hi else ', FAR SIDE'      # the comma as SOLIDWORKS' callout has it (the owner, 2026-12-27)
              for t in [f"⌴ {size(d)} ↧{dlen(dp,kind='depth')}" for hi,d,dp in bores if hi==side]+[f"⌵ {size(d)} X {dang(a_)}" for hi,d,a_ in sinks if hi==side]:
                  if fs and t in lines: lines[lines.index(t)]=t+' BOTH SIDES'      # the same step on both faces is said once
                  else: lines.append(t+fs)
          bn=spec.get('boss_note',{}).get(dk)
          if bn and not h['through'] and depth<7: lines.append(bn)
          txt='\n'.join(lines)
          ovt=spec.get('hole_text',{}).get((ax,dk))
          if ovt=='skip': continue
          if h['id'] in ((spec.get('sheet_metal') or {}).get('_after') or ()): txt+='\nAFTER BENDING'; ovt=ovt and ovt+'\nAFTER BENDING'
          if ovt:
              txt=ovt
              hole_words(ovt,h,(depth if level else None,bores,sinks))
          else: unread+=[(ax,f"{w} in the ⌀{dlen(d0)} hole",why) for w,why in probs]
          center=h['base']+entry*h['d']
          groups[(ax,txt)].append(dict(c=center,r=r0,rmax=max([r0]+[q[1]/2 for q in bores+sinks if q[0]==entry_hi]),entry_hi=entry_hi,hole=h,own=bool(ovt),thread=bool(thr),steps=bool(bores or sinks)))
    rgroups=defaultdict(list)
    for r in radii:
        rr=min(r['segs']); 
        if rr<0.6: continue
        a,b=r['segs'][rr]
        rgroups[(r['axis'],round(rr,2))].append(dict(base=r['base'],t=b,face=r))
    for (tn,d),n in by_size.items():     # one entry threads every hole of its size: the checks say so (DRAWING-RULES 21a)
        if n>1: flags.append(dict(kind='thread_by_size',thread=tn,dia=d,holes=n))
    spec['_hole_flags']=flags
    if only is None: unread+=[(c['axis'],f"⌀{dlen(2*max(c['r0'],c['r1']))} X {dang(2*c['half'])} cone",'it has no straight bore') for c in feat.lone_cones(solid)]
    if spec.get('break_edges'): unread=[u for u in unread if u[2]!='broken edge']     # the user's own note covers those
    spec['_hole_unread']=[(ax,w,why,n) for (ax,w,why),n in Counter(unread).items()]
    return groups,rgroups,flags

def place_leaders(sh,occ,pending,ymin=66):
    """the text and leader of every callout waiting in `pending`: (view, tip, text, right, hole[, air]). Its words stand off the views (each
    view's outline is in occ) on the nearest clear side: a place over a view or another text costs more than any leader is long, so words
    stand on the part only where the sheet has no room left (DRAWING-RULES 108b). tip: one page point, or more than one (either edge of a
    hole seen from the side): the leader ends on the one the text is on. air: the page direction from the tip into the open side
    of a bend's inside radius; that callout then stays in the open space inside the bend, its leader and text over no line of the part
    (DRAWING-RULES 54a). With no room there it is placed as any other callout and listed in sh.radius_leaders_over_part."""
    from shapely.geometry import box as B, LineString as L, Point as Pt
    from shapely.ops import unary_union
    holes=[(np.asarray(q,float),float(r)) for _,q,r,_ in getattr(sh,'hole_leaders',[])]
    sh.radius_leaders_over_part=[]
    for (v,tips,t,right,hole,*air) in sorted(pending,key=lambda p:p[4] is not None):      # those with one place to point at first; hole: (centre, page radius) when the leader ends on a hole's edge, pointing at its centre
        tips=np.atleast_2d(np.asarray(tips,float))      # more than one tip: either edge of a hole seen from the side, the one the text is on
        R=[B(*q) for q in occ.rects]; have=unary_union([L(ld.path) for ld in sh.leaders])      # no leader over another one
        air=air[0] if air else None
        drawn=unary_union([L([v.uv2pg(x) for x in p]) for p in list(v.vis)+list(v.hid) if len(p)>1]) if air is not None else None
        def find(inside):
            best=None
            for k,tip in enumerate(tips):
                c,r0=hole or (tip,0.0); away=[tip-q for i,q in enumerate(tips) if i!=k]
                others=[Pt(*q).buffer(r+dwg.HOLE_GAP) for q,r in holes if np.linalg.norm(q-np.asarray(c,float))>r+.6]      # a leader through another hole, or grazing it, reads as pointing at that one (DRAWING-RULES 27b)
                own=lambda qq,tip=tip:qq[0]<=tip[0]<=qq[2] and qq[1]<=tip[1]<=qq[3]      # the box of the view the tip is in
                for dx in range(8,150,5):
                    for dy in range(-100,101,4):
                        for rr in (True,False):
                            tx=tip[0]+(dx if rr else -dx); ty=tip[1]+dy
                            r=text_rect(tx+(1 if rr else -1),ty,t,TH,'left' if rr else 'right','center')
                            if r[0]<12 or r[2]>PW-12 or r[3]>PH-12 or r[1]<ymin: continue
                            cost=math.hypot(dx,dy)+(0 if rr==right else 10)+abs(dy)*0.2
                            if best and cost>=best[0]: continue
                            path=bent(c,(tx,ty),1 if rr else -1,r0)
                            if lead_problem(path): continue      # an angled part, then a level one (DRAWING-RULES 108a)
                            cost+=(lead_cost(path) if hole else 0)+2*(dy<0)      # text above its feature where both are clear
                            cost+=400*any((np.array([tx,ty])-tip)@a<0 for a in away)      # never across the hole to its far edge
                            rb=B(r[0]-1.5,r[1]-1.5,r[2]+1.5,r[3]+1.5)
                            seg=L(path)
                            if inside:
                                d=path[1]-path[0]; n_=np.linalg.norm(d)
                                if d@air<=0.2*n_: continue      # it leaves the arc into the open side, never into the metal
                                if drawn.intersects(L([path[0]+d/n_*0.3,*path[1:]])) or drawn.intersects(rb): continue
                            ov=sum(1 for q,qq in zip(R,occ.rects) if q.intersects(rb) and not (inside and own(qq)))
                            cr=sum(1 for q,qq in zip(R,occ.rects) if not own(qq) and (qq[2]-qq[0])<200 and seg.intersects(q))
                            cost+=ov*1000+cr*150+150*(have.intersects(seg)+have.intersects(rb))+150*sum(seg.intersects(q) for q in others)
                            if best is None or cost<best[0]: best=(cost,tx,ty,r,1 if rr else -1,c,r0)
            return best
        best=find(True) if air is not None else None; in_bend=best is not None and best[0]<150
        if air is not None and not in_bend:      # no clear place in the open side of the bend
            best=find(False); sh.radius_leaders_over_part.append(dict(text=t))
            print(f"NOTE: {t}: no clear room in the open side of the bend, so its leader is placed as any other callout (DRAWING-RULES 54a)")
        elif best is None: best=find(False)
        vb=v.bbox(); q=best[3]
        if not in_bend and q[0]<vb[2] and q[2]>vb[0] and q[1]<vb[3] and q[3]>vb[1]: sh.on_part.append(t)      # no room off the view: its words stand on the part, a warning (DRAWING-RULES 108b); a bend's inside radius stands inside it on purpose (54a)
        occ.add(best[3]); leader(sh,best[5],best[1:3],t,side=best[4],r=best[6])

def seg_hits(a,b,rects):
    from shapely.geometry import LineString, box
    L=LineString([a,b])
    for r in rects:
        if (r[2]-r[0])>150: continue
        if L.intersects(box(*r)): 
            # ignore the view bbox containing the tip
            if r[0]<=a[0]<=r[2] and r[1]<=a[1]<=r[3]: continue
            return True
    return False

def lin_val(view,p1,p2,orient):
    q1=view.uv(p1); q2=view.uv(p2)
    return abs(q1[0]-q2[0]) if orient=='h' else abs(q1[1]-q2[1])

def auto_align_angle(solid,min_share=0.25):
    """Z rotation (deg, in (-45,45]) that squares the part's dominant vertical flat faces to the X/Y views.
    0 when already square (existing axis-aligned parts are untouched). A part modelled in a rotated frame
    (e.g. a part whose main plane is tilted) otherwise gets oblique views: no true circles, no hole callouts, no center marks."""
    from collections import defaultdict
    w=defaultdict(float); tot=0.0
    for f in solid.faces():
        if f.geom_type!=GeomType.PLANE: continue
        n=f.normal_at(); 
        if abs(n.Z)>1e-3: continue
        a=f.area; tot+=a
        th=math.degrees(math.atan2(n.Y,n.X))%90.0
        w[round(th,2)%90.0]+=a
    if not w or tot<=0: return 0.0
    th,best=max(w.items(),key=lambda kv:kv[1])
    if best<min_share*tot: return 0.0
    rot=-th if th<=45 else 90-th
    if abs(rot)<0.02: return 0.0
    # keep the longer plan size along X after squaring
    t=solid.rotate(Axis.Z,rot); bb=t.bounding_box()
    if bb.size.Y>bb.size.X*1.05: rot+=90 if rot<=0 else -90
    return round(rot,3)

_STEP_CACHE={}

def _load_solid(spec,as_filed=False):
    """the part solid for one sheet: imported once per file, centred on X/Y with its base on Z=0, squared to the views
    (auto_align) and turned by the sheet's 'rotate' (DRAWING-RULES 46: turn the parent view so a section comes out in line).
    as_filed: with its modeled threads, to compare with the STEP file."""
    f=spec['file']; st=os.stat(f); key=(os.path.abspath(f),st.st_mtime_ns,st.st_size)
    import threads as _TH
    if key not in _STEP_CACHE:      # modeled threads are plain from here on: every view, size and check sees a cylinder (DRAWING-RULES 16b)
        _STEP_CACHE.clear(); _TH.forget(); raw=import_step(f); shp,_,left=_TH.plain(raw,spec.get('pn') or f); _STEP_CACHE[key]=(shp,left,_TH.known(),raw)
    shp,spec['_threads_left'],kn,raw=_STEP_CACHE[key]; _TH.keep(kn)
    if as_filed: shp=raw
    sols=shp.solids()
    if not sols: refuse_mesh(spec.get('pn') or f,shp)      # loose scan triangles, no solid at all (DRAWING-RULES 16d)
    solid=sols[spec.get('solid_index',0)] if spec.get('single',True) else shp
    bb=solid.bounding_box(); off=Vector(-(bb.min.X+bb.max.X)/2,-(bb.min.Y+bb.max.Y)/2,-bb.min.Z)
    if 'offset' in spec: off=Vector(*spec['offset'])
    solid=solid.moved(Location(off))
    spec['_off']=off
    if 'rotate' not in spec and spec.get('auto_align',True):
        ang=auto_align_angle(solid)
        if ang:
            solid=solid.rotate(Axis.Z,ang); bb=solid.bounding_box()
            solid=solid.moved(Location(Vector(-(bb.min.X+bb.max.X)/2,-(bb.min.Y+bb.max.Y)/2,-bb.min.Z)))
            print(f"auto-align: {spec.get('pn')} rotated {ang:+.3f} deg about Z so its main faces and holes square to the views")
        spec['_auto_align']=ang
    if 'rotate' in spec:
        for ax,ang in spec['rotate']:
            solid=solid.rotate({'X':Axis.X,'Y':Axis.Y,'Z':Axis.Z}[ax],ang)
        bb=solid.bounding_box(); solid=solid.moved(Location(Vector(-(bb.min.X+bb.max.X)/2,-(bb.min.Y+bb.max.Y)/2,-bb.min.Z)))
    if spec.get('engraved'): feat.TEXT.append((solid,[r['box'] for r in lettering.rows(spec)]))
    return solid

# Sheets 2+ repeat nothing from sheet 1 unless their overrides ask for it (DRAWING-RULES 45): no overall dims, hole
# callouts, ordinates, notes, section or details. The trimetric is drawn once, on spec 'iso_sheet' (default 1).
NO_REPEAT=dict(overall=False,max_hole_groups=0,hole_callouts=False,center_marks=True,notes=[],ordinates=False,dims=[],details=[],
               aux_views=None)
# the standard view a section lines up with: a right or top section sits beside / above (first angle: left of / below)
# the front view, a front section in line with the top view; the cutting line is drawn on that view (DRAWING-RULES 46)
SECTION_PARENT={'right':'front','top':'front','front':'top'}

def model_points(solid,near=0.03):
    """p -> the point with each coordinate moved to the model's own corner or centre when it is within `near` mm (snapped)."""
    pts=[tuple(v.center()) for v in solid.vertices()]
    for e in solid.edges():
        if e.geom_type==GeomType.CIRCLE:
            c,r=tuple(e.arc_center),e.radius; pts+=[c,[q-r for q in c],[q+r for q in c]]
    ax=[np.unique(np.array(pts)[:,k]) for k in range(3)]
    def at(p):
        q=[float(x) for x in p]
        for k in range(3):
            m=float(ax[k][np.abs(ax[k]-q[k]).argmin()])
            if abs(m-q[k])<=near: q[k]=m
        return tuple(q)
    return at

def snapped(solid,dims):
    """the spec's lin, ord, htable and ang dims with each hand-typed point moved to the model's own corner or centre when it is that
    close (mm, each axis by itself): a point typed as 23.02 for 23.0185 must not print as an exact 23.02 (DRAWING-RULES 50a)."""
    if not any(d and d[0] in ('lin','ord','htable','ang') for d in dims or ()): return list(dims or ())
    at=model_points(solid)
    out=[]
    for d in dims:
        d=tuple(d)
        if d[0]=='lin': d=(*d[:2],at(d[2]),at(d[3]),*d[4:])
        elif d[0]=='ord': d=(*d[:4],at(d[4]),[(at(it[0]),*it[1:]) for it in d[5]],*d[6:])
        elif d[0]=='htable': d=(*d[:2],at(d[2]),[(it[0],at(it[1]),*it[2:]) for it in d[3]],*d[4:])
        elif d[0]=='ang': d=(*d[:2],*(at(q) for q in d[2:5]),*d[5:])
        out.append(d)
    return out

def snapped_detail(solid,dt):
    """a detail with its own dims' hand-typed points moved to the model's, as snapped does for the views."""
    if not any(dt.get(k) for k in ('ords','dims','angs')): return dt
    at=model_points(solid)
    return dict(dt,ords=[(*g[:2],at(g[2]),[(at(it[0]),*it[1:]) for it in g[3]],*g[4:]) for g in dt.get('ords') or []],
                dims=[(d[0],at(d[1]),at(d[2]),*d[3:]) for d in dt.get('dims') or []],angs=[(*(at(q) for q in a[:3]),*a[3:]) for a in dt.get('angs') or []])

def _sheet_spec(spec,ov,no):
    sp={k:v for k,v in spec.items() if k!='extra_sheets' and not k.startswith('_')}
    for k,v in NO_REPEAT.items(): sp[k]=v
    sp.pop('section',None)
    sp.update(ov)
    return sp

def angled_dims(spec,extra):
    """what the spec puts on a view that does not look straight at it: dimensions, notes, tables and flags on a trimetric, a
    detail of one with sizes in it, hole callouts sent to a view that sees those holes side-on (DRAWING-RULES 49)."""
    out=[]; bad=lambda v: not square_view(v)
    for no,sp in enumerate([spec]+list(extra),1):
        out+=[f"sheet {no}: {d[0]!r} on the {d[1]} view" for d in sp.get('dims') or [] if d and d[0]!='text' and bad(d[1])]
        out+=[f"sheet {no}: detail {d.get('label','')} of the {d['parent']} view has sizes" for d in sp.get('details') or []
              if bad(d['parent']) and any(d.get(k) for k in ('ords','tags','angs','dims'))]
        for ax,vn in (sp.get('hole_view') or {}).items():
            if vn in VIEWDIR and (bad(vn) or not VIEWDIR[vn][0]['XYZ'.index(ax)]): out.append(f"sheet {no}: the callouts of the holes along {ax} on the {vn} view")
    return out+[f"note flag {m.get('note')} on the {m['view']} view" for m in spec.get('note_flags') or []
                if bad(m.get('view')) and m.get('sheet',1)<=1+len(extra)]

import re as _re
EDGE_NOTE=_re.compile(r"\b(BREAK\b.*\bEDGES?|EDGES?\b.*\bBREAK|SHARP\s+EDGES?|DEBURR|DE-BURR|CHAMFER\s+ALL|ALL\s+EDGES|BURRS?\b)",_re.I)
# A note is cut into sentences (. ! ? ; or a line break), and a sentence into steps at a comma, AND, THEN or & that
# starts a new shop instruction (one of these verbs), so only the edge step is left off (DRAWING-RULES 19).
NOTE_VERBS=frozenset('''SAW CUT DRILL TAP REAM BORE MILL TURN BEND FORM FOLD ROLL WELD GRIND SAND POLISH BUFF PAINT PRIME
    COAT POWDER ANODIZE PLATE TIN SOLDER CLEAN DEGREASE WASH MASK REMOVE KEEP LEAVE DO DON'T PROTECT MARK ENGRAVE LABEL
    STAMP ETCH INSPECT CHECK MEASURE VERIFY ASSEMBLE INSTALL PRESS INSERT FIT BOND GLUE EPOXY PACK BAG TAG BOX SHIP HEAT
    TREAT TORQUE HARDEN TEMPER ANNEAL PASSIVATE BLACKEN ALODINE CHROMATE ZINC GALVANIZE APPLY USE FINISH TUMBLE BLAST ROUTE
    LASER PUNCH SHEAR STRAIGHTEN FLATTEN TRIM SPOTFACE COUNTERSINK COUNTERBORE THREAD BREAK DEBURR DE-BURR CHAMFER
    NO NEVER'''.split())
# words that only finish the step before them ('BREAK EDGES .02 MAX. TYP.'): such a piece stays with that step
NOTE_TAIL=frozenset('TYP TYPICAL MAX MIN REF NOM APPROX ALL OVER AROUND PL PLS PLCS PLACES BOTH SIDES SIDE UOS UNO'.split())
_NOTE_SENT=_re.compile(r'(?<=[.!?;])\s+|\s*\n\s*')
_NOTE_STEP=_re.compile(r"\s*,\s*(?:(?:AND|THEN)\s+)?|\s+(?:AND|THEN|&)\s+",_re.I)
_NOTE_WORD=_re.compile(r"[A-Z][A-Z'\-]*",_re.I)

def _tail_piece(p):
    """a piece that only finishes the one before it: tolerance words, sizes and counts ('MAX.', 'TYP.', '.02', '4X')"""
    ws=[w.strip('.,;:!?()') for w in p.split()]
    return bool(ws) and all(not w or w.upper() in NOTE_TAIL or _re.fullmatch(r"(?:R|Ø|⌀)?[\d.,/°'\"±+\-]+(?:MM|IN)?|\d+X",w,_re.I)
                            for w in ws)

def _sentences(text):
    """[(sentence, separator after it)]; a number-only start ('1.') joins the next sentence, a tail joins the last"""
    out=[]; pos=0; lead=''
    for m in list(_NOTE_SENT.finditer(text))+[None]:
        s=text[pos:m.start() if m else len(text)]; sep=m.group(0) if m else ''
        pos=m.end() if m else len(text)
        if not s.strip(): continue
        if _re.fullmatch(r'\(?\d+[.)]',s.strip()) and m:   # a list number: it belongs to the next sentence
            lead+=s+sep; continue
        if out and not lead and _tail_piece(s):
            out[-1]=(out[-1][0]+out[-1][1]+s,sep)
        else: out.append((lead+s,sep)); lead=''
    return out

def _steps(sentence):
    """[(separator before it, step)]: cut only where the next word starts a new shop instruction (NOTE_VERBS)"""
    out=[]; pos=0; sep0=''
    for m in _NOTE_STEP.finditer(sentence):
        w=_NOTE_WORD.match(sentence,m.end())
        if not w or w.group(0).upper() not in NOTE_VERBS: continue
        out.append((sep0,sentence[pos:m.start()])); sep0=m.group(0); pos=m.end()
    out.append((sep0,sentence[pos:]))
    return out

# how the parts go together, in words: which way round one goes in, and what goes in before what. The views show it, so such a note prints
# only when a person asked (DRAWING-RULES 40d). Work that has to wait for a finish or a process (INSTALL INSERTS AFTER PLATING) is a shop note
_LATER=r"(?!\s+(?:THE\s+|ALL\s+)?(?:ANODI|PLAT|PAINT|COAT|POWDER|FINISH|PRIM|WELD|HEAT|MACHIN|BEND|FORM|PASSIV|CUR|CLEAN|BLAST|DRILL|TAP|ARTICLE|ANGLE))"
ASSEMBLY_NOTE=_re.compile(r"\b(?:HEAD|POINT|NUT)(?:\s+(?:END|SIDE))?\s+(?:FIRST|UP|DOWN)\b|\bASSEMBLY\s+(?:ORDER|SEQUENCE)\b"
    r"|\b(?:ASSEMBLE|INSTALL|FIT|INSERT|FASTEN|BOLT|SCREW|MOUNT|ATTACH|PRESS|TIGHTEN|SECURE|PLACE|SLIDE|DROP)\b.*\b(?:(?:BEFORE|AFTER|PRIOR\s+TO|FIRST|LAST)\b"+_LATER+r"|IN\s+(?:THIS|THE|NUMBER(?:ED)?)\s+(?:\w+\s+)?(?:ORDER|SEQUENCE)\b)",_re.I)

def trim_edge_note(note,what=EDGE_NOTE):
    """(the note with every edge step left off, [the steps left off]; what: the words to leave off, ASSEMBLY_NOTE for how parts go together). Everything that is not about edges stays, in
    the user's own words (the owner's 2026-12-22 report: FB-114 lost 'DO NOT REMOVE THE TIN' with its deburr
    sentence). The kept text is '' when the whole note was edge work."""
    text=str(note)
    if not what.search(text): return note,[]
    kept=[]; off=[]
    for s,sep in _sentences(text):
        body=s.rstrip(); end=''
        while body and body[-1] in '.!?;': end=body[-1]+end; body=body[:-1]
        if not what.search(body): kept.append((s,sep)); continue
        steps=_steps(body)
        ks=[(sp,t) for sp,t in steps if not what.search(t)]
        if ks and len(ks)<len(steps) and any(_NOTE_WORD.search(t) and not _tail_piece(t) for _,t in ks):
            off+=[t.strip()+(end if i==len(steps)-1 else '') for i,(sp,t) in enumerate(steps) if what.search(t)]
            kept.append((''.join((sp if j else '')+t for j,(sp,t) in enumerate(ks)).strip()+end,sep))
        else:                         # all edge work, or what is left is only a size or 'TYP.' of the edge step
            off.append(s.strip())
    out=''.join(s+sep for s,sep in kept).strip()
    return out,off

def trim_notes(pn,notes,assembly=True):
    """every note with its edge work left off (trim_edge_note), each miss printed as a WARNING; and with how the parts go together left off
    (ASSEMBLY_NOTE), printed as a NOTE, unless a person asked for such notes (assembly).
    Returns (notes kept, parts refused, notes trimmed [{note, left_off, kept}])."""
    keep=[]; refused=[]; trimmed=[]
    for n in notes or []:
        src=n
        if not assembly:
            n,how=trim_edge_note(n,ASSEMBLY_NOTE); refused+=how
            if how:
                print(f"NOTE: {pn}: {how!r} left off: the views show how the parts go together. A person who wants it in words: spec 'asked_for': "
                      "{'assembly_notes': '<their initials>'} (DRAWING-RULES 40d)")
                if not n: continue
                trimmed.append(dict(note=str(src),left_off=how,kept=n))
        k,off=trim_edge_note(n)
        refused+=off
        if k: keep.append(k)
        if off and k:
            trimmed.append(dict(note=str(n),left_off=off,kept=k))
            print(f"WARNING: {pn}: from note {n!r} only {off!r} left off (edge work); kept {k!r} "
                  "(DRAWING-RULES 19)")
        elif off:
            print(f"WARNING: {pn}: note {n!r} left off: edge notes are never added on their own; modeled "
                  "chamfers are dimensioned, unmodeled edges get no note (DRAWING-RULES 19)")
    return keep,refused,trimmed

def trim_step_notes(spec):
    """the notes on install-step sheets (spec 'stage_notes' beside the balloons, each step's 'note') with their edge work
    left off: (spec entries to replace, parts refused, notes trimmed). A step's title and subtitle are its work, not a
    note, and stay as typed."""
    new={}; refused=[]; trimmed=[]
    def one(t):
        k,r,m=trim_notes(spec.get('pn',''),[t]); refused.extend(r); trimmed.extend(m)
        return k[0] if k else None
    if spec.get('stage_notes'):
        new['stage_notes']={i:k for i,k in ((i,one(t)) for i,t in spec['stage_notes'].items()) if k}
    if spec.get('stage_sheets'):
        new['stage_sheets']=[[dict(st,note=one(st['note'])) if st.get('note') else st for st in g] for g in spec['stage_sheets']]
    return new,refused,trimmed

def edge_notes(spec):
    """notes about edges or features the model may not carry are never added on their own (DRAWING-RULES 19, the owner
    2026-12-22: "never auto apply such a note ... do not annotate things that are not modeled"): the sentence or step
    of a general note that breaks, deburrs or chamfers edges is taken off and listed; the rest of that note stays.
    The one way in is spec 'break_edges', the user's own answer that the modeled chamfers are a break-all-edges
    callout; it is used only when the model has chamfers.
    Returns (notes kept, parts refused, notes trimmed [{note, left_off, kept}])."""
    import asked
    keep,refused,trimmed=trim_notes(spec.get('pn',''),spec.get('notes'),asked.wants(spec,'assembly_notes'))
    be=spec.get('break_edges')
    if be:
        if feat.chamfers(_load_solid(dict(spec)),spec.get('chamfer_max',6.0)): keep.append(str(be))
        else:
            refused.append(str(be))
            print(f"WARNING: {spec.get('pn','')}: break_edges {be!r} left off: the model has no chamfers "
                  "(DRAWING-RULES 19)")
    return keep,refused,trimmed

def make_part(spec,out_pdf,out_dxf=None,png_prefix=None):
    """Part drawing; every size prints the model's own number (DRAWING-RULES 50a). See _make_part."""
    import typed
    old_keys(spec)
    with printed_sizes(typed.load(spec),typed.added(spec),typed.shown(spec)): return _make_part(spec,out_pdf,out_dxf,png_prefix)

def aux_todo(sheets):
    """the holes in angled faces no view on these sheets sizes yet (auxview.draw's records)."""
    done=set().union(*[getattr(s,k,set()) for s in sheets for k in ('aux_done','aux_noted')]); out=[]
    for t in (t for s in sheets for t in getattr(s,'aux_todo',[])):
        if not t['ids']<=done and not any(t['ids']==q['ids'] for q in out): out.append(t)
    return out

def _make_part(spec,out_pdf,out_dxf=None,png_prefix=None):
    """Part drawing: sheet 1 (the display sheet), then one sheet per spec['extra_sheets'] entry (overrides of the spec:
    views, hide_views, view_at, section, details, dims, scale, rotate ...), then any install-step sheets (DRAWING-RULES 31),
    in one PDF with one <pdf>.checks.json. Returns sheet 1's scale."""
    scales.load(spec)      # scales a person typed, '1:12' (DRAWING-RULES 44b)
    import asked; asked_ck=asked.report(spec,build_steps=any(spec.get('stage_sheets') or []),bought_part=bought(spec.get('process')),finish=spec.get('finish'),assembly_notes=asked.wants(spec,'assembly_notes'))      # only when a person asked (DRAWING-RULES 40b, 40c, 40d)
    import bomcheck; bomcheck.check_own(spec)      # a part number and a description of its own (DRAWING-RULES 102)
    refuse_mesh_file(spec['pn'],spec['file'])      # a scan or mesh file is never a drawing's model (DRAWING-RULES 16d)
    apply_units(spec,spec['file'])   # units follow the model's STEP file, never assumed (DRAWING-RULES 43); converted only when printed
    apply_material(spec)             # the model's material, unless a person typed over it for this drawing (DRAWING-RULES 42)
    REAL_FACETS[0]=bool(spec.get('real_facets')); forget_solids()
    refuse_mesh(spec['pn'],_load_solid(dict(spec)))      # a part made of mesh triangles is not drawn or dimensioned (DRAWING-RULES 16d)
    feat.TEXT[:]=[]; lettering.rows(spec)
    if t_:=lettering.one_note(spec,_load_solid(dict(spec))): spec['notes']=list(spec.get('notes') or [])+[t_]      # one note for the depth and font of all its text (DRAWING-RULES 50d)
    projection_key(spec.get('projection'))   # third angle by default, first on request (DRAWING-RULES 46): fail early on a bad value
    slot_style(spec)                          # how slots are sized: one way a drawing, the same however the part is made (DRAWING-RULES 53a)
    for k in list((spec.get('view_modes') or {}).values())+[spec.get('view_mode')]: view_mode(k)   # DRAWING-RULES 14
    revrows,rev,revsrc=resolve_revlog(spec,spec['file'])   # model drives the letter; drawing must match
    sm=spec.get('sheet_metal')
    # before the first drawing the user says how the part is made, so the right template and tolerance block are used
    # (DRAWING-RULES 58a): asked before any sheet metal question
    proc_ck=check_process(spec,'sheet_metal' if sm else 'part',rev)
    sm=spec.get('sheet_metal')     # sheet metal part: gauge MATERIAL line, sheet tolerance block, flat pattern sheet (DRAWING-RULES 74-86)
    if sm:
        if spec.get('units') is None:
            raise UnitsUnknown(f"{spec.get('pn')}: a sheet metal drawing needs the model's units (gauge, bend table); set the "
                               "model's units or spec 'units' after checking the model (DRAWING-RULES 43)")
        import sheetmetal as _SM
        _SM.part_setup(spec)
        for w in sm.get('_flat_problem') or []: print(f"ASK: {spec['pn']}: {w}. Ask the designer for the model's flat pattern and draw again (DRAWING-RULES 86a)")
        if sm.get('_no_blank'):      # no flat pattern on this drawing, so the formed part's sheets give what it would have given (DRAWING-RULES 86a)
            print(f"NOTE: {spec['pn']}: no flat pattern is drawn, only the formed part: {sm['_no_blank']} (DRAWING-RULES 86a)")
            own=[spec]+list(spec.get('extra_sheets') or [])
            for k in ('hole_callouts','ordinates','radii'):
                if all(o.get(k,o is not spec and spec.get(k)) is False for o in own): [o.pop(k,None) for o in own]
    if spec.get('notes_edit') or spec.get('notes_add'):   # the user's typing on the generated notes (DRAWING-RULES 100)
        spec['notes']=edit_notes(list(spec.get('notes') or []),spec.pop('notes_edit',None),spec.pop('notes_add',None))
    spec['notes'],notes_refused,notes_trimmed=edge_notes(spec)
    spec['notes']=made_from_note(spec); spec['notes']=finish_note(spec)      # the finish is a note (DRAWING-RULES 43)
    st_new,r_,t_=trim_step_notes(spec); spec.update(st_new); notes_refused+=r_; notes_trimmed+=t_
    refuse_two_sets(spec)
    check_tol(spec.get('tol'),spec.get('units'))   # fail before the heavy work: a 'tol' in other units than the sheet's
    src=source_name(spec.get('source') or spec['file'])   # SOURCE box: model file name and extension only
    pkind=process_kind(spec.get('process'))   # 'printed' / 'cut' from the process note's words (MJF, PA12, plasma ...), DRAWING-RULES 58
    proc='machined' if pkind in ('cut','bent','welded') else pkind   # the part type the title block's tolerances are for (rule 58)
    extra=list(spec.get('extra_sheets') or [])
    groups=spec.get('stage_sheets') or []      # step sheets (install steps) after the part sheets: DRAWING-RULES 31
    refuse_angled(spec['pn'],angled_dims(spec,extra))   # before the heavy work
    import asm as _A0
    nst=_A0.stage_sheet_count(groups)
    blank=bool(sm) and not sm.get('_no_blank')      # a flat pattern sheet
    n=1+len(extra)+nst+blank
    cr=company_row(spec)   # whose design: locked to this PC's company and logo unless the spec names a customer (DRAWING-RULES 43)
    info=dict(title=spec['title'],pn=spec['pn'],material=spec['material'],units=spec.get('units'),source=src,rev=rev_box(spec,rev),
              revlog=revrows,company=cr['company'],logo=cr['logo'],projection=spec.get('projection'),
              drawn=spec['_drawn'],approved=spec.get('approved'),date=spec['_approval']['date'],process=proc)
    info['tol']=spec.get('tol')
    bdir=build_direction(spec)      # a 3D print's build direction, the engineer's word: two columns in the block and a mark on sheet 1 (DRAWING-RULES 58c)
    if bdir is not None and not print_keys(spec.get('process')):
        print(f"WARNING: {spec.get('pn')}: spec 'build_direction' is set but the process note names no 3D print; not shown (DRAWING-RULES 58c)"); bdir=None
    if bdir is not None and not print_columns(spec.get('process'),True): bdir=None      # MJF: one number in every direction, so no Z to mark
    spec['_build_dir']=None if info['tol'] else bdir      # the engineer's own block: nothing of ours is added to the sheet
    if not info['tol'] and pkind=='cut' and not sm:   # flat part, only cut: its cut process, by thickness (rule 58)
        bb=_load_solid(dict(spec)).bounding_box(); t_mm=min(bb.size.X,bb.size.Y,bb.size.Z)
        info['tol']=tol_block(info['units'],spec.get('process'),spec.get('material'),t_mm=t_mm)
    elif not info['tol']:
        info['tol']=tol_block(info['units'],spec.get('process'),spec.get('material'),build_dir=bdir is not None)   # by process and material (DRAWING-RULES 58)
    # a part is dimensioned the same however it is made: every hole, slot and radius, with its place, and no parentheses the
    # engineer did not type (DRAWING-RULES 50e; the owner, 2026-12-26). Only a purchased part, which nobody makes, keeps its lighter sheet
    proc='purchased' if bought(spec.get('process')) else 'machined'
    if blank:      # hole sizes and places go on the flat pattern, where the holes are made; the formed views don't repeat them (DRAWING-RULES 81)
        sm_calls=_SM.formed_callouts(spec,proc,sm,_SM.typed_sizes([spec]+extra)); sm['_told']=_SM.flat_tells(sm_calls,sm)
        _SM.cutouts_told([spec]+extra,sm)
    spec['_troughs']=open_grooves(spec,_load_solid(dict(spec)),proc)
    sheets=[]; drawn=[]; flags=[]; shown=defaultdict(list); s1=None; iso_tan=0
    labels=auxview.used_labels([spec]+extra); ord_on=bool(spec.get('ordinates',proc=='machined'))
    for i,ov in enumerate([None]+extra):
        no=i+1
        sp=spec if ov is None else _sheet_spec(spec,ov,no)
        sp['_labels']=labels; sp['_ord_on']=ord_on; sp['_posts_had']=set().union(*(s_.posts['done'] for s_ in sheets if s_.posts)); sp['_grooves_had']=set().union(*(s_.grooves['done'] for s_ in sheets))
        if i: sp['_bores_unread']=spec.get('_hole_unread')
        got=_part_sheet(sp,no,n,info,revrows if no==1 else None,proc)
        hwant={k for q in got[0].holes_far for k in q['want'][-1:]}-set(got[1]); want=sorted(hwant|({r['want'] for r in got[0].radii_far+got[0].chamfers_far+got[0].posts_far}-set(got[1])))
        if want and i==0 and not extra and not spec.get('hide_views'):      # holes, radii, chamfers or outside diameters no view here shows: the view that looks at them, on this sheet when it stays readable
            sp2=dict(sp,views=list(spec.get('views',['front','top','right']))+want); g2=_part_sheet(sp2,no,n,info,revrows,proc)
            if g2[0].views_fit and g2[2]>=.6*got[2] and hwant<=g2[0].holes_on and not g2[0].radii_far+g2[0].chamfers_far+g2[0].posts_far: got=g2; sp['_hole_flags'],sp['_hole_unread'],sp['_view_modes']=(sp2.get(k) for k in ('_hole_flags','_hole_unread','_view_modes'))
        sh,V,s,sinfo=got
        sheets.append(sh); drawn.append((sp,V)); flags+= [dict(f,sheet=no) if no>1 else f for f in sp.get('_hole_flags') or []]
        if s1 is None: s1=s; spec['_view_stats']={k:getattr(v,'stats',{}) for k,v in V.items()}
        for k in V:
            shown[k].append(no)
        if 'iso' in V: iso_tan+=len(V['iso'].tan)
        labels=labels|{v['view'] for v in getattr(sh,'aux_views',[])}
        if i==0: V1=V
    move=defaultdict(set); gone=defaultdict(set)      # a radius too small to read on its sheet: called out where the same view is larger (DRAWING-RULES 54b)
    for i,s_ in enumerate(sheets):
        for r in s_.radii_drawn:
            v=drawn[i][1][r['view']]; other=[(q[1][r['view']].scale,j) for j,q in enumerate(drawn) if j!=i and r['view'] in q[1] and (q[0].get('section') or {}).get('slot')!=r['view']]
            if r['page_r']<RADIUS_CLEAR and other and max(other)[0]>1.2*v.scale: move[max(other)[1]].add(r['key']); gone[i].add(r['key'])
    gs_=grooves.find(_load_solid(dict(spec))) if proc=='machined' and not sm else []; run_=groove_paths(spec,gs_,sheets,extra,{k:v for k,v in V1.items() if square_view(k) and k not in (spec.get('hide_views') or ()) and k!=(spec.get('section') or {}).get('slot')}) if ord_on else []
    for i in sorted({*move,*gone,*([0] if run_ else [])}):
        again=_part_sheet(dict(drawn[i][0],_radii_add=move[i],_radii_skip=gone[i],**({'_path':run_} if i==0 else {})),i+1,n,info,revrows if i==0 else None,proc)
        sheets[i]=again[0]; V1=again[1] if i==0 else V1
    def more(ov,why,rule='21c',**kw):      # one more sheet, for what found no place on the ones there are (DRAWING-RULES 21c)
        nonlocal n,labels
        sp=_sheet_spec(spec,ov,2); sp.update(_labels=labels,_ord_on=ord_on,_added=True,**kw); sp.pop('aux_at',None)
        sh,V,s_,_=_part_sheet(sp,len(sheets)+1,n+1,info,None,proc)
        def keep():
            nonlocal n,labels,flags
            extra.append(ov); sheets.append(sh); n+=1; labels=labels|{v['view'] for v in getattr(sh,'aux_views',[])}|auxview.used_labels([sp])
            for i,q in enumerate(sheets[:-1],1): recount(q,i,n)
            for k in V: shown[k].append(len(sheets))
            flags+=[dict(f,sheet=len(sheets)) for f in sp.get('_hole_flags') or []]
            print(f"NOTE: {spec['pn']}: sheet {len(sheets)} added for {why} (DRAWING-RULES {rule})")
        return sh,keep
    while True:      # auxiliary views that found no room: a sheet with just the view they are projected from
        left=set().union(*[t['ids'] for t in aux_todo(sheets) if not t['hidden']]); best=None
        if not left: break
        lean=auxview.lean_views(V1,_load_solid(dict(spec)),left,spec)
        for sc in [None]+[q for q in STD_SCALES if q<s1-1e-9][:3]:
            got=more(dict(aux_views=True,chamfers=False,hide_views=[k for k in ('front','top','right') if lean and k not in lean],**({'scale':sc} if sc else {})),'auxiliary views that had no room',_aux_only=left)
            if best is None or len(got[0].aux_done)>len(best[0].aux_done): best=got
            if left<=best[0].aux_done: break
        if not best[0].aux_done&left: break
        best[1]()
    def far_todo():      # holes along X, Y or Z called out nowhere yet, because no view on their sheet shows them (DRAWING-RULES 21d)
        done=set().union(*[s_.holes_done for s_ in sheets]); out=[]
        for q in (q for s_ in sheets for q in s_.holes_far):
            hs=[h for h in q['holes'] if h['id'] not in done]; done|={h['id'] for h in hs}
            if hs: out.append(dict(q,holes=hs))
        return out
    todo=far_todo(); want=sorted({k for q in todo for k in q['want']}); ids={h['id'] for q in todo for h in q['holes']}
    while want:      # the views that look at them, on a sheet of their own
        up=[k for k in ('front','top','right') if k=='front' or k in want or (k=='right' and 'back' in want)]      # the back view lines up beyond the right one
        got=more(dict(views=['front','top','right']+[k for k in want if k not in up],hide_views=[k for k in ('top','right') if k not in up],hole_callouts=True,
                      max_hole_groups=99,min_hole=0,ordinates=ord_on,chamfers=False,radii=False),'holes the views on sheet 1 do not show','21d',_far_only=ids)
        used=sorted(got[0].holes_on&set(want))
        if used==want: got[1](); todo=far_todo(); break
        want=used      # leave off the views that show none of them after all
    rfar={r['key']:r for s_ in sheets for r in s_.radii_far}; cfar={r['key']:r for s_ in sheets for r in s_.chamfers_far}
    pdone=set().union(*(s_.posts['done'] for s_ in sheets if s_.posts)); pfar={(r['key'],r['want']):r for s_ in sheets for r in s_.posts_far if s_.posts and any((r['key'],p_) not in pdone for p_ in s_.posts['all'][r['key']][1])}
    if rfar or cfar or pfar:      # radii and chamfers only the view from the other side shows, when sheet 1 had no room for it (rule 54)
        rw=sorted({r['want'] for r in [*rfar.values(),*cfar.values(),*pfar.values()]}); up=[k for k in ('front','top','right') if k=='front' or k in rw or (k=='right' and 'back' in rw)]; got=None
        try: got=more(dict(views=['front','top','right']+[k for k in rw if k not in up],hide_views=[k for k in ('top','right') if k not in up],hole_callouts=True,
                           ordinates=bool(pfar) and ord_on,chamfers=bool(cfar),radii=bool(rfar)),'radii, chamfers and outside diameters the views on sheet 1 do not show','54',_far_only=set(),_posts_only=set(pfar),_radii_only=set(rfar),_chamfers_only=set(cfar))
        except RuntimeError as e: warned('54',f"no view for the radii, chamfers and outside diameters sheet 1 does not show: {e}",spec['pn'])
        ok=lambda q,on:not q or (got and {r['want'] for r in q.values()}<=on)
        if got and ok(rfar,got[0].radii_on) and ok(cfar,got[0].chamfers_on) and not got[0].posts_far: got[1]()
        else:      # no room for the view anywhere: listed, so a person gives them one
            sheets[0].radii_not_shown+=[dict(view=OPPOSITE[r['want']],radius=r['radius'],count=r['count']) for r in rfar.values()]
            import draftcheck
            sheets[0].drafting_warnings+=draftcheck.hidden_chamfers([(OPPOSITE[r['want']],r['text'],r['count']) for r in cfar.values()])
    todo=[dict(q,holes=hs) for q in todo for hs in auxview.one_cut(q['holes'])]      # a section counts the holes it cuts through, and no others
    cuts=[dict(text=(f"{len(q['holes'])}X " if len(q['holes'])>1 and not _re.match(r'\d+X ',q['text']) else '')+q['text'],frame=auxview.straight(q['holes'][0]),hole=q['holes'][0],holes=q['holes'],ids=set(),
               far={h['id'] for h in q['holes']}) for q in todo]
    for t in aux_todo(sheets)+cuts:      # no view can look straight at them: a section along the hole
        ov=auxview.section_sheet(t,next(c for c in auxview.LETTERS if c not in labels))
        if ov is None: continue
        if 'far' in t: ov['ordinates']=ord_on      # the section places its holes, as sheet 1 places its own
        try: sh,keep=more(ov,*(('a section along a hole no view shows','21d') if 'far' in t else ('a section along a hole in an angled face',)))
        except RuntimeError as e: warned('21d',f"no section along the hole {t['text'].splitlines()[0]}: {e}",spec['pn']); continue
        if 'far' in t:
            sh.holes_done|=t['far']; keep()
            spec.setdefault('_section_holes',[]).extend((h['axis'],auxview.mid(h),t['text'].split('\n')[0]) for h in t['holes'])      # it places them too (sizes_missing)
        elif sh.aux_noted: sh.aux_noted|=t['ids']; keep()
    # a diameter whose circle no view shows, a neck between two lands or a groove in a bore: a section along it (DRAWING-RULES 49a)
    had=lambda:set().union(*(s_.posts['done'] for s_ in sheets if s_.posts)); ghad=lambda:set().union(*(s_.grooves['done'] for s_ in sheets)); tried=set()
    if sheets[0].posts:
        solid_=_load_solid(dict(spec)); slots_=(('front','top'),('right','front'),('top','front'))
        for _ in range(6):
            lost=[q for q in sheets[0].posts['hidden'] if not any(w_==posts._id(q) and k_==(q['axis'],round(q['r'],3)) for k_,w_ in had())]+[q for k_,qq in posts.grooves(solid_,spec.get('_hole_unread')).items() if k_ not in ghad() for q in qq]
            lost=[q for q in lost if (q['axis'],round(q['r'],3),posts._id(q)) not in tried]
            if not lost: break
            tried|={(q['axis'],round(q['r'],3),posts._id(q)) for q in lost[:1]}
            ov=next(iter(posts.section_sheets(solid_,lost[:1],labels,auxview.LETTERS,slots_)),None)
            if ov is None: continue
            try: sh,keep=more(dict(ov,ordinates=ord_on),'a section along a diameter no view shows as a circle','49a',_profile=True,_posts_had=had(),_grooves_had=ghad(),_bores_unread=spec.get('_hole_unread'))
            except RuntimeError as e: warned('49a',f"no section along the ⌀{dlen(2*lost[0]['r'])} no view shows as a circle: {e}",spec['pn']); continue
            if sh.grooves['done'] or (sh.posts and sh.posts['done']): keep()
        gone={w_ for _,w_ in ghad()}      # a section gives them now
        for s_ in sheets: s_.drafting_warnings=[w_ for w_ in s_.drafting_warnings if not (w_.get('problem')=='hole_step_not_called_out' and _re.sub(r'^\d+X ','',str(w_.get('dim'))) in gone)]
    # round-bottom grooves no view shows from their end: placed on sheet 1, or in a view from their own side; the radius in a section (54c)
    far=sheets[0].troughs_far; want=sorted({k for g in far for k in troughs.facing_view(g)})
    if far and want:
        up=[k for k in ('front','top','right') if k=='front' or k in want or (k=='right' and 'back' in want)]
        try: got=more(dict(views=['front','top','right']+[k for k in want if k not in up],hide_views=[k for k in ('top','right') if k not in up],ordinates=ord_on,chamfers=False,aux_views=False),
                      'grooves the views on sheet 1 do not face','54c',_far_only=set(),_troughs_only={g['id'] for g in far},_troughs=far)
        except RuntimeError as e: warned('54c',f"no view for the grooves sheet 1 does not face: {e}",spec['pn'])
        else:
            if got[0].troughs_placed: got[1]()
    done_=defaultdict(int)
    for ax_,t_,gs in troughs.cuts(spec.get('_troughs') or []):
        free=[c for c in auxview.LETTERS if c not in labels]; ov=troughs.sheet(ax_,t_,gs,free[0]); slot_=ov['section']['slot']; given=[q for s_ in sheets for q in s_.size_cover['XYZ'[int(np.argmax(np.abs(gs[0]['open'])))]]]
        k_=int(np.argmax(np.abs(gs[0]['open']))); low=[g for g in gs if abs(abs(g['open'][k_])-1)<1e-3 and not any(abs(float(g['base'][k_])-q)<=.03 for q in given)]      # how deep its centre lies, when that is not the face itself
        if low: ov.update(ordinates=ord_on,ord_at=[(slot_,0 if abs(basis(*dwg.VIEWDIR[slot_])[1][k_])>.5 else 1,tuple(float(x) for x in g['base']+t_*g['d'])) for g in low])
        said_=troughs.callouts(gs,t_)
        try:
            got=more(ov,'a section across a round-bottom groove','54c',_trough_cut=said_); sc_=got[0].anch['view'][slot_].scale
            small=troughs.small_groups(said_,sc_); little={round(q[0][0]['r'],3) for q in small}
            if small and len(small)<len(free):
                ov=dict(ov,details=[troughs.detail(ax_,q,free[1+i],got[0].anch['view'][slot_].bbox(),i) for i,q in enumerate(small)])
                try: got=more(ov,'a section across a round-bottom groove','54c',_trough_cut={r:q for r,q in said_.items() if r not in little})
                except RuntimeError as e: warned('54c',f"no room to enlarge the groove's radius: {e}",spec['pn'])
        except RuntimeError as e: warned('54c',f"no section across the round-bottom groove: {e}",spec['pn']); continue
        got[1]()
        for g in gs: done_[g['id']]+=1
    cut_={g['id'] for g in spec.get('_troughs') or [] if done_[g['id']]>=len(g['runs'])}
    for q_,ids_ in sheets[0].radii_hidden: q_['count']-=len(cut_&set(ids_))
    sheets[0].radii_not_shown=[q_ for q_ in sheets[0].radii_not_shown if q_['count']>0]
    if gs_: groove_sections(spec,_load_solid(dict(spec)),gs_,sheets,extra,more,lambda:labels,ord_on)
    # two blind holes bottom to bottom: a section shows both and a detail the wall between them, only when the engineer asks for it (spec
    # 'wall_section'); nothing here judges how thin a wall is (DRAWING-RULES 21e; the owner, 2026-12-28: "It's up to the engineer")
    pairs=feat.facing(feat.analyze(_load_solid(dict(spec)))[0]) if spec.get('wall_section') and spec.get('hole_callouts',True) and not sm else []
    if spec.get('wall_section') and not pairs: warned('21e',"'wall_section' is set, but the part has no two blind holes drilled toward each other on one line: no section is added",spec['pn'])
    for a_,b_,gap,p_ in pairs:
        ov=auxview.wall_sheet(a_,b_,gap,p_,labels)
        if ov is None: continue
        try: sh,keep=more(ov,'a section and its detail at the wall between two holes','21e')
        except RuntimeError as e: warned('21e',f"no section at the wall between two holes: {e}",spec['pn']); continue
        keep(); spec.setdefault('_wall_sections',[]).append(dict(axis=a_['axis'],wall_mm=round(gap,3),section=ov['section']['label'],detail=ov['details'][0]['label'],sheet=len(sheets)))
    for q in far_todo(): spec.setdefault('_holes_hidden',[]).append((VIEW_FOR_AXIS[q['axis']],q['text'].split('\n')[0],len(q['holes'])))
    spec['_revlog_src']=revsrc
    if extra: spec['_hole_flags']=flags
    sm_ck=None
    if sm and not blank: sm_ck=dict(gauge=sm['_g']['name'],material=sm['_g']['material'],cut=sm['cut'],thickness_in=round(sm['_g']['t'],4),stock=sm['_stock'],unfold=sm['_unfold'],flat_not_the_models=sm.get('_flat_problem') or [])
    if blank:   # the FLAT PATTERN sheet right after the part sheets (DRAWING-RULES 80-86)
        g=sm['_g']; flat=_SM.load_flat(sm); bends=list(sm.get('bends') or [])
        fsh=Sheet(); no=1+len(extra)+1
        res=_SM.flat_pattern_sheet(fsh,flat,bends,g,sm['_r'],dict(info,scale=scale_str(s1),revlog=None,_s1=s1),no,n,sm,info['units'],
                                   formed=[i for i,s_ in enumerate(sheets,1) if s_.leaders or any(it[0]=='pl' and it[2]=='dim' for it in s_.items)],
                                   top_sheet=(shown.get('top') or [1])[0],
                                   callouts=sm_calls,
                                   callout_sheet=next((i for i,s_ in enumerate([spec]+[_sheet_spec(spec,o,1) for o in extra],1) if s_.get('hole_callouts',True)),1))
        sheets.append(fsh); res.pop('view',None)
        of=res.get('other_face')      # what is cut from the blank's other face: a view of that face, here or on another sheet (DRAWING-RULES 81b)
        if of and of['sheet']!=no:
            draw=of.pop('draw'); k=of['sheet']
            if k!='own' and not 1<=k<=len(sheets): warned('81b',f"sheet_metal 'other_face_sheet': there is no sheet {k}, so the view of the blank's other face goes on a sheet of its own",spec['pn']); k='own'
            if k=='own':
                n+=1; osh=Sheet(); frame(osh,dict(info,scale=res['flat_scale'],revlog=None),no+1,n)
                for i,q in enumerate(sheets,1): recount(q,i,n)
                of.update(draw(osh,of['at']),sheet=no+1,own=True)
                notes_block(osh,14,64,[f"THIS VIEW SIZES ONLY WHAT IS CUT FROM THIS FACE. ALL OTHER SIZES: SHEET {no}."],h=2.3,width=128); sheets.append(osh)
            else: of.update(draw(sheets[k-1],of['at'],scale_label=True),sheet=k)      # the engineer's sheet: its own scale goes on the view's label (DRAWING-RULES 44a)
        sm_ck=dict(res,gauge=g['name'],material=g['material'],not_a_gauge=bool(g.get('nonstandard')),cut=sm['cut'],
                   stock_notes=sm.get('_stock_notes',[]),radius_not_read=sm.get('_radius_unread',[]),thickness_in=round(g['t'],4),tol_in=g['tol'] if g['stock_tol'] else None,material_words=g['words'],material_spec=g['spec'] or None,
                   inside_radius_in=None if sm['_r'] is None else round(sm['_r']/25.4,3),k=g['k'],k_from=g.get('k_from') or ('engineer' if g['k_given'] else 'assumed'),k_table=g.get('k_table'),k_not_looked_for=sm.get('_k_problem') or [],flat_not_the_models=sm.get('_flat_problem') or [],
                   stock=sm['_stock'],bar_mm=[round(g['t_mm'],3),round(g['width_mm'],3)] if g.get('bar') else None)
        sm_ck['unfold']=uf=sm['_unfold']      # where the blank came from, and what the model says about it (DRAWING-RULES 86a)
        for w in uf['warnings']: print(f"WARNING: {spec['pn']}: unfolding the model: {w} (DRAWING-RULES 86a)")
        if uf.get('not_used'): print(f"NOTE: {spec['pn']}: the supplied flat pattern is not the model's ({'; '.join(uf['not_used'])}), so the sheet shows the blank unfolded from the model (DRAWING-RULES 86a)")
        for w in sm_ck['holes_see_sheet']: print(f"WARNING: {spec['pn']}: flat pattern: the callouts of the {w} holes could not be told apart, so it points to the formed part's sheet: say which is which in sheet_metal 'flat_notes_add' (DRAWING-RULES 81)")
        for w in sm_ck['cutouts_not_sized']: print(f"WARNING: {spec['pn']}: flat pattern: a cutout {w} has a curved side that is no arc, so its sizes don't fully give its shape: the note on it points to the 3D model (DRAWING-RULES 81a)")
        for w in sm_ck['pockets_not_sized']: print(f"WARNING: {spec['pn']}: flat pattern: the blind hole or pocket {w} has no flat floor, so its depth is not printed (DRAWING-RULES 81b)")
        for w in sm_ck['stock_notes']: print(f"NOTE: {spec['pn']}: {w} (DRAWING-RULES 75)")
        for w in sm_ck['radius_not_read']: print(f"WARNING: {spec['pn']}: {w} (DRAWING-RULES 78)")
    log=None
    if groups:
        import asm as _A, balloonlayout as _BL, explode as _EX
        import threads as _TH
        import boards as _BD
        stg,bds=_BD.swapped(spec,'stage_items'); _BD.say(spec['pn'],bds)      # circuit boards on install steps too (DRAWING-RULES 16f)
        stg,_,stg_left=_TH.swapped(stg,('stage_items',)); groups=stg['stage_sheets']      # modeled threads on install steps too (DRAWING-RULES 16b)
        exp=_EX.check(stg['stage_items'],_EX.views(dict(stage_sheets=groups)))   # DRAWING-RULES 25a
        log=_A.BalloonLog()
        info_s=dict(info,scale=scale_str(s1))
        _A.add_stage_sheets(sheets,stg['stage_items'],groups,stg.get('stage_context',[]),info_s,n,log,
                            iso=spec.get('iso','iso'),notes=spec.get('stage_notes'),scale=spec.get('step_scale'),lay=_BL.load(spec.get('balloon_layout'))['steps'])
    import noteflags as _NF
    nf=_NF.apply(spec,sheets)          # numbered note flags, before the triangles so those keep clear (DRAWING-RULES 101)
    import revmarks as _RM
    rm=_RM.apply(spec,sheets,rev,revsrc if revsrc and os.path.isfile(str(revsrc)) else None)
    rm.update(_RM.check(spec,rev,rm,revsrc if revsrc and os.path.isfile(str(revsrc)) else None))
    # nothing may touch the title block, tolerance block, rev log or border, and nothing runs off the frame, on every sheet of
    # every drawing (DRAWING-RULES 13a)
    lay=[p for i,s_ in enumerate(sheets) for p in layout_problems(s_,i+1)]
    tsc=typed_scales(sheets,lay)
    dsc=[dict(r,sheet=i+1) for i,s_ in enumerate(sheets) for r in getattr(s_,'detail_scale_changed',[])]
    htp=[dict(r,sheet=i+1) for i,s_ in enumerate(sheets) for r in getattr(s_,'htable_problems',[])]
    ucd=[dict(r,sheet=i+1) for i,s_ in enumerate(sheets) for r in getattr(s_,'unclear_dims',[])]
    dcx=[dict(r,sheet=i+1) for i,s_ in enumerate(sheets) for r in getattr(s_,'dim_crossings',[])]   # DRAWING-RULES 62
    per=lambda a:[dict(r,sheet=i+1) for i,s_ in enumerate(sheets) for r in getattr(s_,a,[])]
    szm=_SM.bent_missing(spec,_load_solid(dict(spec)),sheets) if sm else sizes_missing(spec,_load_solid(dict(spec)),sheets) if getattr(sheets[0],'size_ord',False) else []
    import draftcheck
    said_r=typed_radii(spec); rns=[r for r in per('radii_not_shown') if float(r['radius']) not in said_r]; left=szm+rns      # one typed on the drawing is given
    by_model=draftcheck.model_gives_rest(spec)      # the busy part's note (DRAWING-RULES 64): what is not printed is counted, never an open item
    if by_model: left=[q for q in left if not q.get('called_out')]      # a hole the drawing calls out and never places stays open
    if by_model and left: print(f"NOTE: {spec['pn']}: {len(left)-len(rns)} size(s) and {len(rns)} radius callout(s) are left to the 3D model, as the note says (DRAWING-RULES 64)")
    edge_ck=dict(notes_refused=notes_refused,notes_trimmed=notes_trimmed,not_printed=(left if by_model else [])+radii_left_out(spec,sheets[:1+len(extra)]),radii_not_shown=[] if by_model else rns,radius_leaders_over_part=per('radius_leaders_over_part'),chamfers=per('chamfers'),faceted_edges=per('faceted_edges'),aux_views=per('aux_views'),
                 dims_made_ordinate=per('converted_dims'),typed_hidden_warnings=per('typed_hidden'),sizes_missing=szm if not by_model else [q for q in szm if q.get('called_out')],
                 **size_checks(sheets,info.get('tol')))
    try: dfw=draftcheck.drawing(spec,_load_solid(dict(spec)),sheets[:1+len(extra)],left)
    except Exception as e: print(f"WARNING: {spec['pn']}: drafting check failed: {e!r}"); dfw=[draftcheck.failed(e)]
    npart=1+len(extra)+blank+bool(sm_ck and (sm_ck.get('other_face') or {}).get('own'))   # part sheets, the flat pattern and its other face; install-step sheets name other parts on purpose
    nw=naming_problems(sheets[:npart],naming_words(spec))   # DRAWING-RULES 105-106: a warning, never a fail
    check_typed(spec['pn'],sheets)      # a typed size that is not the model's: no drawing (DRAWING-RULES 50c)
    render(sheets,out_pdf,out_dxf,png_prefix)
    extra_ck=dict(process_kind='purchased' if bought(spec.get('process')) else pkind,die_notes_missing=die_notes_missing(spec.get('process'),spec.get('notes')),build_direction=dict(axis=str(spec.get('build_direction')).strip().upper(),view=getattr(sheets[0],'build_mark',None)) if spec.get('_build_dir') is not None else None,**proc_ck,tangent_lines_trimetric=iso_tan,layout_overlaps=lay,detail_scale_changed=dsc,**tsc,
                  htable_problems=htp,htable_tags_off=per('htable_tags_off'),details_empty=per('details_empty'),htable_tags_moved=per('htable_tags_moved'),naming_warnings=nw,unclear_dims=ucd,dim_crossings=dcx,drafting_warnings=dfw,**edge_ck,**rm,**nf)
    extra_ck.update(gate.from_spec(spec,'part',len(sheets))); extra_ck['model']=gate.model_print(_load_solid(dict(spec),as_filed=True),spec['file'])
    extra_ck.update(company_row=cr['report'],sheets=len(sheets),units_source=spec.get('_units_src'),units_warnings=spec.get('_units_warn') or [],
                    material_from=spec.get('_material_src'),model_material=spec.get('_model_material') or None,material_notes=spec.get('_material_notes') or [],
                    projection=projection_key(spec.get('projection')),view_modes=spec.get('_view_modes',{}))
    own=_load_solid(spec1:=dict(spec)); thread_bores(own,spec1)
    texts=[dict(t,sheet=i+1) for i,q in enumerate(sheets) for t in getattr(q,'texts',[])]; extra_ck.update(engraved_text=texts,engraved_text_problems=text_problems(spec,texts))
    import threads as _TH
    extra_ck.update(asked_ck); extra_ck.update(threads=[t.row() for t in _TH.of(own)],thread_warnings=spec1['_threads_left']+(stg_left if groups else []),mesh_body_warnings=mesh_warnings(spec['pn'],[('this part',[own])]),
                    view_follow_warnings=[w for i,o in enumerate([None]+extra) for w in view_follow_warnings(spec if o is None else _sheet_spec(spec,o,i+1),i+1) if o is None or 'view_modes' in o])
    if sm_ck is not None: extra_ck['sheet_metal']=sm_ck
    rep={k:v for k,v in shown.items() if len(v)>1}
    if rep:
        extra_ck['repeated_views']=rep    # allowed only for room or to carry a section / detail (DRAWING-RULES 45)
        print(f"NOTE: {spec['pn']}: views on more than one sheet {rep}: only for a section, detail or room (DRAWING-RULES 45)")
    if spec.get('_hole_flags'): extra_ck['hole_flags']=spec['_hole_flags']
    if spec.get('_wall_sections'): extra_ck['wall_sections']=spec['_wall_sections']      # the engineer asked: each pair got a section and a detail (DRAWING-RULES 21e)
    if log is not None:
        want=[it['item'] for it in spec['stage_items'] if it.get('shapes') and not it.get('no_balloon')]
        extra_ck['not_ballooned']=[i for i in want if i not in log.ballooned]
        import steps as _ST
        extra_ck.update(_EX.report(spec['pn'],exp))
        extra_ck.update(circuit_boards=bds,**_ST.report(spec['pn'],groups,spec.get('stage_items')))      # each step against what earlier steps fitted (DRAWING-RULES 31a)
    notes=list(spec.get('notes',[]))
    import revcompare as _RC
    extra_ck.update(_RC.report(out_pdf,spec,rev,info.get('tol'),extra_ck.get('added_tolerances'),notes,revlog=revsrc if revsrc and os.path.isfile(str(revsrc)) else None))
    spec['_checks']=write_checks(out_pdf,spec['pn'],log,notes,info.get('tol'),extra_ck)
    if lay:
        raise LayoutOverlap(f"{spec['pn']}: {len(lay)} item(s) touch the title block, tolerance block, rev log or border "
                            f"(first: {lay[0]}); see {os.path.splitext(out_pdf)[0]}.checks.json 'layout_overlaps'"+scales.hint(tsc))
    if log is not None: _EX.raise_if_problems(spec['pn'],spec['_checks']); _ST.raise_if_problems(spec['pn'],spec['_checks'])
    _NF.raise_if_problems(spec['pn'],nf)
    _RM.raise_if_problems(spec['pn'],spec['_checks'])
    _RC.raise_if_problems(spec['pn'],spec['_checks'])
    return s1

def _dim_records(dims,kind):
    """records for the clear-view check straight from the spec's dims (points and names, no drawn lines): used when a
    project swaps in its own ords / htable / angs that do not take rec (st185's part_sheets did, 2026-12-22)."""
    out=[]
    for d in dims:
        if not d or d[0]!=kind: continue
        if kind=='ord':
            _,vn,axis,side,origin,items=d[:6]; o=d[6] if len(d)>6 else {}
            out+=[dict(kind='ord',view=vn,name=n,value='',points=[p],axis=axis,origin=False,opts=o) for p,n in items]
        elif kind=='htable':
            o=d[4] if len(d)>4 else {}
            import partdims; sz=partdims.size_map(o)[0]; out+=[dict(kind='htable',view=d[1],name=str(r[0]),value=str(r[0]),points=[r[1]],opts=o,size=partdims.row_size(r,sz)) for r in d[3]]
        elif kind=='ang':
            o=d[5] if len(d)>5 else {}
            out.append(dict(kind='ang',view=d[1],name=o.get('text',''),value=o.get('text',''),points=[d[2]],opts=o))
    return out

def _with_rec(fn,sh,V,dims,recs):
    """call partdims.ords / htable / angs with rec=recs; a stand-in that has no rec is called as before and its dims
    are recorded from the spec."""
    import inspect
    try: takes='rec' in inspect.signature(fn).parameters
    except (TypeError,ValueError): takes=False
    if takes: return fn(sh,V,dims,rec=recs)
    recs+=_dim_records(dims,{'ords':'ord','htable':'htable','htable_sized':'htable','angs':'ang'}.get(fn.__name__,fn.__name__))
    return fn(sh,V,dims)

_TABLE_DEPTH=_re.compile(r'(?:↧|\bDEPTH)\s*(\d*\.?\d+)|(\d*\.?\d+)\s*(?:DEEP|DP)\b',_re.I)

def table_cover(rows,steps,tol=0.03):
    """{axis: [positions]} that the SIZE column of a hole table gives (DRAWING-RULES 50b, 52): two flat faces the same distance
    either side of the row's point, as far apart as a number in its size (a hex across its flats, a cut-out's width), and the floor
    under the point at the depth it names. rows: [(point, axis the table's view looks along, size text)]; steps: feat.steps."""
    out=defaultdict(list); k_in=MM_PER_IN if dwg.UNITS=='in' else 1.0
    box=[(s['axis'],s['coord'],f.min,f.max) for s in steps for f in [s['face'].bounding_box()]]
    for p,look,text in rows:
        deep=[float(a or b)*k_in for a,b in _TABLE_DEPTH.findall(text)]; wide=[float(q)*k_in for q in _re.findall(r'\d*\.?\d+',_TABLE_DEPTH.sub(' ',text))]
        p=dict(zip('XYZ',(float(q) for q in p)))
        def by(a):      # the faces square to a that stand beside (or under) the row's point
            return [c for a_,c,l,h in box if a_==a and all(getattr(l,k)-tol<=p[k]<=getattr(h,k)+tol for k in 'XYZ' if k!=a and not (k==look and a!=look))]
        for a in 'XYZ':
            cs=by(a)
            if a==look:
                tops=[c for a_,c,_,_ in box if a_==a]+[p[a]]
                out[a]+=[c for c in cs for d in deep if any(abs(abs(t-c)-d)<=tol for t in tops)]
            else: out[a]+=[c for c in cs if any(abs(2*abs(c-p[a])-w)<=tol for w in wide) and any(abs(c+q-2*p[a])<=tol for q in cs)]
    return out

_WIDE=_re.compile(r'(\d*\.?\d+)\s*WIDE\b|\bWIDTH\s*(\d*\.?\d+)|(\d*\.?\d+)\s*A/F',_re.I)

def note_cover(rows,steps,cover,tol=0.03):
    """{axis: [positions]} that a typed callout gives (DRAWING-RULES 50b): the two sides of the groove or slot its leader points into, as
    far apart as its width (`3.4 WIDE`), when a dimension places a side or the middle; and its floor at the depth it names. rows: [(point, text)]."""
    out=defaultdict(list); k_in=MM_PER_IN if dwg.UNITS=='in' else 1.0
    box=[(s['axis'],s['coord'],f.min,f.max) for s in steps for f in [s['face'].bounding_box()]]
    placed={a:list(q) for a,q in cover.items()}
    for p,_ in rows:      # the callout's own point is where it points, no place
        for a,c in zip('XYZ',p):
            if float(c) in placed.get(a,[]): placed[a].remove(float(c))
    for p,text in rows:
        wide=[float(next(filter(None,m)))*k_in for m in _WIDE.findall(text)]; deep=[float(a or b)*k_in for a,b in _TABLE_DEPTH.findall(text)]
        p=dict(zip('XYZ',(float(q) for q in p)))
        for a in 'XYZ':
            cs=sorted({round(c,4) for a_,c,l,h in box if a_==a and all(getattr(l,k)-tol<=p[k]<=getattr(h,k)+tol for k in 'XYZ' if k!=a)})
            out[a]+=[c for c in cs if c==min(cs,key=lambda q:abs(q-p[a])) or any(lo-tol<=p[a]<=hi+tol for lo,hi in zip(cs,cs[1:]) if c in (lo,hi)) if any(abs(abs(t-c)-d)<=tol for d in deep for a_,t,_,_ in box if a_==a)]
            for lo,hi in zip(cs,cs[1:]):      # the two sides the point lies between, or on one of them
                if not lo-tol<=p[a]<=hi+tol: continue
                if any(abs(hi-lo-w)<=tol for w in wide) and any(abs(q-c)<=tol for q in placed.get(a,[]) for c in (lo,hi,(lo+hi)/2)): out[a]+=[lo,hi]
    return out

def sizes_missing(spec,solid,sheets,tol=0.03):
    """model face positions no dimension gives, on a drawing dimensioned with ordinates (DRAWING-RULES 50b): a step like
    a base plate's top face that is drawn but has no ordinate line. One entry per axis and position, with its distance
    from the 0,0 side. The build goes on; each is an open item until it is given (gate.py). A size may be given by a note, a detail or a referenced standard, so the
    spec can list `sizes_ok: [('Z', 12.0), ...]` (mm) or turn the check off with `sizes_check: False`."""
    if spec.get('sizes_check',True) is False: return []
    cover=defaultdict(list)
    for s_ in sheets:
        for k,vals in getattr(s_,'size_cover',{}).items(): cover[k]+=vals
    if not cover: return []            # no ordinates on this drawing: the check is for ordinate drawings
    ok=[(str(a).upper(),float(c)) for a,c in spec.get('sizes_ok',[])]
    bb=solid.bounding_box(); lo=dict(X=bb.min.X,Y=bb.min.Y,Z=bb.min.Z); hi=dict(X=bb.max.X,Y=bb.max.Y,Z=bb.max.Z)
    steps=feat.steps(solid)
    for a,q in table_cover([r for s_ in sheets for r in getattr(s_,'table_sizes',[])],steps).items(): cover[a]+=q
    for a,q in note_cover([r for s_ in sheets for r in getattr(s_,'note_sizes',[])],steps,cover).items(): cover[a]+=q
    radii=feat.analyze(solid)[1]; given={a:list(q) for a,q in cover.items()}
    for r in radii:      # the sides of a slot or a U cut: its centre line and its radius give them (DRAWING-RULES 65)
        if r['concave'] and r['span']>=math.radians(150):
            for a in 'XYZ':
                c=float(r['base']['XYZ'.index(a)])
                if a!=r['axis'] and any(abs(c-q)<=tol for q in given.get(a,[])): cover[a]+=[c+k*q for q in r['segs'] for k in (-1,1)]      # every step of a slot in a slot
    out=[];seen=set()
    for st in sorted(steps,key=lambda t:(t['axis'],t['coord'])):
        a,c=st['axis'],st['coord']; key=(a,round(c,2))
        if key in seen: continue
        seen.add(key)
        if any(abs(c-q)<=tol for q in cover.get(a,[])): continue
        if any(a==oa and abs(c-oc)<=tol for oa,oc in ok): continue
        if spec.get('overall',True) is False and (abs(c-lo[a])<=tol or abs(c-hi[a])<=tol): continue
        out.append(dict(axis=a,position_mm=round(c,3),from_low_side=dlen(c-lo[a]),
                        text=f"face at {a} = {dlen(c-lo[a])} from the low side has no dimension"))
    for r in feat.open_bores(radii):
        for a in 'XYZ':
            c=float(r['base']['XYZ'.index(a)])
            if a==r['axis'] or any(abs(c-q)<=tol for q in cover.get(a,[])) or any(a==oa and abs(c-oc)<=tol for oa,oc in ok): continue
            out.append(dict(axis=a,position_mm=round(c,3),from_low_side=dlen(c-lo[a]),
                            text=f"centre of the R{dlen(min(r['segs']),kind='radius')} open bore at {a} = {dlen(c-lo[a])} from the low side has no dimension"))
    for a,p,t in spec.get('_section_holes') or []:      # a hole only a section shows: the section sheet says where it is (DRAWING-RULES 21d)
        for k in 'XYZ':
            c=float(p['XYZ'.index(k)])
            if k==a or any(abs(c-q)<=tol for q in cover.get(k,[])) or any(k==oa and abs(c-oc)<=tol for oa,oc in ok): continue
            out.append(dict(axis=k,position_mm=round(c,3),from_low_side=dlen(c-lo[k]),called_out=True,
                            text=f"centre of the hole {t} at {k} = {dlen(c-lo[k])} from the low side has no dimension"))
    out+=posts.missing(spec,sheets)
    import draftcheck
    for r in out if not draftcheck.model_gives_rest(spec) else [q for q in out if q.get('called_out')]:
        print(f"WARNING: {spec.get('pn')}: {r['text']} (DRAWING-RULES 50b)")
    return out

def typed_radii(spec):
    """the radii a person typed on this drawing: {1.3, 5.0}, in its units. An engine callout is not one: an equal radius that shows says
    nothing about one that does not."""
    said=_words([[q.get(k) for k in ('dims','notes','details')] for q in [spec]+list(spec.get('extra_sheets') or [])])
    return {float(m) for t in said for m in _re.findall(r'(?<![A-Z\d])R\s?(\d*\.?\d+)',t)}

def groove_noted(spec,extra,g):
    """the words of the notes the engineer typed on this groove."""
    out=[]
    for d in (d for o in [spec]+extra for d in o.get('dims') or [] if d and d[0]=='note' and np.shape(d[2])==(3,)):
        w=np.asarray(d[2],float)-g['p']; w=w if g['ring'] else w-(w@g['d'])*g['d']
        if np.linalg.norm(w)<=math.hypot(g['width'],g['depth'])+.05: out.append(str(d[3]))
    return out

def groove_paths(spec,gs,sheets,extra,views):
    """[(view, 0 across or 1 up, point)]: where the straight grooves these views look into run, as far as neither that view nor a size
    somebody typed gives it (DRAWING-RULES 54d; the owner, 2027-01-02: "Their full path is dimensioned on the view that shows it normal to
    the screen")."""
    import contextlib, io
    solid=_load_solid(dict(spec)); bb=solid.bounding_box(); box=[np.array(tuple(q)) for q in (bb.min,bb.max)]; out=[]; miss=None
    chs=[c for c in feat.chamfers(solid,spec.get('chamfer_max',6.0)) if (q:=[t for t in sheets[0].chamfers if t['view']==VIEW_FOR_AXIS[c['axis']]]) and all(t.get('shown',True) and not t.get('not_shown') for t in q)]
    for g in gs:      # the sides of a V called out by length and angle in the end view: only its place is left
        if g['kind']=='V' and sum(c['axis']==g['axis'] and abs(np.linalg.norm((w:=np.array(tuple(c['face'].center()))-g['p'])-(w@g['d'])*g['d'])-math.hypot(g['width']/2,g['depth'])/2)<.02 for c in chs)==2: g['told']=True
        if (vn:=grooves.face(g,views)) is None: continue
        v=views[vn]; note=groove_noted(spec,extra,g); wide=[float(next(filter(None,m)))*(MM_PER_IN if dwg.UNITS=='in' else 1.0) for t in note for m in _WIDE.findall(t)]; once=False
        if note and miss is None:
            with contextlib.redirect_stdout(io.StringIO()): miss=[('XYZ'.index(q['axis']),q['position_mm']) for q in sizes_missing(spec,solid,sheets)]
        for k,q,end in sorted(grooves.path(g,v,box),key=lambda o:tuple(np.round(o[1],3))):
            if k=='circle':      # a ring in a face with a round or a V bottom: the diameter it runs on
                R=float(np.linalg.norm(q-g['base']-((q-g['base'])@g['d'])*g['d'])); w_='⌀'+dlen(2*R,kind='diameter')
                if not note and not any(w_ in str(t) for s_ in sheets for _,t in s_.note_sizes) and not any(o[1]=='circle' and abs(o[3]-R)<.005 for o in out): out.append((vn,k,tuple(float(x) for x in g['base']+(q@g['d'])*g['d']),R,bool(g['arc'])))
                continue
            a=int(np.argmax(np.abs((v.r,v.u)[k]))); c=float(q[a]); had=[x for s_ in sheets for x in s_.typed_cover.get('XYZ'[a],[])+s_.view_cover[vn]['XYZ'[a]]]
            if any(abs(c-x)<=.03 for x in had) or (note and not any(a==b and abs(c-x)<=.03 for b,x in miss)): continue
            if wide and not end and (once or not any(abs(w_-g['width'])<=.03 for w_ in wide)): continue      # the note gives the width: one side places it; a note with another width stays an open item (50b)
            once=once or not end; out.append((vn,k,tuple(float(x) for x in q)))
    return out

def groove_sections(spec,solid,todo,sheets,extra,more,labels,ord_on):
    """a section across every groove no section on the drawing cuts yet (DRAWING-RULES 54d; the owner, 2027-01-02: "all grooves get a section
    view"), with its depth and the places the view that looks into it can't give."""
    import contextlib, io
    far={k:_probe(spec,solid,k) for k in OPPOSITE|{q:k for k,q in OPPOSITE.items()}}; run=groove_paths(spec,todo,sheets,extra,far) if ord_on else []
    run=[q for q in run if q[0] not in sheets[0].anch['view'] or q[0] in (spec.get('hide_views') or ())]; want=sorted({q[0] for q in run})
    if run:      # grooves no view on sheet 1 looks into
        up=[k for k in ('front','top','right') if k=='front' or k in want or (k=='right' and 'back' in want)]
        try: more(dict(views=['front','top','right']+[k for k in want if k not in up],hide_views=[k for k in ('top','right') if k not in up],ordinates=True,chamfers=False,aux_views=False),
                  'grooves the views on sheet 1 do not face','54d',_far_only=set(),_troughs_only=set(),_path=run)[1]()
        except RuntimeError as e: warned('54d',f"no view for the grooves sheet 1 does not face: {e}",spec['pn'])
    todo=grooves.left(todo,[spec.get('section')]+[o.get('section') for o in extra]); noted=lambda g:groove_noted(spec,extra,g)
    while todo:
        slot,up,at,hit=grooves.plan(todo); todo=[g for g in todo if not any(g is q for q in hit)]
        free=[c for c in auxview.LETTERS if c not in labels()]; ov=grooves.sheet(slot,up,at,free[0])
        with contextlib.redirect_stdout(io.StringIO()): miss=[(q['axis'],q['position_mm']) for q in sizes_missing(spec,solid,sheets)] if ord_on else []
        given={a:[q for s_ in sheets for q in s_.size_cover.get(a,[])] for a in 'XYZ'}
        put=grooves.places(hit,slot,miss,given,noted) if ord_on else []
        if put: ov.update(ordinates=True,ord_at=put)
        said={} if spec.get('radii') is False or not spec.get('hole_callouts',True) else grooves.radii(hit,[*typed_radii(spec),*spec.get('skip_radii',[])])
        try:
            got=more(ov,'a section across a groove','54d',_trough_cut=said); v=got[0].anch['view'][slot]
            big=grooves.details(hit,slot,v.scale,free[1:],v.bbox(),said); ov=dict(ov,details=big); little={round(q['radii'][0][0]['r'],3) for q in big if q.get('radii')}
            if big:
                try: got=more(ov,'a section across a groove','54d',_trough_cut={r:q for r,q in said.items() if r not in little})
                except RuntimeError as e: warned('54d',f"no room to enlarge the groove: {e}",spec['pn'])
        except RuntimeError as e: warned('54d',f"no section across the groove: {e}",spec['pn']); continue
        got[1]()

def open_grooves(spec,solid,proc):
    """the round-bottom grooves no view along them shows, which the engine sizes by itself (DRAWING-RULES 54c): not the ones the
    spec skips, words or types a radius for, and none when the radii or the hole callouts are off."""
    if spec.get('radii') is False or proc!='machined' or not spec.get('hole_callouts',True) or spec.get('sheet_metal'): return []
    def shown(f):
        n_=feat.axname(np.array(tuple(f.axis_of_rotation.direction)))
        for vn in (VIEW_FOR_AXIS[n_],OPPOSITE[VIEW_FOR_AXIS[n_]]):
            v=_probe(spec,solid,vn)
            for u in (0.5,0.4,0.6,0.3,0.7):
                p=np.array(tuple(f.position_at(u,0.5))); n=np.array(tuple(f.normal_at(Vector(*p))))
                if on_visible(v,v.P(p)) and not _covered(spec,solid,p+.02*n,v.c): return True
        return False
    said=typed_radii(spec); off=[*spec.get('skip_radii',[]),*spec.get('radius_text',{})]
    return [g for g in troughs.find(solid,shown) if round(g['r'],2) not in off and not any(abs(float(dlen(g['r'],kind='radius'))-q)<1e-9 for q in said)]

def radii_left_out(spec,sheets):
    """the radii `hole_callouts: False` leaves off every sheet, less the ones typed on the drawing: for the report only, the engineer
    chose it (DRAWING-RULES 54)."""
    if any(o.get('hole_callouts') for o in spec.get('extra_sheets') or []): return []      # the callouts are on a later sheet
    said=typed_radii(spec)
    return [dict(r,sheet=1,why="spec 'hole_callouts': False") for r in sheets[0].radii_off if float(r['radius']) not in said]

def bore_threads(holes,spec,world=lambda p:p,near_hi=None):
    """[threads.Thread] of the plain bores the engineer gave a thread (spec 'threads'), for the thread symbol (DRAWING-RULES 16b): the
    major diameter from the thread's name, the depth from the spec, else the whole bore, as in its callout."""
    import threads as _TH
    out=[]
    for h in holes if spec.get('threads') else []:
        thr=given_thread(spec['threads'],h,world)
        if not thr: continue
        k='XYZ'.index(h['axis']); r=min(h['segs']); t0,t1=sorted(h['segs'][r]); hi=(_near_hi(h['axis'],spec) if near_hi is None else near_hi) if h['through'] else h['open_hi']
        dep=thr[1] if thr[1] is not None else _lookup_thread_depth(spec,round(2*r,1),2*r)
        if dep is not None and not h['through']: t0,t1=(max(t0,h['hi']-dep),t1) if hi else (t0,min(t1,h['lo']+dep))
        o=np.array(h['base'],float); o[k]=0; d=np.zeros(3); d[k]=1
        t=_TH.given(o,d,t0,t1,r,thr[0])
        if t is None: warned('16b',f"no thread symbol on the ⌀{2*r:.2f} bore: a {thr[0]} thread does not fit it",spec.get('pn'))
        else: out.append(t)
    return out

def thread_bores(solid,spec):
    """register the given threads of a part's plain bores along X, Y and Z, once per part."""
    import threads as _TH
    if spec.get('threads') and not any(not t.modeled for t in _TH.of(solid)): _TH.register(solid,bore_threads(feat.analyze(solid)[0],spec))

def slot_plan(sh,V,solid,spec,recs,dims,ord_uv,secslot):
    """the full-round slots of a part sheet and what this sheet prints for each (DRAWING-RULES 53, 53a): its view, its callout (text;
    '' when the spec's own words or table size it), whether its two radius centres are placed (by_r: the default) or its middle, and
    whether this sheet places it at all (place). A slot not listed here, because no view shows it or the spec words its end radius,
    keeps the radius callout and the places of its two ends that any round cut gets."""
    import cutouts
    sm=spec.get('sheet_metal') or {}; cuts=sm.get('_cuts'); own=spec.get('radius_text',{}); out=[]
    for s in feat.slots(solid):
        rr=round(s['r'],2); a,b=s['own']=s['ends']; g=b-a; L=float(np.linalg.norm(g)); d=feat.AX[s['axis']]
        flat=bool(cuts and cuts.find(s['mid'],d)) or any(abs(w-2*s['r'])<.01 and abs(l-L)<.01 for w,l in sm.get('_flat_slots') or [])
        if not flat and (rr in own or rr in spec.get('skip_radii',[])): continue      # the engineer's own words for its end radius: that callout and the places of its two ends
        vn=next((k for k in sorted((k for k in V if k not in ('iso',secslot)),key=lambda k:k!=VIEW_FOR_AXIS[s['axis']]) if abs(abs(V[k].c@d)-1)<1e-6
                 and all(any(slot_tip(V[k],f) is not None for f in q) for q in s['faces'])),None)
        if flat: out.append(dict(s,view=vn,text='',place=False,flat=True)); continue      # its size and place are on the flat pattern (rule 81a)
        if vn is None: continue
        v=V[vn]; t=(s['t1'] if v.c@d>0 else s['t0'])*d; ends=[q+t for q in (a,b)]; mid=(ends[0]+ends[1])/2
        def on(p):      # is this model point in the slot or on its edge?
            q=np.asarray(p,float); h=q@d; w=q-h*d-a; k=min(max(w@g/L**2,0),1); return s['t0']-.1<h<s['t1']+.1 and np.linalg.norm(w-k*g)<=s['r']+.1
        said=[str(q[3]) for q in dims or [] if q[0]=='note' and on(q[2])]
        row=any(r_['kind']=='htable' and on(p) for r_ in recs for p in r_.get('points') or [])
        have=[v.uv(q) for r_ in recs if r_['view']==vn and r_['kind']!='htable' for q in r_.get('points') or []]+list(ord_uv.get(vn,[]))
        given=all(any(abs(q[k]-v.uv(e)[k])<.01 for q in have) for e in ends for k in (0,1))      # both ends have their own places already
        with placed(view=vn,name='cutout'):
            end='THRU' if s['through'] else f"↧{dlen(s['depth'],kind='depth')}"
            text='' if row or any(cutouts.SIZED.search(q) for q in said) else f"{dlen(2*s['r'])} WIDE {end}" if given else cutouts.slot_text(s['r'],v.uv(b)-v.uv(a),end)
            two=None; by_r=SLOT['style']=='radius'      # the default (53): its end radius, a blind slot's depth, and a place for each radius centre
            if by_r and text: text=f"R{dlen(s['r'],kind='radius')}"+('' if s['through'] else f" {end}")
            if SLOT['style']=='separate' and text and not given and '\n' not in text:      # two dimensions on the slot in place of the callout (53a); a turned slot keeps the callout, which gives its angle
                two=(f"{dlen(2*s['r'])} {end}",dlen(L)); text=''
        out.append(dict(s,view=vn,ends=ends,centre=mid,text=text,dims=two,by_r=by_r,place=not row and not given,flat=False))
    return out

def slot_tip(v,f):
    """a page point on a slot's round end where its arc is drawn in this view, or None: never at the arc's own ends, where a straight side starts."""
    return next((q for u in (.5,.4,.6,.3,.7) if on_visible(v,q:=v.P(np.array(tuple(f.position_at(u,.5)))))),None)

def _words(x):
    """every text typed in a spec, however deep."""
    return [x] if isinstance(x,str) else [w for q in (x.values() if isinstance(x,dict) else x) for w in _words(q)] if isinstance(x,(dict,list,tuple)) else []

def _part_sheet(spec,sheet_no,n_sheets,info0,revrows,proc):
    """one part sheet (not rendered): returns (sheet, views, scale, info)."""
    solid=_load_solid(spec); thread_bores(solid,spec)
    rlr=revlog_rect(revrows) if revrows is not None else (PW-10,PH-10,PW-10,PH-10)
    hidden=False  # hidden lines come only from a view's display mode (DRAWING-RULES 14); spec 'hidden' is ignored
    bb=solid.bounding_box()
    W,D,H=bb.size.X,bb.size.Y,bb.size.Z
    names=spec.get('views',['front','top','right'])
    V={}
    for nm in names:
        if nm=='section':
            continue
        V[nm]=View(solid,nm,1.0,name=nm,mode=mode_for(spec,nm))
    sec=spec.get('section')
    if sec:
        V[sec['slot']]=section_view(solid,sec['slot'],sec['origin'],1.0,'section',mode_for(spec,'front'))
    iso_on=int(spec.get('iso_sheet',1))==sheet_no
    if iso_on: V['iso']=View(solid,spec.get('iso','iso'),1.0,mode=mode_for(spec,'iso'))
    spec.setdefault('_view_modes',{}).update({k:v.mode for k,v in V.items()})
    slot_right='right'
    Wf=V['front'].w; Hf=V['front'].h; Ht=V['top'].h; Wr=V[slot_right].w
    gx=gr=spec.get('gx',42); gy=gt=spec.get('gy',36)      # gr, gt: the gaps before the right and the top view
    lo=0 if sheet_no==1 else view_floor(1)-view_floor(sheet_no)   # sheets 2+: the thin strip frees 42 mm (DRAWING-RULES 98)
    areaW=spec.get('areaW',280); areaH=spec.get('areaH',178+lo)   # 280: keeps views left of the rev log
    if spec.get('_far_only') is not None:      # an added sheet: the views left off take no room
        if 'top' in spec['hide_views']: Ht=gt=0
        if 'right' in spec['hide_views']: Wr=gr=0
    # views that look the other way line up beyond the standard ones (left of the front, below it, right of the right view)
    more=[k for k in ('left','back','bottom') if k in V and k not in (spec.get('view_at') or {}) and k not in (spec.get('hide_views') or ())]
    Wm={k:V[k].w for k in more if k!='bottom'}; Hb=V['bottom'].h if 'bottom' in more else 0; gm=(gx*len(Wm),gy*bool(Hb))
    smax=min((areaW-gr-gm[0]-30)/(Wf+Wr+sum(Wm.values())),(areaH-gt-gm[1]-22)/(Hf+Ht+Hb))
    s=spec.get('scale') or pick_scale(smax); fits=s<=smax+1e-9; typed_s=isinstance(s,scales.Typed)
    if typed_s and spec.get('_added') and not fits: s=pick_scale(smax); fits=True; typed_s=False      # a sheet the engine adds: the person typed the scale for theirs
    for v in V.values(): v.scale=s; v.w=(v.umax-v.umin)*s; v.h=(v.vmax-v.vmin)*s
    # placement
    totW=Wf*s+gr+Wr*s; totH=Hf*s+gt+Ht*s
    x0=22+(areaW-totW)/2+8; y0=spec.get('area_y0',86-lo)+(areaH-totH)/2
    fx=x0+Wf*s/2; fy=y0+Hf*s/2
    if projection_key(spec.get('projection'))=='first':
        # first angle (DRAWING-RULES 46): the top view below the front, the right view to its left; sections move with
        # their slot. The block is mirrored inside the same area, so the scale and room stay the same.
        fx=x0+Wr*s+gr+Wf*s/2; fy=y0+Ht*s+gt+Hf*s/2
        V['front'].place(fx,fy)
        V['top'].place(fx,y0+Ht*s/2)
        V[slot_right].place(x0+Wr*s/2,fy)
    else:
        V['front'].place(fx,fy)
        V['top'].place(fx,y0+Hf*s+gt+Ht*s/2)
        V[slot_right].place(x0+Wf*s+gr+Wr*s/2,fy)
    if more:      # the block of three, moved to make room, then the others round it: third angle in this order, first angle mirrored
        flip=projection_key(spec.get('projection'))=='first'; q=-1 if flip else 1
        dx=q*(Wm.get('left',0)*s+gx*('left' in Wm)-Wm.get('back',0)*s-gx*('back' in Wm))/2; dy=q*(Hb*s+gm[1])/2
        for k in ('front','top',slot_right): V[k].place(V[k].cx+dx,V[k].cy+dy)
        fx+=dx; fy+=dy
        if 'left' in more: V['left'].place(fx-q*(Wf+Wm['left'])*s/2-q*gx,fy)
        if 'bottom' in more: V['bottom'].place(fx,fy-q*(Hf+Hb)*s/2-q*gy)
        if 'back' in more: V['back'].place(fx+q*(Wf/2+Wr+Wm['back']/2)*s+q*(gx+gr),fy)
    for k,at in (spec.get('view_at') or {}).items():      # a view's page centre (e.g. one large view on its own sheet)
        if k in V: V[k].place(*at)
    for k in spec.get('hide_views') or ():                  # standard views left off this sheet (DRAWING-RULES 45)
        if k in V and k!='iso': del V[k]
    isc=iroom=None
    if 'iso' in V:
        # one trimetric, at the sheet scale where it fits (DRAWING-RULES 44, 45); its scale is printed only when it differs
        iso=V['iso']
        if spec.get('iso_at'):
            isc=spec.get('iso_scale') or s
            iso.scale=isc; iso.w=(iso.umax-iso.umin)*isc; iso.h=(iso.vmax-iso.vmin)*isc
            iso.place(*spec['iso_at'])
        else:
            isb=(318,150,418,min(262,rlr[1]-6))   # below the rev log
            isc=min(s,(isb[2]-isb[0])/(iso.umax-iso.umin),(isb[3]-isb[1]-10)/(iso.vmax-iso.vmin))
            iroom=isc; isc=spec.get('iso_scale') or pick_scale(isc)
            iso.scale=isc; iso.w=(iso.umax-iso.umin)*isc; iso.h=(iso.vmax-iso.vmin)*isc
            iso.place((isb[0]+isb[2])/2,(isb[1]+isb[3])/2+4)
    sh=Sheet(); occ=Occ(); occ.rects=sh.rects; sh.views_fit=fits
    sh.anch['view'].update(V)
    for k,v in V.items(): occ.add(v.bbox())
    occ.add(rlr)
    secslot=sec['slot'] if sec else None
    for k,v in V.items():
        v.draw(sh,None)                       # standard views carry no label (DRAWING-RULES 44)
        if k=='iso' and abs(isc-s)>1e-9:
            sh.txt(v.cx,v.cy-v.h/2-4,f"SCALE {scale_str(isc)}",h=2.8,va='top',bold=True)
    low=(0,73 if spec.get('notes') else 0,PW,PH)      # the notes stand below this line
    if typed_s: scales.note(sh,'SHEET',s,[v.bbox() for k,v in V.items() if k!='iso'],None if spec.get('view_at') or spec.get('hide_views') else smax,low)
    if 'iso' in V: scales.note(sh,'TRIMETRIC',spec.get('iso_scale'),[V['iso'].bbox()],iroom,low)
    # section cutting line, on the view the section projects from (DRAWING-RULES 46)
    if sec:
        pn_=sec.get('parent') or SECTION_PARENT.get(sec['slot'],'front')
        if pn_ not in V: raise ValueError(f"section {sec['label']}: its parent view {pn_!r} is not on the sheet (DRAWING-RULES 46)")
        if SECTION_PARENT.get(sec['slot'])!=pn_:
            warned('46',f"section {sec['label']} in slot {sec['slot']} is not in projection with {pn_}",spec.get('pn'))
        pv=V[pn_]; o=np.array(sec['origin'],float); c,r,u=basis(*VIEWDIR[sec['slot']])
        po=pv.P(o); dn=np.array([c@pv.r,c@pv.u]); bx=pv.bbox()
        if abs(dn[0])>=abs(dn[1]):               # plane seen edge-on as a vertical line
            a=np.array([po[0],bx[1]-6]); b=np.array([po[0],bx[3]+6])
        else:
            a=np.array([bx[0]-6,po[1]]); b=np.array([bx[2]+6,po[1]])
        sh.line(a,b,'cut')
        dirp=-dn/np.linalg.norm(dn)
        for p in (a,b):
            sh.line(p,p+dirp*8,'thin'); sh.arrow(p+dirp*8,p,L=3.5,W=1.4)
            sh.txt(*(p+dirp*12),sec['label'][0],h=4.5,bold=True)
    dims=[]
    tiers=defaultdict(int)
    def side_pos(view,side,tier=None,probe=False):
        x0,y0,x1,y1=view.bbox()
        key=(id(view),side)
        if probe: tier=tiers[key]+1 if tier is None else tier   # where the next dimension on that side would go
        elif tier is None: tiers[key]+=1; tier=tiers[key]
        else: tiers[key]=max(tiers[key],tier)
        d=9+8*(tier-1)
        return {'below':y0-d,'above':y1+d,'left':x0-d,'right':x1+d}[side]
    dim_x=sh.dim_crossings=[]   # overall dimensions whose extension lines still cross a line on every side (checks: dim_crossings)
    paren=lambda t:(f"({t})" if proc=='printed' or proc=='purchased' else t)
    # one dimensioning method per drawing (DRAWING-RULES 50, the owner 2026-12-22: "do not mix baseline and ordinate"):
    # when the drawing uses ordinates, the overall sizes and any spec 'lin' dims become ordinate lines in their views,
    # all from the view's bottom-left 0,0
    ord_on=bool(spec.get('ordinates',proc=='machined'))
    ord_uv=defaultdict(list); sh.converted_dims=[]
    whole=[]; ord_one=defaultdict(list)      # {view: [(0 across or 1 up, point)]}: ordinates that give one of a point's two places
    for vn,i,p in spec.get('ord_at') or []:      # a hole sized in a section: where its axis runs in the section, and where the section cuts (DRAWING-RULES 21d)
        if ord_on and vn in V: ord_one[vn].append((i,V[vn].uv(np.asarray(p,float))))
    sh.size_ord=ord_on
    sh.view_cover=defaultdict(lambda:defaultdict(list))      # the same, by the view whose ordinates give them
    sh.size_cover=defaultdict(list)   # model positions along X, Y, Z that a dimension on this sheet gives
    def edge_uv(v,axis):
        """the drawn point at the view's far edge along axis 'u' (rightmost, the lowest of those) or 'v' (topmost, the
        leftmost of those), so the ordinate's extension line starts at the real edge next to the 0,0 corner. Only points
        right on the edge count: one a little short of it, on a corner arc, would print its own size (39.96 for a 40 part)."""
        pts=np.vstack([np.asarray(q,float) for q in v.vis if len(q)>1] or [np.array([[v.umax,v.vmin],[v.umin,v.vmax]])])
        k=0 if axis=='u' else 1; ex=pts[:,k].max(); Q=pts[pts[:,k]>=ex-1e-5]
        return Q[Q[:,1-k].argmin()]
    if ord_on and spec.get('overall',True) and 'front' in V:
        if spec.get('sheet_metal'):      # only the overall place of each point: the other one is where a bend happens to start
            ord_one['front']+=[(0,edge_uv(V['front'],'u')),(1,edge_uv(V['front'],'v'))]
            if 'right' in V: ord_one['right'].append((0,edge_uv(V['right'],'u')))
        else:
            flats={(t['axis'],round(t['coord'],2)) for t in feat.steps(solid)}      # an edge point's other place is a size only when a flat face stands there, never where a chamfer or a round happens to end
            for vn_,k_ in (('front',0),('front',1),('right',0)):
                if vn_ not in V: continue
                v=V[vn_]; q=edge_uv(v,'uv'[k_]); w=(v.r,v.u)[1-k_]; a_=int(np.argmax(np.abs(w)))
                ord_one[vn_]+=[(k_,q)]+([(1-k_,q)] if ('XYZ'[a_],round(float(q[1-k_]*w[a_]),2)) in flats else [])
            whole=[(vn_,k_,v_) for vn_,qq in ord_one.items() for k_,v_ in qq]
    # engraved or raised text: the line it stands on is placed both ways from the 0,0 edges, at the line's first end; at both ends
    # when the text is slanted (DRAWING-RULES 50d). On a drawing without ordinates these sizes come first, inside the overall ones
    sh.texts=[]; sh.text_lines=[]
    texts=text_notes(sh,V,solid,spec,secslot) if spec.get('engraved') and spec.get('hole_callouts',True) and spec.get('_far_only') is None else []
    for vn,(e0,e1) in sh.text_lines:
        v=V[vn]; z=zero_corner(v)
        for q in [e0] if min(abs(e1-e0))<1e-3 else [e0,e1]:
            if ord_on: ord_one[vn]+=[(0,q),(1,q)]; continue
            for i,(o,side) in enumerate((('h','below'),('v','left'))):
                edge=v.edge_point(o,'max' if abs(z[i]-(v.umax,v.vmax)[i])<1e-9 else 'min',side)
                dim_lin(sh,edge,v.uv2pg(q),o,side_pos(v,side),paren(size_at(vn,'XY'[i],abs(q[i]-z[i]),'text')))
    # overall dims
    if not ord_on and spec.get('overall',True) and 'front' in V:
        # from the real edges, on the side whose extension lines cross the fewest lines (DRAWING-RULES 62)
        fv=V['front']; size=lambda vn,ax,x:paren(size_at(vn,ax,x))
        overall_dim(sh,fv,'h',size('front','X',W),('below','above'),lambda sd,pr:side_pos(fv,sd,probe=pr),dim_x)
        overall_dim(sh,fv,'v',size('front','Y',H),('left','right'),lambda sd,pr:side_pos(fv,sd,probe=pr),dim_x)
        rv=V.get('right')
        if rv is not None:
            overall_dim(sh,rv,'h',size('right','X',D),('below','above'),lambda sd,pr:side_pos(rv,sd,probe=pr),dim_x)
        for k in 'XZY'[:3 if rv is not None else 2]: sh.size_cover[k]+=[getattr(bb.min,k),getattr(bb.max,k)]
    # manual dims; each is recorded for the clear-view check (DRAWING-RULES 49: dimension only where the feature is seen)
    def cover(v,i,uvs):
        """these page places across (i 0) or up (i 1) a view are given: the model positions they stand for."""
        w=(v.r,v.u)[i]; k=int(np.argmax(np.abs(w)))
        if abs(abs(w[k])-1)<1e-6: sh.size_cover['XYZ'[k]]+=[float(q[i]*w[k]) for q in uvs]
    recs=[]; typed_ord=[]; ovals=[]; pending=[]; sh.aux_noted=set(); angled=auxview.angled(solid)
    told=(spec.get('sheet_metal') or {}).get('_told') or set()      # holes the flat pattern sheet sizes and places
    cuts=(spec.get('sheet_metal') or {}).get('_cuts'); moved=(spec.get('sheet_metal') or {}).get('_cut_moved') or ()      # slots and cut-outs: the same
    vn_ok=lambda d:d[1] in V and d[1]!=secslot
    if ord_on and spec.get('hole_callouts',True) and spec.get('aux_views') is not False and not spec.get('_aux_only') and not spec.get('_far_only'):      # where an angled face starts: its angle alone does not place it
        for vn,q in auxview.face_ends(solid,{k:q for k,q in V.items() if k!=secslot},told,spec.get('dims',[]),spec): ord_uv[vn].append(q)
    dl=snapped(solid,spec.get('dims'))      # a hand-typed point goes to the model's own (DRAWING-RULES 50a)
    for d in dl:
        kind=d[0]
        if kind=='lin' and ord_on and vn_ok(d):
            v=V[d[1]]; ord_uv[d[1]]+=[v.uv(d[2]),v.uv(d[3])]   # an ordinate drawing: the two ends become ordinate lines
            o=(d[6] if len(d)>6 else None) or {}; sh.converted_dims.append(dict(view=d[1],dim=o.get('name','lin')))
            typed_ord.append((d[1],o.get('name') or 'typed size',[d[2],d[3]],o))
            if o.get('text') or o.get('suffix'):      # a typed tolerance between two features says nothing about 0,0
                sh.converted_dims[-1]['not_printed']=str(o.get('text') or o.get('suffix'))
                print(f"WARNING: {spec.get('pn')}: {sh.converted_dims[-1]['not_printed']!r} is not printed: this drawing uses ordinates. Put it on "
                      "an 'ord' line's name, or turn ordinates off; zeros alone go in spec 'add_zeros' (DRAWING-RULES 50, 50c, 58)")
            continue
        if kind=='lin':
            _,vn,p1,p2,orient,side=d[:6]; o=d[6] if len(d)>6 else {}
            v=V[vn]; a=v.P(p1); b=v.P(p2)
            size=lin_val(v,p1,p2,orient); own=size_at(vn,'X' if orient=='h' else 'Y',size,o.get('name')); t=o.get('text') or own
            if o.get('text') and (w:=typed_differs(t,[size])): note_wrong(t,w,own)
            if proc!='machined' and not o.get('text'): t=f"({t})"
            n1=len(sh.items)
            at=side_pos(v,side,o.get('tier')); dim_lin(sh,a,b,orient,at,t+o.get('suffix',''))
            cover(v,0 if orient=='h' else 1,[v.uv(p1),v.uv(p2)])
            recs.append(dict(kind='lin',view=vn,name=o.get('name') or t,value=t,points=[p1,p2],items=sh.items[n1:],orient=orient,side=side,at=at,opts=o))
        elif kind=='note':
            _,vn,p,text,dx,dy=d[:6]; v=V[vn]; tip=v.P(p)
            if '⌀' in str(text) and (h:=auxview.hole_found(solid,p)): hole_words(text,h)
            hid=auxview.hole_at(solid,p) if auxview.SIZED.search(str(text)) else None
            if hid is not None and hid in told and vn!=secslot: continue      # its words are on the flat pattern (sheetmetal.typed_sizes)
            if moved and vn!=secslot and (id(cuts.find(p)),str(text)) in moved: continue
            if hid is not None and hid in angled:      # the size of a hole in an angled face: in a section through it, never on the oval a standard view shows
                if vn==secslot: sh.aux_noted.add(hid)
                else: ovals.append((vn,str(text).split('\n')[0],'left off')); continue
            if dx is None:      # placed with the hole callouts; 'alt': the other edge of a hole seen from the side
                alt=(d[6] if len(d)>6 else None) or {}; pending.append((v,[tip,v.P(alt['alt'])] if 'alt' in alt else tip,text,tip[0]>=v.cx,None)); continue
            n1=len(sh.items); leader(sh,tip,tip+np.array([dx,dy]),text)
            recs.append(dict(kind='note',view=vn,name=str(text).split('\n')[0],text=str(text),value='',points=[p],items=sh.items[n1:],opts=d[6] if len(d)>6 else {}))
        elif kind=='text':
            _,x,y,text=d[:4]; sh.txt(x,y,text,h=d[4] if len(d)>4 else TH,ha='left',va='top')
    # named ordinates, hole tables, angle dimensions (DRAWING-RULES 51, 52, 65)
    import partdims
    for d in dl:      # the sizes typed in hole tables
        if d[0]!='htable': continue
        sz,_=partdims.size_map(d[4] if len(d)>4 else {})
        for row in d[3]:
            if '⌀' in (t:=partdims.row_size(row,sz)) and (h:=auxview.hole_found(solid,row[1])): hole_words(t,h)
    if told or cuts:      # places and hole table rows of holes and cut-outs the flat pattern gives
        on=lambda p: auxview.hole_at(solid,p,.05) in told or bool(cuts and cuts.find(p))
        dl=[(*d[:3],q,*d[4:]) if d[0]=='htable' else (*d[:5],q,*d[6:]) if d[0]=='ord' else d for d in dl
            if (q:=[it for it in d[3] if not on(it[1])] if d[0]=='htable' else [it for it in d[5] if not on(it[0])] if d[0]=='ord' else True)]
    where=hole_views(V,spec,solid,secslot); only=spec.get('_far_only')      # the sheet added for the holes sheet 1 can't show
    groups,rgroups,hole_flags=hole_callouts(solid,proc,spec,near={k:w['hi'] for k,w in where.items()},seen={k:w['view'] for k,w in where.items()})
    if told: groups={k:q for k,ii in groups.items() if (q:=[i for i in ii if i['hole']['id'] not in told])}
    if only is not None: groups={k:q for k,ii in groups.items() if (q:=[i for i in ii if i['hole']['id'] in only])}
    _with_rec(partdims.ords,sh,V,dl,recs)
    for r_ in _with_rec(partdims.htable,sh,V,dl,recs): occ.add(r_)
    _with_rec(partdims.angs,sh,V,dl,recs)
    sh.table_sizes=[(p_,'XYZ'[int(np.argmax(np.abs(V[r_['view']].c)))],str(r_['size'])) for r_ in recs if r_['kind']=='htable' and r_.get('size') and r_['view'] in V for p_ in r_['points']]
    sh.note_sizes=[(p_,r_['text']) for r_ in recs if r_['kind']=='note' and r_.get('text') for p_ in r_['points']]
    sh.typed_cover=defaultdict(list,{k:list(q) for k,q in sh.size_cover.items()})      # the places somebody typed a dimension for
    for r_ in recs:
        for p_ in r_.get('points') or []:
            try:
                for k in range(3):
                    sh.size_cover['XYZ'[k]].append(float(np.asarray(p_,float)[k]))
                    if r_['kind']!='note': sh.typed_cover['XYZ'[k]].append(float(np.asarray(p_,float)[k]))      # where a note points is no place
            except Exception: pass
    ovals+=[(r_['view'],f"hole table {r_.get('name')}",'printed') for r_ in recs if r_['kind']=='htable' and r_['view']!=secslot
            and any(auxview.hole_at(solid,p_) in angled for p_ in r_.get('points') or [])]
    if spec.get('sheet_metal') and ord_on:
        import sheetmetal as _SM
        std={k:v for k,v in V.items() if k in ('front','top','right') and k!=secslot}
        got=sh.size_cover; own=defaultdict(list)
        for vn in {*ord_uv,*ord_one}:
            for i,w in enumerate((V[vn].r,V[vn].u)):
                k=int(np.argmax(np.abs(w))); own['XYZ'[k]]+=[float(q[i]*w[k]) for q in ord_uv.get(vn,[])+[q for j,q in ord_one.get(vn,[]) if j==i]+[(V[vn].umin,V[vn].vmin)]]
        bent,corners=_SM.bent_ordinates(_SM.bent_sizes(solid),lambda k,x:any(abs(x-q)<=.03 for q in got[k]+own[k]),std)
        for vn,i,q in bent: ord_one[vn].append((i,q))
        for vn,a,b,q in corners:      # the two faces of the bend run on, thin, to the sharp corner the size goes to
            a,b,q=(np.asarray(V[vn].uv2pg(p_),float) for p_ in (a,b,q))
            for e in (a,b): sh.line(e,q+(q-e)/(np.linalg.norm(q-e)+1e-9)*1.0)
    import dimview      # sections and details are the owner's exceptions (DRAWING-RULES 49); a warning, never a fail
    sh.unclear_dims=dimview.check(sh,V,solid,recs,skip_views=(secslot,) if secslot else (),spec=spec)+(posts.side_diameters(V,solid,recs,('iso',secslot)) if spec.get('clear_view_check') is not False else [])
    sh.typed_hidden=dimview.typed_hidden(V,solid,typed_ord,(secslot,) if secslot else (),spec)      # listed, never held: an engineer typed it (DRAWING-RULES 49)
    for w in sh.typed_hidden: print(f"WARNING: {spec.get('pn')}: the typed size {w['dim']!r} runs to a point where the {w['view']} view draws no line, at {tuple(w['point'])}: type it in the view that shows the feature, or in a section (DRAWING-RULES 49)")
    sh.edge_ords={vn:{a:sorted({round(float(q[k]),3) for q in ord_uv.get(vn,[])+[q for w,k_,q in whole if w==vn and k_==k]}|{round(float(zero_corner(V[vn])[k]),3)}) for k,a in enumerate('xy')}
                  for vn in {*ord_uv,*(w[0] for w in whole)}}   # the unnamed ordinates on edges, not holes (draftcheck near_equal)
    # full-round slots: the end radius and a place for each radius centre, or the way the engineer picked (DRAWING-RULES 53, 53a)
    sized=proc=='machined' and spec.get('radii') is not False and spec.get('hole_callouts',True) and only is None
    slots=slot_plan(sh,V,solid,spec,recs,dl,ord_uv,secslot) if sized else []
    slot_end=lambda i,ax: any(ax==s_['axis'] and np.linalg.norm(i['face']['base']-e)<.02 and abs(min(i['face']['segs'])-s_['r'])<.01
                              for s_ in slots for e in s_['own'])
    rgroups={k:q for k,ii in rgroups.items() if (q:=[i for i in ii if not slot_end(i,k[0])])}
    # round posts and outside diameters, with the chamfer round their end (DRAWING-RULES 49a)
    sh.posts=None; sh.posts_far=[]; ponly=spec.get('_posts_only')
    prof=bool(spec.get('_profile') or (sec and not sized and not ponly and only is None and not spec.get('_added')))      # a section the engineer put on a later sheet counts too
    sh.grooves=dict(pending=[],places=[],done=set())
    if (sized or ponly or prof) and not spec.get('sheet_metal') and spec.get('outsides',True) is not False and ponly!=set() and not spec.get('_aux_only'):
        said_=[str(it[3]) for it in sh.items if it[0]=='tx']+[str(q[2]) for q in pending]+_words([spec.get('dims'),spec.get('extra_sheets'),spec.get('notes')])
        sh.posts=posts.draw(sh,V,solid,spec,said_,skip=('iso',secslot),probe=lambda k:_probe(spec,solid,k),covered=lambda p,c:_covered(spec,solid,p,c),section=secslot,origin=sec and sec['origin'],only=ponly,profile=prof,had=spec.get('_posts_had') or ()); sh.posts_far=sh.posts['far']
        sh.grooves=posts.draw_grooves(V,solid,spec.get('_bores_unread') or spec.get('_hole_unread'),secslot,sec and sec['origin'],spec.get('_grooves_had') or ()); pending+=sh.grooves['pending']
        put_=[(0 if d[3]=='h' else 1,V[secslot].uv(np.asarray(q_,float))) for dt_ in spec.get('details') or [] if secslot in V and dt_['parent']==secslot for d in dt_.get('dims') or [] for q_ in d[1:3]]
        sh.grooves['places']=[g_ for g_ in sh.grooves['places'] if not any(i_==g_[1] and abs(u_[i_]-g_[2][i_])<.03 for i_,u_ in put_)]      # its enlarged view sizes it there: each size once
        pending+=sh.posts['pending']; elsewhere=defaultdict(list,{k:list(q) for k,q in sh.size_cover.items()})
        if ord_on:
            along=lambda vn_,i_:'XYZ'[int(np.argmax(np.abs((V[vn_].r,V[vn_].u)[i_])))]
            for vn_ in list(ord_one): ord_one[vn_]=[q for q in ord_one[vn_] if not (along(vn_,q[0]) in sh.posts['full'] and any(w[0]==vn_ and w[1]==q[0] and w[2] is q[1] for w in whole))]      # the diameter is that size
            for ov_ in spec.get('extra_sheets') or []:      # placed on another sheet: said once
                for d_ in ov_.get('dims') or []:
                    if d_ and d_[0]=='ord' and d_[1] in V: ax_=int(np.argmax(np.abs((V[d_[1]].r,V[d_[1]].u)[d_[2]!='u']))); elsewhere['XYZ'[ax_]]+=[float(np.asarray(p_,float)[ax_]) for p_,_ in d_[5]]
            for vn_,i_,q in sh.posts['places']+sh.grooves['places']:
                w=(V[vn_].r,V[vn_].u)[i_]; ax_=int(np.argmax(np.abs(w))); x_=float(q[i_]*w[ax_])
                if not any(abs(x_-c)<=.03 for c in elsewhere['XYZ'[ax_]]): ord_one[vn_].append((i_,q)); elsewhere['XYZ'[ax_]].append(x_)
    # holes
    for f in hole_flags:
        if f.get('kind')=='missing_thread_depth':
            print(f"WARNING: {spec.get('pn','')}: blind {f['thread']} is missing thread_depth; callout has no invented depth")
    ordpts=defaultdict(list); marked=defaultdict(list)
    gl=sorted(groups.items(),key=lambda kv:(kv[0][0],-kv[1][0]['r']))
    if proc!='machined':
        gl=[g for g in gl if g[1][0]['r']*2>=spec.get('min_hole',2.5)]
        gl=sorted(gl,key=lambda kv:-len(kv[1]))[:spec.get('max_hole_groups',4)]
    if not spec.get('hole_callouts',True): gl=[]
    sh.holes_far=[]; sh.hole_leaders=[]; gl=_split_views(gl,where,sh.holes_far); sh.holes_done={i['hole']['id'] for _,ii,_ in gl for i in ii}; sh.holes_on={vn for *_,vn in gl}
    for (ax,txt),inst,vn in gl:
        v=V[vn]
        for i in inst:
            centermark(sh,v.P(i['c']),i['r']*v.scale); marked[vn].append(v.P(i['c']))   # inside the bore, not the counterbore
            ordpts[vn].append(i['c']); sh.hole_leaders.append((vn,v.P(i['c']),i['rmax']*v.scale,txt.split('\n')[0]))
        # choose instance farthest from view center toward right/up
        cpg=np.array([v.cx,v.cy])
        pick=max(inst,key=lambda i:(v.P(i['c'])-cpg)@np.array([1,0.6])+0.001*np.linalg.norm(v.P(i['c'])-cpg))
        pc=v.P(pick['c']); rr=pick['rmax']*v.scale
        dirv=pc-cpg
        if np.linalg.norm(dirv)<1e-6: dirv=np.array([1,1.])
        dirv=dirv/np.linalg.norm(dirv)
        ang=math.atan2(dirv[1],dirv[0]); ang=math.radians(45 if dirv[0]>=0 else 135) if abs(dirv[1])<0.95 else ang
        tip=pc+rr*np.array([math.cos(ang),math.sin(ang)])
        nn=len(inst); t=txt+(f"  ({nn}X)" if nn>1 else '')
        import re
        if nn>1 and re.match(r'^\d+X ',txt): t=txt
        elif nn>1:
            first,rest=t.split('\n')[0],t.split('\n')[1:]
            t='\n'.join([f"{nn}X "+first.replace(f"  ({nn}X)",'')]+[l.replace(f"  ({nn}X)",'') for l in rest])
        right = dirv[0]>=0
        pending.append((v,tip,t,right,(pc,rr)))
    said=defaultdict(list)
    for s_ in slots:
        if s_['flat']: continue
        v=V[s_['view']]
        if s_['place'] and ord_on: ordpts[s_['view']]+=s_['ends'] if s_['by_r'] else [s_['centre']]
        if s_['place'] and spec.get('center_marks',True):
            a_,b_=(v.P(e) for e in s_['ends']); slot_marks(sh,a_,b_,s_['r']*v.scale)
            marked[s_['view']]+=[a_,b_,(a_+b_)/2]      # spec 'slot_marks' leaves some of the three unmarked (53a): no other mark goes there
        if s_['text']: said[s_['view'],s_['text']].append(s_)
        if (s_['text'] or s_['dims']) and not s_['through']: sh.size_cover[s_['axis']].append(float(s_['t0'] if s_['open_hi'] else s_['t1']))      # its floor: the depth gives it
    for s_ in slots:
        if s_['flat'] or not s_['dims']: continue      # the separate way (53a): two dimensions, off the ordinate lines that will run from its middle and from the holes
        v=V[s_['view']]; x0_,y0_,x1_,y1_=v.bbox(); runs=[SLine([tuple(q),e]) for q in (v.P(p) for p in ordpts[s_['view']]) for e in ((q[0],y0_),(x0_,q[1]))] if ord_on else []
        with placed(view=s_['view'],name='cutout'): slot_dims(sh,*(v.P(e) for e in s_['ends']),s_['r']*v.scale,*s_['dims'],avoid=runs,inside=v.bbox())
    for (vn,t),ss in said.items():      # one callout for each kind, its leader on a round end that is drawn: the end toward the view's upper right, where
        v=V[vn]; mid=np.array([v.cx,v.cy])      # callouts stand, and outward from there, away from the slot's own middle, never back across the slot (DRAWING-RULES 53)
        tip,m_=max(((q,v.P(s_['centre'])) for s_ in ss for ff in s_['faces'] for f in ff if (q:=slot_tip(v,f)) is not None),key=lambda k:(k[0]-mid)@np.array([1,.6]))
        n=len(ss)*(2 if ss[0]['by_r'] else 1); pending.append((v,tip,(f"{n}X " if n>1 else '')+t,tip[0]>=(m_[0] if abs(tip[0]-m_[0])>1e-6 else v.cx),None))
    # center marks for every visible hole / arc the feature finder missed (exact B-rep circles, any part orientation)
    if spec.get('center_marks',True):
        for vn,v in V.items():
            if vn=='iso' or vn==secslot: continue
            for pc,rp,kind in circle_marks(solid,v,spec.get('arc_mark_min_sweep',150.0)):
                if any(np.linalg.norm(pc-q)<0.5 for q in marked[vn]): continue
                centermark(sh,pc,rp,arc=(kind=='arc')); marked[vn].append(pc)
    # round cuts open to one side and slot ends: their centres are placed like hole centres (DRAWING-RULES 65)
    if ord_on and spec.get('hole_callouts',True) and only is None:
        for (ax,_),inst in rgroups.items():
            for i in inst:
                if not i['face']['concave'] or i['face']['span']<math.radians(150) or (cuts and cuts.arc(i['face'],feat.AX[ax])): continue
                p=i['base']+i['t']*feat.AX[ax]
                for vn in sorted((k for k in V if k not in ('iso',secslot)),key=lambda k:k!=VIEW_FOR_AXIS[ax]):
                    v=V[vn]
                    if abs(abs(v.c@feat.AX[ax])-1)>1e-6 or not any(np.linalg.norm(v.P(p)-q)<.05 for q in marked[vn]): continue      # marked: the arc shows in this view
                    uv=v.uv(p); have=[v.uv(q) for r_ in recs if r_['view']==vn for q in r_.get('points') or []]+list(ord_uv.get(vn,[]))
                    need=[k for k in (0,1) if not any(abs(q[k]-uv[k])<.01 for q in have) and not any(abs((v.r,v.u)[k]@(pv:=V[vn_]).c)<1e-6 and abs((v.r,v.u)[k]@(pv.r,pv.u)[k_])>.999 and np.linalg.norm(np.cross(np.asarray(q_)-p,feat.AX[ax]))<.01 for vn_,k_,q_,*_ in spec.get('_path') or () if k_!='circle' and vn_ in V)]      # the view that looks into a groove places it across (54d)
                    if len(need)==2: ordpts[vn].append(p)
                    else: ord_one[vn]+=[(k,uv) for k in need]
                    break
    # a round-bottom groove no view shows from its end: its ends and its centre, in the view that faces it (DRAWING-RULES 54c)
    sh.troughs_far=[]; sh.troughs_placed=set(); tonly=spec.get('_troughs_only')
    if ord_on and (tonly is not None or (only is None and not spec.get('_added'))):
        typed_=defaultdict(list)      # given by a typed ordinate on a later sheet: said once
        for ov_ in spec.get('extra_sheets') or []:
            for d_ in ov_.get('dims') or []:
                if d_ and d_[0]=='ord': typed_[d_[1]]+=[p_ for p_,_ in d_[5]]
        for g in (q for q in spec.get('_troughs') or () if tonly is None or q['id'] in tonly):
            vn=next((k for k,v_ in V.items() if k not in ('iso',secslot) and k not in (spec.get('hide_views') or ()) and troughs.faces_it(v_,g)),None)
            if vn is None: sh.troughs_far.append(g); continue
            v=V[vn]; have=[v.uv(np.asarray(q,float)) for q in [q for r_ in recs if r_['view']==vn and r_['kind']=='ord' for q in r_.get('points') or []]+typed_[vn]]
            ord_one[vn]+=[(k,uv) for k,uv in troughs.places(v,g) if not any(abs(q[k]-uv[k])<.01 for q in have)]; sh.troughs_placed.add(g['id'])
    for vn,k,q,*ring in spec.get('_path') or ():      # where a groove runs, in the view that looks into it (DRAWING-RULES 54d)
        if vn in V and not ring: ord_one[vn].append((k,V[vn].uv(np.asarray(q,float))))
        elif vn in V:      # the circle a ring runs on: a centre line when its bottom is round, and its diameter
            v=V[vn]; c_=v.P(np.asarray(q,float)); r_=ring[0]*v.scale
            if ring[1]: sh.circle(c_,r_,'ctr')
            with placed(view=vn): pending.append((v,c_+r_*np.array([math.cos(.6),math.sin(.6)]),'⌀'+dlen(2*ring[0],kind='diameter'),True,None))
            for a in range(3):
                if abs(v.c[a])<.5: sh.size_cover['XYZ'[a]]+=[q[a]-ring[0],q[a]+ring[0]]
    for vn in list(ordpts) if sh.posts else ():      # on the axis of a part that is round as a whole (49a)
        ordpts[vn]=[p for p in ordpts[vn] if not any(np.linalg.norm(np.cross(np.asarray(p,float)-b_,d_))<.01 and abs(abs(V[vn].c@d_)-1)<1e-6 for d_,b_ in sh.posts['round'])]
    # ordinate hole locations (0,0 at the view's bottom left, or at its partner's edges: no minus signs, DRAWING-RULES 65)
    if spec.get('ordinates',proc=='machined'):
        import draftcheck, functools
        slot_list=functools.lru_cache(None)(lambda:(getattr(feat,'slots',None) or draftcheck.slots)(solid))
        if spec.get('datum_center'):
            warned('65',"datum_center gives negative ordinates; put 0,0 at the bottom-left",spec.get('pn'))
        for vn in list(dict.fromkeys(k for q_ in (ordpts,ord_uv,ord_one) for k,q in q_.items() if q)):
            v=V[vn]; x0_,y0_,x1_,y1_=v.bbox()
            uvs=np.array([v.uv(p) for p in ordpts.get(vn,[])]+[np.asarray(q,float) for q in ord_uv.get(vn,[])]+[np.asarray(q,float) for _,q in ord_one.get(vn,[])])
            one=[None]*(len(uvs)-len(ord_one.get(vn,[])))+[i for i,_ in ord_one.get(vn,[])]
            ux,uy=(near_same(uvs[[k!=1-i for k in one],i]) for i in (0,1))      # the model's own values: they are rounded once, when printed
            datum=zero_corner(v); turned=[abs(datum[i]-(v.umax,v.vmax)[i])<1e-9 for i in (0,1)]      # from the partner view's edges (DRAWING-RULES 65)
            if spec.get('datum_center'): turned=[False,False]; datum=np.array([(v.umin+v.umax)/2,(v.vmin+v.vmax)/2])
            for vec,vals_ in ((v.r,[datum[0]]+ux),(v.u,[datum[1]]+uy)):   # the model positions these lines give (sizes_missing)
                k=int(np.argmax(np.abs(vec)))
                if abs(abs(vec[k])-1)<1e-6: sh.size_cover['XYZ'[k]]+=(q_:=[float(q*vec[k]) for q in vals_]); sh.view_cover[vn]['XYZ'[k]]+=q_
            ax_side=spec.get('ord_x_side',{}).get(vn,'below'); ay_side=spec.get('ord_y_side',{}).get(vn,'left')
            atx=side_pos(v,ax_side); aty=side_pos(v,ay_side)
            HC=np.array([v.uv(p) for p in ordpts.get(vn,[])]).reshape(-1,2); lines=v.drawn_lines()
            ends=[[v.uv(e) for e in s_['ends']] for s_ in slot_list() if abs(abs(v.c@feat.AX[s_['axis']])-1)<1e-6]      # a slot's two radius centres are one feature
            one_feature=lambda q:next((('slot',n) for n,ee in enumerate(ends) if any(np.linalg.norm(q-e)<.01 for e in ee)),(round(float(q[0]),3),round(float(q[1]),3)))
            reach=[[],[]]      # where the values stand: a spread group can reach past the view
            for i,at,side,vals_ in ((0,atx,ax_side,[datum[0]]+ux),(1,aty,ay_side,[datum[1]]+uy)):
                if len(vals_)==1 and ((vn in {q_[0] for q_ in spec.get('_path') or ()} and all(k==1-i for k in one)) or spec.get('ord_at') or spec.get('_profile') or (sh.posts and ord_on and along(vn,i) in sh.posts['full'])): continue      # a section that places holes one way only: no lone 0 the other way
                j=1-i; up=side in ('above','right'); near=max if up else min; far=min if up else max
                seen=[];PP=[];VV=[];mid=set()
                for c in vals_:      # each line stops at the first feature it places, the hole centre nearest its value; the value counts the ones that share it (DRAWING-RULES 62a, 62b)
                    val=datum[i]-c if turned[i] else c-datum[i]
                    if any(abs(val-q)<0.005 for q in seen): continue
                    hs=[q[j] for q in HC if abs(q[i]-c)<0.01]; es=[q[j] for q in uvs if abs(q[i]-c)<0.01]
                    nn=len({one_feature(q) for q in HC if abs(q[i]-c)<0.01})
                    if hs: q=near(hs); mid.add(len(PP))
                    elif (ts:=[e[j] for w,ends in sh.text_lines if w==vn for e in ends if abs(e[i]-c)<1e-4]): q=near(ts); mid.add(len(PP))      # it runs into the line under a text
                    elif es: q=near(es)
                    else: q=None      # the 0 line: the part's own edge, never the corner of the view's box
                    p=np.zeros(2); p[i]=c
                    if q is None and abs(c-(v.umax,v.vmax)[i] if turned[i] else c-(v.umin,v.vmin)[i])<1e-6: pg=v.edge_point('hv'[i],'max' if turned[i] else 'min',side)
                    else: p[j]=q if q is not None else (v.vmax if up else v.vmin) if i==0 else (v.umax if up else v.umin); pg=v.uv2pg(p)
                    seen.append(val); PP.append(pg); VV.append(dwg.counted(nn,size_at(vn,'XY'[i],val)))
                reach[i]=ordinate(sh,PP,'xy'[i],None,at,VV,lines=lines,centers=mid)
            (xa,xb),(ya,yb)=((min([a,*r_]),max([b,*r_])) for a,b,r_ in ((x0_,x1_,reach[0]),(y0_,y1_,reach[1])))
            occ.add((xa,min(y1_,atx-4),xb,atx+16) if ax_side=='above' else (xa,atx-16,xb,max(y0_,atx+4)))
            occ.add((aty-14,ya,min(x0_,aty+3),yb) if ay_side=='left' else (max(x1_,aty-3),ya,aty+14,yb))
    # radii
    sh.radii_not_shown=[]; sh.radii_far=[]; sh.radii_on=set(); sh.radii_off=[]; sh.radii_hidden=[]
    rlist=[]
    if cuts: rgroups={k:q for k,ii in rgroups.items() if (q:=[i for i in ii if not cuts.arc(i['face'],feat.AX[k[0]])])}      # the corners and round ends of cut-outs
    bend_in=set()      # bent sheet metal: a bend's two arcs get no leader; note 2 and the bend table give the inside radius (rule 54a)
    _sm=spec.get('sheet_metal') or {}; t_sm=(_sm.get('_g') or {}).get('t_mm')
    if process_kind(spec.get('process'))=='bent' and t_sm:
        off=lambda i,o,ax:np.linalg.norm((d:=np.asarray(i['base'],float)-np.asarray(o['base'],float))-(d@feat.AX[ax])*feat.AX[ax])
        for (ax,ri),ins_ in list(rgroups.items()):
            for (ax2,ro),outs_ in list(rgroups.items()):
                if ax2!=ax or abs(ro-ri-t_sm)>0.02: continue
                pairs=[(i,o) for i in ins_ if i['face'].get('concave') for o in outs_ if not o['face'].get('concave') and off(i,o,ax)<0.02]
                gone={id(o) for _,o in pairs}|({id(i) for i,_ in pairs} if _sm.get('_r') is not None and abs(ri-_sm['_r'])<0.02 else set())
                bend_in|={id(i) for i,_ in pairs}-gone      # a bend that differs from the note: its inside radius, inside the bend
                rgroups[(ax,ri)]=[i for i in rgroups[(ax,ri)] if id(i) not in gone]; rgroups[(ax,ro)]=[o for o in rgroups[(ax,ro)] if id(o) not in gone]
        rgroups={k:q for k,q in rgroups.items() if q}
    for (ax,rr),inst in sorted(rgroups.items()):   # an inside and an outside radius of one size are two callouts (DRAWING-RULES 54)
        ins=[i for i in inst if i['face'].get('concave')]; outs=[i for i in inst if not i['face'].get('concave')]
        if ins and outs and rr not in spec.get('radius_text',{}): rlist+=[(ax,rr,ins,'in'),(ax,rr,outs,'out')]      # told apart by where each leader ends, never by a word (51)
        else: rlist.append((ax,rr,inst,''))
    sh.radii_drawn=[]; radd=spec.get('_radii_add') or ()      # called out here because this sheet's view of them is larger (54b)
    for ax,rr,inst,io in rlist:
        if not ((ax,rr,io) in radd or (spec.get('radii') is not False and proc=='machined' and spec.get('hole_callouts',True))):
            if spec.get('radii') is not False and proc=='machined' and rr not in spec.get('skip_radii',[]) and spec.get('radius_text',{}).get(rr)!='skip':      # left out with the hole callouts: said, never dropped in silence
                ends=[(s_['axis'],e,s_['r']) for s_ in feat.slots(solid) for e in s_['ends']]; free=[i for i in inst if not any(ax==a_ and np.linalg.norm(i['face']['base']-e)<.02 and abs(min(i['face']['segs'])-r_)<.01 for a_,e,r_ in ends)]
                if free: sh.radii_off.append(dict(view=VIEW_FOR_AXIS[ax],radius=dlen(min(free[0]['face']['segs']),kind='radius'),count=len(free)))      # a slot's own ends are checked with the slot (53)
            continue
        if (ax,rr,io) in (spec.get('_radii_skip') or ()): continue
        if rr in spec.get('skip_radii',[]): continue
        main=VIEW_FOR_AXIS[ax]; key=(ax,rr,io); ronly=spec.get('_radii_only')
        if (main not in V and ronly is None) or (ronly is not None and key not in ronly): continue      # an added sheet may leave the standard view off
        def tip_in(v,i):
            """leader tip on the middle part of the arc where the arc itself is drawn in this view, or None. Points come
            from the arc's own faces, never its two ends: an end is tangent to a straight edge, so a covered corner (a
            rounded base corner under a square upright) would pass on the straight edge (the owner 2026-12-22, HB-101)."""
            for f in i['face'].get('faces') or []:
                for u in (0.5,0.4,0.6,0.3,0.7):
                    try: p=np.array(tuple(f.position_at(u,0.5))); q=v.P(p); n=np.array(tuple(f.normal_at(Vector(*p))))
                    except Exception: continue
                    if on_visible(v,q) and not _covered(spec,solid,p+.02*n,v.c): return q
            return None
        shows=lambda vn:_seen_once([(i,t) for i in inst for t in [tip_in(V[vn] if vn in V else _probe(spec,solid,vn),i)] if t is not None])
        # a count is of what its view shows (the owner, 2026-12-26; rule 54): the view of the arcs' axis when it shows them all, else the
        # one looking the other way when that one does, else each view counts its own and none is counted twice
        m=shows(main); plan=[(main,m)]
        if len(m)<len(inst):
            o=shows(OPPOSITE[main]); got_={id(i) for i,_ in m}
            plan=[(OPPOSITE[main],o)] if len(o)==len(inst) else [(main,m),(OPPOSITE[main],[(i,t) for i,t in o if id(i) not in got_])]
        rm0=min(inst[0]['face']['segs']); left=len(inst)-sum(len(c) for _,c in plan)
        if left and ronly is None: sh.radii_not_shown.append(q_:=dict(view=main,radius=dlen(rm0),count=left)); said_i={id(i) for _,c in plan for i,_ in c}; sh.radii_hidden.append((q_,[i['face']['id'] for i in inst if id(i) not in said_i]))      # no view can show them: listed, never counted
        ovt=spec.get('radius_text',{}).get(rr)
        if ovt=='skip': continue
        for vn,cand in plan:
            if not cand or (ronly is not None and vn==main): continue      # an added sheet: sheet 1 has what the standard view shows
            if vn not in V: sh.radii_far.append(dict(want=vn,key=key,radius=dlen(rm0),count=len(cand))); continue      # the view that shows them is added
            v=V[vn]; cpg=np.array([v.cx,v.cy])
            pick,tip=max(cand,key=lambda it:(it[1]-cpg)@np.array([-1,1.0]))
            rm=min(pick['face']['segs'])
            with placed(view=vn): own='R'+dlen(rm,kind='radius')
            if ovt and (w:=typed_differs(ovt,[rm],'R')): note_wrong(ovt,'R'+w,own)
            nn=len(cand); t=(f"{nn}X " if nn>1 and not _re.match(r'\d+X ',ovt or '') else '')+(ovt or own)      # the count first, as on every callout (rule 54)
            sh.radii_on.add(vn); sh.radii_drawn.append(dict(key=key,view=vn,page_r=rm*v.scale))
            mid_=v.P(pick['base']+pick['t']*feat.AX[ax])      # the dimensioned radius shows its centre (54b)
            if spec.get('center_marks',True) and not any(np.linalg.norm(mid_-q)<0.5 for q in marked[vn]): radius_mark(sh,mid_,rm*v.scale); marked[vn].append(mid_)
            if id(pick) in bend_in:      # a bend's inside radius: text and leader in the open side of the bend, off the part (rule 54a)
                b=pick['base']+pick['t']*feat.AX[ax]; air=v.P(b)-tip
                if np.linalg.norm(air)>1e-6:
                    air=air/np.linalg.norm(air); pending.append((v,tip,t,air[0]>0,None,air)); continue
            pending.append((v,tip,t,tip[0]>v.cx,None))
    # modeled chamfers: dimensioned in the view that faces them, unless the user said they are a break-all-edges callout
    # (spec 'break_edges', the user's own words); unmodeled edges get nothing (DRAWING-RULES 19, the owner 2026-12-22)
    sh.chamfers=[]; sh.faceted_edges=[]; sh.chamfers_hidden=[]; sh.chamfers_far=[]; sh.chamfers_on=set()
    if spec.get('chamfers',True) is not False:
        cg=defaultdict(list); facets=[]
        chs=feat.chamfers(solid,spec.get('chamfer_max',6.0),facets)
        sh.faceted_edges=[dict(view=VIEW_FOR_AXIS[a],facets=k) for a,k in sorted(Counter(c['axis'] for c in facets).items())]
        for r in sh.faceted_edges:
            print(f"NOTE: {spec.get('pn')}: {r['facets']} short flats along curved edges ({r['view']} view) are not chamfers: no callouts")
        t_sm=((spec.get('sheet_metal') or {}).get('_g') or {}).get('t_mm')   # sheet metal: the cut edge of a slanted flange is no chamfer
        for c in chs:
            if t_sm and c['w']>.9*t_sm: continue
            l1,l2=sorted(c['legs'].values())
            with placed(view=VIEW_FOR_AXIS[c['axis']],name='chamfer'): t=f"{dlen(l1)} X {dang(45)}" if abs(l1-l2)<0.01 else f"{dlen(l1)} X {dlen(l2)}"
            cg[(c['axis'],t)].append(c)
        for (ax,t),inst in sorted(cg.items()):
            vn=VIEW_FOR_AXIS[ax]; sh.chamfers.append(dict(view=vn,text=t,count=len(inst)))
            conly=spec.get('_chamfers_only')
            if spec.get('break_edges') or (vn not in V and conly is None): continue      # an added sheet may leave the standard view off
            if any(float(x)==0 for x in t.split(' X ') if '°' not in x):      # rounds to nothing at the sheet's decimals
                sh.chamfers[-1].update(shown=False,why='too small to print'); continue
            if conly is not None and (ax,t) not in conly: continue
            def seen(k,c):
                v=V[k] if k in V else _probe(spec,solid,k); q=v.P(c['c'])
                try: n=np.array(tuple(c['face'].normal_at(Vector(*c['c']))))
                except Exception: n=np.zeros(3)
                return q if on_visible(v,q) and not _covered(spec,solid,c['c']+.02*n,v.c) else None
            shows=lambda k:_seen_once([(c,q) for c in inst for q in [seen(k,c)] if q is not None])
            m=shows(vn); o=shows(OPPOSITE[vn]) if len(m)<len(inst) else []; got_={id(c) for c,_ in m}
            plan=[(OPPOSITE[vn],o)] if len(o)==len(inst) else [(vn,m),(OPPOSITE[vn],[(c,q) for c,q in o if id(c) not in got_])]
            left=len(inst)-sum(len(c) for _,c in plan)      # a count is of what its view shows (the owner, 2026-12-26; rule 54)
            if left==len(inst): sh.chamfers[-1]['shown']=False; continue
            if left and conly is None: sh.chamfers[-1]['not_shown']=left; sh.chamfers_hidden.append((vn,t,left))      # no view can show them: listed, never counted
            for k,vis in plan:
                if not vis or (conly is not None and k==vn): continue      # an added sheet: sheet 1 has what the standard view shows
                if k not in V: sh.chamfers_far.append(dict(want=k,key=(ax,t),text=t,count=len(vis))); continue      # the view that shows them is added
                v=V[k]; cpg=np.array([v.cx,v.cy]); c,tip=max(vis,key=lambda cq:(cq[1]-cpg)@np.array([1,1.0]))
                nn=len(vis); pending.append((v,tip,(f"{nn}X " if nn>1 else '')+t,tip[0]>v.cx,None)); sh.chamfers_on.add(k)
    for t,at_,mid_,r_ in troughs.on_section(V,secslot,spec.get('_trough_cut')):      # the radius of a groove, in the section across it (54c)
        pending.append((V[secslot],at_,t,at_[0]>V[secslot].cx,None)); radius_mark(sh,mid_,r_)
    pending+=texts
    place_leaders(sh,occ,pending,ymin=view_floor(sheet_no))
    if sheet_no==1 and spec.get('_build_dir') is not None:
        sh.build_mark=build_mark(sh,V,spec['_build_dir'],_obstacles(sh),keepouts(sheet_no,revrows),73 if spec.get('notes') else view_floor(1),spec.get('pn'))
    info=dict(info0,scale=scale_str(s))
    frame(sh,info,sheet_no,n_sheets)
    if revrows is not None:
        nb=overlap_warnings(sh,rlr)
        if nb: warned('13a',f"{nb} view/dim lines run into the rev log table",spec['pn'])
    notes=list(spec.get('notes',[]))
    if notes: notes_block(sh,14,72,notes,h=2.3,width=128)   # a sheet with no notes has no NOTES block (DRAWING-RULES 56)
    for dt in spec.get('details',[]):
        draw_detail(sh,V[dt['parent']],snapped_detail(solid,dt))
    # section caption: its letters right above the view, over what stands there, a detail's letter too (ISO 128-3, 6.2.3; DRAWING-RULES 67)
    if sec and secslot in V:
        v=V[secslot]
        dwg.caption_above(sh,v.cx,v.bbox()[3],sec['label'],_obstacles(sh))
    sv=spec.get('aux_views')
    if spec.get('hole_callouts',True) if sv is None else sv:     # auxiliary views: holes no standard view looks straight at (DRAWING-RULES 21c)
        given=defaultdict(list)      # angles the spec dimensions itself
        for r_ in recs:
            if r_.get('legs'):
                a_,b_=(V[r_['view']].uv(q)-V[r_['view']].uv(r_['points'][0]) for q in r_['legs']); given[r_['view']].append(dimview._angle(a_,b_))
        auxview.draw(sh,V,solid,spec,proc,keepouts(sheet_no,revrows),secslot,given)
    break_at_text(sh)
    import tabletags; sh.htable_tags_off=tabletags.check(sh,V,recs)      # on everything this sheet draws (DRAWING-RULES 52)
    import draftcheck      # drafting practice (DRAWING-RULES 109); a warning, never a fail
    try: sh.drafting_warnings=draftcheck.sheet(sh,V,recs,spec,solid,secslot)
    except Exception as e:      # never lose a drawing over the check itself
        print(f"WARNING: {spec.get('pn')}: drafting check failed on sheet {sheet_no}: {e!r}")
        sh.draft=None; sh.drafting_warnings=[draftcheck.failed(e)]
    if spec.get('hole_callouts',True): sh.drafting_warnings+=draftcheck.unread_steps(spec)
    sh.drafting_warnings+=draftcheck.hidden_chamfers(sh.chamfers_hidden)
    sh.drafting_warnings+=getattr(sh,'aux_warnings',[])
    sh.drafting_warnings+=[draftcheck._entry('21c','angled_hole_on_oval',vn,t,fix=f"{was}: a standard view shows this hole as an oval, so it can't be "
                                             "sized there: the auxiliary view, or a section through it, gives the size") for vn,t,was in ovals]
    return sh,V,s,info

def nothing_small(lines,c,R):
    """a detail circle with nothing in it to enlarge: bare, or only one straight edge that runs right across (DRAWING-RULES 68)."""
    if not lines: return True
    P=np.vstack(lines); c=np.asarray(c,float)[:2]; d=P-P[0]; far=d[np.argmax((d**2).sum(1))]; L=np.hypot(*far)
    if L<1e-9: return True
    t=d@far/L; a=P[0]+far/L*t.min(); b=P[0]+far/L*t.max()
    return bool(np.abs(d[:,0]*far[1]-d[:,1]*far[0]).max()/L<.01*R and min(np.hypot(*(a-c)),np.hypot(*(b-c)))>.98*R)

def _detail_body(sh,pv,dt,px,py):
    """the enlarged view of a detail at page (px, py): geometry clipped to its circle, its own named ordinates, feature
    tags, angle and linear dims in the detail's scale, then its caption above all of them (DRAWING-RULES 68, 71, 73)."""
    import partdims
    c=np.asarray(dt['center'],float); R=dt['radius']; sc=dt['scale']; lab=dt['label']
    cu=pv.uv(c); circ=SPoint(cu).buffer(R,64)
    T=lambda q:(px+(q[0]-cu[0])*sc,py+(q[1]-cu[1])*sc)
    for loops in pv.hatches:
        try: poly=SPoly(loops[0],loops[1:]).buffer(0).intersection(circ)
        except Exception: continue
        polys=[poly] if poly.geom_type=='Polygon' else [g for g in getattr(poly,'geoms',[]) if g.geom_type=='Polygon']
        for g in polys:
            if g.is_empty: continue
            sh.hatch([[T(q) for q in g.exterior.coords]]+[[T(q) for q in i.coords] for i in g.interiors])
    seen=[]
    for p,sty in pv.lines(sc):       # a detail shows its parent view's display mode (DRAWING-RULES 14)
        if len(p)<2: continue
        ls=SLine(p).intersection(circ)
        geoms=[ls] if ls.geom_type=='LineString' else list(getattr(ls,'geoms',[]))
        for g in geoms:
            if g.geom_type=='LineString' and len(g.coords)>1: sh.pl([T(q) for q in g.coords],sty); seen.append(np.asarray(g.coords,float)[:,:2])
    if nothing_small(seen,cu,R) and not any(dt.get(k) for k in ('dims','ords','angs','radii','tags')): sh.details_empty=[w for w in getattr(sh,'details_empty',[]) if w['detail']!=lab]+[dict(detail=lab,view=dt['parent'])]
    sh.circle((px,py),R*sc,'thin'); bb_=(px-R*sc,py-R*sc,px+R*sc,py+R*sc)
    scales.view_box(sh,f'detail {lab}',bb_); scales.note(sh,f'DETAIL {lab}',sc,[bb_])
    UV=lambda q:pv.uv(np.asarray(q,float))
    P=lambda q:np.array(T(UV(q)))
    Rd=R*sc; box=(px-Rd,py-Rd,px+Rd,py+Rd)
    for g in dt.get('ords') or []:      # (axis, side, origin, [(point, name), ...], {'tier', 'origin_name'})
        axis,side,origin,items=g[:4]
        with placed(view=lab): partdims.ord_group(sh,P,UV,box,axis,side,origin,items,dict(g[4]) if len(g)>4 else {})
    for t in dt.get('tags') or []:      # (text, point, (dx, dy) page mm)
        text,q=t[:2]; dx,dy=t[2] if len(t)>2 else (0.0,0.0); qq=P(q)
        sh.txt(qq[0]+dx,qq[1]+dy,text,h=2.2,ha='center',va='center')
    if dt.get('radii'):
        with placed(view=lab): troughs.draw_radii(sh,P,dt['radii'],px,Rd,lambda r:'R'+dlen(r,kind='radius'))
    for a in dt.get('angs') or []:      # (vertex, p1, p2, {'r', 'text'})
        vx,p1,p2=a[:3]; q=P(vx)
        with placed(view=lab): partdims.ang(sh,q,[P(p1)-q,P(p2)-q],dict(a[3]) if len(a)>3 else {})
    for d in dt.get('dims',[]):
        _,p1,p2,orient,off=d[:5]; text=d[5] if len(d)>5 else ''
        L=abs((pv.uv(p2)-pv.uv(p1))[0 if orient=='h' else 1]); own=size_at(lab,'X' if orient=='h' else 'Y',L,exact=not across(p1,p2)[0 if orient=='h' else 1])
        if text and (w:=typed_differs(text,[L])): note_wrong(text,w,own)
        text=text or own
        a=np.array(T(pv.uv(p1))); b=np.array(T(pv.uv(p2)))
        # off < 0 puts the dim below ('h') or left ('v') of the two points; > 0 above or right
        at=(min(a[1],b[1])-abs(off) if off<0 else max(a[1],b[1])+off) if orient=='h' else (min(a[0],b[0])-abs(off) if off<0 else max(a[0],b[0])+off)
        dim_lin(sh,a,b,orient,at,text)
    dwg.caption_above(sh,px,py+Rd,f"{dt.get('caption') or lab} ({scale_str(sc)})",_obstacles(sh,hatch=False))      # ISO 128-3, 4.12

BUILD_MARK=(34.0,13.0)      # room the build direction mark takes, along and across its arrow (mm)

def build_mark(sh,V,vec,obstacles,keep,floor,pn=None):
    """the build direction of a 3D print (DRAWING-RULES 58c): an arrow marked Z with the words BUILD DIRECTION, beside the view that
    sees the direction side on (front first), where nothing else stands. Returns the view's name."""
    L,Wd=BUILD_MARK
    for nm in ('front','right','top','left','back','bottom'):
        if nm not in V: continue
        v=V[nm]; d=np.array([vec@v.r,vec@v.u])
        if np.linalg.norm(d)<0.999 or min(abs(d))>1e-6: continue
        vert=abs(d[1])>abs(d[0]); w,h=(Wd,L) if vert else (L,Wd); x0,y0,x1,y1=v.bbox(); spots=[]
        for g in (8,14,22,32,44,58,74,92):
            for t in (0.5,0.2,0.8,0.0,1.0):
                spots+=[(x0-g-w,y0+(y1-y0-h)*t),(x1+g,y0+(y1-y0-h)*t),(x0+(x1-x0-w)*t,y1+g),(x0+(x1-x0-w)*t,y0-g-h)]
        for a,b in spots:
            r=(a,b,a+w,b+h)
            if a<FRAME_M+4 or b<floor or a+w>PW-FRAME_M-4 or b+h>PH-FRAME_M-4: continue
            if any(r[0]<k[2] and r[2]>k[0] and r[1]<k[3] and r[3]>k[1] for _,k in keep): continue
            if any(sbox(a-1.5,b-1.5,a+w+1.5,b+h+1.5).intersects(o) for o in obstacles): continue
            if vert:
                up=d[1]>0; xa=a+2.5; tail,tip=((xa,b+0.5),(xa,b+h-0.5)) if up else ((xa,b+h-0.5),(xa,b+0.5))
                sh.line(tail,tip,'thin'); sh.arrow(tip,tail)
                sh.txt(xa+3,tip[1],'Z',h=3.5,ha='left',va='top' if up else 'bottom',bold=True)
                sh.txt(xa+3,tail[1],'BUILD\nDIRECTION',h=2.3,ha='left',va='bottom' if up else 'top')
            else:
                right=d[0]>0; ya=b+2.5; tail,tip=((a+0.5,ya),(a+w-0.5,ya)) if right else ((a+w-0.5,ya),(a+0.5,ya))
                sh.line(tail,tip,'thin'); sh.arrow(tip,tail)
                sh.txt(tip[0],ya+3,'Z',h=3.5,ha='right' if right else 'left',va='bottom',bold=True)
                sh.txt(tail[0],ya+3,'BUILD DIRECTION',h=2.3,ha='left' if right else 'right',va='bottom')
            sh.rects.append(r)
            return nm
    raise LayoutOverlap(f"{pn}: no room on sheet 1 for the build direction mark beside a view that sees the build direction side on; "
                        "give the views more room (a smaller scale) or show a view along another axis (DRAWING-RULES 58c)")

def _obstacles(sh,hatch=True):
    """what a detail and its leader must not touch: lines (ordinate extension lines excepted: a leader may cross them),
    hatches (hatch=False: not those), triangles, text (ordinate values and names included) and reserved boxes."""
    from shapely.geometry import box as sbox
    G=[]; skip=getattr(sh,'ord_lines',set())
    for it in sh.items:
        if it[0]=='pl' and len(it[1])>1:
            if id(it) in skip: continue
            p=it[1]; G.append(SLine(np.vstack([p,p[:1]]) if it[3] else p))
        elif it[0]=='ha' and hatch:
            try: G.append(SPoly(it[1][0]).buffer(0))
            except Exception: pass
        elif it[0]=='tri': G.append(SPoly(it[1]))
        elif it[0]=='tx' and str(it[3]).strip(): G.append(text_shape(it))
    for r in sh.rects: G.append(sbox(*r))
    return G

def letter_box(q): return sbox(q[0]-2.2,q[1]-2.7,q[0]+2.2,q[1]+2.7)      # a detail's letter at page point q

def on_hatch(sh,bx):
    """does this page box lie on a cut face's hatching?"""
    return any(SPoly(it[1][0],it[1][1:]).buffer(0).intersects(bx) for it in sh.items if it[0]=='ha' and len(it[1][0])>2)

def open_hatch(sh,bx):
    """leave the hatching out of this page box, so a letter on a cut face reads; the part's own lines stay."""
    out=[]
    for it in sh.items:
        if it[0]!='ha' or len(it[1][0])<3 or not (p:=SPoly(it[1][0],it[1][1:]).buffer(0)).intersects(bx): out.append(it); continue
        g=p.difference(bx); out+=[('ha',[np.asarray(r.coords,float) for r in (q.exterior,*q.interiors)],*it[2:]) for q in getattr(g,'geoms',[g]) if q.geom_type=='Polygon' and not q.is_empty]
    sh.items[:]=out

def draw_detail(sh,pv,dt):
    from shapely.strtree import STRtree
    from shapely.geometry import box as sbox
    from dwg import PW,PH
    dt=dict(dt); R0=dt['radius']; Rd0=R0*dt['scale']; asked=dt['scale']
    # a small detail circle is grown to min_pg_r page mm on the parent (default 5.0; 2.5 to 3.5 suits small 4:1 details), and
    # when that makes the enlarged view too big its scale is lowered: never silently (DRAWING-RULES 68)
    dt['radius']=max(R0,dt.get('min_pg_r',5.0)/pv.scale)
    if isinstance(asked,scales.Typed): dt['radius']=max(R0,min(dt['radius'],max(Rd0,22)/asked))      # a typed scale stays: the circle grows only as far as it lets it (44b)
    elif dt['radius']*dt['scale']>max(Rd0,22):
        tgt=max(Rd0,22)/dt['radius']; dt['scale']=pick_scale(tgt)
    if dt['scale']!=asked:
        rec=dict(detail=dt['label'],asked=scale_str(asked),printed=scale_str(dt['scale']),min_pg_r=dt.get('min_pg_r',5.0))
        if not hasattr(sh,'detail_scale_changed'): sh.detail_scale_changed=[]
        sh.detail_scale_changed.append(rec)
        print(f"WARNING: detail {dt['label']}: asked {rec['asked']}, printed {rec['printed']}: the circle grew to min_pg_r "
              f"{rec['min_pg_r']} page mm; give a smaller 'min_pg_r' (2.5 to 3.5 suits small 4:1 details) or a smaller "
              "'radius' to keep the scale (DRAWING-RULES 68)")
    R=dt['radius']; sc=dt['scale']; lab=dt['label']
    cu=pv.uv(np.asarray(dt['center'],float)); cpg=np.asarray(pv.uv2pg(cu),float); Rp=R*pv.scale
    if dt.get('at'):
        return _detail_at(sh,pv,dt,cpg,Rp)
    G=_obstacles(sh); tree=STRtree(G)
    def hit(g,buf=0.0):
        gg=g.buffer(buf) if buf else g
        return any(G[k].intersects(gg) for k in tree.query(gg))
    tmp=Sheet(); _detail_body(tmp,pv,dt,0.0,0.0)
    P=np.vstack([it[1] for it in tmp.items if it[0]=='pl']+[np.array([[r[0],r[1]],[r[2],r[3]]]) for r in tmp.rects]
                +[np.array([[b[0],b[1]],[b[2],b[3]]]) for b in (_text_box(it) for it in tmp.items if it[0]=='tx')])
    fx0,fy0=P.min(0); fx1,fy1=P.max(0); Rd=R*sc
    FP=[]
    for px in np.arange(16,PW-16,3.0):
        for py in np.arange(16,PH-16,3.0):
            fp=(px+fx0-2,py+fy0-2,px+fx1+2,py+fy1+2)
            if fp[0]<13 or fp[1]<13 or fp[2]>PW-13 or fp[3]>PH-13: continue
            if SPoint(cpg).buffer(Rp+2).intersects(sbox(*fp)): continue
            if not hit(sbox(*fp)): FP.append(np.array([px,py]))
    # first-leg options: straight from circle (via=None) or a dogleg through a clear point
    legs=[]
    for ang in np.linspace(0,2*np.pi,48,endpoint=False):
        u=np.array([np.cos(ang),np.sin(ang)]); a=cpg+u*(Rp+0.3)
        for L in np.arange(6,90,3):
            if hit(SLine([cpg+u*(Rp+1.2),a+u*L]),1.5): break
            legs.append((a,a+u*L,L))
    best=None
    for c in FP:
        d=c-cpg; Ld=np.linalg.norm(d); u=d/Ld
        if Ld>Rp+Rd+8:
            a=cpg+u*(Rp+0.3); b=c-u*(Rd+0.3)
            if (best is None or Ld<best[0]) and not hit(SLine([cpg+u*(Rp+1.2),c-u*(Rd+1.0)]),1.5):
                best=(Ld,c,[a,b])
    if best is None:
        for c in FP:
            for a,v,L in legs:
                d=c-v; Ld=np.linalg.norm(d)
                if Ld<Rd+6: continue
                cost=L+Ld+15
                if best is not None and cost>=best[0]: continue
                u=d/Ld
                if hit(SLine([v,c-u*(Rd+1.0)]),1.5): continue
                best=(cost,c,[a,v,c-u*(Rd+0.3)])
    if best is None:
        # 3-segment fallback: circle -> v1 -> v2 (axis-aligned) -> detail
        legs2=[]
        for a,v,L in legs[::2]:
            for w in ([1,0],[-1,0],[0,1],[0,-1]):
                w=np.array(w,float)
                for L2 in np.arange(6,150,6):
                    if hit(SLine([v,v+w*L2]),1.5): break
                    legs2.append((a,v,v+w*L2,L+L2))
        FPs=sorted(FP,key=lambda c:np.linalg.norm(c-cpg))[:600]
        for c in FPs:
            for a,v,v2,L in legs2:
                d=c-v2; Ld=np.linalg.norm(d)
                if Ld<Rd+6: continue
                cost=L+Ld+30
                if best is not None and cost>=best[0]: continue
                u=d/Ld
                if hit(SLine([v2,c-u*(Rd+1.0)]),1.5): continue
                best=(cost,c,[a,v,v2,c-u*(Rd+0.3)])
    if best is None and dt.get('inside'):      # a detail the engine adds in the middle of a cut (DRAWING-RULES 21e): its leader has to leave through its own view's lines, and crosses nothing else
        vb=sbox(*pv.bbox()).buffer(1.0); far=[g for g in G if not vb.contains(g)]; ftree=STRtree(far)
        for c in sorted(FP,key=lambda c:np.linalg.norm(c-cpg)):
            d=c-cpg; Ld=np.linalg.norm(d); u=d/Ld
            if Ld<=Rp+Rd+8: continue
            run=SLine([cpg+u*(Rp+1.2),c-u*(Rd+1.0)]).buffer(1.5)
            if not any(far[k].intersects(run) for k in ftree.query(run)): best=(Ld,c,[cpg+u*(Rp+0.3),c-u*(Rd+0.3)]); break
    if best is None:
        raise RuntimeError(f"no clear spot for detail {lab}: give the detail 'at': (x, y), its page centre (DRAWING-RULES 68)")
    _,c,path=best; px,py=c; u=(path[1]-path[0]); u=u/np.linalg.norm(u)
    sh.circle(cpg,Rp,'detail')
    sh.pl(path,'thin')
    # label on the parent circle, away from leader and geometry
    ins=bool(dt.get('inside')); G2=_obstacles(sh,hatch=False); tree2=STRtree(G2); bestl=None      # clear of every line first, then clear of the hatch; the hatch is left out behind a letter that must stand on it
    for ang in np.linspace(0,2*np.pi,24,endpoint=False):
        v=np.array([np.cos(ang),np.sin(ang)])
        if v@u>0.5: continue
        q=cpg+v*(Rp+(4.2 if ins else 3.2)); m=1.0 if ins else 0.0
        bx=sbox(q[0]-2.2-m,q[1]-2.7-m,q[0]+2.2+m,q[1]+2.7+m)
        n=sum(G2[k].intersects(bx) for k in tree2.query(bx))
        sc_=n*100+30*(not ins and on_hatch(sh,bx))-(v@np.array([0.6,0.8]))
        if bestl is None or sc_<bestl[0]: bestl=(sc_,q)
    if not ins: open_hatch(sh,letter_box(bestl[1]))
    sh.txt(*bestl[1],lab,h=4.5,bold=True,bg=ins)
    _detail_body(sh,pv,dt,px,py)
    dt['_placed']=(px,py)

def _detail_at(sh,pv,dt,cpg,Rp):
    """a detail placed by the spec (dt['at'] = page centre of the enlarged view), for when the placer finds no clear spot
    (DRAWING-RULES 68): the circle on the parent, a straight leader from its edge to the detail, the letter beside the circle
    (dt['lab_off'] = page offset from the circle centre, default above-left), then the detail body."""
    Rd=dt['radius']*dt['scale']
    c=np.asarray(dt['at'],float); u=(c-cpg)/np.linalg.norm(c-cpg)
    sh.circle(cpg,Rp,'detail')
    sh.pl([cpg+u*(Rp+0.3),c-u*(Rd+0.3)],'thin')
    lo=dt.get('lab_off',(-(Rp+3.2)*0.7,(Rp+3.2)*0.7))
    q=(cpg[0]+lo[0],cpg[1]+lo[1]); open_hatch(sh,letter_box(q)); sh.txt(*q,dt['label'],h=4.5,bold=True)
    _detail_body(sh,pv,dt,c[0],c[1])
    dt['_placed']=tuple(c)
