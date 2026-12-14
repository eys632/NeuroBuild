"""Independent audit of shared samples, overlap and edits. No sampling, grading changes or CAD."""
from collections import Counter
from pathlib import Path
import sys
from interface import LAB,read,save,sha,digest,encode
from schedule import frozen,collect,SEEDS,MODELS
from cases import PAIR,TASKS
from judge import ARMS
from targets import states,goals,boundaries

def verify(batch,a,b,ta,tb):
    lock=frozen(batch)
    replies=collect(batch,True)
    assert sha(a/'summary.json')==sha(b/'summary.json')
    files=lambda p:{f.name:sha(f) for f in sorted(p.iterdir())}
    assert files(ta)==files(tb)
    tables=read(ta/'counts.json')
    data=read(a/'summary.json')
    rows=data['rows']
    assert len(rows)==360 and len(replies)==180
    assert not data['jobs'].get('environment')
    prior=LAB/'prefix/primary/summary.json'
    assert sha(prior)==sha(LAB/'prefix/replay/summary.json')
    previous=read(prior)
    assert previous['counts']['all']['n']==54
    for old in ('05','06'):
        path=LAB.parent/old
        assert sha(path/'batch/frozen.json')==read(path/'primary/time.json')['batch'] if old=='05' else data['batch']==sha(path/'batch/frozen.json')
    old_same=[]
    for key in lock['old_identical']:
        _,k,seed,_=key.split('-')
        old=LAB.parent/'05/batch/calls'/f'{k}-{seed}-A/00/1'
        assert sha(old/'request.json')==lock['requests'][key]
        if read(old/'meta.json')['content_sha']==replies[key]['attempts'][-1].get('content_sha'):
            old_same.append(key)
    ps={}
    for path in sorted((batch/'calls').glob('*/ps.json')):
        key=path.parent.name
        state=next(x for x in read(path)['models'] if x['name']==replies[key]['model'])
        assert state['digest']==replies[key]['model_digest'] and state['context_length']==16384
        ps[key]=[state['name'],state['context_length'],state['size_vram']]
    assert len(ps)==7
    references=read(LAB/'cal01/checks.json')
    assert sha(LAB/'cal01/checks.json')==lock['controls']
    context=max(v['output']+v['prompt'] for v in replies.values())
    assert context<=16384
    use=Counter()
    caching={}
    results={}
    for key,r in rows.items():
        short,case,seed,arm=key.split('-')
        assert r['model']==MODELS[short] and r['seed']==int(seed)
        for x in r['sources']:
            use[x]+=1
            assert replies[x]['model']==r['model']
            assert (r['relation'] if x.endswith('-R') else r['geometry'])==replies[x]['text']
        assert r['request']==TASKS[case]['request']
        if r['path'] not in caching:
            caching[r['path']]=read(a/r['path']/'result.json')
        saved=caching[r['path']]
        if arm=='ref':
            assert r['success']
            assert references['refs'][case]['native']=={k:s['files'] for k,s in saved['steps'].items()}
        ps0=states(case,TASKS[case]['inputs'])
        assert ps0.keys()==r['series'].keys()
        for step,p in ps0.items():
            assert r['series'][step]['p']==p
            assert r['series'][step]['target']==goals(case,p)
        assert r['valid']==all(s['ok'] for s in r['series'].values())
        assert r['success']==(r['valid'] and all(x['correct'] for x in saved['invalid']))
        if saved['steps']:
            assert len(saved['invalid'])==sum(len(x[-1]) for x in boundaries(case))
            for s,step in saved['steps'].items():
                if step.get('worker'):
                    assert step['preserved'] and len(step['edit'])==int(s!='start')
    assert set(use)==set(replies) and all(count==dict(D=1,R=2,G=4)[key[-1]] for key,count in use.items())
    for short in MODELS:
        v=[r for k,r in rows.items() if k.startswith(short+'-')]
        check={}
        for arm in ARMS:
            arows=[r for r in v if r['arm']==arm]
            hits=Counter((r['pair'],r['seed']) for r in arows if r['success'])
            pairs=sum(x==2 for x in hits.values())
            count=tables[short]['all'][arm]
            assert pairs==count['pair_pass'] and sum(hits.values())==count['success']
            rec=Counter()
            for r in arows:
                if r['success']:
                    s=caching[r['path']]['steps']
                    rec['pass']+=1
                    rec['order_equal']+=s['xy']['files']==s['yx']['files']
                    rec['back_equal']+=s['start']['files']==s['xy_back']['files']==s['yx_back']['files']
            check[arm]=dict(rec)
        results[short]=check
    tests=read(LAB/'regression/summary.json')
    assert tests['passed'] and tests['frontend_passed'] and tests['shared_latest_and_runs_unchanged']
    return dict(version=1,decision=sha(a/'summary.json'),batch=sha(batch/'frozen.json'),prior=sha(prior),
                controls_sha=lock['controls'],baseline_same=old_same,peak_context=context,loaded=ps,tables=files(ta),
                uses=dict(Counter(use.values())),orders=results,physical=data['jobs'],
                elapsed=[read(r/'time.json')['seconds'] for r in (a,b)],tests=tests['tests'])

if __name__=='__main__':
    v=verify(*[LAB/p for p in sys.argv[1:6]])
    save(LAB/sys.argv[6],v)
    print({k:x for k,x in v.items() if k not in ('tables','loaded')})
