"""Recount a frozen trial. Per-step tables point to both readbacks, including failures."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys

from author import CASES, equivalent
from run import LAB, STEPS, read, put, sha
from remeter import verify, entries


def measure(path):
    record=read(path/'observation.json')
    record.pop('pid')
    return record


def collect(source,recheck):
    assert read(recheck/'source.json')['manifest']==sha(source/'manifest.json')
    re=read(recheck/'recheck.json')
    for k,row in entries(source):
        if k not in re:
            assert 'solids' not in row
            yield k,row,None
            continue
        second=measure(recheck/'workers'/re[k]['read'])
        assert row['solids']=={n:o['sha256'] for n,o in second['objects'].items()}
        yield k,row,second


def csvout(path,records):
    with path.open('x',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def tally(records):
    summary={}
    for label,names in [('base',list(CASES)[:5]),('transfer',list(CASES)[5:]),('all',list(CASES))]:
        summary[label]={}
        for a in 'ABCD':
            groups=[[records['main/'+c+'-'+a+'/'+s] for s in STEPS] for c in names]
            summary[label][a]=dict(scenarios=len(groups),all_steps=sum(map(all,groups)),
                first=sum(g[0] for g in groups),edits=sum(sum(g[1:]) for g in groups),
                noninitial=sum(sum(g[i] for i in (1,2,3,5,6,7)) for g in groups),
                both_forward=sum(g[1] and g[2] for g in groups),
                both_reverse=sum(g[5] and g[6] for g in groups),
                restored=sum(g[4]+g[8] for g in groups))
    return summary


def access(folder):
    roles, errors, total=Counter(),Counter(),0
    for f in folder.glob('workers/*/audit.json'):
        info=read(f)
        only=set(info['files'])
        if 'engine.py' in only:
            role='engine'
            expected={'document.json','engine.py','edit.json'}
            value=read(f.parent/'document.json')
            if value['kind']=='A':
                expected.update('static_'+key+'.brep' for key in value['outputs'])
            assert only==expected
            assert info['files']['engine.py']==read(folder/'plan.json')['hashes']['engine.py']
        else:
            role='observer'
            assert {'observe.py','expected.json'}<=only
            assert all(k in ('observe.py','expected.json') or k.endswith('.brep') for k in only)
        assert info['unchanged'] and info['access_ok']
        for name,action,allowed in read(f.parent/'access.json'):
            assert allowed and (action!='read' or name in only)
        roles[role]+=1
        total+=info['ms']
        if info['code']:
            errors[role]+=1
    return dict(counts=roles,nonzero=errors,summed_process_ms=round(total,1))


def check_chain(folder):
    all_rows=read(folder/'main.json')
    pairs=0
    for name in CASES:
        for step in STEPS:
            docs={}
            for a in 'ABCD':
                row=all_rows[name+'-'+a][step]
                loc=folder/'workers'/row['run']
                doc=loc/'document.json'
                if row['parent']:
                    before=all_rows[name+'-'+a][row['parent']]
                    assert sha(doc)==before['document']
                    if a=='A':
                        for k,h in before['solids'].items():
                            assert sha(loc/('static_'+k+'.brep'))==h
                else:
                    assert sha(doc)==sha(folder/'designs'/(name+'-'+a+'.json'))
                assert read(loc/'edit.json')==row['edit']
                assert sha(loc/'next.json')==row['document']
                docs[a]=read(loc/'next.json')
                assert docs[a]['inputs']==row['p']
            assert equivalent(docs['C'],docs['D'])
            pairs+=1
    return pairs


def build(source,recheck,replay,out):
    out.mkdir(parents=True)
    checks={d.name:verify(d) for d in (source,recheck,replay)}
    security={d.name:access(d) for d in (source,recheck,replay)}
    pairs=[check_chain(d) for d in (source,replay)]
    before,after={},{}
    records,metrics=[],[]
    repeat=dict(entries(replay))
    changes=read(recheck/'recheck.json')
    for key,row,obs in collect(source,recheck):
        nxt=repeat[key]
        old=row['ok']
        new=bool(obs and row.get('labels') and obs['pass'])
        before[key],after[key]=old,new
        errors=[] if not obs else [m['label'] for m in obs['metrics'] if not m['ok']]
        same_read=None
        if obs and nxt.get('read'):
            same_read=obs==measure(replay/'workers'/nxt['read'])
        for m in (obs or {}).get('metrics',[]):
            metrics.append(dict(id=key,**m))
        if old or row.get('failure')=='geometry':
            assert obs and (old==new)==(changes[key]['current']==changes[key]['original'])
        records.append(dict(id=key,edit=json.dumps(row['edit']),labels=row.get('labels'),
                   initial=old,first_issue=row.get('failure',''),second=new,issues=' | '.join(errors),
                   replay=nxt['ok'],same_shapes=row.get('solids')==nxt.get('solids') if obs else None,
                   same_state=row.get('document')==nxt.get('document') if obs else None,
                   same_measures=same_read,generation=row['run'],readback=row.get('read',''),
                   recheck=changes.get(key,{}).get('read',''),recreated=nxt['run']))
    assert set(repeat)==set(after)
    csvout(out/'states.csv',records)
    csvout(out/'metrics.csv',metrics)
    invalid=read(source/'invalid.json')
    repeat_invalid=read(replay/'invalid.json')
    for k,row in invalid.items():
        for field in ('ok','preserved','rejected','error'):
            assert row[field]==repeat_invalid[k][field]
    csvout(out/'invalid.csv',[dict(test=key,**r) for key,r in invalid.items()])
    rows=read(source/'main.json')
    equal=dict(paired_CD=sum(rows[c+'-C'][s]['solids']==rows[c+'-D'][s]['solids']
                              for c in CASES for s in STEPS),
               order_same=sum(r['xy']['solids']==r['yx']['solids'] for r in rows.values()),
               restored_same=sum(r['start']['solids']==r[s]['solids'] for r in rows.values()
                                 for s in ('xy_back','yx_back')))
    equal['walls_by_arm']={a:sum(rows['edge-'+a][s]['solids']==rows['mid-'+a][s]['solids']
                                 for s in STEPS) for a in 'ABCD'}
    detail=dict(original=tally(before),checked=tally(after),original_issues=Counter(
             r['first_issue'] for r in records if not r['initial']),
             equal=equal,worker_audit=security,manifest_entries=checks,normalized_pairs=pairs,
             independent_rerun={k:Counter(str(r[k]) for r in records) for k in
                                ('same_shapes','same_state','same_measures')},
             verdict_changes=[r['id'] for r in records if r['second']!=r['initial']],
             replay_differences=[r['id'] for r in records if r['second']!=r['replay']])
    put(out/'summary.json',detail)
    print(json.dumps(detail['checked']['all']),detail['independent_rerun'])


def viewer(source,recheck,path):
    data={}
    for key,row,obs in collect(source,recheck):
        if not key.startswith('main/'):
            continue
        metrics=obs['metrics'] if obs else []
        failed=[m['label'] for m in metrics if not m['ok']]
        note='변경 목표와 보존 조건 충족' if not failed else ' · '.join(failed[:3])
        if not obs:
            note='실측 미확인'
        if row.get('failure')=='measurement':
            note='최초 계측 실패 후 같은 파일 재실측 · '+note
        gaps=(obs or {}).get('target_gaps')
        data[key]={'pass':bool(obs and obs['pass'] and row['labels']),'metrics':metrics,
                    'mesh':(obs or {}).get('mesh'),'reason':note,'initialPass':row['ok'],
                    'centers':(obs or {}).get('centers'),'widths':(obs or {}).get('widths'),
                    'targets':[(a+b)/2 for a,b in gaps] if gaps else None,
                    'goalWidths':[b-a for a,b in gaps] if gaps else None,
                    'shapeSHA256':row.get('solids'),'input':row.get('p')}
    cases=[]
    for name,(title,intent,p) in CASES.items():
        def change(k):
            label={'L':'길이','w':'왼쪽 폭' if name in ('edge','mid') else '폭','R':'경로 반경',
                   'a':'윗면 폭' if name=='loft' else '단면 반경','r':'반경','angle':'각도',
                   'd':'거리','h':'높이'}[k]
            return label+' '+str(p[k][1])+('°' if k=='angle' else ' mm')
        x,y=map(change,p)
        captions=['최초',x,y,'두 번째 편집 취소','처음 값 복원',y,x,'두 번째 편집 취소','처음 값 복원']
        steps=[dict(id=s,label=title_,runs={a:data['main/'+name+'-'+a+'/'+s] for a in 'ABCD'})
               for s,title_ in zip(STEPS,captions)]
        cases.append(dict(id=name,title=title,intent=intent,steps=steps))
    put(path,dict(cases=cases,source=source.name,recheck=recheck.name))


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    args=[Path(f).resolve() for f in sys.argv[2:]]
    if sys.argv[1]=='view':
        viewer(*args)
    elif sys.argv[1]=='compare':
        build(*args)
    else:
        raise SystemExit('Choose view or compare')
