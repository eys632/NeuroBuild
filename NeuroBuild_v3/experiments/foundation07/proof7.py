"""Cross-check sampled bytes, document binding and the two regenerations. No sampling."""
from grade7 import *
from disclosure import verify
import csv
import collections

def prove(left,right):
    assert left.resolve()!=right.resolve()
    disclosure=verify()
    summary=read(left/'summary.json')
    assert summary==read(right/'summary.json')
    files={}
    for p in sorted((LAB/'tables'/left.name).iterdir()):
        if p.name in ('per_design.csv','cost.json'):
            continue
        assert sha(p)==sha(LAB/'tables'/right.name/p.name),p
        files[p.name]=sha(p)
    assert len(files)==8
    pairs=[]
    with (LAB/'tables'/left.name/'pairs.csv').open(encoding='utf8') as f:
        for item in csv.DictReader(f):
            key=item['key']
            arm=item['arm']
            method=item['method']
            k=read(BATCH/'done'/(key+'.json'))
            g=k['assignment']['group']
            assert g==item['group']
            wins=[]
            for i,c in enumerate(PAIR[g]):
                s=summary['rows'][f'{key}/{arm}/{method}/{c}']
                rr=k['initial'][str(i+1)] if method=='RG' else dict(stage='ok',text=oracle.ref_r(c))
                gg=k['chosen'][arm]['record']
                text,err=plan(c,g,rr,gg)
                assert err==s['errors']
                assert s['r_hash']==digest(encode(rr['text'])) and s['g_hash']==digest(encode(gg['text']))
                if text is None:
                    assert not s['token'] and not s['success']
                else:
                    path=left/'docs'/s['token']
                    assert read(path/'submission.json')==text
                    assert read(path/'document.json')==dict(inputs=TASKS[c]['inputs'],outputs=TASKS[c]['outputs'],
                                                           commands=lang.parse('F2',text))
                    r=read(path/'result.json')
                    assert r['success']==s['success']
                    assert len(r['steps'])>=11 and all(x.get('preserved',True) for x in r['invalid'])
                wins.append(s['success'])
            assert (item['success']=='True')==all(wins) and int(item['cases'])==sum(wins)
            pairs.append(item)
    assert len(pairs)==312
    counts=read(LAB/'tables'/left.name/'counts.json')
    for scope in ('old','new'):
        for method in ('RG','G'):
            for arm in 'ABCD':
                group=[r for r in pairs if (r['arm'],r['scope'],r['method'])==(arm,scope,method)]
                ref=counts[f'{scope}/{method}/all'][arm]
                assert len(group)==18 and sum(int(x['cases']) for x in group)==ref['cases']
                assert sum(x['success']=='True' for x in group)==ref['passed']
    for key in disclosure['rows']:
        original=BATCH/'probes'/key
        repeated=right/'probes'/key
        for name in ('public.json','report.json'):
            assert sha(original/name)==sha(repeated/name)
    rows=summary['rows']
    for key,x in disclosure['rows'].items():
        if not x['shared']:
            continue
        for id_,r in rows.items():
            if r['key']==key and r['arm']=='C':
                assert dict(r,arm='D')==rows[id_.replace('/C/','/D/')]
    evidence=dict(summary=sha(left/'summary.json'),tables=files,probes=len(disclosure['rows']),
        physical=summary['counts'],assignments=len(rows),decisions=len(pairs),batch=disclosure['records'])
    print(lock(LAB/'tables'/f'proof-{right.name}.json',evidence))

if __name__=='__main__':
    prove(LAB/sys.argv[1],LAB/sys.argv[2])
