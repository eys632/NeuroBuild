"""Extract review ZIP, then run python -B recount.py. Standard library only."""
import sys,json,hashlib
from pathlib import Path
from collections import Counter

def recount(folder):
    def read(key):return json.loads((folder/(key+'.json')).read_bytes())
    if (folder/'manifest.json').is_file():
        for name,expected in read('manifest').items():
            assert Path(name).name==name and hashlib.sha256((folder/name).read_bytes()).hexdigest()==expected,name
    jobs=read('jobs')
    paired=read('paired')['rows']
    talks=read('dialogue')['rows']
    failed=read('repair')['rows']
    replay=read('replay')
    violations=read('violations')
    assert len(jobs)==len({r['key'] for r in jobs})==70
    for rows,n in [(paired,44),(talks,50),(failed,18)]:
        assert len(rows)==len({(r['arm'],r['key'])for r in rows})==n
    assert len(replay)==56
    result={}
    for group in ('regression','unseen'):
        population=[r for r in jobs if (r['subset']=='unseen')==(group=='unseen')]
        n=29 if group=='regression' else 6
        variants={}
        for a in 'VW':
            rs=[r for r in population if r['arm']==a]
            variants[a]={(r['case'],r['seed']):r for r in rs}
            assert len(rs)==len(variants[a])==n
            keys={r['key'] for r in rs}
            bad=[r for r in violations if r['key'] in keys]
            row={k:sum(r[k] for r in rs) for k in ('first_met','first_valid_met','ever_met','ever_lost','selected_withheld',
                'normal','normal_met','false_normal','normal_unverified','calls','elapsed_ms','generated_tokens','prompt_tokens')}
            row.update(requests=n,bad_candidates=len(bad),hits=sum(bool(x['hit'])for x in bad),
                       success_ms=sum(x['elapsed_ms']for x in rs if x['normal_met']))
            assert row['ever_met']==row['normal_met']+row['ever_lost']+row['selected_withheld']
            row['unsafe_per_delivery']=None if not row['normal'] else (row['false_normal']+row['normal_unverified'])/row['normal']
            result[group+'/'+a]=row
        assert variants['V'].keys()==variants['W'].keys()
        for k in ('normal_met','ever_met'):
            changes=[int(x[k])-int(variants['V'][i][k])for i,x in variants['W'].items()]
            result[group+'/'+k]=dict(better=changes.count(1),worse=changes.count(-1),same=changes.count(0))
    for a in 'VW':
        for group in 'PJ':
            part=[x for x in paired if x['arm']==a and x['key'][0]==group]
            result['pairs/'+group+'/'+a]=dict(n=len(part),positive_only=sum(x['positive']and not x['negative']for x in part),
               both=sum(x['positive']and x['negative']for x in part),negative_only=sum(not x['positive']and x['negative']for x in part),
               neither=sum(not x['positive']and not x['negative']for x in part),hit=sum(x['hit']for x in part),
               calls=sum(x['calls']for x in part))
        part=[r for r in talks if r['arm']==a]
        needed=[r for r in part if r['reserved']]
        assert len(needed)==8
        for r in needed:
            if r['resumed']:assert r['recorded_wait'] and r['matched'] and r['answer']
            if r['delivered']:assert r['resumed'] and r['fit'] and r['normal']
        result['dialogue/'+a]=dict(n=len(needed),unnecessary=sum(bool(r['question'])for r in part if not r['reserved']),
            immediate=sum(r['status']=='inspect_original'for r in part if not r['reserved']),
            **{k:sum(bool(r[k])for r in needed)for k in ('matched','prior_code','resumed','any_fit','fit','delivered')})
    for a in ('original','residual'):
        part=[r for r in failed if r['arm']==a and r['key']!='V-D1-606']
        assert len(part)==8
        result['repair/'+a]=dict(n=len(part),calls=sum(x['calls']for x in part),valid=sum(x['valid']for x in part),
            met=sum(x['outcome']=='met'for x in part),better=sum(x['trend']=='down'for x in part),
            worse=sum(x['trend']=='up'for x in part),lost=sum(bool(x['lost'])for x in part),
            geometry=dict(Counter(x['sameness']for x in part)))
    for p in ('old','proof_only','combined'):
        for group in ('live','fixed'):
            rows=[x for x in replay if x['key'].startswith('V-P')==(group=='fixed')]
            result['sensitivity/'+group+'/'+p]={'good':sum(r[p]and r['met']for r in rows),
                                                'bad':sum(r[p]and not r['met']for r in rows)}
    return result

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    folder=Path(sys.argv[1])if len(sys.argv)>1 else Path(__file__).resolve().parent
    result=recount(folder)
    assert result==json.loads((folder/'recount.json').read_bytes())
    print(json.dumps(result,indent=2))
