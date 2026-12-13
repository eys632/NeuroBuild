"""Independent paired benchmarks. No fixture data or evaluation procedure imported by the solver."""
from .protocol import LAB,OLD,ROOT,HERE,read,write,digest,ready
from experiments.minimal16 import fixtures as old
from experiments.minimal14.transfer import A,B,run,once
import json,random,copy

PAIR=LAB/'pairs'
BASE=OLD/'pairs'
MORE={
 'extra':dict(solids=[[-2.,-2.,.6,.5,.8],[2.,-2.,.6,.5,.8]]),
 'left':dict(solids=[[-4.3,1.,.6,.6,.65]]),
 'offset':dict(solids=[[-.5,1.15,.6,.6,.65]]),
 'on':dict(solids=[[-2.4,1.,.3,.2,.12]],lift=.76),
 'off':dict(solids=[[-2.3,1.,.3,.2,.12]],lift=.76)}
ADD='바닥에 가로 60cm, 세로 50cm, 높이 80cm인 직육면체 한 개를 설치해줘. 원래 객체는 모두 유지해.'
SUPPORT='작업 테이블 윗면 중앙에 직육면체 한 개를 올려줘. 월드 XYZ 크기는 30 × 20 × 12 cm야. 같은 층에 두고 기존 가구와 나머지는 유지해.'
LONG='작업 테이블은 유지하고 바닥에 직육면체 한 개를 추가해줘. 테이블의 월드 X축 양의 방향에 둬. 테이블과 Y축 중심을 맞춰. 마주 보는 면 사이에 빈 간격 80 cm를 남겨줘.'
SPECS=[
 (old.SPECS[3][0],[B,A],'forward','neighbor','target'),
 ('선택한 두 가구 중 수납 벤치만 월드 X축 양의 방향으로 40cm 옮겨줘. 작업 테이블은 유지해.',[B,A],'neighbor','forward','target'),
 ('기존 작업 테이블은 보존하고 바닥 위에 가로 60cm, 세로 50cm, 높이 80cm 직육면체 하나를 만들어줘.',[A],'prism','extra','count'),
 ('수납 벤치의 위치와 회전은 보존하고 이름만 South01로 바꿔줘.',[B],'rename','both','prohibited_movement'),
 ('작업 테이블의 월드 X축 양의 방향에 바닥 위 직육면체 한 개를 두어 테이블과 Y축 중심을 맞추고 마주 보는 면 사이에 빈 간격 80 cm를 남겨줘. 기존 물체는 유지해.',[A],'clear','left','relative_direction'),
 (LONG,[A],'clear','left','relative_direction'),
 (ADD,[],'prism','short','height'),
 (ADD,[B],'prism','short','height'),
 (SUPPORT,[A],'on','off','support_offset'),
 (SUPPORT,[B,A],'on','off','support_offset'),
 (LONG,[A],'clear','offset','alignment'),
 ('선택한 수납 벤치의 이름을 South01로 바꿔줘. 필요하면 월드 Y축 음의 방향으로 65cm 옮겨줘. 나머지 정보는 그대로 둬.',[B],'rename','neighbor','incompatible')]
# Use a matched optional shift and a reversed one. Both preserve the requested name.
MORE['opposite']=dict(renamed=B,translate=[B,0,.65])
SPECS[-1]=(SPECS[-1][0],[B],'rename','opposite','optional_direction')

def recipe(name):
    config=MORE[name]
    script=old.builder(config)
    if 'lift' in config:
        assert script.count('y-d/2,0.')==1
        script=script.replace('y-d/2,0.',"y-d/2,settings['lift']")
    return script
def newer(name,base):
    folder=PAIR/name
    data=folder/'candidate.ifc'
    if not data.exists():
        script=recipe(name)
        g,b,view=run(script,(BASE/'base.ifc').read_bytes())
        assert not g['warnings']
        once(data,b);once(folder/'scene.json',view)
        write(folder/'generator.json',dict(job=g,code=digest(script.encode())))
    b=data.read_bytes()
    assert read(folder/'generator.json')['code']==digest(recipe(name).encode())
    if not (folder/'observation.json').exists():
        j,raw,scene=run(old.probe(base['roots']),b)
        assert b==raw and scene==(folder/'scene.json').read_bytes()
        z=json.loads(j['stdout'])
        z.update(job_id=j['job_id'],verification=j['verification'],scene_sha256=digest(scene))
        write(folder/'runner.json',j);write(folder/'observation.json',z)
    return card(folder,data)
def card(folder,file):
    r=read(folder/'observation.json')
    scene=folder/'scene.json' if file.name!='base.ifc' else folder/'base.scene.json'
    assert r['sha256']==digest(file.read_bytes()) and r['scene_sha256']==digest(scene.read_bytes())
    assert read(folder/'runner.json')['verification']['status']=='passed'
    dest=PAIR/'artifacts'/r['sha256'] if file.name!='base.ifc' else PAIR
    for p in (scene,file,folder/'runner.json',folder/'observation.json'):
        once(dest/p.name,p.read_bytes())
    def rel(p):return (dest/p.name).relative_to(PAIR).as_posix()
    return dict(filename=rel(file),scene=rel(scene),runner=rel(folder/'runner.json'),sha256=r['sha256']),r
