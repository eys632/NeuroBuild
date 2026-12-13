"""Post-seal comparison. The host joins verdict rows; geometry, residuals and mesh signatures run in the guest."""
import json
from . import repair as r
from .protocol import LAB, OLD, HERE, vm, digest, read, write, core, ready
from .evaluate_guest import INIT, bindings, run
from .evaluate import score as evaluate

WORK, require, check, sha = r.WORK, r.require, r.check, r.sha


def relative(path):
    return path.relative_to(WORK).as_posix() if path.is_file() else None


def flags(grade):
    f={}
    for group in ('common','request_proxies','study_assumptions'):
        f.update({group+'.'+k:v for k,v in grade.get(group,{}).items()})
    f.update(grade.get('required',{}))
    clear=[v for k,v in grade.get('conservative',{}).items() if k.endswith('_clear')]
    if clear:f['all_clear']=all(clear)
    f.update({k:v for k,v in grade.get('conservative',{}).items() if not k.endswith('_clear')})
    return f


def axes(base,m,judgment,p,prior,folder,raw):
    # Bind immutable VM observations as compressed data, never as Python source.
    code=INIT+bindings(original={k:base[k] for k in ('sha256','items')},base_sha256=p['payload']['original_hash'],
            m={k:m[k] for k in ('sha256','items')},values=judgment['observations'],case=p['case'],
            selected=p['payload']['selected_guids'],prior_norm=prior['norm_m'] if prior else None,
            kind='synthetic' if p['subset']=='new' else 'control')+(HERE/'repair_axes.py').read_text('utf8')
    require(len(code.encode())<=vm.MAX_CODE and digest(raw)==m['sha256']==judgment['candidate_sha256'],
            'wrong axes probe input')
    path=folder/'axes.json'
    if not path.exists():
        ready()
        out,result,_=run(code,raw)
        require(raw==result,'axes probe modified IFC')
        write(path,dict(job_id=out['job_id'],probe_ms=out['duration_ms'],program=digest(code.encode()),
                        sha256=m['sha256'],evidence=json.loads(out['stdout'])))
    answer=read(path)
    require(answer['program']==digest(code.encode()) and answer['sha256']==digest(raw),'different axes probe')
    return dict(answer['evidence'],axis_probe_ms=answer['probe_ms'])


def inspect(p,raw,blob,folder,prior=None):
    case=p['case']
    selected=p['payload']['selected_guids']
    base_folder=folder.parent/'baselines'/str(case)/digest(raw)
    if p['subset']=='new':
        from .repair_synthetic import assess
        t=assess(p,raw,blob,folder,base_folder)
    else:
        t=evaluate(case,raw,blob,selected,folder)
    item=dict(outcome=t['outcome'],protection=t['protection'],purpose=t['purpose'],audit=t['audited_met'],
              flags=flags(t['grade'] or {}),sha256=digest(blob),scene=relative(folder/'scene.json'),
              observations=t['observations'],misses=t['misses'],probe_ms=t['probe_ms'],
              error_m=None,norm_m=None,zero=None,trend='unknown',mesh=None,scene_original=relative(base_folder/'scene.json'))
    require(t['candidate_sha256']==digest(blob),'assessment identity')
    if t['grade'] is not None:
        item.update(axes(read(base_folder/'measured.json'),read(folder/'measured.json'),t,p,prior,folder,blob))
    return item


def control(expected,p,raw,folder):
    initial=inspect(p,raw,(WORK/'inputs'/p['key']/'failed.ifc').read_bytes(),folder)
    if p['subset']=='new':
        require(initial['zero'] is False and initial['outcome']=='failed','not a synthetic positive residual')
    else:
        old=expected[p['key']]
        require(initial['sha256']==old['candidate'] and all(initial[k]==old[k]for k in
            ('outcome','error_m','norm_m','flags','mesh')),'starting failure differs from experiment 17 '+p['key'])
    return initial


