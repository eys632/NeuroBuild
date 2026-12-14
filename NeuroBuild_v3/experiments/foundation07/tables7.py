"""Deterministic tables from assigned responses, including blocked comparisons."""
import csv
from collections import Counter,defaultdict
from statistics import median
from collect7 import *
import oracle7
from execute import observations

def write(path,rows):
    with path.open('x',encoding='utf-8',newline='') as fp:
        writer=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({k:encode(v).decode() if type(v) in (dict,list) else v for k,v in row.items()})

def cross(left,right):
    a,b=set(left),set(right)
    assert a==b
    return dict(n=len(a),both=sum(left[k] and right[k] for k in a),
       gain=sum(not left[k] and right[k] for k in a),loss=sum(left[k] and not right[k] for k in a),
       neither=sum(not left[k] and not right[k] for k in a),net=sum(right.values())-sum(left.values()))

def stats(pairs):
    out={}
    for scope in ('old','new','all','synthetic'):
        arms='ACD' if scope=='synthetic' else 'ABCD'
        methods=['G'] if scope=='synthetic' else ['RG','G']
        for method in methods:
            candidates=[x for x in pairs if x['method']==method and (x['scope'] in ('old','new')
                if scope=='all' else x['scope']==scope)]
            for unit in ['all','observed','static','visible_defect']:
                data=[x for x in candidates if unit=='all' or x[unit]]
                summary={}
                for a in arms:
                    group=[q for q in data if q['arm']==a]
                    success=Counter(q['group'] for q in group if q['success'])
                    summary[a]=dict(n=len(group),passed=sum(success.values()),cases=sum(x['cases'] for x in group),
                       cad=sum(x['cad'] for x in group),initial=sum(x['initial'] for x in group),
                       valid=sum(x['valid'] for x in group),eligible=sum(x['eligible'] for x in group),
                       types=len(success),allthree=sum(n==3 for n in success.values()),groups=dict(success),
                       actions=dict(Counter(q['action'] for q in group)))
                for a,b in (['AC','CD','AD'] if scope=='synthetic' else ['AB','BC','CD','AD']):
                    def selected(arm):
                        return {q['key']:q['success'] for q in data if q['arm']==arm}
                    summary[a+b]=cross(selected(a),selected(b))
                out['/'.join([scope,method,unit])]=summary
    return out

def tabulate(src,out):
    out.mkdir(parents=True,exist_ok=False)
    summary=read(src/'summary.json')
    table=summary['rows']
    history=read(OLD/'primary/summary.json')['rows']
    matched=0
    docs={}
    steps=[]
    invalid=[]
    bykey=defaultdict(list)
    for key,row in table.items():
        k,a,method,case=row['key'],row['arm'],row['method'],row['case']
        group=row['group']
        token=row['token']
        bykey[k,a,method].append(row)
        if row['scope']=='old' and a=='A':
            prev=history[f"27-{case}-{row['seed']}-{method}"]
            for field in ('cad','initial','valid','success'):
                assert row[field]==prev[field],(key,field)
            # Only role-qualified length cutoffs lost their prefix in study 6.
            stage='truncated' if row['stage']=='G_truncated' else row['stage']
            assert stage==prev['stage'],key
            matched+=1
        if token and token not in docs:
            path=src/'docs'/token
            r=read(path/'result.json')
            docs[token]=r,observations(path,r)
        r,obs=docs.get(token,({'steps':{},'invalid':[]},{}))
        for s,_,edit in oracle7.sequence(case,TASKS[case]['inputs']):
            rec=r['steps'].get(s,{})
            item=obs.get(s,{})
            steps.append(dict(id=key,step=s,edit=edit,status=rec.get('status','blocked'),
                reason=rec.get('reason',row['reason']),params=rec.get('p'),document=token,
                observation_sha=digest(encode({k:v for k,v in item.items() if k!='pid'})) if item else None,
                hashes=rec.get('files'),metrics=item.get('metrics',[])))
        pos=0
        for near,parent,parameter,good,bad in oracle7.boundaries(case):
            for v in bad:
                t=r['invalid'][pos] if r['invalid'] else {}
                pos+=1
                invalid.append(dict(id=key,key=k,scope=row['scope'],arm=a,case=case,group=group,method=method,
                    near=near,at=r['steps'].get(near,{}).get('status','blocked'),parameter=parameter,
                    allowed=good,bad=v,verdict=t.get('verdict','blocked'),flips=t.get('flips'),
                    previous_intact=t.get('preserved')))
        assert not r['invalid'] or pos==len(r['invalid'])
    assert matched==72
    pairs=[]
    for (k,a,mode),records in bykey.items():
        assert len(records)==2
        x,y=records
        assert x['g_hash']==y['g_hash']
        assert all(t['r_hash']==bykey[k,'A',mode][i]['r_hash'] for i,t in enumerate(records))
        def total(tablekey):
            return sum(t[tablekey] for t in records)
        # This exploratory stratum uses original G with control R, never the revised document.
        vis=x['measured'] and any(t['cad'] and not t['initial'] for t in bykey[k,'A','G'])
        pairs.append(dict(key=k,arm=a,method=mode,group=x['group'],scope=x['scope'],seed=x['seed'],
            action=x['action'],observed=x['measured'],static=x['static']!='ok',visible_defect=vis,
            eligible=all('G' not in r['errors'] for r in records),cases=total('success'),cad=total('cad'),
            initial=total('initial'),valid=total('valid'),success=total('success')==2,stages=[r['stage'] for r in records]))
    assert len(pairs)==312
    write(out/'pairs.csv',pairs)
    write(out/'individual.csv',list(table.values()))
    write(out/'edits.csv',steps)
    write(out/'boundaries.csv',invalid)
    save(out/'counts.json',stats(pairs))
    bad={}
    for group in sorted({x['group'] for x in invalid}):
        for method in ('RG','G'):
            for a in 'ABCD':
                items=[x for x in invalid if x['group']==group and x['method']==method and x['arm']==a
                       and x['scope']!='synthetic']
                assert len(items) in (24,36)
                tally=Counter(x['verdict'] for x in items)
                near={(x['id'],x['near']): x['at'] for x in items}
                bad['/'.join([group,method,a])]=dict(n=len(items),reached=len(items)-tally['blocked'],
                  outcomes=dict(tally),near=dict(Counter(near.values())),
                  sources=len({x['key'] for x in items if x['verdict']=='accepted'}))
    save(out/'invalid.json',bad)
    print('prior matched',matched,'steps',len(steps),'pairs',len(pairs),'invalid rows',len(invalid))
    return docs

if __name__=='__main__':
    src=LAB/sys.argv[1]
    tabulate(src,LAB/'tables'/sys.argv[1])
