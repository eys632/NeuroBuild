"""Verify paths, stored hashes, call provenance and aggregate denominators after scoring."""
from collections import Counter
import json
import sys
from pathlib import Path

from criteria import allowed, boundaries, sequence
from evaluate import requests, compare, sha, fingerprint, counts
from wire import read,save
from tasks import TASKS
from language import FORMATS


def verify_job(wd):
    info=read(wd/'job.json')
    assert info['job'] and info['access_ok'] and info['unchanged'] and info['code']==0
    assert all(sha(wd/name)==digest for name,digest in info['files'].items())
    return info['peak_mib']


def audit(base,batch):
    rows=requests(batch)
    roll=read(base/'primary.json')
    totals=Counter()
    bad=Counter()
    versions=set()
    protected=set()
    peak=0
    for key,r in rows.items():
        path=base/'rows'/key
        result=read(path/'result.json')
        assert fingerprint(path,result)==roll['rows'][key]
        if r['kind']=='read':
            continue
        task=TASKS[r['case']]
        expected=sequence(r['case'],task['inputs'])
        group=r['kind']
        valid=result.get('steps',{})
        invalid=result.get('invalid',[])
        if not result.get('types'):
            assert not valid and not invalid and not result['success']
            continue
        assert list(valid)==[s[0] for s in expected]
        assert len(invalid)==sum(len(bad_values) for *_,bad_values in boundaries(r['case']))
        assert result['success']==(all(s['ok'] for s in valid.values()) and all(i['correct'] for i in invalid))
        for name,s in list(valid.items())+[(None,v) for v in invalid]:
            state='invalid' if name is None else 'valid'
            assert allowed(r['case'],s['p'])==(state=='valid')
            if name is None:
                bad[group+'_'+s['verdict']]+=1
            totals[group+'_'+state+'_'+s['status']]+=1
            if s['status']=='blocked':
                assert 'worker' not in s
                continue
            wd=path/'work'/s['worker']
            peak=max(peak,verify_job(wd))
            log=read(wd/'engine-log.json')
            versions.add(json.dumps(log['version']))
            parent=s['parent']
            prev=path/'document.json' if parent is None else path/'work'/valid[parent]['worker']/'next.json'
            assert sha(prev)==sha(wd/'document.json')==s['input_hash'] and s['preserved']
            assert read(wd/'edit.json')==s['edit'] and len(s['edit'])==int(parent is not None)
            if 'files' not in s:
                assert not (wd/'next.json').exists()
                if s.get('correct'):
                    assert log['status']=='guard' and s['flips']
                continue
            assert read(wd/'next.json')==dict(read(prev),inputs=s['p'])
            assert all(sha(wd/n)==h for n,h in s['files'].items())
            protected.add(s['files']['u.brep'])
            obs=path/'work'/s['observer']
            peak=max(peak,verify_job(obs))
            values=read(obs/'observation.json')
            assert values['version']==log['version']
            assert read(obs/'expected.json')==dict(case=r['case'],p=s['p'])
            assert all(sha(obs/(k+'.brep'))==v['sha256']==s['files'][k+'.brep']
                       for k,v in values['objects'].items())
            assert s['ok']==values['pass']==all(m['ok'] for m in values['metrics'])
            totals[group+'_measurements']+=len(values['metrics'])
            totals[group+'_reopens']+=1
            totals[group+'_breps']+=len(values['objects'])
    assert len(versions)==1 and len(protected)==1
    assert counts(rows,roll['rows'])==roll['counts']
    pairs={}
    for kind,seeds in [('main',(101,202,303)),('copy',(101,))]:
        for a,b in [('edge','mid'),('flush','center')]:
            for f in FORMATS:
                pairs[kind+'-'+a+'-'+b+'-'+f]=sum(
                    all(roll['rows'][f'{kind}-{case}-{seed}-{f}']['decision']['success']
                        for case in (a,b)) for seed in seeds)
    return dict(totals=dict(totals),invalid=dict(bad),pair_success=pairs,protected=list(protected),
                version=json.loads(versions.pop()),max_mib=peak,primary=sha(base/'primary.json'))


if __name__=='__main__':
    batch,left,right,out=map(lambda a:Path(a).resolve(),sys.argv[1:])
    compare(left,right)
    a,b=audit(left,batch),audit(right,batch)
    assert dict(a,max_mib=None)==dict(b,max_mib=None)
    print(a)
    save(out,dict(first=a,replay=b))
