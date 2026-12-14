"""Human reference round trips and sampler controls. Never imported by a CAD worker."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import re
import sys
from core import (lang,packet,parse_step,encode,digest,save,read,LAB,FINISH,string,constraint)
from designs import TASKS,PREVIOUS
import cad
import fixtures


def matches(x,rule,root=None):
    """Independent check of the emitted, closed subset of JSON Schema."""
    if root is None:
        root=rule
    if '$ref' in rule:
        return matches(x,root['definitions'][rule['$ref'].split('/')[-1]],root)
    if 'const' in rule:
        return x==rule['const'] and type(x) is type(rule['const'])
    if 'enum' in rule:
        return x in rule['enum']
    if 'anyOf' in rule:
        return any(matches(x,child,root) for child in rule['anyOf'])
    kind=rule['type']
    if kind=='object':
        return (type(x) is dict and set(x)==set(rule['required']) and
                all(matches(x[k],s,root) for k,s in rule['properties'].items()))
    if kind=='array':
        return (type(x) is list and rule['minItems']<=len(x)<=rule['maxItems'] and
                all(matches(v,rule['items'],root) for v in x))
    if kind=='string':
        return type(x) is str and re.fullmatch(rule['pattern'],x) is not None
    assert kind=='number'
    return type(x) in (int,float)


def inject(t,commands):
    accepted=[]
    checks=[]
    for item in [*commands,FINISH]:
        b,c=[packet(g,t,accepted,101,2048) for g in 'BC']
        grammar=c.pop('format')
        assert b==c and matches(item,grammar) and matches(FINISH,grammar),item
        checks.append(dict(request=digest(encode(b)),schema=digest(encode(grammar))))
        obj=parse_step(t,accepted,string(item))
        if obj is not None:
            accepted.append(obj)
    assert accepted==commands
    return checks


def validate(directory,schema_path):
    assert directory.resolve().is_relative_to(LAB)
    directory.mkdir(parents=True)
    engine=cad.adapted(directory)
    schedule={}
    pre={}
    for case,t in TASKS.items():
        rows=fixtures.rows(case)
        commands=json.loads(lang.emit('F2',rows))
        assert lang.parse('F2',string(commands))==rows
        pre[case]=dict(n=len(commands),states=inject(t,commands))
        for arm in 'ABC':
            schedule[case+'-'+arm]=(case,commands)
    for label,(case,rows) in fixtures.negative().items():
        schedule['neg-'+label]=(case,json.loads(lang.emit('F2',rows)))
    save(directory/'prefixes.json',pre)
    probes=read(schema_path/'summary.json')
    assert len(probes)==42
    for row in probes:
        expected=row['arm']=='B' or row['target_valid']
        assert row['match']==expected and row['valid']==(row['arm']=='C' or row['target_valid'])
        path=schema_path/(row['name']+'-'+row['arm'])
        q=read(path/'request.json')
        if row['arm']=='C':
            assert matches(json.loads(read(path/'response.json')['message']['content']),q['format'])
    def execute(key):
        case,commands=schedule[key]
        path=directory/key
        save(path/'control.json',commands)
        result=engine.design(path,case,'F2',string(commands))
        save(path/'result.json',result)
        print(key,result['stage'],result['first'],result['reason'][:105],flush=True)
        return result
    with ThreadPoolExecutor(8) as pool:
        reports=dict(zip(schedule,pool.map(execute,schedule)))
    summary={key:{k:r[k] for k in ('stage','reason','first','success')} for key,r in reports.items()}
    save(directory/'summary.json',summary)
    for case in TASKS:
        rs=[reports[case+'-'+g] for g in 'ABC']
        assert all(r['success'] for r in rs),case
        assert len({r['canonical'] for r in rs})==1
        for step in rs[0]['steps']:
            hashes=rs[0]['steps'][step]['files']
            assert all(r['steps'][step]['files']==hashes for r in rs)
        if case in PREVIOUS:
            prior=LAB.parent/'04/cal01'/('ref-'+case+'-F2')/'result.json'
            if prior.exists():
                prior=read(prior)
                assert all(prior['steps'][k]['files']==v['files'] for k,v in rs[0]['steps'].items())
                assert [s['verdict'] for s in prior['invalid']]==[s['verdict'] for s in rs[0]['invalid']]
    defects=dict(fixed='edit',swap='edit',film='initial',missing='invalid',strict='guard',
                 tilt_fixed='edit',ring_strict='guard',wrong_axis='initial',missing_link='types')
    assert set(defects)==set(fixtures.negative())
    for k,v in defects.items():
        assert reports['neg-'+k]['stage']==v,k
    save(directory/'passed.json',dict(groups=54,defects=defects,prefixes=sum(len(x['states']) for x in pre.values()),
                                     evidence=digest(encode(summary))))
    print('all controls passed',flush=True)


if __name__=='__main__':
    validate(*[Path(s).resolve() for s in sys.argv[1:]])
