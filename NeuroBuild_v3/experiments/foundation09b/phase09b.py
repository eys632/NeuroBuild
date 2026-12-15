"""Study 9b. Verify fixed input, assemble only additional B answers and grade from the ledger."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import importlib.util
import os
from pathlib import Path
import sys

from offline09b import (HERE, LAB, RUN, DIGEST, ORIGINAL, encode, parse, read, require,
                       sha, receipt, public_fields, render, evaluate)
from verify09b import PHASE, BUDGET_SHA, source_check

STUDY = HERE.parent/'foundation09'
PARENT = LAB/'09b'/PHASE
ROOT = PARENT/'phase2'
BASE = LAB/'09'
MANIFEST = 'f3cbec1ba2c9e0289afa6ce5764cd8241de9c03ec24c30fb7c380c0664929896'
VERIFIED = '9770dcbeb34be4085aa776ed57a7025a4980fe92158c6adadf75653e7892995a'
KST = timezone(timedelta(hours=9))
sys.path.insert(0, str(STUDY))


def stamp():
    return datetime.now(KST).isoformat(timespec='milliseconds')


def private(name):
    """Isolate root/plan settings. Never import user or model supplied code."""
    require(name in ('collector09','live09','contract09'), 'unknown adapter')
    spec = importlib.util.spec_from_file_location('study09b_'+name, STUDY/(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def folder(path):
    require(path.is_relative_to(ROOT) and path.resolve()==path, 'output scope')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(path.stat().st_uid==os.getuid(), 'unexpected owner')
    return path


def publish(path, raw):
    from linux09 import _publish
    require(path.parent.is_relative_to(ROOT) and path.resolve()==path, 'record scope')
    if path.exists():
        require(read(path)==raw, 'record changed '+path.name)
    else:
        _publish(path,raw)


def save(path, obj):
    publish(path,encode(obj))


@contextmanager
def exclusive():
    os.umask(0o077)
    fd = os.open(folder(ROOT),os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def inputs():
    """Verify the prior checksums, without regenerating the completed phase 1 analysis."""
    manifest = read(PARENT/'files.sha256',MANIFEST)
    for line in manifest.decode().splitlines():
        digest, path = line.split('  ',1)
        read(HERE.parents[1]/path,digest)
    require(source_check(BASE)==parse(read(PARENT/'verification.json',VERIFIED))['source'], 'prior evidence')
    plan = parse(read(PARENT/'offline/budget.json', BUDGET_SHA))
    frozen = parse(read(BASE/'freeze/prepared.json', ORIGINAL))
    for path,digest in frozen['source'].items():
        read(HERE.parents[1]/path,digest)
    require(plan['digest']==DIGEST and frozen['id']==RUN, 'run id or model')
    import collector09
    old = BASE/'runs'/RUN/'collector'
    slots = parse(read(old/'checkpoint.json'))['data']['slots']
    targets = plan['targets']
    require(len(targets)==plan['bg_limit']==21 and len(set(t['key'] for t in targets))==21, 'budget')
    accepted = {}
    previous = 0
    for t in targets:
        n = t['slot']
        br,bg = slots[n-2:n]
        require(previous<n and br['key']==t['br_key'] and bg['key']==t['key'] and
                bg['state']=='skipped' and br['state']=='received' and br['receipt']==t['br_receipt_sha']
                and br['request']==t['br_request_sha'], 'transaction dependency')
        previous = n
        req = parse(read(old/f'{n-2:03}.request.json',br['request']))
        text, response = receipt(read(old/f'{n-2:03}.receipt'),br)
        source,inputs,outputs = public_fields(req,t['seed'],frozen['messages']['systems']['BR'])
        require(sha(text.encode())==t['first_sha'] and response==t['response_sha'] and
                sha(source.encode())==t['public_sha'], 'first answer changed')
        rule = evaluate(source,inputs,outputs,text)
        raw = read(PARENT/'offline/packets'/t['file'], t['sha256'])
        packet = parse(raw)
        system = packet['messages'][0]['content']
        require(rule['decision']=='new' and all(x['status']=='admit' for x in rule['extras']) and
                sha(system.encode())==plan['system_sha']==frozen['messages']['systems']['CG']
                and render(req,system,rule['dims'])==raw==collector09._validate(packet)
                and len(raw)==t['size'], 'packet or vocabulary drift')
        accepted[t['key']] = dict(first=text,rule=rule,packet=packet)
    return frozen, accepted


def ledger(frozen, accepted):
    module = private('collector09')
    module._RUNS = PARENT.relative_to(HERE.parents[1]).parts
    module._BUDGET = len(accepted)
    fingerprints = dict(frozen['fingerprints'], budget=BUDGET_SHA, baseline=ORIGINAL, phase=PHASE)
    return module, (ROOT.name, fingerprints, list(accepted))


def assemble(first, rule, task, geometry):
    # Instance confined to one BR answer. No vocabulary union across the 21 records.
    contract = private('contract09')
    require(rule['decision']=='new' and all(x['status']=='admit' for x in rule['extras']), 'admission')
    contract.WORDS = list(contract.WORDS) + [x['token'] for x in rule['extras']]
    info = contract.assemble('B',task,dict(stage='ok',text=first),geometry)
    require(info['dims']==rule['dims'], 'definition changed in assembly')
    return info


def documents(frozen, accepted):
    from aids09 import PAIR, TASKS
    mod, args = ledger(frozen,accepted)
    items, answers, calls = [], {}, []
    with mod.Collector(*args) as data:
        require(data.summary()['remaining']==0,'incomplete collection')
        for key, source in accepted.items():
            require(data.request(key)==encode(source['packet']), 'ledger packet')
            geom = data.result(key)
            head, role = key.rsplit('-',1)
            block, = (b for b in frozen['messages']['plan'] if b['key']==head)
            side = role[-1]
            case = PAIR[block['group']][int(side=='b')]
            task = TASKS[case]
            require(task==frozen['tasks']['public'][case], 'task changed')
            info = assemble(source['first'],source['rule'],task,geom)
            label = head+'-B'+side
            submission = dict(case=case,arm='B',side=side,key=label,r_key=head+'-BR'+side,
                              g_key=key,submitted=info)
            items.append((block,submission))
            answers[label] = dict(first=source['first'],geometry=geom['text'],dims=info['dims'],stage=geom['stage'])
            calls.append({k:v for k,v in geom.items() if k!='text'})
    save(ROOT/'answers.json',answers)
    save(ROOT/'calls.json',calls)
    return items


def grade(phase):
    from cad09b import run
    require(phase in ('primary','replay'), 'phase')
    require((ROOT/'service/stopped.json').is_file(), 'GPU service stop record required')
    items = documents(*inputs())
    print(stamp(),phase,len(items),'compiled',sum(item['submitted']['doc'] is not None for _,item in items),flush=True)
    summary = run(ROOT,phase,items)
    print(stamp(),phase,summary['stable'],len(summary['rows']),flush=True)
    return summary
