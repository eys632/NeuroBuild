"""Read sealed, independently scored evidence. Do not import in a model or selection process."""
from collections import Counter

from experiments.minimal15.aggregate import ratio
from experiments.minimal16.authority import request_row as original_row, summary as original_summary
from experiments.minimal16.forensic import ROOT, read, verified, once, export, require, sha


LAB=ROOT/'runtime/generalization/experiment17'
TARGET=LAB/'summary'

# Descriptive text for final audit. Scoring remains in the unchanged legacy adjudicators.
ASSUMPTIONS={
    1:'두 단면 z=0.1, 1.0m의 윤곽과 높이 1.2m 이상을 개발 조건으로 뒀다.',
    2:'좌판 높이·면적, 인접 거리 0.8m 이하 및 경로는 대리지표다. 나란한 구간 0.4m 이상은 개발 가정이다.',
    3:'유효폭 0.75m, 최고점 1.9m 이상과 체적 균형 및 개구부 관계는 개발 조건이다.',
    4:'기존 평가의 변위·방향·이름 및 충돌 검사 기준을 사용했다.',
    5:'원형 단면의 절점 12개 이상, 원기둥 체적 상대오차 2% 이내를 개발 조건으로 뒀다.',
}

# Only an independently failed predicate on the same measured object can earn credit.
# An unrecognized diagnostic is not inferred from prose and remains unmatched.
RELATED={
    'connected_corner':'orthogonal_turn', 'neighbor':'adjacent', 'no_overlap':'no_overlap',
    'start_floor':'floor_contact', 'movement':'displacement', 'orientation':'rotation',
    'name':'name','archive':'name','new_name':'name','translation':'translated',
    'shift':'displacement','placement':'displacement','bottom_center':'center','center':'center',
    'y_aligned':'aligned','face_gap':'gap','support':'floor_contact','count':'count',
    'size':'size','radius':'radius','height':'height','storey':'storey',
}


def failed(details):
    return [name for group in ('common','request_proxies','required','conservative')
            for name,ok in details.get(group,{}).items() if ok is False]


def linked_conflicts(trace, physical, reference):
    """Conservative lower bound, never counts an unrelated veto or a lack of proof as a hit."""
    facts=trace.get('independent_details') or {}
    problems=failed(facts)
    proof=(trace['reviews'] or [{}])[-1].get('binding') or {}
    found=[]
    for p in proof.get('checks',[]):
        if p.get('state')!='conflict':
            continue
        rec=p.get('observed') or {}
        r=p.get('requirement') or {}
        metric=r.get('metric')
        uid=rec.get('observed_id')
        if not (uid and rec.get('valid') and rec.get('origin')=='independent' and
                rec.get('candidate')==trace['candidate'] and rec.get('original')==trace['input_sha256'] and
                rec.get('metric')==metric and r.get('quote') and r['quote'] in trace['request']):
            continue
        for issue in problems:
            name=issue
            ids=set(reference['allowed'])
            if issue.split('_')[0].isdigit():
                index,name=issue.split('_',1)
                geometry=facts.get('values',{}).get(index+'_geometry',{})
                ids={geometry.get('id')}
            elif name in ('size','center','radius','support','height','storey'):
                ids=set(physical.get('added_nonfeature',[]))
            elif name in ('connected_corner','no_overlap','count'):
                ids={'assembly'}
            if uid in ids and RELATED.get(name)==metric:
                found.append(dict(criterion=issue,object=uid,metric=metric,value=rec.get('value'),
                                  expected=r.get('expected'),quote=r['quote']))
    for breach in proof.get('violations',[]):
        for token in physical.get('actual',[]):
            if '/' not in token:
                continue
            uid,verb=token.split('/',1)
            if verb in reference['allowed'].get(uid,[]):
                continue
            if breach==f'outside scope {verb} {uid}':
                found.append(dict(criterion='outside_reference',object=uid,metric=verb))
    return found


