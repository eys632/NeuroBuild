"""Read-only records and evidence verification. Store outputs strictly under LAB."""
from .protocol import *
import contextlib,sqlite3,subprocess,zipfile,socket,argparse

def sha(p):
    return digest(p.read_bytes())

def git(*a):
    return subprocess.check_output(['git','--no-optional-locks',*a],cwd=ROOT).decode().strip()

def inspect():
    d={}
    for name in read(OLD/'after.json')['dbs']:
        path=ROOT/name
        with contextlib.closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('pragma query_only=ON')
            db.execute('begin')
            assert db.execute('pragma integrity_check').fetchone()==('ok',)
            d[name]={}
            for t, in db.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'"):
                import hashlib
                h=hashlib.sha256()
                for row in db.execute('select * from "'+t.replace('"','""')+'"'):h.update(hashlib.sha256(repr(row).encode()).digest())
                d[name][t]=h.hexdigest()
    old={}
    for i in (11,12,13,14,15,16,17):
        p=OLD.parent/f'experiment{i}-evidence.zip'
        h=sha(p)
        assert h==next(p.parent.glob(f'experiment{i}-evidence*.sha256')).read_text().split()[0].lower()
        with zipfile.ZipFile(p) as z:assert z.testzip() is None
        old[p.name]=h
        index=p.parent/f'experiment{i}'/'evidence-sha256.json'
        if index.is_file():
            for k,v in read(index).items():
                assert sha((ROOT if i==12 else index.parent)/k)==v,k
            old[index.parent.name]=[sha(index),len(read(index))]
    pub=read(ROOT/'runtime/github-v3-export-828be218/publish-manifest.json')
    assert [p['snapshot'][:7] for p in pub]==['e6c7bbe','cade95d','6f95ae2','98b464e','c023be0','9edf579','f734517','828be21'] and pub[-1]['commit'].startswith('dd848066')
    for p in pub:assert git('rev-parse',p['snapshot']+'^{tree}')==p['subtree']
    assert sha(OLD/'frozen.json')==(OLD/'frozen.sha256').read_text()
    assert all(sha(ROOT/k)==v for k,v in read(OLD/'frozen.json')['sources'].items())
    remote=ROOT/'runtime/github-v3-export-828be218/remote-check.git'
    for row in pub:
        assert git('--git-dir='+str(remote),'rev-parse',row['commit']+':NeuroBuild_v3')==row['subtree']
    for k,v in read(OLD/'sealed.json')['jobs'].items():assert sha(OLD/k)==v
    for k,v in read(OLD/'sealed.json')['artifacts'].items():assert sha(OLD/k)==v
    files=['docs/autonomous/generalization.zip','test.ipynb','runtime/autonomous/isolation.json','runtime/sandbox/vm-id.txt']
    for s in ('runtime/autonomous/studio','runtime/autonomous/studio-review','runtime/autonomous/studio-general','runtime/projects','runtime/ifc'):
        files.extend(p.relative_to(ROOT).as_posix() for p in (ROOT/s).rglob('*.ifc'))
    ports={}
    for n in [8081,8082,8083,11434]:
        with socket.socket() as c:
            c.settimeout(.35)
            ports[str(n)]=c.connect_ex(('127.0.0.1',n))==0
    return dict(dbs=d,evidence=old,user_files={k:sha(ROOT/k) for k in files},github=pub,ports=ports,
                model=identity().identity,options=core.OPTIONS,limits=core.LIMITS,vm=ready(True),
                head=git('rev-parse','HEAD'),status=git('status','--short'),now=utc())

def main(step):
    LAB.mkdir(exist_ok=True,parents=True)
    if step=='isolate':
        from scripts.agent.autonomous import isolate
        assert (LAB/'before.json').is_file() and not (LAB/'isolation.json').exists()
        isolate()
        evidence=read(LAB/'isolation.json')
        write(LAB/'phase1.json',read(vm.SANDBOX_ROOT/evidence['file']))
        print(ready())
        return
    x=inspect()
    if step=='before':
        assert x['head']==x['github'][-1]['snapshot']
        for name in ['base.ifc','inputs.json']:
            with (LAB/name).open('xb') as f:f.write((OLD/name).read_bytes())
        assert sha(LAB/'base.ifc')==read(LAB/'inputs.json')['sha256']
    write(LAB/(step+'.json'),x)
    print(x['evidence'],x['ports'],len(x['dbs']),sum(map(len,x['dbs'].values())))
    if step=='after':
        a=read(LAB/'before.json')
        print('differences',[k for k in a if x[k]!=a[k]])
        for k in ('dbs','evidence','user_files','github','model','options','limits','ports'):assert x[k]==a[k],k
        assert all(x['vm'][k]==v for k,v in a['vm'].items()if k!='checked_at')
        ready()

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['before','isolate','after'])
    main(p.parse_args().mode)
