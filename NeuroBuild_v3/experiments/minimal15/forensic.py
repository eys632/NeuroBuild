"""Read-only archive audit for study 15. No model call, new geometry or code execution."""
from collections import Counter
import argparse
import csv
import io
import json

from .protocol import LAB, OLD, ROOT, read, digest
from experiments.minimal14 import blind_score as prior

OUT=LAB/'forensic'
TABLES=OLD/'summary/ABCD-60'
THIRTEEN=OLD.parent/'experiment13'
ROLES={'unresolved selection role','selected reference changed','no measured change to designated target'}
SUMMARY='uncorroborated summary magnitude '
FOCUS=('A-4-202','D-4-202','D-5-101','D-5-202','D-5-303','D-2-101','D-2-202','D-3-303','T-1','T-3','T-5')


def require(ok, why):
    if not ok:raise ValueError(str(why))


def compact(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)


def signature(value):
    return digest(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode())


def mesh(measured):
    hashes=sorted(m['triangle_hash'] for m in measured['items'].values() if m.get('triangle_hash'))
    require(hashes,'no triangle hashes')
    return signature(hashes)


def file_hash(path):
    return digest(path.read_bytes())


def dump_csv(rows):
    out=io.StringIO(newline='')
    writer=csv.DictWriter(out,fieldnames=list(rows[0]))
    writer.writeheader()
    for row in rows:
        writer.writerow({k:compact(v) if isinstance(v,(dict,list)) else v for k,v in row.items()})
    return out.getvalue().encode('utf-8-sig')


def emit(path,data,check=False):
    if not isinstance(data,bytes):
        data=json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2).encode()
    if check or path.exists():
        require(path.read_bytes()==data,path)
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(data)


def immutable():
    checked=read(OLD/'evidence-sha256.json')
    for p,h in checked.items():
        require(file_hash(OLD/p)==h,p)
    freeze=read(OLD/'frozen.json')
    require(file_hash(OLD/'frozen.json')==(OLD/'frozen.sha256').read_text(),'study seal')
    for k,h in freeze['sources'].items():
        require(file_hash(ROOT/k)==h,k)
    for base in (OLD,OLD/'transfer'):
        seal=read(base/'sealed.json')
        require(seal['freeze']==file_hash(OLD/'frozen.json'),base)
        for p,h in seal['jobs'].items():require(file_hash(base/p)==h,p)
    for table in ('jobs','attempts','review_chain'):
        rows=read(TABLES/(table+'.json'))
        with (TABLES/(table+'.csv')).open(encoding='utf-8-sig',newline='')as f:
            kept=list(csv.DictReader(f))
        require(len(kept)==len(rows),table)
        for a,b in zip(rows,kept):
            for k in ('key','job_id','attempt','call','normal_met','outcome','status','effective','actual','model_action','ifc'):
                if k in a:require(('' if a[k] is None else str(a[k]))==b[k],(table,a['key'],k))
    return len(checked),freeze


