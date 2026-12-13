"""After sealing only. AST read in VM. Never import or execute any submission."""
import json
from collections import Counter
from .protocol import LAB,read,write,core,vm,ready,digest
from .space import HELP
from .bridge import packed

PROBE="""import ast,json,base64,zlib
from pathlib import Path
def summarize(source):
    try:tree=ast.parse(source)
    except SyntaxError:return dict(valid=False,calls=[])
    calls=[]
    operations={'bottom','ref','offset','align','gap','support','shift','frame','axes','unit'}
    for n in ast.walk(tree):
        if not isinstance(n,ast.Call) or not isinstance(n.func,ast.Attribute):continue
        if n.func.attr not in ('place','solve'):continue
        root=n.func.value.id if isinstance(n.func.value,ast.Name) else '<expression>'
        keys=[x.arg for x in n.keywords]
        calls.append(dict(line=n.lineno,target=root+'.'+n.func.attr,keys=keys,
                   misuse=(root=='s' and bool(set(keys)&operations))))
    return dict(valid=True,calls=calls)
out=[summarize(code) for code in json.loads(zlib.decompress(base64.b64decode(PAYLOAD)))]
Path('/work/candidate.ifc').write_bytes(Path('/job/input.ifc').read_bytes())
print(json.dumps(out))
"""


def run():
    base=(LAB/'base.ifc').read_bytes()
    assert digest(base)==read(LAB/'inputs.json')['sha256']
    rows=[];codes=[]
    for kind,folder in [('main',LAB),('repair',LAB/'repair')]:
        f=read(folder/'frozen.json')
        lock=read(folder/'sealed.json')
        files=lock['jobs' if kind=='main' else 'files']
        for item in f['order']:
            prefix='jobs/'+item['job_id']+'/'
            def bound(name):
                assert digest((folder/prefix/name).read_bytes())==files[prefix+name]
                return read(folder/prefix/name)
            log=bound('result.json')
            for i,c in enumerate(log['calls'],1):
                if c['stage'] not in ('submit','repair'):continue
                body=bound(f'call-{i}.json')
                has=HELP in body['messages'][0]['content']
                assert has==(item['arm']=='T')
                try:code=core.public_code(c['public_response'])
                except core.Stopped:code=''
                rec=next((r for r in log['attempts']if r['attempt']==c['attempt']),{})
                if rec:assert digest(code.encode())==rec['code_sha256']
                space=rec.get('space') or (log.get('space') if kind=='repair' else {}) or {}
                rows.append(dict(study=kind,key=item['key'],arm=item['arm'],attempt=c['attempt'],
                    status=rec.get('status',log['status']),help=has,code=digest(code.encode()),valid_code=bool(code),
                    executed=bool(rec.get('runner')),used=space.get('used',False),accepted=space.get('accepted',False),
                    events=space.get('events',[])))
                codes.append(code)
    output=LAB/'wire'
    for start in range(0,len(rows),12):
        group=rows[start:start+12]
        script=PROBE.replace('PAYLOAD',repr(packed(core.compact(codes[start:start+12]).encode())))
        ready()
        job=vm.run_code(script,base)
        uid=job['job_id']
        assert (job['status']=='succeeded' and job['verification']['status']=='passed' and
            not job['resource_violation'] and vm.read_artifact(uid,'candidate.ifc')==base)
        write(output/(uid+'.json'),job)
        for row,res in zip(group,json.loads(job['stdout']),strict=True):
            calls=res['calls']
            row.update(res,probe=uid,probe_ms=job['duration_ms'],wrong_receiver=any(v['misuse']for v in calls),
                       direct=any(v['target'] in ('space.place','space.solve')for v in calls))
    write(output/'summary.json',rows)
    for kind in ('main','repair'):
        for a in 'WGT':
            group=[r for r in rows if r['study']==kind and r['arm']==a]
            if not group:continue
            print(kind,a,len(group),[(f,len({r['key']for r in group if r[f]}),sum(r[f]for r in group))
                  for f in ('direct','used','accepted','wrong_receiver')],Counter(r['status']for r in group if r['wrong_receiver']))


if __name__=='__main__':run()
