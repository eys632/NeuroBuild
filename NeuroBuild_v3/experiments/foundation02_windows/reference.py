"""Reference integrals and cross sections. No dependency on constructors or CAD commands."""
from math import pi,cos,sin,sqrt
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

FRACTIONS=(.173,.457,.733,.913)


def disk(r, x=0, y=0):
    return Point(x,y).buffer(r,quad_segs=256)


def wedge(lo,hi,start=0,end=pi/2):
    n=max(32,round(1024*(end-start)/(2*pi)))
    angles=[start+(end-start)*k/n for k in range(n+1)]
    return Polygon([(radius*cos(q),radius*sin(q))
                    for radius,seq in [(hi,angles),(lo,reversed(angles))] for q in seq])


def target(name,p):
    L,W,H,R,r,t,s,h,n,a,b=(p.get(k) for k in ('L','W','H','R','r','t','s','h','n','a','b'))
    rise=p.get('rise')
    parts=1
    axis=2
    holes=[]
    zz=H
    def levels(span):
        return [q*span for q in FRACTIONS]
    if name=='box':
        volume=L*W*H
        limit=(0,0,0,L,W,H)
        section=lambda z:box(0,0,L,W)
    elif name in ('cylinder','cone'):
        volume=pi*R**2*H/(3 if name=='cone' else 1)
        limit=(-R,-R,0,R,R,H)
        section=lambda z:disk(R*(1-z/H) if name=='cone' else R)
    elif name=='elbow':
        volume=t*(L+W-t)*H
        limit=(0,0,0,L,W,H)
        section=lambda z:box(0,0,L,W).difference(box(t,t,L,W))
    elif name=='roof':
        volume=L*W*t
        limit=(0,0,0,L,W,rise+t)
        axis,zz=1,W
        section=lambda y:Polygon([(0,0),(0,t),(L,t+rise),(L,rise)])
    elif name=='stairs':
        d=p['d']
        volume=W*d*h*n*(n+1)/2
        limit=(0,0,0,n*d,W,n*h)
        axis,zz=1,W
        section=lambda y:unary_union([box(i*d,0,i*d+d,h*(i+1)) for i in range(n)])
    elif name in ('bore','arch'):
        area=pi*R**2 if name=='bore' else 2*R*s+pi*R**2/2
        volume=t*(L*H-area)
        limit=(-L/2,0,0,L/2,t,H)
        axis,zz=1,t
        cut=disk(R,0,H/2) if name=='bore' else disk(R,0,s).union(box(-R,-1,R,s))
        section=lambda y:box(-L/2,0,L/2,H).difference(cut)
        for i in range(-8,9):
            for j in range(1,41):
                x,z=R*i/9,H*j/41
                if cut.contains(Point(x,z)) and cut.boundary.distance(Point(x,z))>5:
                    holes.append((x,z))
        holes.append((0,H/2))
    elif name=='curve':
        volume=pi/4*((R+t)**2-R**2)*H
        limit=(0,0,0,R+t,R+t,H)
        section=lambda z:wedge(R,R+t)
    elif name in ('dome','shell'):
        inner=R-t if t else 0
        volume=2*pi/3*(R**3-inner**3)
        limit=(-R,-R,0,R,R,R)
        zz=R
        def section(z):
            outer=disk(sqrt(R**2-z**2))
            return outer.difference(disk(sqrt(inner**2-z**2))) if z<inner else outer
    elif name in ('spiral','helix'):
        volume=pi*(R**2-r**2)*t
        limit=(-R,-R,0,R,R,(rise if rise else h*(n-1))+t)
        if name=='spiral':
            parts=n
            return dict(volume=volume,limit=limit,axis=2,parts=n,holes=[],
                        planes=[(i*h+t*.457,wedge(r,R,2*pi*i/n,2*pi*(i+1)/n)) for i in range(n)])
        zz=rise
        section=lambda z:wedge(r,R,2*pi*(z-t)/rise,2*pi*z/rise)
    elif name=='pipe':
        volume=pi*r*r*R*pi/2
        limit=(0,0,-r,R+r,R+r,r)
        return dict(volume=volume,limit=limit,axis=2,parts=1,holes=[],
                    planes=[(r*(2*f-1),wedge(R-2*r*sqrt(f*(1-f)),R+2*r*sqrt(f*(1-f)))) for f in FRACTIONS])
    elif name in ('morph','taper'):
        limit=(-a,-a,0,a,a,H)
        if name=='taper':
            volume=4*H*(a*a+a*b+b*b)/3
            def section(z):
                width=a+(b-a)*z/H
                return box(-width,-width,width,width)
        else:
            # Area is a quadratic in z. Simpson integration is exact for it.
            def section(z):
                bottom=[(-a,-a),(a,-a),(a,a),(-a,a)]
                top=[(0,-b),(b,0),(0,b),(-b,0)]
                return Polygon([(x+(u-x)*z/H,y+(v-y)*z/H) for (x,y),(u,v) in zip(bottom,top)])
            volume=H/6*(section(0).area+4*section(H/2).area+section(H).area)
    elif name=='saddle':
        A=p['amp']
        volume=L*W*H
        limit=(-L/2,-W/2,0,L/2,W/2,H+A)
        axis,zz=1,W
        def section(y):
            slope=2*A*y/W
            return Polygon([(-L/2,0),(L/2,0),(L/2,H+slope),(-L/2,H-slope)])
        return dict(volume=volume,limit=limit,axis=axis,parts=1,holes=[],
                    planes=[(y,section(y)) for y in [W*(f-.5) for f in FRACTIONS]])
    else:
        raise KeyError(name)
    return dict(volume=volume,limit=limit,axis=axis,parts=parts,holes=holes,
                planes=[(q,section(q)) for q in levels(zz)])
