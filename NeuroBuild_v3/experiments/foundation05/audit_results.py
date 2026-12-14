"""Audit the two saved passes, experiment costs and measured edit evidence."""
from pathlib import Path
import sys
import json
from collections import Counter
from core import read,save,lang,wire,digest,encode
from designs import TASKS,PREVIOUS
from seal import sha,confirm,OLD_LAB


def repetitions(batch,summary):
    """Compare all returned documents, including those with reference errors.

    Within a seed, compare calls for B/C and parsed operations only for A.
    Across seeds, compare whole histories on the same task, never pooling tasks.
    """
    def canon(value):
        return digest(json.dumps(value,sort_keys=True,ensure_ascii=False,
                                 allow_nan=False,separators=(',',':')).encode())
    results={}
    for group in 'ABC':
        raw,normalized=[],[]
        freq=Counter()
        for k,item in summary['rows'].items():
            if item.get('group')!=group:
                continue
            case=item['case']
            events=item['calls']
            raw.append((case,canon([e.get('raw') for e in events])))
            if group=='A':
                if not item['stages']['syntax']:
                    continue
                document=read(batch/'calls'/k/'record.json')['document']
                rows=lang.parse('F2',document)
                normalized.append((case,canon(rows)))
                ops=[canon(command) for name,command in rows]
            else:
                if all('normal' in e for e in events):
                    normalized.append((case,canon([e['normal'] for e in events])))
                ops=[e['operation'] for e in events if 'operation' in e]
            count=len(ops)-len(set(ops))
            freq['within_attempt_op']+=count
            freq['attempts_with_op_repeat']+=int(count>0)
        for name,arr in [('raw',raw),('normalized',normalized)]:
            freq[name+'_eligible']=len(arr)
            freq[name+'_repeated']=len(arr)-len(set(arr))
        results[group]=dict(freq)
    return results


def inspect(batch,base,repeat,out):
    f=confirm(batch)
    summary=read(base/'summary.json')
    assert sha(base/'summary.json')==sha(repeat/'summary.json')
    tables={p.name:sha(p) for p in (base/'tables').iterdir()}
    assert tables=={p.name:sha(p) for p in (repeat/'tables').iterdir()}
    messages=sum(x['common_messages'] for x in summary['pairs'].values())
    matched=sum(x['equal_budget'] for x in summary['pairs'].values())
    same=Counter()
    old=Counter()
    u=set()
    costs=Counter()
    system=Counter()
    versions=set()
    accepted=[]
    ps=[]
    max_context=0
    for key,it in f['plan'].items():
        folder=batch/'calls'/key
        if (folder/'ps.json').exists():
            server=read(folder/'ps.json')['models'][0]
            assert server['context_length']==16384 and server['digest']==wire.DIGEST
            ps.append(server['size_vram'])
        calls=sorted(folder.glob('??/*/meta.json'))
        data=summary['rows'][key]
        cost=data['cost']
        kind='reading' if 'condition' in it else it['group']
        assert len(calls)==cost['calls'] and cost['output']<=2048
        assert cost['calls']-cost['transport']<=(65 if kind in ('B','C') else 1)
        for k in ['calls','transport','seconds','prompt','output','eval_ns']:
            costs[k]+=cost[k]
        for p in calls:
            m=read(p)
            if m['ok']:
                max_context=max(max_context,m['prompt_eval_count']+m['eval_count'])
                assert m['model_digest']==wire.DIGEST
            if kind in ('A','reading') and it['case'] in [*PREVIOUS,*('r'+str(i) for i in range(1,7))]:
                if kind=='reading' and it['condition']!=1:
                    continue
                oldkey='main-'+it['case']+'-'+str(it['seed'])+'-F2' if kind=='A' else 'read-'+it['case']+'-101-F2'
                prior=OLD_LAB/'batch/calls'/oldkey/'1'
                if prior.exists():
                    assert sha(prior/'request.json')==m['request']
                    old[kind+'_compared']+=1
                    old[kind+'_same_content']+=int(read(prior/'meta.json')['content_sha']==m.get('content_sha'))
        if kind=='reading':
            continue
        if kind=='C':
            left=key[:-1]+'B'
            for x,y in zip(summary['rows'][left]['calls'],data['calls']):
                if x['state']!=y['state']:
                    break
                assert x['seed']==y['seed']
                if x['before']==y['before']:
                    bx=read(batch/'calls'/left/f"{x['step']:02d}"/'1/request.json')
                    cy=read(folder/f"{y['step']:02d}"/'1/request.json')
                    assert set(cy)-set(bx)=={'format'}
                    assert bx=={k:v for k,v in cy.items() if k!='format'}
                    same['equal_raw']+=int(x.get('raw')==y.get('raw'))
                    same['equal_object']+=int(x.get('normal')==y.get('normal') and 'normal' in x)
        root=base/'rows'/key
        result=read(root/'result.json')
        steps=result['steps']
        valid=result.get('valid',False)
        assert valid==(bool(steps) and all(x['ok'] for x in steps.values()))
        assert result['success']==(valid and all(x['correct'] for x in result['invalid']))
        if result['success']:
            accepted.append(key)
        if valid:
            h=lambda k:steps[k]['files']
            system['all_valid']+=1
            system['order_match']+=int(h('xy')==h('yx'))
            system['returns_match']+=int(h('xy_back')==h('yx_back')==h('start'))
        for x in list(steps.values())+result['invalid']:
            if 'worker' not in x:
                assert x['status']=='blocked'
                continue
            assert x['preserved']
            for name in ('worker','observer'):
                if name not in x:
                    continue
                cwd=root/'work'/x[name]
                info=read(cwd/'job.json')
                system[name]+=1
                if not (info['access_ok'] and info['unchanged'] and info['job'] and info['code']==0):
                    system['job_error']+=1
                if name=='worker' and (cwd/'engine-log.json').exists():
                    versions.add(str(read(cwd/'engine-log.json')['version']))
            if 'files' in x:
                u.add(x['files']['u.brep'])
                system['native_files']+=len(x['files'])-1
                system['preserved_states']+=1
    assert len(u)<=1 and max_context<=16384
    report=dict(counts=summary['counts'],messages=messages,matched=matched,same=dict(same),prior=dict(old),
                costs=dict(costs),system=dict(system),accepted=accepted,hardware=ps,peak_context=max_context,
                versions=sorted(versions),protected=sorted(u),tables=tables,batch=sha(batch/'frozen.json'),
                decision=sha(base/'summary.json'),repetition=repetitions(batch,summary))
    save(out,report)
    print({k:v for k,v in report.items() if k not in ('counts','tables')})


if __name__=='__main__':
    inspect(*[Path(s).resolve() for s in sys.argv[1:]])
