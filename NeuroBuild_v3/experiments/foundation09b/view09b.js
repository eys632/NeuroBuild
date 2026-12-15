// This is a local report. Only the software mesh renderer is shared at build time.
function compare(cases, selected, mode, arm, step) {
  const other = cases.find(c => c.group === selected.group && c.seed === selected.seed && c.side !== selected.side)
  function pane(task, key, id) {
    const design = task.arms[key]
    const state = design.steps.find(s => s.id === id)
    if (!state) throw new Error('저장된 편집 순서가 일치하지 않습니다.')
    return {task, key, design, state, id, label:state.label, inputs:state.inputs}
  }
  const current = pane(selected, arm, step)
  if (mode === 'baseline') return [current,pane(selected,'ref',step)]
  if (mode === 'pair') return [current,pane(other,arm,step)]
  const before = mode === 'parent' ? current.state.parent : 'start'
  return [pane(selected,arm,before || 'start'),current]
}

function review(data) {
  const $ = id => document.getElementById(id)
  const el = (tag, classname, text) => {
    const obj = document.createElement(tag)
    if (classname) obj.className = classname
    if (text != null) obj.textContent = String(text)
    return obj
  }
  const button = (label, title, click, cls='') => {
    const obj = el('button', cls, label)
    obj.title = title
    obj.setAttribute('aria-label', title)
    obj.onclick = click
    return obj
  }
  function options(select, list, active) {
    select.replaceChildren(...list.map(([key,label]) => new Option(label,key)))
    select.value = active
  }
  function segment(id, list, active, fn) {
    $(id).replaceChildren(...list.map(([key,label,title]) => {
      const b = button(label, title || label, () => fn(key))
      b.setAttribute('aria-pressed', String(key === active))
      return b
    }))
  }
  const names = {B:'추가 평가',ref:'기준 설계'}
  const armLabel = k => k === 'ref' ? '기준' : '보완 B'
  const editView = () => mode === 'edit' || mode === 'parent'
  const origin = {new:'신규',old:'기존'}
  const color = {o:[90,169,173],j:[228,158,97],k:[129,143,206]}
  const number = new Intl.NumberFormat('ko-KR',{maximumFractionDigits:6})
  const fmt = value => {
    if (value == null || value === '') return '—'
    if (typeof value === 'number') {
      if (Math.abs(value) < 1e-9) return '0'
      return Math.abs(value) < .000001 ? value.toExponential(3) : number.format(value)
    }
    if (typeof value === 'object') return JSON.stringify(value)
    return String(value)
  }
  const signed = x => (x > 1e-9 ? '+' : '') + fmt(x)
  const cases = data.cases
  const seedVals = [...new Set(cases.map(c => c.seed).filter(x => x != null))].sort()
  const kind = v => v === true ? 'pass' : v === false ? 'fail' : 'na'
  const symbol = v => v === true ? '✓' : v === false ? '×' : '·'
  const verdict = v => v === true ? '통과' : v === false ? '실패' : '판정 없음'
  const mark = (label, v) => el('span','badge '+kind(v),label)
  function stepLabel(st) {
    if (!st || st.reached === false) return '미도달'
    if (st.kind === 'invalid') {
      if (st.success) return '정상 거부'
      if (Object.keys(st.meshes || {}).length) return '오수락'
      return '거부 미확인'
    }
    if (st.status === 'guard') return '오거부'
    return verdict(st.success)
  }
  const stepBadge = st => mark(stepLabel(st), st?.reached === false ? null : st?.success)
  const counterpart = c => cases.find(x => x.group === c.group && x.seed === c.seed && x.side !== c.side)
  const side = c => c.side === 'a' ? '의도 1' : '의도 2'
  const full = c => [origin[c.cohort],c.groupLabel,side(c),c.seed != null ? '시드 '+c.seed : ''].filter(Boolean).join(' · ')
  const heading = p => armLabel(p.key)+' · '+(mode === 'pair' ? p.task.title : p.label)
  const controls = {cohort:'all'}
  const hasMesh = st => st && st.kind === 'valid' && Object.keys(st.meshes).length > 0
  const comparable = c => hasMesh(c.arms.B.steps[0]) && c.arms.B.steps.some(s => s.id === 'xy' && hasMesh(s))
  // Select only by availability of both meshes. Preserve the original target order in the list.
  let selected = cases.find(c => c.cohort === 'new' && comparable(c)) || cases.find(comparable) ||
    cases.find(c => hasMesh(c.arms.B.steps[0])) || cases[0]
  let visible = cases, arm = 'B', mode = comparable(selected) ? 'edit' : 'baseline'
  let current = comparable(selected) ? 'xy' : 'start'
  let panes = []
  const cam = {yaw:.57,pitch:.53,zoom:1,pan:[0,0],view:'iso'}
  const wrappers = ['left','right'].map(id => {
    const header = el('div','panel-head'), wrap = el('div','canvas-wrap')
    const canvas = el('canvas'), legend = el('div','legend'), blank = el('div','blank')
    canvas.tabIndex = 0
    wrap.append(canvas,legend,blank)
    const readout = el('div','readout')
    $(id).append(header,wrap,readout)
    return {header,wrap,canvas,legend,blank,readout}
  })
  $('source').textContent = '원 연구 점수 유지 · 저장 자료만 표시'
  $('run').textContent = [data.title, data.run, '로컬 검토본'].join(' · ')
  $('scores').onclick = () => $('scoreboard').showModal()
  $('close-scores').onclick = () => $('scoreboard').close()
  const totalPass = cases.filter(c => c.arms.B.success).length
  $('all-pass').textContent = '전체 통과 '+totalPass+'건'
  $('all-miss').textContent = '실패 '+(cases.length-totalPass)+'건'
  function totals() {
    const box = $('totals'), main = el('div','score-primary','보완 B · 전체 단계 통과')
    main.append(el('b',null,totalPass+' / '+cases.length+'건'))
    box.append(main)
    for (const [title,key] of [['과제 구분','cohort'],['새로 허용한 명칭','term']]) {
      const groups = new Map()
      for (const c of cases) {
        const name = key === 'cohort' ? origin[c.cohort] : c.terms.map(t => t.term).join(' · ')
        if (!groups.has(name)) groups.set(name,[])
        groups.get(name).push(c.arms.B)
      }
      const table = el('table','score-table'), head = table.createTHead().insertRow()
      for (const s of ['구분','대상','최초 실측 통과','전체 통과','미도달']) head.append(el('th',null,s))
      const body = table.createTBody()
      for (const [name,rows] of groups) {
        const tr = body.insertRow()
        for (const cell of [name,rows.length,rows.filter(a => a.steps[0].success).length,
                            rows.filter(a => a.success).length,rows.filter(a => !a.reached).length])
          tr.insertCell().textContent = cell
      }
      box.append(el('h3',null,title),table)
    }
  }
  totals()
  $('about').onclick = () => $('info').showModal()
  $('close-info').onclick = () => $('info').close()
  $('open-cases').onclick = () => $('rail').classList.toggle('open')
  $('close-cases').onclick = () => $('rail').classList.remove('open')
  document.addEventListener('keydown', e => { if (e.key === 'Escape') $('rail').classList.remove('open') })

  options($('filter'),[['all','결과 전체'],['pass','전체 통과'],['fail','실패 전체'],
    ['unreached','생성 미도달'],['initial','최초 실패'],['edited','편집 실패']],'all')
  options($('seed'),[['all','시드 전체'],...seedVals.map(s => [String(s),'시드 '+s])],'all')
  const head = el('tr')
  head.append(el('th',null,'원요청 · 시드'),el('th',null,'보완 B'))
  $('case-head').append(head)

  function matches(c) {
    if (controls.cohort !== 'all' && c.cohort !== controls.cohort) return false
    if ($('seed').value !== 'all' && String(c.seed) !== $('seed').value) return false
    const q = $('query').value.trim().toLowerCase()
    if (q && ![c.id,c.title,full(c),c.request,c.group,...c.terms.map(x=>x.term)].join(' ').toLowerCase().includes(q)) return false
    const a = c.arms.B
    return {all:true,pass:a.success,fail:!a.success,unreached:!a.reached,
      initial:a.reached && !a.steps[0].success,edited:a.steps[0].success && !a.success}[$('filter').value]
  }
  function filter() {
    visible = cases.filter(matches)
    segment('cohorts',[['all','전체'],['new','신규'],['old','기존']],controls.cohort,key => {
      controls.cohort = key; filter()
    })
    $('count').textContent = visible.length + ' / ' + cases.length + '건'
    $('no-match').hidden = visible.length !== 0
    $('empty-main').hidden = visible.length !== 0
    $('detail').hidden = visible.length === 0
    if (visible.length && !visible.includes(selected)) {
      selected = visible[0]; reset()
    }
    $('case-rows').replaceChildren(...visible.map(c => {
      const row = el('tr'), main = el('td')
      row.dataset.case = c.id
      const open = button(c.groupLabel,full(c)+' · '+c.title, () => choose(c),'case-text')
      open.append(el('span',null,[c.title, c.seed].filter(Boolean).join(' · ')))
      main.append(open); row.append(main)
      const a = c.arms.B
      const cell = el('td')
      const mark = button(a.reached ? verdict(a.success) : '미도달',c.title+' · '+a.reason,() => {
        arm = 'B'; mode = 'baseline'; current = a.first || 'start'; choose(c)
      },'cellsign '+kind(a.reached ? a.success : null))
      cell.append(mark); row.append(cell)
      return row
    }))
    if (visible.length) render()
  }
  function choose(c) {
    if (!c) return
    selected = c
    $('rail').classList.remove('open')
    reset(); render()
    window.scrollTo({top:0, behavior:'instant'})
    const row = $('case-rows').querySelector('.selected')
    if (row && $('case-scroll').clientHeight > 0) {
      const rect = row.getBoundingClientRect(), box = $('case-scroll').getBoundingClientRect()
      if (rect.top < box.top+32 || rect.bottom > box.bottom)
        $('case-scroll').scrollTop += rect.top - box.top - box.height/2
    }
  }
  $('query').oninput = filter; $('seed').onchange = filter
  $('filter').onchange = filter
  $('clear').onclick = () => {
    controls.cohort = 'all'; $('filter').value = 'all'; $('seed').value = 'all'; $('query').value = ''; filter()
  }
  $('prev').onclick = () => choose(visible[visible.indexOf(selected)-1])
  $('next').onclick = () => choose(visible[visible.indexOf(selected)+1])

  function requestView() {
    $('task-title').textContent = selected.groupLabel + ' · ' + (mode === 'pair' ? '두 의도' : selected.title)
    $('context').textContent = [origin[selected.cohort]+' 과제', mode === 'pair' ? '' : side(selected),
      selected.seed == null ? '기준 검증' : '시드 '+selected.seed].filter(Boolean).join('　/　')
    const tasks = mode === 'pair' ? panes.map(p => p.task) : [selected]
    const notes = new Set()
    $('requests').replaceChildren(...tasks.map(c => {
      const [text,...other] = c.request.split('\n')
      if (other.length) notes.add(other.join('\n'))
      const p = el('p')
      p.append(el('b',null,mode === 'pair' ? c.title : '사용자 요청'))
      const points = Array.from(text)
      let pos = 0
      const hits = c.terms.flatMap(t => t.witnesses).sort((a,b) => a.start-b.start)
      for (const hit of hits) {
        if (hit.start < pos || hit.stop > points.length) continue
        p.append(document.createTextNode(points.slice(pos,hit.start).join('')),
          el('mark',null,points.slice(hit.start,hit.stop).join('')))
        pos = hit.stop
      }
      p.append(document.createTextNode(points.slice(pos).join('')))
      return p
    }))
    const admission = $('admission')
    admission.replaceChildren(el('b',null,'새 허용 명칭'))
    const seen = new Set()
    for (const c of tasks) for (const t of c.terms) {
      for (const w of t.witnesses) {
        const why = w.reasons.join(' · ')
        const label = [t.term,w.word,why].join('/')
        if (seen.has(label)) continue
        seen.add(label)
        admission.append(el('span',null,t.term),el('small',null,'원문 ‘'+w.word+'’ · '+why))
      }
    }
    if (notes.size) {
      const extra = el('details')
      extra.append(el('summary',null,'공통 입력 규칙'),el('p','note',[...notes].join('\n')))
      $('requests').append(extra)
    }
  }

  function render() {
    const index = visible.indexOf(selected)
    $('prev').disabled = index === 0; $('next').disabled = index === visible.length-1
    for (const row of $('case-rows').children) row.classList.toggle('selected',row.dataset.case === selected.id)
    const other = counterpart(selected)
    const modes = [['edit','최초와 편집'],['parent','편집 직전과 비교'],['baseline','모델과 기준']]
    if (other) modes.push(['pair','두 의도'])
    if (!modes.some(([m]) => m === mode)) mode = 'edit'
    segment('modes',modes,mode,m => { mode = m; render() })
    if (mode === 'baseline') arm = 'B'
    segment('choose-arm',[['B','보완 B'],['ref','기준']],arm,k => { arm = k; render() })
    $('choose-arm').hidden = mode === 'baseline'
    const seeds = visible.filter(c => selected.group === c.group && c.side === selected.side)
    $('seeds').hidden = seeds.length < 2
    segment('seeds',seeds.map(c => [c.id,String(c.seed),'시드 '+c.seed]),selected.id,
      id => choose(seeds.find(c => c.id === id)))
    const steps = selected.arms.ref.steps
    if (!steps.some(s => s.id === current)) current = 'start'
    const i = steps.findIndex(s => s.id === current)
    options($('step'),steps.map((s,i) => [s.id,String(i+1).padStart(2,'0')+'　'+s.label]),current)
    $('prior-step').disabled = i === 0; $('next-step').disabled = i === steps.length-1
    $('prior-step').onclick = () => changeStep(steps[i-1].id)
    $('next-step').onclick = () => changeStep(steps[i+1].id)
    const track = $('track')
    track.replaceChildren(...selected.arms[arm].steps.map((s,n) => {
      const label = String(n+1).padStart(2,'0')+' '+(s.reached ? symbol(s.success) : '·')
      const b = button(label,s.label+' · '+stepLabel(s),() => changeStep(s.id),kind(s.reached ? s.success : null))
      b.setAttribute('aria-pressed',String(s.id === current))
      if (s.id === 'invalid0' || s.id === 'y' || s.id === 'extra_x') b.classList.add('boundary')
      return b
    }))
    const active = track.children[i]
    track.scrollLeft = Math.max(0,active.offsetLeft-track.offsetLeft-track.clientWidth/2+active.offsetWidth/2)
    panes = compare(cases,selected,mode,arm,current)
    requestView()
    panes.forEach((p,i) => paneView(p,wrappers[i]))
    const stories = []
    const seen = new Set()
    for (const p of panes) {
      const key = p.task.id + ':' + p.key
      if (seen.has(key)) continue
      seen.add(key)
      const {design:a, task, key:k} = p
      const label = armLabel(k) + (mode === 'pair' ? ' · '+task.title : '')
      const strip = el('div', kind(a?.success))
      strip.append(el('strong',null,label+'　'+(a?.success ? '전체 통과' : verdict(a?.success))))
      const broken = a?.steps.find(s => s.id === a.first) || a?.steps.find(s => s.success === false)
      let detail = a?.reason || '저장된 판정이 없습니다.'
      if (a?.success) {
        const bad = a.steps.filter(s => s.kind === 'invalid').length
        detail = '유효 편집 검사 '+(a.steps.length-bad)+'단계' + (bad ? ' · 무효 입력 '+bad+'건 정상 거부' : '')
      }
      strip.append(el('span',null,detail))
      if (typeof a?.issue === 'string' && a.issue.trim())
        strip.append(el('span','issue','형상 명령 참고 · '+a.issue))
      if (!a?.success && a.reached && broken && steps.some(s => s.id === broken.id)) {
        strip.append(button('첫 실패 보기 · '+broken.label,'첫 실패 항목으로 이동',() => {
          changeStep(broken.id); focusDrawing()
        }))
      }
      stories.push(strip)
    }
    $('finding').replaceChildren(...stories)
    $('dimensions').replaceChildren(...panes.map(dimensions))
    showMeasurements()
    historyTable(steps)
    draw()
  }

  function paneView(p, wrapper) {
    const {header,canvas,legend,blank,readout} = wrapper
    const st = p.state
    const label = mode === 'pair' ? p.task.title : editView() ? p.label : names[p.key]
    const title = el('div','caption')
    title.append(el('span','tag'+(p.key === 'ref' ? ' ref' : ''),armLabel(p.key)),
      el('h4',null,label),stepBadge(st))
    canvas.setAttribute('aria-label',heading(p)+' 실제 삼각망. 방향키로 회전')
    const fields = el('div','invars')
    if (!editView()) fields.append(el('span',null,p.label))
    for (const [key,value] of Object.entries(p.inputs)) {
      const initial = p.task.inputs[key]
      const item = el('span',value !== initial ? 'change' : '')
      item.append(document.createTextNode(key+' '),el('b',null,(value !== initial ? fmt(initial)+' → ' : '')+fmt(value)))
      fields.append(item)
    }
    fields.append(el('span',null,'mm'))
    header.replaceChildren(title,fields)
    p.objects = Object.entries(st?.meshes || {}).map(([name,id]) =>
      ({name,mesh:data.meshes[id],color:color[name] || [133,156,176]}))
    legend.replaceChildren(...p.objects.map(obj => {
      const item = el('span'), dot = el('i')
      dot.style.setProperty('--color','rgb('+obj.color.join(',')+')')
      item.append(dot,document.createTextNode(obj.name))
      return item
    }))
    const rows = Object.entries(st?.actual || {})
    readout.replaceChildren()
    if (rows.length) {
      const presented = rows.filter(([,value]) => value != null).sort(([ka,va],[kb,vb]) => {
        const mismatch = (k,v) => Number.isFinite(v) && Number.isFinite(st.expected?.[k]) ?
          Math.abs(v-st.expected[k]) : 0
        return mismatch(kb,vb) - mismatch(ka,va)
      })
      readout.append(el('b',null,'실측'))
      for (const [label,value] of presented.slice(0,2)) {
        const line = el('span',null,label.replace(/ ?[(]mm[)]$/,'')+' ')
        line.append(el('strong',null,fmt(value)+(label.endsWith('(mm)') ? ' mm' : '')))
        const goal = st.expected?.[label]
        if (Number.isFinite(value) && Number.isFinite(goal) && Math.abs(value-goal) >= .000001)
          line.append(document.createTextNode(' (기대 '+fmt(goal)+')'))
        readout.append(line)
      }
    } else readout.append(el('span',null,'기록된 주요 실측값 없음'))
    canvas.hidden = !p.objects.length
    blank.replaceChildren()
    if (!p.objects.length) {
      const rejected = st?.kind === 'invalid' && st.success
      const explanation = rejected ? '지정된 조건으로 편집을 거부했습니다.' :
        [st?.reason,p.design?.reason].filter(v => v && v !== '전체 통과')
          .filter((v,i,list) => i === list.indexOf(v)).join(' · ') || '이 단계의 형상 자료가 없습니다.'
      const title = rejected ? '무효 입력 정상 거부' :
        !st?.reached ? '형상 생성 미도달' :
        st.success ? '표시할 삼각망 없음' : '형상 미생성'
      blank.append(el('strong',null,title),el('span',null,explanation))
      if (st?.preserved === true) blank.append(el('span','note','직전 유효 설계 보존 확인'))
    }
  }

  function dimensions(p) {
    const card = el('article','card'), a = p.design
    card.append(el('div','card-header',heading(p)))
    const symbols = Object.keys(a.definitions)
    if (!symbols.length) card.append(el('p','note','치수 정의 없음'))
    for (const k of symbols) {
      const box = el('div','dimension'), expression = a.expressions?.[k]
      const value = p.state?.dimensions?.[k]
      const initial = a.dimensions?.[k], definition = a.definitions?.[k]
      const suffix = typeof definition === 'string' && definition.endsWith('도') ? '°' : ' mm'
      const formula = k + ' = ' + (expression != null ? fmt(expression) : '식 없음')
      const result = value == null ? '계산값 없음' :
        ((initial != null && value !== initial) ? fmt(initial)+' → ' : '')+fmt(value)+suffix
      box.append(el('code','formula',formula+'　│　'+result),el('p',null,fmt(definition)))
      const use = el('div','use')
      use.append(el('span','badge na',p.key === 'B' ? '모델 정의' : '연구자 정의'))
      use.append(el('span',null,({solid:'출력 입체에 연결',comparison:'비교식에서만 사용',
        unused:'미사용'})[a.use?.[k]] || '사용 경로 미확인'))
      box.append(use)
      if (Array.isArray(a.diagnostics?.[k])) {
        const lines = a.diagnostics[k].map(d => signed(d.delta)+' · '+(
          !d.valid ? '해석 불가' : d.effect === 'changed' ? '형상 변화' : d.effect === 'unchanged' ? '변화 없음' : '해석 불가'))
        if (lines.length) box.append(el('p','probes','최초 입력에서 '+k+'만 변경　'+lines.join('　/　')))
      }
      card.append(box)
    }
    return card
  }

  function measurementTable(rows, all) {
    const scroll = el('div','tscroll'), table = el('table','metrics')
    const head = table.createTHead().insertRow()
    for (const title of ['측정 항목','기대값','실측값','차이',...(all ? ['판정'] : [])]) head.append(el('th',null,title))
    const body = table.createTBody()
    for (const row of rows) {
      const tr = body.insertRow()
      if (row.ok === false) tr.className = 'fail'
      const name = tr.insertCell()
      name.textContent = row.label + (row.unit ? ' ('+row.unit+')' : '')
      if (all && row.tolerance != null) name.append(el('small',null,'허용차 '+fmt(row.tolerance)))
      const numeric = Number.isFinite(row.actual) && Number.isFinite(row.target)
      for (const value of [fmt(row.target),fmt(row.actual), numeric ? signed(row.actual-row.target) : '—'])
        tr.insertCell().textContent = value
      if (all) tr.insertCell().textContent = verdict(row.ok)
    }
    scroll.append(table); return scroll
  }

  function measure(p) {
    const card = el('article','measure'), st = p.state
    card.append(el('div','card-header',heading(p)))
    const all = st?.metrics || [], failed = all.filter(m => m.ok !== true)
    const filter = $('misses').checked
    if (!filter) {
      const main = new Set([...Object.keys(st?.expected || {}),...Object.keys(st?.actual || {})])
      if (main.size) card.append(measurementTable([...main].map(label =>
        ({label,actual:st.actual?.[label],target:st.expected?.[label]})),false))
      else if (!all.length) card.append(el('p','note',st?.reason || '이 단계에는 측정값이 없습니다.'))
    }
    if (st?.kind === 'invalid' || st?.comparisons?.length) {
      if (!filter || !st.success) {
        for (const cmp of st.comparisons || []) {
          const label = fmt(cmp.left)+' '+cmp.op+' '+fmt(cmp.right)+'　'+(cmp.ok ? '참' : '거짓')
          card.append(el('p','note',label+(cmp.flipped ? ' · 인접 유효값에서 참이던 조건이 반전됨' : '')))
        }
        if (st.preserved != null) card.append(el('p','note',st.preserved ? '직전 유효본 보존 확인' : '직전 유효본 보존 미확인'))
      }
    }
    if (filter) {
      if (failed.length) card.append(measurementTable(failed,true))
      else card.append(el('p','note',st?.success ? '미통과 항목 없음' : st?.reason || '실측 기록 없음'))
    } else if (all.length) {
      const details = el('details')
      details.open = failed.length > 0
      details.append(el('summary',null,'전체 검사 '+all.length+'건 · 미통과 '+failed.length+'건'),
        measurementTable(all,true))
      card.append(details)
    }
    return card
  }
  function showMeasurements() { $('measurements').replaceChildren(...panes.map(measure)) }
  function historyTable(steps) {
    const table = el('table','timeline'), head = table.createTHead().insertRow()
    for (const label of ['단계','입력값 (mm)',...panes.map(p => mode === 'pair' ? side(p.task) :
      armLabel(p.key))].slice(0,editView() ? 3 : 4))
      head.append(el('th',null,label))
    const body = table.createTBody()
    for (const [i,st] of steps.entries()) {
      const row = body.insertRow()
      if (st.id === current) row.className = 'selected'
      const visit = () => { changeStep(st.id); focusDrawing() }
      const b = button(String(i+1).padStart(2,'0')+'　'+st.label,st.label,visit)
      row.insertCell().append(b)
      row.onclick = event => { if (event.target !== b) visit() }
      row.insertCell().textContent = Object.entries(st.inputs || {}).map(([k,v]) => k+' '+fmt(v)).join('　')
      for (const p of editView() ? [panes[0]] : panes) {
        const entry = p.design?.steps.find(s => s.id === st.id)
        row.insertCell().append(stepBadge(entry))
      }
    }
    $('history').replaceChildren(table)
  }
  const focusDrawing = () => document.querySelector('.control').scrollIntoView({block:'start'})
  const changeStep = key => { current = key; render() }
  $('step').onchange = () => changeStep($('step').value)
  $('misses').onchange = showMeasurements

  // Both panes use the same world origin, zoom, view basis and screen offset.
  function compass(ctx, matrix, height) {
    const x = 41, y = height-42
    ctx.lineWidth = 1.6
    ctx.font = '600 10px system-ui'
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
    for (const i of [0,1,2]) {
      const dx = matrix[i], dy = -matrix[i+3]
      if (Math.hypot(dx,dy) < .16) continue
      ctx.fillStyle = ctx.strokeStyle = ['#bb5233','#168268','#255c96'][i]
      ctx.beginPath(); ctx.moveTo(x,y); ctx.lineTo(x+dx*23,y+dy*23); ctx.stroke()
      ctx.fillText('XYZ'[i],x+dx*33,y+dy*33)
    }
  }
  function scaleBar(ctx, scale, width, height) {
    const ideal = Math.min(90,width*.25)/scale
    const unit = 10**Math.floor(Math.log10(ideal))
    const length = (ideal/unit < 2 ? 1 : ideal/unit < 5 ? 2 : 5)*unit
    const x = width-19, y = height-18
    ctx.strokeStyle = ctx.fillStyle = '#435769'
    ctx.beginPath(); ctx.moveTo(x,y-4); ctx.lineTo(x,y); ctx.lineTo(x-length*scale,y); ctx.lineTo(x-length*scale,y-4)
    ctx.lineWidth = 1.2; ctx.stroke()
    ctx.textAlign='right'; ctx.font = '500 11px system-ui'; ctx.fillText(fmt(length)+' mm',x,y-11)
  }
  let pending = false
  function draw() {
    if (pending) return
    pending = true
    requestAnimationFrame(() => {
      pending = false
      if ($('detail').hidden || !panes.length) return
      const w = Math.min(...wrappers.map(o => o.wrap.clientWidth))
      const h = Math.min(...wrappers.map(o => o.wrap.clientHeight))
      if (!w || !h) return
      const meshes = panes.flatMap(p => p.objects.map(o => o.mesh))
      // Keep the same coordinate frame throughout edits. A translation must
      // remain visible even if the dimensions of the solid itself are constant.
      const ids = new Set()
      for (const p of panes) for (const s of p.design?.steps || []) {
        if (s.kind === 'invalid') continue
        for (const id of Object.values(s.meshes || {})) ids.add(id)
      }
      for (const id of ids) meshes.push(data.meshes[id])
      const box = frame(meshes,w,h)
      const scale = box.scale * cam.zoom
      const matrix = basis(cam.yaw,cam.pitch)
      for (let i = 0; i < wrappers.length; i++) {
        const {canvas} = wrappers[i]
        if (canvas.hidden) continue
        const ratio = Math.min(2, Math.sqrt(1_400_000/(w*h)))
        const width = w, height = h
        canvas.style.width = w+'px'
        canvas.style.height = h+'px'
        const cw = Math.round(width*ratio), ch = Math.round(height*ratio)
        if (canvas.width !== cw || canvas.height !== ch) { canvas.width = cw; canvas.height = ch }
        const ctx = canvas.getContext('2d')
        const img = ctx.createImageData(cw,ch)
        raster(panes[i].objects,cw,ch,box.center,scale*ratio,matrix,cam.pan,img.data)
        ctx.putImageData(img,0,0)
        ctx.setTransform(ratio,0,0,ratio,0,0)
        compass(ctx,matrix,height); scaleBar(ctx,scale,width,height)
      }
      for (const btn of $('views').querySelectorAll('[data-view]'))
        btn.setAttribute('aria-pressed',String(btn.dataset.view === cam.view))
    })
  }
  function orient(view) {
    const angles = {iso:[.57,.53],front:[0,0],side:[Math.PI/2,0],top:[0,Math.PI/2]}
    ;[cam.yaw,cam.pitch] = angles[view]
    cam.view = view
    draw()
  }
  function rotate(dx,dy) {
    cam.yaw -= dx*.009
    cam.pitch = Math.max(-Math.PI/2,Math.min(Math.PI/2,cam.pitch+dy*.009))
    cam.view = null
    draw()
  }
  function zoom(factor) { cam.zoom = Math.max(.2,Math.min(12,cam.zoom*factor)); draw() }
  function reset() { cam.zoom=1; cam.pan=[0,0]; orient('iso') }
  for (const {canvas} of wrappers) {
    const pointers = new Map()
    const distance = () => {
      const [a,b] = pointers.values()
      return Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))
    }
    canvas.onpointerdown = e => {
      if (e.button !== 0) return
      canvas.setPointerCapture(e.pointerId)
      pointers.set(e.pointerId,{x:e.clientX,y:e.clientY})
    }
    canvas.onpointermove = e => {
      const old = pointers.get(e.pointerId)
      if (!old) return
      const dist = pointers.size === 2 && distance()
      pointers.set(e.pointerId,{x:e.clientX,y:e.clientY})
      if (dist) return zoom(distance()/dist)
      const dx = e.clientX-old.x, dy = e.clientY-old.y
      if (e.shiftKey) {
        cam.pan[0] += dx/canvas.clientWidth; cam.pan[1] += dy/canvas.clientHeight
        draw()
      } else rotate(dx,dy)
    }
    canvas.onpointerup = canvas.onpointercancel = canvas.onlostpointercapture = e => pointers.delete(e.pointerId)
    canvas.addEventListener('wheel',e => {
      e.preventDefault()
      zoom(Math.exp(-Math.max(-200,Math.min(200,e.deltaY))*.0018))
    },{passive:false})
    canvas.onkeydown = e => {
      const commands = {ArrowLeft:()=>rotate(-12,0),ArrowRight:()=>rotate(12,0),
        ArrowUp:()=>rotate(0,-12),ArrowDown:()=>rotate(0,12),Home:reset,'+':()=>zoom(1.22),'-':()=>zoom(1/1.22)}
      if (Object.hasOwn(commands,e.key)) { e.preventDefault(); commands[e.key]() }
    }
  }
  for (const b of $('views').querySelectorAll('[data-view]')) b.onclick = () => orient(b.dataset.view)
  $('in').onclick = () => zoom(1.22); $('out').onclick = () => zoom(1/1.22); $('restore').onclick = reset
  window.addEventListener('resize',draw)
  filter()
  const active = $('case-rows').querySelector('.selected')
  if (active) $('case-scroll').scrollTop = Math.max(0,active.offsetTop-$('case-scroll').offsetTop-80)
}

try {
  review(JSON.parse(document.getElementById('review-data').textContent))
} catch (error) {
  const notice = document.getElementById('notice')
  notice.hidden = false
  notice.textContent = '검토 자료를 열지 못했습니다. ' + error.message
  throw error
}
