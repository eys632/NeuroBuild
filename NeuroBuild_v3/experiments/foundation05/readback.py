"""Append to the trusted study 4 observer before its entry point.

The only case data available at readback are the design key and the current
input values. All measured positions and lengths come from the reopened BREP.
"""


def _trace(r, key, origin, unit, target):
    spans = ranges(r.shapes[key], origin, unit)
    diff = mismatch([x for pair in spans for x in pair], target)
    r.data["sections"].append(dict(key=key, origin=list(origin), direction=list(unit),
                                   material=spans, expected=target, error=diff))
    return spans


def _section_error(r, label, start):
    errs = [row["error"] for row in r.data["sections"][start:]]
    r.mm(label, max(errs) if errs and None not in errs else None)


def _height_contact(r, label, key, top, point, base_bounds, top_bounds):
    base_spans = _trace(r, key, point, Z, base_bounds)
    top_spans = _trace(r, top, point, Z, top_bounds)
    gap = (top_spans[0][0] - base_spans[0][1]
           if len(base_spans) == len(top_spans) == 1 else None)
    r.mm(label + " 상하 틈 (+) 또는 겹침 (−)", gap)


def _inclined(r, p, fixed):
    w, h = p["w"], p["h"]
    displacement = 300 if fixed else h/2
    shape = r.shapes["o"]
    bb = limits(shape)
    r.mm("밑면 높이", bb[2], 0)
    r.mm("부재 높이", bb[5]-bb[2], h)
    left = []
    for level, label in ((bb[2], "밑면"), (bb[5], "윗면")):
        xs = [v.Point.x for v in shape.Vertexes if abs(v.Point.z-level) <= LENGTH]
        left.append(min(xs) if xs else None)
        r.mm(label+" 폭", max(xs)-min(xs) if xs else None, w)
    r.mm("밑면 왼쪽 X", left[0], 0)
    r.mm("윗면의 X 이동량", left[1]-left[0] if None not in left else None, displacement)
    corners = [(x+shift, y, z) for z,shift in ((0,0),(h,displacement))
               for x,y in product((0,w),(0,240))]

    def planes(x,y,z):
        x -= displacement*z/h
        return x, w-x, y, 240-y, z, h-z

    r.mm("경사 부재 경계 오차", boundary_error(shape, corners, planes))
    start = len(r.data["sections"])
    for ratio in (.1, .25, .5, .75, .9):
        z, x = h*ratio, displacement*ratio
        _trace(r, "o", V(0,120,z), X, [x,x+w])
        _trace(r, "o", V(x+w/2,0,z), Y, [0,240])
    _section_error(r, "다섯 높이에서 X·Y 재료 구간 최대 오차", start)
    r.volume("o", "경사 부재 체적", w*240*h)


def _through(r, inner):
    residues = []
    for x,y in product((-.6,0,.6), repeat=2):
        spans = _trace(r, "o", V(x*inner,y*inner,0), Z, [])
        residues.append(sum(b-a for a,b in spans))
    r.add("관통부 수직 잔류 두께 최댓값", max(residues), 0., "mm", MATERIAL)


