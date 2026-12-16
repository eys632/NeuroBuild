"""Content pins for the unique, never-reserved recovery plan."""
import json
from pathlib import Path

from paths_r import HERE, ROOT, ORIGINAL, LAB, RUN, LIVE
from origin_r import BASE, SEAL, ZIP, GRADE, verified_original
from plan_r import CUMULATIVE, LIMITS, FINGERPRINT, from_original
from ledger_r import directory, save
from stage10 import encode, require, sha, source
from run13 import git, environment

FROZEN = RUN/'frozen'
RULES = '705d462a15e382e773be0f358c1895829a1c8fc929dde815f4df21c095fc0f0c'


def guard_namespace():
    """Only inspect study 13 namespaces and the names of sibling folders."""
    for folder in (ROOT/'runtime', LAB.parent, ORIGINAL.parent, LAB, RUN):
        require(folder.resolve(strict=True)==folder, 'redirected study folder')
    allowed = {ORIGINAL.parent, ORIGINAL, LAB, RUN}
    for parent in (ROOT/'runtime', LAB.parent, ORIGINAL.parent, LAB):
        for p in parent.iterdir():
            if p.name.lower().startswith(('s13-', 'foundation13', '13_', '13-', '13b')):
                require(p in allowed, 'unexpected study 13 namespace')
    require({p.name for p in ORIGINAL.parent.iterdir()}=={ORIGINAL.name,'HANDOFF.md'}, 'original sibling')
    for parent in (LAB, RUN):
        require(not any(p.name in {'journal','anchor','dispatch.json','proofs.json','gate.json',
                                   'begin.json','events.jsonl','returned.json','interrupted.json'}
                        or p.name=='live' and p!=LIVE for p in parent.iterdir()), 'unexpected dispatch evidence')


def pins(commit):
    require(git('merge-base',BASE,commit).decode().strip()==BASE, 'wrong branch base')
    require(not git('diff','--name-only',BASE,'--','experiments/foundation13'), 'original source change')
    files = {}
    for p in sorted(HERE.iterdir()):
        if p.suffix not in ('.md','.py'):
            continue
        raw = source(p)
        require(git('show', commit+':'+str(p.relative_to(ROOT.parent)))==raw, 'uncommitted recovery code')
        files[p.name] = sha(raw)
    require(files['protocol.md']==RULES, 'rules changed')
    return files


def inputs():
    guard_namespace()
    plan,bundle,records,old = verified_original()
    follow = from_original(plan)
    require(len(records)==95 and list(records)==list(plan)[2:97], 'closed journal drift')
    return follow, dict(original=ORIGINAL.name, base=BASE, seal=SEAL, archive=ZIP, grade=GRADE,
                        used=dict(preloads=1,pilots=1,trials=95,posts=97,generations=96),
                        continuation=RUN.name, budget=LIMITS, cumulative=CUMULATIVE,
                        fingerprint=FINGERPRINT, order=list(follow),
                        hashes={k:sha(v) for k,v in follow.items()})


def check_environment():
    expected = json.loads(source(ORIGINAL/'frozen/freeze.json'))['environment']
    current = environment()
    require(current==expected, 'environment changed since p01')
    return sha(encode(current))


def prepare():
    require(not any(p.exists() or p.is_symlink() for p in (LIVE,FROZEN,RUN/'seal.sha256')),
            'prepared or attempted recovery')
    plan,doc = inputs()
    commit = git('rev-parse','HEAD').decode().strip()
    doc.update(commit=commit, code=pins(commit), environment_sha=check_environment())
    directory(FROZEN,True)
    for j, packet in enumerate(plan.values()):
        save(FROZEN/f'{j:03d}.json',packet)
    seal = save(FROZEN/'manifest.json', encode(doc))
    save(RUN/'seal.sha256',(seal+'\n').encode())
    return seal


def read_seal(*, start=False):
    manifest = source(FROZEN/'manifest.json')
    seal = sha(manifest)
    require(source(RUN/'seal.sha256')==(seal+'\n').encode(), 'bad recovery seal')
    plan,doc = inputs()
    saved = json.loads(manifest)
    commit = saved['commit']
    expected = json.loads(source(ORIGINAL/'frozen/freeze.json'))['environment']
    doc.update(commit=commit,code=pins(commit),environment_sha=sha(encode(expected)))
    require(encode(doc)==manifest and git('merge-base',commit,'HEAD').decode().strip()==commit,
            'recovery relationship changed')
    require({p.name for p in directory(FROZEN).iterdir()}==
            {'manifest.json',*(f'{j:03d}.json' for j in range(len(plan)))}, 'packet inventory')
    for j, packet in enumerate(plan.values()):
        require(source(FROZEN/f'{j:03d}.json')==packet, 'different wire packet')
    if start:
        require(not LIVE.exists() and not LIVE.is_symlink(), 'already attempted')
        require(check_environment()==saved['environment_sha'], 'execution environment drift')
    return seal,plan
