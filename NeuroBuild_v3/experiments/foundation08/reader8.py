"""Appended to the study 4 BREP reader. No access to commands, model replies or construction data."""


def section8(r, key, label, start, unit, edges):
    """Record raw occupied intervals as well as the largest endpoint displacement."""
    intervals = ranges(r.shapes[key], V(*start), unit)
    r.data.setdefault('lines', []).append(dict(key=key, label=label, start=start, unit=list(unit),
                                                intervals=intervals))
    actual = [v for segment in intervals for v in segment]
    r.mm(label + ' 경계 오차', mismatch(actual, edges))
    return intervals


def observe8():
    ask = json.loads(Path('expected.json').read_bytes())
    case, params = ask['case'], ask['p']
    check, outputs = next((fn, keys) for cases, fn, keys in RULES8 if case in cases)
    r = Record()
    if set(outputs) <= r.shapes.keys():
        check(r, case, params)
    if 'u' in r.shapes:
        r.cuboid('u', '보존 객체', (-3000, -1600, 0), (200, 150, 300))
    with Path('observation.json').open('x', encoding='utf-8') as stream:
        json.dump(r.finish(set(outputs) | {'u'}), stream, ensure_ascii=False,
                  allow_nan=False, separators=(',', ':'))


def radial8(r, start, axis, length, radius):
    """Intersect the real material near each end and midway through the round portion."""
    orientation = (X, Y, Z)[axis]
    a, b = (axis+1) % 3, (axis+2) % 3
    mids = []
    for along in (.05, length/2, length-.05):
        center = list(start)
        center[axis] += along
        shift = []
        for angle in range(0, 180, 30):
            direction = [0., 0., 0.]
            direction[a], direction[b] = cos(radians(angle)), sin(radians(angle))
            spans = section8(r, 'o', f'거리 {along} · {angle}°', center, V(*direction), [-radius, radius])
            if angle in (0, 90) and len(spans) == 1:
                shift.append(sum(spans[0])/2)
                if along == length/2:
                    r.mm(f'{angle}° 실측 지름', spans[0][1]-spans[0][0], radius*2)
        mids.append(shift)
    tilt = None
    if len(mids[0]) == len(mids[-1]) == 2:
        tilt = degrees(atan2(dist(mids[0], mids[-1]), length-.1))
    r.add('축 기울기 오차', tilt, 0., '°', ANGLE)
    return orientation


def rod8(r, case, p):
    radius, h = p['r'], p['H']
    shape = r.shapes['o']
    box = limits(shape)
    if case in ('fixedtop', 'fixbase'):
        low = 730-h if case == 'fixedtop' else 230
        start, axis, length = [120, 30, low], 2, h
        r.mm('상단 Z', box[5], low+h)
        r.mm('하단 Z', box[2], low)
    else:
        center = 200+radius if case == 'elevation' else h/2
        start, axis, length = [-100, 0, center], 0, 800
        r.mm('아래 여백', box[2], center-radius)
        r.mm('위 여백', h-box[5], h-center-radius)
    goal = [start[k]+(length*side if k == axis else (2*side-1)*radius)
            for side in (0,1) for k in range(3)]
    r.mm('원기둥 외곽 오차', mismatch(box, goal))
    mid = list(start)
    mid[axis] += length/2
    r.mm('질량 중심 오차', dist(list(shape.Solids[0].CenterOfMass), mid))
    r.volume('o', '원기둥 체적', pi*radius**2*length)
    direction = radial8(r, start, axis, length, radius)
    section8(r, 'o', '축 재료', start, direction, [0, length])


def gap8(r, case, p):
    length, width = p['L'], p['w']
    o, j = (limits(r.shapes[k]) for k in ('o','j'))
    if case == 'freegap':
        clearance = (length-width-100)/3
        left, right = clearance, length-100-clearance
    else:
        left, right = length/3-width/2, length-400
    r.mm('왼쪽 여백', o[0], left)
    r.mm('중간 여백', j[0]-o[3], right-left-width)
    r.mm('오른쪽 여백', length-j[3], length-right-100)
    for key, x, w, box in (('o', left, width, o), ('j', right, 100, j)):
        r.mm(key+' 중심 X', (box[0]+box[3])/2, x+w/2)
        r.cuboid(key, key, (x,0,0), (w,90,350))
        for y,z in ((1,1), (45,175), (89,349)):
            section8(r, key, f'{key} Y={y} Z={z}', (0,y,z), X, [x,x+w])


