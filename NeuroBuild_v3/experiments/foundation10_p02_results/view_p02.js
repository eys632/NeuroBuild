// Read-only. All strings from the model, a failure record or a brief go through textContent.
const study = JSON.parse(document.getElementById('review').textContent)
const el = id => document.getElementById(id)
const opt = id => el(id).value
function add(parent, tag, text, cls) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text != null) node.textContent = text
  parent.appendChild(node)
  return node
}
function button(parent, label, fn, hint) {
  const node = add(parent, 'button', label)
  node.type = 'button'
  if (hint) node.title = hint
  node.onclick = fn
  return node
}
function fold(parent, title, open=false) {
  const branch = add(parent, 'details')
  add(branch, 'summary', title)
  branch.open = open
  return branch
}
function table(parent, headers, rows) {
  const root = add(add(parent, 'div', null, 'table-wrap'), 'table')
  const title = add(add(root, 'thead'), 'tr')
  headers.forEach(h => add(title, 'th', h))
  const body = add(root, 'tbody')
  rows.forEach(row => {
    const line = add(body, 'tr')
    row.forEach(cell => add(line, 'td', cell))
  })
  return body
}
const human = new Intl.NumberFormat('ko-KR', {maximumFractionDigits:4})
const fmt = x => Number.isFinite(x) ? (Math.abs(x)<.00005 ? '0' : human.format(x)) : '—'
const signed = x => Number.isFinite(x) ? (x>=.00005?'+':'') + fmt(x) : '—'
const spanText = span => span.map(fmt).join(' ~ ')
const keyvals = obj => Object.entries(obj).map(([k,v]) => k + ' = ' + fmt(v)).join('　')
const interval = ranges => ranges.length ? ranges.map(spanText).join(' / ') : '빈 구간'
const armNames = {direct:'직접 작성', operator:'연산 제공'}
const familyNames = ['', '차음판', '통풍구', '차양', '배수로', 'T자 개구부', '선반']
const markers = ['', '짧은 차음판 오른쪽 끝 X', '칸막이 중심 X', '차양 앞 경계 Y', '배수로 시작점 Y', '개구부 하단 Z', '가운데 선반 바닥 Z']
const stages = {
  pass:'전체 성공', submission:'제출 실패', initial:'최초 실측 실패', cad:'형상 생성 실패',
  readback:'재개방 실패', edit:'편집 실패', invalid:'무효 입력 실패'
}
const stateNames = {
  ok:'실측 통과', geometry:'실측 불일치', accepted_invalid:'무효 오수락',
  numeric:'수치 오류', readback:'재개방 실패', unreached:'미도달', cad:'형상 생성 실패', engine:'생성 실패'
}
const comparisons = {arms:'두 방식', start:'최초와 편집', previous:'직전과 편집', intents:'두 의도'}
const outcomes = {all:'전체', recovered:'회복', lost:'손실', both:'공동 성공', neither:'공동 실패'}
const outcomeStyle = {recovered:'good',lost:'bad',both:'good',neither:''}
const relation = {output:'최종 입체에 연결', comparison_only:'비교식만 사용', unused:'미사용', unresolved:'미확정'}
const labels = {
  start:'최초', x:'변수 1', xy:'1 → 2', ux:'2 복원', home1:'1 복원',
  y:'변수 2', yx:'2 → 1', uy:'1 복원', home2:'2 복원',
  extra1:'추가 1', extra2:'추가 2', edge:'경계 전', near:'인접 유효', bad:'무효 1', far:'무효 2'
}
const steps = Object.keys(labels)
const angle = {iso:[.56,.49],front:[0,0],side:[Math.PI/2,0],plan:[0,Math.PI/2]}
const colors = {o:[62,137,172],j:[224,147,71],k:[131,117,184]}
const familyOf = c => study.families[c.family]
const duo = pair => pair.keys.map(k => study.cases[k])
const won = c => c.row.stage === 'pass'
const tone = s => s.passed ? 'good' : s.status === 'unreached' ? '' : 'bad'
const legend = s => s.status === 'guard'
  ? (s.passed ? '정상 거부' : s.boundary === 'rejected' ? '유효 오거부' : '거부 근거 부족')
  : stateNames[s.status] || s.status
