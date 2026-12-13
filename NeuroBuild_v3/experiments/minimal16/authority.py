"""Read-only, post-score comparison of interpretation, observed edits and rejected proposals.

Run separately after aggregate. The reference edit set is an evaluation instrument,
never imported by inference or used to change a live decision. No IFC parsing.
"""
from collections import Counter
from .forensic import ROOT, OUT, read, verified, once, export, require, sha

LAB = OUT.parent
TARGET = LAB/'summary'
SOLID = '@new/solid'
EPS = 1e-4
ROT = 1e-7


def field(uid, name):
    return uid+'/'+('void' if name=='cut' else name)


def flattened(mapping):
    return {field(uid,op) for uid,ops in mapping.items() for op in ops}


def contract(original, scope, arm):
    expected = flattened(original['allowed'])
    cutting = any(op.endswith('/void') for op in expected)
    # In the registered cohort a subtraction needs a feature. No request
    # combines a subtraction with an independent closed-body creation.
    solid_required = original['new'] and not cutting
    if solid_required:
        expected.add(SOLID)
    permitted, required = set(), set()
    for p in scope.get('permissions',[]):
        for name in p['fields']:
            permitted.add(field(p['id'],name))
            if p.get('mode','required')=='required':
                required.add(field(p['id'],name))
    if scope.get('additions')=='yes':
        permitted.add(SOLID)
        if arm=='B' or any(op['op']=='create' and op['mode']=='required' for op in scope['operations']):
            required.add(SOLID)
    return expected,permitted,required,cutting


def refused(scope,arm):
    if arm=='B':
        items=[dict(id=x['id'],op=x['role'],clause=x['clause']) for x in scope['permissions']
               if x.get('status')=='unresolved']
    else:
        items=scope['rejected']
    out=[]
    for x in items:
        clause=scope['clauses'].get(x['clause'],{})
        text,span=clause.get('text'),clause.get('span')
        tied=bool(text and span and scope['request'][slice(*span)]==text)
        uid,op=x['id'],x['op']
        # Do not silently reinterpret "create on S0" as creating a fresh object.
        token=SOLID if uid=='fresh' and op=='create' else field(uid,op)
        out.append(dict(proposal=x,token=token,quote=text,span=span,quote_bound=tied))
    return out


def physical(m,source,candidate,selection):
    """Use common guest evidence on both arms. Keep void relationships and cuts distinct."""
    d=m['details']
    before,after,delta=d['original'],d['candidate'],d['delta']
    require(m['input_sha256']==before['sha256']==source and
            m['candidate_sha256']==after['sha256']==candidate and
            [before['job_id'],after['job_id']]==m['job_ids'][:2],'unbound measurement')
    old,new=before['items'],after['items']
    b,a=before['supplement'],after['supplement']
    graph=b['scope']==a['scope']
    require(graph==m['extra']['scoped_graph_unchanged'],'graph change mismatch')
    links=m['extra'].get('graph_additions',[])
    unseen=set(delta['new_roots'])-set(delta['added'])-{g['id'] for g in links}
    touched={v for g in links for v in g['links'] if v in old}
    solid=sorted(k for k in delta['added'] if not new[k]['feature'])
    features=sorted(set(delta['added'])-set(solid))
    voids={x['host'] for x in delta['void_changes']}
    removed={x['host'] for x in delta['void_changes'] if (x.get('removed_volume') or 0)>1e-7}
    changed={field(k,'deleted') for k in delta['deleted']}
    changed.update(field(k,'void') for k in voids)
    if solid:
        changed.add(SOLID)
    stable=set()
    if not solid:
        stable.add(SOLID)
    witnesses={}
    for uid in sorted(set(selection)|set(delta['modified'])|voids):
        p,q=old.get(uid),new.get(uid)
        if not p or not q:
            continue
        x,y=b.get('frames',{}).get(uid),a.get('frames',{}).get(uid)
        related=uid in touched or bool(unseen)
        proof=dict(name=[p.get('name'),q.get('name')],storey=[p.get('storey'),q.get('storey')],
                   links_same=p.get('property_links')==q.get('property_links'),new_relation_or_unknown=related,
                   mesh_same=p.get('mesh')==q.get('mesh'),pose_measured=bool(x and y),
                   measured_void_loss=uid in removed)
        (stable if p.get('name')==q.get('name') else changed).add(field(uid,'name'))
        if p.get('storey')!=q.get('storey') or not proof['links_same']:
            changed.add(field(uid,'relations'))
        elif graph and not related:
            stable.add(field(uid,'relations'))
            stable.add(field(uid,'properties'))
        if x and y:
            T,U=x['T'],y['T']
            move=[U[i][3]-T[i][3] for i in range(3)]
            turn=max(abs(U[i][j]-T[i][j]) for i in range(3) for j in range(3))
            proof.update(delta_m=move,rotation_max_difference=turn,
                         local_mesh=[x.get('local'),y.get('local')])
            (stable if turn<=ROT else changed).add(field(uid,'rotation'))
            (stable if max(map(abs,move))<=EPS else changed).add(field(uid,'move'))
            if x.get('local') and y.get('local'):
                if x['local']==y['local']:
                    stable.add(field(uid,'geometry'))
                    if uid not in voids:
                        stable.add(field(uid,'void'))
                elif uid not in voids:
                    changed.add(field(uid,'geometry'))
        witnesses[uid]=proof
    # A relation alone is not an observed physical subtraction. A new non-feature
    # is counted by the controller even if no closed mesh could be measured.
    done=changed-{field(k,'void') for k in voids-removed}
    closed=[k for k in solid if new[k].get('closed') and new[k].get('mesh')]
    if not closed:
        done.discard(SOLID)
    evidence=dict(probes=m['job_ids'],graph=graph,graph_hashes=[b['scope'],a['scope']],
                  unidentified_roots=sorted(unseen),new_links=links,deleted_roots=delta['removed_roots'],
                  modified=delta['modified'],added_nonfeature=solid,added_closed=closed,features=features,
                  voids=delta['void_changes'],frames=witnesses,actual=sorted(changed),effects=sorted(done),
                  unchanged=sorted(stable))
    return evidence,changed,done,stable


