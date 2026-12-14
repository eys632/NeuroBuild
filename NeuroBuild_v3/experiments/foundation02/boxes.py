"""Study 2, method A: boxes only, using unions and subtractions.

A command is [role, x, y, z, dx, dy, dz, angle]. Build the box from
its lower corner and THEN rotate around the world origin. A scalar
means Z only and [Y,Z] means Y followed by Z. All angles in degrees.
No implicit transforms, analytic curved solids or external CAD meshes.
All sampling counts are fixed across dimensional edits. Units are mm.
"""
from math import asin, atan2, cos, degrees, pi, sin, sqrt, tan


def _bands(radius, count, upper=False):
    """Horizontal strips of a disk. Width is the integral mean per strip.

    Equal arc intervals keep strips thinner at the poles. The returned
    width is a half-width. These strips preserve area, not smoothness.
    """
    lo = 0.0 if upper else -pi / 2
    step = (pi / 2 - lo) / count

    def primitive(y):
        return (y * sqrt(max(0., 1 - y*y)) + asin(y)) / 2

    for i in range(count):
        a = sin(lo + i*step)
        b = sin(lo + (i+1)*step)
        width = radius * (primitive(b) - primitive(a)) / (b-a)
        yield a*radius, b*radius, width


def program(key, p):
    """Return a reproducible command stream of at most 128 boxes."""
    commands = []

    def add(x, y, z, dx, dy, dz, angle=0):
        commands.append(['add', x, y, z, dx, dy, dz, angle])

    def cut(x, y, z, dx, dy, dz, angle=0):
        commands.append(['subtract', x, y, z, dx, dy, dz, angle])

    def quarter(inner, outer, z, dz, count):
        # Tangential boxes meet at the vertices of the outer polygon.
        # The factor preserves annular sector area after clipping.
        half = pi/(4*count)
        scale = sqrt(half/tan(half))
        half_width = outer * scale * tan(half)
        for i in range(count):
            add(inner*scale, -half_width, z, (outer-inner)*scale,
                2*half_width, dz, (i+.5)*90/count)

    if key == 'box':
        add(0, 0, 0, p['L'], p['T'], p['H'])
    elif key == 'elbow':
        L, T, W, H = p['L'], p['T'], p['W'], p['H']
        add(0, 0, 0, L, T, H)
        add(0, T, 0, T, W-T, H)
    elif key == 'stairs':
        r, R, W, h, T = p['r'], p['R'], p['W'], p['h'], p['T']
        for i in range(p['N']):
            add(r, -W/2, i*h, R-r, W, T, i*p['alpha'])
    elif key == 'roof':
        # In coordinates before the Y rotation, the slope is a horizontal face.
        L, W, H, h = p['L'], p['W'], p['H'], p['h']
        add(0, 0, 0, L, W, H)
        tilt = -atan2(H-h, L)
        pad = L+H+h
        cut(-pad, -1, h*cos(tilt), 2*pad, W+2, pad, [degrees(tilt), 0])
    elif key == 'loft':
        L, W, H = p['L'], p['W'], p['H']
        add(-L/2, -L/2, 0, L, L, H)
        # Outward normal proportional to (H,0,(L-W)/2), then quarter turns.
        tilt = atan2(H, (L-W)/2)
        pad = L+H
        for i in range(4):
            cut(-pad, -pad, L/2*sin(tilt), 2*pad, 2*pad, pad,
                [degrees(tilt), 90*i])
    elif key in ('arch', 'oculus'):
        # Each ray from the centre to the 64-gon boundary crosses a
        # central square or a peripheral rectangle. Limiting neighbours'
        # overlap near the centre avoids quadratic clipping work.
        L, T, H, h, R = p['L'], p['T'], p['H'], p['h'], p['R']
        add(-L/2, 0, 0, L, T, H)
        core = .68*R
        if key == 'arch':
            cut(-R, -1, -1, 2*R, T+2, h+1)
            cut(-core, -1, h, 2*core, T+2, core)
        else:
            cut(-core, -1, h-core, 2*core, T+2, 2*core)
        sides = 64
        half = pi/sides
        r = 2*R/(1+1/cos(half))
        w = r*tan(half)
        for i in range(sides//2 if key == 'arch' else sides):
            tilt = -(2*i+1)*half
            cut(.65*R-h*sin(tilt), -1, h*cos(tilt)-w, r-.65*R, T+2, 2*w,
                [degrees(tilt), 0])
    elif key == 'cylinder':
        # Clip successive generations of square corners to get 64 sides.
        # Balance the inner/outer radial discrepancies of the polygon.
        R, H = p['R'], p['H']
        r = 2*R / (1 + 1/cos(pi/64))
        add(-r, -r, 0, 2*r, 2*r, H)
        for n in (4, 8, 16, 32):
            w = r*tan(pi/n) + .1
            d = r*(1/cos(pi/n) - 1) + .1
            for i in range(n):
                cut(r, -w, -1, d, 2*w, H+2, (i+.5)*360/n)
    elif key == 'dome':
        # Approximate the hemisphere by 11 horizontal dodecagons.
        # Each profile is a square with two tangent cuts per corner.
        R = p['R']
        for i in range(11):
            a = R*sin(i*pi/22)
            b = R*sin((i+1)*pi/22)
            r2 = R*R - (a*a + a*b + b*b)/3
            r = sqrt(r2 * pi/12 / tan(pi/12))
            add(-r, -r, a, 2*r, 2*r, b-a)
            for j in range(12):
                if j % 3:
                    cut(r, -.6*r, a, .5*r, 1.2*r, b-a, j*30)
    elif key in ('curve', 'bend'):
        R, r = p['R'], p['r']
        if key == 'curve':
            quarter(r, R, 0, p['H'], 40)
            radius, height = R, p['H']
        else:
            for a, b, w in _bands(r, 11):
                quarter(R-w, R+w, a, b-a, 11)
            radius, height = R+r, r
        # Trim tangent overshoot at both ends of the arc.
        cut(-radius, 0, -height-1, radius, 2*radius, 2*height+2)
        cut(0, -radius, -height-1, 2*radius, radius, 2*height+2)
    else:
        raise KeyError(key)
    commands.sort(key=lambda c: c[0] == 'subtract')
    if len(commands) > 128 or any(min(c[4:7]) <= 0 for c in commands):
        raise ValueError('Invalid box count or dimensions')
    return commands
