"""Long-form evidence and paired contrasts. Rows are repeated measures, not new tasks."""
from base8 import *
import io,csv,itertools,json
import oracle8 as o, pairs8 as p
from statistics import median
from collections import defaultdict

def dump(folder,name,records):
    buf=io.StringIO(newline='')
    cols=list(dict.fromkeys(k for item in records for k in item))
    out=csv.DictWriter(buf,cols,lineterminator='\n')
    out.writeheader()
    for item in records:
        out.writerow({k:encode(v).decode() if type(v) in (list,dict,tuple) else v for k,v in item.items()})
    path=folder/(name+'.csv')
    raw=buf.getvalue().encode('utf-8-sig')
    if not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert sha(path)==digest(raw)
    return dict(rows=len(records),sha256=sha(path))

def values(items,fields):
    return {k:sum(bool(x[k]) for x in items) for k in fields.split()}

def types(records):
    return dict(Counter(r['stage'] for r in records))

def grouped(records,*names):
    groups=defaultdict(list)
    for row in records:
        groups[tuple(row[k] for k in names)].append(row)
    return groups

def combos(rows):
    pairs=[]
    for (scope,arm,key),two in grouped(rows,'scope','arm','key').items():
        a,b=two
        assert a['gid']==b['gid'] and (a['case'],b['case'])==p.PAIR[a['group']]
        pairs.append(dict(scope=scope,group=a['group'],key=key,seed=a['seed'],arm=arm,
                          both=a['success'] and b['success'],first=a['success'],second=b['success'],
                          count=int(a['success'])+int(b['success'])))
    return pairs

def outcomes(rows,pairs):
    totals=[]
    pairtable=grouped(pairs,'scope','arm')
    for (scope,arm),series in grouped(rows,'scope','arm').items():
        items=pairtable[scope,arm]
        assert len(items)==18 and len(series)==36
        solved={k:sum(int(x['both']) for x in a) for (k,),a in grouped(items,'group').items()}
        total=values(series,'parsed linked compiled cad solid initial valid invalid_assigned invalid_ok success')
        totals.append(dict(scope=scope,arm=arm,**total,both=sum(solved.values()),
                      distinct=sum(n>0 for n in solved.values()),all_seeds=sum(n==3 for n in solved.values()),
                      by_group=solved,stages=types(series)))
    return totals

def contrasts(pairs):
    diff=[]
    for (scope,),items in grouped(pairs,'scope').items():
        arms={a:{r['key']:r['both'] for r in rows} for (a,),rows in grouped(items,'arm').items()}
        for a,b in [('R0G0','R1G2')]+[(x,y) for x,y in itertools.permutations(arms,2)
            if (x[:2]==y[:2] and (x[3],y[3]) in [('0','1'),('1','2'),('0','2')]) or
               (x[2:]==y[2:] and x[:2]=='R0' and y[:2]=='R1')]:
            if b not in arms:
                continue
            m,n=arms[a],arms[b]
            assert m.keys()==n.keys()
            gain=[k for k in m if not m[k] and n[k]]
            loss=[k for k in m if m[k] and not n[k]]
            diff.append(dict(scope=scope,base=a,next=b,keep=sum(m[k] and n[k] for k in m),
                recover=len(gain),loss=len(loss),neither=sum(not m[k] and not n[k] for k in m),
                net=len(gain)-len(loss),gains=gain,losses=loss))
    return diff

def swaps(rows):
    change=[]
    for (_,case),items in grouped(rows,'key','case').items():
        by={r['arm']:r['success'] for r in items}
        for r in items:
            a=r['arm']
            if '*' in a:
                continue
            fixr,fixg,ref=by['R*'+a[2:]],by[a[:2]+'G*'],by['R*G*']
            assert ref
            kind=('stable' if fixr and fixg else 'cancellation_check') if r['success'] else (
                'either' if fixr and fixg else 'replace_R' if fixr else 'replace_G' if fixg else 'replace_both')
            change.append(dict(scope=r['scope'],key=r['key'],case=case,arm=a,actual=r['success'],
                               replace_R=fixr,replace_G=fixg,replace_both=ref,kind=kind))
    return change

