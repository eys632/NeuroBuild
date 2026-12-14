"""Fresh compositions after the operators were frozen. No additions to Ops."""
from math import pi, sin, cos, sqrt
import Part
from construct import point, grid, X, Z, blocks, planar
import direct


def create(g,arm,name,p):
    if name=='turn90':
        if arm=='D':
            v,f=direct.build('elbow',p)
            return [(310-y,x-270,z) for x,y,z in v],f
        return g.move(g.rotate((blocks if arm=='A' else planar)(g,'elbow',p),pi/2),(310,-270,0))
    H=p['H']
    if name=='double':
        L,c,s,t=p['L'],p['c'],p['s'],p['t']
        cuts=[(-c,p['R']),(c,p['r'])]
        if arm=='D':
            loop=[(-L/2,0)]
            for x,r in cuts:
                loop.append((x-r,0))
                loop.extend((x-r*cos(i*pi/64),s+r*sin(i*pi/64)) for i in range(65))
                loop.append((x+r,0))
            loop.extend([(L/2,0),(L/2,H),(-L/2,H)])
            return direct.flat(loop,t,xz=True)
        if arm=='A':
            shape=g.box((L,t,H),(-L/2,0,0))
            for x,r in cuts:
                shape=g.cut(shape,g.join([g.box((2*r/24,t+4,s+2+r*sqrt(4*u*(1-u))),
                                                (x-r+i*2*r/24,-2,-2)) for i,u in enumerate(grid(24))]))
        else:
            shape=g.xz([(-L/2,0),(L/2,0),(L/2,H),(-L/2,H)],0,t)
            for x,r in cuts:
                ps=[(x-r,-2,s),(x-r,-2,-2),(x+r,-2,-2),(x+r,-2,s)]
                boundary=[g.line(a,b) for a,b in zip(ps,ps[1:])]+g.circular((x,-2,s),r,X,Z,0,pi)
                shape=g.cut(shape,g.push(Part.Wire(boundary),(0,t+4,0)))
        return shape
    if name=='return':
        R,d,w=p['R'],p['d'],p['w']
        profile=[(-w,0),(-w/2,H),(w/2,H),(w,0)]
        if arm=='D':
            sections=[[(R+a,-d,z) for a,z in profile]]
            sections+=[[point(R+a,pi*i/64,z) for a,z in profile] for i in range(65)]
            return direct.skin(sections+[[(-R-a,-d,z) for a,z in profile]])
        if arm=='C':
            path=Part.Wire([g.line((R,-d,0),(R,0,0)),*g.circular((0,0,0),R,X,(0,1,0),0,pi),
                            g.line((-R,0,0),(-R,-d,0))])
            return g.sweep(path,g.polygon([(R+a,-d,z) for a,z in profile]))
        if arm=='B':
            layers=[]
            for i,u in enumerate(grid(20)):
                a=w*(1-u/2)
                left=[(R+a,0,0),(R+a,-d,0),(R-a,-d,0),(R-a,0,0)]
                right=[(-R+a,0,0),(-R+a,-d,0),(-R-a,-d,0),(-R-a,0,0)]
                edges=[g.line(x,y) for x,y in zip(left,left[1:])]
                edges+=g.circular((0,0,0),R-a,X,(0,1,0),0,pi)
                edges+=[g.line(x,y) for x,y in zip(right,right[1:])]
                edges+=g.circular((0,0,0),R+a,X,(0,1,0),pi,0)
                layers.append(g.move(g.push(Part.Wire(edges),(0,0,H/20)),(0,0,i*H/20)))
            return g.join(layers)
        a=.75*w
        arc=[g.rotate(g.box((2*a,(R+a)*pi/24,H),(R-a,-(R+a)*pi/48,0)),u*pi) for u in grid(24)]
        return g.join(arc+[g.box((2*a,d,H),(x-a,-d,0)) for x in (-R,R)])
    if name=='slant':
        R,dx=p['R'],p['dx']
        poly=[point(R,pi*i/3) for i in range(6)]
        if arm=='D':
            return direct.skin([poly,[(x+dx,y,H) for x,y,z in poly]])
        if arm in ('B','C'):
            return g.push(g.polygon(poly),(dx,0,H))
        chunks=[]
        for j,q in enumerate(grid(8)):
            for i,u in enumerate(grid(12)):
                w=R*(1-abs(u-.5))
                chunks.append(g.box((2*w,sqrt(3)*R/12,H/8),(q*dx-w,(i/12-.5)*sqrt(3)*R,j*H/8)))
        return g.join(chunks)
    a,b=p['a'],p['b']
    if arm=='D':
        return direct.skin([[(x,y,0) for x,y in direct.rectangle(a,b)],[(0,0,H)]])
    if arm=='A':
        return g.join([g.box((2*a*f,2*b*f,H/24),(-a*f,-b*f,H*i/24)) for i,f in enumerate(reversed(grid(24)))])
    first=g.xz([(-a,0),(a,0),(0,H)],-b,b)
    g.stage('첫 삼각 지붕',first)
    other=g.push(g.polygon([(-a,-b,0),(-a,b,0),(-a,0,H)]),(2*a,0,0))
    g.stage('직교하는 두 번째 지붕',other)
    return g.common(first,other)