def check_history():
    """Public historical failures only. Diagnostics cannot run the model."""
    expectations=archive()
    for key,label,p,raw,bad,code in r.historical():
        before=inspect(dict(p,subset=label),raw,bad,WORK/'historical'/key)
        old=expectations[key]
        mismatch=[k for k in ('outcome','error_m','norm_m','flags','mesh') if before[k]!=old[k]]
        print(key,mismatch,flush=True)
        require(not mismatch and before['sha256']==old['candidate'],'control drift '+key)


def archive():
    manifest=read(r.prior.WORK/'grades.sha256.json')
    require(sha(r.prior.WORK/'summary.json')==manifest['summary.json'],'old summary drift')
    old=read(r.prior.WORK/'summary.json')['rows']
    require(all(row['before']==next(other['before'] for other in old if other['key']==row['key'])
                for row in old),'previous control mismatch')
    return {row['key']:row['before'] for row in old}


def log(row,p):
    folder=WORK/'jobs'/row['job_id']
    job=read(folder/'result.json')
    msg=p['payload']
    require(job['paired_replay']==row and job['input_sha256']==msg['original_hash']
            and job['selected_ids']==msg['selected_guids'] and job['request']==msg['request']
            and job['prior_candidate']==msg['failed_candidate_sha256'] and job['prior_code']==p['code_sha256']
            and job['candidate_only'] and not job['normal'] and not job['verified_for_approval']
            and len(job['calls'])<=1 and len(job['attempts'])<=1
            and len(list(folder.glob('call-*.json')))<=1,'budget, approval or identity drift')
    rec=next(iter(job['attempts']),{})
    call=next(iter(job['calls']),{})
    if (folder/'call-1.json').is_file():
        r.check_call(folder,row,p)
    if call:
        require(call['stage']=='repair' and call['context_length']==core.OPTIONS['num_ctx']
                and call['digest']==job['model']['digest']==read(WORK/'frozen.json')['model']['digest']
                and call['eval_count']<=row['cap'],'model identity or stage drift')
    code=folder/'code-1.py'
    if rec:
        source=core.public_code(call['public_response'])
        require(sha(code)==rec['code_sha256']==digest(source.encode()),'model code changed')
        require(job['space']==r.space.audit(source,rec.get('runner')),'tool evidence drift')
        if rec.get('runner'):
            wrapper=r.space.wrap if row['arm']=='T' else r.minimal.wrap
            require((folder/'executed-1.py').read_bytes()==wrapper(source).encode(),'execution wrapper drift')
    return job,rec,call,relative(code)


def compare(row,p,raw,initial):
    job,rec,call,code=log(row,p)
    old=initial['flags']
    runner=rec.get('runner') or {}
    msg=p['payload']
    valid=bool(rec.get('candidate_sha256') and runner.get('status')=='succeeded'
               and runner['verification']['status']=='passed' and not runner['resource_violation'])
    tel=job.get('space',{})
    item=dict(row,request=msg['request'],selected_ids=msg['selected_guids'],case=p['case'],
        input_sha256=digest(raw),status=job['status'],before=initial,after=None,
        scene_before=initial['scene'],scene_original=initial['scene_original'],scene_after=None,
        code_before=relative(WORK/'inputs'/row['key']/'prior.py'),code_after=code,
        first_code_sha256=p['code_sha256'],code_sha256=rec.get('code_sha256'),telemetry=tel,
        calls=len(job['calls']),model_requests=int((WORK/'jobs'/row['job_id']/'call-1.json').is_file()),
        prompt=call.get('prompt_tokens'),generated=call.get('eval_count'),inference_ms=call.get('duration_ms'),
        total_ms=job['duration_ms'],execution_ms=runner.get('duration_ms'),lookups=job['lookups'],
        vm_job=runner.get('job_id'),verified_ifc=valid,normal=False,candidate_only=True,
        error=rec.get('error') or job.get('error'),trend='unknown',lost=[],gained=[],loss_observed=False,
        recovered=False,outcome='unverified' if valid else 'no_ifc',
        duplicate=rec.get('code_sha256')==p['code_sha256'],same_ifc=None,same_mesh=None,
        tool_proposed=bool(tel.get('proposed')),tool_called=bool(tel.get('used')),
        arguments_accepted=bool(tel.get('accepted')),subjects_matched=None)
    if not valid or job['status']!='candidate_only':
        return item
    view=WORK/'views'/row['job_id']
    candidate=(view/'candidate.ifc').read_bytes()
    require(digest(candidate)==rec['candidate_sha256'],'candidate differs from runner record')
    after=inspect(p,raw,candidate,WORK/'grades'/row['job_id'],initial)
    if after['scene']:
        require(sha(WORK/after['scene'])==sha(view/'scene.json'),'reopened scene mismatch')
    same_mesh=(initial['mesh']==after['mesh'] if initial['mesh'] and after['mesh'] else None)
    item.update(after=after,scene_after=after['scene'],outcome=after['outcome'],trend=after['trend'],
                same_mesh=same_mesh,same_ifc=initial['sha256']==after['sha256'])
    if after['flags']:
        new=after['flags']
        lost=sorted(k for k,v in old.items() if v and not new.get(k))
        gained=sorted(k for k,v in new.items() if v and not old.get(k))
        item.update(lost=lost,gained=gained,loss_observed=True,
                    recovered=bool(after['audit'] and not lost and
                                   (initial['zero'] is None or (after['zero'] is not None and after['trend']!='up'))))
    if tel.get('accepted') and after.get('ids'):
        touched=[res.get('id') for e in tel['events'] if e['state']=='accepted' for res in e.get('results',[])
                 if isinstance(res,dict)]
        item['subjects_matched']=sorted(after['ids'])==sorted(str(k) for k in touched)
    return item


