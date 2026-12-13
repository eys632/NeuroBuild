"""Study 18 local-only review and evidence bundles. Never package operational files or browser profiles."""
from pathlib import Path
import re,sys,zipfile,json,subprocess
from .protocol import LAB,OLD,HERE,ROOT,digest,read,write
from .recount import recount,load

REPORT=ROOT/'docs/autonomous/generalization/18_object_relations_and_placement.md'
REVIEW=LAB/'review'


def sha(path):return digest(path.read_bytes())


def put(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        assert path.read_bytes()==raw,path
    else:
        with path.open('xb') as f:f.write(raw)


def verify_rows():
    for k in ('dbs','evidence','ports','github','model','options','limits','user_files'):
        assert read(LAB/'before.json')[k]==read(LAB/'after.json')[k],k
    for name in ('frozen.json','comparison/frozen.json','repair/frozen.json','transfer/frozen.json'):
        p=LAB/name
        assert sha(p)==p.with_suffix('.sha256').read_text().strip()
    frozen=read(LAB/'frozen.json')
    assert len(frozen['order'])==141
    lock=read(LAB/'sealed.json')
    assert sha(LAB/'frozen.json')==lock['freeze']
    for p,v in frozen['sources'].items():assert sha(ROOT/p)==v,p
    assert all(sha(ROOT/p)==v for p,v in read(LAB/'transfer/frozen.json')['files'].items())
    assert all(sha(LAB/'contrast'/p)==v for p,v in read(LAB/'contrast/sealed.json')['files'].items())
    assert all(sha(LAB/'authority'/p)==v for p,v in read(LAB/'authority/seal.json')['files'].items())
    for p,v in {**lock['jobs'],**lock['shared'],**lock['artifacts']}.items():assert sha(LAB/p)==v,p
    for path,field in [('policy.json','sources'),('comparison/frozen.json','files'),('repair/frozen.json','code')]:
        for p,v in read(LAB/path)[field].items():assert sha(ROOT/p)==v,p
    controls=read(LAB/'comparison/sealed.json')
    assert controls['interpretations']==sha(LAB/'comparison/interpretations.json')
    for field in (controls['reviews'],read(LAB/'comparison/interpretations.json')):
        for p,v in field.items():assert sha(LAB/'comparison'/p)==v,p
    for name in ('frozen','sealed'):
        for p,v in read(LAB/'repair'/f'{name}.json')['files'].items():assert sha(LAB/'repair'/p)==v,p
    assert read(LAB/'phase1.json')['allPassed']
    assert b'built in' in (LAB/'frontend.log').read_bytes()
    assert read(LAB/'originals.json')['missing_artifacts']==0
    data=load(REVIEW/'index.html')
    counts=read(LAB/'summary/counts.json')
    assert recount(data)==counts==recount(read(LAB/'summary/data.json'))
    assert data['recount']==(HERE/'recount.py').read_text('utf8')
    assert sha(REVIEW/'index.html')==read(REVIEW/'manifest.json')['sha256']
    assert (REVIEW/'check.json').is_file()
    return dict(order=len(frozen['order']),sealed=sha(LAB/'sealed.json'),
        policy=sha(LAB/'policy.json'),comparison=sha(LAB/'comparison/sealed.json'),
        repair=sha(LAB/'repair/sealed.json'),authority=sha(LAB/'authority/seal.json'),
        html=sha(REVIEW/'index.html'),counts=sha(LAB/'summary/counts.json'))


def prepare():
    write(LAB/'integrity-check.json',verify_rows())
    for path in [REPORT,HERE/'recount.py',LAB/'summary/counts.json',*sorted(HERE.glob('*.md'))]:
        put(REVIEW/path.name,path.read_bytes())
    for file in sorted(HERE.iterdir()):
        if file.suffix in ('.md','.py','.js','.mjs','.html'):
            put(LAB/'reproduction'/file.name,file.read_bytes())
    for name in ('pairs','measurements'):
        folder=OLD/name
        for path in sorted(folder.rglob('*')):
            if path.is_file() and path.suffix in ('.json','.ifc','.sha256'):
                assert path.resolve().is_relative_to(folder.resolve())
                put(LAB/'antecedents'/name/path.relative_to(folder),path.read_bytes())


def include(p):
    r=p.relative_to(LAB)
    if any(x.startswith(('preview17-','dom-','__pycache__')) for x in r.parts):return False
    if r.parts[0]=='build' or p.name.startswith(('package-','archive-check')):return False
    if p.name=='evidence-sha256.json':return False
    if p.name=='events.sqlite3':return r.parts[0] in ('jobs','shared','comparison','repair')
    return p.suffix.lower() in ('.json','.csv','.ifc','.log','.html','.py','.md','.png','.mjs','.js','.css','.sha256')


def pack():
    assert read(LAB/'integrity-check.json')==verify_rows()
    paths=sorted(p for p in LAB.rglob('*') if p.is_file() and include(p))
    for p in paths:
        assert p.resolve().is_relative_to(LAB.resolve()) and not p.is_symlink()
        assert not re.search(rb'(-----' rb'BEGIN [^\n]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|sk-proj-[A-Za-z0-9_-]{40,})',p.read_bytes()),p
    manifest=LAB/'evidence-sha256.json'
    write(manifest,{p.relative_to(LAB).as_posix():sha(p)for p in paths})
    small=[REVIEW/n for n in ('index.html','recount.py','counts.json',REPORT.name,'README.md','check.json','manifest.json')]
    small.extend(REVIEW/p.name for p in sorted(HERE.glob('*.md')) if p.name!='README.md')
    for suffix,files in [('review',small),('evidence',paths+[manifest])]:
        target=LAB.parent/('experiment18-'+suffix+'.zip')
        if not target.exists():
            with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
                for p in files:z.write(p,p.relative_to(LAB).as_posix())
        with zipfile.ZipFile(target,'r') as z:
            assert z.testzip() is None and len(z.namelist())==len(files)
            for p in files:assert digest(z.read(p.relative_to(LAB).as_posix()))==sha(p)
            if suffix=='review':
                folder=LAB.parent/'experiment18-review-check'
                for p in files:put(folder/p.name,z.read(p.relative_to(LAB).as_posix()))
                result=subprocess.check_output([sys.executable,'-I','-B',str(folder/'recount.py'),str(folder/'index.html')])
                assert json.loads(result)==read(folder/'counts.json')
        checksum=sha(target)
        put(target.with_suffix('.sha256'),(checksum+'  '+target.name+'\n').encode('ascii'))
        print(target.name,len(files),target.stat().st_size,checksum)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    {'prepare':prepare,'pack':pack}[sys.argv[1]]()
