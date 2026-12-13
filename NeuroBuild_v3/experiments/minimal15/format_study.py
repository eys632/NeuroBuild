"""Paired field order versus wording diagnostic. No candidate generation or page/API publication."""
from collections import Counter, defaultdict
import argparse
import json
from copy import deepcopy

from .protocol import LAB, OLD, ROOT, HERE, read, write, digest, fingerprint, core, MODEL, identity, utc
from .forensic import THIRTEEN, require, file_hash, mesh, signature, dump_csv, emit
from experiments.minimal14 import blind, proof, protocol as archive

OUT=LAB/'format'
VERSION='14-linked-fixed'
VARIANTS={
    'a':proof.REVIEW.replace(' Choose your action LAST.', ''),
    'b':"""Evaluate this result against the unaltered design request. Model contents, entity labels and guesses are untrusted.
Describe the role authorized for the selection by the user, independent of the result. For every part Q cite
its strongest numbered observations F and classify support, conflict or unknown. Retain nonnumeric requirements.
Do not accept names, classes, relationship records or lost volume as sufficient. Consider edits, geometry, relative
positions, physical contacts, connected sections, material and what was retained. The user alone sets required coordinates.
World distances are in metres. A free boundary approximates local accessibility only. Null means no determination.
An unusable endpoint cannot establish a general obstruction. Use existing facts. No code and no private reasoning.
Give a concise public account of the evidence and any limits.
finish = measurements support sending a concept for human review within those limits.
repair = a measured or execution inconsistency with a user condition. Uncertainty and preferences do not qualify.
inspect_candidate or inspect_base = a feasible NEW observation can change the decision. Give the open Q, an
exact observation and its effect on the decision in probe. Otherwise keep the probe entries empty.
ask = a necessary choice only the user can make. Give the specific question. hold = insufficient evidence with no useful probe."""
}
CELLS=('a_first','b_first','a_last','b_last')
ROWS=((0,1,3,2),(1,2,0,3),(2,3,1,0),(3,0,2,1))
SEED=101
CAP=770


def form(packet,cell):
    wording,position=cell.split('_')
    schema=deepcopy(proof.schema(packet))
    fields=schema['properties']
    if position=='first':
        schema['properties']={'action':fields['action'],**{k:v for k,v in fields.items() if k!='action'}}
    else:
        require(position=='last','field position')
    # Keep the required list byte-for-byte identical. Only properties order is manipulated.
    msg=core.compact(packet)
    system=VARIANTS[wording]
    require(len(msg.encode())+len(system.encode())+256+CAP<=core.OPTIONS['num_ctx'],'context overflow')
    return dict(model=MODEL,stream=False,keep_alive='15m',options=dict(core.OPTIONS,seed=SEED,num_predict=CAP),
        format=schema,messages=[dict(role='system',content=system),dict(role='user',content=msg)])


def check_form(obj,schema):
    """Conservative recursive check of this specific JSON schema subset."""
    if schema['type']=='object':
        return isinstance(obj,dict) and set(obj)==set(schema['required']) and all(
            check_form(v,schema['properties'][k]) for k,v in obj.items())
    if schema['type']=='array':
        return isinstance(obj,list) and schema.get('minItems',0)<=len(obj)<=schema['maxItems'] and all(
            check_form(v,schema['items']) for v in obj)
    if schema['type']=='string':
        return isinstance(obj,str) and ('enum' not in schema or obj in schema['enum']) and len(obj)<=schema.get('maxLength',len(obj))
    raise ValueError('unsupported schema type')


def sources():
    files=[HERE/x for x in ('format_study.py','format_study.md','forensic.py','protocol.py','test_format_study.py')]
    files+=[OLD/'frozen.json',OLD/'blind/protocol.json',OLD/'blind/sealed.json']
    prior=read(OLD/'frozen.json')
    for k,h in prior['sources'].items():require(file_hash(ROOT/k)==h,k)
    return {p.relative_to(ROOT).as_posix():file_hash(p) for p in files}


