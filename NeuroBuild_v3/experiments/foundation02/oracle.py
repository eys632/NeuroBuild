"""Analytical reference in mm. No CAD, generated triangles or recipe imports.

Samples are stratified on *faces*, not area-weighted. They support explicit
local checks rather than a mathematical bound on the error everywhere.
"""
from itertools import product
from math import cos, pi, radians, sin
import numpy as np


def volume(key, p):
    """Target occupied volume, mm³."""
    L, T, H, W, R, r, h = (p.get(k) for k in "LTHWRrh")
    if key == "box":
        v = L * T * H
    elif key == "cylinder":
        v = pi * R**2 * H
    elif key == "elbow":
        v = (L + W - T) * T * H
    elif key == "roof":
        v = L * W * (h + H) / 2
    elif key == "arch":
        v = T * (L * H - 2 * R * h - pi * R**2 / 2)
    elif key == "oculus":
        v = T * (L * H - pi * R**2)
    elif key == "dome":
        v = 2 * pi * R**3 / 3
    elif key == "curve":
        v = pi * (R**2 - r**2) * H / 4
    elif key == "stairs":
        v = p["N"] * (R - r) * W * T
    elif key == "loft":
        v = H * (L**2 + L * W + W**2) / 3
    elif key == "bend":
        v = pi**2 * R * r**2 / 2
    else:
        raise KeyError(key)
    return float(v)


def contains(key, p, xyz):
    """Material membership, including boundary. Input (n,3), output (n,)."""
    L, T, H, W, R, r, h = (p.get(k) for k in "LTHWRrh")
    x, y, z = np.asarray(xyz, dtype=float).reshape(-1, 3).T
    e = 1e-8  # roundoff at analytic boundaries, mm

    def within(t, a, b):
        return (t >= a - e) & (t <= b + e)

    if key == "box":
        return within(x, 0, L) & within(y, 0, T) & within(z, 0, H)
    if key == "cylinder":
        return (np.hypot(x, y) <= R + e) & within(z, 0, H)
    if key == "elbow":
        return (within(x, 0, L) & within(y, 0, W) & within(z, 0, H)
                & ((x <= T + e) | (y <= T + e)))
    if key == "roof":
        return within(x, 0, L) & within(y, 0, W) & within(z, 0, h + x * (H-h) / L)
    if key in ("arch", "oculus"):
        wall = within(x, -L/2, L/2) & within(y, 0, T) & within(z, 0, H)
        dz = np.maximum(z - h, 0) if key == "arch" else z - h
        return wall & (np.hypot(x, dz) >= R - e)
    if key == "dome":
        return (z >= -e) & (np.hypot(np.hypot(x, y), z) <= R + e)
    if key == "curve":
        return ((x >= -e) & (y >= -e) & within(np.hypot(x, y), r, R)
                & within(z, 0, H))
    if key == "stairs":
        result = np.zeros(x.shape, dtype=bool)
        for i in range(p["N"]):
            a = radians(i * p["alpha"])
            result |= (within(z, i*h, i*h + T)
                       & within(x*cos(a) + y*sin(a), r, R)
                       & within(y*cos(a) - x*sin(a), -W/2, W/2))
        return result
    if key == "loft":
        side = L + z * (W - L) / H
        return (np.maximum(abs(x), abs(y)) <= side/2 + e) & within(z, 0, H)
    if key == "bend":
        return ((x >= -e) & (y >= -e)
                & (np.hypot(np.hypot(x, y) - R, z) <= r + e))
    raise KeyError(key)


def _span(n, a=0, b=1):
    """Stratum midpoints, with edges excluded."""
    return [a + (b - a) * (i + .5) / n for i in range(n)]


def _angles(n):
    return [2 * pi * i / n for i in range(n)]


def _disk(radius):
    yield 0., 0.
    for d, a in product(_span(4, 0, radius), _angles(16)):
        yield d * cos(a), d * sin(a)


def _brick(bounds, counts):
    for axis in range(3):
        j, k = (axis + 1) % 3, (axis + 2) % 3
        for face, value in enumerate(bounds[axis]):
            normal = [0., 0., 0.]
            normal[axis] = 2 * face - 1
            for u, v in product(_span(counts[j], *bounds[j]), _span(counts[k], *bounds[k])):
                point = [0., 0., 0.]
                point[axis], point[j], point[k] = value, u, v
                yield point, normal


