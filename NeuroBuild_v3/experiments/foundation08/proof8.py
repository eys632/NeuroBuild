"""Cross-check source → modes → F2 → measured rows. No CAD, model or score changes."""
from base8 import *
from evaluate8 import (combine, prior_blocks, current_blocks, relation_states,
                       packet, shape_plan)
import pairs8 as p, oracle8 as o
import csv
import tables8 as tab

def proof(tag):
    retro=tag.startswith('retro')
    src=LAB/tag
    data=read(src/'summary.json')
    assert sha(src/'summary.json')==read(src/'time.json')['summary']
    jobs,probes,rows,relations,geometry=set(),set(),{},set(),set()
    versions=set()
    if retro:
        original=read(PRIOR/'primary/summary.json')['rows']
    for b,recs in (prior_blocks() if retro else current_blocks(False)):
        key,g=b['key'],b['group']
        for side,c in zip('ab',p.PAIR[g],strict=True):
            for rm in ['R*','R0']+([] if retro else ['R1']):
                rid=key+'/'+rm+side
                rr=packet(o.ref_r(c)) if rm=='R*' else recs[rm+side]
                rel=relation_states(c,p,o,g,rm,rr)
                assert encode(rel)==encode(data['relations'][rid])
                relations.add(rid)
                for gm in ('G*','G0','G1','G2'):
                    k=key+'/'+rm+gm+'/'+c
                    r=rows[k]=data['rows'][k]
                    gid=key+'/'+gm
                    gg=packet(o.ref_g(g)) if gm=='G*' else recs[gm]
                    h=shape_plan(p,g,gm,gg)
                    if 'rows' in h:
                        h['probe']=digest(encode([g,h['rows']]))[:24]
                        probes.add(h['probe'])
                    assert encode(h)==encode(data['geometry'][gid])
                    geometry.add(gid)
                    assert (r['rid'],r['gid'],r['case'],r['arm'])==(rid,gid,c,rm+gm)
                    doc,errors,info=combine(p.TASKS[c],rel,h)
                    assert encode(errors)==encode(r['errors']) and encode(info)==encode(r['join'])
                    if doc:
                        path=src/'docs'/r['token']
                        assert read(path/'submission.json')==doc
                        assert read(path/'document.json')==dict(inputs=p.TASKS[c]['inputs'],
                            outputs=p.TASKS[c]['outputs'],commands=lang.parse('F2',doc))
                        result=read(path/'result.json')
                        assert all(r[f]==result[f] for f in ('cad','initial','valid','success','stage','reason','first'))
                        if r['token'] not in jobs:
                            for st in [*result['steps'].values(),*result['invalid']]:
                                if 'worker' not in st:
                                    continue
                                location=path/'work'/st['worker']
                                ver=read(location/'engine-log.json')['version']
                                versions.add(encode(ver).decode())
                                assert st['preserved']
                                if 'files' in st:
                                    ob=read(path/'work'/st['observer']/'observation.json')
                                    assert ob['version']==ver
                                    assert ob['pass']==st['ok']
                                    assert all(st['files'][n+'.brep']==a['sha256'] for n,a in ob['objects'].items())
                        jobs.add(r['token'])
                    else:
                        assert errors and r['token']==None and not any(r[f] for f in ('cad','initial','valid','success'))
                    if retro and gm=='G0':
                        v=original[key+'/A/'+('G' if rm=='R*' else 'RG')+'/'+c]
                        assert all(v[f]==r[f] for f in ('cad','initial','valid','success'))
                    if rm+gm=='R*G*':
                        assert r['success']
                    if gm=='G0':
                        assert data['geometry'][gid]['body']==digest((gg['text'] or '').encode())
    assert rows.keys()==data['rows'].keys() and jobs==data['checks'].keys()
    assert relations==data['relations'].keys() and geometry==data['geometry'].keys()
    assert probes==data['sensors'].keys() and len(versions)==1
    sheets=LAB/'tables'/tag
    tables=read(sheets/'counts.json')['table_hashes']
    for name,spec in tables.items():
        f=sheets/(name+'.csv')
        assert sha(f)==spec['sha256']
        with f.open(encoding='utf-8-sig',newline='') as stream:
            parsed=list(csv.DictReader(stream))
        assert len(parsed)==spec['rows']
        if name=='pairs':
            for a in parsed:
                ok=[rows[a['key']+'/'+a['arm']+'/'+case]['success'] for case in p.PAIR[a['group']]]
                assert str(all(ok))==a['both'] and int(a['count'])==sum(ok)
        if name=='totals':
            for a in parsed:
                subset=[v for v in rows.values() if v['scope']==a['scope'] and v['arm']==a['arm']]
                completed=Counter(v['key'] for v in subset if v['success'])
                assert len(subset)==36 and sum(completed.values())==int(a['success'])
                assert sum(n==2 for n in completed.values())==int(a['both'])
    return dict(summary=sha(src/'summary.json'),records=data['source'],versions=sorted(versions),
                docs=len(jobs),probes=len(probes),relations=len(relations),geometry=len(geometry),
                decisions=len(rows),jobs=data['counts'],tables=len(tables))

if __name__=='__main__':
    a,b=sys.argv[1:]
    assert a!=b
    out=proof(a)
    assert out==proof(b)
    print(lock(LAB/'tables'/('proof-'+a+'.json'),out))