def counts(rows):
    used=[x for x in rows if x['tool_called']]
    accepted=[x for x in used if x['arguments_accepted']]
    controls=[x for x in accepted if x['subjects_matched']]
    return dict(assigned=len(rows),calls=sum(x['calls'] for x in rows),model_requests=sum(x['model_requests']for x in rows),
        valid=sum(x['verified_ifc'] for x in rows),recovered=sum(x['recovered'] for x in rows),
        trend={k:sum(x['trend']==k for x in rows)for k in ('down','same','up','unknown')},
        losses=sum(bool(x['lost']) for x in rows),assessed_losses=sum(x['loss_observed'] for x in rows),
        same={k:sum(x[k] is True for x in rows) for k in ('duplicate','same_ifc','same_mesh')},
        proposed=sum(x['tool_proposed'] for x in rows),invoked=len(used),accepted=len(accepted),
        matched=len(controls),called_position_met=sum((x['after'] or {}).get('zero') is True for x in used),
        called_recovered=sum(x['recovered'] for x in used),matched_recovered=sum(x['recovered'] for x in controls),
        **{k:sum(x[k] or 0 for x in rows) for k in ('total_ms','execution_ms','inference_ms','generated','prompt')})


def score(verify=False):
    plan=r.frozen()
    seal=read(WORK/'sealed.json')['files']
    check(WORK,seal)
    if verify:check(WORK,read(WORK/'grades.sha256.json'))
    expected=archive()
    starts={}
    rows=[]
    for row in plan['order']:
        p,raw=r.bound(row)
        key=row['key']
        if key not in starts:
            starts[key]=control(expected,p,raw,WORK/'grades'/('before-'+key))
        item=compare(row,p,raw,starts[key])
        rows.append(item)
        print(key,row['arm'],item['outcome'],item['trend'],item['recovered'],flush=True)
    table={label:{a:counts([x for x in rows if x['arm']==a and x['subset'] in subsets])
                  for a in r.ARMS} for label,subsets in dict(position=['position'],other=['other'],
                    main=['position','other'],auxiliary=['auxiliary'],new=['new']).items()}
    data=dict(rows=rows,totals=table)
    if verify:
        require(data==read(WORK/'summary.json'),'control results drifted')
    else:
        write(WORK/'summary.json',data)
        files=[WORK/'summary.json',WORK/'sealed.json',*(f for f in (WORK/'grades').rglob('*') if f.is_file())]
        write(WORK/'grades.sha256.json',r.hashes(WORK,files))
    check(WORK,seal)
    print('control complete',len(rows),flush=True)