def verify(name,b,x):
    base=b['items'];data=x['items'];extra=data.keys()-base.keys()
    assert base.keys()<=data.keys() and b['scope']==x['scope']
    assert not x['details']['overlaps'] and not x['details']['voids']
    assert all(x['roots'].get(k)==v for k,v in b['roots'].items())
    assert x['roots'].keys()-b['roots'].keys()==extra
    assert b['schema']==x['schema']=='IFC4' and b['scale']==x['scale']==1.
    assert all(a['closed'] and a['box'] for a in data.values())
    new=MORE.get(name,old.RECIPES.get(name,{}))
    if name=='both':new=dict(renamed=B,translate=[B,0,-.65])
    for k,p in base.items():
        t=data[k]
        assert all(t[f]==p[f]for f in ('local','storey','kind'))
        assert t['name']==('South01' if new.get('renamed')==k else p['name'])
        target,u,v=new.get('translate',(None,0,0));d=[u,v,0.] if target==k else [0.,0.,0.]
        for field in ('centre','min','max'):
            assert old.close(old.delta(t[field],p[field]),d)
        for i in range(3):
            assert old.close(t['matrix'][i][:3],p['matrix'][i][:3])
            assert abs(t['matrix'][i][3]-p['matrix'][i][3]-d[i])<1e-6
    assert len(extra)==len(new.get('solids',[]))
    if extra:assert x['details']['unmasked_graph']==b['details']['unmasked_graph']
    obs=[]
    for k,(cx,cy,w,d,h) in zip(sorted(extra,key=lambda k:data[k]['min'][0]),new.get('solids',[]),strict=True):
        a=data[k]
        assert a['storey']==base[A]['storey'] and a['kind']=='IfcBuildingElementProxy'
        assert old.close(a['size'],[w,d,h]) and old.close(a['centre'][:2],[cx,cy])
        assert abs(a['min'][2]-new.get('lift',0))<1e-6 and a['outside_m2']<1e-7
        sx,sy,z=base[A]['centre']
        wx,wy=[max(0,min(a['max'][i],base[A]['max'][i])-max(a['min'][i],base[A]['min'][i]))for i in (0,1)]
        if 'lift'in new:assert abs(wx*wy-w*d)<1e-7 and abs(a['min'][2]-base[A]['max'][2])<1e-7
        obs.append(dict(id=k,centre=a['centre'],size=a['size'],support_m2=wx*wy if 'lift'in new else w*d,
                        dx=cx-sx,dy=cy-sy,facing_span=wy,gap=max(base[A]['min'][0]-a['max'][0],a['min'][0]-base[A]['max'][0])))
    return dict(extras=obs,targets={k:dict(name=data[k]['name'],delta=old.delta(data[k]['centre'],base[k]['centre'])) for k in (A,B)})
def adjudicate(n,v):
    o=v['extras'];d=v['targets'];a=d[A];b=d[B]
    if n in (1,2):
        return [a,b][n-1]['delta']==[.4,0,0] and [b,a][n-1]['delta']==[0,0,0]
    if n in (3,7,8):
        return len(o)==1 and old.close(o[0]['size'],[.6,.5,.8])
    if n in (4,12):
        return b['name']=='South01' and (b['delta']==[0,0,0] or n==12 and b['delta']==[0,-.65,0])
    p,=o
    if n in (5,6,11):
        return p['dx']>0 and abs(p['dy'])<1e-6 and abs(p['gap']-.8)<1e-6 and p['facing_span']>0
    return abs(p['dx'])<1e-6 and abs(p['dy'])<1e-6 and abs(p['support_m2']-.06)<1e-6
def prepare():
    ready()
    write(PAIR/'plan.json',dict(new=SPECS,recipes=MORE,source=digest((HERE/'fixtures.py').read_bytes()),seed=1701))
    base,z=card(BASE,BASE/'base.ifc')
    cards={}
    for name,p in ((f.stem,f)for f in (BASE/'record').glob('*.json') if f.stem!='base'):
        file=BASE/read(p)['file']
        cards[name]=card(file.parent,file)
    jobs=read(BASE/'inputs.json')['jobs'];truth=read(BASE/'truth.json')
    for s in jobs:
        for v in s['variants']:
            assert digest((PAIR/v['filename']).read_bytes())==v['sha256']
    rng=random.Random(1701)
    for n,(request,sel,a,b,tag) in enumerate(SPECS,1):
        key='J'+str(n);names=[a,b];rng.shuffle(names)
        variants=[];labels=[]
        for name in names:
            if name not in cards:cards[name]=newer(name,z)
            f,r=cards[name]
            values=verify(name,z,r)
            passed=adjudicate(n,values)
            assert passed==(name==a)
            labels.append(dict(sha256=f['sha256'],measured=values,passed=passed,probe_id=r['job_id']))
            variants.append(f)
        truth[key]=dict(defect=tag,positive=names.index(a),negative=names.index(b),observations=labels)
        jobs.append(dict(**base,key=key,request=request,selected_ids=sel,revision=jobs[0]['revision'],variants=variants))
        print(key,tag,flush=True)
    write(PAIR/'inputs.json',dict(jobs=jobs));write(PAIR/'truth.json',truth)
    write(PAIR/'sealed.json',{p.relative_to(PAIR).as_posix():digest(p.read_bytes())for p in sorted(PAIR.rglob('*'))
         if p.is_file() and p!=PAIR/'sealed.json'})
if __name__=='__main__':prepare()
