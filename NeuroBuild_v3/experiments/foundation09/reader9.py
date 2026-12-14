# Appended only to the fixed geometry reader prefix. Receives BREP and case/inputs.
# Bounds in this file are independent observations in world coordinates, never d/e.
def section9(r, label, shape, point, axis, goal):
    spans = ranges(shape, V(*point), (X,Y,Z)[axis])
    r.data.setdefault('lines', []).append(dict(label=label, start=point, axis=axis, intervals=spans))
    r.mm(label, mismatch([v for span in spans for v in span], goal))
    return spans


def material9(r, bounds, volume, axes, classify):
    design_axes = [a[:] for a in axes]
    r.data['targets'] = design_axes
    solid = r.shapes['o']
    r.mm('전체 외곽 오차', mismatch(limits(solid), bounds))
    r.volume('o', '재료 체적', volume)
    cells = material_map(solid, axes, classify)
    r.data['material'] = cells
    r.add('좌표축에 수직인 면', int(cells['orthogonal']), 1)
    if cells['orthogonal']:
        for name in ('missing','extra','blocked'):
            # Report errors in the interior. Within the length tolerance of a
            # design boundary, use the measured section and volume checks.
            errors = cells['errors'][name]
            def inner(cell):
                # Every blocked Z slab already exceeds MATERIAL, even when
                # adjacent to the entry or exit face. Only XY edges may move.
                directions = 'xy' if name=='blocked' else 'xyz'
                return all(min(abs((a+b)/2-v) for v in goals)>LENGTH
                           for (a,b), goals in zip((cell[k] for k in directions), design_axes))
            r.add(name, sum(e['mm3'] for e in errors if inner(e)), 0, 'mm³')


def slot9(r,c,p):
    W,w = p['W'],p['w']
    right = (W+w)/2 if c=='slotmid' else W-200
    left = right-w
    solid = r.shapes['o']
    for z in (.03,35,69.97):
        spans = section9(r,'구멍 좌우 경계 '+str(z),solid,(0,151,z),0,[0,left,right,W])
        section9(r,'구멍 앞뒤 경계 '+str(z),solid,(right-w/2,0,z),1,[0,80,240,320])
        if len(spans)==2:
            r.mm('오른쪽 살 두께',W-spans[1][0],W-right)
            r.mm('구멍 폭',spans[1][0]-spans[0][1],w)
    for x,y in product((left+1,right-w/2,right-1),(81,160,239)):
        spans = ranges(solid,V(x,y,0),Z)
        r.add('관통 잔류 두께',sum(b-a for a,b in spans),0,'mm',MATERIAL)
    def occupied(x,y,z):
        inside = 0<x<W and 0<y<320 and 0<z<70
        void = inside and left<x<right and 80<y<240
        return inside and not void, void
    material9(r,[0,0,0,W,320,70],(W*320-w*160)*70,[[0,left,right,W],[0,80,240,320],[0,70]],occupied)


def tiers9(r,c,p):
    h,t = p['H'],p['t']
    gap = 180 if c=='tiergap' else (h-2*t)/2
    for key,z in (('o',0),('j',t+gap)):
        r.cuboid(key,key,(0,0,z),(440,290,t))
        for x,y in ((1,1),(220,145),(439,289)):
            section9(r,key+' 바닥·윗면',r.shapes[key],(x,y,0),2,[z,z+t])
    a,b = (limits(r.shapes[key]) for key in ('o','j'))
    r.mm('판 사이 빈 높이', b[2]-a[5], gap)
    r.mm('천장 여유', h-b[5], h-2*t-gap)


def pad9(r,c,p):
    w,h = p['W'],p['D']
    cx,cy = (w/4,h/2) if c=='padaxis' else (h*.4,w*.3125)
    a,b = cx-60,cy-40
    s = r.shapes['o']
    for z in (60.05,130,199.95):
        for axis,pt,center,half in ((0,(0,cy,z),cx,60),(1,(cx,0,z),cy,40)):
            line = section9(r,'윗부재 '+'XY'[axis],s,pt,axis,[center-half,center+half])
            r.mm('윗부재 중심 '+'XY'[axis],sum(line[0])/2 if len(line)==1 else None,center)
    section9(r,'윗부재와 받침 접합',s,(cx,cy,0),2,[0,200])
    section9(r,'노출된 받침',s,(w-1,h-1,0),2,[0,60])
    def occupied(x,y,z):
        return (0<x<w and 0<y<h and 0<z<60) or (abs(x-cx)<60 and abs(y-cy)<40 and 60<=z<200),False
    material9(r,[0,0,0,w,h,200],w*h*60+120*80*140,[[0,a,a+120,w],[0,b,b+80,h],[0,60,200]],occupied)


