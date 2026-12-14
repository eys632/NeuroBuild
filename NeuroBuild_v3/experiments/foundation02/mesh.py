"""D. Explicit indexed triangles in millimetres, without CAD or solid operations."""
from math import acos, atan2, ceil, cos, pi, radians, sin, tau


def _segments(radius):
    """Multiple of four so axial extrema are vertices. Bound sagitta per arc."""
    return 4 * max(24, ceil(pi / (4 * acos(1 - 0.22 / radius))))


def _rectangle(x0, x1, y0, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _strip(count, closed=False):
    """CCW triangles between inner and outer points supplied in alternating order."""
    for i in range(count if closed else count - 1):
        a = 2 * i
        b = 2 * ((i + 1) % count)
        yield a, a + 1, b + 1
        yield a, b + 1, b


class _Mesh:
    def __init__(self):
        self.v = []
        self.t = []

    def vertex(self, x, y, z):
        self.v.append([float(x), float(y), float(z)])
        return len(self.v) - 1

    def quad(self, a, b, c, d):
        self.t.extend(([a, b, c], [a, c, d]))

    def fan(self, center, ring):
        for i, b in enumerate(ring):
            self.t.append([center, ring[i - 1], b])

    def pair(self, lower, upper, indices):
        """Two matching vertex layers. Only free triangle edges need side faces."""
        lo = [self.vertex(*point) for point in lower]
        hi = [self.vertex(*point) for point in upper]
        boundary = {}
        for a, b, c in indices:
            self.t.extend(([lo[c], lo[b], lo[a]], [hi[a], hi[b], hi[c]]))
            for u, v in ((a, b), (b, c), (c, a)):
                if (v, u) in boundary:
                    del boundary[v, u]
                else:
                    boundary[u, v] = True
        for a, b in boundary:
            self.quad(lo[a], lo[b], hi[b], hi[a])

    def flat(self, xy, z0, z1, indices=((0, 1, 2), (0, 2, 3))):
        self.pair([(x, y, z0) for x, y in xy], [(x, y, z1) for x, y in xy], indices)


def _wall(m, p, closed):
    # Rays from the opening centre to the rectangle in the XZ plane. Include
    # every corner direction, so the straight wall edges are preserved exactly.
    w, h, H, r, t = p['L'] / 2, p['h'], p['H'], p['R'], p['T']
    n = _segments(r)
    angles = [tau * i / n for i in range(n if closed else n // 2 + 1)]
    for x in (-w, w):
        for z in ((0, H) if closed else (H,)):
            a = atan2(z - h, x) % tau
            if all(abs(b - a) > 1e-9 for b in angles):
                angles.append(a)
    xz = [] if closed else [(r, 0), (w, 0)]
    for a in sorted(angles):
        c, s = cos(a), sin(a)
        k = max(abs(c) / w, s / (H - h), -s / h)
        xz.extend(((r * c, h + r * s), (c / k, h + s / k)))
    if not closed:
        xz.extend(((-r, 0), (-w, 0)))
    m.pair([(x, t, z) for x, z in xz], [(x, 0, z) for x, z in xz],
           _strip(len(xz) // 2, closed))


def _hemisphere(m, r):
    n = _segments(r)
    previous = []
    for j in range(n // 4):
        el = tau * j / n
        a, z = r * cos(el), r * sin(el)
        ring = [m.vertex(a * cos(tau*i/n), a * sin(tau*i/n), z) for i in range(n)]
        if previous:
            for i in range(n):
                m.quad(previous[i-1], previous[i], ring[i], ring[i-1])
        else:
            m.fan(m.vertex(0, 0, 0), ring[::-1])
        previous = ring
    m.fan(m.vertex(0, 0, r), previous)


def _torus_quarter(m, R, r):
    n, k = _segments(R + r), _segments(r)
    previous = []
    for i in range(n // 4 + 1):
        a = tau * i / n
        ring = []
        for j in range(k):
            b = tau * j / k
            d = R + r * cos(b)
            ring.append(m.vertex(d * cos(a), d * sin(a), r * sin(b)))
        if previous:
            for j in range(k):
                m.quad(previous[j-1], ring[j-1], ring[j], previous[j])
        else:
            m.fan(m.vertex(R, 0, 0), ring)
        previous = ring
    m.fan(m.vertex(0, R, 0), previous[::-1])


def build(key, p):
    """Return vertices and zero-based faces as lists, all outward oriented."""
    m = _Mesh()
    if key == 'box':
        m.flat(_rectangle(0, p['L'], 0, p['T']), 0, p['H'])
    elif key == 'cylinder':
        r = p['R']
        n = _segments(r)
        xy = [(r * cos(tau*i/n), r * sin(tau*i/n)) for i in range(n)] + [(0, 0)]
        m.flat(xy, 0, p['H'], [(n, i, (i+1) % n) for i in range(n)])
    elif key == 'elbow':
        l, w, t = p['L'], p['W'], p['T']
        xy = [(0, 0), (l, 0), (l, t), (t, t), (t, w), (0, w)]
        m.flat(xy, 0, p['H'], [(0, i, i+1) for i in range(1, 5)])
    elif key in ('roof', 'loft'):
        if key == 'roof':
            lo = hi = _rectangle(0, p['L'], 0, p['W'])
            top = [p['h'], p['H'], p['H'], p['h']]
        else:
            a, b = p['L'] / 2, p['W'] / 2
            lo, hi = _rectangle(-a, a, -a, a), _rectangle(-b, b, -b, b)
            top = [p['H']] * 4
        m.pair([(x, y, 0) for x, y in lo], [(x, y, z) for (x, y), z in zip(hi, top)],
               [(0, 1, 2), (0, 2, 3)])
    elif key in ('arch', 'oculus'):
        _wall(m, p, key == 'oculus')
    elif key == 'dome':
        _hemisphere(m, p['R'])
    elif key == 'curve':
        n = _segments(p['R'])
        xy = [(r * cos(tau*i/n), r * sin(tau*i/n)) for i in range(n // 4 + 1)
              for r in (p['r'], p['R'])]
        m.flat(xy, 0, p['H'], _strip(n // 4 + 1))
    elif key == 'stairs':
        edge = _rectangle(p['r'], p['R'], -p['W'] / 2, p['W'] / 2)
        for i in range(p['N']):
            a, z = radians(i * p['alpha']), i * p['h']
            xy = [(x * cos(a) - y * sin(a), x * sin(a) + y * cos(a)) for x, y in edge]
            m.flat(xy, z, z + p['T'])
    elif key == 'bend':
        _torus_quarter(m, p['R'], p['r'])
    else:
        raise KeyError(key)
    return m.v, m.t
