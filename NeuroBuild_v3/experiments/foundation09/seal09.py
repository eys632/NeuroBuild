"""Offline seal and verification. Does not create a main-study ledger or start a service."""
import hashlib
import json
from pathlib import Path
import platform
import re
import sys

import audit08
import calibrate09
import contrast09
import compat09 as old
import live09
import linux09
from aids09 import TASKS, COMMON, DIMS, PAIR
from contract09 import BASE, DIGEST, MODEL
from oracle09 import sequence, boundaries, check, reference
from plan09 import static_manifest

LAB, HERE, ROOT = old.LAB, old.HERE, old.ROOT
FILE = LAB/'freeze'/'prepared.json'
PROTOCOL = '0608cde5cea5b00c56b928fb0aac922b439ca3ff'
REQUESTS = 'c9c17818e66243ba11a83565e0eb87772312b287'
PROGRAMS = '''protocol.md contract09.py compat09.py audit08.py plan09.py tasks09.py aids09.py
oracle09.py reader9.py collector09.py linux09.py worker09.py live09.py grader09.py calibrate09.py
seal09.py session09.py summary09.py contrast09.py'''.split()
EXTRA = '''foundation03/engine.py foundation04/worker.py foundation04/observe.py
foundation07/sensor.py foundation08/reader8.py foundation08/shapes.md'''.split()


def sha(path):
    if path.resolve(strict=True)!=path:
        raise ValueError('unexpected link '+path.name)
    result = hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda:f.read(4<<20),b''):
            result.update(buf)
    return result.hexdigest()


def fingerprint(obj):
    return old.digest(old.encode(obj))


def env(pilot):
    live09.cuda_only()
    gpu = live09.device()
    for key in ('used_mib','util'):
        del gpu[key]
    folder = LAB/'pilot'/pilot
    proof = linux09._read_json(folder/'proof.json')
    state = proof['device']
    assert proof['request']==sha(folder/'request.json') and proof['response']==sha(folder/'response.json')
    parsed,_ = old.transport._parse(MODEL,200,linux09._read(folder/'response.json'))
    assert proof['call']==parsed and parsed['stage']=='ok' and not parsed['thinking_present']
    assert proof['identity']['version']==live09.VERSION and proof['port']==11506
    assert proof['identity']['quantization']=='Q4_K_M' and state['ps']['context_length']==16384
    assert proof['identity']['digest']==state['ps']['digest']==DIGEST
    assert proof['active']>0 and state['serve']!=state['runner'] and state['runner_mib']>0
    assert all(state['gpu'][key]==value for key,value in gpu.items())
    assert state in linux09._read_json(folder/'probes.json')
    inventory = linux09._read_json(folder/'inventory.json')
    assert 'library=CUDA ' in inventory and 'filter_id='+gpu['uuid']+' ' in inventory
    assert linux09._read_json(folder/'stopped.json')['owned_pid']==state['serve']
    python,libs = linux09.cad_paths()
    paths = [Path(python),*(Path(libs[0])/(name+'.so') for name in ('FreeCAD','MeshPart','Part')),
             live09.EXE, live09.TOOLS/'lib/ollama/llama-server']
    manifest = live09.MODELS/'manifests/registry.ollama.ai/library/qwen3.5/27b'
    assert sha(manifest)==DIGEST
    model = json.loads(manifest.read_bytes())
    for layer in [model['config'],*model['layers']]:
        filename = live09.MODELS/'blobs'/layer['digest'].replace(':','-')
        assert filename.stat().st_size==layer['size'] and sha(filename)==layer['digest'][7:]
    return dict(kernel=platform.release(),arch=platform.machine(),python=sys.version,
                hardware=gpu,service=live09.config(),identity=proof['identity'],pilot=sha(folder/'proof.json'),
                tools={str(p.relative_to(LAB)):sha(p) for p in paths},memory_mib=linux09.CAP_MIB,
                timeout=linux09.TIMEOUT,arena_limit=2,concurrency=2)


def build(run_id,label,pilot):
    assert re.fullmatch('[A-Za-z0-9-]{1,64}',run_id) and re.fullmatch('[a-f0-9]{32}',pilot)
    assert label.isalnum() and len(label)<=32
    calibrated = calibrate09.run(label,True)
    assert calibrated['valid']==280 and calibrated['invalid']==32
    assert all(row['version']==[['26','3','0'],'8.0.2'] for row in calibrated['evidence'].values())
    verified = audit08.verify(audit08.planned_d())
    assert verified==linux09._read_json(LAB/'audit08/verified.json')
    messages = static_manifest()
    assert verified['d_matches']==messages['d_matches']
    tasks = dict(contrast=contrast09.contrast(LAB/"calibration"/label), public=TASKS,common=COMMON,dimensions=DIMS,pairs=PAIR,targets=check(),
                 edits={c:sequence(c,t['inputs']) for c,t in TASKS.items()},
                 boundaries={c:list(boundaries(c)) for c in TASKS},
                 references={c:fingerprint(reference(c)) for c in TASKS})
    paths = set(old.SOURCES.values()) | {HERE/p for p in PROGRAMS} | {HERE.parent/p for p in EXTRA}
    grammar = {k:sha(p) for k,p in sorted(old.SOURCES.items())
               if p.name in ('spec.py','language.py','interface.py','shapes.py')}
    grammar['contract09.py'] = sha(HERE/'contract09.py')
    context = env(pilot)
    source = {str(p.relative_to(ROOT)):sha(p) for p in sorted(paths)}
    flags = dict(base=BASE,protocol=PROTOCOL,requests=REQUESTS,calibration=fingerprint(calibrated),
                 verification=fingerprint(verified),source=fingerprint(source),tasks=fingerprint(tasks),
                 grammar=fingerprint(grammar),messages=fingerprint(messages),environment=fingerprint(context))
    return dict(schema=1,id=run_id,label=label,pilot=pilot,fingerprints=flags,source=source,grammar=grammar,
                tasks=tasks,messages=messages,environment=context)


def verify():
    blob = linux09._read(FILE)
    data = json.loads(blob)
    if linux09._read(FILE.with_suffix('.sha256')).decode().strip()!=old.digest(blob):
        raise ValueError('changed preparation record')
    rebuilt = build(data['id'],data['label'],data['pilot'])
    if old.encode(rebuilt)!=blob:
        raise ValueError('conditions changed, do not combine runs')
    return data


if __name__=='__main__':
    if sys.argv[1:]==['verify']:
        data = verify()
    elif len(sys.argv)==5 and sys.argv[1]=='seal':
        if FILE.exists() or (LAB/'runs').exists():
            raise SystemExit('Existing study state. Verify it before proceeding.')
        data = build(*sys.argv[2:])
        linux09._directory(FILE.parent)
        linux09._publish(FILE,old.encode(data))
        linux09._publish(FILE.with_suffix('.sha256'),(sha(FILE)+'\n').encode())
    else:
        raise SystemExit('seal09.py verify | seal <id> <calibration-label> <pilot-id>')
    print(data['id'],sha(FILE),len(data['messages']['packets']),'planned slots')
