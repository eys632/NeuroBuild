"""Foundation 02, D. Construct oriented, indexed triangles directly in mm.

The only dependencies are elementary arithmetic and trigonometry. Vertex indices
are shared along seams. Multiple components are used only for separate treads.
"""
from math import cos, pi, sin, tau


N = 128       # samples around a full circle
M = 24        # subdivisions along each axis of a bilinear patch


def join(parts):
    """Concatenate disjoint components without welding or set operations."""
    xyz, faces = [], []
    for verts, triangles in parts:
        start = len(xyz)
        xyz.extend(verts)
        faces.extend((a + start, b + start, c + start) for a, b, c in triangles)
    return xyz, faces


def band(lower, upper):
    """Bridge two cyclic index lists, allowing a single vertex as a pole."""
    if len(lower) == 1:
        for j, b in enumerate(upper):
            yield lower[0], b, upper[j - 1]
    elif len(upper) == 1:
        for j, a in enumerate(lower):
            yield lower[j - 1], a, upper[0]
    else:
        if len(lower) != len(upper):
            raise ValueError("Unmatched vertex counts")
        for j, (a, b) in enumerate(zip(lower, upper)):
            yield lower[j - 1], a, b
            yield lower[j - 1], b, upper[j - 1]


def skin(rows, *, cyclic=False, cap=None):
    """Rows turn CCW when viewed from the next row. Default caps are fans."""
    xyz, faces, loops = [], [], []
    for row in rows:
        start = len(xyz)
        xyz.extend(row)
        loop = range(start, len(xyz))
        if loops:
            faces.extend(band(loops[-1], loop))
        loops.append(loop)
    if cyclic:
        faces.extend(band(loops[-1], loops[0]))
        return xyz, faces
    for first, loop in ((True, loops[0]), (False, loops[-1])):
        if len(loop) == 1:
            continue
        if cap is None:
            center = len(xyz)
            xyz.append(tuple(sum(xyz[k][j] for k in loop) / len(loop) for j in range(3)))
            triangles = band(loop, [center])
        else:
            triangles = ((loop[i], loop[j], loop[k]) for i, j, k in cap)
        faces.extend((b, a, c) if first else (a, b, c) for a, b, c in triangles)
    return xyz, faces


def ears(points):
    """Triangulate a simple CCW polygon, retaining reflex corners and every edge."""
    def turn(i, j, k):
        (x, y), (u, v), (s, t) = points[i], points[j], points[k]
        return (u - x) * (t - y) - (v - y) * (s - x)

    live = list(range(len(points)))
    result = []
    while len(live) > 3:
        for pos, j in enumerate(live):
            i, k = live[pos - 1], live[(pos + 1) % len(live)]
            if turn(i, j, k) <= 1e-8:
                continue
            if any(min(turn(i, j, u), turn(j, k, u), turn(k, i, u)) >= -1e-8
                   for u in live if u not in (i, j, k)):
                continue
            result.append((i, j, k))
            live.pop(pos)
            break
        else:
            raise ValueError("Could not find a convex ear")
    return result + [tuple(live)]


def flat(points, depth, *, xz=False):
    if xz:
        rows = [[(x, y, z) for x, z in points] for y in (depth, 0)]
    else:
        rows = [[(x, y, z) for x, y in points] for z in (0, depth)]
    return skin(rows, cap=ears(points))


def divide(corners, count):
    """count equal intervals per edge of a closed polygon, no duplicate seam."""
    return [(x + (u - x) * j / count, y + (v - y) * j / count)
            for (x, y), (u, v) in zip(corners, corners[1:] + corners[:1])
            for j in range(count)]


def rectangle(a, b):
    return [(-a, -b), (a, -b), (a, b), (-a, b)]


def ring(radius, z):
    return [(radius * cos(tau * i / N), radius * sin(tau * i / N), z) for i in range(N)]


def box(L, W, H):
    return flat([(0, 0), (L, 0), (L, W), (0, W)], H)


def cylinder(R, H):
    return skin([ring(R, 0), ring(R, H)])


def cone(R, H):
    return skin([ring(R, 0), [(0, 0, H)]])


def elbow(L, W, t, H):
    return flat([(0, 0), (L, 0), (L, t), (t, t), (t, W), (0, W)], H)


