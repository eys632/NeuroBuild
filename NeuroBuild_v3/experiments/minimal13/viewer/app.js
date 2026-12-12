import {comparison} from './panes.js'

const el=id=>document.getElementById(id)
const {runs,base,archive,revision,expected,judgment}=JSON.parse(el('records').textContent)
const scores={met:'충족',partial:'부분',failed:'실패',unverified:'미검증'}
const actions={finish:'종료',repair:'수정',ask:'질문',inspect_base:'원본 재조사',inspect_candidate:'후보 재조사',review:'검토 보류',hold:'판단 보류'}
const states={verified:'검증 가능 조건 충족',partial:'부분 충족',review:'추가 확인',wrong:'명백한 위반',ask:'질문 필요',
  failed:'유효 후보 없음',blocked:'차단',unresolved:'미해결',duplicate_code:'중복 코드',python_failed:'Python 오류',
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
const flagFilters={
  '모든 결과':()=>true,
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
const filters=archive?['모든 결과','충족 후 모델 수정','미달 후 모델 종료','시스템 개입','미검증 후보']:Object.keys(flagFilters)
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
let run,index
el('batch').textContent=archive?'실험 12 자료 · 화면 시험':'실험 13'
el('mode').textContent=archive?'이전 기록 재생':'개발용 · 읽기 전용'
if (archive) document.title='NeuroBuild · 화면 시험 / 실험 12 자료'
if (judgment) {
  document.title='NeuroBuild · 실험 13 재판단'
  el('batch').textContent='실험 13 · 재판단'
  el('mode').textContent='30B · '+judgment.completed+' / '+judgment.expected
  document.querySelector('.rail-head h2').textContent='실험 12 실행'
  document.querySelector('#analysis h2').textContent='실험 12 판단 과정'
}
options('arm',[['','모든 실험군'],...values(runs.map(r=>r.arm)).sort().map(a=>[a,a+' · '+runs.find(r=>r.arm===a).model])])
options('seed',[['','모든 시드'],...values(runs.map(r=>r.seed)).sort().map(v=>[v,'시드 '+v])])
options('task',[['','모든 과제'],...values(runs.map(r=>r.task)).sort((a,b)=>a-b).map(v=>[v,'과제 '+v])])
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
    const score=archive?r.submission:picked(r)?.score
    const text=archive?'제출 '+scores[score]:score?'선택 '+scores[score]:'선택 없음'
    line.append(node('b',r.arm+' · 과제 '+r.task+' · '+r.seed),badge(node('span',null,'pill'),text,score))
    const status=r.selection?.normal?'정상 종료':state(r.status)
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
  index=i>=0&&i<run.attempts.length?i:defaultIndex(run)
  for (const b of el('runs').querySelectorAll('button')) b.setAttribute('aria-current',String(b.dataset.key===row.key))
  el('request').textContent=run.request
  el('model').textContent=(judgment?'실험 12 생성　':'')+run.arm+'군 · 과제 '+run.task+' · 시드 '+run.seed+'　/　'+run.model
  const selected=run.selectedIds.map(id=>base.items.find(o=>o.id===id)?.name||id)
  el('source').textContent=revision+'　·　'+(selected.length?'선택 '+selected.join(', '):'선택 객체 없음')
  el('time').textContent=state(run.status)+'　·　'+seconds(run.elapsed)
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
    if (last(t)) role.push('모델 '+modelAction(last(t).action)+(override(t)?' → '+modelAction(last(t).effective):''))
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
  if (judgment) replay(t)
  decisions(t)
  measurements(t)
  // Shareable within the local file, no requests or job data sent to a server.
  if (location.hash!=='#'+row.key+'.'+(index+1)) history.replaceState(null,'','#'+row.key+'.'+(index+1))
}

function replay(t) {
  const box=el('replay')
  box.replaceChildren()
  box.hidden=!t?.frame
  if (box.hidden) return
  const title=node('div',null,'line'),grid=node('div',null,'variants')
  title.append(node('h2','실험 13 · 30B 재판단'),node('small','기존 후보에 대한 응답만 비교합니다. 새 코드는 실행하지 않았습니다.'))
  box.append(title,grid)
  const names={old:'기존 입력',rename:'후보 명칭 변경',review:'검토 지침 변경',detailed:'상세 실측 제공'}
  for (const [key,name] of Object.entries(names)) {
    const v=t.judgments?.[key]
    const cell=node('section',null,v?'reviewed':'')
    const unavailable=key==='rename'&&run.arm==='A'?'변경할 명칭 없음':'기록 없음'
    cell.append(node('small',name),node('b',v?modelAction(v.action):unavailable))
    if (v) {
      const p=node('p',v.error||v.evidence||'설명 미기록')
      detail(cell,(v.error?'오류':'응답 근거')+' · '+seconds(v.duration),p)
      cell.title='입력 SHA-256 '+v.hash
    }
    grid.append(cell)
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
  el('delta').textContent=after?'원본 대비　+'+count('added')+' 추가 · '+count('changed')+' 변경 · '+after.removed.length+' 삭제':''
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
  } else paragraph(box,'기록 범위','실험 12의 마지막 제출을 평가한 자료입니다. 실험 13의 후보 선택은 포함하지 않습니다.')
  if (obs?.evidence) paragraph(box,'모델 설명',obs.evidence)
  if (t?.error || (!t&&run.error)) detail(box,'오류 기록',node('pre',t?.error||run.error))
  if (t?.comparison) {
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
  if (t?.review.length>1) detail(box,'모델 재검토 전체',node('pre',pretty(t.review)))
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
    detail(box,'사후 평가 관측값',node('pre',pretty(fact)))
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
