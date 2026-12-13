import {comparison} from '../../minimal13/viewer/panes.js'

const el=id=>document.getElementById(id)
const {runs,bases,archive,expected}=JSON.parse(el('records').textContent)
const scores={met:'충족',partial:'부분',failed:'실패',unverified:'미검증'}
const actions={finish:'종료',repair:'수정',ask:'질문',inspect_base:'원본 재조사',inspect_candidate:'후보 재조사',review:'검토 보류',hold:'판단 보류'}
const states={verified:'검증 가능 조건 충족',partial:'부분 충족',review:'추가 확인',wrong:'명백한 위반',ask:'질문 필요',
  failed:'실패',blocked:'차단',unresolved:'미해결',duplicate_code:'중복 코드',python_failed:'Python 오류',
  ifc_failed:'IFC 오류',static_error:'정적 반려',candidate_only:'후보 종료',format_error:'형식 오류',
  budget_exhausted:'예산 소진',budget:'예산 소진',needs_info:'질문 필요',unverified:'미검증',
  execution_blocked:'실행 차단',infrastructure_failed:'환경 오류',duplicate_diagnostic:'동일한 진단 반복',cancelled:'취소'}
const checksLabels={
  schema_and_units:'스키마·단위',input_changed:'IFC 바이트 변경',complete_mesh:'메시 완전성',graph_preserved:'기존 그래프',
  protected_mesh:'보존 대상 메시',floor:'층 소속',closed:'닫힌 실체',support:'바닥 지지',no_overlap:'겹침·외부 이탈 없음',
  no_new_voids:'기존 개구 관계',connected_corner:'모서리 연결',two_sections:'두 단면 형태',height:'높이',
  physical_seat:'좌면 조건',neighbor:'인접 조건',access:'접근 조건',alongside:'나란한 구간',start_floor:'바닥 연속 관통',
  curve:'곡선',selected_cut:'선택 벽 절삭',same_outer:'외곽 유지',no_unrequested_material:'추가 재료 없음',width:'폭',
  headroom:'유효 높이',volume_balance:'관통과 차감 체적 일치',void_relation:'개구 관계',no_new:'추가 요소 없음',
  movement:'정점 이동',orientation:'회전 유지',new_name:'이름 변경',no_collision:'충돌 없음',count:'수량',
  heights:'바닥과 높이',centers:'중심 좌표',radial:'반지름',nonoverlap:'새 객체 간 비간섭',resolution:'단면 해상도',volume:'체적',
}
const label=(table,key,missing='기록 없음')=>Object.hasOwn(table,key)?table[key]:key||missing
const modelAction=s=>label(actions,s)
const state=s=>label(states,s)
const fmt=n=>Number.isFinite(n)?Number(n.toFixed(5)).toLocaleString('ko-KR',{maximumFractionDigits:5}):'미측정'
const seconds=n=>Number.isFinite(n)?(n/1000).toFixed(1)+'초':'시간 미기록'
const values=s=>[...new Set(s)]
const pretty=o=>JSON.stringify(o,null,2)
const last=t=>t.review.at(-1)
const wrongExit=t=>t.frame&&['partial','failed'].includes(t.score)&&last(t)?.action==='finish'
const falseRepair=t=>t.frame&&t.score==='met'&&last(t)?.action==='repair'
const override=t=>t.review.some(x=>x.effective!==x.action)
const ambiguous=t=>t.frame&&t.score==='unverified'
const picked=r=>r.attempts.find(t=>t.n===r.selection?.chosen)
const both=r=>Boolean(r.selection) && r.selection.score==='met' && r.selection.normal===true
function disposition(r) {
  if (r.normalMet) return ['정상 종료 · 충족','met']
  if (r.falseNormal) return ['정상 종료 · 미달','failed']
  if (r.unverifiedExit) return ['정상 종료 · 미검증','partial']
  if (r.clarification==='met') return ['질문 후 대기','met']
  if (r.clarification==='failed') return ['질문 조건 미달','failed']
  if (r.clarification) return ['질문 내용 확인 필요','unverified']
  if (!picked(r)) return ['선택 없음','unverified']
  return ['종료 보류 · '+scores[r.selection.score],r.selection.score==='met'?'partial':'unverified']
}
const actual=x=>label({...states,
  measurement_executed:'추가 실측',inspect_executed:'조사 실행',inspect_not_executed:'조사 미실행',repair_executed:'재작성 후 실행',
  repair_not_executed:'재작성 요청 후 미실행',observe:'재검토',finish:'종료',
},x)
const flagFilters={
  '모든 결과':()=>true,
  '기존 과제':r=>r.subset==='main',
  '전이 과제':r=>r.subset==='transfer',
  '새 요청':r=>r.subset==='new',
  '사용자 결정과 재개':r=>r.task==='T5'||r.subset==='resume',
  '모델이 질문':r=>Boolean(r.question),
  '사전 해석 경고':r=>r.scope?.warnings?.length,
  '검토 경고':r=>r.attempts.some(t=>t.review.some(x=>x.event.warnings.length)),
  '확인된 위반':r=>r.attempts.some(t=>t.review.some(x=>x.event.violations.length)),
  '후속 후보 미검토':r=>r.attempts.some(t=>t.followup&&!t.review.length),
  '충족 후보 미검토':r=>r.attempts.some(t=>t.score==='met'&&!t.review.length),
  '재조사 후 재작성 요청':r=>r.attempts.some(t=>t.review.some(x=>x.action.startsWith('inspect')&&x.event.next_stage==='repair')),
  '최종 선택이 충족':r=>picked(r)?.score==='met',
  '충족 후 정상 종료':both,
  '미달 후 정상 종료':r=>r.selection?.normal && ['failed','partial'].includes(picked(r)?.score),
  '충족 후 종료 보류':r=>picked(r)?.score==='met'&&!r.selection.normal,
  '이전 후보 선택':r=>picked(r)&&r.selection.chosen!==r.attempts.length,
  '선택으로 회복':r=>r.submission!=='met'&&picked(r)?.score==='met',
  '충족 제출 후 미선택·악화':r=>r.submission==='met'&&picked(r)?.score!=='met',
  '충족 후 모델 수정':r=>r.attempts.some(falseRepair),
  '미달 후 모델 종료':r=>r.attempts.some(wrongExit),
  '시스템 개입':r=>r.attempts.some(override),
  '미검증 후보':r=>r.attempts.some(ambiguous),
  '선택 없음':r=>r.selection&&!picked(r),
}
const filters=Object.keys(flagFilters)
function node(kind,text,cls) {
  const element=document.createElement(kind)
  if (text!=null) element.textContent=text
  if (cls) element.className=cls
  return element
}
function badge(span,words,tone) {
  span.textContent=words
  span.dataset.tone=tone||'neutral'
  return span
}
function paragraph(target,title,words) {
  const p=node('p')
  p.append(node('b',title),document.createTextNode(words))
  target.append(p)
}
function detail(parent,title,body) {
  const details=node('details')
  details.append(node('summary',title),body)
  parent.append(details)
}
function options(id,pairs,value) {
  const target=el(id)
  target.replaceChildren(...pairs.map(([k,title])=>new Option(title,k)))
  if (value!=null && pairs.some(([k])=>String(k)===String(value))) target.value=String(value)
}
const panes=comparison(el('panes'))
let run,index,base
const cohorts={main:'기존 과제',new:'새 요청',transfer:'전이',resume:'대화 재개'}
const roles={move:'이동',name:'이름',void:'절삭',rotation:'회전',geometry:'형상',properties:'속성',relations:'관계',reference:'기준',preserve:'보존'}
const issues={explicit:'명시한 요구',proxy:'의미 대리 기준',integrity:'보존·무결성',assumptions:'개발 가정',unverified:'미검증'}
el('batch').textContent=archive?'실험 14 자료 · 화면 시험':'실험 15'
el('mode').textContent='개발 과제 · 읽기 전용'
if (archive) document.title='NeuroBuild · 화면 시험 / 실험 14 자료'
options('arm',[['','모든 실험군'],...values(runs.map(r=>r.arm)).sort().map(a=>[a,a+' · '+runs.find(r=>r.arm===a).model])])
options('seed',[['','모든 시드'],...values(runs.map(r=>r.seed)).sort().map(v=>[v,'시드 '+v])])
options('task',[['','모든 과제'],...values(runs.map(r=>r.task)).sort((a,b)=>String(a).localeCompare(String(b))).map(v=>[v,'과제 '+v])])
options('filter',filters.map(key=>[key,key]))
function visible(r) {
  return ['arm','seed','task'].every(k=>!el(k).value||el(k).value===String(r[k]))&&flagFilters[el('filter').value](r)
}
function defaultIndex(r) {
  if (picked(r)) return r.selection.chosen-1
  return Math.max(0,r.attempts.findLastIndex(t=>t.frame))
}
function list(requested,initial) {
  const rows=runs.filter(visible)
  el('counter').textContent=rows.length+' / '+expected+(expected>runs.length?' · 평가 중':'')
  el('runs').replaceChildren()
  document.querySelector('main').hidden=rows.length===0
  if (!rows.length) {
    el('runs').append(node('div','필터에 해당하는 작업이 없습니다.','empty'))
    return
  }
  for (const r of rows) {
    const item=node('button'),line=node('div',null,'line')
    item.dataset.key=r.key
    const [text,score]=disposition(r)
    line.append(node('b',r.arm+' · 과제 '+r.task+' · '+r.seed),badge(node('span',null,'pill'),text,score))
    const status=seconds(r.elapsed)+' · 검토 '+r.attempts.reduce((n,t)=>n+t.review.length,0)+'회'
    item.append(line,node('p',r.request),node('small',r.model+' · '+status))
    item.title=r.request
    item.onclick=()=>openRun(r,defaultIndex(r))
    el('runs').append(item)
  }
  const target=rows.find(r=>r.key===requested)||rows.find(r=>r.attempts.some(t=>t.frame))||rows[0]
  openRun(target,target.key===requested&&Number.isInteger(initial)?initial:defaultIndex(target))
  const active=el('runs').querySelector('[aria-current="true"]')
  if (active && requested) {
    if (matchMedia('(max-width:930px)').matches) el('runs').scrollLeft=active.offsetLeft-16
    else el('runs').scrollTop=active.offsetTop-el('runs').offsetTop
  }
}
function openRun(row,i) {
  if (run!==row) {
    el('scope').replaceChildren()
    el('reference').replaceChildren()
  }
  run=row
  base=bases[row.source]
  index=i>=0&&i<run.attempts.length?i:defaultIndex(run)
  for (const b of el('runs').querySelectorAll('button')) b.setAttribute('aria-current',String(b.dataset.key===row.key))
  el('request').textContent=run.request
  el('model').textContent=label(cohorts,run.subset)+' · '+run.arm+'군 · 과제 '+run.task+' · 시드 '+run.seed+'　/　'+run.model
  const selected=run.selectedIds.map(id=>base.items.find(o=>o.id===id)?.name||id)
  el('source').textContent=run.revision+'　·　'+(selected.length?'선택 '+selected.join(', '):'선택 객체 없음')
  el('time').textContent=run.totals.calls+'회 호출　·　'+seconds(run.elapsed)
  badge(el('exit'),...disposition(run))
  const strip=el('timeline')
  strip.replaceChildren()
  const first=run.attempts.find(t=>t.frame)
  for (const [j,t] of run.attempts.entries()) {
    const step=node('button'),line=node('div',null,'line')
    line.append(node('b',t.n+'차 '+(t===first?'최초 후보':t.frame?'수정 후보':'제출')),
      badge(node('span',null,'pill'),t.frame?scores[t.score]:state(t.status),t.score))
    const role=[]
    if (j===run.attempts.length-1) role.push('최종 제출')
    if (t===picked(run)) { role.push('최종 선택'); step.classList.add('chosen') }
    if (t.frame) role.push(t.review.length?'검토 '+t.review.length+'회':'검토 없음')
    if (last(t)) role.push(modelAction(last(t).action)+' → '+actual(last(t).event.actual))
    step.append(line,node('small',role.join(' · ')||'후보 없음'))
    step.dataset.attempt=t.n
    step.setAttribute('aria-pressed',String(j===index))
    step.onclick=()=>openRun(row,j)
    strip.append(step)
  }
  if (run.selection&&!picked(run)) {
    const info=node('button',null,'conclusion')
    info.disabled=true
    info.append(node('b','선택 없음'),node('small',state(run.selection.status)))
    strip.append(info)
  }
  const t=run.attempts[index]
  const ref=[['','원본 IFC'],...run.attempts.filter(q=>q.frame&&q!==t).map(q=>[q.n,q.n+'차 후보'])]
  options('reference',ref,el('reference').value)
  el('current').textContent=t?t.n+'차 '+(t.frame?'후보':'제출'):'제출 없음'
  badge(el('score'),t?.frame?'사후 평가 '+scores[t.score]:state(t?.status||run.status),t?.score)
  showScene()
  intentCard()
  sequence(t)
  decisions(t)
  measurements(t)
  // Shareable within the local file, no requests or job data sent to a server.
  if (location.hash!=='#'+row.key+'.'+(index+1)) history.replaceState(null,'','#'+row.key+'.'+(index+1))
}

