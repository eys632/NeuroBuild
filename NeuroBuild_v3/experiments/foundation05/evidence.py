"""Create an allowlisted local-only archive and verify every member. No Git or network writes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from subprocess import check_output
import sys
from zipfile import ZipFile, ZIP_DEFLATED

from core import ROOT, LAB, HERE, read

REPORT='docs/foundations/05_step_composition.md'


def paths(screen):
    for k in read(LAB/'batch/frozen.json')['sources']:
        yield (HERE/k).resolve()
    tracked=check_output(['git','ls-files','--','experiments/foundation05',REPORT],cwd=ROOT).decode()
    assert REPORT in tracked.splitlines()
    for s in tracked.splitlines():
        path=ROOT/s
        assert path.suffix in {'.md','.py','.mjs','.css','.ps1'}
        yield path
    for group in ['batch','primary','replay','cal01','schema00','schema01','schema02','pilot01','pilot02','baseline']:
        base=LAB/group
        assert base.parent==LAB and base.is_dir() and not base.is_symlink()
        for d,dirs,files in os.walk(base):
            dirs[:]=[v for v in dirs if v!='private']
            for name in files:
                p=Path(d)/name
                assert p.suffix in {'.brep','.json','.csv','.py'},p
                yield p
    yield LAB/'view.json'
    yield LAB/'review/index.html'
    yield LAB/'audit.json'
    yield LAB/'unit-tests.txt'
    assert (LAB/screen/'result.json').is_file()
    yield LAB/screen/'result.json'
    yield from (LAB/screen).glob('*.png')
    for name in ['commands.txt','backend.py','verify.py','summary.py','frontend.json','frontend.log',
                 'summary.json','postcheck.json','checked.json','suite.log']:
        yield LAB/'regression'/name


def verify(file):
    with ZipFile(file) as z:
        index=json.loads(z.read('SHA256.json'))
        assert z.testzip() is None
        assert len(set(z.namelist()))==len(z.namelist())==len(index['files'])+1
        for name,h in index['files'].items():
            assert sha256(z.read(name)).hexdigest()==h,name
        print(len(z.namelist()),'entries verified')
    digest=sha256(file.read_bytes()).hexdigest()
    print(file.stat().st_size,'bytes',digest)
    return digest


def archive(screen):
    assert screen.startswith('viewer-check-')
    assert screen==Path(screen).name
    target=LAB/'output/NeuroBuild_foundation05.zip'
    target.parent.mkdir(exist_ok=True)
    index=dict(source=check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),
               report=REPORT,viewer='runtime/foundations/05/review/index.html',files={})
    with ZipFile(target,'x',compression=ZIP_DEFLATED,compresslevel=4) as z:
        for p in sorted(set(paths(screen))):
            assert p.is_file() and p.resolve()==p and p.is_relative_to(ROOT)
            assert not p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            name=p.relative_to(ROOT).as_posix()
            assert 'chrome-profile' not in name and 'private/' not in name
            raw=p.read_bytes()
            index['files'][name]=sha256(raw).hexdigest()
            z.writestr(name,raw)
        z.writestr('SHA256.json',json.dumps(index,indent=2).encode())
    h=verify(target)
    with target.with_suffix('.zip.sha256').open('x',encoding='ascii') as f:
        f.write(h+'  '+target.name+'\n')


if __name__=='__main__':
    if sys.argv[1]=='verify':
        path=Path(sys.argv[2])
        assert verify(path)==path.with_suffix('.zip.sha256').read_text('ascii').split()[0]
    else:
        archive(*sys.argv[1:])