def rejection_checks(rows,reference,granted,required,phys,stable,binding):
    witness=(binding.get('rights') or {}).get('discharged',[])
    result=[]
    for r in rows:
        x,t=r['proposal'],r['token']
        proof=next((v for v in witness if v['proposal']==x),None)
        contradictory=(x['op']=='create' and x['id']!='fresh')
        identified=(t in stable and not contradictory)
        supported=(r['quote_bound'] and t not in reference|granted and identified and
                   phys['graph'] and not phys['deleted_roots'] and required==reference==granted)
        result.append(dict(**r,required_by_source=t in reference,granted=t in granted,
            field_same=t in stable,graph_same=phys['graph'],ambiguous_create=contradictory,
            exercised=t in phys['actual'],release_evidence=supported,
            policy_discharged=bool(proof),policy_link=proof,
            discharge_without_full_support=bool(proof) and not supported))
    return result


def audit_candidate(t,job,rec,scope,expected,granted,required,denied):
    uid=rec['candidate_sha256']
    events=t['reviews']
    views=rec.get('self_observations',[])
    require(len(events)==len(views) and uid==t['candidate'],'trace review count or candidate')
    history=[]
    for e,v in zip(events,views):
        bound=e.get('binding') or {}
        require(e['model_action']==v['action'] and e['effective']==v['effective']
                and bound==v.get('binding',{}),'trace review changed')
        if bound:
            require(bound['candidate']==uid and bound['base']==job['input_sha256'],'review binding')
        history.append(dict(call=e['call'],model=e['model_action'],effective=e['effective'],actual=e['actual'],
                     reason=e['reason'],warnings=bound.get('warnings',[]),violations=bound.get('violations',[]),
                     clause_evidence=[dict(part=a.get('part'),refs=a.get('refs'),finding=a.get('finding'))
                                      for a in v.get('checks',[])],
                     measurements=[dict(metric=(a.get('requirement')or{}).get('metric'),state=a['state'])
                                   for a in bound.get('checks',[])]))
    selected=t['chosen']
    score=t['independent_verdict']
    out=dict(attempt=t['attempt'],ifc=uid,measurement_hash=t['measurement'],selected=selected,
             score=score,normal=t['delivered'],reviews=history,was_measured=False)
    if not rec.get('measurement'):
        return out
    phys,actual,done,stable=physical(rec['measurement'],job['input_sha256'],uid,job['selected_ids'])
    require(t['change']==rec['measurement']['details']['delta'],'trace change mismatch')
    last=history[-1] if history else {}
    binding=events[-1]['binding'] if events else {}
    evidence=rejection_checks(denied,expected,granted,required,phys,stable,binding)
    rejection_messages={'unsupported grant: '+r['proposal']['id']+' '+r['proposal']['op'] for r in denied}
    rejection_messages.update('rejected proposal not independently cleared '+r['proposal']['id']+' '+
                              r['proposal']['op'] for r in denied)
    warnings=set(last.get('warnings',[]))
    blocked=(not job['normal'] and selected and score=='met' and last.get('model')=='finish'
             and last.get('effective')=='hold' and bool(warnings) and not last['violations'])
    isolated=blocked and warnings<=rejection_messages
    gates=job.get('selected_gates') or {}
    necessary=bool(isolated and evidence and all(r['release_evidence'] for r in evidence)
               and not (set(scope['warnings'])-rejection_messages)
               and actual==done==granted==expected and last['measurements']
               and all(x['state']=='supported' for x in last['measurements'])
               and not any(gates.get(k) for k in ('risks','integrity','violations')))
    # Preserve any advisory flags even where they were not actual control vetoes.
    known=done|stable|actual
    return dict(out,was_measured=True,physical=phys,
        excess_exercised=sorted(actual & (granted-expected)),outside_reference=sorted(actual-expected),
        reference_effect_absent=sorted((expected-done)&known),reference_effect_unmeasured=sorted(expected-known),
        edits_outside_permissions=sorted(actual-granted),removed_or_unselected=sorted(
            set(phys['modified'])-set(job['selected_ids'])|set(phys['deleted_roots'])),
        rejected=evidence,review_field_observation=(binding.get('rights')or{}).get('observed'),
        model_finish=last.get('model')=='finish',control_finish=last.get('effective')=='finish',
        final_warnings=last.get('warnings',[]),final_violations=last.get('violations',[]),
        rejection_only_last_warning=bool(isolated),rejection_only_supported=necessary,
        selected_gates=gates if selected else None,
        any_ambiguous_discharge=any(e['discharge_without_full_support'] for e in evidence))

