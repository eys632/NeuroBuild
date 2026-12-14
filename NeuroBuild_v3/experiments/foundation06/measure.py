"""Trusted extension to observer. Only the reopened BREP and public edits are inputs."""

def stack(r,p,case):
    a,b=limits(r.shapes['o']),limits(r.shapes['j'])
    lower,thick=p['h'],p['t']
    z0=1200-thick if case=='total' else lower*1.5
    r.mm("두 부재 순거리",b[2]-a[5],z0-lower)
    r.mm("마감 높이",b[5],z0+thick)
    r.cuboid('o','하부',(0,0,0),(520,360,lower))
    r.cuboid('j','상부',(0,0,z0),(520,360,thick))
    for x,y in ((2,2),(260,180),(518,358)):
        for key,target in [('o',[0,lower]),('j',[z0,z0+thick])]:
            line=ranges(r.shapes[key],V(x,y,0),Z)
            r.mm(key+' 수직 재료 구간 오차',mismatch([v for pair in line for v in pair],target))

def radial_scan(r,x,y,zmax,outer,inner):
    shape=r.shapes['o']
    r.mm('원통 외곽 오차',mismatch(limits(shape),[x-outer,y-outer,0,x+outer,y+outer,zmax]))
    r.volume('o','재료 체적',pi*zmax*(outer**2-inner**2))
    expected=[-outer,-inner,inner,outer] if inner else [-outer,outer]
    scans=[]
    for h in (.05,zmax*.25,zmax*.5,zmax*.75,zmax-.05):
        for a in range(0,180,30):
            axis=V(cos(radians(a)),sin(radians(a)),0)
            segments=ranges(shape,V(x,y,h),axis)
            scans.append(dict(z=h,a=a,segments=segments,
                error=mismatch([v for pair in segments for v in pair],expected)))
    r.data['sections']=scans
    err=[q['error'] for q in scans]
    r.mm('30개 단면선 최대 오차',max(err) if None not in err else None)
    if inner:
        m=scans[12]['segments']
        r.mm('내부 반경',(m[1][0]-m[0][1])/2 if len(m)==2 else None,inner)
        residual=[sum(b-a for a,b in ranges(shape,V(q*inner,s*inner,0),Z))
                  for q,s in product((-.6,0,.6),repeat=2)]
        r.add('관통부 잔류 두께',max(residual),0,'mm',MATERIAL)
    for a in range(0,360,60):
        center=V(x,y,0)+V(cos(radians(a)),sin(radians(a)),0)*((inner+outer)/2)
        r.mm('재료 수직 관통선 오차',mismatch([v for q in ranges(shape,center,Z) for v in q],[0,zmax]))

def inspect_new():
    data=json.loads(Path('expected.json').read_bytes())
    k,p=data['case'],data['p']
    r=Record()
    required={'o','u'}
    if k in ('total','clear'):
        required.add('j')
    if required<=r.shapes.keys():
        if k in ('total','clear'):
            stack(r,p,k)
        elif k in ('radial','axial'):
            radius,h=p['R'],p['h']
            inner=.75*radius if k=='radial' else radius-h/6.
            radial_scan(r,0,0,h,radius,inner)
        elif k in ('orbit','plane'):
            u=radians(p['a'])
            distance=p['L'] if k=='orbit' else p['L']/cos(u)
            x,y=distance*cos(u),distance*sin(u)
            c=r.shapes['o'].Solids[0].CenterOfMass
            r.mm('중심 X',c.x,x)
            r.mm('중심 Y',c.y,y)
            r.mm('원점에서 중심까지 거리',dist([0,0],[c.x,c.y]),distance)
            radial_scan(r,x,y,500,80,0)
        else:
            raise ValueError('unknown new case')
        r.cuboid("u","보존 객체",(-3000,-1600,0),(200,150,300))
    with Path('observation.json').open('x',encoding='utf-8') as out:
        json.dump(r.finish(required),out,ensure_ascii=False,allow_nan=False,separators=(',',':'))

if __name__=='__main__':
    inspect_new()