function mark(parent, good, title) {
  const dot = add(parent, 'span', good==null?'—':good?'✓':'×', 'mark '+(good==null?'':good?'good':'bad'))
  dot.title = title
  dot.setAttribute('aria-label',title)
}
function describe(c, id) {
  return armNames[c.arm] + ' · 의도 ' + c.intent + ' · ' + labels[id]
}
function findBestPair() {
  // Prefer an informative split with two actual saved edits. All assignments remain selectable.
  const visible = (pair, step) => duo(pair).every(c => c.states[step].saved && !c.states[step].unsupported)
  const split = pair => ['recovered','lost'].includes(pair.outcome)
  return study.pairs.find(p => split(p) && visible(p, 'x'))
    || study.pairs.find(p => visible(p, 'x'))
    || study.pairs.find(p => visible(p, 'start'))
    || study.pairs.find(p => duo(p).some(c => c.states.start.saved))
    || study.pairs[0]
}
let group = 'all', mode = 'arms', pair = findBestPair()
let step = duo(pair).some(c => c.states.x.saved) ? 'x' : 'start'
let views = [], yaw = angle.iso[0], pitch = angle.iso[1], zoom = 1, pan = [0,0], pendingDraw = false
function allowed() {
  return study.pairs.filter(p => (group === 'all' || p.outcome === group)
    && (!opt('family') || p.family === +opt('family')) && (!opt('seed') || p.seed === +opt('seed')))
}
function centerChoice(scroll, child) {
  if (!child) return
  const outer = scroll.getBoundingClientRect(), inner = child.getBoundingClientRect()
  if (inner.left < outer.left || inner.right > outer.right)
    scroll.scrollLeft += inner.left - outer.left - (outer.width-inner.width)/2
  if (inner.top < outer.top || inner.bottom > outer.bottom)
    scroll.scrollTop += inner.top - outer.top - (outer.height-inner.height)/2
}
function choose(p) {
  if (pair.family !== p.family) reset()
  pair = p
  change()
}
function toAll() {
  group = 'all'
  el('family').value = el('seed').value = ''
  change()
}
function change() {
  const filtered = allowed(), list = el('catalog')
  el('count').textContent = filtered.length+' / 36건'
  el('empty').hidden = filtered.length > 0
  el('active').hidden = !filtered.length
  const position = list.scrollTop, offset = list.scrollLeft
  list.replaceChildren()
  for (const b of el('outcomes').children) b.setAttribute('aria-pressed', String(b.dataset.code === group))
  if (!filtered.length) return
  if (!filtered.includes(pair)) pair = filtered[0]
  let last = 0
  for (const p of filtered) {
    const title = familyNames[p.family]+' · '+p.intent
    const b = button(list,null,()=>choose(p),outcomes[p.outcome])
    b.setAttribute('aria-current',String(p===pair))
    if (p.family!==last && last) b.className='hard'
    last = p.family
    add(b,'span',title)
    add(b,'span',p.seed,'seed')
    for (const c of duo(p)) mark(b,won(c),armNames[c.arm]+' '+stages[c.row.stage])
  }
  list.scrollTop = position
  list.scrollLeft = offset
  centerChoice(list, list.querySelector('[aria-current=true]'))
  const i = filtered.indexOf(pair)
  el('at').textContent = (i+1)+' / '+filtered.length
  el('prev').disabled = i === 0
  el('next').disabled = i === filtered.length-1
  el('prev').onclick = () => choose(filtered[i-1])
  el('next').onclick = () => choose(filtered[i+1])
  refresh()
}
function columns() {
  const c = duo(pair)[opt('arm')==='operator'?1:0]
  if (mode==='intents') return ['a','b'].map(i => duo(study.pairs.find(p =>
    p.family===pair.family && p.seed===pair.seed && p.intent===i)).find(v=>v.arm===c.arm))
  return mode==='arms' ? duo(pair) : [c,c]
}
function renderIntro(cs) {
  const both = mode === 'intents'
  const f = familyOf(cs[0])
  el('subject').textContent = familyNames[pair.family] + (both ? ' · 두 의도' : ' · 의도 '+pair.intent)
    + '　시드 '+pair.seed
  const badge = el('outcome')
  badge.className = 'badge ' + (both ? '' : outcomeStyle[pair.outcome])
  badge.textContent = both ? armNames[opt('arm')] : outcomes[pair.outcome]
  const brief = el('brief'), original=el('original')
  brief.replaceChildren()
  original.replaceChildren()
  for (const i of both ? ['a','b'] : [pair.intent]) {
    const line = add(brief, 'div', null, 'line')
    if (both) add(line,'span',i,'badge')
    add(line, 'span', f.distinct[i])
    if (both) add(original,'h4','의도 '+i)
    add(original,'p',f.requests[i])
  }
  add(original,'p','최초 입력　'+keyvals(f.edits.start.inputs),'note')
}
function renderSteps(cs, edit) {
  const list = el('steps')
  list.replaceChildren()
  const targets = cs[0]===cs[1] ? cs.slice(0,1) : cs
  const failed = steps.find(id=>targets.some(c=>c.first===id))
  el('failure').disabled = !failed
  el('failure').onclick = () => { if (failed) go(failed) }
  for (const id of steps) {
    const title = labels[id]+'　'+keyvals(edit[id].inputs)
    const b = button(list, labels[id], ()=>go(id), title)
    b.setAttribute('aria-pressed', String(id===step))
    const marks = add(b,'span',null,'duet')
    for (const c of targets) {
      const s = c.states[id]
      mark(marks, s.status==='unreached'?null:s.passed, describe(c,id)+' '+legend(s))
    }
  }
  centerChoice(list,list.querySelector('[aria-pressed=true]'))
}
function badge(root, name, cls) {
  return add(root, 'span', name,'badge '+cls)
}
function connection(c) {
  if (c.arm==='operator' && c.row.selected==null && c.text?.includes('place'))
    return '원문에 place 표기 · 선택 판정 불명'
  return c.arm==='direct' ? '직접식' : c.row.selected==null ? 'place 선택 불명'
    : !c.row.selected ? 'place 미선택' : c.row.connected===true ? 'place 출력 연결'
    : c.row.connected===false ? 'place 연결 없음' : 'place 연결 미확정'
}
function missing(c,s) {
  if (s.unsupported) return ['표면 표시 보류', s.unsupported.join(' · ')]
  if (s.status==='guard') return [legend(s), '비교 명령에 따라 이 상태의 입체를 저장하지 않았습니다.']
  if (c.reply==='truncated') return ['출력 한도 도달', '제출이 완료되지 않아 형상이 없습니다.']
  if (s.status==='unreached') {
    if (c.first==='parse') return ['명령 해석 실패',c.reason || '제출된 명령을 해석하지 못했습니다.']
    return ['이 상태에 도달하지 못함',c.reason || '선행 결과를 저장하지 못해 이 편집을 생략했습니다.']
  }
  return [legend(s), s.reason || c.reason || '재개방을 완료한 입체가 없습니다.']
}
function scene(c, id) {
  const state=c.states[id], edit=familyOf(c).edits[id]
  const pane = add(el('drawings'),'article',null,'pane')
  const title = add(pane,'div',null,'line')
  add(title,'h3',describe(c,id))
  badge(title,legend(state),tone(state))
  const sub=add(pane,'div',null,'sub')
  add(sub,'b',keyvals(edit.inputs))
  add(sub,'span',connection(c))
  const stage=add(pane,'div',null,'scene')
  if (!state.saved || state.unsupported) {
    const blank=add(stage,'div',null,'blank'), parts=missing(c,state)
    add(blank,'h3',parts[0])
    add(blank,'span',parts[1])
  } else {
    const canvas=add(stage,'canvas')
    canvas.tabIndex=0
    canvas.setAttribute('aria-label',describe(c,id)+'의 저장 입체. 방향키로 회전')
    const key=add(stage,'div',null,'legend')
    const objects = Object.entries(state.objects).map(([name,item])=>{
      const color=colors[name], nameplate=add(key,'span')
      add(nameplate,'i').style.backgroundColor='rgb('+color.join(',')+')'
      add(nameplate,'b',name)
      return {mesh:study.meshes[item.sha256],color}
    })
    const targets=edit.role==='invalid'?null:edit.targets[c.intent]
    views.push({canvas,objects,targets})
    attach(canvas)
  }
  const values=add(pane,'div',null,'position')
  if (edit.role==='invalid') {
    add(values,'h3','요구한 동작 · 입력 거부 및 보존')
    add(values,'p',state.passed?'기존 형상을 보존했습니다.':state.saved?'무효 입력이 수락되어 형상이 저장됐습니다.':'정상 거부가 확인되지 않았습니다.','note')
  } else if (state.feature) {
    const m=state.feature
    const error=Number.isFinite(m.actual) && Number.isFinite(m.expected) ? m.actual-m.expected : null
    add(values,'h3',markers[c.family]+' · '+m.source)
    const nums=add(values,'div',null,'numbers')
    for (const [title,text] of [['기대',fmt(m.expected)],['실측',fmt(m.actual)],['오차',signed(error)]]) {
      const col=add(nums,'div')
      add(col,'small',title+' (mm)')
      add(col,'b',text,title==='오차'&&Math.abs(error)>.0500000001?'warn':'')
    }
    if (error==null) add(values,'p','측선 구간 수가 달라 대표 위치를 확정할 수 없습니다.','note')
  } else {
    add(values,'h3',markers[c.family])
    add(values,'p',state.saved?'대표 위치를 특정하지 못했습니다. 개별 실측값을 확인하세요.':'이 상태의 실측값이 없습니다.','note')
  }
}
function article(dst,c,id) {
  const node = add(el(dst),'article')
  add(node,'h3',describe(c,id))
  return node
}
function problems(root,state) {
  if (state.discrepancies?.length) {
    const errors=state.discrepancies
    const t=fold(root,'기준을 벗어난 측정 '+errors.length+'건')
    table(t,['대상 · 항목','기대','실측','오차','허용차','단위'],errors.map(d=>
      [d.object+' · '+d.label,fmt(d.target),fmt(d.actual),signed(d.actual-d.target),fmt(d.tolerance),d.unit]))
  }
}
function rationale(c,id) {
  const s=c.states[id], root=article('reasons',c,id)
  const first=c.states[c.first]
  badge(root,stages[c.row.stage],won(c)?'good':'bad')
  if (won(c)) add(root,'p','최초 형상, 유효 편집과 복원, 무효 입력의 거부와 보존을 모두 통과했습니다.')
  else if (first) {
    const title='최초 실패　'+labels[c.first]+' · '+legend(first)
    if (id!==c.first) button(root,title+' ↗',()=>go(c.first))
    else add(root,'p',title,'caption')
    if (first.discrepancies?.length) {
      const d=first.discrepancies[0]
      add(root,'p',d.object+' · '+d.label+'　기대 '+fmt(d.target)+' / 실측 '+fmt(d.actual)+' '+d.unit
          +'　오차 '+signed(d.actual-d.target)+' '+d.unit,'warn')
    } else if (first.reason) add(root,'p',first.reason,'warn')
    else if (first.status==='accepted_invalid') add(root,'p','입력을 거부해야 할 때 형상을 생성했습니다.','warn')
    else if (first.status==='guard') add(root,'p','요구한 경계 동작과 비교식의 결과가 일치하지 않습니다.','warn')
  } else {
    if (c.issue) add(root,'p','제출 검사 · '+c.issue)
    add(root,'p',missing(c,s).join(' · '),'warn')
  }
  if (s.reason && s!==first) add(root,'p',s.reason)
  problems(root,s)
  if (s.flags && Object.keys(s.flags).length) {
    const t=fold(root,'비교 명령의 수치 판정')
    add(t,'pre',JSON.stringify(s.flags,null,2))
  }
  if (c.arm==='operator' && c.row.selected==null && c.text?.includes('place'))
    add(root,'p','원문에 소문자 place가 있습니다. 명령을 완전히 읽지 못해 정식 선택과 연결 판정을 내릴 수 없습니다.','note')
  const usage = c.row
  add(root,'p','토큰 입력 '+fmt(usage.tokens_in)+' · 출력 '+fmt(usage.tokens_out)+'　요청 대기 '+fmt(usage.latency_ms)+' ms','note')
}
function operands(c,id) {
  const state=c.states[id], root=article('logic',c,id)
  badge(root,connection(c),c.row.connected===true?'good':'')
  for (const entry of c.placements) {
    const name=entry.raw, current=state.placements?.find(p=>p.path===entry.path)
    const line=add(root,'div',null,'formula')
    const alignment={min:'최소 경계',center:'중심',max:'최대 경계'}[name.align]
    const adjust={min:'',center:' − 크기/2',max:' − 크기'}[name.align]
    add(line,'h4',name.axis+' · '+alignment+' · '+(relation[entry.connection]||'연결 불명')
      +(entry.outputs?.length?'　'+entry.outputs.join(', '):''))
    add(line,'code','기준점 ('+name.base+') + 거리 ('+name.offset+')'+adjust+'　크기 '+name.size)
    if (current) {
      add(line,'p','기준점 '+fmt(current.base)+' · 거리 '+signed(current.offset)+' · 크기 '+fmt(current.size)+' mm')
      add(line,'b','맞출 위치 '+fmt(current.target)+' → 시작 '+fmt(current.start)+' mm')
      for (const part of current.spans) {
        const note=part.size_match==null?'비교 불명':part.size_match?'크기 일치':'크기 불일치'
        add(line,'p',part.extrude+' · 명령 크기 '+fmt(part.command_size)+' mm · '+note,
          part.size_match===false?'warn':'note')
      }
    } else add(line,'p','이 상태는 계산 근거가 없습니다.','note')
    add(line,'small',entry.path)
  }
  if (state.command.length) {
    const t=fold(root,'명령에서 읽은 축 구간 · 탐색 자료')
    table(t,['돌출','축','기대 구간','명령 구간','위치'],state.command.map(m=>[
      m.extrude,m.reference.axis,spanText(m.reference.interval),spanText(m.command),m.matched?'일치':'차이']))
    add(t,'p','직교 돌출 중 대응 가능한 구간만 대조했습니다. 최종 판정은 독립 실측을 따릅니다.','note')
  }
  if (c.expressions.length) {
    const t=fold(root,'모델이 작성한 산식 '+c.expressions.length+'개', !c.placements.length)
    table(t,['응답 위치','산식'],c.expressions.map(m=>[m.path,m.text]))
  }
  if (c.text!=null) {
    const t=fold(root,'모델 응답 원문', !c.placements.length&&!c.expressions.length)
    add(t,'pre',c.text)
  } else add(root,'p','정상 완료된 제출 원문이 없습니다.','note')
}
function measurements(c,id) {
  const state=c.states[id], root=article('measures',c,id)
  if (!state.objects) {
    add(root,'p',missing(c,state).join(' · '),'note')
    return
  }
  if (familyOf(c).edits[id].role==='invalid') add(root,'p','무효 입력의 실측량은 오수락을 설명하는 자료입니다.','warn')
  for (const [name,obj] of Object.entries(state.objects)) {
    add(root,'h4','입체 '+name)
    table(root,['체적 (mm³)','기대','실측','누락','잉여'],[['재료',fmt(obj.targetVolume),fmt(obj.volume),fmt(obj.missing),fmt(obj.extra)]])
    const bounds=fold(root,'외곽 · 잔류 · 입체 사이 거리')
    table(bounds,['축','최소','최대','길이'],[...'XYZ'].map((axis,k)=>
      [axis,fmt(obj.bbox[k]),fmt(obj.bbox[k+3]),fmt(obj.bbox[k+3]-obj.bbox[k])]))
    add(bounds,'p','최대 잔류 '+fmt(obj.residual)+' mm · 최대 누락 길이 '+fmt(obj.gap)+' mm · 직교축 이탈 '+fmt(obj.angle)+'°')
    if (Object.keys(obj.separation).length) {
      add(bounds,'p','입체 사이 최단 거리 (mm)　'+keyvals(obj.separation))
      add(bounds,'p','겹침 체적 (mm³)　'+keyvals(obj.overlap))
    }
    add(bounds,'p','BREP SHA-256　'+obj.sha256,'note')
    const rays=fold(root,'측선 '+obj.rays.length+'개의 단면 구간')
    table(rays,['측선 · 고정 좌표','기대 재료 구간','실측 재료 구간'],obj.rays.map((r,i)=>{
      const other=r.origin.flatMap((v,k)=>k===r.axis?[]:['XYZ'[k]+'='+fmt(v)])
      return ['XYZ'[r.axis]+' '+(i+1)+' · '+other.join(' '),interval(r.expected),interval(r.actual)]
    }))
  }
}
function editHistory(cs) {
  const left=cs[0]===cs[1] ? [cs[0]] : cs
  const names=left.map(c=>armNames[c.arm]+' '+c.intent)
  const body=table(el('history'),['단계','선행 상태','입력',...names],[])
  for (const id of steps) {
    const edit=familyOf(cs[0]).edits[id]
    const line=add(body,'tr',null,id===step?'active':'')
    button(add(line,'td'),labels[id],()=>{go(id);el('steps').scrollIntoView({block:'start'})})
    add(line,'td',labels[edit.parent] || '—')
    add(line,'td',keyvals(edit.inputs))
    for (const c of left) {
      const s=c.states[id]
      badge(add(line,'td'),legend(s),tone(s))
    }
  }
}
function go(id) {
  step=id
  refresh()
}
function refresh() {
  const cs=columns(), edits=familyOf(cs[0]).edits
  const ids=[mode==='start'?'start':mode==='previous'?edits[step].parent||'start':step,step]
  for (const b of el('modes').children) b.setAttribute('aria-pressed',String(b.dataset.mode===mode))
  el('arm').hidden = mode==='arms'
  renderIntro(cs)
  renderSteps(cs, edits)
  for (const id of ['drawings','reasons','logic','measures','history']) el(id).replaceChildren()
  views=[]
  cs.forEach((c,index)=>{
    const id=ids[index]
    scene(c,id)
    rationale(c,id)
    operands(c,id)
    measurements(c,id)
  })
  el('wire').disabled = !views.some(view=>view.targets)
  editHistory(cs)
  queueDraw()
}
function showProbe() {
  const entry=study.probes[+opt('task')], rel=entry.relation
  const headline=el('probeOutcome')
  headline.className='badge '+outcomeStyle[entry.outcome]
  headline.textContent=outcomes[entry.outcome]
  el('given').textContent=rel.axis+'축 · '+rel.align+' 정렬　기준점 '+rel.base+'　부호 거리 '+rel.offset+'　크기 '+rel.size
  const eq=el('equations'), coords=el('coordinates'), detail=el('explanation')
  eq.replaceChildren();coords.replaceChildren();detail.replaceChildren()
  const names={start:'최초',move:'위치 변경',size:'크기 변경',both:'결합 변경',restore:'복원'}
  const reasons={expression:'식 해석 실패',relation:'관계 전사 실패',conversion:'변환 검토 필요',unresolved:'좌표 불일치 · 원인 미확정'}
  const points=Object.entries(entry.steps)
  for (const [arm,record] of Object.entries(entry.arms)) {
    const box=add(eq,'div')
    const first=entry.steps[record.first]?.[arm]
    const status=record.stage==='pass'?'통과':first?names[record.first]+' · '+(reasons[first.diagnosis]||'실패'):'제출 실패'
    add(box,'h4',armNames[arm]+' · '+status)
    add(box,'pre',record.text??'정상 완료 응답 없음')
    if (first?.reason) add(box,'p',first.reason,'warn')
  }
  const error=(side,truth)=>Number.isFinite(side?.start)?signed(side.start-truth.start):'—'
  const copy=v=>v==null?'—':v?'일치':'차이'
  const data=points.map(([k,s])=>[names[k],keyvals(s.inputs),fmt(s.truth.start),
    fmt(s.direct?.start),error(s.direct,s.truth),fmt(s.operator?.start),error(s.operator,s.truth),copy(s.operator?.copied)])
  const body=table(coords,['상태','입력','기대','직접','오차','연산','오차','관계 전사'],data)
  points.forEach(([,s],n)=>{
    if (s.direct?.coordinate===false) body.rows[n].cells[4].className='bad'
    if (s.operator?.coordinate===false) body.rows[n].cells[6].className='bad'
    if (s.operator?.copied===false) body.rows[n].cells[7].className='bad'
  })
  const more=fold(detail,'연산 제공군의 기준점 · 거리 · 크기')
  const describePart=o=>o?[o.base,o.offset,o.size].map(fmt).join(' / '):'—'
  table(more,['단계','주어진 값','연산에 사용한 값'],points.map(([key,s])=>
    [names[key],describePart(s.truth),describePart(s.operator?.operands?.[0])]))
}
function totals() {
  const main=study.paired, indiv=study.individual
  const counts=study.numeric
  table(el('numericTotals'),['최종 통과','직접','연산','회복','손실'],
    [['계산 진단 / '+counts.n,counts.direct,counts.operator,counts.recovered,counts.lost]])
  study.probes.forEach((entry,index)=>{
    const name='진단 '+entry.family+' · 시드 '+entry.seed+' · '+outcomes[entry.outcome]
    el('task').add(new Option(name,index))
  })
  const selected=study.probes.findIndex(p=>p.outcome==='recovered')
  el('task').selectedIndex=Math.max(0,selected)
  el('probes').onclick=()=>{showProbe();el('probe').showModal()}
  el('task').onchange=showProbe
  el('directTotal').textContent=main.direct+' / '+main.n
  el('opTotal').textContent=main.operator+' / '+main.n
  const pp=100*main.delta/main.n
  el('delta').textContent=(pp>0?'+':'')+pp.toFixed(1)+'%p'
  table(el('totals'),['항목','직접','연산','회복','손실'],[['두 의도 동시',main],['개별 설계',indiv]]
    .map(([label,v])=>[label+' / '+v.n,v.direct,v.operator,v.recovered,v.lost]))
}
function route() {
  const [key,id,style]=location.hash.slice(1).split('/')
  const selected=study.pairs.find(p=>p.keys.includes(key))
  if (selected) {
    pair=selected
    el('arm').value=study.cases[key].arm
    mode=Object.hasOwn(comparisons,style)?style:'arms'
    step=Object.hasOwn(labels,id)?id:'x'
    group='all'
    el('family').value=el('seed').value=''
  }
  change()
}
// Only draw the external creases of the independent material cells. Internal
// partitions and coplanar seams are not edges of the expected solid.
function contours(boxes) {
  const axes=[0,1,2].map(d=>[...new Set(boxes.flatMap(v=>[v[d],v[d+3]]))].sort((a,b)=>a-b))
  function occupied(idx) {
    const center=idx.map((k,d)=>(axes[d][k]+axes[d][k+1])/2)
    return boxes.some(v=>center.every((p,d)=>p>v[d]&&p<v[d+3]))
  }
  const vertices=[]
  for (let d=0;d<3;d++) {
    const a=(d+1)%3, b=(d+2)%3
    for (let t=0;t<axes[d].length-1;t++) {
      for (let i=0;i<axes[a].length;i++) for (let j=0;j<axes[b].length;j++) {
        const idx=[]
        idx[d]=t
        const cells=[[0,0],[-1,0],[-1,-1],[0,-1]].map(([x,y])=>{
          idx[a]=i+x; idx[b]=j+y
          return occupied(idx)
        })
        const count=cells.filter(Boolean).length
        if (count===1 || count===3 || (count===2 && cells[0]===cells[2])) {
          idx[a]=i; idx[b]=j
          vertices.push(...idx.map((n,k)=>axes[k][n]))
          idx[d]++
          vertices.push(...idx.map((n,k)=>axes[k][n]))
        }
      }
    }
  }
  return vertices
}
function overlay(ctx, paths, center, mat, scale, resolution) {
  function vertex(values,i,move) {
    const vec=values.slice(i,i+3).map((v,k)=>(v-center[k])*scale)
    const u=k=>mat[k]*vec[0]+mat[k+1]*vec[1]+mat[k+2]*vec[2]
    const x=ctx.canvas.width*(.5+pan[0])+u(0), y=ctx.canvas.height*(.5+pan[1])-u(3)
    if (move) ctx.moveTo(x,y)
    else ctx.lineTo(x,y)
  }
  ctx.save()
  ctx.beginPath()
  for (const vertices of paths) {
    for (let i=0;i<vertices.length;i+=6) {
      vertex(vertices,i,true)
      vertex(vertices,i+3,false)
    }
  }
  ctx.setLineDash([5*resolution,3*resolution])
  ctx.strokeStyle='rgba(255,255,255,.8)'
  ctx.lineWidth=3*resolution
  ctx.stroke()
  ctx.strokeStyle='#c35505'
  ctx.lineWidth=1.35*resolution
  ctx.stroke()
  ctx.restore()
}
function notation(ctx,mat,scale,resolution) {
  const x=ctx.canvas.width/resolution,y=ctx.canvas.height/resolution
  ctx.save()
  ctx.scale(resolution,resolution)
  ctx.translate(42,42)
  ctx.font='bold 11px system-ui'
  ctx.textAlign='center'
  ctx.textBaseline='middle'
  for (let i=0;i<3;i++) {
    const dx=mat[i],dy=-mat[3+i]
    if (Math.hypot(dx,dy)<.1) continue
    ctx.beginPath()
    ctx.strokeStyle=ctx.fillStyle=['#b83b26','#058360','#285fbd'][i]
    ctx.lineWidth=1.7
    ctx.moveTo(0,0)
    ctx.lineTo(dx*21,dy*21)
    ctx.stroke()
    ctx.fillText('XYZ'[i],dx*31,dy*31)
  }
  const unit=scale/resolution
  const step=Math.pow(10,Math.floor(Math.log10(94/unit)))
  const length=[5,2,1].map(m=>m*step).find(n=>n*unit<=94.000001)
  const bar=length*unit
  ctx.translate(x-58-bar,y-56)
  ctx.strokeStyle=ctx.fillStyle='#254355'
  ctx.beginPath()
  ctx.moveTo(0,-4);ctx.lineTo(0,0);ctx.lineTo(bar,0);ctx.lineTo(bar,-4)
  ctx.stroke()
  ctx.fillText(fmt(length)+' mm',bar/2,-12)
  ctx.restore()
}
function draw() {
  pendingDraw=false
  const resolution=Math.min(window.devicePixelRatio||1,1.6)
  el('zoom').textContent=Math.round(100*zoom)+'%'
  if (!views.length) return
  const mat=basis(yaw,pitch)
  const all=views.flatMap(v=>v.objects.map(item=>item.mesh))
  for (const v of views) {
    if (v.targets && el('wire').checked) {
      v.contours ??= Object.values(v.targets).map(contours)
      for (const vertices of v.contours) all.push({vertices})
    }
  }
  const width= Math.round(Math.min(...views.map(v=>v.canvas.clientWidth))*resolution)
  const height=Math.round(Math.min(...views.map(v=>v.canvas.clientHeight))*resolution)
  if (!width || !height) return
  const {center}=frame(all,width,height)
  let rx=0, ry=0
  for (const item of all) {
    for (let i=0;i<item.vertices.length;i+=3) {
      const dx=item.vertices[i]-center[0],dy=item.vertices[i+1]-center[1],dz=item.vertices[i+2]-center[2]
      rx=Math.max(rx,Math.abs(mat[0]*dx+mat[1]*dy+mat[2]*dz))
      ry=Math.max(ry,Math.abs(mat[3]*dx+mat[4]*dy+mat[5]*dz))
    }
  }
  const scale=Math.min(width*.405/Math.max(1,rx),height*.38/Math.max(1,ry))*zoom
  for (const v of views) {
    const canvas=v.canvas
    if (canvas.width!==width) canvas.width=width
    if (canvas.height!==height) canvas.height=height
    const ctx=canvas.getContext('2d')
    const pixels=ctx.createImageData(width,height)
    raster(v.objects,width,height,center,scale,mat,pan,pixels.data)
    ctx.putImageData(pixels,0,0)
    if (el('wire').checked && v.contours) overlay(ctx,v.contours,center,mat,scale,resolution)
    notation(ctx,mat,scale,resolution)
  }
}
function queueDraw() {
  if (!pendingDraw) {
    pendingDraw=true
    requestAnimationFrame(draw)
  }
}
function pose(key) {
  for (const b of el('pose').querySelectorAll('[data-angle]'))
    b.setAttribute('aria-pressed',String(b.dataset.angle===key))
}
function rotate(dx,dy) {
  yaw+=dx
  pitch=Math.max(-Math.PI/2,Math.min(Math.PI/2,pitch+dy))
  pose(null)
  queueDraw()
}
function reset(key='iso') {
  ;[yaw,pitch]=angle[key]
  zoom=1;pan=[0,0]
  pose(key)
  queueDraw()
}
function magnify(multiplier) {
  zoom=Math.max(.2,Math.min(24,zoom*multiplier))
  queueDraw()
}
function attach(canvas) {
  let last=null
  canvas.onpointerdown=e=>{
    if (last) return
    canvas.setPointerCapture(e.pointerId)
    last=e
    e.preventDefault()
  }
  canvas.onpointermove=e=>{
    if (!last || last.pointerId!==e.pointerId) return
    const x=e.clientX-last.clientX, y=e.clientY-last.clientY
    if (e.shiftKey) {
      pan[0]+=x/canvas.clientWidth
      pan[1]+=y/canvas.clientHeight
      queueDraw()
    } else rotate(-x*.009,y*.009)
    last=e
  }
  canvas.onlostpointercapture=()=>{last=null}
  canvas.addEventListener('wheel',e=>{
    e.preventDefault()
    magnify(Math.exp(-e.deltaY/640))
  },{passive:false})
  canvas.onkeydown=e=>{
    const arrows={ArrowLeft:[.14,0],ArrowRight:[-.14,0],ArrowUp:[0,.14],ArrowDown:[0,-.14]}
    if (Object.hasOwn(arrows,e.key)) rotate(...arrows[e.key])
    else if (e.key==='+' || e.key==='=') magnify(1.2)
    else if (e.key==='-') magnify(1/1.2)
    else if (e.key==='Home') reset()
    else return
    e.preventDefault()
  }
}
for (const key of ['all','recovered','lost']) {
  const b=button(el('outcomes'),outcomes[key]+' '+(key==='all'?study.pairs.length:study.individual[key]),
    ()=>{group=key;change()})
  b.dataset.code=key
}
el('family').add(new Option('모든 설계',''))
familyNames.forEach((name,i)=>{if (i) el('family').add(new Option(name,i))})
el('seed').add(new Option('시드 전체',''))
for (const seed of [101,202,303]) el('seed').add(new Option(String(seed),seed))
for (const id of ['family','seed']) el(id).onchange=change
el('again').onclick=el('clear').onclick=toAll
for (const [key,title] of Object.entries(comparisons)) {
  button(el('modes'),title,()=>{mode=key;refresh()}).dataset.mode=key
}
el('arm').onchange=refresh
for (const b of el('pose').querySelectorAll('[data-angle]')) b.onclick=()=>reset(b.dataset.angle)
el('zoomOut').onclick=()=>magnify(.8)
el('zoomIn').onclick=()=>magnify(1.25)
el('zoom').onclick=()=>reset()
el('wire').onchange=queueDraw
el('help').onclick=()=>el('info').showModal()
window.addEventListener('hashchange',route)
window.addEventListener('resize',queueDraw)
totals()
pose('iso')
route()