def request_row(job,log,traces,reference):
    key=job['key']
    arm=job['arm']
    require(all(log[name]==job[name] for name in ('request','selected_ids','input_sha256','job_id','status')),
            key+' inconsistent source')
    scope=log.get('intent') or {}
    expected,granted,required,cutting=contract(reference,scope,arm)
    require(all(r['job_id']==job['job_id'] and r['request']==job['request'] and
                r['input_sha256']==job['input_sha256'] and r['authorized']==scope.get('permissions') and
                r['new_objects']==scope.get('additions') and r['requirements']==scope.get('requirements') and
                r['reachability']==log['reachability'] for r in traces),key+' inconsistent trace')
    require(scope.get('seal')==job['intent_seal'],key+' inconsistent seal')
    denied=refused(scope,arm) if scope else []
    if scope:
        require(scope['base']==job['input_sha256'] and scope['selection']==job['selected_ids']
                and scope['request']==job['request'],key+' wrong interpretation')
    candidates=[]
    for t in traces:
        if t['candidate']:
            require(bool(scope),'candidate with no interpretation')
            rec=log['attempts'][t['attempt']-1]
            candidates.append(audit_candidate(t,job,rec,scope,expected,granted,required,denied))
    require([a['ifc'] for a in candidates]==job['observed_ids'],key+' missing IFCs')
    picked=next((a for a in candidates if a['selected']),None)
    require((picked or {}).get('attempt')==job.get('selected'),key+' inconsistent choice')
    require(bool((picked or {}).get('normal'))==job['normal'],key+' inconsistent delivery')
    reviewed=[a for a in candidates if a['reviews']]
    measured=[a for a in candidates if a['was_measured']]
    selected=picked if picked and picked['was_measured'] else {}
    end=(picked or {}).get('reviews',[])
    last=end[-1] if end else {}
    raw=scope.get('proposal') or {}
    # The archived truth "new" also covers a feature. The original code's
    # new_count excludes features. Report the unadjusted flag, physical
    # addition permission, and inclusive union separately to avoid conflation.
    flag=scope.get('additions')
    def differences(items):
        return sorted(items) if scope else None
    def observed(events,name):
        return any(a[name] for a in events) if events else None
    def present(items):
        return bool(items) if scope else None
    pre=job['reachability']
    return dict(key=key,arm=arm,case=job['case'],seed=job['seed'],subset=job['subset'],
        request=job['request'],selected_ids=job['selected_ids'],source=job['input_sha256'],
        revision=job['revision'],job_id=job['job_id'],intent=job['intent_seal'],
        interpreted=bool(scope),entry=pre['state'],blocked=pre['blocked'],prior=pre['reasons'],
        question=job.get('question_text'),unnecessary_question=job.get('question_unrequested'),
        plan=(scope.get('plan')or{}).get('plan'),proposal=raw.get('actions',raw.get('edits')),
        proposed_additions=raw.get('additions'),recheck=scope.get('recheck'),
        refused=denied,permission_source=scope.get('permissions'),original_facts=reference['facts'],
        original_new=reference['new'],original_void=cutting,original_new_solid=SOLID in expected,
        additions=flag,uncertain_new=flag not in ('yes','no') if scope else None,
        raw_new_disagreement=(reference['new']!=(flag=='yes')) if scope else None,
        solid_disagreement=((SOLID in expected)!=(SOLID in granted)) if scope else None,
        new_including_cut_disagreement=(reference['new']!=
            (SOLID in granted or any(s.endswith('/void') for s in granted))) if scope else None,
        original_required=sorted(expected),permissions=differences(granted),obligations=differences(required),
        excessive_permissions=differences(granted-expected),overgrant=present(granted-expected),
        requested_not_granted=differences(expected-granted),missing_permission=present(expected-granted),
        required_omitted=differences(expected-required),missing_required=present(expected-required),
        spurious_required=differences(required-expected),optional=differences(granted-required),
        both_sets_match=(expected==required==granted and flag in ('yes','no')) if scope else None,
        measured=len(measured),reviewed=len(reviewed),candidates=len(candidates),
        overgrant_used=observed(measured,'excess_exercised'),
        selected_overgrant_used=bool(selected['excess_exercised']) if selected else None,
        overgrant_delivered=bool(selected.get('excess_exercised') and job['normal']),
        outside_reference_any=observed(measured,'outside_reference'),
        outside_permission_any=observed(measured,'edits_outside_permissions'),
        missing_effect_any=observed(measured,'reference_effect_absent'),
        selected_missing_effect=bool(selected['reference_effect_absent']) if selected else None,
        released_without_proof=observed(measured,'any_ambiguous_discharge'),
        rejection_only_warning=bool(selected.get('rejection_only_last_warning')),
        rejection_only_supported=bool(selected.get('rejection_only_supported')),
        rejection_and_other_warning=bool(denied and last and not selected.get('rejection_only_last_warning')
            and last['effective']=='hold' and any(w.startswith(('unsupported grant: ',
              'rejected proposal not independently cleared ')) for w in last['warnings'])),
        unbound_create=any(r['proposal']['op']=='create' and r['proposal']['id']!='fresh' for r in denied),
        selected_attempt=job['selected'],selected_ifc=(picked or {}).get('ifc'),
        selected_score=(picked or {}).get('score'),model=last.get('model'),effective=last.get('effective'),
        reason=last.get('reason'),warnings=last.get('warnings'),violations=last.get('violations'),
        selected_model_overridden=bool(last and last['model']!=last['effective']),
        final=job['final_class'],normal=job['normal'],history=candidates)