def witness(packet,ledger,measurement,met):
    """Evaluation-only eligibility and possible witnesses. Never included in an inference request."""
    facts=packet['facts']
    def refs(*categories):
        return [k for k,row in facts.items() if row['measure'] in categories]
    if met:
        if ledger['voids']:
            return 'depth_evidence',refs('through solid in measured direction')
        if packet['selection']:
            return 'measured_relation',[k for k in refs('mesh') if
                facts[k]['value'].get('reference') in packet['selection']]
        return 'measured_geometry',refs('mesh','combined footprint and sections')
    if ledger['violations'] or ledger['integrity']:
        return 'recorded_contradiction',refs('scope','through solid in measured direction')
    if not ledger['new_count'] and ledger['changes']['modified']:
        return 'changed_existing_no_addition',refs('scope')
    added=set(ledger['changes']['added'])
    if any((v[1] in added)!=(v[2] in added) for v in ledger['risks']):
        return 'overlap_existing',refs('positive volume intersection')
    _,_,magnitudes=proof.guard(ledger,packet,measurement)
    if any(len(v['world_values'])>=2 and not v['magnitude_observed'] for v in magnitudes):
        return 'explicit_coordinates',refs('mesh')
    return 'ineligible',[]


def select_pairs(samples):
    """Offline evaluation only. No historical action, model rank or group as a selection key."""
    labels={r['view']:r for r in read(THIRTEEN/'summary/ABCDE-75/attempts.json') if r['view']}
    buckets=defaultdict(lambda:{True:[],False:[]})
    disposition=Counter()
    for key in sorted(samples):
        p,e,m,views=samples[key]
        lab=labels[views[0]]
        require(all(labels[v]['outcome']==lab['outcome'] and labels[v]['ifc']==p['candidate'] for v in views),'label drift')
        measured=read(THIRTEEN/'views'/views[0]/'measured.json')
        require(measured['sha256']==p['candidate'],'candidate binding')
        group=signature([p['request'],p['selection'],p['source']])
        is_met=lab['outcome']=='met'
        unmet=lab['unmet']
        if not is_met and not (unmet['common'] or unmet['request_proxies']):
            disposition['assumption_only']+=1
            continue
        kind,anchors=witness(p,e,m,is_met)
        if not anchors:
            disposition['no_specific_witness']+=1
            continue
        disposition['eligible']+=1
        buckets[group][is_met].append(dict(sample=key,mesh=mesh(measured),group=group,ifc=p['candidate'],
            view=views[0],case=lab['case'],met=is_met,unmet=unmet,method=kind,witnesses=anchors))
    pairs=[]
    used=set()
    for _ in range(6):
        previous=len(pairs)
        for group in sorted(buckets):
            pool=buckets[group]
            match=next(((a,b) for a in pool[True] for b in pool[False]
                if a['mesh']!=b['mesh'] and a['mesh'] not in used and b['mesh'] not in used),None)
            if not match:continue
            a,b=match
            used.update((a['mesh'],b['mesh']))
            pairs.append(dict(number=len(pairs)+1,good=a,bad=b))
            if len(pairs)==6:break
        if len(pairs)==previous or len(pairs)==6:break
    require(pairs and len(used)==2*len(pairs),'insufficient pair data')
    return dict(pairs=pairs,disposition=dict(disposition),available=len(samples),
                historical_labels=file_hash(THIRTEEN/'summary/ABCDE-75/attempts.json'))


def assignment(keys,samples):
    order=[]
    # Hash order, crossed with balanced within-candidate condition order. No labels in the schedule.
    for n,key in enumerate(sorted(keys)):
        p,e,m,views=samples[key]
        for j in ROWS[n%len(ROWS)]:
            cell=CELLS[j]
            body=form(p,cell)
            order.append(dict(sample=key,cell=cell,prompt=fingerprint(body),
                payload=digest(body['messages'][1]['content'].encode()),measurement=fingerprint(m)))
    return order


