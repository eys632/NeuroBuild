import {comparison} from '../../minimal13/viewer/panes.js'

const el=id=>document.getElementById(id)
const {runs,pairs,scenes,test,frozen,replay,repair,dialogue,deliveries,main,report,preview,hashes}=JSON.parse(el('records').textContent)
const collections={runs,pairs,replay,repair,dialogue,deliveries}
const others=Object.keys(collections)
const score={met:'충족',partial:'부분 충족',failed:'미달',unverified:'미검증'}
const preName={entry:'입구 중단',open:'차단 확인 안 됨',warning:'고정 경고',empty:'빈 요구',unbound:'미결 조건',archive:'예전 기록'}
const action={finish:'종료',hold:'보류',repair:'수정',ask:'질문',inspect_base:'원본 조사',inspect_candidate:'후보 조사'}
const stringify=value=>typeof value==='string'?value:JSON.stringify(value)??'—'
const add=(parent,tag,value,style)=>{
  const node=document.createElement(tag)
  if(value!=null)node.textContent=stringify(value)
  if(style)node.className=style
  parent.append(node)
  return node
}
function details(parent,title,record,id,open=false) {
  if(record==null)return
  const box=add(parent,'details')
  box.open=open
  add(box,'summary',title)
  const pre=add(box,'pre',JSON.stringify(record,null,2))
  if(id)pre.id=id
}
function options(select,pairs) {
  select.replaceChildren()
  for(const [val,text] of pairs)add(select,'option',text).value=val
}
function table(parent,titles,rows) {
  if(!rows.length)return
  const grid=add(parent,'table'),header=add(grid,'tr')
  for(const title of titles)add(header,'th',title)
  for(const row of rows) {
    const tr=add(grid,'tr')
    for(const v of row)add(tr,'td',stringify(v))
  }
}
const stateLabel=r=>r.state.normal?'전달 · '+(score[r.state.verdict]||'미검증'):
 r.state.status==='needs_info'?'질문':r.state.chosen!=null?'미전달 · '+(score[r.state.verdict]||'미검증'):'미선택'