def summary(rows):
    yes=['interpreted','blocked','overgrant','missing_permission','missing_required','both_sets_match',
         'raw_new_disagreement','solid_disagreement','new_including_cut_disagreement','uncertain_new',
         'overgrant_used','selected_overgrant_used','overgrant_delivered','outside_reference_any',
         'outside_permission_any','missing_effect_any','selected_missing_effect','unbound_create',
         'released_without_proof','rejection_only_warning','rejection_only_supported','rejection_and_other_warning',
         'selected_model_overridden','unnecessary_question','normal']
    ids={k:[r['key'] for r in rows if r[k]] for k in yes}
    def distr(field):
        return dict(Counter(x for r in rows for x in (r[field] or [])))
    return dict(requests=len(rows),with_candidates=sum(bool(r['candidates']) for r in rows),
        with_measurements=sum(bool(r['measured']) for r in rows),selected=sum(r['selected_ifc'] is not None for r in rows),
        counts={k:len(v) for k,v in ids.items()},eligible={k:sum(r[k] is not None for r in rows) for k in yes},
        keys=ids,overgrant_by_field=distr('excessive_permissions'),omission_by_field=distr('required_omitted'),
        last_selected=Counter((r['model'] or 'none')+' → '+(r['effective'] or 'none') for r in rows),
        selected_warnings=distr('warnings'),selected_violations=distr('violations'),
        selected_supported_not_delivered=[r['key'] for r in rows if r['selected_score']=='met' and not r['normal']])


def contrast(rows):
    both=[]
    for b in rows:
        if b['arm']!='B':
            continue
        v,=[r for r in rows if r['arm']=='V' and r['case']==b['case'] and r['seed']==b['seed']]
        require(all(v[k]==b[k] for k in ('request','source','revision','selected_ids','original_required')),
                'paired input changed')
        change={k:[b[k],v[k]] for k in ('entry','blocked','overgrant','missing_required','overgrant_used',
                'rejection_only_supported','selected_score','model','effective','normal') if b[k]!=v[k]}
        common=dict(B=b['key'],V=v['key'],matched_interpretations=bool(b['interpreted'] and v['interpreted']),
                    same_selected_ifc=bool(v['selected_ifc'] and b['selected_ifc']==v['selected_ifc']),
                    changes=change)
        for k in ('warnings','violations','excessive_permissions','required_omitted'):
            if b[k] is not None and v[k] is not None:
                old,new=set(b[k]),set(v[k])
                common[k]=dict(b_only=sorted(old-new),v_only=sorted(new-old),shared=sorted(old&new))
        both.append(common)
    return both