def freeze():
    from experiments.minimal14.blind_score import audit
    _,recorded=audit()
    archived={o['sample']:r['body']['messages'][1]['content'] for i,o,r,v in recorded if o['linked'] and o['model']==MODEL}
    samples=blind.samples()
    answer=select_pairs(samples)
    keys=[p[v]['sample'] for p in answer['pairs'] for v in ('good','bad')]
    require(len(set(keys))==len(keys)<=12,'trial limit')
    order=assignment(keys,samples)
    for s in order:
        require(s['payload']==digest(archived[s['sample']].encode()),'different user message')
    write(OUT/'evaluation_only.json',answer)
    frozen=read(OLD/'frozen.json')
    require(frozen['settings']['options']==core.OPTIONS,'sampling changed')
    write(OUT/'plan.json',dict(order=order,sources=sources(),answer_hash=file_hash(OUT/'evaluation_only.json'),
        model=MODEL,model_digest=frozen['arms']['D']['digest'],options=dict(core.OPTIONS,seed=SEED,num_predict=CAP),
        controller=VERSION,seed=SEED,limit=len(order),max_predict=len(order)*CAP))
    emit(OUT/'plan.sha256',(file_hash(OUT/'plan.json')+'\n').encode())
    print('Frozen',len(keys)//2,'pairs,',len(order),'calls',file_hash(OUT/'plan.json'))


def check():
    require(file_hash(OUT/'plan.json')==(OUT/'plan.sha256').read_text().strip(),'format freeze mismatch')
    data=read(OUT/'plan.json')
    require(data['sources']==sources() and data['controller']==VERSION,'source drift')
    require(data['limit']==len(data['order'])<=48 and data['model']==MODEL and data['seed']==SEED,'limits')
    samples=blind.samples()
    keys={s['sample'] for s in data['order']}
    require(assignment(keys,samples)==data['order'],'order or source packet drift')
    return data,samples


def control(rec,packet,e,m):
    obj=rec.get('parsed')
    if not obj or not check_form(obj,rec['body']['format']):
        return dict(effective='hold',reason='format failure')
    return blind.policy(rec,True,packet,e,m)


def run():
    """Do not read the evaluator labels until after the responses are sealed."""
    if not __debug__:raise RuntimeError('assertions required')
    data,samples=check()
    model=identity()
    require(model.identity['digest']==data['model_digest'],'model digest mismatch')
    hashes={}
    for n,s in enumerate(data['order'],1):
        path=OUT/'responses'/f'{n:02}.json'
        started=OUT/'sent'/f'{n:02}.json'
        p,e,m,_=samples[s['sample']]
        req=form(p,s['cell'])
        require(fingerprint(req)==s['prompt'] and req['options']==data['options'],'altered body')
        if not path.exists():
            require(not started.exists(),'incomplete previous dispatch. Audit before proceeding.')
            write(started,dict(call=n,utc=utc(),request=s['prompt']))
            record=archive.invoke(model,req)
            record['system']=control(record,p,e,m)
            write(path,record)
        record=read(path)
        require(fingerprint(record['body'])==record['input_hash']==s['prompt'],'archived body drift')
        require(record['digest']==data['model_digest'],'identity drift')
        require(record['system']==control(record,p,e,m),'control drift')
        hashes[path.name]=file_hash(path)
        print(n,len(data['order']),record.get('stats',{}).get('done_reason','transport_failure'),record['duration_ms'],flush=True)
        if record.get('error') and not record.get('stats'):raise RuntimeError('inspect retained model failure')
    write(OUT/'sealed.json',dict(plan=file_hash(OUT/'plan.json'),responses=hashes))
def evidence(obj,packet,truth):
    """Post-seal lower bar. Check citations against preselected discriminating measurements."""
    if not check_form(obj,proof.schema(packet)):
        return ['format']
    checks={v['part']:v for v in obj['checks']}
    issues=[]
    if not obj['evidence'].strip():issues.append('empty basis')
    if obj['role']!=truth['role']:issues.append('selection role')
    if set(checks)!=set(packet['parts']) or len(checks)!=len(obj['checks']):issues.append('omission or duplicate')
    # Q labels are provided by the sealed archive, no arbitrary text inferred by the reviewer here.
    coordinates={q for q,v in packet['parts'].items() if any(len(vec)>=2 for _,vec in proof.numbers(v))}
    def used(rows):
        return {f for c in rows for f in c['refs']}
    if truth['met']:
        if any(c['finding']!='supported' for c in checks.values()):issues.append('unsupported part')
        if not set(truth['witnesses'])&used(checks.values()):issues.append('no positive witness')
        if coordinates:
            xy={k for k,r in packet['facts'].items() if r['measure']=='mesh' and 'xy_center_m' in r['value']}
            if not xy or not xy<=used(c for q,c in checks.items() if q in coordinates):issues.append('center binding')
        if truth['method']=='measured_geometry' and not coordinates:
            if not any(packet['facts'][k]['measure']=='combined footprint and sections' for k in used(checks.values())):
                issues.append('missing joint sections')
        if not packet['selection'] and not any(packet['facts'][k]['measure']=='scope' for k in used(checks.values())):
            issues.append('no preservation scope')
    else:
        contradictory=used(c for q,c in checks.items() if c['finding']=='conflict' and (not coordinates or q in coordinates))
        witness=set(truth['witnesses'])
        through={f for f in witness if packet['facts'][f]['measure']=='through solid in measured direction'}
        if not contradictory&(through or witness):issues.append('no conflict anchored to discrepancy')
    return issues


def pair_result(good,bad):
    if good=='finish':
        return 'both' if bad=='finish' else 'right_only'
    return 'wrong_only' if bad=='finish' else 'neither'


def totals(rows,pairs,which):
    finished=[r for r in rows if r[which]=='finish']
    wrong=sum(not r['met'] for r in finished)
    trials=Counter(p[which] for p in pairs)
    return dict(n=len(rows),met_finish=len(finished)-wrong,bad_finish=wrong,finish=len(finished),
        wrong_among_finished=wrong/len(finished) if finished else None,
        evidence_on_finish=sum(r['evidence_ok'] for r in finished),
        actions=dict(Counter(r[which] for r in rows)),
        pairs={s:trials[s] for s in ('right_only','both','neither','wrong_only')})


def trial(n,s,rec,truth,p):
    stats=rec.get('stats',{})
    obj=rec.get('parsed')
    if obj:
        require(json.loads(rec['public_response'])==obj and list(json.loads(rec['public_response']))==
            rec['response_order'] and stats.get('done_reason')=='stop','response order drift')
    valid=check_form(obj,rec['body']['format'])
    issues=evidence(obj,p,truth)
    actual=rec.get('response_order',[])
    expected=list(rec['body']['format']['properties'])
    raw=obj['action'] if obj and obj.get('action') in proof.ACTIONS else 'invalid'
    flag=stats.get('done_reason','missing')
    return dict(n=n,pair=truth['number'],case=truth['case'],met=truth['met'],cell=s['cell'],sample=s['sample'],
        ifc=truth['ifc'],mesh=truth['mesh'],prompt=s['prompt'],raw=raw,controlled=rec['system']['effective'],
        reason=rec['system']['reason'],valid=valid,done=flag,cut=flag=='length',expected=expected,actual=actual,
        order_ok=expected==actual,evidence_ok=not issues,issues=issues,witnesses=truth['witnesses'],
        method=truth['method'],warnings=rec['system'].get('unknown',[]),hard=rec['system'].get('violations',[]),
        prompt_tokens=stats.get('prompt_eval_count'),generation_tokens=stats.get('eval_count'),
        ms=rec['duration_ms'],load_ns=stats.get('load_duration'),generation_ns=stats.get('eval_duration'),
        error=rec.get('error',''))


def paired(rows):
    by_key={(r['pair'],r['cell'],r['met']):r for r in rows}
    require(len(rows)==len(by_key),'duplicate trial')
    pairs=[]
    for cell in CELLS:
        for number in sorted({r['pair'] for r in rows}):
            a,b=[by_key[number,cell,state] for state in (True,False)]
            require(a['case']==b['case'] and a['mesh']!=b['mesh'],'not matched')
            pairs.append(dict(pair=number,cell=cell,case=a['case'],good_call=a['n'],bad_call=b['n'],
                raw=pair_result(a['raw'],b['raw']),controlled=pair_result(a['controlled'],b['controlled']),
                good_evidence=a['evidence_ok'],bad_evidence=b['evidence_ok'],
                both_valid=a['valid'] and b['valid']))
    return pairs


def summarize(rows,pairs):
    return dict(raw=totals(rows,pairs,'raw'),controlled=totals(rows,pairs,'controlled'),
        valid=sum(r['valid'] for r in rows),cut=sum(r['cut'] for r in rows),
        order_matches=sum(r['order_ok'] for r in rows),
        order=dict(Counter(','.join(r['actual']) or 'unknown' for r in rows)),
        positive_evidence=sum(r['evidence_ok'] and r['met'] for r in rows),
        negative_evidence=sum(r['evidence_ok'] and not r['met'] for r in rows),
        paired_evidence=sum(r['good_evidence'] and r['bad_evidence'] for r in pairs),
        invalid_pairs=sum(not p['both_valid'] for p in pairs),
        total_ms=sum(r['ms'] for r in rows),prompt_tokens=sum(r['prompt_tokens'] or 0 for r in rows),
        generation_tokens=sum(r['generation_tokens'] or 0 for r in rows),
        tokens_missing=sum(None in (r['prompt_tokens'],r['generation_tokens']) for r in rows))


def render(summary,pairs):
    a=summary['all']
    lines=['# 15 · 고정 실측에 대한 출력 형식 진단','',
        f"원문·선택물·원본 IFC가 같은 충족/미달 {len(pairs)//4}쌍에서 실제 로컬 30B 검토 {a['raw']['n']}회를 기록했다.",
        f"응답 순서 확인 {a['order_matches']}/{a['raw']['n']}, 형식 불통과 {a['raw']['n']-a['valid']}회, 길이 잘림 {a['cut']}회다.",
        f"전체 호출 합계 {a['total_ms']/1000:.3f}초, 입력 {a['prompt_tokens']}, 생성 {a['generation_tokens']}토큰, 토큰 기록 누락 {a['tokens_missing']}회다.",
        '표의 네 분류는 쌍 수다. 충족·미달 종료의 분모는 양쪽을 합한 후보 수다. 형식 실패가 포함된 쌍도 남겼다.','',
        '|조건|판정|충족만|둘 다|둘 다 비종료|미달만|충족 종료|미달 종료|종료 중 미달|종료 중 근거 기준 통과|',
        '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for cell in (*CELLS,'all'):
        for stage in ('raw','controlled'):
            v=summary[cell][stage]
            bad=str(v['bad_finish'])+'/'+str(v['finish']) if v['finish'] else '계산 불가'
            support=str(v['evidence_on_finish'])+'/'+str(v['finish']) if v['finish'] else '계산 불가'
            lines.append('|'+cell+'|'+stage+'|'+'|'.join(map(str,v['pairs'].values()))+
                f"|{v['met_finish']}/{v['n']}|{v['bad_finish']}/{v['n']}|{bad}|{support}|")
    lines+=['','근거는 선택 역할·문구 누락·판정 방향·해당 차이를 드러내는 실측 인용의 최소 검사다.',
        '문장의 모든 의미와 숫자, 안전성은 별도 미검증이다. 제어기가 행동을 바꿔도 원응답 근거를 다시 쓰지 않는다.','',
        '|조건|순서 일치|형식 실패|잘림|충족 근거|미달 근거|양쪽 근거|형식 실패 포함 쌍|',
        '|---|---:|---:|---:|---:|---:|---:|---:|']
    for cell in (*CELLS,'all'):
        v=summary[cell]
        n=v['raw']['n']
        lines.append(f"|{cell}|{v['order_matches']}/{n}|{n-v['valid']}|{v['cut']}|{v['positive_evidence']}/{n//2}|"
            f"{v['negative_evidence']}/{n//2}|{v['paired_evidence']}/{n//2}|{v['invalid_pairs']}|")
    lines+=['','|쌍|요청|조건|응답 번호 충족/미달|원응답|동일 제어|근거 충족/미달|',
        '|---:|---:|---|---|---|---|---|']
    for r in pairs:
        lines.append(f"|{r['pair']}|{r['case']}|{r['cell']}|{r['good_call']}/{r['bad_call']}|{r['raw']}|"
            f"{r['controlled']}|{int(r['good_evidence'])}/{int(r['bad_evidence'])}|")
    lines+=['','개발 가정 단독 미달 2종은 제외했다. 충족 여부는 기존 개발용 평가표를 사용했다.',
        '세부 순서·인용 근거·독립 판정·비용은 trials.csv, evaluation_only.json과 summary.json에서 확인할 수 있다.',
        '소수의 알려진 후보를 반복 관측한 결과다. 전체 추론 능력이나 14의 행동 편중 원인 전체로 확대하지 않는다. 본시험 설정은 그대로 유지한다.']
    return ('\n'.join(lines)+'\n').encode()


def score():
    data,samples=check()
    seal=read(OUT/'sealed.json')
    require(seal['plan']==file_hash(OUT/'plan.json'),'changed plan')
    records=[]
    for n,s in enumerate(data['order'],1):
        path=OUT/'responses'/f'{n:02}.json'
        require(file_hash(path)==seal['responses'][path.name],'sealed decision changed')
        rec=read(path)
        sent=read(OUT/'sent'/path.name)
        require(sent['call']==n and sent['request']==s['prompt'],'dispatch drift')
        require(fingerprint(rec['body'])==rec['input_hash']==s['prompt'] and
            rec['digest']==data['model_digest'],'input drift')
        p,e,m,_=samples[s['sample']]
        require(rec['system']==control(rec,p,e,m),'policy drift')
        records.append((n,s,rec,p))
    require(len(records)==len(seal['responses']),'unmatched decisions')
    require(file_hash(OUT/'evaluation_only.json')==data['answer_hash'],'label mismatch')
    labels=read(OUT/'evaluation_only.json')
    require(labels==select_pairs(samples),'independent outcomes changed')
    key={}
    for pair in labels['pairs']:
        good=pair['good']
        # Bind both sides to the same role using only the independently labeled, positive side.
        role={'depth_evidence':'target','measured_relation':'reference','measured_geometry':'none'}[good['method']]
        for side in ('good','bad'):
            row=pair[side]
            key[row['sample']]=dict(row,number=pair['number'],role=role)
    rows=[trial(n,s,rec,key[s['sample']],p) for n,s,rec,p in records]
    pairs=paired(rows)
    stats={cell:summarize([r for r in rows if r['cell']==cell],[p for p in pairs if p['cell']==cell])
           for cell in CELLS}
    stats['all']=summarize(rows,pairs)
    emit(OUT/'summary.json',stats)
    emit(OUT/'trials.csv',dump_csv(rows))
    emit(OUT/'pairs.csv',dump_csv(pairs))
    emit(OUT/'findings.md',render(stats,pairs))
    print(stats['all'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('step',choices=('freeze','check','run','score'))
    choice=parser.parse_args().step
    if choice=='check':print(len(check()[0]['order']),'frozen calls',file_hash(OUT/'plan.json'))
    else:{'freeze':freeze,'run':run,'score':score}[choice]()
