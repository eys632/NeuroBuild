"""Offline calibration only. No Ollama connection. Fixed references and hand controls."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import copy
import sys
import time

from compat09 import LAB, encode, digest, lang
from contract09 import assemble
from oracle09 import check, reference, PAIR, TASKS, G, box
from grader09 import grade, verify_grade
from linux09 import _directory, _publish, _read, _read_json

# Each contrast is written by hand. The same geometry is solved using a
# center coordinate and a boundary coordinate, with different names/operations.
def controls():
    def slot(x, comparison='>=', penetration=72):
        rows = copy.deepcopy(G['slot'])
        rows[0][1][0] = comparison
        rows[2][1][1]['origin'][0] = x
        rows[2][1][2][2] = penetration
        return lang.emit('F2',rows)
    def localfilm():
        rows = copy.deepcopy(G['slot'])
        rows[2][1][1]['origin'][0] = '(W-w)/2'
        rows[-1][0] = 'openplate'
        rows.extend([['strip',box(['(W-w)/2-1',90,69.98],11,30,.02)],
                     ['o',['union','@openplate','@strip']]])
        return lang.emit('F2',rows)
    def pad(disjoint):
        rows = copy.deepcopy(G['pad'])
        rows[1][1][1]['origin'] = (['W/4-60','-D/2-40',60] if disjoint
                                      else ['W-W/4-60','D/2-40',60])
        return lang.emit('F2',rows)
    return {
        'center': ('slotmid', slot('W/2-w/2'), 'pass'),
        'boundary': ('slotmid', slot('(W-w)/2'), 'pass'),
        'fixed': ('slotmid', slot(200), 'edit'),
        'half': ('slotmid', slot('W/2-w'), 'initial'),
        'axis': ('padaxis', pad(True), 'cad'),
        'flipped': ('padaxis', pad(False), 'initial'),
        'equality': ('slotmid', slot('(W-w)/2','>'), 'guard'),
        'localfilm': ('slotmid',localfilm(),'initial'),
        'film': ('slotmid', slot('(W-w)/2', penetration=70.98), 'initial')
    }


def jobs():
    for pair in PAIR.values():
        for case in pair:
            yield case,case,reference(case)['doc'],'pass'
    for label,(case,text,expected) in controls().items():
        doc = assemble('A',TASKS[case],None,dict(stage='ok',text=text))['doc']
        assert doc
        yield label,case,doc,expected


def assess(root, item, replay):
    label,case,doc,expected = item
    target = root/label
    if replay:
        assert _read_json(target/'submission.json')==doc
        r = verify_grade(target)
    else:
        r = grade(target, case, doc)
    if r['environment'] or r['stage']!=expected or r['success']!=(expected=='pass'):
        raise RuntimeError((label,r['stage'],r.get('reason'),r['issues'][:2]))
    if label=='film':
        state = r['steps']['start']
        metrics = _read_json(target/'work'/state['observer']/'observation.json')['metrics']
        assert any('잔류 두께' in x['label'] and not x['ok'] for x in metrics)
    if label=='localfilm':
        state = r['steps']['start']
        metrics = _read_json(target/'work'/state['observer']/'observation.json')['metrics']
        assert any(x['label']=='blocked' and not x['ok'] for x in metrics)
    if label=='fixed':
        assert r['initial'] and not r['valid']
    if label=='equality':
        assert r['initial'] and r['first']=='near'
    print(label, r['stage'],r['first'],flush=True)
    return label,dict(case=case,success=r['success'],stage=r['stage'],first=r['first'],stable=r['stable'],
                      version=r['evidence']['version'],counts=r['evidence']['counts'],
                      valid=sum(x['ok'] for x in r['steps'].values()),invalid=sum(x['correct'] for x in r['invalid']),
                      geometry={s:{k:v for k,v in x.get('files',{}).items() if k.endswith('.brep') and k!='u.brep'}
                                for s,x in r['steps'].items()})


def run(name, replay=False):
    if not name.isalnum() or len(name)>32:
        raise ValueError('use a simple local label')
    root = LAB/'calibration'/name
    if not replay:
        _directory(root)
    assert root.is_dir() and root.resolve()==root
    checks = check()
    items = list(jobs())
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=2) as pool:
        evidence = dict(pool.map(lambda x: assess(root,x,replay),items))
    pairs = {}
    for group,(a,b) in PAIR.items():
        x,y = (evidence[k]['geometry'] for k in (a,b))
        # Same-environment reference controls only. No model is scored by comparison with these hashes.
        assert x['start']==y['start'] and x['start']
        divergence = [step for step in ('x','y') if x[step]!=y[step]]
        assert divergence, group
        pairs[group] = divergence
    assert evidence['center']['geometry']==evidence['boundary']['geometry']
    counts = sum((Counter(x['counts']) for x in evidence.values()),Counter())
    data = dict(pairs=pairs,evidence=evidence,counts=dict(counts),targets=digest(encode(checks)),
                valid=sum(evidence[k]['valid'] for k in TASKS),invalid=sum(evidence[k]['invalid'] for k in TASKS))
    if replay or (root/'proof.json').exists():
        assert _read(root/'proof.json')==encode(data)
    else:
        _publish(root/'proof.json',encode(data))
    print('Verified',len(pairs),'pairs and',len(controls()),'controls.',data['valid'],data['invalid'],
          dict(counts),digest(encode(data)),round(time.monotonic()-start,2))
    return data


if __name__=='__main__':
    action,name = sys.argv[1:]
    if action not in ('calibrate','verify'):
        raise SystemExit('calibrate09.py calibrate|verify <label>')
    run(name, action=='verify')
