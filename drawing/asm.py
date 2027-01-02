import math, numpy as np, textwrap
from build123d import *
from scipy.spatial import cKDTree
import dwg
from dwg import *
from dwg import _tw, write_checks
from part import text_rect, Occ
import sheetrefs as SR
import steps as _ST
import explode as _EX
import balloonroom as _BR
import balloonlayout as _BL
import offparts

def load_children(path):
    s=import_step(path); out={}
    for c in s.children:
        out.setdefault(c.label,[]).extend(c.solids())
    return out

def shapes_bb(shs):
    c=Compound(list(shs)); return c.bounding_box()

def sample_pts3d(shs,n_per_edge=6,maxe=3000,step=None,maxpts=4000):
    """points on the edges of shs. step=None: n_per_edge per edge (legacy); step=mm: spaced along each edge
    (dense, so a short visible edge of a part is still found), capped near maxpts per call."""
    pts=[]
    if step:
        out=[_edge_samples(s,step,maxpts) for s in shs]
        out=[o for o in out if len(o)]
        return np.vstack(out) if out else np.zeros((0,3))
    for s in shs:
        es=s.edges()
        st=max(1,len(es)//maxe)
        for e in es[::st]:
            try:
                for t in np.linspace(0,1,n_per_edge): pts.append(tuple(e.position_at(t)))
            except Exception: pass
    return np.array(pts) if pts else np.zeros((0,3))

_SAMPLES={}    # id(shape) -> (shape, step, points): edge samples are reused across views and sheets
_MOVED={}      # id(moved copy) -> (moved copy, original shape, offset vector), from exploded_shapes

def _edge_samples(s,step,maxpts):
    """points every ~step mm along every edge of one shape (OCCT, no Python per-parameter calls); cached."""
    mv=_MOVED.get(id(s))
    if mv is not None and mv[0] is s: return _edge_samples(mv[1],step,maxpts)+np.asarray(mv[2],float)
    hit=_SAMPLES.get(id(s))
    if hit is not None and hit[0] is s and hit[1]==step: return hit[2]
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GCPnts import GCPnts_AbscissaPoint
    es=s.edges(); ad=[]
    for e in es:
        try: c=BRepAdaptor_Curve(e.wrapped); ad.append((c,GCPnts_AbscissaPoint.Length_s(c)))
        except Exception: pass
    L=sum(l for _,l in ad) or 1.0; st=max(step,L/maxpts); pts=[]
    for c,l in ad:
        n=max(3,int(l/st)+1); f,g=c.FirstParameter(),c.LastParameter()
        for t in np.linspace(f,g,n):
            p=c.Value(t); pts.append((p.X(),p.Y(),p.Z()))
    P=np.array(pts) if pts else np.zeros((0,3))
    _SAMPLES[id(s)]=(s,step,P)
    return P

class Occluder:
    """Ray test against the solids drawn in a view: is a 3D point hidden behind something, seen along -cam?"""
    def __init__(s,shapes):
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        s.I=IntCurvesFace_ShapeIntersector(); s.I.Load(Compound(list(shapes)).wrapped,1e-4)
    def hidden(s,p,cam,eps=0.08):
        from OCP.gp import gp_Lin, gp_Pnt, gp_Dir
        c=np.asarray(cam,float); c=c/np.linalg.norm(c); q=np.asarray(p,float)+c*eps
        s.I.Perform(gp_Lin(gp_Pnt(*q),gp_Dir(*c)),0.0,1e9)
        return bool(s.I.IsDone() and s.I.NbPnt()>0)

# balloon rules (DRAWING-RULES 24-28): a balloon only where its part is clearly visible, on a point of that part
BAL_MIN_PTS=4        # visible, own, unoccluded edge points a part needs before it is ballooned in a view
BAL_MIN_SPAN=1.2     # ... spread over at least this much of the page (mm): a part that shows as a speck is not "clearly visible"
TIP_MIN_SEP=4.0      # leader tips at least this far apart on the page (mm), else they are "crowded"
BAL_GAP=2.0          # clear space between two balloon circles (mm)

def visible_candidates(view,item_shs,tree,others=None,occl=None,maxray=80):
    """page points on edges of item_shs that are drawn (on a visible HLR line), belong to this item (no other part's
    edge projects there) and are not hidden behind another solid (ray test). [] when the part is not clearly visible."""
    P=sample_pts3d(item_shs,step=0.4)
    if len(P)==0: return np.zeros((0,2))
    uv=np.c_[P@view.r,P@view.u]
    d,_=tree.query(uv); m=d<0.08*_giant(view)
    P,uv=P[m],uv[m]
    if len(uv)<BAL_MIN_PTS: return np.zeros((0,2))
    if others is not None and len(others):
        ot=cKDTree(others); span=max(np.ptp(uv[:,0]),np.ptp(uv[:,1]),1.0)
        do,_=ot.query(uv); own=do>max(0.6,0.03*span)
        P,uv=P[own],uv[own]
    if occl is not None and len(P):
        idx=np.arange(len(P))
        if len(idx)>maxray: idx=np.random.default_rng(0).choice(idx,maxray,replace=False)
        ok=np.array([not occl.hidden(P[i],view.c) for i in idx],bool)
        P,uv=P[idx[ok]],uv[idx[ok]]
    if len(uv)<BAL_MIN_PTS: return np.zeros((0,2))
    pg=np.array([view.uv2pg(q) for q in uv])
    if max(np.ptp(pg[:,0]),np.ptp(pg[:,1]))<BAL_MIN_SPAN: return np.zeros((0,2))
    return pg

def choose_anchors(cands,min_sep=TIP_MIN_SEP,have=()):
    """one leader tip per item from its candidate points: near the middle of the part's visible edges, spread apart
    from the tips already chosen so leaders do not bunch on one spot. cands: {key: Nx2 page points}; have: tips the view has already."""
    chosen={}; have=[np.asarray(t,float) for t in have]
    for k in sorted(cands,key=lambda k:len(cands[k])):
        c=cands[k]; med=c[np.argmin(np.linalg.norm(c-c.mean(0),axis=1))]
        if chosen or have:
            O=np.array([*have,*chosen.values()])
            dmin=np.min(np.linalg.norm(c[:,None,:]-O[None,:,:],axis=2),axis=1)
            score=np.minimum(dmin,2*min_sep)-0.15*np.linalg.norm(c-med,axis=1)
            chosen[k]=c[int(np.argmax(score))]
        else: chosen[k]=med
    return chosen

def anchor_for(view,item_shs,tree,ctr_pg=None,others=None,occl=None):
    c=visible_candidates(view,item_shs,tree,others,occl)
    if not len(c): return None
    return choose_anchors({0:c})[0]

def _giant(view):
    """how much coarser a view under 1:200 is looked at: 0.05 mm of a ship's hull is far less than a line is wide on the page."""
    return max(1.0,0.005/view.scale)

def vis_tree(view):
    pts=[]; st=0.05*_giant(view)
    for p in list(view.vis)+list(getattr(view,'tan',[])):
        for a,b in zip(p[:-1],p[1:]):
            L=np.linalg.norm(b-a); n=max(2,int(L/st)+1)
            pts.append(np.linspace(a,b,n))
    return cKDTree(np.vstack(pts))

def balloon(sh,c,num,anchor,r=4.0,note=None,side=None,th=2.2):
    """balloon with the item number, leader to anchor, optional note (circuit / device it serves) beside the balloon."""
    c=np.asarray(c,float); a=np.asarray(anchor,float)
    if num is not None:
        sh.circle(c,r,'tb',n=48); sh.txt(c[0],c[1],str(num),h=3.2,bold=True)
        sh.anch['balloon'].setdefault(num,[]).append((c,r))
        if np.linalg.norm(a-c)>r: sh.leader(balloon_lead(c,a,r),name=f'balloon {num}')       # tip on the part, the leader's arrowhead there (DRAWING-RULES 108)
    else:
        sh.leader(balloon_lead(c,a,0.0),name=note or 'label')
    if note:
        right=(side!='left') if side else (c[0]>=a[0])
        x=c[0]+((r+1.2) if num is not None else 0.8)*(1 if right else -1)
        sh.txt(x,c[1],note,h=th,ha='left' if right else 'right',va='center',bg=True)

def balloon_lead(c,a,r=4.0):
    """the leader of a balloon at c (r 0: a boxed label whose edge is at c): off the part at `a` at an angle, then level into the
    circle's near side (DRAWING-RULES 108a)."""
    s=1 if c[0]>=a[0] else -1
    return bent(a,(c[0]-s*r,c[1]),s)

def _seg_dist(P,a,b):
    """distance of each point P to the segment a-b (each may be many)."""
    P,a,b=np.asarray(P,float),np.asarray(a,float),np.asarray(b,float); d=b-a
    t=np.clip(np.sum((P-a)*d,-1)/np.maximum(np.sum(d*d,-1),1e-12),0,1)
    return np.linalg.norm(P-a-d*t[...,None],axis=-1)

def over_balloons(C,A,r=4.0,gap=0.3):
    """[(i, j)]: the leader of balloon i runs over balloon j (DRAWING-RULES 27). C: balloon centres, A: leader tips."""
    out=[]
    for i,(c,a) in enumerate(zip(C,A)):
        if np.linalg.norm(np.asarray(a,float)-c)<=r: continue
        p=balloon_lead(c,a,r)
        out+=[(i,j) for j,q in enumerate(C) if j!=i and min(_seg_dist(q,p[k],p[k+1]) for k in (0,1))<r+gap]
    return out

LEAD_STEP=1.5      # a leader is tested for running over another part every this many mm

def _runs_over(paths,tree,gap=0.8):
    """how many of the points along each leader lie on the drawn edges in `tree` (other parts)."""
    if tree is None or not len(paths): return np.zeros(len(paths))
    pts,own=[],[]
    for k,p in enumerate(paths):
        for a,b in zip(p[:-1],p[1:]):
            n=max(2,int(np.linalg.norm(b-a)/LEAD_STEP)+1); pts.append(np.linspace(a,b,n)); own+=[k]*n
    d,_=tree.query(np.vstack(pts),distance_upper_bound=gap)
    return np.bincount(np.array(own),np.isfinite(d),len(paths))

def _clear_leaders(out,r,box=None,spots=None,over=None,gap=BAL_GAP):
    """settle the balloons (DRAWING-RULES 27, 108a): each in turn takes the spot where its leader leaves the part at a good angle and ends
    level, runs over no balloon, crosses no leader, passes few edges of other parts and stays short; again until none moves. out:
    [(num, centre, tip)]. spots: the places it may take (default: round where it is, inside `box`); over: {num: KD-tree of the
    other parts' edges}. What can't be cleared stays and is counted (BalloonLog, leaders_not_bent)."""
    C=[np.asarray(c,float) for _,c,_ in out]; A=[np.asarray(a,float) for *_,a in out]; n=len(C)
    S=[]; own=[]; paths=[]
    for i,(num,_,a) in enumerate(out):
        q=np.array(spots,float).reshape(-1,2) if spots is not None else C[i]+np.array([(x,y) for x in range(-30,31,3) for y in range(-15,16,3)],float)
        if box is not None: q=q[(q[:,0]>=box[0]+r)&(q[:,0]<=box[2]-r)&(q[:,1]>=box[1]+r)&(q[:,1]<=box[3]-r)]
        q=np.vstack([C[i],q]); P=[balloon_lead(c,a,r) for c in q]
        cost=1000.0*np.array([lead_problem(p) is not None for p in P])+np.array([lead_cost(p) for p in P])
        cost+=0.4*np.array([np.linalg.norm(np.diff(p,axis=0),axis=1).sum() for p in P])+3*_runs_over(P,(over or {}).get(num))+0.1*np.linalg.norm(q-C[i],axis=1)
        cost+=1000.0*(np.linalg.norm(q-A[i],axis=1)<=r+LEAD_LEG_MIN)
        S.append(q); own.append(cost); paths.append(np.array(P))
    at=[0]*n      # which of its spots each balloon has
    for _ in range(8):
        moved=False
        for i in range(n):
            q,P,k=S[i],paths[i],own[i].copy()
            for j in range(n):
                if j==i: continue
                c,p=S[j][at[j]],paths[j][at[j]]
                d=np.linalg.norm(q-c,axis=1); k+=5000*(d<2*r+0.5)+40*(d<2*r+gap)
                k+=300*(np.minimum(_seg_dist(c,P[:,0],P[:,1]),_seg_dist(c,P[:,1],P[:,2]))<r+0.5)
                k+=300*(np.minimum(_seg_dist(q,p[0],p[1]),_seg_dist(q,p[1],p[2]))<r+0.5)
                k+=100*((np.minimum(_seg_dist(p[1],P[:,0],P[:,1]),_seg_dist(p[1],P[:,1],P[:,2]))<1.0)|(np.minimum(_seg_dist(P[:,1],p[0],p[1]),_seg_dist(P[:,1],p[1],p[2]))<1.0))      # bends that touch
                k+=30*(np.minimum(_seg_dist(A[j],P[:,0],P[:,1]),_seg_dist(A[j],P[:,1],P[:,2]))<1.5)      # past another leader's tip
                for a in (0,1):
                    for b in (0,1): k+=100*_cross_many(P[:,a],P[:,a+1],p[b],p[b+1])
            best=int(np.argmin(k))
            if k[best]<k[at[i]]-1e-6: at[i]=best; moved=True
        if not moved: break
    return [(num,S[i][at[i]],a) for i,(num,_,a) in enumerate(out)]

def _cross_many(p1,p2,p3,p4):
    """which of many segments p1-p2 cross the one segment p3-p4."""
    o=lambda a,b,c:(b[...,0]-a[...,0])*(c[...,1]-a[...,1])-(b[...,1]-a[...,1])*(c[...,0]-a[...,0])
    return (o(p1,p2,p3)*o(p1,p2,p4)<0)&(o(p3,p4,p1)*o(p3,p4,p2)<0)

def place_balloons(sh,view,anchors,occ,margin=12,r=4.0,bounds=None,log=None,notes=None,over=None,free=None,room=None,drop=(),below=0.0,off=None,lay=_BL.USUAL,tips=None):
    """anchors: list of (num, page_pt). Balloons on a ring round the view bbox, pushed apart so no two touch; below: how much lower the ring
    runs under the view, for the label that stands there (under_view); off: (areas, tips) of offparts, to keep leaders off other parts;
    a second ring takes the overflow when one ring is too short. Each then moves along the rings to where its leader reads best
    (_clear_leaders; over: the other parts' edges, free: which places are open). Where a leader still crosses another balloon or leader,
    or a text of `room`, the leaders get longer, and what still crosses is left to another view if it is in `drop` (DRAWING-RULES 27a,
    balloonroom.py; room: balloonroom.Room, default: inside `bounds`). lay: the layout picked for this view (DRAWING-RULES 27c, balloonlayout.py); tips: {num: every clear point of its part}. Returns [(num, center, anchor)]."""
    if not anchors: return []
    if log is not None and not lay.usual: log.cur['layout']=str(lay)
    if not lay.best:
        rm=room or _BR.Room(bounds or paper()); b=view.bbox()
        got=_BL.arrange(lay,anchors,(b[0],b[1]-below,b[2],b[3]),margin,r,BAL_GAP,rm,balloon_lead,drop,free=free,tips=tips,edges=_other_edges(over))
        if got:
            out,left=got
            if off and log is not None:      # in its place, a leader may only take another point of its part (DRAWING-RULES 24a)
                out,over_=offparts.settle(out,view,*off,r,margin,BAL_GAP,rm,balloon_lead,free,stay=True)
                if over_: log.cur['leaders_over_parts']=over_
            return _put_balloons(sh,view,out,left,[(n,None,a) for n,a in anchors],log,over,rm,margin,r,notes,lay)
        if log is not None: log.cur['layout_missed']=str(lay)
        lay=_BL.USUAL
    margin+=lay.out
    x0,y0,x1,y1=view.bbox(); x0-=margin;y0-=margin+below;x1+=margin;y1+=margin
    if bounds:
        x0=max(x0,bounds[0]+r+1);y0=max(y0,bounds[1]+r+1);x1=min(x1,bounds[2]-r-1);y1=min(y1,bounds[3]-r-1)
    gap=2*r+lay.gap
    def ring(x0,y0,x1,y1,anch):
        cx,cy=(x0+x1)/2,(y0+y1)/2
        W=x1-x0;H=y1-y0;per=2*(W+H)
        def to_ring(p):
            dx,dy=p[0]-cx,p[1]-cy
            if abs(dx)<1e-9 and abs(dy)<1e-9: dx=1
            t=min((W/2)/abs(dx) if dx else 1e9,(H/2)/abs(dy) if dy else 1e9)
            q=(cx+dx*t,cy+dy*t)
            if abs(q[1]-y0)<1e-6: return q[0]-x0
            if abs(q[0]-x1)<1e-6: return W+(q[1]-y0)
            if abs(q[1]-y1)<1e-6: return W+H+(x1-q[0])
            return 2*W+H+(y1-q[1])
        def from_ring(s):
            s%=per
            if s<W: return (x0+s,y0)
            s-=W
            if s<H: return (x1,y0+s)
            s-=H
            if s<W: return (x1-s,y1)
            s-=W; return (x0,y1-s)
        ids=list(range(len(anch))); S=np.array([to_ring(a) for _,a in anch],float); n=len(S)
        g=gap*1.45    # perimeter spacing over the chord: across a corner two balloons are only 1/sqrt(2) of it apart
        for _ in range(3000):    # spread along the ring; re-sorted every pass so pushed balloons never pass each other
            o=np.argsort(S); S=S[o]; ids=[ids[k] for k in o]; moved=False
            for k in range(n if n>1 else 0):
                j=(k+1)%n; d=(S[j]-S[k])%per
                if d<g-1e-6: push=(g-d)/2+0.01; S[k]-=push; S[j]+=push; moved=True
            S%=per
            if not moved: break
        return [(anch[ids[k]][0],np.array(from_ring(S[k])),anch[ids[k]][1]) for k in range(n)], per
    def overlaps(out):
        C=np.array([c for _,c,_ in out]);
        if len(C)<2: return False
        D=np.linalg.norm(C[:,None]-C[None],axis=2)+np.eye(len(C))*1e9
        return D.min()<2*r+0.5
    cx,cy=(x0+x1)/2,(y0+y1)/2
    srt=sorted(anchors,key=lambda a:math.atan2(a[1][1]-cy,a[1][0]-cx))
    per0=2*((x1-x0)+(y1-y0)); tiers=max(1,math.ceil(len(anchors)*gap*1.45/per0))
    def tier_rect(t):     # nested rings grow outward but never leave the bounds (a step cell, a view's own area)
        g2=gap+1.0; q=[x0-t*g2,y0-t*g2,x1+t*g2,y1+t*g2]
        if bounds: q=[max(q[0],bounds[0]+r+1),max(q[1],bounds[1]+r+1),min(q[2],bounds[2]-r-1),min(q[3],bounds[3]-r-1)]
        return q
    while True:   # one ring, or as many nested rings as it takes for no two balloons to touch
        out=[]
        for t in range(tiers):
            o,_=ring(*tier_rect(t),srt[t::tiers]); out+=o
        if not overlaps(out) or tiers>=8: break
        tiers+=1
    spots=[(x,y) for t in range(tiers) for q in [tier_rect(t)] for x,y in _round(q,2.5) if free is None or free((x,y))]
    out=_clear_leaders(out,r,bounds,spots,over,lay.gap)
    room=room or _BR.Room(bounds or (FRAME_M,FRAME_M,dwg.PW-FRAME_M,dwg.PH-FRAME_M))
    def clear(o):      # off the other parts where a free place exists (DRAWING-RULES 24a)
        if not off or log is None: return o
        o,over_=offparts.settle(o,view,*off,r,margin,lay.gap,room,balloon_lead,free)
        if over_: log.cur['leaders_over_parts']=over_
        return o
    usual=out; left=[]
    if _BR.tangles(out,r,room,balloon_lead):
        out,left=_BR.arrange([(n,a) for n,_,a in usual],view.bbox(),margin,r,lay.gap,room,balloon_lead,_other_edges(over),drop,usual=usual)
    return _put_balloons(sh,view,clear(out),left,usual,log,over,room,margin-lay.out,r,notes,lay)

def _put_balloons(sh,view,out,left,usual,log,over,room,margin,r,notes,lay):
    """draw the balloons of a view, or hold them while another view may take what it left out (_second_views)."""
    if left and log is not None:      # drawn at the end, when it is known which of them another view took
        log.held.append(dict(sh=sh,v=view,cur=log.cur,out=out,left=left,usual=usual,edges=_other_edges(over),room=room,margin=margin,notes=notes,lay=lay))
        sh.rects+=_circles(out,r); log.add(out,r); return out
    _draw_balloons(sh,out,r,notes); sh.rects+=_circles(out,r)
    if log is not None: log.add(out,r)
    return out

def _arranged(lay,tips,v,margin,r,room,edges,drop=(),fixed=(),usual=None):
    """(the balloons, what is left out) of a view that gets balloons again, in its layout (DRAWING-RULES 27a, 27c)."""
    got=None if lay.best else _BL.arrange(lay,tips,v.bbox(),margin,r,BAL_GAP,room,balloon_lead,drop,fixed,edges=edges)
    if got: return got
    return _BR.arrange(tips,v.bbox(),margin+lay.out*lay.best,r,lay.gap if lay.best else BAL_GAP,room,balloon_lead,edges,drop,fixed,usual=usual if usual and usual[0][1] is not None else None)

def _circles(out,r): return [(c[0]-r,c[1]-r,c[0]+r,c[1]+r) for _,c,_ in out]

def _other_edges(over): return lambda num,paths: _runs_over(paths,(over or {}).get(num))

def _draw_balloons(sh,out,r,notes=None):
    for num,c,a in out: balloon(sh,c,num,a,r,note=(notes or {}).get(num))

def _round(q,step):
    """points every `step` mm round the rectangle q."""
    x0,y0,x1,y1=q; X=np.linspace(x0,x1,max(2,int(abs(x1-x0)/step)+1)); Y=np.linspace(y0,y1,max(2,int(abs(y1-y0)/step)+1))
    return [(x,y) for y in (y0,y1) for x in X]+[(x,y) for x in (x0,x1) for y in Y]

def _column_ys(want,pitch,lo,hi,up=6.0):
    """heights for a column of labels, top to bottom: each a little above its tip (want), or below it when the one before leaves no
    room, never level with it, so its leader can bend (DRAWING-RULES 108a). A column that is too long is squeezed."""
    least=LEAD_LEG_MIN*0.75; gap=lambda k:(pitch[k]+pitch[k-1])/2; n=len(want)
    ys=[]
    for k,a in enumerate(want):
        y=min(a+up,hi if k==0 else ys[-1]-gap(k))
        ys.append(a-least if abs(y-a)<least else y)
    if n and ys[-1]<lo:        # ran off the bottom: from the bottom up instead
        for k in range(n-1,-1,-1):
            y=max(ys[k],lo if k==n-1 else ys[k+1]+gap(k+1))
            ys[k]=want[k]+least if abs(y-want[k])<least else y
        if ys[0]>hi: k=(hi-lo)/max(ys[0]-ys[-1],1e-6); ys=[lo+(v-ys[-1])*k for v in ys]
    return ys

def column_labels(sh,view,entries,area,r=4.0,log=None,th=2.2,col_w=112):
    """Label-view layout: every entry gets a balloon (item number) or a boxed wire label in a column left or right of
    the view, sorted top to bottom so leaders do not cross, text outward. entries: dicts num / anchor / text / box."""
    x0,y0,x1,y1=area; vx0,vy0,vx1,vy1=view.bbox()
    # split at the mean of the tips, not the view centre, so each column takes the parts on its own side
    cx=float(np.mean([e['anchor'][0] for e in entries])) if entries else (vx0+vx1)/2
    cols={'left':[e for e in entries if e['anchor'][0]<cx],'right':[e for e in entries if e['anchor'][0]>=cx]}
    placed=[]
    nc=max(12,int((col_w-22)/(th*0.82)))
    for es_ in cols.values():
        for e in es_: e['text']=textwrap.fill(e['text'],nc) if e.get('text') else e.get('text')
    for side,es in cols.items():
        if not es: continue
        es=sorted(es,key=lambda e:-e['anchor'][1])
        pitch=[max(2*r+BAL_GAP if e.get('num') is not None else 0,(e['text'].count('\n')+1)*th*1.6+1.6) for e in es]
        ys=_column_ys([e['anchor'][1] for e in es],pitch,y0+r+2,y1-r-2)
        bx=(vx0-14 if side=='left' else vx1+14)
        for e,y in zip(es,ys):
            c=np.array([bx,y]); a=np.asarray(e['anchor'],float)
            if e.get('num') is None:   # wire label: boxed text, leader to the connection point
                t=e['text']; w=_tw(t,th)+2; h=(t.count('\n')+1)*th*1.6+1.0
                bx0=c[0]-w if side=='left' else c[0]; sh.pl([(bx0,y-h/2),(bx0+w,y-h/2),(bx0+w,y+h/2),(bx0,y+h/2)],'thin',closed=True)
                sh.txt(bx0+1,y,t,h=th,ha='left',va='center')
                sh.leader(balloon_lead(c,a,0.0),name=t)
                sh.rects.append((bx0,y-h/2,bx0+w,y+h/2))
                placed.append((None,c,a))
            else:
                balloon(sh,c,e['num'],a,r,note=e.get('text'),side=side,th=th)
                sh.rects.append((c[0]-r,c[1]-r,c[0]+r,c[1]+r)); placed.append((e['num'],c,a))
    if log is not None:
        log.add([p for p in placed if p[0] is not None],r)
        log.cur['labels']=log.cur.get('labels',0)+sum(1 for p in placed if p[0] is None)
    return placed

class BalloonLog:
    """what the balloon rules found on one drawing; written to <pdf>.checks.json."""
    def __init__(s): s.views=[]; s.ballooned=set(); s.hidden={}; s.cur=None; s.held=[]; s.at={}      # held: views that left an item to another view, not drawn yet; at: {id(view entry): its balloons} (DRAWING-RULES 27a)
    def view(s,name): s.cur=dict(view=name,placed=0,overlaps=0,crowded=0,crossings=0,leaders_over=0,hidden=[]); s.views.append(s.cur)
    def add(s,out,r,again=False):
        v=s.cur; had=s.at.get(id(v),[])
        if again: s.at[id(v)]=[]
        s.at[id(v)]=[*s.at.get(id(v),[]),*out]
        if had: v.update(placed=0,overlaps=0,crowded=0,crossings=0,leaders_over=0); out=s.at[id(v)]      # more balloons in a view: count all of it again
        v['placed']+=len(out)
        C=[np.asarray(c) for _,c,_ in out]; A=[np.asarray(a) for _,_,a in out]
        v['leaders_over']+=len(over_balloons(C,A,r))
        for i in range(len(out)):
            if out[i][0] is not None: s.ballooned.add(out[i][0])
            for j in range(i+1,len(out)):
                if np.linalg.norm(C[i]-C[j])<2*r+0.5: v['overlaps']+=1
                if np.linalg.norm(A[i]-A[j])<TIP_MIN_SEP*0.6: v['crowded']+=1
                if leaders_meet(balloon_lead(C[i],A[i],r),balloon_lead(C[j],A[j],r)): v['crossings']+=1      # crossing, touching or lying on each other
    def miss(s,key): s.cur['hidden'].append(key)

# BOM columns (DRAWING-RULES 102; the owner 2026-12-21): MFR P/N is the maker's part number of a bought item (item key
# 'mfr'); blank for made parts, assemblies and SR Fasteners parts (their own part number says the size)
BOM_COLS=(9,9,36,74,28,32)
BOM_PN_COLS=(2,4)            # the two part number columns
BOM_HEADS=['ITEM','QTY','PART NUMBER','DESCRIPTION','MFR P/N','MATERIAL / FINISH']
BOM_NOTE_H=2.6               # "BOM CONTINUED ON SHEET N" text height
BOM_COL_GAP=12.0             # between BOM columns on a continuation sheet: room for a revision triangle left of a row
BOM_CONT_X0=24.0             # a continuation sheet's columns stay right of this (room for the triangles of the first one)

def bom_rows(items,colw=BOM_COLS,h=2.0):
    """[(item, wrapped cell lines, row height)] and the base row height: the BOM laid out, not drawn."""
    rh=h*2.1; rows=[]
    for it in items:
        desc=it['desc']
        if not it.get('shapes'): desc=desc+' (NOT SHOWN)' if not it.get('shown') else desc
        r=[str(it['item']),str(it['qty']),it.get('pn',''),desc,it.get('mfr',''),it.get('mat','')]
        wrapped=[textwrap.wrap(str(c),max(3,int((colw[i]-2)/(h*0.92))))or[''] for i,c in enumerate(r)]   # upper-case text is about 0.9 h wide a letter
        nl=max(len(w) for w in wrapped)
        rows.append((it,wrapped,rh*(1+0.75*(nl-1))))
    return rows,rh

def bom_note_h():
    return BOM_NOTE_H*1.6+1.5

def bom_fit(rows,rh,ytop,ybot):
    """how many rows fit between ytop and ybot over the header row. When not all fit, room is kept above the last row
    for the 'BOM CONTINUED ON SHEET N' note."""
    avail=ytop-rh*1.2-ybot
    if sum(r[2] for r in rows)<=avail+1e-9: return len(rows)
    avail-=bom_note_h(); n=0; s=0.0
    for r in rows:
        if s+r[2]>avail+1e-9: break
        s+=r[2]; n+=1
    return n

def bom_draw(sh,rows,rh,x1,ybase,colw=BOM_COLS,h=2.0,note=None):
    """one BOM column, read from the bottom up on every sheet (the owner, 2026-12-26: "Bom is always bottom to top"; DRAWING-RULES
    102a): the header row at the bottom on ybase (repeated on every column), the first row just above it, later rows stacked
    upward, right edge x1. note: printed above the top row (e.g. 'BOM CONTINUED ON SHEET 4'). Returns the top y of the
    table (and note)."""
    i0_=len(sh.items)
    W=sum(colw); x0=x1-W; y=ybase
    xs=np.cumsum([x0]+list(colw))
    sh.pl([(x0,y),(x1,y),(x1,y+rh*1.2),(x0,y+rh*1.2)],'tb',closed=True)
    for i,hd in enumerate(BOM_HEADS): sh.txt((xs[i]+xs[i+1])/2,y+rh*0.6,hd,h=h,bold=True)
    y+=rh*1.2
    for it,wrapped,hh in rows:
        sh.pl([(x0,y),(x1,y),(x1,y+hh),(x0,y+hh)],'thin',closed=True)
        for i,w in enumerate(wrapped):
            t='\n'.join(w)
            if i in BOM_PN_COLS: sh.pn_cells.add(len(sh.items))      # a part number is no size with a tolerance (AB-115/-116)
            if i<2: sh.txt((xs[i]+xs[i+1])/2,y+hh/2,t,h=h)
            else: sh.txt(xs[i]+1,y+hh/2,t,h=h,ha='left')
        sh.anch['bom'][it['item']]=(x0,y,x1,y+hh)
        y+=hh
    for xx in xs[1:-1]: sh.line((xx,ybase),(xx,y),'thin')
    sh.pl([(x0,ybase),(x1,ybase),(x1,y),(x0,y)],'tb',closed=True)
    sh.rects.append((x0,ybase,x1,y)); sh.tables.append((x0,ybase,x1,y)); sh.table_items.append(((x0,ybase,x1,y),i0_,len(sh.items)))
    if note:
        sh.txt(x0 if x0>FRAME_M+1 else x0+1,y+1.5,note,h=BOM_NOTE_H,ha='left',va='bottom',bold=True)      # off the border line
        y+=bom_note_h()
    return y

ISO_LABELS=('TRIMETRIC VIEW','TRIMETRIC - LID REMOVED','EXPLODED VIEW')   # default view names: never printed (rule 44)
BOM_REV_ROOM=25.0   # sheet 1: the BOM stops this far under the rev log, so both tables can still grow (the owner 2026-12-22)

def bom_table(sh,items,x1,ytop,colw=BOM_COLS,h=2.0):
    """draws the whole BOM as one column with its top edge on ytop, right edge x1, with no height limit. Returns its bottom y.
    make_assembly uses bom_fit / bom_plan instead, so the BOM stops above the title block and continues on BOM sheets."""
    rows,rh=bom_rows(items,colw,h)
    ybase=ytop-rh*1.2-sum(r[2] for r in rows)
    bom_draw(sh,rows,rh,x1,ybase,colw,h)
    return ybase

def bom_place(spec,W):
    """spec bom_place: (x, y) in mm from the sheet's lower left corner, where a person wants the lower right corner of sheet 1's
    parts list (the owner, 2026-12-26: "the engineer can always drag the bom anywhere they want including in the middle of a
    sheet"). None when not given. A place that puts the list off the sheet is refused; a list over a view or a block is
    found by the layout check like anything else (DRAWING-RULES 13a)."""
    p=spec.get('bom_place')
    if p is None: return None
    try: x,y=float(p[0]),float(p[1]); ok=len(p)==2
    except (TypeError,ValueError,IndexError): ok=False
    if not ok: raise ValueError(f"bom_place {p!r}: give (x, y) in mm, the lower right corner of the parts list on sheet 1")
    if not (FRAME_M+W<=x<=dwg.PW-FRAME_M+1e-6 and FRAME_M<=y<=dwg.PH-FRAME_M-20):
        raise ValueError(f"bom_place {p!r} puts the parts list off the sheet: x from {FRAME_M+W:.0f} to {dwg.PW-FRAME_M:.0f}, y from {FRAME_M:.0f} to {dwg.PH-FRAME_M-20:.0f}")
    return x,y

def bom_plan(rows,rh,ytop1,colw=BOM_COLS,ko1=None,first_cols=None,place1=None):
    """Splits the BOM: (rows on sheet 1, [continuation sheets: [(x1, ybase, rows) per column]]).
    Every sheet: an automatic list goes to the same place, against the right border with a little space (KEEP_GAP) above the
    title block or strip (the owner, 2026-12-26: "I like a little space between the title block and the bottom of the bom").
    Sheet 1: up to ytop1. Continuation sheets: two columns read left to right and the last one is against the right border.
    first_cols: at most this many columns on the first continuation sheet (spec ortho_sheet 'bom' keeps the rest of
    that sheet free for the front / top / right views); those go against the left border, the same space above the strip.
    place1: (right edge, bottom) a person typed for sheet 1's list (spec bom_place); its rows then run up to the border."""
    W=sum(colw); x1=dwg.PW-FRAME_M; step=W+BOM_COL_GAP
    n1=bom_fit(rows,rh,dwg.PH-FRAME_M-KEEP_GAP,place1[1]) if place1 else bom_fit(rows,rh,ytop1,floor_under(x1-W,x1,ytop1,ko1))
    rest=rows[n1:]; pages=[]
    ytop=dwg.PH-FRAME_M-14.0              # under the sheet title
    ybase=floor_under(FRAME_M,x1,ytop)      # every column stands a little space above the title strip
    most=int((x1-BOM_CONT_X0+BOM_COL_GAP+1e-6)//step)      # columns side by side, with room for a triangle left of the first
    if rest and not most: raise ValueError(f"BOM columns {W:.0f} mm wide do not fit on a sheet")
    while rest:
        left=bool(first_cols) and not pages; parts=[]
        while rest and len(parts)<(min(first_cols,most) if left else most):
            n=bom_fit(rest,rh,ytop,ybase)
            if n==0: raise ValueError(f"BOM row {rest[0][0]['item']} is taller than a whole BOM column")
            parts.append(rest[:n]); rest=rest[n:]
        end=FRAME_M+W+step*(len(parts)-1) if left else x1      # right edge of the last column
        pages.append([(end-step*(len(parts)-1-i),ybase,p) for i,p in enumerate(parts)])
    return rows[:n1],pages

def explode_lines(sh,view,pairs):
    """dotted assembly lines: where each moved part came from to where it is drawn. Lines on top of each other are drawn once,
    as one line (DRAWING-RULES 25b)."""
    segs=[]
    for a,b in pairs:
        pa=np.asarray(view.P(a),float); pb=np.asarray(view.P(b),float); L=np.linalg.norm(pb-pa)
        if L<=3: continue
        d=(pb-pa)/L
        if d[0]<-1e-9 or (abs(d[0])<=1e-9 and d[1]<0): pa,pb,d=pb,pa,-d
        n=np.array([-d[1],d[0]]); lo,hi=pa@d,pb@d
        while True:      # join every line already there that this one lies on
            k=next((k for k,(e,m,p,q) in enumerate(segs) if abs(e@n)<0.01 and abs(m-pa@n)<0.3 and p<=hi+0.3 and q>=lo-0.3),None)
            if k is None: break
            _,_,p,q=segs.pop(k); lo,hi=min(lo,p),max(hi,q)
        segs.append((d,pa@n,lo,hi))
    for d,m,lo,hi in segs:
        n=np.array([-d[1],d[0]]); sh.line(d*lo+n*m,d*hi+n*m,'expl')

def exploded_shapes(items,st,ctx=()):
    """shapes of one exploded view: st = dict(base=[items left in place], move=[(item, (dx,dy,dz))],
    custom=[(item, shape, vec)], ctx=bool). Returns (shapes, [(item, moved shape)], dotted line pairs)."""
    gone={id(s) for _,s,_ in st.get('custom',[])}      # moved by itself (one screw of four): not drawn in its place as well
    base=[s for i in st.get('base',[]) for s in (byno(items,i).get('shapes') or []) if id(s) not in gone]
    moving=[]; pairs=[]
    def path(c,vec):       # a dotted line along every straight step of the move (DRAWING-RULES 25b)
        c=np.array(tuple(c),float)
        for v in _EX.legs(vec): pairs.append((c,c+v)); c=c+v
    for i,s,vec in st.get('custom',[]):
        t=_EX.total(vec); m=s.moved(Location(Vector(*t))); moving.append((i,m)); _MOVED[id(m)]=(m,s,t)
        path(s.center(),vec)
    for i,vec in st.get('move',[]):
        for copy in _EX.line_shapes(byno(items,i)):     # a BOM row moves as one piece: one dotted line per copy (DRAWING-RULES 25a)
            t=_EX.total(vec)
            for s in copy: m=s.moved(Location(Vector(*t))); moving.append((i,m)); _MOVED[id(m)]=(m,s,t)
            path((copy[0] if len(copy)==1 else Compound(copy)).center(),vec)
    shs=base+[m for _,m in moving]+(list(ctx) if st.get('ctx') else [])
    return shs,moving,pairs

def under_view(sh,v,label=None,scale=None):
    """a typed view label and, where the view has its own scale, `SCALE n:n`, both right under the view and centered on it (DRAWING-RULES
    44a, 44c; the owner, 2027-01-01). Returns how much farther down the balloons under this view stand."""
    y=v.bbox()[1]-UNDER
    for t,h in ((label,3.2),(f"SCALE {scale_str(scale)}" if scale else None,2.8)):
        if t: sh.txt(v.cx,y,t,h=h,bold=True,va='top'); y-=h*1.6
    low=v.bbox()[1]-y
    return max(0.0,low+1+4.0-9) if label or scale else 0.0

def _exploded_all(items,moved,base=None):
    """{item: its shapes where the exploded view draws them}: moved copies at their new place, the rest in place."""
    at={}
    for j,m in moved: at.setdefault(j,[]).append(m)
    return {it['item']:at.get(it['item']) or it['shapes'] for it in items if it.get('shapes') and not it.get('hide_in_asm') and (it['item'] in at or base is None or it['item'] in base)}

def balloon_view(sh,v,shapes_by_key,log,margin=9,bounds=None,notes=None,am=6,drawn=None,free=None,room=None,drop=(),below=0.0,every=None,lay=_BL.USUAL):
    """balloon every key of shapes_by_key that is clearly visible in view v; the rest are logged as hidden.
    drawn = the solids drawn in the view (for the ray test); room, drop: see place_balloons. every: {item: shapes} of all that is drawn in
    an exploded view, whose leaders then keep off the other parts (DRAWING-RULES 24a)."""
    tips={}; anc,over=_view_tips(v,shapes_by_key,log,margin,am,drawn,free,keep=tips,side=lay.side(v.bbox()))
    off=(offparts.others(offparts.silhouettes(v,every)),tips) if every and anc else None
    return place_balloons(sh,v,list(anc.items()),None,margin=margin,bounds=bounds,log=log,notes=notes,over=over,free=free,room=room,drop=drop,below=below,off=off,lay=lay,tips=tips)

def _view_tips(v,shapes_by_key,log,margin,am,drawn,free=None,beside=None,have=(),keep=None,side=None):
    """({key: leader tip} for what view v clearly shows, {key: KD-tree of the other parts' points}). beside: {key: shapes} of more parts
    in the view, whose edges a tip keeps off; have: tips of the balloons it has already; keep: a dict
    that gets every clear tip of each key; side: which places round the view its layout uses (None: all)."""
    tree=vis_tree(v); keys=[k for k in shapes_by_key if shapes_by_key[k]]
    UV={}
    for k,shs in {**(beside or {}),**{k:shapes_by_key[k] for k in keys}}.items():
        P=sample_pts3d(shs[:am],step=0.6) if shs else np.zeros((0,3)); UV[k]=np.c_[P@v.r,P@v.u] if len(P) else np.zeros((0,2))
    occl=Occluder(drawn) if drawn else None
    cands={}
    for k in keys:
        oth=[UV[j] for j in UV if j!=k and len(UV[j])]
        c=visible_candidates(v,shapes_by_key[k][:am],tree,np.vstack(oth) if oth else None,occl)
        if len(c): cands[k]=c
        elif log is not None: log.miss(k)
    if keep is not None: keep.update(cands)
    clear=cands; cands,over=_clear_leader_cands(v,cands,UV,margin,free=free if side is None else lambda q: side(q) and (free is None or free(q)))
    anc=choose_anchors(cands,have=have)
    if side is not None:      # the clear tips toward one side can lie close together: then any clear tip of those parts
        near=lambda k: any(np.linalg.norm(anc[k]-t)<TIP_MIN_SEP for t in [*have,*(anc[j] for j in anc if j!=k)])
        if tight:=[k for k in anc if near(k)]: anc=choose_anchors({**cands,**{k:clear[k] for k in tight}},have=have)
    return {k:anc[k] for k in keys if k in anc},over

def _clear_leader_cands(v,cands,UV,margin,ncand=80,npts=4000,free=None):
    """keep, for each item, the leader tips whose way out to the balloon ring passes over the fewest drawn points of
    the other parts (rule 24: a leader that runs across another part is easy to misread): from each tip to the ring spots
    near it, with the bend the leader will have (108a). Returns (the tips, {item: KD-tree of the other parts' points})."""
    x0,y0,x1,y1=v.bbox(); ctr=np.array([v.cx,v.cy]); mid=np.array([(v.umin+v.umax)/2,(v.vmin+v.vmax)/2])
    pg={k:ctr+(UV[k]-mid)*v.scale for k in UV if len(UV[k])}
    ring=np.array([q for q in _round((x0-margin,y0-margin,x1+margin,y1+margin),10.0) if free is None or free(q)]).reshape(-1,2)
    out={}; over={}
    for k,c in cands.items():
        oth=[pg[j] for j in pg if j!=k]; out[k]=c
        if not oth: continue
        O=np.vstack(oth); over[k]=cKDTree(O[::max(1,len(O)//npts)])
        if not len(ring): continue
        C=c[::max(1,len(c)//ncand)]; P=[]; at=[]
        for i,p in enumerate(C):
            for q in ring[np.argsort(np.linalg.norm(ring-p,axis=1))[:16]]:
                w=balloon_lead(q,p)
                if not lead_problem(w) and not doubles_back(w): P.append(w); at.append(i)
        n=np.full(len(C),np.inf)
        if P: np.minimum.at(n,np.array(at),_runs_over(P,over[k]))
        out[k]=C[n==n.min()]
    return out,over

UNDER=4.0              # from a view's lowest line to its label (mm)
ORTHO_MARGIN=16.0      # balloons of a front, top or right view stand outside its overall dimensions (mm)

def _ortho_balloons(sh,v,vn,sbk,log,drawn,am,margin=ORTHO_MARGIN,lay=_BL.USUAL):
    """balloon what a front, top or right view clearly shows (DRAWING-RULES 26). The balloons go on a ring outside the
    view's overall dimensions; if any balloon would touch something already on the sheet (another view, a dimension,
    text, the title block or tolerance block) or leave the frame, the whole try is taken back and those items stay
    for the next view."""
    ni,nr,nl=len(sh.items),len(sh.rects),len(sh.leaders); done=set(log.ballooned); nv=len(log.views); nh=len(log.held)
    ban=[np.array(tuple(dw.bbox())) for dw in [v]]
    old=[r for r in sh.rects if not np.allclose(r,ban[0])]+[r for _,r in getattr(sh,'keepout',[])]
    log.view(f"{vn.upper()} VIEW")
    r=4.0; m=FRAME_M
    def bad(c):
        if c[0]-r<m or c[1]-r<m or c[0]+r>dwg.PW-m or c[1]+r>dwg.PH-m: return True
        return any(c[0]+r>a and c[0]-r<cc and c[1]+r>b and c[1]-r<d for a,b,cc,d in old)
    out=balloon_view(sh,v,sbk,log,margin=margin,am=am,drawn=drawn,free=lambda c: not bad(c),room=_BR.around(sh,v,paper()),drop=set(sbk),lay=lay)
    if any(bad(c) for _,c,_ in out) or not out:
        del sh.items[ni:]; del sh.rects[nr:]; del sh.leaders[nl:]; del log.views[nv:]; log.ballooned=done; del log.held[nh:]
        for k in list(sh.anch['balloon']):
            sh.anch['balloon'][k]=[e for e in sh.anch['balloon'][k] if not any(np.allclose(e[0],c) for _,c,_ in out)]
            if not sh.anch['balloon'][k]: del sh.anch['balloon'][k]
        return []
    return out

def paper(): return (FRAME_M+3,FRAME_M+3,dwg.PW-FRAME_M-3,dwg.PH-FRAME_M-3)      # balloons keep 3 mm off the border

def _second_views(log,places,live,drawn,am):
    """a balloon in another view for each item that was left out of a crowded one (DRAWING-RULES 27a): the view that takes the most
    without a crossing first; what none can take goes back where it was, with its crossing. places: [(sheet, view, name in the
    report, margin, bounds, layout, last)]; last: a view used only when the others are done (rule 26). live: the BOM items with shapes."""
    r=4.0; shs={it['item']:it['shapes'] for it in live}
    left_out={i for h in log.held for i in h['left']}; todo=lambda:[i for i in shs if i in left_out and i not in log.ballooned]
    entry=lambda name:next((e for e in log.views if e['view']==name),None)
    wait=lambda sh,but=None:[(f'balloon {n}',balloon_lead(c,a,r)) for h in log.held if h['sh'] is sh and h is not but for n,c,a in h['out']]      # leaders not drawn yet
    def offer(sh,v,name,margin,bounds,lay):
        have=log.at.get(id(entry(name)),[]); room=_BR.around(sh,v,bounds,own=have,more=wait(sh))
        tips,over=_view_tips(v,{i:shs[i] for i in todo()},None,margin,am,drawn,beside=shs,have=[a for *_,a in have],side=lay.side(v.bbox()))
        tips=[(i,a) for i,a in tips.items() if all(np.linalg.norm(a-b)>=TIP_MIN_SEP*0.6 for *_,b in have)]
        if not lay.best: tips=[(i,a) for k,(i,a) in enumerate(tips) if all(np.linalg.norm(a-b)>=TIP_MIN_SEP*0.6 for _,b in tips[:k])]      # toward one side two parts can offer one spot
        return _arranged(lay,tips,v,margin,r,room,_other_edges(over),set(shs),have)[0] if tips else []
    for last in (False,True):
        views=[p[:6] for p in places if p[6]==last]
        while todo() and views:
            got=[offer(*p) for p in views]; k=max(range(len(views)),key=lambda k:len(got[k]))
            if not got[k]: break
            sh,_,name,*_,lay=views.pop(k); log.cur=entry(name)
            if log.cur is None: log.view(name)
            if not lay.usual: log.cur['layout']=str(lay)
            _draw_balloons(sh,got[k],r); sh.rects+=_circles(got[k],r); log.add(got[k],r)
    for h in log.held:
        back=[i for i in h['left'] if i not in log.ballooned]
        if back:      # nothing else shows them: the whole view again, with them in it
            mine=_circles(h['out'],r); h['sh'].rects[:]=[q for q in h['sh'].rects if not any(np.allclose(q,m) for m in mine)]
            stay={*back,*(n for n,*_ in h['out'])}; usual=[o for o in h['usual'] if o[0] in stay]
            room=_BR.around(h['sh'],h['v'],h['room'].bounds,h['room'].later,more=wait(h['sh'],h))
            h['out'],_=_arranged(h['lay'],[(n,a) for n,_,a in usual],h['v'],h['margin'],r,room,h['edges'],usual=usual)
            h['sh'].rects+=_circles(h['out'],r); log.cur=h['cur']; log.add(h['out'],r,again=True)
        _draw_balloons(h['sh'],h['out'],r,h['notes'])
    log.held=[]

def _iso_selection(spec,items,which):
    """items ballooned in one sheet-1 trimetric. which: 'assembled' | 'open' | 'exploded'.
    spec['iso_balloons'][which] (a list) wins; else in the assembled view only the primary parts (item 'primary': True)
    when any are marked (DRAWING-RULES 26), else the lid / cover items of open_hide (legacy split)."""
    ov=(spec.get('iso_balloons') or {}).get(which)
    live=[it for it in items if it.get('shapes') and not it.get('hide_in_asm') and not it.get('no_balloon')]
    if ov is not None: return [it for it in live if it['item'] in ov]
    hid=set(spec.get('open_hide') or [])
    if which=='assembled':
        prim=[it for it in live if it.get('primary')]
        if prim: return prim
        if hid and spec.get('balloon_split',True): return [it for it in live if it['item'] in hid]
        return live
    if which=='open': return [it for it in live if it['item'] not in hid]
    return live

def _label_entries(v,items,lv,drawn,log):
    """entries for column_labels: one balloon + note per labelled instance (fuse, relay ...), one boxed label per
    harness wire connection point. Hidden ones are logged, never drawn."""
    tree=vis_tree(v); occl=Occluder(drawn); ents=[]
    for lab in lv.get('labels',[]):
        it=byno(items,lab['item']); shs=it.get('shapes') or []
        if 'index' in lab: inst=[shs[lab['index']]] if lab['index']<len(shs) else []
        elif 'at' in lab:
            at=np.asarray(lab['at'],float)
            inst=sorted(shs,key=lambda s:np.linalg.norm(np.array(tuple(s.center()))-at))[:1]
        else: inst=shs[:1]
        key=f"{lab['item']}:{lab.get('index',lab.get('at',0))}"
        c=visible_candidates(v,inst,tree,None,occl) if inst else np.zeros((0,2))
        if not len(c): log.miss(key); continue
        ents.append(dict(num=lab['item'],anchor=choose_anchors({0:c})[0],text=lab['text'],key=key))
    for w in lv.get('wires',[]):
        p=np.asarray(w['at'],float); key='wire:'+w['text']
        if w.get('item') is not None:   # anchored on the part at that point (the terminal / lug / plug the wire lands in)
            shs=byno(items,w['item']).get('shapes') or []
            inst=sorted(shs,key=lambda s:np.linalg.norm(np.array(tuple(s.center()))-p))[:1]
            c=visible_candidates(v,inst,tree,None,occl) if inst else np.zeros((0,2))
            if not len(c): log.miss(key); continue
            pg=c[np.argmin(np.linalg.norm(c-v.P(p),axis=1))]
        else:
            pg=v.P(p)
            if occl.hidden(p,v.c): log.miss(key); continue
        ents.append(dict(num=None,anchor=pg,text=w['text'],key=key))
    # spread tips that land on the same spot
    for i in range(len(ents)):
        for j in range(i):
            if np.linalg.norm(ents[i]['anchor']-ents[j]['anchor'])<0.3: ents[i]['anchor']=ents[i]['anchor']+np.array([0.0,0.8])
    return ents

def _wrap_cell(t,w,h):
    """wrap t to w mm at text height h (same width estimate as the layout check, so wrapped text passes it)."""
    return textwrap.wrap(str(t),max(8,int(w/(h*0.82))),break_long_words=True) or ['']

def stage_chunks(groups):
    """the steps on each install sheet: at most 4 steps (2 x 2) on a sheet, so each step view is big enough to read."""
    chunks=[]
    for stages in groups:
        for k in range(0,len(stages),4): chunks.append(stages[k:k+4])
    return chunks

def stage_sheet_count(groups):
    return len(stage_chunks(groups))

def add_stage_sheets(sheets,items,groups,ctx,info,nsheets,log,iso='iso',notes=None,scale=None,elsewhere=False,lay=_BL.USUAL):
    """one sheet per group of exploded install steps (2 x n cells), balloons on the parts that move in each step (and the base
    parts not ballooned yet), dotted lines from each part to its place. notes: {item: text} printed beside its balloon.
    scale: a typed scale for these sheets (spec 'step_scale', DRAWING-RULES 44b). elsewhere: a crowded step may leave a part that
    does not move, and has no note, to another view (DRAWING-RULES 27a). lay: the balloon layout; a step's own 'balloon_layout' wins (27c)."""
    for stages in stage_chunks(groups):
        sh=Sheet()
        n=len(stages); cols=2 if n>1 else 1; rows=math.ceil(n/cols)
        no_=len(sheets)+1
        gx0,gy0,gx1,gy1=14,view_floor(no_),dwg.PW-14,dwg.PH-14   # sheets 2+: only the thin strip below (DRAWING-RULES 98)
        cw=(gx1-gx0)/cols; ch=(gy1-gy0)/rows
        _done=set()
        cells=[]
        for k,st in enumerate(stages):
            r_=k//cols; c_=k%cols
            # bottom row reserved for title block area on right: shrink cells in lowest row
            cx0=gx0+c_*cw; cy1=gy1-r_*ch; cx1=cx0+cw; cy0=cy1-ch
            if r_==rows-1 and c_==cols-1 and cols>1: cy0=max(cy0,view_floor(no_))
            shs,moving,pairs=exploded_shapes(items,st,ctx)
            if not shs: continue
            v=View(Compound(shs),st.get('view',iso),1.0)
            # step title and subtitle wrap to the cell width (a long subtitle ran off the sheet, DRAWING-RULES 13a)
            tl=_wrap_cell(f"STEP {st['no']}: {st['title']}",cw-8,3.2)
            sub=st.get('subtitle',"EXPLODED TRIMETRIC")
            lines=lambda t:(2+len(tl)*3.2*1.6+0.4,_wrap_cell(t,cw-8,2.4))
            th_=lambda t:(lambda sy,sl:12 if len(tl)==1 and len(sl)==1 else sy+len(sl)*2.4*1.6+1.0)(*lines(t))
            fit=min((cw-40)/(v.umax-v.umin),(ch-30-th_(sub+'\nSCALE 1:10')-2.4*1.6)/(v.vmax-v.vmin))
            cells.append((st,(cx0,cy0,cx1,cy1),shs,moving,pairs,v,tl,sub,lines,th_,fit))
        # one scale for the sheet: the largest standard scale every step's view fits at. The SCALE box prints it, and a
        # step drawn at its own scale (step key 'scale') says so right under its view (DRAWING-RULES 44a)
        room=min((c[-1] for c in cells),default=1.0); sheet_sc=scale or pick_scale(room)
        for st,(cx0,cy0,cx1,cy1),shs,moving,pairs,v,tl,sub,lines,th_,fit in cells:
            sc=st.get('scale') or sheet_sc
            sub_y,sl=lines(sub); title_h=th_(sub)
            v.scale=sc; v.w=(v.umax-v.umin)*sc; v.h=(v.vmax-v.vmin)*sc
            v.place((cx0+cx1)/2,(cy0+cy1)/2-4)
            v.draw(sh); scales.note(sh,f"STEP {st['no']}",sc,[v.bbox()],fit,(cx0,cy0,cx1,cy1-title_h)); low=under_view(sh,v,scale=None if scales.same(sc,sheet_sc) else sc)
            explode_lines(sh,v,pairs)
            mv_ids=list(dict.fromkeys([x for x,_ in st.get('move',[])]+[x for x,_,_ in st.get('custom',[])]))
            bb_=st.get('balloon_base',[b for b in st.get('base',[]) if b not in _done])
            ids=[i for i in dict.fromkeys(mv_ids+bb_) if not byno(items,i).get('no_balloon')]
            sbk={i:([m for j,m in moving if j==i] or (byno(items,i).get('shapes') or []))[:6] for i in ids}
            log.view(f"STEP {st['no']}")
            out=balloon_view(sh,v,sbk,log,margin=9,bounds=(cx0+2,cy0+2,cx1-2,cy1-title_h),drawn=shs,notes=notes,
                             drop=[i for i in ids if i not in mv_ids and not (notes or {}).get(i)] if elsewhere else (),below=low,lay=_BL.read(st['balloon_layout']) if 'balloon_layout' in st else lay)
            _done.update(i for i,_,_ in out)
            sh.txt((cx0+cx1)/2,cy1-2,'\n'.join(tl),h=3.2,bold=True,va='top')
            sh.txt((cx0+cx1)/2,cy1-(7.5 if len(tl)==1 else sub_y),'\n'.join(sl),h=2.4,va='top')
            said='\n'.join(t for t in (st.get('note'),_ST.hidden_line(st)) if t)   # fitted parts a step leaves out are named (DRAWING-RULES 31a)
            if said: sh.txt(cx0+4,cy0+4,said,h=2.4,ha='left',va='bottom')
        frame(sh,dict(info,scale=scale_str(sheet_sc)),no_,nsheets)
        sheets.append(sh)

def make_assembly(spec,out_pdf,png_prefix=None):
    """assembly drawing; sizes print the model's own number, like part drawings (DRAWING-RULES 50a). See _make_assembly."""
    import typed, viewjobs
    from dwg import old_keys, printed_sizes
    old_keys(spec)
    with viewjobs.session(), printed_sizes(typed.load(spec),typed.added(spec),typed.shown(spec)): return _make_assembly(spec,out_pdf,png_prefix)

def _views_wanted(spec,items,every,ctx):
    """[(shape, view, mode)] of every view _make_assembly draws, for viewjobs. One missing here is still drawn, only later."""
    iso=spec.get('iso','iso'); comp=Compound(every)
    out=[(comp,n,mode_for(spec,n)) for n in ('front','top','right')]+[(comp,iso,mode_for(spec,'iso'))]
    def left(hide): return [s for it in items if it['item'] not in hide and not it.get('hide_in_asm') for s in (it.get('shapes') or [])]+list(ctx)
    if spec.get('open_hide'): out.append((Compound(left(set(spec['open_hide']))),iso,None))
    if spec.get('exploded'): out.append((Compound(exploded_shapes(items,_exploded(spec,items),ctx)[0]),spec['exploded'].get('view',iso),None))
    out+=[(Compound(left(set(lv.get('hide',[])))),lv.get('view','top'),None) for lv in spec.get('label_views',[])]
    for st in (st for g in spec.get('stage_sheets',[]) for st in g):
        shs=exploded_shapes(items,st,ctx)[0]
        if shs: out.append((Compound(shs),st.get('view',iso),None))
    return out

def _exploded(spec,items):
    """spec 'exploded' with the rows left in place filled in: all that do not move."""
    ex=dict(spec['exploded']); ex.setdefault('base',[it['item'] for it in items if it.get('shapes') and it['item'] not in {i for i,_ in ex.get('move',[])}])
    return ex

def _make_assembly(spec,out_pdf,png_prefix=None):
    import threads as _TH, viewjobs
    viewjobs.answer(spec)      # a speed that is no choice is refused before the work starts
    import asked; asked_ck=asked.report(spec,build_steps=any(spec.get('stage_sheets') or []),finish=spec.get('finish'),assembly_notes=asked.wants(spec,'assembly_notes'))      # only when a person asked (DRAWING-RULES 40b, 40d)
    lays=_BL.load(spec.get('balloon_layout')); [_BL.read(st.get('balloon_layout')) for g in spec.get('stage_sheets') or [] for st in g]      # a layout that is no choice is refused before the work starts (DRAWING-RULES 27c)
    scales.load(spec)      # scales a person typed, '1:12' (DRAWING-RULES 44b)
    REAL_FACETS[0]=bool(spec.get('real_facets')); _TH.forget(); forget_solids()
    _TH.show(spec.get('cosmetic_threads'))      # no thread lines in an assembly drawing unless a person turns them on (DRAWING-RULES 16e)
    import boards as _BD, meshparts as _MP
    its,mesh_parts=_MP.ready(spec['pn'],spec['items']); spec=dict(spec,items=its) if mesh_parts else spec      # a mesh part is drawn as well as it can be, never held (DRAWING-RULES 16g)
    as_modeled=spec['items']; spec,bds=_BD.swapped(spec); _BD.say(spec['pn'],bds)      # circuit boards draw as a plain board with their main parts (DRAWING-RULES 16f)
    spec,thr,thr_left=_TH.swapped(spec)      # modeled threads draw as the thread symbol (DRAWING-RULES 16b)
    set_sheet(spec,'an assembly')      # the paper, from the sheet template (DRAWING-RULES 43b)
    apply_units(spec,spec.get('file'))   # units follow the model (DRAWING-RULES 43): the assembly STEP, else spec 'units', else blank
    projection_key(spec.get('projection')); [view_mode(k) for k in list((spec.get('view_modes') or {}).values())+[spec.get('view_mode')]]
    # an assembly gets no tolerances, its parts' stack up: its block refers to their drawings (DRAWING-RULES 58e, the owner 2027-01-02).
    # A cable or harness is made as one piece: it keeps its own length block, or the engineer's
    cable=process_kind(spec.get('process'))=='harness'
    asm_tol_ignored=bool(spec.get('tol')) and not cable
    if asm_tol_ignored:
        print(f"NOTE: {spec.get('pn')}: spec 'tol' is not used on an assembly: its block says {ASM_TOL} (DRAWING-RULES 58e)")
    import fasteners as _FA, bomcheck as _BC
    _BC.check_own(spec)
    _FA.check(spec['pn'],spec['items'])   # fastener rows carry SR Fasteners smart part numbers (DRAWING-RULES 104), before the heavy work
    _BC.check(spec['pn'],spec['items'])   # every row has its own number and a description (DRAWING-RULES 102)
    ortho_req=ortho_sheet_key(spec.get('ortho_sheet'))   # where the front / top / right size views go (DRAWING-RULES 13c)
    src=source_name(spec.get('source') or spec.get('file',''))   # SOURCE box: model file name and extension only
    items=spec['items']
    exv=_EX.views(spec); exp=_EX.check(items,exv)+_EX.need_view(items,exv)   # exploded views: BOM rows only, along their axes, one on every assembly (DRAWING-RULES 25a-25c)
    exb=_EX.bom_rows(as_modeled,spec.get('file'))   # a sub-assembly is one BOM row (DRAWING-RULES 102b)
    allsh=[s for it in items for s in (it.get('shapes') or []) if not it.get('hide_in_asm')]
    ctx=spec.get('context',[])  # shapes drawn but not in BOM (phantom-ish)
    comp=Compound(allsh+ctx)
    bb=comp.bounding_box()
    sheets=[]; log=BalloonLog()
    lviews=spec.get('label_views',[])
    cr=company_row(spec)   # whose design: locked to this PC's company and logo unless the spec names a customer (DRAWING-RULES 43)
    info=dict(doc_type='HARNESS DRAWING' if cable else 'ASSEMBLY DRAWING',title=spec['title'],pn=spec['pn'],material='SEE BOM',units=spec.get('units'),source=src,company=cr['company'],
              logo=cr['logo'],projection=spec.get('projection'),drawn=spec.get('drawn'),approved=spec.get('approved'))
    info['tol']=(spec.get('tol') or tol_block(info['units'],'harness')) if cable else tol_block(info['units'],'assembly')   # DRAWING-RULES 58e
    # ---- sheet 1
    revrows,rev,revsrc=resolve_revlog(spec,spec.get('file'))
    info.update(rev=rev_box(spec,rev),revlog=revrows,drawn=spec['_drawn'],date=spec['_approval']['date'])
    sh=Sheet(); occ=Occ(); occ.rects=sh.rects
    rlr=revlog_rect(revrows)      # rev log top right; BOM starts below it
    # BOM: as many rows as fit above the title block on sheet 1; the rest on BOM sheets right after sheet 1, header row
    # repeated on every column, "BOM CONTINUED ON SHEET N" notes
    bcol=spec.get('bom_cols',BOM_COLS); bh=spec.get('bom_h',2.0)
    brows,brh=bom_rows(items,bcol,bh)
    bceil=rlr[1]-BOM_REV_ROOM     # sheet 1: from the title block up to here, rev log free to grow down to it
    bplace=bom_place(spec,sum(bcol))      # a place a person typed for sheet 1's list wins over the automatic one
    rows1,bpages=bom_plan(brows,brh,bceil,bcol,keepouts(1,revrows),first_cols=1 if ortho_req=='bom' else None,place1=bplace)
    # 'bom' needs a BOM sheet: when the whole BOM fits on sheet 1 the views stay there (reported, not an error)
    ortho_bom=ortho_req=='bom' and bool(bpages)
    ortho_warn=[] if ortho_bom or ortho_req=='main' else ["ortho_sheet 'bom': the whole BOM fits on sheet 1, so there is "
                                                         "no BOM sheet; the front / top / right views stay on sheet 1"]
    for w in ortho_warn: print("WARNING: "+w)
    # sheet order is fixed now (sheet 1, BOM sheets, label sheets, install sheets): every sheet reference in the spec is an
    # anchor resolved against it, and a typed sheet number fails the build (DRAWING-RULES 13b)
    order=SR.sheet_order(len(bpages),lviews,[[st['no'] for st in c] for c in stage_chunks(spec.get('stage_sheets',[]))])
    nsheets=len(order); ref=SR.Resolver(SR.anchor_map(order))
    spec=_resolve_sheet_refs(spec,ref)
    if ref.problems:
        raise SR.SheetRefError(f"{spec['pn']}: sheet references (DRAWING-RULES 13b): {ref.problems}")
    from part import trim_notes, trim_step_notes      # no edge-break or deburr wording in a note (DRAWING-RULES 19)
    keep_,refused,trimmed=trim_notes(spec['pn'],spec.get('notes'),asked_ck['asked_for'].get('assembly_notes')); st_new,r_,t_=trim_step_notes(spec)
    spec.update(st_new,notes=finish_note(dict(spec,notes=keep_))); refused+=r_; trimmed+=t_      # spec is this build's own copy (_resolve_sheet_refs)
    lviews=spec.get('label_views',[])
    bom_x1=bplace[0] if bplace else dwg.PW-FRAME_M; bom_x0=bom_x1-sum(bcol)
    # automatic: against the right border, a little space above the title block (DRAWING-RULES 102a)
    bbase=bplace[1] if bplace else floor_under(bom_x0,bom_x1,bceil,keepouts(1,revrows))
    sh.bom_typed=bool(bplace)
    if rows1:
        btop=bom_draw(sh,rows1,brh,bom_x1,bbase,bcol,bh,note=ref("BOM CONTINUED ON {sheet:bom}") if bpages else None)
    else:
        sh.txt(bom_x0,bbase,ref("BILL OF MATERIALS: SEE {sheet:bom}"),h=BOM_NOTE_H,ha='left',va='bottom',bold=True)
        btop=bbase+bom_note_h()
    ybot=rlr[1]-3                 # the right-hand view region runs from above the BOM up to the rev log
    # views region
    bx0=bom_x0-6
    viewjobs.start(spec,lambda:_views_wanted(spec,items,allsh+ctx,ctx))      # slow drawing: ask, or several views at once (viewjobs.py)
    V={n:View(comp,n,1.0,name=n,mode=mode_for(spec,n)) for n in ['front','top','right']}   # display modes: DRAWING-RULES 14
    iso=View(comp,spec.get('iso','iso'),1.0,mode=mode_for(spec,'iso'))
    isos=[('TRIMETRIC VIEW',iso,'assembled',list(allsh+ctx),None)]
    if spec.get('open_hide'):
        hid=set(spec['open_hide'])
        osh=[s for it in items if it['item'] not in hid and not it.get('hide_in_asm') for s in (it.get('shapes') or [])]+list(ctx)
        isos.append((spec.get('open_label','TRIMETRIC - LID REMOVED'),View(Compound(osh),spec.get('iso','iso'),1.0),'open',osh,None))
    if spec.get('exploded'):      # an exploded trimetric on sheet 1: hidden parts pulled out, dotted assembly lines
        ex=_exploded(spec,items); esh,emov,epairs=exploded_shapes(items,ex,ctx)
        isos.append((ex.get('label','EXPLODED VIEW'),View(Compound(esh),ex.get('view',spec.get('iso','iso')),1.0),'exploded',esh,(ex,emov,epairs)))
    Wf=V['front'].w;Hf=V['front'].h;Ht=V['top'].h;Wr=V['right'].w
    gx=gy=24
    def fit_iso(vs,box):
        # place len(vs) iso views side by side (or stacked) in box, return scale
        x0,y0,x1,y1=box; n=len(vs); best=None
        for horiz in (True,False):
            cw=(x1-x0)/(n if horiz else 1); chh=(y1-y0)/(1 if horiz else n)
            sc=min(min((cw-24)/(v.umax-v.umin),(chh-28)/(v.vmax-v.vmin)) for v in vs)
            if best is None or sc>best[0]: best=(sc,horiz)
        return best
    cands=[]
    ivs=[x[1] for x in isos]
    if ortho_bom:      # L0: no size views on sheet 1, the trimetric views get the whole area left of the BOM
        B=(14,view_floor(1)+4,bx0,dwg.PH-14); fi=fit_iso(ivs,B)
        if fi[0]>0: cands.append((fi[0],'L0',None,B,None,fi))
    # L1: ortho left column region A, isos right below BOM
    for frac in (np.linspace(0.3,0.75,10) if not ortho_bom else []):
        xa=14+(dwg.PW-28)*frac
        A=(14,view_floor(1)+4,min(xa,bx0),dwg.PH-14); B=(xa,max(view_floor(1)+4,btop+4),dwg.PW-14,ybot-4)
        if B[3]-B[1]<60 or A[2]-A[0]<60: continue
        s=min((A[2]-A[0]-gx-26)/(Wf+Wr),(A[3]-A[1]-gy-36)/(Hf+Ht))
        fi=fit_iso(ivs,B)
        if s<=0 or fi[0]<=0: continue
        cands.append((min(fi[0],np.sqrt(pick_scale(s)*1.4*fi[0])),'L1',A,B,s,fi))
    # L2: isos on top-left, ortho bottom-left (for tall BOMs)
    for frac in (np.linspace(0.35,0.65,7) if not ortho_bom else []):
        ya=view_floor(1)+4+(dwg.PH-14-view_floor(1)-4)*frac
        A=(14,view_floor(1)+4,bx0,ya); B=(14,ya,bx0,dwg.PH-14)
        s=min((A[2]-A[0]-gx-26)/(Wf+Wr),(A[3]-A[1]-gy-36)/(Hf+Ht))
        fi=fit_iso(ivs,B)
        if s<=0 or fi[0]<=0: continue
        cands.append((min(fi[0],np.sqrt(pick_scale(s)*1.4*fi[0])),'L2',A,B,s,fi))
    dim_x=[]   # overall dims whose extension lines still cross a line on every side (checks: dim_crossings)
    def draw_ortho(sh,A,s,sheet_scale,room):
        """the front / top / right views with their overall reference sizes, centred in region A at scale s"""
        for v in V.values(): v.scale=s; v.w=(v.umax-v.umin)*s; v.h=(v.vmax-v.vmin)*s
        tw=V['front'].w+gx+V['right'].w; th=V['front'].h+gy+V['top'].h
        ox=A[0]+14+(A[2]-A[0]-14-tw)/2; oy=A[1]+24+(A[3]-A[1]-24-th)/2
        if projection_key(spec.get('projection'))=='first':   # top below the front, right view to its left (DRAWING-RULES 46)
            fx=ox+V['right'].w+gx+V['front'].w/2; fy=oy+V['top'].h+gy+V['front'].h/2
            V['front'].place(fx,fy); V['top'].place(fx,oy+V['top'].h/2); V['right'].place(ox+V['right'].w/2,fy)
        else:
            V['front'].place(ox+V['front'].w/2,oy+V['front'].h/2)
            V['top'].place(ox+V['front'].w/2,oy+V['front'].h+gy+V['top'].h/2)
            V['right'].place(ox+V['front'].w+gx+V['right'].w/2,oy+V['front'].h/2)
        for v in V.values(): v.draw(sh); sh.rects.append(v.bbox())
        scales.note(sh,'SHEET',s,[v.bbox() for v in V.values()],room,(0,A[1],dwg.PW,dwg.PH))
        # overall reference dims
        # from the real edges, on the side whose extension lines cross the fewest lines (DRAWING-RULES 62)
        def at9(v): return lambda sd,pr:{'below':v.bbox()[1]-9,'above':v.bbox()[3]+9,'left':v.bbox()[0]-9,'right':v.bbox()[2]+9}[sd]
        fv=V['front']; rv=V['right']
        overall_dim(sh,fv,'h',f"({size_at('front','X',bb.size.X)})",('below','above'),at9(fv),dim_x)
        overall_dim(sh,fv,'v',f"({size_at('front','Y',bb.size.Z)})",('left','right'),at9(fv),dim_x)
        overall_dim(sh,rv,'h',f"({size_at('right','X',bb.size.Y)})",('below','above'),at9(rv),dim_x)
        cap_y=fv.bbox()[1]-17 if projection_key(spec.get('projection'))=='third' else V['top'].bbox()[1]-6   # under the lowest view
        # standard views carry no caption; their scale is printed only where it differs from the sheet's (DRAWING-RULES 44)
        if not scales.same(s,sheet_scale): sh.txt(fv.cx+ (V['right'].cx-fv.cx)/2,cap_y,f"SCALE {scale_str(s)}",h=3.0,bold=True,va='top')
    # a typed scale is kept: of the layouts, the one where it fits (DRAWING-RULES 44b)
    s_t,iso_t=spec.get('scale'),spec.get('iso_scale'); ex_t=(spec.get('exploded') or {}).get('scale')
    big=max([q for q in (iso_t,ex_t) if isinstance(q,scales.Typed)],default=None); ty=None if ortho_bom or not isinstance(s_t,scales.Typed) else s_t
    fit_t=lambda c:min(1.0,c[4]/ty if ty else 1.0,c[5][0]*0.92/big if big else 1.0)      # under 1: not enough room
    _,lay,A,B,s,(si,horiz)=max(cands,key=lambda c:(round(fit_t(c),9),c[0]))
    ry0=A[1] if A else view_floor(1)+4
    if not ortho_bom:
        room=s; s=s_t or pick_scale(s)
        draw_ortho(sh,A,s,s,room)
    n=len(isos); am=spec.get('anchor_max',6)
    # the assembled trimetric is ballooned last (DRAWING-RULES 26, the owner 2026-12-22) unless the spec lists its items
    iso_last=(spec.get('iso_balloons') or {}).get('assembled') is None
    ov_ex=(spec.get('iso_balloons') or {}).get('exploded')
    def cell_of(k):
        cw,chh=(B[2]-B[0])/n,(B[3]-B[1])/n
        return (B[0]+k*cw,B[1],B[0]+(k+1)*cw,B[3]) if horiz else (B[0],B[3]-(k+1)*chh,B[2],B[3]-k*chh)
    def room1(k,v):
        """where a crowded trimetric's longer leaders may go on sheet 1: free paper round it, clear of what is still to come: the frame's blocks,
        the notes, the other trimetrics and a row of balloons round them (DRAWING-RULES 27a)"""
        later=[q for _,q in keepouts(1,revrows)]+([(FRAME_M,FRAME_M,14+130,ry0)] if spec.get('notes') else [])
        for j,(_,w,*_) in enumerate(isos):
            if j<k: a=w.bbox(); later.append((a[0]-20,a[1]-20,a[2]+20,a[3]+20))
            elif j>k: later.append(cell_of(j))
        return _BR.around(sh,v,paper(),later)
    elsewhere=iso_last      # a crowded view may leave an item to another one, unless the spec says which view has which balloon
    for k,(lbl,v,which,drawn,exd) in enumerate(isos):
        cell=cell_of(k)
        # at the sheet scale where that fits, else the largest standard scale that does, printed under the view (DRAWING-RULES 44a)
        own=ex_t if which=='exploded' else iso_t
        isc=own or (s if (not ortho_bom and s<=si*0.92+1e-9) else pick_scale(si*0.92))
        if k==0: isc0=isc      # 'bom': the trimetric's scale is sheet 1's
        v.scale=isc; v.w=(v.umax-v.umin)*v.scale; v.h=(v.vmax-v.vmin)*v.scale
        # no caption under the trimetric, lid-removed or exploded view (DRAWING-RULES 44, the owner 2026-12-22: "the view
        # labeling isn't needed"); only a label the spec typed itself is printed. The label still names the view in the checks.
        cap=lbl if lbl not in ISO_LABELS else None
        v.place((cell[0]+cell[2])/2,(cell[1]+cell[3])/2+(5 if cap else 0))
        v.draw(sh); occ.add(v.bbox()); scales.note(sh,'EXPLODED VIEW' if exd else 'TRIMETRIC',own,[v.bbox()],si*0.92,(0,B[1],dwg.PW,dwg.PH))
        low=under_view(sh,v,cap,None if scales.same(isc,isc0 if ortho_bom else s) else isc)
        if which=='assembled' and iso_last:   # ballooned last, only with what no other view can show (DRAWING-RULES 26)
            iso_last=(lbl,v,drawn,cell,low); continue
        log.view(lbl)
        if exd:
            ex,emov,epairs=exd; explode_lines(sh,v,epairs)
            sel=_iso_selection(spec,items,'exploded')
            moved=[i for i,_ in ex.get('move',[])]+[i for i,_,_ in ex.get('custom',[])]
            # the exploded view takes the moved parts and, by default, every part no earlier view has ballooned (rule 26)
            dflt=moved+([it['item'] for it in sel if it['item'] not in log.ballooned] if iso_last and ov_ex is None else [])
            want=set(ex.get('balloon',dflt))
            sbk={it['item']:([m for j,m in emov if j==it['item']] or it['shapes']) for it in sel if it['item'] in want}
        else:
            sel=_iso_selection(spec,items,which)
            sbk={it['item']:it['shapes'] for it in sel}
        free_to=elsewhere and (spec.get('iso_balloons') or {}).get(which) is None and not (exd and 'balloon' in exd[0])
        balloon_view(sh,v,sbk,log,margin=9,bounds=(cell[0]+1,cell[1]+(10 if cap else 1),cell[2]-1,cell[3]-1),am=am,drawn=drawn,room=room1(k,v),drop=set(sbk) if free_to else (),below=low,every=_exploded_all(items,emov,exd[0].get('base')) if exd else None,lay=lays[which])
    if spec.get('notes'): notes_block(sh,14,ry0-2,spec['notes'],h=2.2,width=130)
    info1=dict(info,scale=scale_str(s if not ortho_bom else isc0))   # 'bom': sheet 1 holds only trimetric views, at one scale unless one is typed
    frame(sh,info1,1,nsheets)
    if not ortho_bom: sh.anch['view'].update(V)
    sh.anch['view']['iso']=iso
    sheets.append(sh); ortho_no=None if ortho_bom else 1
    # ---- BOM continuation sheets, right after sheet 1
    bom_sheets=[]
    for pi,cols in enumerate(bpages):
        sh=Sheet(); no_=len(sheets)+1
        frm="{sheet:main}" if pi==0 else "{sheet:bom:%d}"%pi
        sh.txt(dwg.PW/2,dwg.PH-FRAME_M-4,ref(f"BILL OF MATERIALS (CONTINUED FROM {frm})"),h=3.6,bold=True,va='top')
        for ci,(x1c,ybc,rs) in enumerate(cols):
            last=ci==len(cols)-1 and pi<len(bpages)-1
            bom_draw(sh,rs,brh,x1c,ybc,bcol,bh,note=ref("BOM CONTINUED ON {sheet:bom:%d}"%(pi+2)) if last else None)
        bsc=info1['scale']   # a sheet of tables alone carries the drawing's own scale, sheet 1's (DRAWING-RULES 44a)
        if ortho_bom and pi==0:   # the size views in the free area right of the BOM column, as large as fit (DRAWING-RULES 13c)
            A=(max(cols[-1][0],BOM_CONT_X0+sum(bcol))+BOM_COL_GAP,view_floor(no_),dwg.PW-FRAME_M-2,dwg.PH-FRAME_M-14)
            sf=min((A[2]-A[0]-gx-26)/(Wf+Wr),(A[3]-A[1]-gy-36)/(Hf+Ht))
            if sf<=0: raise LayoutOverlap(f"{spec['pn']}: ortho_sheet 'bom': no room for the front / top / right views beside the BOM")
            os_=s_t or pick_scale(sf); draw_ortho(sh,A,os_,os_,sf)   # the title block carries this scale
            sh.anch['view'].update(V); bsc=scale_str(os_); ortho_no=no_
        frame(sh,dict(info,scale=bsc),no_,nsheets)
        sheets.append(sh); bom_sheets.append(no_)
    # ---- label sheets: one view, every fuse / relay ballooned with the circuit it serves, every harness wire
    #      connection point labelled with the harness drawing's wire-end label (DRAWING-RULES 27, 28)
    for li,lv in enumerate(lviews):
        sh=Sheet()
        hide=set(lv.get('hide',[]))
        lsh=[s for it in items if it['item'] not in hide and not it.get('hide_in_asm') for s in (it.get('shapes') or [])]+list(ctx)
        v=View(Compound(lsh),lv.get('view','top'),1.0); sh.label_view=str(lv.get('view','top'))
        fl=view_floor(len(sheets)+1)
        colw=lv.get('col_w',112); area=(14+colw,fl,dwg.PW-14-colw,dwg.PH-24)
        sc=min((area[2]-area[0]-28)/(v.umax-v.umin),(area[3]-area[1]-16)/(v.vmax-v.vmin))
        room=sc; sc=lv.get('scale') or pick_scale(sc)
        v.scale=sc; v.w=(v.umax-v.umin)*sc; v.h=(v.vmax-v.vmin)*sc
        v.place((area[0]+area[2])/2,(area[1]+area[3])/2)
        v.draw(sh); scales.note(sh,f'LABEL VIEW {li+1}',sc,[v.bbox()],room,area)
        log.view(f"LABELS {li+1}")
        ents=_label_entries(v,items,lv,lsh,log)
        column_labels(sh,v,ents,(14,fl,dwg.PW-14,dwg.PH-16),log=log,th=lv.get('text_h',2.2),col_w=colw)
        sh.txt(dwg.PW/2,dwg.PH-14,lv.get('title','FUSE, RELAY AND WIRE LABELS'),h=3.6,bold=True,va='top')
        sh.txt(dwg.PW/2,dwg.PH-20,f"{lv.get('view','top').upper()} VIEW  SCALE {scale_str(sc)}",h=2.6,va='top')
        frame(sh,dict(info,scale=scale_str(sc)),len(sheets)+1,nsheets)
        sheets.append(sh)
    add_stage_sheets(sheets,items,spec.get('stage_sheets',[]),ctx,info,nsheets,log,iso=spec.get('iso','iso'),notes=spec.get('stage_notes'),scale=spec.get('step_scale'),elsewhere=bool(iso_last),lay=lays['steps'])
    if iso_last:   # what the exploded view and install steps could not show: a front, top or right view, then the trimetric
        live=[it for it in items if it.get('shapes') and not it.get('hide_in_asm') and not it.get('no_balloon')]
        rest=lambda:[it for it in live if it['item'] not in log.ballooned and not any(it['item'] in h['left'] for h in log.held)]
        if ortho_no is not None:
            for vn in ('front','top','right'):
                if rest(): _ortho_balloons(sheets[ortho_no-1],V[vn],vn,{it['item']:it['shapes'] for it in rest()},log,list(allsh+ctx),am,lay=lays[vn])
        places=[(sheets[ortho_no-1],V[vn],f"{vn.upper()} VIEW",ORTHO_MARGIN,paper(),lays[vn],False) for vn in ('front','top','right')] if ortho_no is not None else []
        if iso_last is not True:
            lbl,v,drawn,cell,low=iso_last; box=(cell[0]+1,cell[1]+(1 if lbl in ISO_LABELS else 10),cell[2]-1,cell[3]-1); places.append((sheets[0],v,lbl,9,box,lays['assembled'],True))
            if rest():
                log.view(lbl)
                balloon_view(sheets[0],v,{it['item']:it['shapes'] for it in rest()},log,margin=9,bounds=box,am=am,drawn=drawn,room=_BR.around(sheets[0],v,box),drop={it['item'] for it in rest()} if places[:-1] else (),below=low,lay=lays['assembled'])
        if log.held: _second_views(log,places,live,list(allsh+ctx),am)
    assert len(sheets)==nsheets and [s.sheet_no for s in sheets]==[o[0] for o in order], "sheet order drifted from the plan"
    import noteflags as _NF
    nf=_NF.apply(spec,sheets,PW=dwg.PW,PH=dwg.PH)   # numbered note flags (DRAWING-RULES 101), before the triangles
    import revmarks as _RM
    rm=_RM.apply(spec,sheets,rev,revsrc if revsrc and os.path.isfile(str(revsrc)) else None,PW=dwg.PW,PH=dwg.PH,anchors=ref.amap)
    rm.update(_RM.check(spec,rev,rm,revsrc if revsrc and os.path.isfile(str(revsrc)) else None))
    # nothing may touch the title block, tolerance block, rev log or border (tables, notes, views, balloons, triangles)
    lay=[p for i,s in enumerate(sheets) for p in layout_problems(s,i+1)]
    tsc=typed_scales(sheets,lay)
    # every sheet number printed outside the title block came from an anchor; rev marks placed by anchor, not by number
    srp=ref.drawn_problems(sheets)+[dict(where='rev_marks',text=str(m),problem=m['why']) for m in rm.get('rev_marks_unplaced',[])
                                    if str(m.get('why','')).startswith(('typed sheet','sheet anchor'))]
    check_typed(spec['pn'],sheets)
    render(sheets,out_pdf,None,png_prefix)
    want=[it['item'] for it in items if it.get('shapes') and not it.get('hide_in_asm') and not it.get('no_balloon')]
    nb=[i for i in want if i not in log.ballooned]
    sord=[dict(sheet=no_,kind=k,**{a:b for a,b in inf.items() if b is not None}) for no_,k,inf in order]
    import revcompare as _RC
    szc=size_checks(sheets,info.get('tol'))
    rc=_RC.report(out_pdf,spec,rev,info.get('tol'),szc.get('added_tolerances'),spec.get('notes'),items,revsrc if revsrc and os.path.isfile(str(revsrc)) else None)
    ck=write_checks(out_pdf,spec['pn'],log,spec.get('notes'),info.get('tol'),
                    dict(not_ballooned=nb,company_row=cr['report'],sheets=len(sheets),sheet_order=sord,bom_sheets=bom_sheets,bom_order_problems=_BC.order_problems(sheets),layout_overlaps=lay,**tsc,dim_crossings=dim_x,
                         sheet_refs=ref.refs,sheet_ref_problems=srp,units_source=spec.get('_units_src'),
                         units_warnings=spec.get('_units_warn') or [],projection=projection_key(spec.get('projection')),
                         view_modes=dict({k:v.mode for k,v in V.items()},iso=iso.mode),
                         ortho_sheet=ortho_no,ortho_scale=scale_str(V['front'].scale),ortho_warnings=ortho_warn,**szc,**rc,
                         asm_tol_ignored=asm_tol_ignored,notes_refused=refused,notes_trimmed=trimmed,
                         **asked_ck,**gate.from_spec(spec,'assembly',len(sheets)),**_ST.report(spec['pn'],spec.get('stage_sheets'),spec.get('items')),**_EX.report(spec['pn'],exp,exb),circuit_boards=bds,threads=[t.row() for t in thr],thread_warnings=thr_left,
                         view_follow_warnings=view_follow_warnings(spec),mesh_parts=mesh_parts,leaders_over_parts=[dict(view=v_['view'],item=k_,parts=n_) for v_ in log.views for k_,n_ in (v_.pop('leaders_over_parts',None) or {}).items()],**_asm_draft(spec,sheets,lviews,ortho_no),**rm,**nf))
    if lay:
        raise LayoutOverlap(f"{spec['pn']}: {len(lay)} item(s) touch the title block, tolerance block, rev log or border "
                            f"(first: {lay[0]}); see {os.path.splitext(out_pdf)[0]}.checks.json 'layout_overlaps'"+scales.hint(tsc))
    if srp:
        raise SR.SheetRefError(f"{spec['pn']}: sheet references (DRAWING-RULES 13b): {srp}")
    _BC.raise_if_order_problems(spec['pn'],ck['bom_order_problems'])
    _EX.raise_if_problems(spec['pn'],ck)
    _ST.raise_if_problems(spec['pn'],ck)
    _NF.raise_if_problems(spec['pn'],nf)
    _RM.raise_if_problems(spec['pn'],ck)
    _RC.raise_if_problems(spec['pn'],ck)
    return ck

def _asm_draft(spec,sheets,lviews,ortho_no):
    """the part-drawing report entries an assembly package has too, so one reading list fits both (DRAWING-RULES 109):
    drafting_warnings: text over text or a line through text, per sheet; sizes_missing: an overall size the size views do not
    give; unclear_dims: none, the only sizes are the three overall ones, taken on the outline; repeated_views: a standard
    view drawn again on a label sheet."""
    import draftcheck
    dfw=[]
    for no_,sh in enumerate(sheets,1):
        try: dfw+=[dict(w,sheet=no_) for w in draftcheck.text_overlaps(sh)]
        except Exception as e: print(f"WARNING: {spec['pn']}: drafting check failed on sheet {no_}: {e!r}"); dfw.append(dict(draftcheck.failed(e),sheet=no_))
    if dfw: print(f"WARNING: {spec['pn']}: {len(dfw)} drafting-practice problem(s) (DRAWING-RULES 109): {[(w['sheet'],w['problem'],w['dim']) for w in dfw[:8]]}")
    szm=[] if ortho_no is not None else [dict(size=k,why='the front / top / right size views are not drawn') for k in ('X','Y','Z')]
    seen={}
    for vn in ('front','top','right'):
        if ortho_no is not None: seen.setdefault(vn,[]).append(ortho_no)
    for no_,sh in enumerate(sheets,1):
        vn=getattr(sh,'label_view',None)
        if vn: seen.setdefault(vn,[]).append(no_)
    rep={k:v for k,v in seen.items() if len(v)>1}
    if rep: print(f"NOTE: {spec['pn']}: views on more than one sheet {rep}: only for a section, detail or room (DRAWING-RULES 45)")
    return dict(drafting_warnings=dfw,sizes_missing=szm,unclear_dims=[],repeated_views=rep)

ORTHO_SHEETS=('main','bom')

def ortho_sheet_key(v):
    """spec 'ortho_sheet': 'main' (default, the size views on sheet 1) or 'bom' (on the first BOM sheet, beside the list)."""
    k=str(v or 'main').strip().lower()
    if k not in ORTHO_SHEETS: raise ValueError(f"ortho_sheet {v!r}: use 'main' (default) or 'bom' (DRAWING-RULES 13c)")
    return k

def _resolve_sheet_refs(spec,ref):
    """a copy of spec with every sheet anchor in its printed text resolved (notes, step titles / subtitles / notes, balloon
    notes, label-view titles, iso labels); typed sheet numbers are recorded as problems by ref."""
    s=dict(spec)
    if s.get('notes'): s['notes']=[ref(n,f"notes[{i+1}]") for i,n in enumerate(s['notes'])]
    if s.get('stage_notes'): s['stage_notes']={k:ref(v,f"stage_notes[{k}]") for k,v in s['stage_notes'].items()}
    def st_(st):
        st=dict(st)
        for k in ('title','subtitle','note'):
            if st.get(k) is not None: st[k]=ref(st[k],f"step {st.get('no')} {k}")
        return st
    if s.get('stage_sheets'): s['stage_sheets']=[[st_(st) for st in g] for g in s['stage_sheets']]
    if s.get('label_views'):
        s['label_views']=[dict(lv,**({'title':ref(lv['title'],f"label_views[{i+1}] title")} if lv.get('title') else {}))
                          for i,lv in enumerate(s['label_views'])]
    if s.get('open_label'): s['open_label']=ref(s['open_label'],'open_label')
    if s.get('exploded') and s['exploded'].get('label'):
        s['exploded']=dict(s['exploded'],label=ref(s['exploded']['label'],'exploded label'))
    return s

def byno(items,i):
    for it in items:
        if it['item']==i: return it
    raise KeyError(i)
