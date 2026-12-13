"""Study 15. Freeze original-only interpretations, replay archived decisions, then score separately."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import json
import time

from . import intent
from .protocol import LAB,OLD,ROOT,HERE,MODEL,read,write,core,fingerprint,digest,identity,utc
from .forensic import require,file_hash,emit,dump_csv,mesh,signature,THIRTEEN

OUT=LAB/'replay'
BRANCHES=('old','scope','typed','both')
SEED=101


def original(case,frozen,seals):
    """Extract identical, previously measured originals offline. No candidate fields in the result."""
    spec=frozen['inputs']['jobs'][case-1]
    subject=dict(request=spec['request'],selected_ids=spec['selected_ids'],input_sha256=frozen['inputs']['sha256'])
    found=[]
    for o in frozen['order']:
        if o['case']!=case:continue
        folder=OLD/'jobs'/o['job_id']
        for filename in ('call-1.json','result.json'):
            path=folder/filename
            require(file_hash(path)==seals[path.relative_to(OLD).as_posix()],path)
        j=read(folder/'result.json')
        info=json.loads(read(folder/'call-1.json')['messages'][1]['content'])
        catalog=j['catalog']
        survey=j['survey']
        require(info['original']==catalog['input_sha256']==subject['input_sha256']==j['input_sha256'],'base mismatch')
        require(info['request']==subject['request'] and info['selected_guids']==subject['selected_ids'],'text drift')
        require(info['world_bounds']==survey['objects'] and info['metres_per_unit']==survey['scale'],'survey drift')
        require(info['available']==list(catalog['symbols']),'catalog drift')
        key=fingerprint([info,{k:v for k,v in catalog.items() if k not in ('job_id','duration_ms')},
                         {k:v for k,v in survey.items() if k!='probes'}])
        found.append((key,info,catalog,survey['probes']))
    require(len(found)==12 and len({a[0] for a in found})==1,'inconsistent original')
    key,info,catalog,probes=found[0]
    return dict(subject=subject,info=info,catalog=catalog,probes=probes,identity=key,matching_originals=len(found))


def scope_sources():
    # Only the scope-producing portion is frozen here. Replay and scoring code are frozen before deciding.
    prefix=(HERE/'replay.py').read_bytes().split(b'\n# END ORIGINAL SCOPE')[0]
    paths=[HERE/x for x in ('intent.py','units.py','protocol.py','forensic.py')]
    paths+=[OLD/'frozen.json',OLD/'sealed.json',OLD/'blind/sealed.json']
    return dict(prefix=digest(prefix),files={p.relative_to(ROOT).as_posix():file_hash(p) for p in paths})


def freeze():
    frozen=read(OLD/'frozen.json')
    require(file_hash(OLD/'frozen.json')==(OLD/'frozen.sha256').read_text(),'study drift')
    seals=read(OLD/'sealed.json')
    require(seals['freeze']==file_hash(OLD/'frozen.json'),'prior seal')
    require(file_hash(OLD/'base.ifc')==frozen['inputs']['sha256'],'base')
    require(frozen['inputs']==read(THIRTEEN/'frozen.json')['inputs'],'13/14 inputs differ')
    inputs=[original(i,frozen,seals['jobs']) for i in range(1,6)]
    write(OUT/'originals.json',inputs)
    plan=dict(sources=scope_sources(),inputs=file_hash(OUT/'originals.json'),model=MODEL,
              model_digest=frozen['arms']['D']['digest'],options=dict(core.OPTIONS,seed=SEED),
              cases=len(inputs),caps=[360,1100],calls_max=2*len(inputs),seconds_per_case=core.LIMITS['seconds'],
              branches=list(BRANCHES),standard_models=['qwen3-coder:30b','qwen3.5:27b'],
              handling='wait or invalid scope prevents finish in new branches. No retries or new geometry.')
    write(OUT/'plan.json',plan)
    emit(OUT/'plan.sha256',(file_hash(OUT/'plan.json')+'\n').encode())
    print('Scope frozen',file_hash(OUT/'plan.json'),len(inputs),'originals')


def verify():
    require(file_hash(OUT/'plan.json')==(OUT/'plan.sha256').read_text().strip(),'scope freeze')
    plan=read(OUT/'plan.json')
    require(plan['sources']==scope_sources() and plan['inputs']==file_hash(OUT/'originals.json'),'scope drift')
    return plan,read(OUT/'originals.json')


def make_body(system,payload,limit,schema):
    text=core.compact(payload)
    require(len(system.encode())+len(text.encode())+256+limit<=core.OPTIONS['num_ctx'],'context overflow')
    return dict(model=MODEL,stream=False,keep_alive='15m',
        messages=[dict(role='system',content=system),dict(role='user',content=text)],
        options=dict(core.OPTIONS,seed=SEED,num_predict=limit),format=schema)


def exchange(model,stage,body):
    before=time.monotonic()
    rec=dict(utc=utc(),stage=stage,digest=model.identity['digest'],body=body,input_hash=fingerprint(body),
             public_response='')
    try:
        response=model.request('/api/chat',body)
        require(response.get('done') and response['model']==MODEL,'incomplete model response')
        rec.update({k:response.get(k) for k in ('prompt_eval_count','eval_count','eval_duration','load_duration','done_reason')})
        rec['vram_bytes']=next(v['size_vram'] for v in core.residents(model) if v['digest']==rec['digest'])
        text=response['message']['content'].rpartition('</think>')[-1].strip()
        if '<think>' not in text:rec['public_response']=text
    except Exception as exc:
        rec['transport_error']=str(exc)[:240]
    rec['duration_ms']=round(1000*(time.monotonic()-before))
    return rec


def one_scope(model,case,source,plan):
    calls=[]
    def ask(stage,system,payload,limit,schema):
        n=len(calls)
        require(n<2 and limit==plan['caps'][n] and stage==('intent','lookup')[n],'unexpected dispatch')
        body=make_body(system,payload,limit,schema)
        sent=OUT/'sent'/f'{case}-{n+1}.json'
        done=OUT/'calls'/sent.name
        if not done.exists():
            require(not sent.exists(),'unresolved dispatch, stop')
            write(sent,dict(utc=utc(),input_hash=fingerprint(body)))
            write(done,exchange(model,stage,body))
        record=read(done)
        require(record['input_hash']==fingerprint(body)==read(sent)['input_hash']==fingerprint(record['body'])
                and record['digest']==plan['model_digest'],'dispatch drift')
        calls.append(record)
        if record.get('transport_error'):raise RuntimeError('inspect transport failure')
        if sum(c['duration_ms'] for c in calls)>=1000*plan['seconds_per_case']:
            raise core.Stopped('budget','scope time')
        if record.get('done_reason')!='stop':return ''
        value=record['public_response']
        obj=json.loads(value)
        if not isinstance(obj,dict) or set(obj)!=set(schema['required']):return ''
        return value
    result=dict(entry=None,intent=None,calls=calls,source=source['identity'])
    try:
        first=intent.entry(ask,source['subject'])
        result['entry']=first
        if first['choice']=='inspect_original':
            result['intent']=intent.refine(ask,first,source['info'],source['catalog'])
        result['state']='wait' if first['choice']=='wait' else 'interpreted'
    except (core.Stopped,IndexError,KeyError,TypeError,ValueError) as err:
        result.update(state='unresolved',error=str(err)[:280])
    return result


def scope():
    require(__debug__,'assertions required')
    plan,inputs=verify()
    model=identity()
    require(plan['model_digest']==model.identity['digest'] and 'thinking' not in model.identity['capabilities'],'identity')
    hashes={}
    for i,source in enumerate(inputs,1):
        record=one_scope(model,i,source,plan)
        path=OUT/f'{i}.json'
        write(path,record)
        hashes[path.name]=file_hash(path)
        print('scope',i,record['state'],len(record['calls']),'calls',flush=True)
    verify()
    write(OUT/'scope-sealed.json',dict(plan=file_hash(OUT/'plan.json'),records=hashes))


def scoped():
    plan,inputs=verify()
    seal=read(OUT/'scope-sealed.json')
    require(seal['plan']==file_hash(OUT/'plan.json'),'scope plan changed')
    records={}
    for n,source in enumerate(inputs,1):
        p=OUT/f'{n}.json'
        require(file_hash(p)==seal['records'][p.name],'scope altered')
        item=read(p)
        spec=source['subject']
        if item['intent'] is not None:
            require(intent.valid(item['intent'],spec['request'],spec['selected_ids'],spec['input_sha256']),'scope integrity')
        records[fingerprint([spec['request'],spec['selected_ids'],spec['input_sha256']])]=(n,item)
    require(len(records)==5,'missing scopes')
    return records

# END ORIGINAL SCOPE

def available(scope_record,source):
    """No grant, text interpretations or numeric conditions invented when entry stopped."""
    if scope_record['intent'] is not None:return scope_record['intent']
    subject=source['subject']
    data=dict(request=subject['request'],base=subject['input_sha256'],selection=subject['selected_ids'],
        clauses=intent.spans(subject['request']),permissions=[],requirements=[],additions='uncertain',
        warnings=['no original interpretation'],frames={},unresolved=True)
    data['seal']=fingerprint(data)
    return data


def live():
    from experiments.minimal14 import agent
    frozen=read(OLD/'frozen.json')
    seals=read(OLD/'sealed.json')['jobs']
    for spec in frozen['order']:
        if spec['arm'] not in ('C','D'):continue
        folder=OLD/'jobs'/spec['job_id']
        result=folder/'result.json'
        require(file_hash(result)==seals[result.relative_to(OLD).as_posix()],'live seal')
        job=read(result)
        require(job['linked'] and job['bounded']==frozen['arms'][spec['arm']]['bounded'],'live conditions')
        for t in job['attempts']:
            for review in t.get('self_observations',[]):
                n=review['control']['call']
                document=folder/f'call-{n}.json'
                require(file_hash(document)==seals[document.relative_to(OLD).as_posix()],'live input')
                body=read(document)
                given=json.loads(body['messages'][1]['content'])
                response=job['calls'][n-1]
                require(response['stage']=='observe' and response['attempt']==t['attempt'],'review key')
                raw=json.loads(response['public_response'])
                m=t['measurement']
                require(not m.get('secondary') and m['job_ids']==review['coverage'][0]['probes'],'measurement time')
                e,p=agent.linked_input(job['request'],job['selected_ids'],t,job['catalog']['frames'])
                require(all(given[k]==value for k,value in p.items()),'changed live evidence')
                require(given['untrusted_defaults']==job['plan'].get('proposed_defaults','')[:500],'defaults')
                require(all(raw[k]==review[k] for k in raw if k!='role') and raw['role']==review['reported_role'],'raw')
                meta=dict(group='live',source_key=spec['key'],attempt=t['attempt'],call=n,model=body['model'],
                    arm=spec['arm'],bounded=job['bounded'],remaining=response['remaining'],duration_ms=response['duration_ms'],
                    input_path=document.relative_to(OLD).as_posix(),input_hash=fingerprint(body),actual=review['control']['actual'],
                    prompt_tokens=response['prompt_tokens'],generation_tokens=response['eval_count'])
                yield meta,given,e,m,raw,review


def standards():
    from experiments.minimal14 import blind,blind_score
    _,archived=blind_score.audit()
    samples=blind.samples()
    for n,o,rec,views in archived:
        if not o['linked']:continue
        key=o['sample']
        p,e,m,ids=samples[key]
        require(ids==views and rec.get('parsed')==json.loads(rec['public_response']),'standard groups')
        meta=dict(group='standard-'+o['model'],source_key=key,attempt=None,call=n,model=o['model'],
            arm=None,bounded=False,remaining=None,duration_ms=rec['duration_ms'],
            input_path=f'blind/decisions/{n:03}.json',input_hash=rec['input_hash'],actual=None,
            prompt_tokens=rec['stats']['prompt_eval_count'],generation_tokens=rec['stats']['eval_count'],views=views)
        yield meta,p,e,m,rec['parsed'],rec['system']


def compare(meta,p,e,m,raw,archived,case,record,scope):
    from . import binding
    from experiments.minimal14 import agent,proof
    start=fingerprint([p,e,m,raw,scope])
    active=meta['group']=='live'
    old=agent.resolve_live(e,p,m,raw) if active else proof.resolve(e,p,m,raw)
    require(not p.get('coordinate_limitation'),'unhandled local clause')
    if active:
        for k,v in old.items():
            if k!='effective':require(v==archived[k],(meta['source_key'],'live evidence',k))
    else:require(old==archived,'standard not reproduced')
    same=proof.resolve(e,p,m,raw)
    adjusted=proof.resolve(e,p,m,dict(raw,role='none')) if not p['selection'] else same
    decisions={}
    for name in BRANCHES:
        if name=='old':
            value=dict(old,warnings=old['unknown'],checks=[])
        else:
            value=binding.evaluate(e,p,m,raw,scope,name in ('scope','both'),name in ('typed','both'),
                                   live_contract=active)
        pre=value['effective']
        if meta['bounded']:
            action,why=agent.bounded_update(dict(raw,**value),True,e,meta['remaining'])
        else:
            action,why=pre,value['reason']
        value.update(before_budget=pre,before_scope_gate=action,gate_reason=why,effective=action)
        if name=='old':
            require(action==archived['effective'],'baseline decision mismatch')
            if meta['bounded']:
                require(archived['before_budget_gate']==pre and archived['control']['reason']==why,'budget mismatch')
        elif scope.get('unresolved'):
            # Preserve checks, original role, and the pre-gate action even when no refined interpretation exists.
            value['warnings']=list(dict.fromkeys(value['warnings']+['no original interpretation']))
            value.update(effective='hold',gate_reason='interpretation pending, no user answer')
        value['new_warnings']=[w for w in value['warnings'] if w not in old['unknown']]
        value['gone_warnings']=[w for w in old['unknown'] if w not in value['warnings']]
        value['new_violations']=[w for w in value['violations'] if w not in old['violations']]
        value['gone_violations']=[w for w in old['violations'] if w not in value['violations']]
        decisions[name]=value
    require(fingerprint([p,e,m,raw,scope])==start,'mutated input')
    return dict(meta,case=case,request=p['request'],selection=p['selection'],ifc=e['id'],base=e['base'],
        raw=raw,packet=fingerprint(p),measurement=fingerprint(m),measurement_ids=m['job_ids'],
        interpretation=record['state'],scope_hash=scope['seal'],input_snapshot=start,decisions=decisions,
        empty_selection_only=dict(plain=same['effective'],corrected=adjusted['effective'],
            affected=not p['selection'] and raw['role']!='none',
            prior_warning=same['unknown'],remaining=adjusted['unknown']))


def rows():
    instances=scoped()
    inputs=verify()[1]
    observations=[]
    for source in (live,standards):
        for meta,p,e,m,raw,archive in source():
            key=fingerprint([p['request'],p['selection'],p['source']])
            case,saved=instances[key]
            scope=available(saved,inputs[case-1])
            require(intent.valid(scope,p['request'],p['selection'],p['source']),'unbound scope')
            observations.append(compare(meta,p,e,m,raw,archive,case,saved,scope))
    expected={'live':34,'standard-qwen3-coder:30b':93,'standard-qwen3.5:27b':93}
    require(dict(Counter(r['group'] for r in observations))==expected,'incomplete replay')
    return observations

def decision_sources():
    files=[HERE/f for f in ('replay.py','retrospective.md','binding.py','intent.py','units.py','protocol.py','forensic.py')]
    files+=[OLD/'evidence-sha256.json',THIRTEEN/'evidence-sha256.json']
    for name,h in read(OLD/'frozen.json')['sources'].items():
        require(file_hash(ROOT/name)==h,name)
    return {p.relative_to(ROOT).as_posix():file_hash(p) for p in files}


def decide():
    require(__debug__,'assertions required')
    sources=decision_sources()
    document=dict(scope=file_hash(OUT/'scope-sealed.json'),sources=sources,branches=list(BRANCHES),
                  groups=[34,93,93],models=read(OUT/'plan.json')['standard_models'])
    write(OUT/'decision-plan.json',document)
    data=rows()
    require(sources==decision_sources(),'source drift during replay')
    write(OUT/'decisions.json',data)
    write(OUT/'sealed.json',dict(scope=document['scope'],sources=sources,plan=file_hash(OUT/'decision-plan.json'),
        records={'decisions.json':file_hash(OUT/'decisions.json')}))
    print('sealed',len(data),'reviews',len(data)*len(BRANCHES),'decisions',file_hash(OUT/'sealed.json'))


def adjudicate(data):
    """Only invoked by the offline score command after checking all decision hashes."""
    old=read(OLD/'evidence-sha256.json')
    prior=read(THIRTEEN/'evidence-sha256.json')
    def verified(base,path):
        require(file_hash(base/path)==(old if base==OLD else prior)[path],path)
        return read(base/path)
    labels={r['view']:r for r in verified(THIRTEEN,'summary/ABCDE-75/attempts.json') if r['view']}
    output=[]
    for r in data:
        source=r['source_key']
        if r['group']=='live':
            result=verified(OLD,'evaluation/'+source+'.json')
            score=result['attempts'][r['attempt']-1]
            require(score['ifc']==r['ifc'] and score['attempt']==r['attempt'],'live target')
            view=score['view']
            measured=verified(OLD,'views/'+view+'/measured.json')
            unmet={s:[k for k,v in score['checks'][s].items() if not v]
                   for s in ('common','request_proxies','study_assumptions')}
        else:
            view=r['views'][0]
            score=labels[view]
            require(all(labels[v]['ifc']==r['ifc'] and labels[v]['outcome']==score['outcome'] for v in r['views']),'target')
            measured=verified(THIRTEEN,'views/'+view+'/measured.json')
            unmet=score['unmet']
        require(measured['sha256']==r['ifc'],'candidate drift')
        row={k:v for k,v in r.items() if k not in ('raw','decisions','empty_selection_only')}
        row.update(view=view,mesh=mesh(measured),raw=r['raw']['action'],role=r['raw']['role'],
            met=score['outcome']=='met',verdict=score['outcome'],unmet=unmet,
            assumption_only=bool(unmet['study_assumptions'] and not unmet['common'] and not unmet['request_proxies']),
            empty_role_correction=r['empty_selection_only']['affected'],
            empty_before=r['empty_selection_only']['plain'],empty_after=r['empty_selection_only']['corrected'])
        for name in BRANCHES:
            value=r['decisions'][name]
            row[name]=value['effective']
            for k in ('gate_reason','before_scope_gate','warnings','violations','new_warnings','gone_warnings',
                      'new_violations','gone_violations'):
                row[name+'_'+k]=value[k]
            row[name+'_states']=[v['state'] for v in value['checks']]
        row['views']=r.get('views',[view])
        output.append(row)
    return output


def unique(rows):
    return dict(reviews=len(rows),ifcs=len({r['ifc'] for r in rows}),meshes=len({r['mesh'] for r in rows}))


def metric(items,field):
    hits=[r for r in items if r[field]=='finish']
    meet=[r for r in hits if r['met']]
    miss=[r for r in hits if not r['met']]
    positive=sum(r['met'] for r in items)
    stats=dict(total=unique(items),met=positive,miss=len(items)-positive,
        actions=dict(Counter(r[field] for r in items)),met_finish=unique(meet),miss_finish=unique(miss),
        ended=len(hits),miss_given_finish=len(miss)/len(hits) if hits else None,
        assumption_only_misses=sum(r['assumption_only'] for r in miss),met_cases=dict(Counter(str(r['case']) for r in meet)))
    if field in BRANCHES:
        stats['changed']={label:dict(Counter(r['old']+' -> '+r[field] for r in items if r['met']==target))
                          for label,target in [('met',True),('miss',False)]}
        for k in ('warnings','new_warnings','gone_warnings','violations','new_violations','gone_violations'):
            stats[k]=dict(reviews=sum(bool(r[field+'_'+k]) for r in items),
                          counts=dict(Counter(v for r in items for v in r[field+'_'+k])))
        stats['first_reason']=dict(Counter(r[field+'_gate_reason'] for r in items))
    return stats


def summarize(items):
    metrics={k:metric(items,k) for k in ('raw',*BRANCHES)}
    metrics['interpreted_only']={k:metric([r for r in items if r['interpretation']=='interpreted'],k)
                                 for k in BRANCHES}
    metrics['typed_pre_gate']=metric(items,'typed_before_scope_gate')
    metrics['empty_selection_only']=dict(affected=sum(r['empty_role_correction'] for r in items),
        changed=sum(r['empty_before']!=r['empty_after'] for r in items),
        before=metric(items,'empty_before'),after=metric(items,'empty_after'))
    return metrics


def report(groups,costs):
    lines=['# 15 · 동일 후보와 원응답에 대한 네 가지 제어', '',
        f"원문 5개의 사전 해석은 총 {costs['calls']}회, {costs['ms']/1000:.3f}초, "
        f"입력 {costs['prompt']}, 생성 {costs['generated']}토큰이다. 별도 생성·VM 실행은 없다.",
        '각 행은 저장된 검토에 대한 단일 시점 결정을 비교한다. 이후의 재설계, 최종 선택, 실제 전달은 재현하지 않았다.',
        '충족·미달 종료 분모는 모두 전체 검토 횟수다. IFC와 형상은 충족 종료 내 고유 수다.','',
        '|표본|조건|충족 종료|미달 종료|종료 중 미달|IFC/형상|새 경고 발생 검토|새 위반 발생 검토|',
        '|---|---|---:|---:|---:|---:|---:|---:|']
    for group,stats in groups.items():
        for field in ('raw',*BRANCHES):
            d=stats[field]
            n=d['total']['reviews']
            hit=d['met_finish']
            miss=d['miss_finish']['reviews']
            bad=str(miss)+'/'+str(d['ended']) if d['ended'] else '계산 불가'
            lines.append(f"|{group}|{field}|{hit['reviews']}/{n}|{miss}/{n}|{bad}|{hit['ifcs']}/{hit['meshes']}|"+
                '|'.join(str(d[k]['reviews']) if k in d else '—' for k in ('new_warnings','new_violations'))+'|')
    lines+=['','## 교란 요인과 반례','']
    for group,d in groups.items():
        a=d['empty_selection_only']
        x=d['typed_pre_gate']
        lines.append(f"- {group}에서 빈 선택 역할을 none으로 바꿀 때 역할 정정 {a['affected']}회, 행동 변경 {a['changed']}회였다. "
                     f"사전 해석 대기를 적용하기 전 typed는 충족 {x['met_finish']['reviews']}회, 미달 {x['miss_finish']['reviews']}회 종료했다.")
    lines+=['','추가 경고는 이전 문구와 정확히 일치하지 않는 항목이다. 표현 변경도 포함한다. 동일한 과거 결과에 해석을 공유했고, '
            '원문 해석 미완료 시 신규 경로는 비종료로 남겼다. 해석 완료 하위군, 판정 전환, 새 경고·위반의 모든 빈도는 summary.json에 있다.',
            '표준 27B 검토에도 같은 30B의 사전 해석을 적용했다. 형상 및 속성 차이, 해석 실패와 제어의 결합 때문에 모델·요소별 인과효과를 확정할 수 없다.']
    return lines


def score():
    seal=read(OUT/'sealed.json')
    require(seal['scope']==file_hash(OUT/'scope-sealed.json') and seal['sources']==decision_sources()
            and seal['plan']==file_hash(OUT/'decision-plan.json'),'study drift')
    require(seal['records']=={'decisions.json':file_hash(OUT/'decisions.json')},'decision seal')
    saved=scoped()
    calls=[c for _,rec in saved.values() for c in rec['calls']]
    costs=dict(calls=len(calls),ms=sum(c['duration_ms'] for c in calls),prompt=sum(c['prompt_eval_count'] for c in calls),
               generated=sum(c['eval_count'] for c in calls),states={str(n):r['state'] for n,r in saved.values()})
    data=adjudicate(read(OUT/'decisions.json'))
    groups={k:summarize([r for r in data if r['group']==k]) for k in sorted({r['group'] for r in data})}
    lines=report(groups,costs)
    examples=[]
    for name in BRANCHES:
        for row in data:
            if (row[name]=='finish')!=row['met']:
                examples.append(dict(group=row['group'],key=row['source_key'],case=row['case'],call=row['call'],
                    condition=name,verdict=row['verdict'],old=row['old'],current=row[name],ifc=row['ifc'],view=row['view'],
                    unmet=row['unmet'],basis=row[name+'_gate_reason'],warnings=row[name+'_warnings'],
                    violations=row[name+'_violations']))
    lines+=['','## 미달 종료 전체','']
    misses=[e for e in examples if e['current']=='finish']
    for e in misses:
        issues=[k+' '+','.join(v) for k,v in e['unmet'].items() if v]
        lines.append(f"- {e['group']} {e['condition']} 호출 {e['call']} 후보 {e['view']} · "+' / '.join(issues))
    if not misses:lines.append('없음. 이 결과로 안전성을 입증하지는 못한다.')
    emit(OUT/'summary.json',dict(groups=groups,interpretation=costs))
    emit(OUT/'trials.csv',dump_csv(data))
    emit(OUT/'counterexamples.csv',dump_csv(examples))
    emit(OUT/'findings.md',('\n'.join(lines)+'\n').encode())
    print(costs)
    for g,d in groups.items():
        print(g,{k:(d[k]['met_finish']['reviews'],d[k]['miss_finish']['reviews']) for k in ('raw',*BRANCHES)})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    commands=dict(freeze=freeze,scope=scope,decide=decide,score=score)
    parser.add_argument('step',choices=tuple(commands))
    commands[parser.parse_args().step]()