def guards(items):
    rows=[]
    for (scope,arm,g),records in grouped(items,'scope','arm','group').items():
        c=Counter(r['verdict'] for r in records)
        adjacent={r['key']+'/'+r['case']+'/'+r['near']:r['near_stage'] for r in records}
        d=Counter(adjacent.values())
        rows.append(dict(scope=scope,arm=arm,group=g,assigned=len(records),reached=len(records)-c['blocked'],
          rejected=c['rejected'],accepted=c['accepted'],blocked=c['blocked'],other=c['wrong_guard']+c['cad']+c['range'],
          failed_G=len({r['key'] for r in records if r['verdict']=='accepted'}),
          near_total=len(adjacent),near_ok=d['ok'],near_reject=d['guard'],near_unmeasured=d['blocked'],
          near_fail=len(adjacent)-d['ok']-d['guard']-d['blocked'],verdicts=dict(c)))
    return rows

def initial_source(key,role,retro):
    if retro:
        j='G' if role.startswith('G') else ('1' if role.endswith('a') else '2')
        return PRIOR/'batch/calls'/key/j
    return BATCH/'calls'/key/role

def load(tag):
    folder=LAB/tag
    data=read(folder/'summary.json')
    assert sha(folder/'summary.json')==read(folder/'time.json')['summary']
    table=LAB/'tables'/tag
    table.mkdir(parents=True,exist_ok=True)
    retro=tag.startswith('retro')
    sources={}
    calls=[]
    relation=[]
    geometry=[]
    mapping=[]
    states=[]
    jobs={}
    edits=[]
    boundaries=[]
    results=[]
    costs=[]
    for store in ('relations','geometry'):
        for rid,v in data[store].items():
            key,role=rid.split('/')
            g,seed=key.rsplit('-',1)
            case=p.PAIR[g][int(role.endswith('b'))] if role.startswith('R') else ''
            scope=str(6+list(p.PAIR).index(g)//6)
            src=dict(scope=scope,key=key,case=case,group=g,seed=seed,id=rid,role=role,body=v['body'],
                     stage=v['stage'],reason=v['reason'])
            if '*' not in role:
                path=initial_source(key,role,retro)
                obj=read(path/'record.json')
                assert digest((obj['text'] or '').encode())==v['body']
                src.update(source=str(path.relative_to(ROOT).as_posix()),request=obj['attempts'][0]['request'],
                           response=obj['attempts'][0].get('response',''))
                sources[rid]=obj
                if not retro or role not in ('G1','G2'):
                    calls.append(dict(**src,**{k:obj[k] for k in ('prompt','output','seconds','eval_ns','done_reason','transport')}))
            x=v['trace']
            if store=='relations':
                checks=[u for item in v['states'].values() for u in item['check'].get('checks',[])]
                relation.append(dict(**src,initial=v['initial'],valid=v['all'],
                    kind=x.get('kind'),direct=x.get('direct'),both_sides=x.get('both_sides'),coupled=x.get('coupled'),
                    max_abs_residual=max((abs(u['residual']) for u in checks),default=None),
                    trees=v.get('trees'),equations=x.get('rows')))
                for k,item in v['states'].items():
                    states.append(dict(id=rid,step=k,**item))
            else:
                probes=data['sensors'].get(v.get('probe'),[])
                geo=dict(**src,**{k:x.get(k) for k in 'parsed bound expanded inline nested commands bytes limit source_commands'.split()},
                         auto_math=sum(m['auto'] and m['op'] in ('+','-','*','/','sin','cos') for m in x.get('map',[])),
                         probe=v.get('probe'),sensed=bool(probes and probes[0]['ok']),
                         follows=bool(probes) and all(r['ok'] for r in probes))
                geometry.append(geo)
                for m in x.get('map',[]):
                    mapping.append(dict(gid=rid,**m))
    assert len(calls)==(54 if retro else 378)
    for value in data['rows'].values():
        row=dict(value)
        tok,c,rid,gid=[row[k] for k in ('token','case','rid','gid')]
        r,h=data['relations'][rid],data['geometry'][gid]
        t=h['trace']
        row.update(r_hash=r['body'],g_hash=h['body'],r_stage=r['stage'],g_stage=h['stage'],
            parsed=(r['stage'] in ('ok','types','range','expansion') and bool(t.get('parsed'))),
            linked=(r['stage']=='ok' and bool(t.get('bound'))),compiled=bool(tok),
            solid=False,invalid_assigned=bool(list(o.boundaries(c))),invalid_ok=False,
            commands=row['join'].get('commands'),size=row['join'].get('bytes'),document_sha=None)
        rr={}
        if tok:
            path=folder/'docs'/tok
            if tok not in jobs:
                rr=read(path/'result.json')
                for name,a in rr['steps'].items():
                    ob={}
                    if 'observer' in a:
                        ob=read(path/'work'/a['observer']/'observation.json')
                        ob.pop('pid')
                        if name=='start':
                            rr['solid']=all(v['valid'] for v in ob['objects'].values())
                    edits.append(dict(token=tok,case=c,step=name,status=a['status'],ok=a['ok'],params=a['p'],
                                previous=a.get('input_hash'),preserved=a.get('preserved'),files=a.get('files'),
                                metrics=ob.get('metrics'),reason=a['reason'],obs_sha=digest(encode(ob))))
                rr['document_sha']=digest(read(path/'submission.json').encode())
                jobs[tok]=rr
            rr=jobs[tok]
            row['document_sha']=rr['document_sha']
            row['solid']=rr.get('solid',False)
            row['invalid_ok']=rr['invalid_ok'] is True
        j=0
        for near,parent,k,good,bad in o.boundaries(c):
            for v in bad:
                test=rr['invalid'][j] if tok else {}
                adj=rr['steps'][near] if tok else {}
                boundaries.append(dict(scope=row['scope'],group=row['group'],key=row['key'],arm=row['arm'],case=c,
                    token=tok,near=near,near_stage=adj.get('status','blocked'),near_value=good,edit={k:v},
                    verdict=test.get('verdict','blocked'),preserved=test.get('preserved'),flips=test.get('flips'),
                    flags=test.get('flags'),valid_flags=adj.get('flags')))
                j+=1
        results.append(row)
        real=[sources[i] for i in (rid,gid) if i in sources]
        costs.append(dict(scope=row['scope'],arm=row['arm'],key=row['key'],case=c,success=row['success'],
                 prompt=sum(r['prompt'] for r in real),output=sum(r['output'] for r in real),
                 seconds=sum(r['seconds'] for r in real),cad=read(path/'time.json') if tok else 0))
    pairs=combos(results)
    tables=dict(individual=results,pairs=pairs,totals=outcomes(results,pairs),contrasts=contrasts(pairs),
            swaps=swaps(results),relations=relation,states=states,geometry=geometry,source_map=mapping,
            probes=[dict(probe=k,**i) for k,items in data['sensors'].items() for i in items],
            edits=edits,boundaries=boundaries,guards=guards(boundaries),calls=calls,per_design=costs)
    proofs={k:dump(table,k,v) for k,v in tables.items()}
    cpu=sum(read(folder/'docs'/k/'time.json') for k in jobs)
    sensor=sum(read(folder/'sensors'/k/'time.json') for k in data['sensors'])
    timecost=dict(doc_s=cpu,sensor_s=sensor,doc_n=len(jobs),sensor_n=len(data['sensors']),jobs=data['counts'],
              requests=len(calls),seconds=sum(v['seconds'] for v in calls),table_hashes=proofs)
    lock(table/'counts.json',timecost)
    print(tag,timecost['jobs'],timecost['requests'],cpu,sensor)
    return proofs

if __name__=='__main__':
    tags=sys.argv[1:]
    sets=[load(tag) for tag in tags]
    if len(sets)==2:
        diff=[k for k in sets[0] if sets[0][k]!=sets[1][k]]
        assert set(diff)<={'per_design'},diff
        print('matching tables',len(sets[0])-len(diff),'varying times in',diff)