def timeline(base,key,uid,job,record,chain,meshes):
    """Information state at return of each public model call and the next recorded action."""
    folder=base/'jobs'/uid
    trials={r['attempt']:r for r in record['attempts']}
    online={r['attempt']:r for r in job['attempts']}
    reviews={x['control']['call']:x for t in online.values() for x in t.get('self_observations',[])}
    emitted=[]
    generated=tokens=0
    for n,c in enumerate(job['calls'],1):
        path=folder/f'call-{n}.json'
        body=read(path)
        payload=json.loads(body['messages'][1]['content'])
        require(job['request']==payload['request'] and job['model']['digest']==c['digest'],(key,n))
        if 'requests_sha256' in record:
            require(record['requests_sha256'][path.name]==file_hash(path),(key,n,'payload'))
        generated+=c['eval_count']
        tokens+=c['eval_count']+(c.get('prompt_tokens') or 0)
        left=dict(c['remaining'],submissions=job['attempt_limit']-sum(
            v['stage'] in ('submit','repair') for v in job['calls'][:n]))
        require(left['calls']==job['limits']['model_calls']-n and
                left['generated']==job['limits']['generated_tokens']-generated and
                left['total']==job['limits']['total_tokens']-tokens,(key,n,'reserve'))
        a=c['attempt']
        review=reviews.get(n)
        next_stage=job['calls'][n]['stage'] if n<len(job['calls']) else job['status']
        row=dict(key=key,call=n,attempt=a,stage=c['stage'],input_path=path.relative_to(OLD).as_posix(),
            input_sha256=file_hash(path),given_keys=list(payload),answer=c['public_response'],
            begin_ms=c['begin_ms'],end_ms=c['end_ms'],duration_ms=c['duration_ms'],remaining=left,
            next_stage=next_stage,actual=next_stage,after_design=None,review=None)
        if c['stage'] in ('submit','repair'):
            submission=online.get(a,{})
            row['after_design']=dict(status=trials[a]['status'],source=submission.get('code_sha256'),
                executed=submission.get('executed_sha256'),error=submission.get('error'),
                candidate=submission.get('candidate_sha256'),runner=submission.get('runner',{}).get('job_id'))
        if c['stage']=='observe':
            require(review and review['control']['remaining']==c['remaining'],(key,n,'review'))
            t=online[a]
            pub=json.loads(c['public_response'])
            require(pub['action']==review['action'] and pub['evidence']==review['evidence'],(key,n,'public'))
            cid=t['candidate_sha256']
            require(payload.get('candidate',payload.get('execution',{}).get('current_candidate'))==cid,(key,n,'candidate'))
            actual=review['control']['actual']
            if base==OLD:
                step=chain[(key,n)]
                require(step['ifc']==cid and step['next_stage']==(next_stage if n<len(job['calls']) else None)
                    and step['call_sha256']==file_hash(path) and step['model_action']==pub['action']
                    and step['effective']==review['effective'],(key,n,'chain'))
                actual=step['actual']
            row['actual']=actual
            warnings=review.get('unknown',[])
            row['review']=dict(candidate=cid,mesh=meshes[a],outcome=trials[a]['outcome'],
                 reported_role=pub.get('role'),role=review.get('role'),source=review.get('role_source'),
                 action=pub['action'],effective=review['effective'],first_reason=review['control']['reason'],
                 warnings=warnings,violations=review.get('violations',[]),
                 role_warning=any(t in ROLES for t in warnings),
                 summary_warning=any(t.startswith(SUMMARY) for t in warnings),
                 checks=pub.get('checks',pub.get('coverage')),magnitudes=review.get('magnitudes'),
                 online_probes=t['measurement']['job_ids'],given=payload)
        emitted.append(row)
    require(len(reviews)==sum(r['review'] is not None for r in emitted),(key,'reviews'))
    return emitted