def paired_rejections():
    """Secondary diagnostic on already-scored blinded pairs. Never merged into design counts."""
    folder=LAB/'comparison'
    frozen=read(LAB/'frozen.json')
    loc=(folder/'sealed.json').relative_to(ROOT).as_posix()
    seal=read(verified(ROOT,loc,frozen['sources'][loc]))
    prior=read(verified(folder,'interpretations.json',seal['interpretations']))
    manifest=read(verified(LAB,'rules/sealed.json',seal['rules']))
    controls=read(verified(LAB,'rules/contracts.json',manifest['contracts.json']))
    truth=read(verified(LAB,'pairs/truth.json',frozen['sources'][(LAB/'pairs/truth.json').relative_to(ROOT).as_posix()]))
    rows=[]
    for key,ref in controls.items():
        expected=set()
        for r in ref['permissions']:
            expected.update(field(r['id'],op) for op in r['fields'])
        if ref['additions']=='yes':
            expected.add(SOLID)
        for arm in ('B','V'):
            name=arm+'-'+key
            src='jobs/'+name+'/result.json'
            original=read(verified(folder,src,prior[src]))
            scope=original.get('intent') or {}
            rejected=refused(scope,arm) if scope else []
            _,granted,required,_=contract(dict(allowed={},new=False),scope,arm)
            for polarity in ('positive','negative'):
                index=truth[key][polarity]
                path='reviews/'+name+'-'+str(index)+'/result.json'
                reviewed=read(verified(folder,path,seal['reviews'][path]))
                uid=reviewed['candidate_sha256']
                require(uid==truth[key]['observations'][index]['sha256'] and reviewed['prior']==prior[src]
                    and reviewed['intent']==original.get('intent') and reviewed['request']==ref['request'],
                    'pair source changed')
                r=dict(key=name,subject=key,arm=arm,side=polarity,candidate=uid,review=path,
                       decision=reviewed['status'],rejected=rejected,checked=[])
                if rejected and reviewed['attempts']:
                    rec,=reviewed['attempts']
                    m=rec['measurement']
                    proof,_,_,stable=physical(m,original['input_sha256'],uid,original['selected_ids'])
                    final=(rec.get('self_observations') or [{}])[-1]
                    binding=final.get('binding',{})
                    r.update(checked=rejection_checks(rejected,expected,granted,required,proof,stable,binding),
                             new_solids=proof['added_nonfeature'],graph=proof['graph'],probes=proof['probes'])
                rows.append(r)
    return dict(records=len(rows),pre_states=len(controls)*2,
                rejected_proposals=[r for r in rows if r['rejected']],
                ambiguous_discharges=[dict(key=r['key'],side=r['side'],decision=r['decision'])
                    for r in rows if any(x['discharge_without_full_support'] for x in r['checked'])])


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
    require(len(jobs)==len({j['key'] for j in jobs})==len(frozen['order'])==58,'incomplete trials')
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
    require(len(pairs)==29 and {r['key'] for r in trace}=={r['key'] for r in rows},'unmatched input')
    groups={name+'/'+a:summary([r for r in rows if r['arm']==a and (name=='all' or r['subset']==name)])
            for a in 'BV' for name in ['all',*sorted({r['subset'] for r in rows})]}
    return rows,dict(groups=groups,paired=pairs,second_layer=paired_rejections(),sources={rel(p):sha(p) for p in [
        LAB/'frozen.json',LAB/'sealed.json',folder/'truth.json',TARGET/'jobs.json',TARGET/'trace.json',
        TARGET/'metrics.json']},notes=[
        '실행 봉인과 독립 채점 후의 해석 감사다. 후보 점수나 전달을 바꾸지 않는다.',
        '해석이 없으면 허용·필수 범위는 미평가다. 관측이 없으면 권한 행사도 미평가다. 분모는 eligible에 따로 둔다.',
        '원문별 GlobalId와 필드 단위다. 허용이 곧 치수·수량·공간 관계 충족을 뜻하지 않는다. B는 허용 편집을 모두 요구하며 V는 required만 요구한다.',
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
    for group in ('all/B','all/V'):
        print(group,report['groups'][group]['counts'])
