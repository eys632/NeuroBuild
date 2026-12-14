"""Additional alternatives specified AFTER primary observations, never substituted for main scores."""
from math import pi,cos,sin
from pathlib import Path
import json,os,datetime,sys,inspect,time,traceback
import FreeCAD as App
import Part,Mesh
from shapely.geometry import Polygon
from shapely.affinity import scale
import construct as c
import reference as ref
import transfer
import direct
from worker import sha,write,encode,memory,clock,export_mesh
import verify

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]/'runtime/foundations/02'
PARAMS={k:p for k,_,p,_ in json.loads((HERE/'base.json').read_bytes())+json.loads((HERE/'transfer.json').read_bytes())}
V=App.Vector


def changing(p):
    a,b,H=p['a'],p['b'],p['H']
    def section(z):
        q=z/H
        w=a*(1-q)+400*q
        bottom=a*(1-q)+600*q
        top=a*(1-q)+b*q
        return Polygon([(-bottom,-w),(bottom,-w),(top,w),(-top,w)])
    return dict(parts=1,axis=2,holes=[],limit=(-a,-a,0,a,a,H),
                planes=[(q*H,section(q*H)) for q in ref.FRACTIONS],
                volume=(section(0).area+4*section(H/2).area+section(H).area)*H/6)


def trapezoid(g,arm,p):
    a,b,H=p['a'],p['b'],p['H']
    start=direct.rectangle(a,a)
    end=[(-600,-400),(600,-400),(b,400),(-b,400)]
    if arm=='C':
        return g.loft([g.polygon([(x,y,z) for x,y in ring]) for ring,z in [(start,0),(end,H)]])
    if arm=='D':
        start=direct.divide(start,24)
        end=direct.divide(end,24)
        return direct.skin([[(x+(u-x)*i/24,y+(v-y)*i/24,i*H/24)
                            for (x,y),(u,v) in zip(start,end)] for i in range(25)])
    layers=[]
    m=10 if arm=='A' else 24
    for i,t in enumerate(c.grid(m)):
        ring=[(x+(u-x)*t,y+(v-y)*t) for (x,y),(u,v) in zip(start,end)]
        if arm=='B':
            layers.append(g.slab(ring,i*H/m,(i+1)*H/m))
        else:
            height=ring[2][1]-ring[0][1]
            for j,s in enumerate(c.grid(10)):
                r=ring[1][0]*(1-s)+ring[2][0]*s
                layers.append(g.box((2*r,height/10,H/m),(-r,ring[0][1]+height*j/10,i*H/m)))
    return g.join(layers)


def clipped(g,name,p):
    # Take n dot x <= d. A rotated box's upper plane cuts a bounded domain.
    if name=='roof':
        a=p['rise']/p['L']
        size=(p['L'],p['W'],p['rise']+p['t'])
        start=(0,0,0)
        half=[((-a,0,1),p['t']),((a,0,-1),0)]
    elif name in ('taper','cross'):
        a=p['a']
        b=p['b'] if name=='cross' else a
        size=(2*a,2*b,p['H'])
        start=(-a,-b,0)
        top=0 if name=='cross' else p['b']
        half=[((s,0,(a-top)/p['H']),a) for s in (1,-1)]+[((0,s,(b-top)/p['H']),b) for s in (1,-1)]
    else:
        R=p['R']
        size=(2*R+p['dx'],2*R,p['H'])
        start=(-R,-R,0)
        half=[((cos(u),sin(u),-cos(u)*p['dx']/p['H']),R*cos(pi/6))
              for u in [(i+.5)*pi/3 for i in range(6)]]
    obj=g.box(size,start)
    for n,d in half:
        blk=g.box((20000,20000,10000),(-10000,-10000,-10000))
        g.log('align_normal',n)
        blk.Placement=App.Placement(V(),App.Rotation(V(0,0,1),V(*n))).multiply(blk.Placement)
        shift=V(*n)*(d/V(*n).dot(V(*n)))
        obj=g.common(obj,g.move(blk,tuple(shift)))
    return obj


def alternate(g,name,p):
    if name=='taper':
        a,b,H=p['a'],p['b'],p['H']
        first=g.xz([(-a,0),(a,0),(b,H),(-b,H)],-a,a)
        return g.common(first,g.rotate(first,pi/2))
    if name=='cross':
        return g.loft([g.polygon([(x,y,0) for x,y in direct.rectangle(p['a'],p['b'])]),Part.Vertex(0,0,p['H'])])
    if name=='return':
        R,w,d,H=p['R'],p['w'],p['d'],p['H']
        ring=[(-w,0),(-w/2,H),(w/2,H),(w,0)]
        sections=[g.polygon([(R+x,-d,z) for x,z in ring])]
        sections.extend(g.polygon([c.point(R+x,i*pi/64,z) for x,z in ring]) for i in range(65))
        return g.loft(sections+[g.polygon([(-R-x,-d,z) for x,z in ring])])
    raise KeyError(name)


def transform(g,name,p,mode,method):
    if mode=='array':
        if method=='copies':
            return c.planar(g,name,p)
        n=p['n']
        return Part.makeCompound([g.push(g.sector(i*2*pi/n,(i+1)*2*pi/n,p['r'],p['R'],p['h']*i),(0,0,p['t'])) for i in range(n)])
    if method=='direct':
        solid=c.planar(g,name,p)
        if mode=='mirror':
            g.log('mirror')
            return solid.mirror(V(),V(1,0,0))
        g.log('scale')
        solid.scale(1.25)
        return solid
    a,b=(-1,1) if mode=='mirror' else (1.25,1.25)
    L,W,t,H=p['L'],p['W'],p['t'],p['H']
    return g.slab([(a*x,b*y) for x,y in [(0,0),(L,0),(L,t),(t,t),(t,W),(0,W)]],0,b*H)