def goal(name,p):
    from reference import FRACTIONS,disk,target,wedge
    from shapely.geometry import box,Polygon
    from shapely.affinity import translate,rotate
    from shapely.ops import unary_union
    H=p['H']
    if name=='turn90':
        ref=target('elbow',p)
        ref['planes']=[(z,translate(rotate(s,90,origin=(0,0)),310,-270)) for z,s in ref['planes']]
        ref['limit']=(310-p['W'],-270,0,310,p['L']-270,H)
        return ref
    holes=[]
    axis=2
    if name=='double':
        L,c,s,t,R,r=p['L'],p['c'],p['s'],p['t'],p['R'],p['r']
        axis=1
        limits=(-L/2,0,0,L/2,t,H)
        vol=(L*H-2*s*(R+r)-pi*(R*R+r*r)/2)*t
        profile=box(-L/2,0,L/2,H)
        for x,a in ((-c,R),(c,r)):
            profile=profile.difference(box(x-a,-1,x+a,s).union(disk(a,x,s)))
            holes.extend((x+a*i/10,z) for i in range(-8,9) for z in [s*j/12 for j in range(1,13)]+[s+.5*a])
        planes=[(t*f,profile) for f in FRACTIONS]
    if name=='return':
        R,d,w=p['R'],p['d'],p['w']
        vol=H*1.5*w*(2*d+pi*R)
        limits=(-R-w,-d,0,R+w,R+w,H)
        planes=[]
        for q in FRACTIONS:
            h=w*(1-q/2)
            band=wedge(R-h,R+h,0,pi)
            # Snap the semicircle end to the straight edges at Y=0.
            from shapely import set_precision
            area=unary_union([set_precision(band,.00001)]+[set_precision(box(x-h,-d,x+h,0),.00001) for x in (-R,R)])
            planes.append((q*H,area))
    if name=='slant':
        R=p['R']
        b=sqrt(3)*R/2
        vol=3*R*b*H
        limits=(-R,-b,0,R+p['dx'],b,H)
        outline=Polygon([(-R,0),(-R/2,b),(R/2,b),(R,0),(R/2,-b),(-R/2,-b)])
        planes=[(H*q,translate(outline,q*p['dx'],0)) for q in FRACTIONS]
    if name=='cross':
        a,b=p['a'],p['b']
        vol=4*a*b*H/3
        limits=(-a,-b,0,a,b,H)
        planes=[(H*q,box(-a*(1-q),-b*(1-q),a*(1-q),b*(1-q))) for q in FRACTIONS]
    return dict(volume=vol,limit=limits,axis=axis,parts=1,planes=planes,holes=holes)