def pocket8(r, case, p):
    length, h = p['L'], p['H']
    left = (length-200)/2 if case == 'hollow' else h*2
    right, floor = left+200, h-60
    shape = r.shapes['o']
    x, w = single_void(ranges(shape, V(0,250,h-30), X))
    r.mm('홈 중심 X', x, left+100)
    r.mm('홈 폭', w, 200)
    r.mm('왼쪽 여백', x-w/2 if x is not None else None, left)
    r.mm('판 외곽 오차', mismatch(limits(shape), [0,0,0,length,500,h]))
    r.volume('o', '남은 재료 체적', length*500*h - 200*260*60)
    for z in (floor+.05, h-30, h-.05):
        section8(r, 'o', f'홈 X · Z={z}', (0,250,z), X, [0,left,right,length])
        section8(r, 'o', f'홈 Y · Z={z}', (left+100,0,z), Y, [0,120,380,500])
    for dx, y in product((1,100,199), (121,250,379)):
        cut = section8(r, 'o', f'홈 바닥 {dx}·{y}', (left+dx,y,0), Z, [0,floor])
        if (dx,y)==(100,250):
            r.mm('홈 깊이', h-cut[0][1] if len(cut)==1 else None, 60)

    def occupied(x,y,z):
        inside = 0<x<length and 0<y<500 and 0<z<h
        recess = inside and left<x<right and 120<y<380 and z>floor
        return inside and not recess, recess

    cells = material_map(shape, [[0,left,right,length],[0,120,380,500],[0,floor,h]], occupied)
    r.data['material'] = cells
    r.add('축 직교 평면', int(cells['orthogonal']), 1)
    if cells['orthogonal']:
        for kind, label in [('missing','판 재료 손실'), ('blocked','홈 내부 잔류'), ('extra','외부 잉여')]:
            r.add(label, sum(e['mm3'] for e in cells['errors'][kind]), 0, 'mm³')


def crown8(r, case, p):
    radius, h = p['R'], p['H']
    half = 200 if case == 'crown' else radius-h/5
    shape = r.shapes['o']
    r.mm('합성 외곽 오차', mismatch(limits(shape), [-radius,-radius,0,radius,radius,h]))
    base = ranges(shape, V(0,0,50), X)
    top = ranges(shape, V(0,0,(h+100)/2), X)
    r.mm('윗부분 폭', top[0][1]-top[0][0] if len(top)==1 else None, 2*half)
    r.mm('+X 노출 폭', base[0][1]-top[0][1] if len(top)==len(base)==1 else None, radius-half)
    r.volume('o', '합성 체적', 100*pi*radius**2 + (2*half)**2*(h-100))
    radial8(r, (0,0,0), 2, 100, radius)
    for z, offset in product((100.05,(h+100)/2,h-.05), (-half+1,0,half-1)):
        section8(r, 'o', f'정사각 X {offset}·{z}', (0,offset,z), X, [-half,half])
        section8(r, 'o', f'정사각 Y {offset}·{z}', (offset,0,z), Y, [-half,half])
    section8(r, 'o', '중심 접합', (0,0,0), Z, [0,h])
    for scale in (-1,1):
        t = scale*(radius+half)/2
        section8(r, 'o', f'단차 X {t}', (t,0,0), Z, [0,100])
        section8(r, 'o', f'단차 Y {t}', (0,t,0), Z, [0,100])


def offset8(r, case, p):
    w, h = p['W'], p['H']
    dx, dy = (100,-50) if case == 'plumb' else (w/4,-h/12)
    shape = r.shapes['o']
    lo, hi = limits(shape)[2::3]
    r.mm('시작 높이', lo, 0)
    r.mm('끝 높이', hi, h)
    pts = [v.Point for v in shape.Vertexes]
    for axis, target in enumerate((dx,dy)):
        top = [list(pt)[axis] for pt in pts if abs(pt.z-hi)<EPS]
        bottom = [list(pt)[axis] for pt in pts if abs(pt.z-lo)<EPS]
        label = 'XY'[axis]
        r.mm('상단 시작 '+label, min(top) if top else None, target)
        r.mm('변위 '+label, min(top)-min(bottom) if top and bottom else None, target)
    corners = [(x+dx*side,y+dy*side,h*side) for x,y,side in product((0,w),(0,220),(0,1))]

    def planes(x,y,z):
        a, b = x-z*dx/h, y-z*dy/h
        return a, b, z, w-a, 220-b, h-z

    r.mm('평행 단면 경계 오차', boundary_error(shape, corners, planes))
    r.volume('o', '경사 부재 체적', w*220*h)
    for f in (.01,.25,.5,.75,.99):
        x,y,z = f*dx, f*dy, f*h
        section8(r, 'o', f'{f:.0%} X', (0,y+110,z), X, [x,x+w])
        section8(r, 'o', f'{f:.0%} Y', (x+w/2,0,z), Y, [y,y+220])


RULES8 = [
    (('fixedtop','fixbase'), rod8, 'o'),
    (('elevation','balance'), rod8, 'o'),
    (('freegap','facemid'), gap8, 'oj'),
    (('hollow','skin'), pocket8, 'o'),
    (('crown','rim'), crown8, 'o'),
    (('plumb','slant'), offset8, 'o'),
]


if __name__ == '__main__':
    observe8()