def trial(base,key,spec,job_id,record,viewer,chain):
    folder=base/'jobs'/job_id
    job=read(folder/'result.json')
    selection=read(folder/'selection.json')
    require(job['job_id']==job_id and job['request']==spec['request'] and job['selected_ids']==spec['selected_ids']
        and job['input_sha256']==spec['sha256'] and job['revision']==spec['revision'],key)
    require(not selection['verified_for_approval'] and not job['verified_for_approval'],(key,'approval'))
    if base==OLD:
        require(record['result_sha256']==file_hash(folder/'result.json') and
                record['selection_sha256']==file_hash(folder/'selection.json'),(key,'job hashes'))
        require(record['request']==viewer['request']==job['request'] and
                viewer['jobId']==job_id and viewer['selectedIds']==job['selected_ids'],key)
    else:
        require(file_hash(base/spec['filename'])==spec['sha256'],key)
    meshes={}
    real=[]
    for i,r in enumerate(record['attempts'],1):
        require(r['attempt']==i,key)
        t=next((t for t in job['attempts'] if t['attempt']==i),None)
        if t:
            for field,name in [('code_sha256','code'),('executed_sha256','executed')]:
                if field in t:require(file_hash(folder/f'{name}-{i}.py')==t[field],(key,i,name))
        if viewer:
            v=viewer['attempts'][i-1]
            require(v['n']==i and v['score']==r['outcome'],(key,i,'scene verdict'))
        cid=r.get('ifc',r.get('candidate_sha256'))
        if not cid:continue
        require(t and t['candidate_sha256']==cid and t['runner']['verification']['status']=='passed',key)
        view=r['view'] if base==OLD else f"{record['summary']['case']}-{i}"
        fd=base/'views'/view
        m=read(fd/'measured.json')
        require(cid==file_hash(fd/'candidate.ifc')==m['sha256'] and
                file_hash(fd/'measured.json')==r['measurement_sha256'] and
                m['input_sha256']==job['input_sha256'],(key,i,'artifacts'))
        scene_hash=file_hash(fd/'scene.json')
        if viewer:
            require(v['frame']['hash']==cid and v['frame']['sceneHash']==scene_hash==m['scene_sha256']
                    and t.get('self_observations',[])==v['assessment']['decisions']==r['self_review'],(key,i,'viewer'))
            meshes[i]=mesh(m)
        else:
            require(m['original_scene_sha256']==scene_hash,(key,i,'transfer scene'))
            meshes[i]=signature([x.get('world') for x in m['items'].values()]) if all('world' in x for x in m['items'].values()) else None
        real.append(dict(attempt=i,ifc=cid,mesh=meshes[i],met=r['outcome']=='met',outcome=r['outcome']))
    r=record if base==OLD else record['summary']
    chosen=next((a for a in real if a['attempt']==selection['selected']),None)
    require(r['normal']==selection['normal'] and r['selected']==selection['selected'],key)
    if viewer:require(viewer['selection']['normal']==selection['normal'] and
        viewer['selection']['chosen']==selection['selected'],(key,'viewer choice'))
    ever=any(t['met'] for t in real)
    kept=bool(chosen and chosen['met'])
    normal=selection['normal']
    state=('no_met' if not ever else 'not_chosen' if not kept else 'held' if not normal else 'delivered')
    summary=dict(key=key,case=r['case'],arm=r.get('arm','T'),job_id=job_id,request=job['request'],
                 selected_ids=job['selected_ids'],revision=job['revision'],source=job['input_sha256'],
                 first=record['attempts'][0]['outcome'],first_valid=real[0]['outcome'] if real else None,
                 ever_met=ever,chosen=selection['selected'],chosen_ifc=chosen['ifc'] if chosen else None,
                 selected_met=kept,normal=normal,normal_met=kept and normal,state=state,
                 status=job['status'],reason=selection['reason'],error=job.get('error'),elapsed_ms=job['duration_ms'])
    require(r['normal_met']==summary['normal_met'],key)
    return dict(summary=summary,candidates=real,calls=timeline(base,key,job_id,job,record,chain,meshes))


def sensitivity(rows):
    """Only subtract named warnings from the saved set. Keep all violations and other conditions."""
    retained={}
    for option in ('all','without_role','without_summary','without_both'):
        selected=[]
        for r in rows:
            if r['action']!='finish' or r['violations']:continue
            remain=[w for w in r['warnings'] if not (
                (option in ('without_role','without_both') and w in ROLES) or
                (option in ('without_summary','without_both') and w.startswith(SUMMARY)))]
            if not remain:selected.append(r)
        retained[option]=dict(met=sum(t['outcome']=='met' for t in selected),
            miss=sum(t['outcome']!='met' for t in selected),
            ifcs=len({t['candidate'] for t in selected}),shapes=len({t['mesh'] for t in selected}),
            calls=[t['key']+'@'+str(t['call']) for t in selected])
    return retained


def counts(rows):
    return dict(n=len(rows),first=sum(r['first']=='met' for r in rows),
        valid=sum(bool(r['first_valid']) for r in rows),first_valid_met=sum(r['first_valid']=='met' for r in rows),
        ever=sum(r['ever_met'] for r in rows),chosen=sum(r['selected_met'] for r in rows),
        normal=sum(r['normal'] for r in rows),met=sum(r['normal_met'] for r in rows),
        miss=sum(r['normal'] and not r['selected_met'] for r in rows),
        states=dict(Counter(r['state'] for r in rows)))


def blind():
    """Audit original and standard seals, packet equality and fresh recomputation of old policies."""
    _,trials=prior.audit()
    labels={r['view']:r for r in read(THIRTEEN/'summary/ABCDE-75/attempts.json') if r['view']}
    totals={}
    for i,o,r,views in trials:
        arm=('30' if o['model']==prior.MODELS[0] else '27')+('-linked' if o['linked'] else '-legacy')
        t=totals.setdefault(arm,Counter())
        require(all(labels[v]['outcome']==labels[views[0]]['outcome'] for v in views),'inconsistent archive')
        k='met' if labels[views[0]]['outcome']=='met' else 'miss'
        t[k]+=1
        t['model_'+r['action']]+=1
        if r['action']=='finish':t['model_finish_'+k]+=1
        if r['system']['effective']=='finish':t['system_finish_'+k]+=1
    report=read(OLD/'blind/summary.json')
    for arm,t in totals.items():
        for kind in ('model','system'):
            for outcome in ('met','miss'):
                require(t[kind+'_finish_'+outcome]==report[arm]['unique'][kind][outcome+'_finish']['n'],arm)
    return {k:dict(v) for k,v in totals.items()}