def _round_sections(r, center, levels, outer, inner=0):
    """Radial spans signed about the specified axis. Returns opposed wall widths."""
    start, widths = len(r.data["sections"]), []
    expected = [-outer,-inner,inner,outer] if inner else [-outer,outer]
    for z in levels:
        for angle in (0,45,90,135):
            ray = V(cos(radians(angle)),sin(radians(angle)),0)
            spans = _trace(r, "o", V(*center,z), ray, expected)
            if inner:
                widths.extend(b-a for a,b in spans)
    _section_error(r, "원형부 전 높이·방향 표본 경계 최대 오차", start)
    for index,axis in ((0,"X"),(2,"Y")):
        spans = r.data["sections"][start+4*(len(levels)//2)+index]["material"]
        radius = (spans[-1][1]-spans[0][0])/2 if spans else None
        r.mm("외부 반경 "+axis, radius, outer)
        if inner:
            offset, diameter = single_void(spans)
            r.mm("관통부 편심 "+axis, offset)
            r.mm("관통부 반경 "+axis, diameter/2 if diameter is not None else None, inner)
    if inner:
        r.mm("양측 살 두께 최대 오차", mismatch(widths, [outer-inner]*8*len(levels)))
    return widths


def _annular(r, p):
    outer, inner = p["R"], p["r"]
    bb = limits(r.shapes["o"])
    r.mm("전체 높이", bb[5]-bb[2], 320)
    r.mm("관 외곽 오차", mismatch(bb, [-outer,-outer,0,outer,outer,320]))
    widths = _round_sections(r, (0,0), (.05,160,319.95), outer, inner)
    r.mm("가장 얇은 표본의 살 두께", min(widths) if widths else None, outer-inner)
    _through(r, inner)
    start = len(r.data["sections"])
    for axis in (X, Y, -X, -Y):
        _trace(r, "o", axis*((outer+inner)/2), Z, [0,320])
    _section_error(r, "네 방향 측벽 수직 구간 오차", start)
    r.volume("o", "중공 원통 체적", pi*(outer**2-inner**2)*320)


def _supports(r, p):
    w,h = p["w"],p["h"]
    start = len(r.data["sections"])
    for key,x,label in [("o",0,"왼쪽"), ("j",120+w,"오른쪽")]:
        r.cuboid(key,label+" 지지체",(x,0,0),(120,250,h))
        _trace(r,key,V(0,125,h/2),X,[x,x+120])
        _height_contact(r,label,key,"k",V(x+60,125,0),[0,h],[h,h+150])
    r.cuboid("k","상부 부재",(0,0,h),(240+w,250,150))
    _trace(r,"k",V(0,125,h+75),X,[0,240+w])
    _trace(r,"k",V(120+w/2,125,0),Z,[h,h+150])
    _section_error(r, "지지체·상부 부재 재료 구간 최대 오차", start)
    left,right,top = [limits(r.shapes[key]) for key in ("o","j","k")]
    r.mm("지지체 사이 순거리", right[0]-left[3], w)
    r.mm("상부 부재 길이", top[3]-top[0], 240+w)
    r.mm("왼쪽 외면 맞춤", top[0]-left[0])
    r.mm("오른쪽 외면 맞춤", top[3]-right[3])
    r.mm("상부 부재 밑면 높이", top[2], h)


def _pivot(r, p):
    length, angle = p["L"],p["angle"]
    bb = limits(r.shapes["o"])
    r.mm("고정축 중심 X", (bb[0]+bb[3])/2, 500)
    r.mm("고정축 중심 Y", (bb[1]+bb[4])/2, 400)
    r.mm("고정축 외곽 오차", mismatch(bb,[420,320,0,580,480,300]))
    _round_sections(r, (500,400), (75,150,225), 80)
    r.volume("o", "고정축 체적", pi*80**2*300)
    shape = r.shapes["j"]
    com = shape.Solids[0].CenterOfMass
    dx,dy = com.x-500,com.y-400
    measured = None
    if dx*dx+dy*dy > EPS**2:
        raw = degrees(atan2(dy,dx))
        measured = raw+360*round((angle-raw)/360)
    r.add("회전축에서 팔 중심까지의 방향", measured, angle, "°", ANGLE)
    r.mm("축에서 팔 중심까지 수평 거리", (dx*dx+dy*dy)**.5, length/2)
    c,s = cos(radians(angle)),sin(radians(angle))
    longitudinal, transverse = V(c,s,0),V(-s,c,0)
    center = V(500,400,335)
    start = len(r.data["sections"])
    along = _trace(r,"j",center,longitudinal,[0,length])
    across = _trace(r,"j",center+longitudinal*(length/2),transverse,[-50,50])
    for spans,label,target in ((along,"팔 길이",length), (across,"팔 폭",100)):
        r.mm(label, spans[0][1]-spans[0][0] if len(spans)==1 else None,target)
    _height_contact(r,"고정축과 팔","o","j",V(500,400,0)+longitudinal*min(length/2,40),
                    [0,300],[300,370])
    _section_error(r,"축·팔 재료 구간 최대 오차",start)
    corners = [(500+c*x-s*y,400+s*x+c*y,z)
               for x,y,z in product((0,length),(-50,50),(300,370))]
    local = rect_planes(0,-50,300,length,100,70)

    def planes(x,y,z):
        return local((x-500)*c+(y-400)*s, (y-400)*c-(x-500)*s, z)

    r.mm("회전된 팔의 월드 경계 오차", boundary_error(shape,corners,planes))
    r.volume("j","회전된 팔 체적", length*100*70)


def _boss(r,p):
    outer, h = p["R"],p["h"]
    top = 100+h
    box = limits(r.shapes["o"])
    r.mm("판과 돌출부 외곽 오차", mismatch(box,[-500,-400,0,500,400,top]))
    _round_sections(r, (0,0), (100.05,100+h/2,top-.05), outer, 65)
    _through(r,65)
    start = len(r.data["sections"])
    for z in (.05,50,99.95):
        _trace(r,"o",V(0,0,z),X,[-500,-65,65,500])
        _trace(r,"o",V(0,0,z),Y,[-400,-65,65,400])
    for sign in (-1,1):
        _trace(r,"o",V(0,sign*390,50),X,[-500,500])
        _trace(r,"o",V(sign*490,0,50),Y,[-400,400])
    _section_error(r,"바닥판과 내부 구멍의 수평 경계 최대 오차",start)
    start = len(r.data["sections"])
    for axis in (X,Y,-X,-Y):
        plate = _trace(r,"o",axis*350,Z,[0,100])
        combined = _trace(r,"o",axis*((outer+65)/2),Z,[0,top])
        if axis is X:
            r.mm("바닥판 두께", plate[0][1]-plate[0][0] if len(plate)==1 else None,100)
            r.mm("판 위 돌출 높이",combined[0][1]-plate[0][1]
                 if len(combined)==len(plate)==1 else None,h)
    _section_error(r,"네 방향 판·돌출부 수직 연속 구간 최대 오차",start)
    r.volume("o","판과 돌출부에서 관통부를 뺀 체적",1000*800*100 + pi*(outer**2*h-65**2*top))


def main_new():
    task = json.loads(Path("expected.json").read_bytes())
    case,p = task["case"],task["p"]
    checks = {"lean": lambda r,p: _inclined(r,p,True), "ratio": lambda r,p: _inclined(r,p,False),
              "ring": _annular, "pair": _supports, "turn": _pivot, "boss": _boss}
    check = checks[case]
    r = Record()
    r.data["sections"] = []
    required = set({"pair":"ojk","turn":"oj"}.get(case,"o")) | {"u"}
    if required.issubset(r.shapes):
        check(r,p)
    if "u" in r.shapes:
        r.cuboid("u","보존 객체",(-3000,-1600,0),(200,150,300))
    with Path("observation.json").open("x",encoding="utf-8") as out:
        json.dump(r.finish(required),out,ensure_ascii=False,allow_nan=False,separators=(",",":"))


if __name__ == "__main__":
    main_new()
