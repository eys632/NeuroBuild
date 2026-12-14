"""B and C — recipe data only. Planar curves are in millimetres.
A wire has a start vertex and line endpoints or [arc through, end] pairs.
A circular wire stores centre, axis and radius. Angles use degrees.
"""
from math import cos, radians, pi, sin, sqrt


def disk(center, normal, radius):
    return dict(center=center, normal=normal, radius=radius)


def rect(x0, x1, y0, y1, z):
    return [[x0,y0,z], [x1,y0,z], [x1,y1,z], [x0,y1,z]]


def sector(r,R,z):
    c = sqrt(.5)
    return [[r,0,z],[R,0,z],[[R*c,R*c,z],[0,R,z]],
            [0,r,z],[[r*c,r*c,z],[r,0,z]]]


def program(method,key,p):
    """One recipe per method. C inherits B, extending it on three tasks."""
    assert method in ('B','C')
    L,T,H,W,R,r,h = (p.get(k) for k in 'LTHWRrh')
    q = []

    def push(wire,vector,cut=False):
        q.append(['subtract' if cut else 'add', 'extrude', wire, vector])

    if key=='box':
        push(rect(0,L,0,T,0),[0,0,H])
    elif key=='elbow':
        push([[0,0,0],[L,0,0],[L,T,0],[T,T,0],[T,W,0],[0,W,0]],[0,0,H])
    elif key=='roof':
        push([[0,0,0],[L,0,0],[L,0,H],[0,0,h]],[0,W,0])
    elif key=='cylinder':
        push(disk([0,0,0],[0,0,1],R),[0,0,H])
    elif key in ('arch','oculus'):
        push(rect(-L/2,L/2,0,T,0),[0,0,H])
        if key=='arch':
            profile = [[-R,-1,-1],[R,-1,-1],[R,-1,h],[[0,-1,h+R],[-R,-1,h]]]
        else:
            profile = disk([0,-1,h],[0,1,0],R)
        push(profile,[0,T+2,0],True)
    elif key=='curve':
        push(sector(r,R,0),[0,0,H])
    elif key=='stairs':
        for i in range(p['N']):
            a = radians(i*p['alpha'])
            wire = [[x*cos(a)-y*sin(a),x*sin(a)+y*cos(a),z]
                    for x,y,z in rect(r,R,-W/2,W/2,i*h)]
            push(wire,[0,0,T])
    elif key=='loft':
        a,b = L/2,W/2
        if method=='C':
            q.append(['add','loft',[rect(-a,a,-a,a,0),rect(-b,b,-b,b,H)]])
        else:
            # Four extruded triangular cutting profiles trim a square prism.
            push(rect(-a,a,-a,a,0),[0,0,H])
            for side in (-1,1):
                xz = [(side*a,0),(side*a,H),(side*b,H)]
                push([[x,-a-1,z] for x,z in xz],[0,L+2,0],True)
                push([[-a-1,y,z] for y,z in xz],[L+2,0,0],True)
    elif key=='dome':
        if method=='C':
            c=R*sqrt(.5)
            q.append(['add','revolve',[[0,0,0],[R,0,0],[[c,0,c],[0,0,R]]],
                      [0,0,0],[0,0,1],360])
        else:
            # Piecewise-constant radius. Match integral of r(z)^2 in each slab.
            n=128
            for i in range(n):
                a,b=[R*sin(j*pi/(2*n)) for j in (i,i+1)]
                radius=sqrt(R*R-(a*a+a*b+b*b)/3)
                push(disk([0,0,a],[0,0,1],radius),[0,0,b-a])
    elif key=='bend':
        if method=='C':
            c=R*sqrt(.5)
            path=[[R,0,0],[c,c,0],[0,R,0]]
            q.append(['add','sweep',disk([R,0,0],[0,1,0],r),path])
        else:
            n=96
            for i in range(n):
                a,b=[r*sin(-pi/2+j*pi/n) for j in (i,i+1)]
                w=sqrt(r*r-((a+b)/2)**2)
                push(sector(R-w,R+w,a),[0,0,b-a])
    else:
        raise KeyError(key)
    return q