def collect():
    n,freeze=immutable()
    require(file_hash(OLD/'base.ifc')==freeze['inputs']['sha256'],'base IFC')
    doc=(OLD/'viewer/index.html').read_text('utf8')
    view=json.loads(doc.split('id="records">',1)[1].split('</script>',1)[0])
    require(not view['archive'] and view['base']['hash']==freeze['inputs']['sha256'],'live viewer')
    index={x['key']:x for x in view['runs']}
    chain={(s['key'],s['call']):s for s in read(TABLES/'review_chain.json')}
    complete={j['key']:j for j in read(TABLES/'jobs.json')}
    stage={(j['key'],j['attempt']):j for j in read(TABLES/'attempts.json')}
    traces={}
    for item in freeze['order']:
        k=item['key']
        spec=dict(freeze['inputs']['jobs'][item['case']-1],sha256=freeze['inputs']['sha256'],revision=freeze['inputs']['revision'])
        record=read(OLD/'evaluation'/(k+'.json'))
        run=trial(OLD,k,spec,item['job_id'],record,index[k],chain)
        for field in ('job_id','ever_met','selected_met','normal','normal_met'):
            require(run['summary'][field]==complete[k][field],(k,field))
        require(complete[k]['first_outcome']==run['summary']['first'] and
                complete[k]['first_valid_outcome']==run['summary']['first_valid'],k)
        for x in run['candidates']:
            row=stage[(k,x['attempt'])]
            require(row['ifc']==x['ifc'] and row['mesh_hash']==x['mesh'] and row['outcome']==x['outcome'],k)
        traces[k]=run
    require(len(index)==len(complete)==len(traces)==len(freeze['order']),'run counts')
    require(len(chain)==sum(bool(row['review']) for t in traces.values() for row in t['calls']),'review count')
    tasks=[v['summary'] for v in traces.values()]
    valid=[r for v in traces.values() for r in v['candidates']]
    stats={'all':counts(tasks),'spatial':counts([t for t in tasks if t['case']<=3]),
           'explicit':counts([t for t in tasks if t['case']>3])}
    for arm in 'ABCD':stats[arm]=counts([v for v in tasks if v['arm']==arm])
    reviews=[]
    held=[]
    for k,t in traces.items():
        if t['summary']['arm'] not in ('C','D'):continue
        observations=[]
        for r in t['calls']:
            if r['review']:
                observations.append(dict(key=k,**{j:r[j] for j in ('attempt','call','remaining','next_stage','actual')},
                    **{j:v for j,v in r['review'].items() if j!='given'}))
        reviews+=observations
        if t['summary']['state']=='held':
            require(observations and observations[-1]['outcome']=='met' and observations[-1]['effective']=='hold',k)
            held.append(observations[-1])
    finish=[r for r in reviews if r['action']=='finish']
    both=[r for r in held if r['role_warning'] and r['summary_warning']]
    summary=dict(checked=n,study=file_hash(OLD/'frozen.json'),task_counts=stats,candidate_count=len(valid),
        distinct_ifcs=len({v['ifc'] for v in valid}),distinct_meshes=len({v['mesh'] for v in valid}),
        total_calls=sum(len(v['calls']) for v in traces.values()),total_reviews=len(chain),cd_reviews=len(reviews),
        cd_reviewed_ifcs=len({v['candidate'] for v in reviews}),cd_reviewed_meshes=len({v['mesh'] for v in reviews}),
        finishes=len(finish),requests_met=sum(v['outcome']=='met' for v in finish),
        controlled_met=sum(v['outcome']=='met' and v['effective']=='finish' for v in reviews),
        controlled_miss=sum(v['outcome']!='met' and v['effective']=='finish' for v in reviews),
        held=len(held),role=sum(v['role_warning'] for v in held),number=sum(v['summary_warning'] for v in held),
        both=len(both),both_ifcs=sorted({v['candidate'] for v in both}),sensitivity=sensitivity(finish),
        persisted=blind())
    for r in read(OLD/'transfer/summary.json'):
        number=r['case']
        k='T-'+str(number)
        spec=read(OLD/'transfer/inputs.json')['jobs'][number-1]
        record=read(OLD/f'transfer/evaluation/{number}.json')
        require(r==record['summary'],k)
        traces[k]=trial(OLD/'transfer',k,spec,r['job_id'],record,None,{})
    return traces,summary,tasks,reviews