def inventory_bound(witness,policy,trace,measurement,inventory):
    delta=measurement['details']['delta']
    edges=measurement['extra']['graph_additions']
    products=witness.get('full_inventory') or []
    if not (witness.get('original')==trace['input_sha256'] and witness.get('candidate')==trace['candidate']
            and witness.get('source')==policy.get('interpretation') and policy.get('valid')
            and witness.get('jobs')==measurement['job_ids'][:2] and witness.get('graph')
            and witness.get('added')==delta['added'] and witness.get('roots')==delta['new_roots']
            and witness.get('relations')==edges and witness.get('features')==[]
            and set(delta['new_roots'])==set(inventory)|{g['id'] for g in edges}
            and len(products)==len(inventory) and {v['id'] for v in products}==set(inventory)):
        return False
    for row in products:
        uid=row['id']
        if not (row['source'] and row['count_source'] and row['witness']
                and all(text and text in trace['request'] for text in row['source']+row['count_source'])
                and row['shape']==measurement['extra']['objects'].get(uid)
                and row['level']==inventory[uid]['storey']
                and row['links']==[g for g in edges if uid in g['links']]
                and row['contacts']==measurement['extra']['contacts'].get(uid)):
            return False
    return True


def release_audit(rec,history,trace,reference):
    """Distinguish policy release, proof type, and independent corroboration."""
    binding=(trace['reviews'] or [{}])[-1].get('binding') or {}
    policy=binding.get('object_proof') or {}
    phys=history.get('physical',{})
    m=rec['measurement']['details']
    added=m['delta']['added']
    items=m['candidate']['items']
    inventory={g:{k:items[g].get(k) for k in (
        'kind','name','feature','storey','property_links','closed','mesh','min','max','volume_m3')}
        for g in added}
    audit=[]
    for event in history.get('rejected',[]):
        p=event['proposal']
        proof=next((r for r in policy.get('rejections',[]) if r.get('proposal')==p),{})
        released=bool(proof.get('proven') or event['policy_discharged'])
        if p.get('op')=='create':
            known=set(phys['added_closed'])==set(phys['added_nonfeature']) and not phys['features']
            complete=all(o['mesh'] and o['closed'] and o['volume_m3'] and o['volume_m3']>0
                         and o['storey'] for o in inventory.values())
            graph_ok=phys['graph'] and not phys['unidentified_roots'] and not phys['deleted_roots']
            # Empty-create or a different, authorized addition must have an inventory proof
            # available when the model finished. Later adjudication is corroboration only.
            support=bool(proof.get('proven') and event['quote_bound']
                         and inventory_bound(proof.get('proof') or {},policy,trace,rec['measurement'],inventory)
                         and known and complete and graph_ok and bool(inventory)==reference['new']
                         and history['score']=='met' and not history['outside_reference']
                         and not history['reference_effect_absent'] and not history['reference_effect_unmeasured'])
        else:
            support=event['release_evidence']
        audit.append(dict(proposal=p,released=released,supported=bool(support),
                          policy=proof or event['policy_link'],unproven=released and not support))
    return inventory,audit


