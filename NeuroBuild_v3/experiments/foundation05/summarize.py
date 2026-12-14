"""Offline result tables. Each assigned design and seed has exactly one row per arm."""
from collections import Counter
from itertools import combinations
import csv
import sys
import statistics
from pathlib import Path

from core import read,save,digest,encode
from designs import TASKS,NEW,PREVIOUS
from checks import boundaries,sequence
from seal import sha
from assess import normalize

STAGES=('returned','syntax','typed','ready','cad','initial','valid','success')
COST=('calls','prompt','output','seconds')


def ratio(x,n):
    return x/n if n else None


def export(p,items):
    header=list(dict.fromkeys(k for item in items for k in item))
    def safe(v):
        if isinstance(v,(dict,list)):
            return encode(v).decode()
        if type(v) is str and v.startswith(('=','+','-','@','\n','\r','\t')):
            return "'"+v
        return v
    with p.open('x',newline='',encoding='utf-8-sig') as stream:
        w=csv.DictWriter(stream,fieldnames=header)
        w.writeheader()
        for item in items:
            w.writerow({k:safe(v) for k,v in item.items()})


def aggregate(batch,run,out):
    data=read(run/'summary.json')
    assert sha(run/'summary.json')==read(run/'time.json')['sha256']
    out.mkdir(exist_ok=False,parents=True)
    attempts,calls,details,states,metrics,invalid,reading=[],[],[],[],[],[],[]
    for key,item in data['rows'].items():
        record=read(batch/'calls'/key/'record.json')
        assert digest(encode(record))==item['source']
        cost=item['cost']
        if 'condition' in item:
            reading.append(dict(key=key,condition=item['condition'],case=item['case'],**(item['grade'] or {}),**cost))
            continue
        path=run/'rows'/key
        r=read(path/'result.json')
        trace=read(path/'links.json')
        label=dict(key=key,scope=item['scope'],case=item['case'],seed=item['seed'],group=item['group'])
        for name,line in trace['inputs'].items():
            details.append(dict(**label,name=name,outputs=line['outputs'],guards=line['guards'],
                guard_only=line['guard_only'],dead=line['unused_math'],cancellations=line['cancellations'],
                flat=line['flat_outputs'],changed={k:v['measured_change'] for k,v in line['measurements'].items()},
                measured_pair=line['observed_pass']))
        for event,log in zip(item['calls'],record['history'],strict=True):
            design={k:v for k,v in label.items() if k!='seed'}
            calls.append(dict(**design,design_seed=label['seed'],**event,**{k:v for k,v in log['attempts'][-1].items()
                if k in ('seconds','prompt_eval_count','eval_count','done_reason','total_duration','load_duration')}))
        for step,s in r['steps'].items():
            states.append(dict(**label,step=step,p=s['p'],status=s['status'],ok=s['ok'],reason=s['reason'],
                               preserved=s.get('preserved'),has_worker=bool(s.get('worker')),
                               has_observer=bool(s.get('observer')),source=f'rows/{key}/result.json#/steps/{step}'))
            if 'observer' in s and (path/'work'/s['observer']/'observation.json').exists():
                obs=read(path/'work'/s['observer']/'observation.json')
                assert obs['pass']==s['ok']==all(m['ok'] for m in obs['metrics'])
                for m in obs['metrics']:
                    metrics.append(dict(key=key,step=step,**m))
        expected=0
        for near,parent,name,good,bad in boundaries(item['case']):
            for val in bad:
                s=r['invalid'][expected] if r['invalid'] else {}
                expected+=1
                ref=r['steps'].get(near,{})
                if s:
                    assert s['edit']=={name:val}
                invalid.append(dict(**label,near=near,name=name,valid_value=good,invalid_value=val,
                                    valid_status=ref.get('status','blocked'),near_ok=ref.get('ok'),
                                    verdict=s.get('verdict','blocked'),correct=s.get('correct'),
                                    preserved=s.get('preserved'),reason=s.get('reason'),flips=s.get('flips')))
        assert not r['invalid'] or len(r['invalid'])==expected
        def passes(labels):
            return all(r['steps'].get(k,{}).get('ok') for k in ['start',*labels])
        events=item['calls']
        remap={k:sum(v.get(k,False) for v in events) for k in ('raw_repeat','normal_repeat','operation_repeat')}
        attempts.append(dict(**label,**item['stages'],first_failure=item['stage'],step=item['first'],reason=item['reason'],
                submitted=record['submitted'],signal=record['finished'],adopted=item['adopted'],
                observed=item['observations'],metrics=item['metrics'],
                order_xy=passes(['x','xy']),back_xy=passes(['x','xy','xy_y0','xy_back']),
                order_yx=passes(['y','yx']),back_yx=passes(['y','yx','yx_x0','yx_back']),
                extra=passes(['extra_x','extra']),applicable=bool(expected),**remap,**cost,
                no_signal_after_outputs=item['group']!='A' and not trace['missing_outputs'] and not record['finished'],
                history_hash=normalize([x.get('raw') for x in events]),command_hash=item['normalized'],
                unused_math=trace['unused_math'],guard_only_math=trace['guard_only_math'],
                unused_geometry=trace['unused_geometry']))
    totals,pairs,scenarios={},[],[]
    for scope,collection in [('old',PREVIOUS),('new',NEW),('all',TASKS)]:
        hits={}
        for g in 'ABC':
            def subset(items):
                return [x for x in items if x['case'] in collection and x['group']==g]
            at,st,neg,ev=map(subset,[attempts,states,invalid,calls])
            assert len(at)==len(collection)*3
            ok=[x for x in at if x['success']]
            hits[g]={(x['case'],x['seed']) for x in ok}
            score=Counter(x['case'] for x in ok)
            if scope!='all':
                for k in collection:
                    selected=[x for x in at if x['case']==k]
                    scenarios.append(dict(scope=scope,case=k,group=g,success=score[k],
                        first=[x['first_failure'] for x in selected],calls=sum(x['calls'] for x in selected),
                        observations=sum(x['observed'] for x in selected)))
            passed={stage:sum(x[stage] for x in at) for stage in STAGES}
            assert passed==data['counts'][scope+g]['stages']
            partial={s:ratio(passed[s],len(at) if not i else passed[STAGES[i-1]]) for i,s in enumerate(STAGES)}
            reached=[s for s in neg if s['verdict']!='blocked']
            near={(s['key'],s['near']):s['valid_status'] for s in neg}
            total={k:sum(x[k] for x in at) for k in COST}
            totals[scope+g]=dict(n=len(at),solved=dict(score),all_seeds=sum(n==3 for n in score.values()),
                stages=passed,conditional=partial,first=dict(Counter(x['first_failure'] for x in at)),
                counts={k:sum(x[k] for x in at) for k in
                 ('order_xy','back_xy','order_yx','back_yx','extra','applicable','no_signal_after_outputs',
                  'raw_repeat','normal_repeat','operation_repeat','observed','metrics','adopted')},
                repeated={k:sum(bool(x[k]) for x in at) for k in ('raw_repeat','normal_repeat','operation_repeat')},
                repeat_seeds={k:sum(len(xs)-len(set(xs)) for case in collection
                    for xs in [[x[k] for x in at if x['case']==case and x[k]]]) for k in ('history_hash','command_hash')},
                conform=dict(Counter(str(x['conforms']) for x in ev)),
                planned_valid=sum(len(sequence(x['case'],collection[x['case']]['inputs'])) for x in at),
                observed_valid_status=dict(Counter(x['status'] for x in st)),
                near=dict(Counter(near.values())),bad=dict(Counter(s['verdict'] for s in neg)),
                preserved_invalid=sum(bool(x['preserved']) for x in reached),
                stop=dict(Counter(x['done_reason'] for x in ev if x.get('done_reason'))),
                total=total,successes_cost={k:sum(x[k] for x in ok) for k in COST},
                cost_per_success={k:ratio(total[k],len(ok)) for k in COST},
                median_seconds=statistics.median(x['seconds'] for x in at))
        for g,h in combinations('ABC',2):
            a,b=hits[g],hits[h]
            pairs.append(dict(scope=scope,g=g,h=h,g_only=len(a-b),h_only=len(b-a),
                              both=len(a&b),neither=3*len(collection)-len(a|b)))
    diagnostic={}
    for i in range(1,5):
        sample=[x for x in reading if x['condition']==i]
        diagnostic[str(i)]={k:sum(r.get(k) is True for r in sample) if any(r.get(k) is not None for r in sample) else None
                            for k in ('syntax','relation','numeric','transfer','portable')}
    for name,items in dict(attempts=attempts,calls=calls,states=states,measurements=metrics,
                           invalid=invalid,reading=reading,links=details,paired=pairs,scenarios=scenarios).items():
        export(out/(name+'.csv'),items)
    save(out/'totals.json',dict(totals=totals,reading=diagnostic,pairs=pairs))
    print('attempts',len(attempts),'model calls',len(calls),'shapes',sum(x['observed'] for x in attempts),
          'measurements',len(metrics),'separate reading',diagnostic)


if __name__=='__main__':
    aggregate(*[Path(s).resolve() for s in sys.argv[1:]])
