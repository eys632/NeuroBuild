/**
 * A local, self-contained viewer. The generated document uses only the supplied
 * triangle meshes and independent observations. No CAD kernel or API is required.
 */
import { readFileSync, writeFileSync, lstatSync, realpathSync } from 'node:fs'
import { dirname, join, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

export function verify(data) {
  const need = (value, why) => { if (!value) throw new Error(why) }
  need(data && Array.isArray(data.cases) && data.cases.length && data.meshes, '설계 목록 없음')
  for (const mesh of Object.values(data.meshes)) {
    const {vertices: v, indices: f} = mesh
    need(Array.isArray(v) && v.length && v.length % 3 === 0 &&
      v.every(Number.isFinite), '유효한 삼차원 좌표가 필요합니다')
    need(Array.isArray(f) && f.length && f.length % 3 === 0 &&
      f.every(i => Number.isInteger(i) && i >= 0 && i * 3 < v.length), '메시 인덱스 범위 오류')
  }
  const ids = new Set()
  for (const c of data.cases) {
    need(c.id && !ids.has(c.id) && ['a','b'].includes(c.side) && c.arms?.ref?.steps?.length, '설계 ID 또는 기준 누락')
    ids.add(c.id)
    for (const [key, arm] of Object.entries(c.arms)) {
      need(['A','B','C','D','ref'].includes(key) && Array.isArray(arm.steps), '알 수 없는 실험군')
      const seen = new Set()
      for (const step of arm.steps) {
        need(step.id && !seen.has(step.id), '단계 ID 중복')
        seen.add(step.id)
        for (const id of Object.values(step.meshes || {}))
          need(Object.hasOwn(data.meshes, id), '표시할 메시 누락')
      }
    }
  }
}

// Right, up, and depth basis in world coordinates. Larger depth is nearer.
export function basis(yaw, pitch) {
  const c = Math.cos(yaw), s = Math.sin(yaw), h = Math.cos(pitch), t = Math.sin(pitch)
  return [c, s, 0, -s*t, c*t, h, s*h, -c*h, t]
}

export function frame(meshes, width, height) {
  const lo = [Infinity,Infinity,Infinity], hi = [-Infinity,-Infinity,-Infinity]
  for (const {vertices: v} of meshes)
    for (let i = 0; i < v.length; i++) {
      const k = i % 3
      lo[k] = Math.min(lo[k], v[i]); hi[k] = Math.max(hi[k], v[i])
    }
  if (!meshes.length) return {center:[0,0,0], scale:1}
  const span = hi.map((v,i) => v - lo[i])
  const planar = Math.hypot(span[0],span[1])
  // Fixed scale during orbit. Only zoom and the selected comparison set change it.
  return {center: hi.map((v,i) => (v + lo[i]) / 2),
    scale: Math.min(width / Math.max(1,planar) * .81,
      height / Math.max(1,.56*planar + .88*span[2],.95*span[2]) * .76)}
}

// Software triangle rasterizer for Canvas 2D, including headless and GPU-disabled
// browsers. A depth test at every sample keeps bores and recessed surfaces open.
export function raster(objects, w, h, center, scale, matrix, pan, pixels) {
  const z = new Float32Array(w*h).fill(-Infinity)
  const normals = new Float32Array(3*w*h)
  const [a,b,c,d,e,f,g,j,k] = matrix
  for (const {mesh, color} of objects) {
    const {vertices:v, indices:tri} = mesh
    const p = new Float64Array(v.length)
    for (let n = 0; n < v.length; n += 3) {
      const x = (v[n]-center[0])*scale, y = (v[n+1]-center[1])*scale, u = (v[n+2]-center[2])*scale
      p[n] = w*(.5+pan[0]) + a*x + b*y + c*u
      p[n+1] = h*(.5+pan[1]) - d*x - e*y - f*u
      p[n+2] = g*x + j*y + k*u
    }
    for (let i = 0; i < tri.length; i += 3) {
      const v0 = tri[i]*3, v1 = tri[i+1]*3, v2 = tri[i+2]*3
      const x = p[v0], y = p[v0+1], t = p[v0+2]
      const ax = p[v1]-x, ay = p[v1+1]-y, az = p[v1+2]-t
      const bx = p[v2]-x, by = p[v2+1]-y, bz = p[v2+2]-t
      const det = ax*by - ay*bx
      if (Math.abs(det) < 1e-9) continue
      const left = Math.max(0,Math.floor(Math.min(x,p[v1],p[v2])))
      const right = Math.min(w-1,Math.ceil(Math.max(x,p[v1],p[v2])))
      const top = Math.max(0,Math.floor(Math.min(y,p[v1+1],p[v2+1])))
      const bottom = Math.min(h-1,Math.ceil(Math.max(y,p[v1+1],p[v2+1])))
      const vx = ay*bz-az*by, vy = az*bx-ax*bz
      const len = Math.sign(det) * Math.hypot(vx,vy,det)
      const nx = vx/len, ny = vy/len, nz = det/len
      const lighting = Math.max(0, -.41*nx-.75*ny+.51*nz)
      const gain = .66 + .51*lighting, gloss = 26*Math.pow(lighting,5)
      const red = color[0]*gain + gloss, green = color[1]*gain + gloss, blue = color[2]*gain + gloss
      for (let yy = top; yy <= bottom; yy++) {
        const dy = yy+.5-y
        for (let xx = left; xx <= right; xx++) {
          const dx = xx+.5-x
          const u = (dx*by-dy*bx)/det
          const r = (ax*dy-ay*dx)/det
          if (u < -1e-8 || r < -1e-8 || u+r > 1.00000001) continue
          const pos = yy*w+xx, depth = t+u*az+r*bz
          if (depth <= z[pos]) continue
          z[pos] = depth
          normals[3*pos] = nx; normals[3*pos+1] = ny; normals[3*pos+2] = nz
          pixels[4*pos] = red; pixels[4*pos+1] = green; pixels[4*pos+2] = blue; pixels[4*pos+3] = 255
        }
      }
    }
  }
  // Outline visible silhouettes and sharp creases, not arbitrary tessellation edges.
  const neighbors = [-1,1,-w,w]
  for (let i = w+1; i < w*h-w-1; i++) {
    if (z[i] === -Infinity || !(i % w) || i % w === w-1) continue
    for (const delta of neighbors) {
      const n = i + delta
      if (z[n] === -Infinity || z[i]-z[n] > 9 ||
          normals[i*3]*normals[n*3]+normals[i*3+1]*normals[n*3+1]+normals[i*3+2]*normals[n*3+2] < .87) {
        pixels[i*4] *= .42; pixels[i*4+1] *= .51; pixels[i*4+2] *= .56
        break
      }
    }
  }
}

export function compare(cases, selected, mode, arm, second, step) {
  const other = cases.find(c => c.group === selected.group && c.seed === selected.seed && c.side !== selected.side)
  function pane(task, key, id) {
    const design = task.arms[key]
    const refStep = task.arms.ref.steps.find(s => s.id === id)
    const state = design?.steps.find(s => s.id === id)
    // Only the schedule comes from the reference. A failed or absent model
    // must never silently acquire a reference mesh, a formula or an observation.
    return {task, key, design, state, id, label:refStep?.label || id, inputs:state?.inputs || refStep?.inputs || {}}
  }
  const left = pane(selected, arm, mode === 'edit' ? 'start' : step)
  const right = mode === 'pair' && other ? pane(other, arm, step) :
    pane(selected, mode === 'baseline' ? 'ref' : mode === 'arms' ? second : arm, step)
  return [left, right]
}

// Recompute scores from all planned individual outcomes. The opening case
// and current filters never participate in this calculation.
export function scores(cases) {
  const keys = ['A','B','C','D']
  const cohorts = {}
  for (const cohort of ['new','old']) {
    const rows = cases.filter(c => c.cohort === cohort)
    const groups = new Map(), seeds = new Set()
    for (const c of rows) {
      if (keys.some(k => typeof c.arms[k]?.success !== 'boolean')) return null
      if (!groups.has(c.group)) groups.set(c.group,new Map())
      const group = groups.get(c.group)
      if (!group.has(c.seed)) group.set(c.seed,{})
      const bucket = group.get(c.seed)
      if (bucket[c.side]) return null
      bucket[c.side] = c
      seeds.add(c.seed)
    }
    // Suppress partial snapshots. These are design counts, not measured scores.
    if (groups.size !== 6 || seeds.size !== 3 || ![101,202,303].every(s => seeds.has(s))) return null
    const pairs = []
    for (const [group, bySeed] of groups) {
      if (bySeed.size !== seeds.size) return null
      for (const {a,b} of bySeed.values()) {
        if (!a || !b) return null
        const paired = {group}
        for (const key of keys) paired[key] = a.arms[key].success && b.arms[key].success
        pairs.push(paired)
      }
    }
    const arms = {}, transitions = {}
    for (const key of keys) {
      const counts = [...groups.keys()].map(g => pairs.filter(p => p.group === g && p[key]).length)
      arms[key] = {individual:rows.filter(c => c.arms[key].success).length,
        paired:pairs.filter(p => p[key]).length, any:counts.filter(n => n > 0).length,
        every:counts.filter(n => n === seeds.size).length}
    }
    for (const [a,b] of ['AB','BC','CD']) {
      const tally = [0,0,0,0]
      for (const p of pairs) tally[(p[b] ? 0 : 2) + (p[a] ? 0 : 1)]++
      transitions[a+' → '+b] = tally
    }
    cohorts[cohort] = {arms,transitions,types:groups.size,n:rows.length,pairs:pairs.length}
  }
  return cohorts
}

export function opening(cases) {
  // The first comparable edit is chosen by visibility alone, independent of
  // which solution passed. Never replace a missing model shape with a reference.
  const ordered = cases.filter(c => c.cohort === 'new').sort((a,b) =>
    a.group.localeCompare(b.group,'en') || a.seed-b.seed || a.side.localeCompare(b.side,'en'))
  const visible = (c,k,step) => {
    const state = c.arms[k]?.steps.find(s => s.id === step)
    return state?.kind === 'valid' && state.reached && Object.keys(state.meshes || {}).length
  }
  for (const pair of [['A','B'],['B','ref'],['A','ref'],['C','ref'],['D','ref']]) {
    for (const c of ordered) {
      for (const step of ['xy','x','y','yx','extra','extra_x']) {
        if (pair.every(k => visible(c,k,step)))
          return {c,step,arm:pair[0],other:pair[1],mode:pair[1] === 'ref' ? 'baseline' : 'arms'}
      }
    }
  }
  return null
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
  const names = {A:'직접 작성',B:'모델이 치수 정의',C:'연구자가 치수 정의',D:'공통 형상 공유',ref:'기준 설계'}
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
  const modelKeys = ['A','B','C','D'].filter(k => cases.some(c => c.arms[k]))
  const keys = [...modelKeys, 'ref']
  const hasModels = modelKeys.length > 0
  const tableKeys = hasModels ? modelKeys : ['ref']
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
  const heading = p => (p.key === 'ref' ? '기준' : p.key+'군')+' · '+(mode === 'pair' ? p.task.title : p.label)
  const controls = {cohort:'all'}
  const hasMesh = (entry,k) => entry.arms[k]?.steps.some(st => Object.keys(st.meshes || {}).length)
  let selected = cases[0], visible = cases
  let arm = ['B','A','C','D'].find(k => hasMesh(selected,k)) || modelKeys[0] || 'ref'
  let second = modelKeys.find(k => k !== arm) || 'ref'
  let mode = hasModels ? 'edit' : 'pair'
  let current = 'xy'
  const start = opening(cases)
  if (start) {
    selected = start.c; current = start.step; arm = start.arm; second = start.other; mode = start.mode
  }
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
  $('source').textContent = hasModels ? '저장 응답과 기준 설계 · 읽기 전용' : '기준 설계 검증본 · 모델 응답 없음'
  $('run').textContent = [data.title, data.run, '로컬 검토본'].filter(Boolean).join(' · ')
  if (hasModels) {
    const totals = scores(cases)
    $('scores').hidden = false
    $('scores').onclick = () => $('scoreboard').showModal()
    $('close-scores').onclick = () => $('scoreboard').close()
    const holder = $('totals')
    if (!totals) {
      holder.append(el('p',null,'배정 자료가 불완전해 전체 성적을 집계할 수 없습니다.'))
    } else {
      function summaryTable(labels,rows) {
        const table = el('table','score-table'), head = table.createTHead().insertRow()
        for (const s of labels) head.append(el('th',null,s))
        const body = table.createTBody()
        for (const row of rows) {
          const tr = body.insertRow()
          for (const cell of row) tr.insertCell().textContent = cell
        }
        return table
      }
      for (const key of ['new','old']) {
        const {arms,transitions,n,pairs,types} = totals[key]
        const a = arms.A.paired, b = arms.B.paired
        const box = el('section','results')
        const title = el('h3',null,origin[key]+' 과제 · 두 의도 동시 통과')
        const main = el('div','score-primary','A '+a+'/'+pairs+'　→　B '+b+'/'+pairs)
        main.append(el('b',null,(b === a ? '차이 없음' : signed(b-a)+'건')))
        const rateRows = modelKeys.map(k => {
          const v = arms[k]
          return [k,v.individual+'/'+n,v.paired+'/'+pairs,v.any+'/'+types,v.every+'/'+types]
        })
        box.append(title,main,summaryTable(['군','개별','동시','1회 이상 통과한 종류','3회 모두 통과한 종류'],rateRows))
        const sub = el('details')
        sub.append(el('summary',null,'동시 통과의 변화'),summaryTable(['전환','유지','회복','손실','공동 실패'],
          Object.entries(transitions).map(([k,row]) => [k,...row])))
        box.append(sub)
        holder.append(box)
      }
    }
  }
  $('about').onclick = () => $('info').showModal()
  $('close-info').onclick = () => $('info').close()
  $('open-cases').onclick = () => $('rail').classList.toggle('open')
  $('close-cases').onclick = () => $('rail').classList.remove('open')
  document.addEventListener('keydown', e => { if (e.key === 'Escape') $('rail').classList.remove('open') })

  const filters = [['all','결과 전체']]
  if (hasModels) {
    filters.push(['passed','한 군 이상 통과'],['none','모든 군 실패'])
    if (cases.some(c => c.arms.B?.rejected)) filters.push(['rejected','B 정의 거부'])
    if (modelKeys.includes('A') && modelKeys.includes('B'))
      filters.push(['Aonly','A 통과 · B 실패'],['Bonly','B 통과 · A 실패'],['help','C·D에서만 통과'])
    for (const k of modelKeys) filters.push([k+'pass',k+' 통과'],[k+'fail',k+' 실패'])
  }
  options($('filter'),filters,'all')
  options($('seed'),[['all','시드 전체'],...seedVals.map(s => [String(s),'시드 '+s])],'all')
  $('filter').parentElement.hidden = !hasModels
  $('seed').hidden = !seedVals.length
  const head = el('tr')
  head.append(el('th',null,hasModels ? '원요청 · 시드' : '원요청'))
  for (const k of tableKeys) head.append(el('th',null,k === 'ref' ? '기준' : k))
  $('case-head').append(head)

  function matches(c) {
    if (controls.cohort !== 'all' && c.cohort !== controls.cohort) return false
    if ($('seed').value !== 'all' && String(c.seed) !== $('seed').value) return false
    const q = $('query').value.trim().toLowerCase()
    if (q && ![c.id,c.title,full(c),c.request,c.group].join(' ').toLowerCase().includes(q)) return false
    const f = $('filter').value, pass = k => c.arms[k]?.success
    if (f === 'all') return true
    if (f === 'passed') return modelKeys.some(k => pass(k))
    if (f === 'rejected') return !!c.arms.B?.rejected
    if (f === 'none') return modelKeys.every(k => pass(k) === false)
    if (f === 'Aonly') return pass('A') && pass('B') === false
    if (f === 'Bonly') return pass('B') && pass('A') === false
    if (f === 'help') return pass('A') === false && pass('B') === false && (pass('C') || pass('D'))
    return pass(f[0]) === f.endsWith('pass')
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
      for (const k of tableKeys) {
        const ok = c.arms[k]?.success
        const cell = el('td')
        const b = button(symbol(ok), c.title+' · '+names[k]+' · '+verdict(ok), () => {
          arm = k; mode = k === 'ref' ? 'pair' : 'baseline'
          choose(c)
        },'cellsign '+kind(ok))
        b.disabled = !c.arms[k]; cell.append(b); row.append(cell)
      }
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
  $('filter').onchange = () => {
    if ($('filter').value === 'rejected') { arm = 'B'; mode = 'baseline' }
    filter()
  }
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
      p.append(el('b',null,mode === 'pair' ? c.title : '사용자 요청'),document.createTextNode(text))
      return p
    }))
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
    const modes = [['edit','최초와 편집']]
    if (hasModels) modes.push(['baseline','모델과 기준'])
    if (modelKeys.length > 1) modes.push(['arms','군 간 비교'])
    if (other) modes.push(['pair','두 의도'])
    if (!modes.some(([m]) => m === mode)) mode = 'edit'
    segment('modes',modes,mode,m => { mode = m; render() })
    const available = (mode === 'baseline' || mode === 'arms') ? modelKeys : keys
    if (!available.includes(arm)) arm = available[0]
    segment('choose-arm',available.map(k => [k,k === 'ref' ? '기준' : k,names[k]]),arm,k => {
      if (k === second) second = arm
      arm = k; render()
    })
    $('choose-arm').hidden = !hasModels
    $('choose-right').hidden = mode !== 'arms'
    if (mode === 'arms') {
      const others = modelKeys.filter(k => k !== arm)
      if (!others.includes(second)) second = others[0]
      options($('choose-right'),others.map(k => [k,'대조 '+k]),second)
    }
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
    panes = compare(cases,selected,mode,arm,second,current)
    requestView()
    panes.forEach((p,i) => paneView(p,wrappers[i]))
    const stories = []
    const seen = new Set()
    for (const p of panes) {
      const key = p.task.id + ':' + p.key
      if (seen.has(key)) continue
      seen.add(key)
      const {design:a, task, key:k} = p
      const label = (k === 'ref' ? '기준 설계' : k+'군') + (mode === 'pair' ? ' · '+task.title : '')
      const strip = el('div', kind(a?.success))
      strip.append(el('strong',null,label+'　'+(a?.success ? '전체 통과' : verdict(a?.success))))
      const broken = a?.steps.find(s => s.id === a.first) || a?.steps.find(s => s.success === false)
      let detail = a?.reason || '저장된 판정이 없습니다.'
      if (a?.success) {
        const bad = a.steps.filter(s => s.kind === 'invalid').length
        detail = '유효 편집 검사 '+(a.steps.length-bad)+'단계' + (bad ? ' · 무효 입력 '+bad+'건 정상 거부' : '')
      } else {
        const errors = Object.entries(a?.errors || {}).map(([k,v]) => k+' '+fmt(v)).join(' · ')
        if (errors && !detail.includes(errors)) detail += ' · '+errors
      }
      strip.append(el('span',null,detail))
      if (typeof a?.issue === 'string' && a.issue.trim())
        strip.append(el('span','issue','형상 명령 참고 · '+a.issue))
      if (!a?.success && broken && steps.some(s => s.id === broken.id)) {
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
    const label = mode === 'pair' ? p.task.title : mode === 'edit' ? p.label : names[p.key]
    const title = el('div','caption')
    title.append(el('span','tag'+(p.key === 'ref' ? ' ref' : ''),p.key === 'ref' ? '기준' : p.key+'군'),
      el('h4',null,label),stepBadge(st))
    canvas.setAttribute('aria-label',heading(p)+' 실제 삼각망. 방향키로 회전')
    const fields = el('div','invars')
    if (mode !== 'edit') fields.append(el('span',null,p.label))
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
      const omitted = p.key === 'B' && p.design?.rejected
      const title = omitted ? '정의 거부 · G 미전송' : rejected ? '무효 입력 정상 거부' :
        !st?.reached ? '형상 생성 미도달' :
        st.success ? '표시할 삼각망 없음' : '형상 미생성'
      blank.append(el('strong',null,title),el('span',null,explanation))
      if (st?.preserved === true) blank.append(el('span','note','직전 유효 설계 보존 확인'))
    }
  }

  function rejectedDefinitions(card, rejection) {
    // Display only. Do not parse, evaluate, substitute or forward any rejected field.
    const note = el('section','rejection')
    const title = el('div','caption')
    title.append(el('strong',null,'거부된 정의'),el('span','badge fail','형상 요청 G 미전송'))
    note.append(title,el('p','note','허용 어휘 검사를 통과하지 못해 제출식을 계산하지 않았습니다.'))
    if (rejection.words?.length) {
      const words = el('div','rejected-words')
      words.append(el('b',null,'허용 밖 낱말'))
      for (const word of rejection.words) words.append(el('span',null,word))
      note.append(words)
    }
    for (const entry of rejection.entries || []) {
      const row = el('div','rejected-entry')
      row.append(el('b',null,entry.key+' · 제출한 정의'),
        el('p',null,entry.meaning ?? '기록 없음'),
        el('b',null,'제출식 · 참고용'),
        el('code','submitted',entry.expression ?? '기록 없음'))
      note.append(row)
    }
    card.append(note)
  }

  function dimensions(p) {
    const card = el('article','card'), a = p.design
    card.append(el('div','card-header',heading(p)))
    if (p.key === 'B' && a?.rejected) {
      rejectedDefinitions(card,a.rejected)
      return card
    }
    // Only the researcher-defined dimensions of C and D have aligned targets.
    const expected = (p.key === 'C' || p.key === 'D') ? p.state?.expectedDimensions || {} : {}
    const symbols = new Set([...Object.keys(a?.definitions || {}),...Object.keys(a?.expressions || {}),
      ...Object.keys(expected)])
    if (!symbols.size) {
      card.append(el('p','note',p.key === 'A' ? '원문에서 직접 작성했습니다. 별도 중간 치수 정의 단계가 없습니다.' :
        '판독 가능한 중간 치수 정의와 식이 없습니다.'))
    }
    for (const k of symbols) {
      const box = el('div','dimension'), expression = a.expressions?.[k]
      const value = p.state?.dimensions?.[k]
      const initial = a.dimensions?.[k], definition = a.definitions?.[k]
      const suffix = typeof definition === 'string' && definition.endsWith('도') ? '°' : ' mm'
      const formula = k + ' = ' + (expression != null ? fmt(expression) : '식 없음')
      const result = value == null ? '계산값 없음' :
        ((initial != null && value !== initial) ? fmt(initial)+' → ' : '')+fmt(value)+suffix
      box.append(el('code','formula',formula+'　│　'+result),el('p',null,fmt(definition)))
      if (Number.isFinite(expected[k])) {
        const comparison = el('div','dimension-target')
        comparison.append(el('span',null,'중간 치수 기대값 '+fmt(expected[k])+suffix))
        if (Number.isFinite(value)) {
          const delta = value - expected[k]
          const text = Math.abs(delta) < 1e-9 ? '일치' : '계산값 차이 '+signed(delta)+suffix
          comparison.append(el('strong',Math.abs(delta) < 1e-9 ? 'exact' : 'different',text))
        } else {
          comparison.append(el('span',null,'계산값 미확인'))
        }
        box.append(comparison)
      }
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
      (p.key === 'ref' ? '기준' : p.key+'군'))].slice(0,mode === 'edit' ? 3 : 4))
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
      for (const p of mode === 'edit' ? [panes[0]] : panes) {
        const entry = p.design?.steps.find(s => s.id === st.id)
        row.insertCell().append(stepBadge(entry))
      }
    }
    $('history').replaceChildren(table)
  }
  const focusDrawing = () => document.querySelector('.control').scrollIntoView({block:'start'})
  const changeStep = key => { current = key; render() }
  $('step').onchange = () => changeStep($('step').value)
  $('choose-right').onchange = () => { second = $('choose-right').value; render() }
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