def request_row(job,log,traces,reference):
    row=original_row(job,log,traces,reference)
    row['reference']=reference
    scope=log.get('intent') or {}
    row['objects']=scope.get('objects')
    row['links']=scope.get('links')
    row['temporary']=scope.get('temporary')
    row['delivery']=None
    for h in row['history']:
        n=h['attempt']
        rec=log['attempts'][n-1]
        trace,=[t for t in traces if t['attempt']==n]
        proof=(trace['reviews'] or [{}])[-1].get('binding') or {}
        phys=h.get('physical',{})
        audit,inventory=[],{}
        if h['was_measured']:
            inventory,audit=release_audit(rec,h,trace,reference)
        h.update(release_audit=audit,inventory=inventory,role=proof.get('role_diagnostic'),
                 object_proof=proof.get('object_proof'),failed_tests=failed(trace['independent_details'] or {}),
                 unproven_release=any(r['unproven'] for r in audit))
        h['detected']=linked_conflicts(trace,phys,reference)
        h['bad']=h['score'] in ('failed','partial')
        h['hit']=bool(h['bad'] and h['detected'] and not h['normal']
                      and trace['last_effective'] in ('hold','repair','ask','inspect'))
        if not h['normal']:
            continue
        checks=trace['independent_details'] or {}
        measurement=rec.get('measurement') or {}
        details=measurement.get('details') or {}
        problems=[]
        if h['score']!='met':problems.append('미달 또는 미검증 전달')
        if row['missing_required'] or row['overgrant']:problems.append('과잉 또는 누락 권한')
        if h.get('outside_reference'):problems.append('원문 외 변경')
        if h.get('edits_outside_permissions'):problems.append('제안 허용 외 변경')
        if h['unproven_release']:problems.append('거절 근거 해소 불충분')
        if not phys or not phys['graph'] or phys['unidentified_roots']:
            problems.append('그래프·실측 추가 검토')
        row['delivery']=dict(key=row['key'],request=job['request'],original=job['input_sha256'],
            selected_ids=job['selected_ids'],job=job['job_id'],attempt=n,ifc=h['ifc'],
            link=f"views/{row['key']}-{n}/candidate.ifc",
            assumptions=checks.get('study_assumptions',{}),conservative=checks.get('conservative',{}),
            assumption_note=ASSUMPTIONS.get(job['case'],'개별 원문과 사전 고정 검사표의 허용오차 및 보존 조건 적용'),
            proposed_defaults=(scope.get('plan') or {}).get('proposed_defaults'),
            plan=row['plan'],source_scope=reference,allowed=row['permissions'],obligations=row['obligations'],
            candidate_delta=details.get('delta'),physical=phys,additions=inventory,rejected=audit,
            object_proof=h['object_proof'],checks=checks,policy=proof.get('checks',[]),
            role=h['role'],issues=problems,verdict=h['score'],
            unverified=dict(agent=measurement.get('unknown'),measurement=(measurement.get('extra') or {}).get('unknown'),
                post=(checks.get('unmet') or {}).get('unverified',[]),global_scope='시공성·구조 안전·법규·일반화'))
    measured=[h for h in row['history'] if h['was_measured']]
    row['old_release_rule']=row['released_without_proof']
    row['released_without_proof']=any(h['unproven_release'] for h in measured) if measured else None
    row['delivery_issues']=row['delivery']['issues'] if row['delivery'] else None
    require(job['normal']==bool(row['delivery']), 'missing final audit')
    return row


def summary(rows):
    report=original_summary(rows)
    attempts=[a for r in rows for a in r['history']]
    bad=[a for a in attempts if a['bad']]
    report['violation_found_and_blocked']=ratio(sum(a['hit'] for a in bad),len(bad))
    report['nondelivered_bad']=ratio(sum(not a['normal'] for a in bad),len(bad))
    report['role_mismatch']=[(r['key'],a['attempt']) for r in rows for a in r['history']
                             if (a['role'] or {}).get('mismatch')]
    report['deliveries_requiring_review']={r['key']:r['delivery_issues'] for r in rows if r['delivery_issues']}
    return report

def contrast(rows):
    both=[]
    for b in rows:
        if b['arm']!='V':
            continue
        v,=[r for r in rows if r['arm']=='W' and r['case']==b['case'] and r['seed']==b['seed']]
        require(all(v[k]==b[k] for k in ('request','source','revision','selected_ids','original_required')),
                'paired input changed')
        change={k:[b[k],v[k]] for k in ('entry','blocked','overgrant','missing_required','overgrant_used',
                'rejection_only_supported','selected_score','model','effective','normal') if b[k]!=v[k]}
        common=dict(V=b['key'],W=v['key'],matched_interpretations=bool(b['interpreted'] and v['interpreted']),
                    same_selected_ifc=bool(v['selected_ifc'] and b['selected_ifc']==v['selected_ifc']),
                    changes=change)
        for k in ('warnings','violations','excessive_permissions','required_omitted'):
            if b[k] is not None and v[k] is not None:
                old,new=set(b[k]),set(v[k])
                common[k]=dict(v_only=sorted(old-new),w_only=sorted(new-old),shared=sorted(old&new))
        both.append(common)
    return both