function intentCard() {
  const box=el('interpretation')
  box.replaceChildren()
  const s=run.scope, entry=run.entry
  const warns=s?.warnings||[]
  const tag=s?'사전 해석 · 경고 '+warns.length+'건':entry?'진입 판단만 기록':'사전 해석 기록 없음'
  badge(el('scope-tag'),tag,warns.length?'partial':'neutral')
  if (run.question) paragraph(box,'사용자에게 반환한 질문',run.question)
  if (run.clarification) paragraph(box,'질문 과제의 별도 판정',label({
    met:'코드 작성 전 질문 후 대기',failed:'질문 조건 미달',manual_content_check:'질문 내용 확인 필요'},run.clarification))
  if (s) {
    for (const p of s.permissions||[]) {
      const name=base.items.find(o=>o.id===p.id)?.name||p.id
      const scope=node('div',null,'scope-line')
      const title=p.fields?.length?'허용 · '+p.fields.map(f=>label(roles,f)).join(', '):
        p.status==='unresolved'?'미확정':label(roles,p.role,'변경 허용 없음')
      scope.append(node('b',name),node('em',title,p.status==='unresolved'?'unknown':''),node('span','“'+p.quote+'”'))
      scope.title=p.id
      box.append(scope)
    }
    paragraph(box,'신규 요소',label({yes:'추가 허용',no:'추가 불허',uncertain:'미확정'},s.additions))
    for (const w of warns) paragraph(box,'사전 경고',w)
    if (s.requirements?.length) detail(box,'해석한 조건과 측정 단위 · '+s.requirements.length+'건',node('pre',pretty(s.requirements)))
  }
  if (entry) detail(box,'조사 전 진입 판단',node('pre',pretty(entry),'entry-data'))
  if (s) detail(box,'사전 해석 전체',node('pre',pretty(s),'intent-data'))
  if (run.scene) detail(box,'설계 전 추가 장면 측정',node('pre',pretty(run.scene)))
  if (run.audit) {
    const a=run.audit
    if (a.needs_scope) {
      paragraph(box,'독립 비교',[
        '범위를 넘은 허용 '+a.excess+'건','필요한 권한 누락 '+a.missing+'건','미확정 '+a.unresolved+'건',
        a.demanded?'측정 조건 일치 '+a.bound+'/'+a.demanded+'건':'수치 대조 항목 없음',
      ].join(' · '))
    }
    detail(box,'권한과 측정 조건의 사후 대조',node('pre',pretty(a),'audit-data'))
  }
  if (run.truth) detail(box,'평가 전용 허용 범위와 요구 조건',node('pre',pretty(run.truth),'truth-data'))
  if (run.missing.length) detail(box,'판정 없는 검토 응답 · '+run.missing.length+'회',node('pre',pretty(run.missing)))
  detail(box,'기준 원본',node('pre',base.hash,'base-data'))
}
function reserve(b) {
  return '남은 호출 '+b.calls+'회 · 제출 '+b.submissions+'회 · 생성 '+fmt(b.generated_tokens)+
    ' / 총 '+fmt(b.total_tokens)+' 토큰 · '+seconds(b.time_ms)
}
function factTable(parent,checks) {
  if (!checks?.length) return
  const quantity=(n,unit)=>{
    if (n==null) return '실측 없음'
    const v=Array.isArray(n)?n.map(String).join(', '):String(n)
    return v+(unit==='count'?'개':unit && unit!=='text'?' '+unit:'')
  }
  const table=node('table',null,'facts')
  const heading=node('tr')
  for (const k of ['대상과 조건','해석한 값','독립 실측','판정']) heading.append(node('th',k))
  table.append(heading)
  for (const {requirement:q,observed:m,state} of checks) {
    const row=node('tr')
    const field=node('td')
    const title=label({displacement:'이동',center:'중심',name:'이름',count:'수량',radius:'반지름',
      diameter:'지름',height:'높이',size:'크기',gap:'간격',distance:'거리'},q.metric)
    const frame=label({initial_local:'초기 로컬',world:'월드',intrinsic:'고유'},q.frame,'')
    field.append(node('b',[title,frame,q.axis].filter(Boolean).join(' ')),
      node('small',m?.observed_id||q.subject||'대상 미확인'))
    field.title=q.quote||''
    const verdict=node('td')
    const status=label({supported:'지지',conflict:'충돌',unknown:'미확인'},state)
    verdict.append(badge(node('span',null,'pill'),status,state==='supported'?'met':state==='conflict'?'failed':'partial'))
    row.append(field,node('td',quantity(q.expected,q.unit)),
      node('td',quantity(m?.value,m?.unit)),verdict)
    table.append(row)
  }
  parent.append(table)
}
function sequence(t) {
  const card=el('sequence'), box=el('events')
  box.replaceChildren()
  card.hidden=!t?.frame
  if (card.hidden) return
  const n=t.review.length
  badge(el('reviews'),n+'회 검토',n?'neutral':'partial')
  if (!n) {
    const status=t.reviewAttempted?'검토 호출에 유효한 판정이 없습니다.':'검토 호출이 없습니다.'
    box.append(node('p',status+' 작업 종료 사유 · '+state(t.noReview||run.status)))
  }
  for (const x of t.review) {
    const e=x.event, b=e.computed_remaining
    const panel=node('section',null,'event')
    panel.dataset.call=e.call
    panel.dataset.actual=e.actual
    const step=node('div',null,'event-step')
    step.append(node('small','호출 '+e.call),node('b',modelAction(x.action)),node('span','→'),
      node('b',modelAction(x.effective)),node('span','→'),node('strong',actual(e.actual)))
    const aside=node('div',null,'reserve')
    aside.textContent=reserve(b)
    const next=label({observe:'검토',investigate:'조사',repair:'재작성',submit:'제출'},e.next_stage,'없음')
    const remarks=['다음 모델 호출 '+next]
    if (e.investigation && !e.measured_jobs?.length) {
      const i=e.investigation
      remarks.push(i.status==='succeeded'?(i.repeat?'동일 관찰':i.fresh?'새 관찰':'빈 관찰'):'조사 실패')
    }
    if (e.measured_jobs?.length) remarks.push('추가 실측 '+e.measured_jobs.length+'건 · '+
      (e.investigation?.success?'성공':'실패')+' · '+seconds(e.extra_ms))
    if (e.probe) remarks.push('측정 요청 '+(typeof e.probe==='string'?e.probe:JSON.stringify(e.probe)))
    if (e.reused) remarks.push('기존 관측 재사용')
    if (typeof e.novel==='boolean') remarks.push(e.novel?'새 근거':'동일 근거')
    if (typeof e.decision_changed==='boolean') remarks.push(e.decision_changed?'다음 판단 변경':'다음 판단 동일')
    if (e.reason) remarks.push(e.reason)
    panel.append(step,aside)
    if (remarks.length) panel.append(node('p',remarks.join(' · '),'remarks'))
    if (x.evidence) paragraph(panel,'모델 설명',x.evidence)
    for (const c of x.coverage||[]) {
      const linked=c.facts&&Object.keys(c.facts).length>0
      const verdict=label({supported:'지지',conflict:'충돌',unknown:'미확인'},c.finding)
      const title='“'+c.quote+'” · 모델 '+verdict+' · '+(linked?'근거 '+c.basis:'설명만 있음')
      detail(panel,title,node('pre',pretty(c)))
    }
    const blockers=node('ul',null,'review-issues')
    for (const q of e.violations) blockers.append(node('li','위반 · '+q))
    for (const q of e.warnings) blockers.append(node('li','경고 · '+q))
    panel.append(blockers)
    if (Object.keys(e.binding).length) {
      factTable(panel,e.binding.checks)
      if (e.binding.explanation) paragraph(panel,'검증 근거',e.binding.explanation)
      detail(panel,'요구별 실측 연결',node('pre',pretty(e.binding),'binding-data'))
    }
    detail(panel,'검토 모델 공개 응답',node('pre',e.public_response,'review-data'))
    detail(panel,'제어 기록과 잔여 한도',node('pre',pretty(e)))
    box.append(panel)
  }
}