const scriptFile = fileURLToPath(import.meta.url)
const here = dirname(scriptFile)
export function build(input, output) {
  const lab = resolve(here,'../../runtime/foundations/09')
  const file = resolve(input), dest = resolve(output)
  if (!file.startsWith(lab+sep) || !dest.startsWith(lab+sep) || !file.endsWith('.json') ||
      !dest.endsWith('.html') || file !== realpathSync(file) || dirname(dest) !== realpathSync(dirname(dest)) ||
      !lstatSync(file).isFile() || lstatSync(file).nlink !== 1) throw new Error('연구 9의 실제 파일 경로가 필요합니다')
  const data = JSON.parse(readFileSync(file,'utf8'))
  verify(data)
  const source = ext => {
    const path = join(here,'viewer09.'+ext)
    if (realpathSync(path) !== path) throw new Error('뷰어 원본 링크 거부')
    return readFileSync(path,'utf8')
  }
  const js = [basis,frame,raster,compare,scores,opening,review].map(f => f.toString()).join('\n')+
    '\ntry { review(JSON.parse(document.getElementById("review-data").textContent)) }'+
    ' catch (err) { const msg=document.getElementById("notice"); msg.hidden=false;'+
    ' msg.textContent="검토 자료를 열지 못했습니다. "+err.message; throw err }'
  // JSON is text, never markup. The replacement callback also preserves $& and $'.
  const json = JSON.stringify(data).replaceAll('<','\\u003c').replaceAll('>','\\u003e').replaceAll('&','\\u0026')
  const html = source('html').replace('/* STYLE */',() => source('css'))
    .replace('/* SCRIPT */',() => js).replace('/* DATA */',() => json)
  writeFileSync(dest,html,{flag:'wx',mode:0o600})
  return {cases:data.cases.length,meshes:Object.keys(data.meshes).length,bytes:Buffer.byteLength(html)}
}

if (process.argv[1] && resolve(process.argv[1]) === scriptFile) {
  if (process.argv.length !== 4) throw new Error('node viewer09.mjs INPUT.json OUTPUT.html')
  console.log(JSON.stringify(build(process.argv[2],process.argv[3])))
}
