import {comparison} from '../../minimal13/viewer/panes.js'

const el=id=>document.getElementById(id)
const {runs,pairs,scenes,test,frozen}=JSON.parse(el('records').textContent)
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
  const failed=Object.entries(truth.requirements).filter(([,v])=>v===false).map(([k])=>k)
  reasons(block,'미충족 기준',failed)
  for(const [method,title] of [['rule','1층 · 규칙'],['B','2층 · 기존 B'],['V','2층 · 변경 V']]) {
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
    checks(block,verdict.checks)
  }
  add(block,'h4','독립 실측')
  table(block,['측정 항목','결과'],Object.entries(truth.measured))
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
  if(s.question)add(before,'p',s.question)
  if(s.intent?.plan)add(before,'p',s.intent.plan.plan??s.intent.plan)
  reasons(before,'설계로 해결할 수 없는 사유',s.reachability.reasons)
  if(s.reachability.state==='open')add(before,'p','적합 후보가 통과할지는 별도 확인이 필요합니다.')
  details(before,'원문 해석·허용 범위·고정 상태',s,'run-state')
  const post=add(split,'section')
  add(post,'h2','최종 · '+stateLabel(r))
  const after=add(post,'div',null,'block')
  add(after,'p','선택 '+(s.chosen??'없음')+'  /  '+s.status)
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
      checks(pane,b.checks)
      details(pane,'허용과 관측 편집',b.rights)
    }
    details(pane,'관측 변경',a.changes)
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
    filter===r.arm||filter==='chosen'&&r.state.normal||filter==='holds'&&r.state.reachability.blocked||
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
function switchTab(t) {
  tab=t
  for(const id of ['pairs','runs'])el(id).setAttribute('aria-pressed',String(id===t))
  options(el('filter'),t==='pairs'?[['all','전체 대조쌍']]:[
    ['all','전체 실행'],...Array.from(new Set(runs.map(r=>r.arm)),x=>[x,x+'군']),
    ['holds','설계 전 차단'],['missed','적합 선택 후 미전달'],['chosen','정상 전달'],['wrong','미달·미검증 전달']])
  el('guide').textContent=t==='pairs'?'동일 요청 · 독립 판정 기준의 적합 후보와 미달 후보':'사전 판정과 실제 전달은 별도 집계합니다.'
  list()
}
el('context').textContent=test?'화면 검사용 · 실험 15 기록과 16 대조 입력':'연구용 오프라인 기록 · 운영 반영 없음'
el('pairs').textContent='대조쌍 '+pairs.length
el('runs').textContent='설계 실행 '+runs.length
el('footer').textContent='동결 SHA-256  '+frozen+'  ·  구조 안전과 법규는 미검증입니다. 메타데이터만 변경되면 메시 색은 같을 수 있습니다.'
el('pairs').onclick=()=>switchTab('pairs')
el('runs').onclick=()=>switchTab('runs')
el('filter').onchange=()=>list()
el('mode').onchange=display
el('focus').onchange=()=>canvas.show(...focusData,el('focus').value)
for(const button of document.querySelectorAll('[data-angle]'))button.onclick=()=>canvas.setView(button.dataset.angle)
switchTab('pairs')