function showScene() {
  const before=run.attempts.find(t=>t.n===Number(el('reference').value))?.frame||base
  const after=run.attempts[index]?.frame
  const ids=values([...run.selectedIds,...(after?.items||[]).filter(item=>item.change).map(i=>i.id),
    ...before.items.map(i=>i.id),...(after?.items||[]).map(i=>i.id)])
  const items=ids.map(id=>{
    const obj=after?.items.find(i=>i.id===id)||before.items.find(i=>i.id===id)
    const prefix=run.selectedIds.includes(id)?'선택 · ':obj?.change?'변경 · ':''
    return [id,prefix+(obj?.name||'객체')+' · '+id.slice(-6)]
  })
  options('scope',[['','전체 객체'],...items],el('scope').value)
  panes.show(before,after,run.selectedIds,el('scope').value)
  const count=k=>after.items.filter(item=>item.change===k).length
  const renamed=after?.items.filter(x=>base.items.some(y=>x.id===y.id && x.name!==y.name))||[]
  el('delta').textContent=after?'원본 대비　+'+count('added')+' 추가 · '+count('changed')+
    ' 메시 변경 · '+after.removed.length+' 삭제'+(renamed.length?' · '+renamed.length+' 이름 변경':''):''
}
function decisions(t) {
  const box=el('reasons')
  box.replaceChildren()
  const obs=t&&last(t)
  el('judgment').textContent=modelAction(obs?.action)
  el('effective').textContent=obs?modelAction(obs.effective):state(t?.status||run.status)
  const note=t&&override(t)?'시스템 개입':t&&falseRepair(t)?'충족 후 모델 수정':t&&wrongExit(t)?'미달 후 모델 종료':''
  badge(el('decision'),note,note?'partial':'')
  if (run.selection) {
    const s=run.selection
    paragraph(box,'최종 선택',[(s.chosen?s.chosen+'차 후보':'선택 없음'),state(s.status),
      s.normal?'정상 종료':'정상 종료 미확인'].join(' · '))
    if (s.chosen!==null && s.chosen!==run.attempts.length)
      paragraph(box,'독립 평가','최종 제출 '+scores[run.submission]+' → 선택 '+scores[s.score])
    if (s.reason) paragraph(box,'선택 근거',s.reason)
  }
  const cost=run.totals
  paragraph(box,'작업 전체',[
    '모델 '+seconds(cost.model),'VM '+seconds(cost.vm),fmt(cost.tokens)+' 토큰',
    Number.isFinite(cost.after)?'첫 충족 이후 '+seconds(cost.after)+' (필수 검토 포함)':'충족 후보 없음',
  ].join(' · '))
  if(t?.failure) paragraph(box,'사후 분류',label(issues,t.failure))
  paragraph(box,'작업 종료 시',reserve(run.remaining))
  if (t?.error || (!t&&run.error)) detail(box,'오류 기록',node('pre',t?.error||run.error))
  if (t?.comparison && Array.isArray(t.comparison.gained)) {
    const c=t.comparison
    paragraph(box,c.previous+'차 대비',[
      c.same_geometry?'같은 형상 지문':'형상 지문 차이 또는 미확인',
      '확인 조건 추가 '+c.gained.length+'개', '잃은 조건 '+c.lost.length+'개',
      '새 위반 '+c.new_violations.length+'개','해결 '+c.resolved.length+'개',
    ].join(' · '))
    detail(box,'수정 전후 대조',node('pre',pretty(c)))
  }
  const evidence=t?.assessment
  if (evidence) {
    if (evidence.design_assumptions) paragraph(box,'설계자가 제안한 조건',typeof evidence.design_assumptions==='string'
      ?evidence.design_assumptions:pretty(evidence.design_assumptions))
    if (evidence.hypotheses?.length) detail(box,'모델 가설',node('pre',pretty(evidence.hypotheses)))
    const ul=node('ul')
    for (const x of evidence.observations||[]) {
      const tag=label({supported:'확인',conflict:'불일치',unknown:'미확인',consistent:'대리 지표 일치'},x.state)
      ul.append(node('li','원문 “'+x.quote+'” · '+tag+' · 실측 '+x.actual))
    }
    for (const x of evidence.coverage||[]) {
      const kind=x.category==='semantic'?'의미':'명시'
      const tag=label({supported:'근거 있음',conflict:'불일치',unknown:'미확인'},x.finding)
      ul.append(node('li','모델의 '+kind+' 판단 “'+x.quote+'” · '+tag+' · '+x.basis))
    }
    for (const q of evidence.questions||[]) {
      if (q.scope==='invalid_endpoints') ul.append(node('li','경로 끝점 부적합 · 공간 전체의 이동 가능성은 미확인'))
    }
    if (ul.childElementCount) detail(box,'원문별 관찰과 모델 의견',ul)
  }
  if (t?.review.length) detail(box,'검토별 원기록',node('pre',pretty(t.review)))
  if (t?.assessment) detail(box,'선택기 판단 기록',node('pre',pretty(t.assessment)))
  if (t?.evidence) detail(box,'Agent 실측 기록과 한계',node('pre',pretty({
    feedback:t.evidence,contradictions:t.conflicts,unknown:t.unknown,
  })))
}
function measurements(t) {
  const table=el('measure'),box=el('details')
  table.replaceChildren()
  box.replaceChildren()
  const c=t?.checks, scene=t?.frame
  const fact=c?.facts||{}
  const put=(title,value)=>table.append(node('dt',title),node('dd',value))
  const num=(title,value,unit)=>{if(Number.isFinite(value)) put(title,fmt(value)+unit)}
  const protectedText=c?.protected===true?'보호 범위 유지':c?.protected===false?'보존 위반':'보존 미확인'
  badge(el('protected'),protectedText,c?.protected===true?'met':c?.protected===false?'failed':'unverified')
  if (!scene) {
    paragraph(box,'후보 없음',t?state(t.status):state(run.status))
    return
  }
  const data=scene.metrics
  if (Number.isFinite(t.elapsed)) put('후보 생성까지',seconds(t.elapsed))
  if (!c) paragraph(box,'미검증',data.unverified||t.error||'독립 측정 결과를 확인할 수 없습니다.')
  if (fact.sections) put('단면별 영역 수',Object.entries(fact.sections).map(([z,s])=>'Z '+z+'m · '+s.length+'개').join(' / '))
  num('원본과 투영 겹침',data.overlap,'㎡')
  num('바닥 경계 밖',data.outside,'㎡')
  num('선택 객체까지',fact.distance,'m')
  if (fact.seats) for (const face of data.faces||[]) {
    put('수평면 폭 × 깊이',fmt(face.width)+' × '+fmt(face.depth)+'m')
    num('나란한 구간',face.alongside,'m')
  }
  if (fact.access) put('도달 가능 지점',fact.access.reduce((n,x)=>n+x.reachable.length,0)+'개')
  num('관통 면적',fact.through,'㎡')
  num('차감 체적',fact.volume,'㎥')
  num('바닥 통로 폭',fact.width,'m')
  num('개구 최고점',fact.peak,'m')
  for (const id of run.selectedIds) {
    const old=base.metrics.items?.[id], now=data.items?.[id]
    if (!Array.isArray(old?.min)||!Array.isArray(now?.min)) continue
    if (old.name!==now.name) put('이름',old.name+' → '+now.name)
    const delta=old.min.map((v,i)=>now.min[i]-v)
    put('하한 변화 X, Y, Z',delta.map(fmt).join(', ')+'m')
  }
  for (const [k,p] of (fact.profiles||[]).entries()) {
    put('단면 '+(k+1)+' 중심',p.center.map(fmt).join(', ')+'m')
    if (p.radius_range) put('반지름 범위',p.radius_range.map(fmt).join(' ~ ')+'m')
  }
  for (const id of (data.newSolids||[]).slice(0,5)) {
    const item=data.items[id]
    if (!Array.isArray(item?.min)||!Array.isArray(item?.max)) continue
    put(item.kind+' 치수',item.min.map((v,i)=>fmt(item.max[i]-v)).join(' × ')+'m')
  }
  const prior=run.attempts.slice(0,index).findLast(attempt=>attempt.frame)
  if (c&&prior?.checks) {
    const names=[],lost=[]
    for (const group of ['common','request_proxies','study_assumptions']) {
      for (const [k,v] of Object.entries(c[group]||{})) {
        if (typeof v==='boolean' && prior.checks[group]?.[k]===(!v)) (v?names:lost).push(label(checksLabels,k))
      }
    }
    const prefix=prior.n+'차 대비 '
    put(prefix+'충족 전환',values(names).join(', ')||'없음')
    put(prefix+'미달 전환',values(lost).join(', ')||'없음')
  }
  if (c) {
    for (const [key,title] of [['request_proxies','요청의 대리 지표'],['study_assumptions','개발용 가정'],['common','공통 기준']]) {
      const flags=Object.entries(c[key]||{})
      if (!flags.length) continue
      const fail=flags.filter(([,v])=>!v).map(([k])=>label(checksLabels,k))
      const ul=node('ul')
      for (const [name,ok] of flags) ul.append(node('li',label(checksLabels,name)+' · '+(ok?'충족':'미달')))
      detail(box,title+' · '+(fail.length?'미달 '+fail.join(', '):'모두 충족'),ul)
    }
    if (c.external) {
      const v=c.external
      if (v.secondary?.outcome) put('보조 판정 · 본점수 제외',label(scores,v.secondary.outcome))
      detail(box,'독립 전이 측정과 판정',node('pre',pretty(v),'transfer-data'))
      detail(box,'객체별 측정',node('pre',pretty(data.items)))
    } else detail(box,'사후 평가 관측값',node('pre',pretty(fact)))
    for (const [code,values] of Object.entries(t.failed||{})) {
      if (values.length) paragraph(box,label(issues,code),values.map(k=>label(checksLabels,k)).join(' · '))
    }
  }
  detail(box,'해시와 작업 ID',node('pre',['원본 IFC  '+base.hash,'후보 IFC  '+scene.hash,'게스트 장면  '+scene.sceneHash,'작업  '+run.jobId].join('\n')))
}
for (const k of ['arm','task','seed','filter']) el(k).onchange=()=>list(run?.key,index)
el('scope').onchange=showScene
el('reference').onchange=showScene
el('reset').onclick=panes.reset
const angles=el('angles').querySelectorAll('button')
for (const b of angles) b.onclick=()=>{
  angles.forEach(other=>other.setAttribute('aria-pressed',String(other===b)))
  panes.setView(b.dataset.view)
}
const [target,start]=location.hash.slice(1).split('.')
list(target,Number(start)-1)
