"""Append to the study 4 observer. Reopened solids, case and current inputs only."""


def line_check(record, key, label, start, unit, goal):
    spans = ranges(record.shapes[key], V(*start), unit)
    record.data.setdefault('lines', []).append(dict(
        key=key, label=label, start=start, unit=list(unit), intervals=spans))
    record.mm(label + ' 경계 오차', mismatch([x for span in spans for x in span], goal))
    return spans


def aisle_score(r, case, p):
    length, width = p['L'], p['w']
    free = length - 200 - width
    left = 200 if case == 'margin' else free / 3
    a, b, c = [limits(r.shapes[k]) for k in ('o', 'j', 'k')]
    r.mm('왼쪽 빈 거리', b[0] - a[3], left)
    r.mm('오른쪽 빈 거리', c[0] - b[3], free - left)
    r.mm('중앙 부재 폭', b[3] - b[0], width)
    for key, x, size in [('o', 0, 100), ('j', 100 + left, width), ('k', length - 100, 100)]:
        r.cuboid(key, key, (x, 0, 0), (size, 300, 480))
        for y, z in ((1, 1), (150, 240), (299, 479)):
            line_check(r, key, f'{key} Y={y} Z={z}', (0,y,z), X, [x,x+size])


def hole_score(r, case, p):
    length, radius = p['L'], p['r']
    x = length / 4 if case == 'quarter' else 150 + radius
    shape = r.shapes['o']
    r.mm('판 경계 오차', mismatch(limits(shape), [0,0,0,length,600,80]))
    r.volume('o', '관통 판 체적', 80 * (600 * length - pi * radius**2))
    # Locate the hole from the reopened body before checking the ideal chords.
    mx, diameter = single_void(ranges(shape, V(0,300,40), X))
    my, height = single_void(ranges(shape, V(mx,0,40), Y)) if mx is not None else (None,None)
    r.mm('구멍 축 X', mx, x)
    r.mm('구멍 축 Y', my, 300)
    r.mm('구멍 지름 X', diameter, 2 * radius)
    r.mm('구멍 지름 Y', height, 2 * radius)
    for z in (.05, 40, 79.95):
        for frac in (-.8, -.45, 0, .45, .8):
            offset = radius * frac
            chord = (radius**2 - offset**2)**.5
            line_check(r, 'o', f'원공 X {z} {frac}', (0,300+offset,z), X,
                       [0,x-chord,x+chord,length])
            line_check(r, 'o', f'원공 Y {z} {frac}', (x+offset,0,z), Y,
                       [0,300-chord,300+chord,600])
    central = [(x,300)] + [(x + radius*.9*cos(a*pi/6), 300 + radius*.9*sin(a*pi/6))
                          for a in range(12)]
    probes = [dict(x=i,y=j,material=ranges(shape, V(i,j,0), Z)) for i,j in central]
    r.data['bore'] = probes
    r.add('구멍 안 최대 잔류 두께', max(sum(b-a for a,b in q['material']) for q in probes),
          0, 'mm', MATERIAL)
    for i, j in ((x-radius-1,300), (x+radius+1,300), (x,300-radius-1), (x,300+radius+1)):
        line_check(r, 'o', f'주변 판 {i} {j}', (i,j,0), Z, [0,80])


def rib_score(r, case, p):
    width, height = p['W'], p['H']
    exposed = width/2 if case == 'overlap' else height * 1.25
    end = width - exposed
    shape = r.shapes['o']
    section = ranges(shape, V(0,250,(90+height)/2), X)
    r.mm('턱 오른쪽 X', section[0][1] if len(section) == 1 else None, end)
    r.mm('받침과 턱 외곽 오차', mismatch(limits(shape), [0,0,0,width,500,height]))
    r.volume('o', '전체 체적', 500 * (width*90 + end*(height-90)))
    line_check(r, 'o', '턱과 받침 연결', (end/2,250,0), Z, [0,height])
    line_check(r, 'o', '노출된 받침', ((width+end)/2,250,0), Z, [0,90])

    def occupied(x,y,z):
        return 0 < x < width and 0 < y < 500 and 0 < z < height and (x < end or z < 90), False

    audit = material_map(shape, [[0,end,width], [0,500], [0,90,height]], occupied)
    r.data['material'] = audit
    r.add('축 직교 평면', int(audit['orthogonal']), 1)
    if audit['orthogonal']:
        for key, label in [('missing','재료 누락'), ('extra','재료 초과')]:
            r.add(label, sum(q['mm3'] for q in audit['errors'][key]), 0, 'mm³')


