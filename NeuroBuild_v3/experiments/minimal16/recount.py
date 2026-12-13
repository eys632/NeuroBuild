"""Recount both comparisons with only stdlib and the included sealed-row extracts.
Run python recount.py from the extracted review, or pass a review folder as first argument.
"""
import hashlib,json,sys
from collections import Counter
from pathlib import Path

def load(p):return json.loads(p.read_bytes())

def recount(folder):
    def read(name):return load(folder/(name+'.json'))
    manifest=folder/'manifest.json'
    if manifest.exists():
        for name,stamp in load(manifest).items():
            assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==stamp,name
    rows=read('jobs')
    assert len(rows)==len(set(r['key']for r in rows))==58
    pairs=read('paired')
    assert len(pairs)==len({(r['key'],r['arm'])for r in pairs})==30
    out={}
    for arm in ('B','V'):
        jobs=[r for r in rows if r['arm']==arm]
        assert len(jobs)==29
        a=Counter(r['entry_state'] for r in jobs)
        b=Counter(r['final_class'] for r in jobs)
        for x in jobs:
            assert not (x['normal'] and x['blocked_in_advance'])
            assert bool(x['normal_met'])==(x['final_class']=='normal_met')
            assert bool(x['normal'])==x['final_class'].startswith('normal_')
        c=[r for r in pairs if r['arm']==arm]
        assert len(c)==10
        d=Counter(r['category']for r in c)
        n=sum(int(r['normal'])for r in jobs)
        s=read('phrasing')['arms'][arm]
        out[arm]=dict(requests=len(jobs),entry=a,blocked=sum(r['blocked_in_advance']for r in jobs),
            final=b,met_percent=round(100*b['normal_met']/len(jobs),2),
            missed_percent=round(100*b['normal_miss']/len(jobs),2),
            missed_given_normal_percent=round(100*b['normal_miss']/n,2) if n else None,
            normal=n,types=dict(Counter(str(r['case'])for r in jobs if r['normal_met'])),
            paired=d,causal_violation=sum(r['detected']for r in c),
            required_questions=[s['success'],s['mandatory']],unnecessary=[s['unnecessary'],s['immediate']])
        tally=read('metrics')['groups']['all/'+arm]
        assert all(b[k]==v for k,v in tally['funnel'].items())
        assert all(a[k]==v['tasks']for k,v in tally['states'].items())
    out['supplementary_only']=read('dialogue')['totals']
    return out

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Run with assertions enabled')
    root=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent
    print(json.dumps(recount(root),indent=2,ensure_ascii=False,allow_nan=False))
