"""Create local, exclusive, content-checked review and evidence archives. No operational DB or runner store."""
import sys,zipfile,json,re
from .protocol import HERE,ROOT,LAB,read,write,digest
from .recount import recount
from .study import sha
REPORT=ROOT/'docs/autonomous/generalization/16_delivery_reachability.md'
REVIEW=LAB/'review'

def put(target,raw):
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        assert target.read_bytes()==raw,str(target)
    else:
        with target.open('xb') as f:f.write(raw)

def checks():
    for k in ('dbs','evidence','ports','github','model','options','limits','user_files'):
        assert read(LAB/'before.json')[k]==read(LAB/'after.json')[k],k
    for name in ('frozen.json','comparison/frozen.json','dialogue/frozen.json'):
        path=LAB/name
        assert sha(path)==path.with_suffix('.sha256').read_text().strip()
    frozen=read(LAB/'frozen.json')
    lock=read(LAB/'sealed.json')
    assert sha(LAB/'frozen.json')==lock['freeze']
    for path,value in frozen['sources'].items():assert sha(ROOT/path)==value
    for path,value in {**lock['jobs'],**lock['artifacts']}.items():assert sha(LAB/path)==value
    assert len(frozen['order'])==58
    for name in ('backend','reg-new','reg-prior','reg-old'):
        assert b'OK' in (LAB/(name+'.log')).read_bytes()[-390:]
    assert read(LAB/'phase1.json')['allPassed'] and (LAB/'viewer/check.json').exists()
    return dict(report=sha(REPORT),screen=sha(LAB/'viewer/index.html'),source=sha(LAB/'frozen.json'),
           launch=sha(LAB/'sealed.json'),metrics=sha(LAB/'summary/metrics.json'),after=sha(LAB/'after.json'),
           preserved=True,tracking=sha(LAB/'comparison/paired.json'))

def prepare():
    write(LAB/'integrity-check.json',checks())
    for p in sorted(HERE.rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts:continue
        assert p.suffix in ('.js','.py','.md','.css','.html','.mjs')
        put(LAB/'research-source'/p.relative_to(HERE),p.read_bytes())
    items=[REPORT,LAB/'viewer/index.html',LAB/'viewer/check.json',HERE/'recount.py',LAB/'integrity-check.json',
           LAB/'comparison/paired.json',LAB/'comparison/paired.csv',LAB/'comparison/compatible.json',
           LAB/'forensic/audit.json',LAB/'forensic/pre.csv',HERE/'forensic.md',HERE/'fixtures.md',HERE/'evaluation.md',
           HERE/'criteria.md',HERE/'transfer.md',HERE/'phrasing.md',HERE/'README.md']
    for k in ('jobs.json','jobs.csv','trace.csv','pairs.csv','metrics.json','authority.csv',
              'authority-metrics.json','costs.csv','pre_design.csv','funnel.csv'):
        items.append(LAB/'summary'/k)
    for p in items:put(REVIEW/p.name,p.read_bytes())
    for name in ('phrasing','dialogue'):put(REVIEW/(name+'.json'),(LAB/name/'summary.json').read_bytes())
    write(REVIEW/'recount.json',recount(REVIEW))
    write(REVIEW/'manifest.json',{p.name:sha(p)for p in sorted(REVIEW.iterdir())if p.name!='manifest.json'})
    assert read(REVIEW/'recount.json')==recount(REVIEW)

def include(p):
    r=p.relative_to(LAB)
    if r.parts[0] in ('build','regression','viewer-test') or '__pycache__' in r.parts:return False
    if r.name=='evidence-sha256.json' or r.name.startswith('archive-check'):return False
    if r.name.endswith(('.sqlite3','.sqlite3-shm','.sqlite3-wal','.sqlite3-journal','.db')):return False
    return p.suffix.lower() in ('.json','.csv','.ifc','.log','.html','.py','.md','.png','.mjs','.js','.css','.sha256')

def pack():
    assert read(LAB/'integrity-check.json')==checks()
    paths=sorted(p for p in LAB.rglob('*') if p.is_file() and include(p))
    for p in paths:
        assert p.resolve().is_relative_to(LAB.resolve()) and not p.is_symlink()
        assert not re.search(rb'(-----' rb'BEGIN [^\n]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|sk-proj-[A-Za-z0-9_-]{40,})',p.read_bytes()),p
    manifest=LAB/'evidence-sha256.json'
    write(manifest,{p.relative_to(LAB).as_posix():sha(p)for p in paths})
    for suffix,files in [('review',sorted(REVIEW.iterdir())),('evidence',paths+[manifest])]:
        path=LAB.parent/('experiment16-'+suffix+'.zip')
        if not path.exists():
            with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED,compresslevel=5) as f:
                for p in files:f.write(p,p.relative_to(LAB).as_posix())
        with zipfile.ZipFile(path,'r') as f:
            assert f.testzip() is None and len(f.namelist())==len(files)
            for p in files:assert digest(f.read(p.relative_to(LAB).as_posix()))==sha(p)
        checksum=sha(path)
        put(path.with_suffix('.sha256'),(checksum+'  '+path.name+'\n').encode('ascii'))
        print(path.name,len(files),path.stat().st_size,checksum)
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    {'prepare':prepare,'pack':pack}[sys.argv[1]]()