const permitted=b=>b==null?'미평가':b?'통과':'차단'
const reasons=(parent,title,list)=>{
  if(!list?.length)return
  if(typeof list==='string')list=[list]
  add(parent,'h4',title)
  const ul=add(parent,'ul')
  for(const item of list)add(ul,'li',item)
}
const checks=(parent,list)=>{
  if(!Array.isArray(list)||!list.length)return
  table(parent,['요구와 기준','실측','판정'],list.map(r=>{
    const q=r?.requirement,o=r?.observed
    const target=q?.metric?[q.quote,[q.metric,q.axis,q.frame].filter(Boolean).join(' · '),
      stringify(q.expected)+' '+(q.unit||'')].filter(Boolean).join('\n'):stringify(q??r)
    const reading=(o&&typeof o==='object'&&'value' in o)?
      [o.value==null?'미확인':stringify(o.value)+' '+(o.unit||''),o.method].filter(Boolean).join('\n'):
      stringify(o??r?.value)
    const verdict={supported:'지지',unknown:'미확인',conflict:'불일치'}[r?.state]||r?.state||r?.passed
    return [target,reading,verdict]
  }))
}
const canvas=comparison(el('stage'))
let tab='pairs',current,focusData
function renderScenes(before,after,left,right) {
  const [a,b]=[scenes[before],scenes[after]]
  focusData=[a,b,current.selected_ids]
  const ids=new Map()
  for(const mesh of [a,b])for(const it of mesh?.items||[])ids.set(it.id,it.name||it.kind)
  options(el('focus'),[['','전체 객체'],...Array.from(ids,([id,name])=>[id,name+' · '+id])])
  el('left').textContent=left
  el('right').textContent=right
  el('before').dataset.scene=before||''
  el('after').dataset.scene=after||''
  el('facts').replaceChildren()
  details(el('facts'),'장면별 IFC·메시 SHA-256과 객체 변동', [a,b].map(f=>!f?null:{
    ifc:f.hash,scene:f.sceneHash,removed:f.removed,
    objects:f.items.map(x=>({id:x.id,name:x.name,mesh:x.hash,change:x.change}))
  }),'mesh-evidence')
  canvas.show(...focusData)
}
function pairSide(parent,name,r) {
  const card=add(parent,'section')
  add(card,'h2',name==='positive'?'적합 후보':'미달 후보')
  const block=add(card,'div',null,'block')
  const {truth,result}=r
  add(block,'code','IFC '+truth.sha256)
  const failed=Object.entries(truth.requirements||{}).filter(([,v])=>v===false).map(([k])=>k)
  reasons(block,'미충족 기준',failed)
  for(const [method,title] of [['V','기존 V'],['W','개선 W']]) {
    const verdict=result?.[method]
    if(!verdict)continue
    const line=add(block,'h4',title+'  /  '+permitted(verdict.passed),'status'+(verdict.passed?'':' bad'))
    line.id=name+'-'+method
    if(verdict.reachability)add(block,'p','설계 전  '+(preName[verdict.reachability.state]||verdict.reachability.state))
    const orig=result.source?.[method]
    if(orig) {
      add(block,'p','모델 '+(action[orig.model_action]||orig.model_action||'검토 없음')+' → 제어 '+
        (action[orig.post_status]||orig.post_status))
      if(orig.error)add(block,'p',orig.error,'bad')
    } else if(verdict.action)add(block,'p','모델  '+(action[verdict.action]||verdict.action))
    reasons(block,'사전 고정 사유',verdict.reachability?.reasons)
    reasons(block,'최종 사유',verdict.reasons)
    if(orig)details(block,'허용 범위와 실제 편집',orig.observed)
    if(name==='negative')add(block,'p','실제 위반 적중  '+(verdict.hit==null?'미확인':verdict.hit?'예':'아니요'))
    details(block,'역할과 해제 근거',orig?.binding?.object_proof)
    checks(block,verdict.checks)
  }
  add(block,'h4','독립 실측')
  table(block,['측정 항목','결과'],Object.entries(truth.measured||{}))
  details(block,'독립 기준과 관측 원자료',truth,name+'-truth')
  details(block,'입구·허용 범위·언어 검토·제어 기록',result,name+'-result')
}
function display() {
  const pane=el('readout')
  pane.replaceChildren()
  const mode=el('mode').value
  const r=current
  if(tab==='pairs') {
    const p=r.positive,n=r.negative
    renderScenes(mode==='pn'?p.scene:r.original,mode==='op'?p.scene:n.scene,
      mode==='pn'?'적합 후보':'원본',mode==='op'?'적합 후보':'미달 후보')
    const split=add(pane,'div',null,'split')
    pairSide(split,'positive',p)
    pairSide(split,'negative',n)
    return
  }
  const s=r.state
  const a=r.stages.find(t=>String(t.n)===mode)
  renderScenes(r.original,a?.scene,'원본',a?'시도 '+a.n+' · '+(a.scene?score[a.score]||a.score:'장면 없음'):'후보 없음')
  const split=add(pane,'div',null,'split')
  const pre=add(split,'section')
  add(pre,'h2','설계 전 · '+(preName[s.reachability.state]||s.reachability.state))
  const before=add(pre,'div',null,'block')
  if(s.intent?.objects?.length){
    table(before,['객체','필수 변경','선택 변경'],s.intent.objects.map(z=>[z.id,z.required,z.optional]))
    details(before,'원문별 요구 연결',s.intent.links)
  }
  if(s.question)add(before,'p',s.question)
  if(s.intent?.plan)add(before,'p',s.intent.plan.plan??s.intent.plan)
  reasons(before,'설계로 해결할 수 없는 사유',s.reachability.reasons)
  if(s.reachability.state==='open')add(before,'p','적합 후보가 통과할지는 별도 확인이 필요합니다.')
  details(before,'원문 해석·허용 범위·고정 상태',s,'run-state')
  const post=add(split,'section')
  add(post,'h2','최종 · '+stateLabel(r))
  const after=add(post,'div',null,'block')
  add(after,'p','선택 '+(s.chosen??'없음')+'  /  '+s.status)
  details(after,'두 군의 차이와 형상 비교',r.difference)
  details(after,'호출 수와 소요 시간',r.cost)
  if(s.reason)add(after,'p',s.reason)
  if(s.stage_error)add(after,'p',s.stage_error)
  if(a) {
    add(after,'p','표시 중인 시도 '+a.n+' · '+a.status)
    if(a.error)add(after,'p',a.error,'bad')
    reasons(after,'독립 평가에서 미달한 조건',a.unmet)
    if(a.ifc)add(after,'code','IFC '+a.ifc)
    details(after,'독립 판정·실측·검토 기록',a,'run-stage')
    if(!a.reviews.length)add(after,'p','이 시도에는 검토 기록이 없습니다.')
    for(const [i,review] of a.reviews.entries()) {
      add(pane,'h3','검토 '+(i+1)+'  /  '+(action[review.action]||review.action)+' → '+(action[review.effective]||review.effective))
      const b=review.binding
      if(review.reason)add(pane,'p',review.reason)
      reasons(pane,'경고',b.warnings)
      reasons(pane,'위반',b.violations)
      if(b.role_diagnostic){
        const x=b.role_diagnostic
        add(pane,'p','역할 진단 · 모델 '+x.model+' / 기대 '+x.expected+(x.mismatch?' · 불일치':''),'finding'+(x.mismatch?' risk':''))
      }
      checks(pane,b.checks)
      details(pane,'객체별 판정과 거절 해제 근거',b.object_proof)
      details(pane,'허용과 관측 편집',b.rights)
    }
    details(pane,'관측 변경',a.delta||a.changes)
    details(pane,'독립 판정 조건',a.checks)
    details(pane,'별도 측정치',a.measured)
  }
}
function select(r) {
  current=r
  for(const b of el('list').children)b.setAttribute('aria-pressed',String(b.dataset.key===r.key))
  el('request').textContent=r.request
  el('code').textContent=r.key
  el('subject').textContent='선택 객체  '+(r.selected_ids.join('  ·  ')||'없음')
  el('badge').textContent=tab==='pairs'?'대조 조건 · '+r.defect:stateLabel(r)
  const alt=tab==='runs'&&runs.find(x=>x.task===r.task&&x.seed===r.seed&&x.arm!==r.arm)
  el('alternate').hidden=!alt
  if(alt){
    el('alternate').textContent=alt.key+' 보기'
    el('alternate').onclick=()=>{el('filter').value='all';list(alt)}
  }
  if(tab==='pairs')options(el('mode'),[['pn','적합 ↔ 미달'],['op','원본 ↔ 적합'],['on','원본 ↔ 미달']])
  else {
    options(el('mode'),r.stages.length?r.stages.map(x=>[x.n,
      '시도 '+x.n+(x.n===r.state.chosen?' · 선택':'')+' · '+(x.scene?score[x.score]||x.score:x.status)]):[['','시도 없음']])
    if(r.state.chosen!=null)el('mode').value=r.state.chosen
  }
  display()
}
function list(active) {
  const side=el('list')
  side.replaceChildren()
  const filter=el('filter').value
  const rows=(tab==='pairs'?pairs:runs).filter(r=>filter==='all'||
    filter===r.arm||filter===r.subset||filter==='chosen'&&r.state.normal||filter==='holds'&&r.state.reachability.blocked||
    filter==='missed'&&r.state.verdict==='met'&&!r.state.normal||
    filter==='wrong'&&r.state.normal&&r.state.verdict!=='met')
  el('count').textContent=rows.length+'건'
  for(const r of rows) {
    const button=add(side,'button')
    button.dataset.key=r.key
    add(button,'b',r.key)
    if(tab==='runs')add(button,'small',stateLabel(r))
    add(button,'span',r.request)
    button.onclick=()=>select(r)
  }
  el('filter').disabled=tab==='pairs'
  el('filter').parentElement.nextElementSibling.hidden=!rows.length
  if(rows.length)select(active||rows[0])
  else add(side,'p','해당 기록이 없습니다.')
}
function renderReport() {
  const root=el('overview')
  const article=add(root,'article')
  add(article,'span',preview?'검산용 보관본 · 연구 16 문서':'연구 17 · 개발 평가','caption')
  if(main.length){
    add(article,'h1','객체별 검증과 실제 수정 결과')
    add(article,'p','회귀 과제와 새 전이를 구분했습니다. 분모는 해당 군의 전체 요청 수이며, 마지막 열은 정상 전달한 요청만 셉니다.')
    const wrapper=add(article,'div',null,'wide')
    table(wrapper,['과제','군','적합 전달','미달 전달','미검증 전달','첫 제출 적합','한 번 이상 적합','적합 보류','전달 중 미달'],
       main.map(r=>[r.cohort==='regression'?'기존 회귀':'새 전이',r.arm,r.normal_met,r.false_normal_per_job,
             r.normal_unverified,r.first_met,r.ever_met,r.selected_withheld,r.false_normal]))
    const nav=add(article,'div',null,'compact')
    for(const id of others)add(nav,'button',el(id).textContent).onclick=()=>switchTab(id)
    add(article,'p','V는 연구 16 기준선입니다. W는 이번 객체별 검증 방식입니다. 결과는 운영 Revision에 반영하지 않았습니다.')
  }
  // Treat markdown as text. Never run links, HTML or scripts from report/model fields.
  const inline=text=>text.replaceAll('**','').replaceAll(String.fromCharCode(96),'')
  const lines=report.split(/\r?\n/)
  let code
  for(let i=0;i<lines.length;i++){
    const line=lines[i].trim()
    if(line.startsWith(String.fromCharCode(96).repeat(3))){
      code=code?null:add(article,'pre','')
      continue
    }
    if(code){code.textContent+=lines[i]+'\n';continue}
    if(!line)continue
    const heading=line.match(/^(#{1,4})\s+(.+)/)
    if(heading){add(article,'h'+heading[1].length,inline(heading[2]));continue}
    if(line.startsWith('|')&&/^\s*\|[\s:|-]+$/.test(lines[i+1]||'')){
      const split=s=>s.trim().replace(/^\||\|$/g,'').split('|').map(t=>inline(t.trim()))
      const entries=[]
      i++
      while(lines[i+1]?.trim().startsWith('|'))entries.push(split(lines[++i]))
      table(add(article,'div',null,'wide'),split(line),entries)
      continue
    }
    add(article,'p',inline(line))
  }
  details(article,'원문 Markdown',report,'report-text')
  details(article,'화면이 대조한 입력 파일과 해시',hashes,'hashes')
}
function renderRecord(r) {
  const pane=el('readout')
  pane.replaceChildren()
  const wide=add(pane,'div',null,'wide')
  const yes=v=>v==null?'미확인':v?'예':'아니요'
  const summary=(text,risk)=>add(wide,'p',text,'finding'+(risk?' risk':''))
  if(tab==='repair'){
    current=r
    renderScenes(r.from,r.to,'수정 전 후보','수정 후 후보')
    const direction={down:'실측 오차 감소',up:'실측 오차 증가',same:'오차 유지'}[r.trend]
    add(wide,'p',(r.auxiliary?'보조 재구성 · ':'기존 실패 재현 · ')+(r.arm==='residual'?'실측 피드백':'기존 피드백'))
    summary(direction||'전후 오차 비교 불가',!direction||r.trend==='up')
    table(wide,['단계','독립 판정','오차 (m)','항목별 오차 (m)','조건'],['before','after'].map((k,i)=>{
      const t=r[k]
      return [i?'수정 후':'수정 전',score[t?.outcome]||t?.outcome||'후보 없음',t?.norm_m,t?.error_m,t?.flags]
    }))
    table(wide,['모델 호출','추론 (ms)','실행 (ms)','별도 판정 (ms)','경과 (ms)'],
      [[r.calls,r.inference_ms,r.execution_ms,r.judge_ms,r.total_ms]])
    reasons(wide,'충족으로 바뀐 조건',r.gained)
    reasons(wide,'미달로 바뀐 조건',r.lost)
    details(wide,'수정 입력과 측정 근거',r.feedback)
  }else if(tab==='dialogue'){
    summary(r.reserved?'사용자가 결정을 보류한 요청':'즉시 설계가 가능한 요청',r.reserved&&(!r.matched||r.prior_code))
    table(wide,['질문 적합','답변 전 코드','대화 재개','재질문','선택 적합','정상 전달'],
       [[yes(r.matched),yes(r.prior_code),yes(r.resumed),yes(r.reasked),yes(r.fit),yes(r.normal)]])
    for(const [k,label] of [['raw_question','원응답 질문'],['question','실제 질문'],['answer','사용자 답변'],
                           ['resolved_request','재개 요청'],['end_status','재개 종료 상태'],['error','오류']]){
      if(r[k]){add(wide,'h4',label);add(wide,'p',r[k])}
    }
    table(wide,['차례','시각','사건','기록'],(r.timeline||[]).map(t=>[t.n,t.at,t.kind,t.payload]))
    details(wide,'후보별 판정',r.evidence)
  }else if(tab==='replay'){
    summary(r.met?'독립 적합 후보':'독립 미달 또는 미검증 후보',!r.met)
    table(wide,['기존 판정','해제 보강','객체별 결합','모델 역할','기대 역할'],
          [[permitted(r.old),permitted(r.proof_only),permitted(r.combined),r.role,r.expected]])
    reasons(wide,'판정 근거',r.reasons)
    details(wide,'근거와 해제 내역',r.proof)
  }else{
    summary('독립 판정 · '+(score[r.verdict]||r.verdict),r.verdict!=='met'||r.issues?.length)
    add(wide,'p',r.assumption_note)
    if(r.proposed_defaults)add(wide,'p',r.proposed_defaults)
    table(wide,['원문 허용','Agent 허용','수행 의무','실측 필드'],
      [[r.source_scope,r.allowed,r.obligations,r.physical?.actual]])
    reasons(wide,'추가 검토 사유',r.issues)
    details(wide,'변경 내역과 추가된 객체',r.candidate_delta)
    details(wide,'원문 근거와 역할 진단',{role:r.role,rejected:r.rejected,proof:r.object_proof})
    checks(wide,r.policy)
    details(wide,'미검증 및 추가 확인 대상',r.unverified)
  }
  details(pane,'검산용 기록',r,'audit-row')
}
function setupExtra() {
  const label={
    replay:'이전 후보·관측·응답을 유지한 진단입니다.',
    repair:'한 번만 수정합니다. 정상 전달률에 포함하지 않습니다.',
    dialogue:'사용자가 답변한 대화의 실제 재개 여부를 구분합니다.',
    deliveries:'원문·허용·실제 변경·남은 확인 사항을 비교합니다.'
  }
  el('guide').textContent=label[tab]
  const data=collections[tab],arm=el('filter').value
  const side=el('list')
  const rows=data.filter(t=>arm==='all'||t.arm===arm)
  side.replaceChildren()
  el('count').textContent=rows.length+'건'
  el('filter').disabled=!rows.some(t=>t.arm)
  document.querySelector('main article').hidden=!rows.length
  if(!rows.length){add(side,'p','해당 기록이 없습니다.');return}
  for(const [i,r] of rows.entries()){
    const b=add(side,'button')
    const title=tab==='dialogue'?r.id:tab==='repair'?r.key+' · '+r.arm:r.key
    add(b,'b',title)
    add(b,'span',r.request||r.outcome||r.status)
    b.onclick=()=>{
      for(const t of side.children)t.setAttribute('aria-pressed',String(t===b))
      el('code').textContent=title
      el('request').textContent=r.request||'수정 전후의 독립 측정 결과'
      el('subject').textContent=r.candidate||r.ifc||r.conversation_id||r.job_id||''
      el('badge').textContent=tab==='replay'?(r.key.startsWith('V-P')?'통제쌍 고정':'실설계 고정'):el(tab).textContent.split(' ')[0]
      const alt=el('alternate')
      alt.hidden=tab!=='deliveries'
      alt.textContent='설계 화면 보기'
      alt.onclick=()=>{switchTab('runs');list(runs.find(s=>s.key===r.key))}
      renderRecord(r)
    }
  }
  side.firstChild.click()
}
function switchTab(t) {
  tab=t
  for(const id of ['report',...others])el(id).setAttribute('aria-pressed',String(id===t))
  el('overview').hidden=t!=='report'
  el('explorer').hidden=t==='report'
  el('guide').textContent='실험 기록 · 읽기 전용'
  if(t==='report')return
  const frames=t==='runs'||t==='pairs'
  for(const id of ['stage','tools','legend','facts'])el(id).hidden=!(frames||t==='repair')
  el('mode').hidden=!frames
  if(!frames) {
    options(el('filter'),[['all','전체 기록'],...Array.from(new Set(collections[t].map(r=>r.arm).filter(Boolean)),x=>[x,x])])
    return setupExtra()
  }
  options(el('filter'),t==='pairs'?[['all','전체 대조쌍']]:[
    ['all','전체 실행'],...Array.from(new Set(runs.map(r=>r.arm)),x=>[x,x+'군']),
    ['unseen','새 전이'],['holds','설계 전 차단'],['missed','적합 선택 후 미전달'],['chosen','정상 전달'],['wrong','미달·미검증 전달']])
  el('guide').textContent=t==='pairs'?'동일 요청 · 독립 판정 기준의 적합 후보와 미달 후보':'사전 판정과 실제 전달은 별도 집계합니다.'
  list()
}
el('context').textContent=test?'화면 검사용 · 연구 16 실행·17 대조 입력':'연구용 오프라인 기록 · 운영 반영 없음'
el('pairs').textContent='대조쌍 '+pairs.length
el('runs').textContent='설계 실행 '+runs.length
el('footer').textContent='동결 SHA-256  '+frozen+'  ·  구조 안전과 법규는 미검증입니다. 메타데이터만 변경되면 메시 색은 같을 수 있습니다.'
for(const id of ['report',...others]){
  if(!['runs','pairs','report'].includes(id))el(id).append(' '+collections[id].length)
  el(id).onclick=()=>{switchTab(id);window.scrollTo(0,0)}
}
el('filter').onchange=()=>['runs','pairs'].includes(tab)?list():setupExtra()
el('mode').onchange=display
el('focus').onchange=()=>canvas.show(...focusData,el('focus').value)
for(const button of document.querySelectorAll('[data-angle]'))button.onclick=()=>canvas.setView(button.dataset.angle)
renderReport()
switchTab('report')
