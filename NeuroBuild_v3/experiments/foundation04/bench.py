"""Data-only runner. One state per job. Every saved shape reopens in another job."""
import shutil
import uuid
from wire import HERE,read,save,encode,digest
from language import parse,bind,Problem
from process import run
from criteria import sequence,boundaries,allowed
from tasks import TASKS,PILOT

LABELS={'pass':'통과','transport':'호출 실패','syntax':'문법','order':'앞선 정의 위반',
        'types':'참조·자료형','range':'수치·자원 제한','guard':'유효 입력 오거부',
        'cad':'입체 생성','observer':'실측 실패','infrastructure':'실행 환경','initial':'최초 형상',
        'edit':'편집 형상','invalid':'무효 편집','blocked':'이전 저장본 없음'}


def job(root,script,inputs):
    code=uuid.uuid4().hex[:16]
    wd=root/'work'/code
    wd.mkdir(parents=True)
    shutil.copyfile(HERE/script,wd/script)
    if script=='worker.py':
        shutil.copyfile(HERE/'language.py',wd/'language.py')
        shutil.copyfile(HERE.parent/'foundation03/engine.py',wd/'engine.py')
    for file,data in inputs.items():
        if isinstance(data,bytes):
            with (wd/file).open('xb') as f:
                f.write(data)
        else:
            save(wd/file,data)
    meta=run(wd,script)
    save(wd/'job.json',meta)
    if meta['code'] or not meta['access_ok']:
        err=meta.get('error','exit '+str(meta['code']))
        if (wd/'console.log').exists():
            err+=' '+(wd/'console.log').read_bytes().decode(errors='replace')[-180:]
        return code,err
    return code,''


def snapshot(wd):
    return {p.name:digest(p.read_bytes()) for p in sorted(wd.iterdir())
            if p.name=='next.json' or p.suffix=='.brep'}


def state(root,case,origin,edit,params,initial):
    before=snapshot(origin.parent) if not initial else None
    raw=origin.read_bytes()
    key,err=job(root,'worker.py',{'document.json':raw,'edit.json':edit})
    wd=root/'work'/key
    row=dict(worker=key,edit=edit,p=params,input_hash=digest(raw),status='infrastructure',
             reason=err,flags={},ok=False,preserved=(initial or before==snapshot(origin.parent)))
    if err or not row['preserved']:
        return row
    log=read(wd/'engine-log.json')
    row.update(status=log['status'],reason=log.get('error',''),flags=log['flags'])
    if row['status']!='ok':
        return row
    doc=read(wd/'next.json')
    assert doc==dict(read(origin),inputs=params)
    files=snapshot(wd)
    assert set(files)=={k+'.brep' for k in doc['outputs']+['u']}|{'next.json'}
    row.update(files=files,status='observer')
    given={k:(wd/k).read_bytes() for k in files if k.endswith('.brep')}
    given['expected.json']=dict(case=case,p=params)
    obs,err=job(root,'observe.py',given)
    row.update(observer=obs,reason=err)
    if err:
        return row
    result=read(root/'work'/obs/'observation.json')
    assert all(v['sha256']==files[k+'.brep'] for k,v in result['objects'].items())
    fails=[x for x in result['metrics'] if not x['ok']]
    reason=' · '.join(f"{x['label']} {x['actual']} / 목표 {x['target']}" for x in fails[:2])
    row.update(status='ok' if result['pass'] else ('initial' if initial else 'edit'),
               ok=result['pass'],reason=reason or ('실측 충족' if result['pass'] else '실측 미달'))
    return row


def design(root,case,fmt,text,reorder=False,first_only=False):
    task=PILOT if case=='pilot' else TASKS[case]
    result=dict(syntax=False,types=False,cad=False,initial=False,valid=False,success=False,
                steps={},invalid=[],invalid_ok=None,reason='',stage='pass',first=None)
    def failure(stage,reason,step=None):
        if result['stage']=='pass':
            result.update(stage=stage,reason=reason,first=step)
    try:
        rows=parse(fmt,text)
        result.update(syntax=True)
        ordered=bind(rows,task['inputs'],task['outputs'],sort=reorder)
        assert not reorder or (rows!=ordered and dict(rows)==dict(ordered))
        result.update(types=True)
    except Problem as exc:
        failure(exc.stage,str(exc))
        return result
    doc=dict(inputs=task['inputs'],outputs=task['outputs'],commands=ordered)
    result.update(canonical=digest(encode(doc)))
    store=root/'document.json'
    save(store,doc)
    steps=result['steps']
    parents={None:store}
    def one(name,parent,edit,valid):
        params=dict(steps[parent]['p'] if parent else task['inputs'],**edit)
        assert allowed(case,params)==valid
        if parent not in parents:
            return dict(ok=False,p=params,edit=edit,status='blocked',reason='이전 저장본 없음',flags={})
        item=state(root,case,parents[parent],edit,params,parent is None)
        item['parent']=parent
        if 'files' in item and valid:
            parents[name]=root/'work'/item['worker']/'next.json'
        return item
    for name,parent,edit in sequence(case,task['inputs']):
        r=steps[name]=one(name,parent,edit,True)
        if not r['ok']:
            failure(r['status'],r['reason'],name)
        if first_only:
            break
    result.update(cad='files' in steps['start'],initial=steps['start']['ok'],
                  valid=all(r['ok'] for r in steps.values()))
    if not first_only:
        for near,parent,key,good,bad in boundaries(case):
            for value in bad:
                item=one(None,parent,{key:value},False)
                ref=steps[near]
                # Only a model-authored comparison that changes across this boundary counts.
                flips=[k for k,f in item['flags'].items() if not f['ok'] and ref['flags'].get(k,{}).get('ok')]
                ok=item['status']=='guard' and bool(flips) and item['preserved']
                if item['status']=='guard':
                    verdict='rejected' if ok else 'wrong_guard'
                elif 'files' in item:
                    verdict='accepted'
                else:
                    verdict=item['status']
                item.update(near=near,verdict=verdict,flips=flips,correct=ok)
                result['invalid'].append(item)
                if not ok:
                    failure('invalid',f'{key}={value} {verdict}',near)
        if result['invalid']:
            result['invalid_ok']=all(x['correct'] for x in result['invalid'])
    result.update(success=result['valid'] and result['invalid_ok'] is not False)
    return result