def _surfaces(key, p):
    L, T, H, W, R, r, h = (p.get(k) for k in "LTHWRrh")
    if key == "box":
        yield from _brick([(0,L), (0,T), (0,H)], (9,5,9))
    elif key == "cylinder":
        for a, z in product(_angles(32), _span(9, 0, H)):
            yield (R*cos(a), R*sin(a), z), (cos(a), sin(a), 0)
        for x, y in _disk(R):
            yield (x, y, 0), (0,0,-1)
            yield (x, y, H), (0,0,1)
    elif key == "elbow":
        corners = [(0,0), (L,0), (L,T), (T,T), (T,W), (0,W), (0,0)]
        for (x,y), (u,v) in zip(corners, corners[1:]):
            for t, z in product(_span(9), _span(7, 0, H)):
                yield (x+t*(u-x), y+t*(v-y), z), (v-y, x-u, 0)
        for xmax, ymin, ymax in [(L, 0, T), (T, T, W)]:
            for x, y in product(_span(7, 0, xmax), _span(5, ymin, ymax)):
                yield (x, y, 0), (0,0,-1)
                yield (x, y, H), (0,0,1)
    elif key == "roof":
        for x, y in product(_span(11, 0, L), _span(7, 0, W)):
            yield (x, y, 0), (0,0,-1)
            yield (x, y, h + x*(H-h)/L), (h-H,0,L)
        for x, t in product(_span(11, 0, L), _span(7)):
            z = t*(h + x*(H-h)/L)
            yield (x, 0, z), (0,-1,0)
            yield (x, W, z), (0,1,0)
        for y, t in product(_span(7, 0, W), _span(7)):
            yield (0, y, t*h), (-1,0,0)
            yield (L, y, t*H), (1,0,0)
    elif key in ("arch", "oculus"):
        # Front and rear wall surfaces. Stay clear of the opening boundary.
        for x, z in product(_span(11, -L/2, L/2), _span(13, 0, H)):
            dz = max(0, z-h) if key == "arch" else z-h
            if x*x + dz*dz > (R+3)**2:
                yield (x, 0, z), (0,-1,0)
                yield (x, T, z), (0,1,0)
        for y in _span(5, 0, T):
            for z in _span(9, 0, H):
                yield (-L/2, y, z), (-1,0,0)
                yield (L/2, y, z), (1,0,0)
            for x in _span(11, -L/2, L/2):
                yield (x, y, H), (0,0,1)
                if key == "oculus" or abs(x) > R + 3:
                    yield (x, y, 0), (0,0,-1)
            if key == "arch":
                for z in _span(7, 0, h):
                    yield (R, y, z), (-1,0,0)
                    yield (-R, y, z), (1,0,0)
            angles = _span(25, 0, pi) if key == "arch" else _angles(40)
            for a in angles:
                yield (R*cos(a), y, h+R*sin(a)), (-cos(a),0,-sin(a))
    elif key == "dome":
        for a, b in product(_angles(32), _span(15, 0, pi/2)):
            normal = (cos(a)*cos(b), sin(a)*cos(b), sin(b))
            yield tuple(R*u for u in normal), normal
        yield (0,0,R), (0,0,1)
        for x, y in _disk(R):
            yield (x, y, 0), (0,0,-1)
    elif key == "curve":
        for a, z in product(_span(23, 0, pi/2), _span(9, 0, H)):
            yield (R*cos(a), R*sin(a), z), (cos(a),sin(a),0)
            yield (r*cos(a), r*sin(a), z), (-cos(a),-sin(a),0)
        for a, d in product(_span(19, 0, pi/2), _span(5, r, R)):
            yield (d*cos(a), d*sin(a), 0), (0,0,-1)
            yield (d*cos(a), d*sin(a), H), (0,0,1)
        for d, z in product(_span(5, r, R), _span(9, 0, H)):
            yield (d, 0, z), (0,-1,0)
            yield (0, d, z), (-1,0,0)
    elif key == "stairs":
        for i in range(p["N"]):
            a = radians(i*p["alpha"])

            def rotated(x, y, z):
                return (x*cos(a)-y*sin(a), y*cos(a)+x*sin(a), z)

            bounds = [(r,R), (-W/2,W/2), (i*h,i*h+T)]
            for point, normal in _brick(bounds, (5,3,2)):
                yield rotated(*point), rotated(*normal)
    elif key == "loft":
        for z, t in product(_span(11, 0, H), _span(9, -1, 1)):
            d = (L + (W-L)*z/H) / 2
            for sign in (-1,1):
                yield (sign*d, t*d, z), (sign*2*H,0,L-W)
                yield (t*d, sign*d, z), (0,sign*2*H,L-W)
        for u, v in product(_span(9,-.5,.5), repeat=2):
            yield (u*L, v*L, 0), (0,0,-1)
            yield (u*W, v*W, H), (0,0,1)
    elif key == "bend":
        for a, b in product(_span(27, 0, pi/2), _angles(20)):
            d = R + r*cos(b)
            yield (d*cos(a), d*sin(a), r*sin(b)), (cos(a)*cos(b), sin(a)*cos(b), sin(b))
        for offset, z in _disk(r):
            yield (R+offset, 0, z), (0,-1,0)
            yield (0, R+offset, z), (-1,0,0)
    else:
        raise KeyError(key)


def probes(key, p):
    """Return (boundary points, unit outward normals), two (n,3) arrays."""
    rows = np.array(list(_surfaces(key, p)), dtype=float)
    xyz, normals = rows[:, 0], rows[:, 1]
    normals = normals / np.linalg.norm(normals, axis=1, keepdims=True)
    if not (contains(key, p, xyz - 2*normals).all()
            and not contains(key, p, xyz + 2*normals).any()):
        raise ValueError(f"Probe normals or face clearance ambiguous for {key}")
    return xyz.copy(), normals