def task(name,p,arm,variant,g):
    if name=='trapezoid':
        return changing(p),lambda:trapezoid(g,arm,p)
    goal=transfer.goal(name,p) if name in ('cross','return','slant') else ref.target(name,p)
    if variant=='planes':
        return goal,lambda:clipped(g,name,p)
    if variant=='replace':
        return goal,lambda:alternate(g,name,p)
    mode,method=variant.split('_')
    if mode in ('mirror','scale'):
        a,b=(-1,1) if mode=='mirror' else (1.25,1.25)
        goal['planes']=[(z*b,scale(outline,xfact=a,yfact=b,origin=(0,0))) for z,outline in goal['planes']]
        goal['volume']*=b**3
        goal['limit']=(min(a*p['L'],0),0,0,max(a*p['L'],0),b*p['W'],b*p['H'])
    return goal,lambda:transform(g,name,p,mode,method)


def single(folder,name,p,arm,variant):
    folder.mkdir()
    os.chdir(folder)
    g=c.Ops()
    goal,build=task(name,p,arm,variant,g)
    entry=f"g=construct.Ops()\nresult=task({name!r},{p!r},{arm!r},{variant!r},g)[1]()"
    source=inspect.getsource(trapezoid if name=='trapezoid' else clipped if variant=='planes'
                             else alternate if variant=='replace' else transform)
    Path('used.py.txt').write_text(entry+'\n\n'+source,encoding='utf8')
    r=dict(config=dict(id=name,p=p,arm=arm,variant=variant),command=entry,passed=False,saved=False,valid=False,
           parameters=len(p),input_bytes=len(encode(dict(arm=arm,name=name,p=p))),command_bytes=len(entry.encode()))
    try:
        start=clock()
        obj=build()
        r['gen_ms']=clock()-start
        r['ops']=dict(vertex=len(obj[0]),triangle=len(obj[1])) if arm=='D' else dict(g.count)
        if arm!='D':
            write('commands.json',g.calls)
        r['expanded_bytes']=len(encode(obj if arm=='D' else g.calls))
        path=Path('final.obj' if arm=='D' else 'final.brep')
        start=clock()
        if arm=='D':
            export_mesh(path,obj)
        else:
            obj.exportBrep(str(path))
        r.update(save_ms=clock()-start,saved=True,sha256=sha(path),file_bytes=path.stat().st_size)
        start=clock()
        obs=verify.audit(path,goal)
        r['verify_ms']=clock()-start
        write('geometry.json',obs.pop('mesh'))
        r.update(obs)
        r['reason']=', '.join(k for k,v in obs['tests'].items() if not v) or '모든 표본 기준 통과'
    except Exception as exc:
        traceback.print_exc()
        r['reason']=str(exc)
    write('score.json',r)
    print(folder.name,r['reason'])
    return r


def bottom(mesh,R):
    tri=verify.np.array(mesh['v'])[verify.np.array(mesh['f'])]
    selected=tri[(tri[:,:,2].max(axis=1)>=-1)&(tri[:,:,2].min(axis=1)<=10)]
    # Conservative test of XY projection for triangles in contact with the slab.
    pts=[(i*R/6,j*R/6) for i in range(-2,3) for j in range(-2,3)]
    return dict(trials=len(pts),blocked=len(verify.passages(selected[:,:,[0,2,1]],pts)))


def main():
    out=LAB/('extra-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    out.mkdir()
    print(out)
    jobs=[('trapezoid',dict(b=b,a=800,H=1600),arm,phase)
          for arm in 'ABCD' for b,phase in [(250,'base'),(280,'edit')]]
    jobs += [(n,PARAMS[n],'A','planes') for n in ('roof','cross','taper','slant')]
    jobs += [(n,PARAMS[n],a,'replace') for n,a in [('cross','C'),('return','C'),('taper','B')]]
    jobs += [('elbow',PARAMS['elbow'],'B',n+'_'+m) for n in ('scale','mirror') for m in ('direct','profile')]
    jobs += [('spiral',PARAMS['spiral'],'B','array_'+m) for m in ('copies','explicit')]
    write(out/'plan.json',dict(tasks=jobs,program=sha(Path(__file__)),version=[App.Version(),Part.OCC_VERSION]))
    result={}
    for n,p,a,variant in jobs:
        key='-'.join((n,a,variant))
        result[key]=single(out/key,n,p,a,variant)
    write(out/'all.json',result)
    rows={}
    for folder in next(LAB.glob('main-20*')).glob('shell-*'):
        p=json.loads((folder/'task.json').read_bytes())['p']
        rows[folder.name]=bottom(json.loads((folder/'geometry.json').read_bytes()),p['R']-p['t'])
    film=Part.makeCylinder(300,.25)
    rows['film']=bottom(verify.display(*verify.topology(verify.triangulate(film))),1260)
    print(rows)
    write(out/'bottom.json',rows)
    write(out/'manifest.json',{p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()})


if __name__=='__main__':
    main()