def corner9(r,c,p):
    l,b = p['L'],p['B']
    x,y = (l-b/2,b/2) if c=='cornersquare' else (l*2/3,240)
    s = r.shapes['o']
    for z in (.05,47,94.95):
        section9(r,'뒤쪽 남은 폭',s,(0,b-1,z),0,[0,x])
        section9(r,'오른쪽 남은 깊이',s,(l-1,0,z),1,[0,y])
    for i,j in product((x+1,(x+l)/2,l-1),(y+1,(b+y)/2,b-1)):
        r.add('절단부 잔류',sum(q-p for p,q in ranges(s,V(i,j,0),Z)),0,'mm',MATERIAL)
    def occupied(i,j,z):
        inside = 0<i<l and 0<j<b and 0<z<95
        return inside and (i<x or j<y),inside and i>x and j>y
    material9(r,[0,0,0,l,b,95],(l*y+x*(b-y))*95,[[0,x,l],[0,y,b],[0,95]],occupied)


def sleeve9(r,c,p):
    rad,length = p['R'],p['L']
    bore = rad-40 if c=='sleevewall' else length*.2
    shape = r.shapes['o']
    r.mm('원통 외곽',mismatch(limits(shape),[-80-rad,-100,160-rad,-80+rad,length-100,160+rad]))
    r.volume('o','원통 재료',pi*(rad**2-bore**2)*length)
    r.mm('질량 중심',dist(list(shape.Solids[0].CenterOfMass),[-80,length/2-100,160]))
    centers = []
    for y in (-99.95,length/2-100,length-100.05):
        center = []
        for angle in range(0,180,30):
            axis = V(cos(radians(angle)),0,sin(radians(angle)))
            spans = ranges(shape,V(-80,y,160),axis)
            r.mm('내·외벽 경계',mismatch([v for span in spans for v in span],[-rad,-bore,bore,rad]))
            if len(spans)==2:
                r.mm('관 벽 두께',spans[1][1]-spans[1][0],rad-bore)
                if angle in (0,90):
                    center.append((spans[1][0]+spans[0][1])/2)
        centers.append(center)
    tilt = degrees(atan2(dist(centers[0],centers[-1]),length-.1)) if len(centers[0])==len(centers[-1])==2 else None
    r.add('중심축 기울기',tilt,0,'°',ANGLE)
    for angle in range(0,360,45):
        dx,dz = cos(radians(angle)),sin(radians(angle))
        mid = (rad+bore)/2
        section9(r,'벽 연속성',shape,(-80+dx*mid,0,160+dz*mid),1,[-100,length-100])
        for rho in (0,bore*.5,bore-.1):
            spans = ranges(shape,V(-80+dx*rho,0,160+dz*rho),Y)
            r.add('관통부 잔류 두께',sum(b-a for a,b in spans),0,'mm',MATERIAL)


def wings9(r,c,p):
    h,t = p['H'],p['t']
    top = (h/2,h*.75) if c=='wingtop' else (240+t,400+t)
    a,b = top
    for y in (.1,90,179.9):
        for x,z in ((-259,a),(-61,a),(61,b),(379,b)):
            section9(r,'날개 높이',r.shapes['o'],(x,y,0),2,[z-t,z])
        section9(r,'기둥 연속성',r.shapes['o'],(0,y,0),2,[0,h])
    def occupied(x,y,z):
        return 0<y<180 and ((abs(x)<60 and 0<z<h) or (-260<x<-60 and a-t<z<a)
                             or (60<x<380 and b-t<z<b)),False
    material9(r,[-260,0,0,380,180,h],180*(120*h+520*t),[[-260,-60,60,380],[0,180],[0,a-t,a,b-t,b,h]],occupied)


if __name__ == '__main__':
    ask = json.loads(Path('expected.json').read_bytes())
    case = ask['case']
    read9,keys = next((fn,set(out)) for pair,fn,out in (
        (('slotmid','slotland'),slot9,'o'),(('tiergap','tierair'),tiers9,'oj'),
        (('padaxis','padcross'),pad9,'o'),(('cornersquare','cornerlegs'),corner9,'o'),
        (('sleevewall','sleevebore'),sleeve9,'o'),(('wingtop','wingfloor'),wings9,'o')) if case in pair)
    record = Record()
    if keys <= record.shapes.keys():
        read9(record,case,ask['p'])
    if 'u' in record.shapes:
        record.cuboid('u','보존 객체',(-3000,-1600,0),(200,150,300))
    with Path('observation.json').open('x', encoding='utf-8') as out:
        json.dump(record.finish(keys|{'u'}),out,ensure_ascii=False,allow_nan=False,separators=(',',':'))