def findings(s,traces):
    w=s['task_counts']
    checks=s['sensitivity']
    linked=s['persisted']['27-linked']
    lines=[
        '# 연구 15 · 실험 14의 기록 재현',
        '',
        f"실험 14의 보존 항목 {s['checked']:,}개와 동결 소스, 입력·공개 응답·선택·사후 채점, 관측과 실행 CSV 및 화면 내장 기록을 대조했다. 기존 60개 실행의 모델 호출 {s['total_calls']}개, 검토 {s['total_reviews']}개, 후보 {s['candidate_count']}개, IFC 바이트 {s['distinct_ifcs']}종, 월드 메시 지문 {s['distinct_meshes']}종이다. 새 호출이나 IFC 파싱은 하지 않았다. 아래의 충족과 미달은 모두 당시 개발용 사후 판정이다.",
        '',
        '| 범위 | 전체 | 첫 제출 충족 | 유효 IFC 존재 | 첫 IFC 충족 | 한 번 이상 충족 | 충족 선택 | 충족 전달 | 미달 전달 | 전달 중 미달 |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|'
    ]
    for k,v in w.items():
        ratio=str(v['miss'])+'/'+str(v['normal']) if v['normal'] else '계산 불가'
        lines.append('| '+' | '.join([k]+[str(v[i]) for i in ('n','first','valid','first_valid_met','ever','chosen','met','miss')]+[ratio])+' |')
    st=w['all']['states']
    lines+=['',
        f"공간·형상(1~3)과 수량·치수·이동 편집(4~5)을 구분했다. 요청별 상호배타적 분해는 적합 후보 없음 {st.get('no_met',0)}, 확보 후 선택 손실 {st.get('not_chosen',0)}, 적합 선택 후 미전달 {st.get('held',0)}, 적합 전달 {st.get('delivered',0)}건이다. jobs.csv의 state가 각각 no_met, not_chosen, held, delivered다. 첫 제출은 정적 오류도 포함한다.",
        '',
        '## C·D의 검토와 경고',
        '',
        f"실제 검토 {s['cd_reviews']}회(고유 IFC {s['cd_reviewed_ifcs']}종, 고유 메시 {s['cd_reviewed_meshes']}종)에서 종료 요청 {s['finishes']}회 중 충족 {s['requests_met']}, 미달 {s['finishes']-s['requests_met']}회였다. 제어 이후 충족 종료 {s['controlled_met']}, 미달 종료 {s['controlled_miss']}회였다. 적합한 최종 후보를 보류한 {s['held']}건의 마지막 검토에서 역할 경고 {s['role']}, 설명 수치 경고 {s['number']}, 두 가지 동시 발생 {s['both']}건이다. 동시 경고가 난 IFC는 {len(s['both_ifcs'])}종이다.",
        '',
        '| 보존 경고로 계산한 조건 | 남은 경고·확정 위반 없는 충족 검토 | 미달 검토 | 둘을 합친 고유 IFC | 고유 메시 |',
        '|---|---:|---:|---:|---:|']
    for k,t in zip(checks,('그대로','역할 가림','설명 수치 가림','두 경고 가림')):
        v=checks[k]
        lines.append(f"| {t} | {v['met']} | {v['miss']} | {v['ifcs']} | {v['shapes']} |")
    lines+=['',
        "이 표는 이미 저장된 finish의 unknown 중 분류에 해당하는 항목만 가린 단일 시점 민감도다. violations는 모두 유지했다. 새 검사를 실행하거나 제어 결정을 바꾸지 않았다. 같은 결과의 반복 출현과 사후 평가를 쓰므로 실제 안전성·개선 효과는 판단할 수 없다.",
        '',
        '## 원문과 시간 순서',
        '',
        '상세 시간순 자료는 traces.json에 있다. 각 호출에 입력 본문 상대 경로·해시, 당시 공개 답변, 설계 실행 여부, 검토 시 실제 전달 자료, 다음 호출과 실행, 남은 예산을 기록했다. 입력 파일 경로의 기준은 실험 14다. 남은 호출·생성·전체 토큰은 응답 시점 값을 독립 재계산했다. 조사·조회·시간은 응답 직후 기록을 보존했다. 사후 결과는 분석용으로만 붙였다. 전체 검토 조건·출처·모든 경고는 cd_reviews.csv에 있다.',
        '',
        '| 실행 | 원문 | 호출 순서 | 각 검토의 모델→제어→후속 동작(잔여 호출) | 최종 상태 |',
        '|---|---|---|---|---|']
    for k in FOCUS:
        t=traces[k]
        seq=' → '.join(r['stage'] for r in t['calls'])
        steps=' / '.join(f"{r['review']['action']}→{r['review']['effective']}→{r['actual']} ({r['remaining']['calls']})"
                            for r in t['calls'] if r['review']) or '검토 없음'
        lines.append(f"| {k} | {t['summary']['request']} | {seq} | {steps} | {t['summary']['status']} |")
    lines+=['',
        '- A-4-202와 D-4-202는 첫 코드를 정적 검사에서 거부하고 다음 제출에서 같은 이동과 개명을 만들었다. D는 선택물을 참조물로 분류하고 양의 크기 65cm 설명과 음의 이동량을 함께 처리하지 못했다.',
        '- D-5-101은 면적 표현에서 길이 수치가 추출됐고 D-5-202는 인용 근거에 실측이 충분히 연결되지 않았다. D-5-303은 종료했다. 같은 월드 메시 지문이어도 IFC와 실제 검토 입력이 달랐다.',
        '- D-2-101은 통행 질의의 무효한 두 끝점을 차단으로 해석해 적합 결과의 수정을 요청했다. D-2-202는 신규 객체가 없고 기준물이 1.3m 움직였다. 둘 다 제어가 보류했다. D-3-303은 물리 차감이 확인되지 않은 두 후보에서 제어가 종료를 차단하고 수정을 지시했다. 세 번째 제출은 Python 오류였다.',
        '- 전이 1은 로컬 축 이동을 사후 확인했으나 실시간 검토에서 월드 변위와 연결되지 않았다. 전이 3은 이름 교환이 사후 충족됐지만 이전 참조물 위반 추정이 남아 후보를 선택하지 않았다. 전이 5는 조사 코드를 먼저 실행하고 질문을 Python으로 제출해 정적 오류가 났다. 최종 질문이 늦었다.',
        '',
        '## 표준 입력 93종',
        '',
        f"14의 봉인된 표준 입력과 응답 372회를 대조했다. 30B 기존 계약은 {s['persisted']['30-legacy']['model_inspect_candidate']}/93 재조사, 연결 계약은 {s['persisted']['30-linked']['model_finish']}/93 종료였다. 27B 연결 계약 원응답은 충족 {linked['model_finish_met']}/{linked['met']}와 미달 {linked['model_finish_miss']}/{linked['miss']}, 같은 제어 적용 후 각각 {linked['system_finish_met']}/{linked['met']}와 {linked['system_finish_miss']}/{linked['miss']}였다. 14 실시간 C·D에는 이미 선택 목록이 비었을 때 none으로 고정하는 절차가 있었다.",
        '',
        '기록은 순서와 동작의 일치를 보여 준다. 필드 순서나 특정 표현이 행동 편향을 일으켰는지 이 회고만으로 알 수 없다. 미달 후보의 전달을 막는 것과 올바른 결과를 보류하는 비용은 별개로 평가해야 한다.'
    ]
    return ('\n'.join(lines)+'\n').encode()


def main(check=False):
    traces,summary,tasks,reviews=collect()
    for name,data in [('summary.json',summary),('traces.json',traces),('jobs.csv',dump_csv(tasks)),
                      ('cd_reviews.csv',dump_csv(reviews)),('findings.md',findings(summary,traces))]:
        emit(OUT/name,data,check)
    print(summary['task_counts']['all'],summary['cd_reviews'],summary['finishes'],
          [v['met'] for v in summary['sensitivity'].values()])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    main(parser.parse_args().check)