def collect():
    frozen=read(verified(LAB,'frozen.json',(LAB/'frozen.sha256').read_text('ascii').strip()))
    seal=read(LAB/'sealed.json')
    require(seal['freeze']==sha(LAB/'frozen.json'),'study seal')
    tab=read(TARGET/'metrics.json')
    require(tab['complete'] and tab['sealed_sha256']==sha(LAB/'sealed.json'),'missing aggregate seal')
    def rel(p):
        return p.relative_to(ROOT).as_posix()
    folder=LAB/'transfer'
    registered=read(verified(ROOT,rel(folder/'frozen.json'),frozen['sources'][rel(folder/'frozen.json')]))
    ref=rel(folder/'truth.json')
    truth=read(verified(ROOT,ref,registered['files'][ref]))
    jobs,trace=read(TARGET/'jobs.json'),read(TARGET/'trace.json')
    require(len(jobs)==len({j['key'] for j in jobs})==len(frozen['order'])==70,'incomplete trials')
    rows=[]
    for t in frozen['order']:
        key=t['key']
        j,=[x for x in jobs if x['key']==key]
        source='jobs/'+t['job_id']+'/result.json'
        log=read(verified(LAB,source,seal['jobs'][source]))
        lines=[r for r in trace if r['key']==key]
        require(lines and all(j[k]==t[k] for k in ('arm','seed','case','job_id','subset')),'mismatched jobs')
        rows.append(request_row(j,log,lines,truth[str(t['case'])]))
    pairs=contrast(rows)
    require(len(pairs)==35 and {r['key'] for r in trace}=={r['key'] for r in rows},'unmatched input')
    groups={name+'/'+a:summary([r for r in rows if r['arm']==a and (name=='all' or r['subset']==name or
                    name=='regression' and r['subset']!='unseen')])
            for a in 'VW' for name in ['all','regression',*sorted({r['subset'] for r in rows})]}
    return rows,dict(groups=groups,paired=pairs,sources={rel(p):sha(p) for p in [
        LAB/'frozen.json',LAB/'sealed.json',folder/'truth.json',TARGET/'jobs.json',TARGET/'trace.json',
        TARGET/'metrics.json']},notes=[
        '실행 봉인과 독립 채점 후의 해석 감사다. 후보 점수나 전달을 바꾸지 않는다.',
        '해석이 없으면 허용·필수 범위는 미평가다. 관측이 없으면 권한 행사도 미평가다. 분모는 eligible에 따로 둔다.',
        '원문별 GlobalId와 필드 단위다. 허용이 곧 치수·수량·공간 관계 충족을 뜻하지 않는다. 양쪽 모두 required를 의무로 본다.',
        'new는 개구부 피처를 포함한다. 두 경로의 new_count는 비피처 추가만 센다. void 권한, 실체 추가 권한, 둘을 합친 해석을 각각 대조했다.',
        '원문 기준 의무는 동결한 개발용 truth다. added_nonfeature는 제어 기준이고 added_closed는 닫힌 메시 증거다. void 관계 생성과 양의 차감 체적 증거도 구분한다.',
        '거절 사유 단독 보류는 선택된 충족 후보의 finish→hold와 경고·위반을 확인한 필요조건이다. supported는 권한 일치, 불변 필드·그래프와 실측 지지까지 요구한다. 다른 정책에서의 실제 전달을 보장하지 않는다.',
        '보호 그래프는 선택물의 이름·배치와 신규 루트를 제외한 비교다. 이름·배치와 신규 관계를 별도로 확인하며 근거가 약하면 해소를 인정하지 않는다.',
        '선택물이 주어인 create를 기존 객체의 속성으로 간주하지 않는다. 독립적으로 입증할 수 없는 해소는 released_without_proof에 따로 기록한다.',
        '권한 행사는 측정한 필드에 한한다. 검토 단서는 최종 선택물 기준이다. 두 군의 IFC가 다르면 검토 차이를 정책의 단독 인과 효과로 볼 수 없다.'])


if __name__=='__main__':
    data,report=collect()
    once(TARGET/'authority.json',data)
    once(TARGET/'authority.csv',export(data))
    once(TARGET/'authority-metrics.json',report)
    deliveries=[r['delivery'] for r in data if r['delivery']]
    attacks=[dict(key=r['key'],arm=r['arm'],case=r['case'],attempt=a['attempt'],ifc=a['ifc'],
                  outcome=a['score'],problems=a['failed_tests'],detected=a['detected'],hit=a['hit'],
                  reason=a.get('final_violations'),delivered=a['normal'])
             for r in data for a in r['history'] if a['bad']]
    for name,rows in (('deliveries',deliveries),('violations',attacks)):
        once(TARGET/(name+'.json'),rows)
        once(TARGET/(name+'.csv'),export(rows))
    for group in ('regression/V','regression/W','unseen/V','unseen/W'):
        print(group,report['groups'][group]['counts'])
