# Separate single conversation control, added after the first turn failed. Never rescore the main experiment.
param([Parameter(Mandatory=$true)][ValidateSet('freeze','ask','answer','score')][string]$Mode)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Resolve-Path (Join-Path $PSScriptRoot '..\..'))
$env:PYTHONIOENCODING = 'utf-8'
@'
import sys, json, uuid, hashlib
from experiments.minimal15.protocol import LAB,HERE,core,vm,identity,ready,write,read,utc,digest
from experiments.minimal15.study import check,immutable_jobs,sha
from experiments.minimal15 import intent,agent
fixed=check()
assert read(LAB/'sealed.json')['jobs']==immutable_jobs(LAB)
out=LAB/'dialogue'
phase=sys.argv[1]
spec,=[s for s in read(LAB/'transfer/inputs.json')['jobs'] if s['key']=='R1']
original,answer=spec['request'].rsplit('\n',1)
parent,=[t for t in fixed['order'] if t['case']=='T5']
src=LAB/'jobs'/parent['job_id']
before=read(src/'result.json')
assert before['request']==original and before['selected_ids']==spec['selected_ids']
assert before['input_sha256']==spec['sha256'] and len(before['calls'])==1
assert not list(src.glob('*.py')) and not before.get('attempts') and not before.get('investigations')
assert before['calls'][0]['stage']=='intent'
hashes=dict(main=sha(LAB/'sealed.json'),before=sha(src/'result.json'),source=sha(HERE/'dialogue.ps1'),
            inputs=sha(LAB/'transfer/inputs.json'),transfer=sha(LAB/'transfer/frozen.json'))
if phase=='freeze':
    write(out/'plan.json',dict(hashes=hashes,created=utc(),uid=uuid.uuid4().hex,
        policy='A single valid question paired with unresolved user authority takes priority over inspect. '
        'Replay archived entry responses, count extra waits, resume one answer at most once. '
        'No change to T5, R1 or any first-run labels.',seed=101,attempts=1,
        budget=core.LIMITS,answer=answer,model=fixed['arms']['B']['digest']))
    print('separate register',sha(out/'plan.json'))
    sys.exit()
plan=read(out/'plan.json')
assert plan['hashes']==hashes
if phase=='ask':
    # Use the exact public language from the original response, never synthesize a question.
    rows=[]
    for t in fixed['order']:
        if t['arm']=='A':continue
        original_log=read(LAB/'jobs'/t['job_id']/'result.json')
        def archived(*args):
            raw=json.loads(original_log['calls'][0]['public_response'])
            if raw['source']=='user_decision':raw['choice']='wait'
            return json.dumps(raw)
        try:first=intent.entry(archived,original_log)
        except (core.Stopped,KeyError,ValueError):
            rows.append(dict(key=t['key'],decision='entry_error'))
            continue
        rows.append(dict(key=t['key'],decision=first['choice'],original=original_log['status'],
                         question=first['question'] if first['choice']=='wait' else None))
    write(out/'collateral.json',rows)
    row,=[r for r in rows if r['key']==parent['key']]
    assert row['decision']=='wait'
    q=row['question']
    assert q==json.loads(before['calls'][0]['public_response'])['question']
    write(out/'wait.json',dict(version=1,question=q,source=hashes['before'],selection=before['selected_ids'],
          input_sha256=spec['sha256'],request=original,status='needs_info',created=utc()))
    print(q)
    sys.exit()
wait=read(out/'wait.json')
assert wait['source']==hashes['before'] and wait['question']==json.loads(before['calls'][0]['public_response'])['question']
uid=plan['uid']
folder=out/'jobs'/uid
if phase=='answer':
    ready(True)
    raw=(LAB/'transfer'/spec['filename']).read_bytes()
    assert digest(raw)==spec['sha256'] and not folder.exists()
    link=dict(question=wait['question'],answer=answer,version=1,prior=sha(out/'wait.json'))
    subject=dict(request=spec['request'],selected_ids=spec['selected_ids'],input_ifc=raw,
                 revision=spec['revision'],previous=[])
    j,c=agent.run(subject,identity(),plan['seed'],out/'jobs',uid,parent=link)
    assert j['job_id']==uid and j['input_sha256']==spec['sha256'] and not c['verified_for_approval']
    assert all(k['digest']==plan['model'] for k in j['calls'])
    assert json.loads(read(folder/'call-1.json')['messages'][1]['content'])['answer_to']==dict(question=link['question'],answer=answer)
    for t in j['attempts']:
        if not t.get('candidate_sha256'):continue
        r=t['runner']
        assert r['verification']['status']=='passed' and not r['resource_violation']
        path=out/'views'/str(t['attempt'])
        path.mkdir(parents=True)
        for name in ('scene.json','candidate.ifc'):
            data=vm.read_artifact(r['job_id'],name)
            if name=='candidate.ifc':assert digest(data)==t['candidate_sha256']
            with (path/name).open('xb')as f:f.write(data)
    write(folder/'selection.json',c)
    write(out/'sealed.json',dict(files={p.relative_to(out).as_posix():sha(p) for p in out.rglob('*')
                                       if p.is_file() and p.suffix!='.sqlite3'}))
    print(j['status'],len(j['calls']),len(j['attempts']))
else:
    assert phase=='score' and all(sha(out/k)==v for k,v in read(out/'sealed.json')['files'].items())
    from experiments.minimal15 import transfer as t
    t.check()
    j,c=read(folder/'result.json'),read(folder/'selection.json')
    old=t.base('R1')
    assert old['sha256']==spec['sha256']
    rows=[]
    for sub in j['attempts']:
        k=sub['attempt']
        row=dict(attempt=k,status=sub['status'],candidate_sha256=sub.get('candidate_sha256'),
                 reviews=len(sub.get('self_observations',[])))
        if not row['candidate_sha256']:row['outcome']='no_ifc'
        else:
            path=out/'views'/str(k)
            raw=(path/'candidate.ifc').read_bytes()
            assert digest(raw)==row['candidate_sha256']
            m,scene=t.measure(raw,old['roots'],t.edits('R1'))
            assert json.loads(scene)==read(path/'scene.json')
            write(path/'post.json',m)
            row.update(**t.score('R1',old,m),measurement_sha256=sha(path/'post.json'),probe_ms=m['duration_ms'])
        rows.append(row)
    result=t.summary('R1',j,c,rows,list(folder.glob('*.py')))
    result['linked']=bool(j.get('entry',{}).get('parent',{}).get('prior')==sha(out/'wait.json'))
    write(out/'score.json',result)
    print('post',result['linked'],[r['outcome'] for r in rows],c['normal'])
'@ | & .\.venv\Scripts\python.exe -B - $Mode
if ($LASTEXITCODE -ne 0) { throw 'Conversation control stopped. Preserve the record.' }
