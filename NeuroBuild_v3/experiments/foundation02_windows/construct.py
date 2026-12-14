"""Human CAD recipes. Coordinates in mm. No acceptance criteria or result access."""
from math import sin, cos, pi, sqrt, hypot
import json
from collections import Counter
import FreeCAD as App
import Part

V = App.Vector
X, Y, Z = (1,0,0), (0,1,0), (0,0,1)
O = (0,0,0)


def point(r, a, z=0):
    return (r*cos(a),r*sin(a),z)


def grid(n):
    return [(i+.5)/n for i in range(n)]


def square(a,z):
    return [(-a,-a,z),(a,-a,z),(a,a,z),(-a,a,z)]


class Ops:
    """The public construction calls, intermediate numerical inputs and stage snapshots."""
    def __init__(self, omit=''):
        self.omit = omit
        self.count = Counter()
        self.calls = []
        self.samples = []

    def log(self, operation, *args, times=1):
        if operation == self.omit or (self.omit=='boolean' and operation in ('union','cut','common')):
            raise ValueError('removed operation: '+operation)
        self.count[operation] += times
        self.calls.append([operation, times, *args])

    def stage(self, name, shape):
        if len(self.samples)<4:
            self.samples.append((name,shape))
        return shape

    def box(self, size, origin=O):
        self.log('box',size,origin)
        return Part.makeBox(*size,V(*origin))

    def join(self, solids):
        self.log('union',len(solids),times=len(solids)-1)
        if len(solids)>2:
            self.stage('결합 전 일부', Part.makeCompound(solids[:max(1,len(solids)//3)]))
        return solids[0].fuse(solids[1:]).removeSplitter()

    def cut(self, base, tool):
        self.log('cut')
        self.stage('절삭 전',base)
        self.stage('제거할 몸체',tool)
        return base.cut(tool).removeSplitter()

    def common(self,a,b):
        self.log('common')
        return a.common(b)

    def rotate(self,shape,theta):
        self.log('rotate',O,Z,theta)
        obj=shape.copy()
        obj.rotate(V(*O),V(*Z),theta*180/pi)
        return obj

    def move(self,shape,v):
        self.log('translate',v)
        obj=shape.copy()
        obj.translate(V(*v))
        return obj

    def line(self,a,b):
        self.log('line',a,b)
        return Part.makeLine(V(*a),V(*b))

    def polygon(self,coords):
        self.log('line',coords,times=len(coords))
        return Part.makePolygon([V(*p) for p in coords+[coords[0]]])

    def circular(self,c,r,u,v,start,end):
        def pt(t):
            return tuple(x+r*(cos(t)*a+sin(t)*b) for x,a,b in zip(c,u,v))
        if self.omit=='circular':
            n=max(2,round(96*abs(end-start)/(2*pi)))
            ps=[pt(start+(end-start)*i/n) for i in range(n+1)]
            return [self.line(a,b) for a,b in zip(ps,ps[1:])]
        self.log('circular',c,r,u,v,start,end)
        return [Part.Arc(V(*pt(start)),V(*pt((start+end)/2)),V(*pt(end))).toShape()]

    def circle(self,r,c=O,u=X,v=Y):
        if self.omit=='circular':
            return Part.Wire(self.circular(c,r,u,v,0,2*pi))
        self.log('circular',c,r,u,v)
        return Part.Wire([Part.makeCircle(r,V(*c),V(*u).cross(V(*v)))])

    def sector(self,a,b,r,R,z=0):
        return Part.Wire([self.line(point(r,a,z),point(R,a,z)),
                          *self.circular((0,0,z),R,X,Y,a,b),
                          self.line(point(R,b,z),point(r,b,z)),
                          *self.circular((0,0,z),r,X,Y,b,a)])

    def push(self,w,direction,holes=()):
        if self.omit=='extrude':
            if holes:
                raise ValueError('straight sweep with an inner loop not implemented')
            path=Part.Wire([self.line(O,direction)])
            return self.sweep(path,w)
        self.log('extrude',direction,len(holes))
        face=Part.makeFace([w,*holes],'Part::FaceMakerBullseye') if holes else Part.Face(w)
        return face.extrude(V(*direction))

    def slab(self,ps,z0,z1):
        return self.push(self.polygon([(x,y,z0) for x,y in ps]),(0,0,z1-z0))

    def xz(self,ps,y0,y1):
        return self.push(self.polygon([(x,y0,z) for x,z in ps]),(0,y1-y0,0))

    def sweep(self,path,w):
        self.log('sweep')
        return path.makePipeShell([w],True,True)

    def loft(self,sections):
        self.log('loft',len(sections))
        return Part.makeLoft(sections,True,True,False)

    def turn(self,w,deg):
        self.log('revolve',deg,O,Z)
        return Part.Face(w).revolve(V(*O),V(*Z),deg)


def blocks(g,name,p):
    """A. Finite rectangular approximations, never an implicit arbitrary polyhedron."""
    L,W,H,R,r,t,s,h,n=(p.get(k) for k in ('L','W','H','R','r','t','s','h','n'))
    rise=p.get('rise')
    if name=='box':
        return g.box((L,W,H))
    if name=='elbow':
        return g.join([g.box((L,t,H)),g.box((t,W-t,H),(0,t,0))])
    if name=='stairs':
        return g.join([g.box((p['d'],W,h*(i+1)),(i*p['d'],0,0)) for i in range(n)])
    if name=='roof':
        n=24
        return g.join([g.box((L/n,W,t),(i*L/n,0,rise*f)) for i,f in enumerate(grid(n))])
    if name in ('bore','arch'):
        solid=g.box((L,t,H),(-L/2,0,0))
        cuts=[]
        for i,f in enumerate(grid(24)):
            dz=sqrt(R*R-((2*f-1)*R)**2)
            low,high=(H/2-dz,H/2+dz) if name=='bore' else (-5,s+dz)
            cuts.append(g.box((2*R/24,t+10,high-low),(-R+2*R*i/24,-5,low)))
        return g.cut(solid,g.join(cuts))
    if name in ('cylinder','cone'):
        # Stacked strips, horizontal chords sampled at their midpoint.
        chunks=[]
        m,k=(1,32) if name=='cylinder' else (8,12)
        for j,q in enumerate(grid(m)):
            a=R if m==1 else R*(1-q)
            for i,f in enumerate(grid(k)):
                b=a*sqrt(1-(2*f-1)**2)
                chunks.append(g.box((2*a/k,2*b,H/m),(-a+2*a*i/k,-b,H*j/m)))
        return g.join(chunks)
    if name in ('dome','shell'):
        chunks=[]
        k=12
        for i,u in enumerate(grid(k)):
            for j,v in enumerate(grid(k)):
                d2=R**2*((2*u-1)**2+(2*v-1)**2)
                if d2>=R**2:
                    continue
                z=sqrt(max(0,(R-t)**2-d2)) if t else 0
                chunks.append(g.box((2*R/k,2*R/k,sqrt(R*R-d2)-z),(-R+2*i*R/k,-R+2*j*R/k,z)))
        return g.join(chunks)
    if name in ('spiral','helix','curve','pipe'):
        if name=='curve':
            r,R=R,R+t
        pieces=[]
        k=12 if name=='spiral' else 36 if name=='helix' else 14
        delta=(pi/2 if name in ('curve','pipe') else 2*pi)/k
        for i,q in enumerate(grid(k)):
            lo,hi=(R-r,R+r) if name=='pipe' else (r,R)
            z,dz={'spiral':(i*(h or 0),t),'helix':(q*(rise or 0),t),
                  'curve':(0,H),'pipe':(-r,2*r)}[name]
            width=(lo if name=='spiral' else hi)*delta
            item=g.box((hi-lo,width,dz),(lo,-width/2,z))
            pieces.append(g.rotate(item,delta*(i+.5)))
        return Part.makeCompound(pieces) if name=='spiral' else g.join(pieces)
    if name in ('taper','morph'):
        pieces=[]
        for i,q in enumerate(grid(20)):
            a=p['a']*(1-q)+p['b']*q*(1 if name=='taper' else 1/sqrt(2))
            pieces.append(g.rotate(g.box((2*a,2*a,H/20),(-a,-a,i*H/20)),q*pi/4 if name=='morph' else 0))
        return g.join(pieces)
    if name=='saddle':
        k=8
        return g.join([g.box((L/k,W/k,H+p['amp']*(2*u-1)*(2*v-1)),(-L/2+i*L/k,-W/2+j*W/k,0))
                       for i,u in enumerate(grid(k)) for j,v in enumerate(grid(k))])
    raise KeyError(name)

def planar(g,name,p):
    L,W,H,R,r,t,s,h,n=(p.get(k) for k in ('L','W','H','R','r','t','s','h','n'))
    if name=='box':
        return g.slab([(0,0),(L,0),(L,W),(0,W)],0,H)
    if name=='cylinder':
        return g.push(g.circle(R),(0,0,H))
    if name=='elbow':
        if g.omit in ('union','boolean'):
            return g.slab([(0,0),(L,0),(L,t),(t,t),(t,W),(0,W)],0,H)
        return g.join([g.slab([(0,0),(L,0),(L,t),(0,t)],0,H),
                       g.slab([(0,t),(t,t),(t,W),(0,W)],0,H)])
    if name=='roof':
        q=p['rise']
        return g.xz([(0,0),(L,q),(L,q+t),(0,t)],0,W)
    if name=='stairs':
        d=p['d']
        return g.xz([(0,0),(d*n,0)]+[(i*d,j*h) for j in reversed(range(1,n+1)) for i in (j,j-1)],0,W)
    if name in ('bore','arch'):
        wall=[(-L/2,0),(L/2,0),(L/2,H),(-L/2,H)]
        if g.omit in ('cut','boolean'):
            if name=='bore':
                outer=g.polygon([(x,0,z) for x,z in wall])
                return g.push(outer,(0,t,0),[g.circle(R,(0,0,H/2),X,Z)])
            ps=[(R,0,s),(R,0,0),(L/2,0,0),(L/2,0,H),(-L/2,0,H),(-L/2,0,0),(-R,0,0),(-R,0,s)]
            loop=[g.line(a,b) for a,b in zip(ps,ps[1:])]+g.circular((0,0,s),R,X,Z,pi,0)
            return g.push(Part.Wire(loop),(0,t,0))
        base=g.xz(wall,0,t)
        if name=='bore':
            punch=g.circle(R,(0,-5,H/2),X,Z)
        else:
            ps=[(-R,-5,s),(-R,-5,-5),(R,-5,-5),(R,-5,s)]
            punch=Part.Wire([g.line(a,b) for a,b in zip(ps,ps[1:])]+g.circular((0,-5,s),R,X,Z,0,pi))
        return g.cut(base,g.push(punch,(0,t+10,0)))
    if name=='curve':
        return g.push(g.sector(0,pi/2,R,R+t),(0,0,H))
    if name=='spiral':
        tread=g.push(g.sector(0,2*pi/n,r,R),(0,0,t))
        g.stage('첫 발판',tread)
        return Part.makeCompound([g.move(g.rotate(tread,i*2*pi/n),(0,0,i*h)) for i in range(n)])
    # Slice approximations for changing sections.
    layers=[]
    count=24
    for i,u in enumerate(grid(count)):
        if name in ('cone','dome','shell'):
            height=H or R
            z=height*u
            base=(0,0,i*height/count)
            outer=R*(1-u) if name=='cone' else sqrt(R*R-z*z)
            holes=[g.circle(sqrt((R-t)**2-z*z),base)] if t and z<R-t else []
            item=g.push(g.circle(outer,base),(0,0,height/count),holes)
        elif name=='pipe':
            dz=2*r/count
            z=2*r*u-r
            b=sqrt(r*r-z*z)
            item=g.push(g.sector(0,pi/2,R-b,R+b,-r+i*dz),(0,0,dz))
        elif name in ('morph','taper'):
            a=p['a']*(1-u)
            b=p['b']*u
            poly=[(-a-b,-a-b),(a+b,-a-b),(a+b,a+b),(-a-b,a+b)] if name=='taper' else [
                (-a,-a-b),(a+b,-a),(a,a+b),(-a-b,a)]
            item=g.slab(poly,i*H/count,(i+1)*H/count)
        elif name=='saddle':
            s=p['amp']*(2*u-1)
            item=g.xz([(-L/2,0),(L/2,0),(L/2,H+s),(-L/2,H-s)],W*(i/count-.5),W*((i+1)/count-.5))
        elif name=='helix':
            item=g.push(g.sector(2*pi*i/count,2*pi*(i+1)/count,r,R,p['rise']*u),(0,0,t))
        else:
            raise KeyError(name)
        layers.append(item)
    return g.join(layers)


def expanded(g,name,p):
    R,r,H,t=(p.get(k) for k in ('R','r','H','t'))
    if name in ('cone','dome','shell'):
        if g.omit=='revolve':
            if name=='cone':
                return g.loft([g.circle(R),Part.Vertex(0,0,H)])
            return planar(g,name,p)
        if name=='cone':
            return g.turn(g.polygon([O,(R,0,0),(0,0,H)]),360)
        a=R-t if t else 0
        edges=[g.line((a,0,0),(R,0,0)),*g.circular(O,R,X,Z,0,pi/2),g.line((0,0,R),(0,0,a))]
        if a:
            edges+=g.circular(O,a,X,Z,pi/2,0)
        return g.turn(Part.Wire(edges),360)
    if name=='pipe':
        profile=g.circle(r,(R,0,0),X,Z)
        if g.omit=='sweep':
            return g.turn(profile,90)
        return g.sweep(Part.Wire(g.circular(O,R,X,Y,0,pi/2)),profile)
    if g.omit!='loft':
        if name in ('taper','morph'):
            b=p['b']
            top=square(b,H) if name=='taper' else [(0,-b,H),(b,0,H),(0,b,H),(-b,0,H)]
            return g.loft([g.polygon(square(p['a'],0)),g.polygon(top)])
        if name=='saddle':
            a,b,k=p['L']/2,p['W']/2,p['amp']
            return g.loft([g.polygon([(-a,d*b,0),(a,d*b,0),(a,d*b,H+d*k),(-a,d*b,H-d*k)]) for d in (-1,1)])
        if name=='helix':
            sections=[]
            for i in range(97):
                a=2*pi*i/96
                z=p['rise']*i/96
                sections.append(g.polygon([point(r,a,z),point(R,a,z),point(R,a,z+t),point(r,a,z+t)]))
            return g.loft(sections)
    return planar(g,name,p)


def build(g, arm, name, p):
    return {'A':blocks, 'B':planar, 'C':expanded}[arm](g,name,p)