def roof(rise, L, W, t):
    return flat([(0, 0), (L, rise), (L, rise + t), (0, t)], W, xz=True)


def stairs(h, d, W, n):
    edge = [(0, 0), (n * d, 0)]
    for i in reversed(range(n)):
        edge.extend([((i + 1) * d, (i + 1) * h), (i * d, (i + 1) * h)])
    return flat(edge, W, xz=True)


def bore(R, L, H, t):
    # Match four quarter arcs to four sides of the exterior frame.
    frame = divide(rectangle(L / 2, H / 2), N // 4)
    opening = [(x, z) for x, z, _ in ring(R, 0)]
    offset = 5 * N // 8
    opening = opening[offset:] + opening[:offset]
    rows = [[(x, y, z + H / 2) for x, z in row]
            for row, y in [(frame, t), (frame, 0), (opening, 0), (opening, t)]]
    return skin(rows, cyclic=True)


def arch(R, L, H, t, s):
    arc = [(-R * cos(tau * j / N), s + R * sin(tau * j / N)) for j in range(N // 2 + 1)]
    edge = [(-L / 2, 0), (-R, 0), *arc, (R, 0), (L / 2, 0), (L / 2, H), (-L / 2, H)]
    return flat(edge, t, xz=True)


def radial(inner, outer, thickness, base, span, segments, rise=0, subdivisions=1):
    """Sample annular bands using (angle, radius, bottom/top) indices."""
    rows = []
    for i in range(segments + 1):
        angle = base + span * i / segments
        c, s, z = cos(angle), sin(angle), rise * i / segments
        radii = [inner + (outer - inner) * k / subdivisions for k in range(subdivisions + 1)]
        row = [(r * c, r * s, z + thickness) for r in radii]
        row.extend((r * c, r * s, z) for r in reversed(radii))
        rows.append(row)
    return skin(rows)


def curve(R, t, H):
    return radial(R, R + t, H, 0, pi / 2, N // 4)


def latitudes(radius):
    rows = []
    for i in range(N // 4):
        angle = tau * i / N
        rows.append(ring(radius * cos(angle), radius * sin(angle)))
    return rows + [[(0, 0, radius)]]


def dome(R):
    return skin(latitudes(R))


def shell(R, t):
    # Traverse the cavity from the inner pole, join at the rim, end at outer pole.
    return skin(latitudes(R - t)[::-1] + latitudes(R))


def spiral(h, R, r, t, n):
    return join(elevated(radial(r, R, t, i * tau / n, tau / n, 12), i * h)
                for i in range(n))


def elevated(part, dz):
    xyz, faces = part
    return [(x, y, z + dz) for x, y, z in xyz], faces


def helix(rise, R, r, t):
    return radial(r, R, t, 0, tau, 192, rise=rise, subdivisions=8)


def pipe(r, R):
    rows = []
    section = ring(r, 0)
    for i in range(N // 4 + 1):
        angle = tau * i / N
        c, s = cos(angle), sin(angle)
        rows.append([((R + u) * c, (R + u) * s, -v) for u, v, _ in section])
    return skin(rows)


def taper(b, a, H):
    return skin([[(x, y, z) for x, y in rectangle(w, w)] for w, z in [(a, 0), (b, H)]])


def morph(b, a, H):
    low = divide(rectangle(a, a), M)
    high = divide([(0, -b), (b, 0), (0, b), (-b, 0)], M)
    return skin([[(x + u * (s - x), y + u * (t - y), u * H)
                  for (x, y), (s, t) in zip(low, high)]
                 for u in (j / M for j in range(M + 1))])


def saddle(amp, L, W, H):
    rows = []
    for i in range(M + 1):
        u = 2 * i / M - 1
        x = L * u / 2
        row = [(x, -W / 2, 0), (x, W / 2, 0)]
        for j in range(M + 1):
            v = 1 - 2 * j / M
            row.append((x, W * v / 2, H + amp * u * v))
        rows.append(row)
    return skin(rows)


CASES = {f.__name__: f for f in (box, cylinder, cone, elbow, roof, stairs, bore, arch,
                                  curve, dome, shell, spiral, helix, pipe, taper, morph, saddle)}


def build(name, p):
    return CASES[name](**p)
