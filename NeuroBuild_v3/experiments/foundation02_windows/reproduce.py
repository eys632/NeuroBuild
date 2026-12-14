"""Read-only checks by default. --replay creates an isolated new lab, never replaces the original."""
from pathlib import Path
import os, json, sys, subprocess, datetime, shutil
import run as harness


def check():
    lab=harness.LAB
    stamp=(harness.ROOT/'docs/foundations/02_independent.md').read_text('utf8')
    files=[lab/'view.json',lab/'summary/measurements.csv',lab/'review/index.html']
    files.extend(lab.glob('recheck-20*/rechecked.json'))
    manifests=[*lab.glob('*-20*/manifest.json'),*lab.glob('native/*/hashes.json')]
    assert len(files)==4 and len(manifests)==7
    count=0
    for fp in files+manifests:
        assert harness.digest(fp) in stamp, fp
    for manifest in manifests:
        for path,expected in json.loads(manifest.read_bytes()).items():
            actual=(manifest.parent/path).resolve()
            assert actual.is_relative_to(lab) and harness.digest(actual)==expected,actual
            count+=1
    print('verified',len(files+manifests),'frozen digests and',count,'manifest entries')


def compare(stamp):
    """Check a completed replay against the independent run, excluding timing data."""
    check()
    root = harness.LAB
    runs = (root/'replays').resolve()
    run = (runs/stamp).resolve(strict=True)
    if run.parent != runs:
        raise ValueError('Expected one replay folder name')
    fresh = run/'runtime/foundations/02'

    def one(folder, pattern):
        path, = folder.glob(pattern)
        return path

    def settings(row):
        return {k:v for k,v in row['config'].items() if k != 'launch_ns'}

    results = {}
    for batch in ['negative','main','ablate','transfer','extra']:
        files = [one(folder,batch+'-20*/all.json') for folder in (root,fresh)]
        old,new = (json.loads(f.read_bytes()) for f in files)
        assert old.keys() == new.keys(), batch
        saved = 0
        for name, original in old.items():
            replica = new[name]
            assert settings(original) == settings(replica), name
            for key in ('passed','saved','valid','sha256','tests'):
                assert original.get(key) == replica.get(key), (name,key)
            if original['saved']:
                saved += 1
                filename = 'final.obj' if original['config']['arm']=='D' else 'final.brep'
                for file in files:
                    assert harness.digest(file.parent/name/filename) == original['sha256'], name
        results[batch] = dict(matched=len(old),same_geometry_sha256=saved,
                              records=[harness.digest(f) for f in files])
    rechecks = [one(folder,'recheck-20*/rechecked.json') for folder in (root,fresh)]
    assert rechecks[0].read_bytes() == rechecks[1].read_bytes(), 'recheck differs'
    print(json.dumps(dict(replay=run.name,batches=results,
                          same_recheck_sha256=harness.digest(rechecks[0])),indent=2))


def replay():
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    clone=harness.LAB/'replays'/stamp
    here=clone/'experiments/foundation02'
    here.mkdir(parents=True)
    print(clone,flush=True)
    for path in harness.HERE.iterdir():
        if path.suffix in ('.py','.json','.md'):
            shutil.copyfile(path,here/path.name)
    python=harness.BIN.resolve(strict=True)
    assert python.is_relative_to(harness.ROOT/'.tools')
    lab=clone/'runtime/foundations/02'
    command="import run,sys;from pathlib import Path;run.BIN=Path(sys.argv[1]);run.run(sys.argv[2],[])"
    for batch in ['negative','main','ablate','transfer']:
        subprocess.run([sys.executable,'-B','-c',command,str(python),batch],cwd=here,check=True)
    for task in ['extra.py','recheck_all.py']:
        private=lab/('private-'+task[:-3])
        private.mkdir()
        env=dict(os.environ,PATH=str(python.parent)+os.pathsep+os.environ['PATH'])
        for key in ['TEMP','TMP','APPDATA','LOCALAPPDATA','FREECAD_USER_HOME']:
            env[key]=str(private)
        subprocess.run([str(python),'-B','-I','-c',harness.BOOT,str(here/task)],cwd=private,check=True,env=env)
    subprocess.run([sys.executable,'-B',str(here/'review.py')],cwd=clone,check=True)
    node=harness.ROOT/'.tools/node-v22.21.1-win-x64/node.exe'
    for script in ['viewer.mjs','view_check.mjs']:
        subprocess.run([str(node),str(harness.HERE/script),str(lab/'view.json')],cwd=harness.ROOT,check=True)
    with (clone/'summary.md').open('xb') as f:
        f.write(('# Replay '+stamp+' | Recomputed after freeze. Original template follows.\n\n').encode())
        f.flush()
        subprocess.run([sys.executable,'-X','utf8','-B',str(here/'results.py')],cwd=clone,check=True,stdout=f)
    print('Replay output only. Dates, timings, hashes and observations belong to this reproduction.',clone)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Use the interpreter without optimization')
    if sys.argv[1:]==['--replay']:
        replay()
    elif len(sys.argv)==3 and sys.argv[1]=='--compare':
        compare(sys.argv[2])
    elif len(sys.argv)==1:
        check()
    else:
        raise SystemExit('Use no arguments to check digests, --replay to run, or --compare FOLDER.')