def basis_score(r, case, p):
    shape = r.shapes['o']
    length, angle = p['L'], radians(p['a'])
    ux, uy = cos(angle), sin(angle)
    if case == 'local':
        x, y = 500 + ux*length/2 - uy*100, 400 + uy*length/2 + ux*100
    else:
        x, y = 800, 500
    center = shape.Solids[0].CenterOfMass
    r.mm('월드 중심 X', center.x, x)
    r.mm('월드 중심 Y', center.y, y)
    r.mm('월드 중심 Z', center.z, 80)
    r.mm('로컬 중심 X', (center.x-500)*ux+(center.y-400)*uy, (x-500)*ux+(y-400)*uy)
    r.mm('로컬 중심 Y', (center.y-400)*ux-(center.x-500)*uy, (y-400)*ux-(x-500)*uy)
    direction = long_axis(shape)
    if direction is not None:
        direction += pi*round((angle-direction)/pi)
    r.add('긴 변 방향', degrees(direction) if direction is not None else None, p['a'], '°', ANGLE)
    corners = [(x+i*ux-j*uy, y+i*uy+j*ux, z)
               for i,j,z in product((-length/2,length/2), (-50,50), (0,160))]
    local = rect_planes(-length/2,-50,0,length,100,160)

    def planes(i,j,z):
        return local((i-x)*ux+(j-y)*uy, (j-y)*ux-(i-x)*uy, z)

    r.mm('회전 부재 경계 오차', boundary_error(shape, corners, planes))
    line_check(r, 'o', '긴 축', (x,y,80), V(ux,uy,0), [-length/2,length/2])
    line_check(r, 'o', '짧은 축', (x,y,80), V(-uy,ux,0), [-50,50])
    r.volume('o', '회전 부재 체적', length*100*160)


def taper_score(r, case, p):
    shape = r.shapes['o']
    w, h = p['W'], p['H']
    top_x, top_y = (w-h/2, 600-h/2) if case == 'inset' else (.75*w,400)
    highest = limits(shape)[5]
    vertices = [list(v.Point) for v in shape.Vertexes if abs(v.Point.z-highest)<EPS]
    sides = widths(vertices) if vertices else [None,None]
    r.mm('윗면 폭 X', sides[0], top_x)
    r.mm('윗면 폭 Y', sides[1], top_y)
    r.mm('상단 높이', highest, h)
    corners = [(sx*dx/2, sy*dy/2, z) for dx,dy,z in ((w,600,0), (top_x,top_y,h))
               for sx,sy in product((-1,1), repeat=2)]

    def spans(z):
        return (w+(top_x-w)*z/h)/2, (600+(top_y-600)*z/h)/2

    def planes(x,y,z):
        a,b = spans(z)
        return a+x,a-x,b+y,b-y,z,h-z

    r.mm('모서리와 면 경계 오차', boundary_error(shape, corners, planes))
    for q in (.01,.25,.5,.75,.99):
        a,b = spans(q*h)
        line_check(r, 'o', f'높이 {q:.0%} X', (0,0,q*h), X, [-a,a])
        line_check(r, 'o', f'높이 {q:.0%} Y', (0,0,q*h), Y, [-b,b])
    mid_x, mid_y = spans(h/2)
    # The cross-sectional area is quadratic, so Simpson's integral is exact.
    r.volume('o', '단면 연결 체적', h/6 * (w*600 + 16*mid_x*mid_y + top_x*top_y))


def coupling_score(r, case, p):
    first, second = p['R'], p['r']
    distance = first + 3 * second if case == 'clearance' else 600
    a,b = limits(r.shapes['o']), limits(r.shapes['j'])
    r.mm('두 원기둥 순거리', b[1]-a[4], distance-first-second)
    for key, y, radius, height in [('o',-240,first,520), ('j',-240+distance,second,370)]:
        shape = r.shapes[key]
        center = shape.Solids[0].CenterOfMass
        r.mm(key+' 축 X', center.x, 125)
        r.mm(key+' 축 Y', center.y, y)
        r.mm(key+' 외곽 오차', mismatch(limits(shape),
                                     [125-radius,y-radius,0,125+radius,y+radius,height]))
        for z in (.05,height/2,height-.05):
            for deg in range(0,180,30):
                t = radians(deg)
                line_check(r, key, f'{key} Z={z} {deg}°', (125,y,z), V(cos(t),sin(t),0),
                           [-radius,radius])
        line_check(r, key, key+' 중심축', (125,y,0), Z, [0,height])
        r.volume(key, key+' 원통 체적', pi * radius**2 * height)


def score_pairs7():
    req = json.loads(Path('expected.json').read_bytes())
    rules = [(('margin','fraction'), aisle_score, 'ojk'),
             (('quarter','tangent'), hole_score, 'o'),
             (('overlap','flank'), rib_score, 'o'),
             (('local','world'), basis_score, 'o'),
             (('inset','scale'), taper_score, 'o'),
             (('clearance','pitch'), coupling_score, 'oj')]
    check, keys = next((fn,names) for cases,fn,names in rules if req['case'] in cases)
    required = set(keys) | {'u'}
    r = Record()
    if set(keys) <= r.shapes.keys():
        check(r, req['case'], req['p'])
    if 'u' in r.shapes:
        r.cuboid('u', '보존 객체', (-3000,-1600,0), (200,150,300))
    with Path('observation.json').open('x', encoding='utf-8') as f:
        json.dump(r.finish(required), f, ensure_ascii=False, allow_nan=False, separators=(',',':'))


if __name__ == '__main__':
    score_pairs7()
