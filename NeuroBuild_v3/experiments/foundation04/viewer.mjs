// Create a static review. Raw model text stays in the inert records block and is only
// rendered via textContent. Only the fixed, locally bundled renderer is allowed to run.
import {readFile, writeFile, mkdir} from 'node:fs/promises'
import {resolve, join, dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {build} from '../../frontend/node_modules/esbuild/lib/main.js'

const here=dirname(fileURLToPath(import.meta.url))
const root=resolve(here,'../..')
const source=resolve(process.argv[2]||join(root,'runtime/foundations/04/view.json'))
const raw=(await readFile(source,'utf8')).replace(/^\uFEFF/,'')
const data=JSON.parse(raw)
if (!Array.isArray(data.cases) || data.cases.length===0) throw Error('Empty study')
const seen=new Set()
for (const c of data.cases) {
  const id=JSON.stringify([c.id,c.seed])
  if (seen.has(id)) throw Error('Duplicate task and seed '+id)
  seen.add(id)
  if(!c.steps.some(s=>s.id==='start') || c.steps.length<2 || new Set(c.steps.map(s=>s.id)).size!==c.steps.length)
    throw Error('Incomplete step list '+id)
  for (const key of ['F1','F2','F3']) {
    const r=c.runs[key]
    if(!r || typeof r.code!=='string' || !r.steps || !data.summary[key]) throw Error('Missing record '+id+' '+key)
    for(const [step,row] of Object.entries(r.steps)){
      if(!row?.mesh)continue
      const {v,f}=row.mesh
      if(!v.length || !f.length || !v.every(p=>p.length===3&&p.every(Number.isFinite)) ||
          !f.every(t=>t.length===3&&t.every(i=>Number.isInteger(i)&&i>=0&&i<v.length)))
        throw Error('Invalid display mesh '+id+' '+key+' '+step)
    }
  }
}
const out=join(dirname(source),'review')
const styles=await readFile(join(here,'viewer.css'),'utf8')
const license=await readFile(join(root,'frontend/node_modules/three/LICENSE'),'utf8')
const bundle=await build({
  stdin:{contents:"import * as THREE from 'three'; ("+review.toString()+")(THREE)",resolveDir:join(root,'frontend')},
  bundle:true, write:false, minify:true, format:'iife', target:'es2022', legalComments:'inline'
})
const app=bundle.outputFiles[0].text.replace(/<\/script/gi,'<\\/script').replace(/\r\n?/g,'\n')
const digest=createHash('sha256').update(app).digest('base64')
const html=`<!doctype html>
<html lang="ko"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-${digest}'; base-uri 'none'; form-action 'none'">
<title>설계 명령 형식 비교 · NeuroBuild 기초 연구 04</title>
<style>${styles}</style></head>
<body>
<header><div class="wrap deck">
 <div class="brand">
  <svg aria-hidden="true" viewBox="0 0 40 40" width="34" height="34" stroke-width="1.5" stroke-linejoin="round">
   <path d="M3 11 20 2 37 11 20 20Z" stroke="#7cf7c5" fill="#7cf7c5"/>
   <path d="M3 16 18 24V38L3 30Z" stroke="#44b99e" fill="#44b99e"/>
   <path d="M37 16 22 24V38L37 30Z" stroke="#cefcec" fill="#cefcec"/>
  </svg>
  NeuroBuild <span>기초 연구 04</span>
 </div>
 <div class="head-tools"><span id="source"></span><button id="help">사용 안내</button></div>
</div></header>
<main class="wrap">
<div id="notice" role="alert" hidden></div>
<section class="head">
 <div><div class="eyebrow">설계 의도와 재편집</div><h1>설계 명령 형식 비교</h1></div>
 <nav id="mode" aria-label="검토 자료"><button data-key="study">형상 비교</button><button data-key="diag">성적과 읽기 진단</button></nav>
</section>
<section id="study">
 <div class="selectors">
  <label>설계 과제<select id="case"></select></label>
  <label>시드<select id="seed"></select></label>
  <label>최초와 비교할 단계<select id="step"></select></label>
  <button id="contrast">최초 충족 → 편집 미달</button>
 </div>
 <div class="request">
  <div class="eyebrow" id="group">한국어 요청</div><p id="prompt"></p>
 </div>
 <div class="tools">
  <div id="pose" class="segments" role="group" aria-label="시점">
   <button data-key="iso">입체</button><button data-key="front">정면</button><button data-key="top">평면</button><button data-key="side">측면</button>
  </div>
  <div class="segments"><button id="minus" aria-label="축소">−</button><button title="시점과 배율 초기화" id="reset">100%</button><button id="plus" aria-label="확대">+</button></div>
  <button id="overlay" aria-pressed="false">처음과 겹치기</button>
  <span class="hint">드래그로 동시 회전 · 휠로 확대 · 형상을 눌러 측정값 확인</span>
 </div>
 <section id="panels" aria-label="저장 후 다시 연 실제 형상"></section>
 <div class="notes">
  <span>각 형식의 전체 판정과 선택한 두 단계의 실측을 분리했습니다.</span>
  <span id="before" hidden>보라색 선은 같은 응답의 최초 외곽입니다.</span>
 </div>
 <section id="evidence">
  <div class="heading"><h2>독립 실측</h2><div class="segments" id="format" role="group" aria-label="측정 형식"></div></div>
  <div id="reason"></div>
  <div id="metrics"></div>
 </section>
 <section id="raw">
  <div class="heading"><h2>최초 응답 원문</h2><span>읽기 전용 · 응답을 수정하거나 실행하지 않습니다.</span></div>
  <div id="commands"></div>
 </section>
</section>
<section id="diag" hidden></section>
<p class="note">설계 형상은 검토용 삼각형으로 표시했습니다. 구조 안전, 법규와 시공 가능성은 검토하지 않았습니다.</p>
</main>
<dialog><div class="heading"><h2 id="modalTitle"></h2><form method="dialog"><button>닫기</button></form></div><div id="modal"></div></dialog>
<script id="records" type="application/json">${raw.replaceAll('<','\\u003c')}</script>
<!-- three.js | ${license} -->
<script>${app}</script>
</body></html>
`
await mkdir(out,{recursive:true})
await writeFile(join(out,'index.html'),html)
console.log('Offline review',Buffer.byteLength(html),'bytes',join(out,'index.html'))

function review(T) {
  'use strict'
  const $=id=>document.getElementById(id)
  const make=(name,label,css)=>{
    const el=document.createElement(name)
    if (label!=null)el.textContent=String(label)
    if (css)el.className=css
    return el
  }
  const warn=msg=>{ $('notice').hidden=false; $('notice').textContent=msg }
  const fmt=value=>{
    if(value==null)return '—'
    if(typeof value==='boolean')return value?'예':'아니요'
    if(typeof value==='number')return value!==0&&Math.abs(value)<.0001?value.toExponential(3):value.toLocaleString('ko-KR',{maximumFractionDigits:5})
    if(Array.isArray(value))return value.map(fmt).join(' · ')
    if(typeof value==='object')return JSON.stringify(value)
    return String(value)
  }
  const data=JSON.parse($('records').textContent)
  const pressed=(el,value)=>el.setAttribute('aria-pressed',String(value))
  const active=(id,value)=>$(id).querySelectorAll('[data-key]').forEach(el=>pressed(el,el.dataset.key===value))
  const bind=(id,handler)=>$(id).querySelectorAll('[data-key]').forEach(el=>el.onclick=()=>handler(el.dataset.key))
  const clamp=(n,min,max)=>Math.min(max,Math.max(min,n))
  const popup=(title,...children)=>{
    $('modalTitle').textContent=title
    $('modal').replaceChildren(...children)
    document.querySelector('dialog').showModal()
  }
  const select=(el,options,value)=>{
    el.replaceChildren(...options.map(([key,name])=>{const o=make('option',name);o.value=key;return o}))
    el.value=value
  }
  const V=T.Vector3
  const poses={iso:[.42,.33],front:[0,0],top:[0,Math.PI/2],side:[Math.PI/2,0]}
  const state={pose:'iso',az:poses.iso[0],el:poses.iso[1],zoom:1,pan:[0,0],overlay:false}
  const meshOK=m=>!!(m?.v?.length && m?.f?.length)
  let cards=[], pending=false, renderer
  const camera=new T.OrthographicCamera(-1,1,1,-1,.1,100)
  const center=new V(), bounds=new T.Box3(), eye=new V(), right=new V(), up=new V()
  try{
    renderer=new T.WebGLRenderer({antialias:true,alpha:true})
    renderer.setClearColor(0xffffff,0)
  }catch{
    warn('WebGL 2를 사용할 수 없습니다. 아래에서 실측값과 판정은 확인할 수 있습니다.')
  }
  const request=()=>{if(!pending){pending=true;requestAnimationFrame(draw)}}
  const sizeWatch=new ResizeObserver(request)
  const wire=(g,color,opacity,behind=false)=>{
    const lines = new T.LineSegments(new T.EdgesGeometry(g,25),
      new T.LineBasicMaterial({color,transparent:true,opacity,depthTest:!behind,depthWrite:false}))
    lines.renderOrder=behind?2:1
    return lines
  }
  function geometry(mesh){
    const g=new T.BufferGeometry()
    g.setAttribute('position',new T.Float32BufferAttribute(mesh.v.flat(),3))
    g.setIndex(mesh.f.flat())
    return g
  }
  function sceneFor(card){
    if(!renderer || !meshOK(card.row?.mesh))return
    const s=card.scene=new T.Scene()
    const sun=new T.DirectionalLight(0xffefd6,2.1)
    sun.position.set(-4,-5,8)
    const rim=new T.DirectionalLight(0xd5eaff,1.25)
    rim.position.set(2,4,4)
    const sky=new T.HemisphereLight(0xf3ffff,0x9aafb9,1.7)
    sky.position.set(0,0,1)
    card.fill=new T.DirectionalLight(0xffffff,.54)
    const geo=geometry(card.row.mesh)
    const body=new T.Mesh(geo,new T.MeshStandardMaterial({
      color:card.start?0x6290a3:0x2d8a86,flatShading:true,side:T.DoubleSide,
      roughness:.76,metalness:.1,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1
    }))
    s.add(sun,rim,sky,card.fill,body,wire(geo,0x003142,.64))
    const before=card.run.steps.start?.mesh
    if(!card.start && meshOK(before)){
      const original=geometry(before)
      card.before=wire(original,0x6b2cb4,.63,true)
      original.dispose()
      s.add(card.before)
    }
  }
  function rotate(dx,dy){
    state.pose='custom'
    state.az+=dx
    state.el=clamp(state.el+dy,-Math.PI/2,Math.PI/2)
    active('pose',state.pose)
    request()
  }
  function zoom(k){state.zoom=clamp(k*state.zoom,.3,12);request()}
  function pose(name){
    state.pose=name
    state.az=poses[name][0]
    state.el=poses[name][1]
    state.pan=[0,0]
    active('pose',name)
    request()
  }
  function reset(){
    state.zoom=1
    pose('iso')
  }
  function controls(card){
    const el=card.view
    let p
    el.onpointerdown=e=>{
      el.setPointerCapture(e.pointerId)
      p={x:e.clientX,y:e.clientY,id:e.pointerId}
    }
    el.onpointermove=e=>{
      if(!p||p.id!==e.pointerId)return
      const dx=e.clientX-p.x,dy=e.clientY-p.y
      if(e.shiftKey || (e.buttons&2)){
        state.pan[0]-=dx*(card.scale||1)
        state.pan[1]+=dy*(card.scale||1)
        request()
      }else if(dx||dy)rotate(-dx*.009,dy*.009)
      p.x=e.clientX;p.y=e.clientY
    }
    el.oncontextmenu=e=>e.preventDefault()
    el.onlostpointercapture=()=>{p=null}
    el.addEventListener('wheel',e=>{
      e.preventDefault()
      zoom(Math.exp(clamp(-e.deltaY*.00125,-.35,.35)))
    },{passive:false})
    card.node.onkeydown=e=>{
      const keys={ArrowLeft:()=>rotate(-.15,0),ArrowRight:()=>rotate(.15,0),
        ArrowUp:()=>rotate(0,.15),ArrowDown:()=>rotate(0,-.15),
        '+':()=>zoom(1.2),'=':()=>zoom(1.2),'-':()=>zoom(1/1.2),'0':reset}
      if(Object.hasOwn(keys,e.key)){e.preventDefault();keys[e.key]()}
    }
    sizeWatch.observe(el)
  }
  function draw(){
    pending=false
    const {az,el}=state
    eye.set(Math.sin(az)*Math.cos(el),-Math.cos(az)*Math.cos(el),Math.sin(el))
    right.set(Math.cos(az),Math.sin(az),0)
    up.crossVectors(eye,right)
    let minW=Infinity,minH=Infinity
    for(const card of cards){
      if(!card.view.clientWidth)continue
      minW=Math.min(minW,card.view.clientWidth)
      minH=Math.min(minH,card.view.clientHeight)
    }
    const extent=bounds.getSize(new V())
    const size=Math.max(1,extent.length())
    const span=v=>Math.abs(v.x)*extent.x+Math.abs(v.y)*extent.y+Math.abs(v.z)*extent.z
    const fit=state.pose==='custom'?Math.max(size/minW,size*.64/minH):
      Math.max(span(right)/minW,span(up)/minH)
    const scale=1.15*fit/state.zoom
    const origin=center.clone().addScaledVector(right,state.pan[0]).addScaledVector(up,state.pan[1])
    const ratio=Math.min(window.devicePixelRatio||1,2)
    $('reset').textContent=Math.round(state.zoom*100)+'%'
    for(const card of cards){
      const w=card.view.clientWidth,h=card.view.clientHeight
      if(!w||!h||!card.scene)continue
      card.scale=scale
      const W=Math.round(w*ratio),H=Math.round(h*ratio)
      Object.assign(camera,{left:-w*scale/2,right:w*scale/2,top:h*scale/2,bottom:-h*scale/2,near:size*.01,far:size*6})
      camera.up.copy(up)
      camera.position.copy(origin).addScaledVector(eye,size*3)
      camera.lookAt(origin)
      camera.updateProjectionMatrix()
      camera.updateMatrixWorld()
      if(card.before)card.before.visible=state.overlay
      card.fill.position.copy(eye)
      if(renderer.domElement.width!==W || renderer.domElement.height!==H)renderer.setSize(W,H,false)
      renderer.render(card.scene,camera)
      const out=card.canvas
      if(out.width!==W||out.height!==H){out.width=W;out.height=H}
      const g=out.getContext('2d')
      g.setTransform(1,0,0,1,0,0)
      g.clearRect(0,0,W,H)
      g.drawImage(renderer.domElement,0,0)
    }
    document.body.dataset.draw=String(1+Number(document.body.dataset.draw||0))
  }
  const formats=['F1','F2','F3']
  const names={F1:'위치 기반 JSON 배열',F2:'역할 기반 JSON 객체',F3:'한 줄 명령'}
  const sections=new Map()
  const choices=[]
  for (const c of data.cases){
    if(!sections.has(c.id))sections.set(c.id,[])
    sections.get(c.id).push(c)
    for (const s of c.steps){
      if(s.id==='start')continue
      const valid=f=>c.runs[f].steps.start?.pass===true&&meshOK(c.runs[f].steps.start.mesh)
      const measured=f=>meshOK(c.runs[f].steps[s.id]?.mesh)&&c.runs[f].steps[s.id]?.metrics?.length
      const broken=formats.find(f=>valid(f)&&measured(f)&&c.runs[f].steps[s.id].pass===false)
      const intact=formats.some(f=>valid(f)&&measured(f)&&c.runs[f].steps[s.id].pass===true)
      const restored=formats.filter(f=>meshOK(c.runs[f].steps.start?.mesh)).length
      choices.push({c,s,broken,rank:(broken?8:0)+(intact?4:0)+formats.filter(measured).length+restored/10})
    }
  }
  // A display preference only. All allocated cases and seeds stay selectable.
  choices.sort((a,b)=>b.rank-a.rank)
  const contrasting=choices.filter(o=>o.broken)
  const tasks=[...sections.values()]
  let current,step,chosen
  const hasData=s=>Array.isArray(s?.metrics)&&s.metrics.length>0
  const status=s=>!s?'미실행':!hasData(s)?'미측정':s.pass===true?'충족':s.pass===false?'미달':'미판정'
  const css=s=>!hasData(s)?'none':s.pass===true?'pass':s.pass===false?'fail':'none'
  const content=s=>s==null?'':String(s)
  const full=r=>r.pass===true?'전체 충족':r.pass===false?'첫 실패 · '+r.stage:'미판정 · '+r.stage
  const number=(v,unit='')=>fmt(v)+(v!=null&&unit?' '+unit:'')
  const commandLabel=f=>f+' · '+names[f]
  const command=f=>{
    const r=current.runs[f]
    const pre=make('pre',r.code)
    pre.tabIndex=0
    pre.setAttribute('aria-label',f+' 응답 원문')
    return pre
  }
  function showCommand(f){
    const r=current.runs[f]
    popup(commandLabel(f),make('p',current.title+' · 시드 '+current.seed+' · '+full(r)),
      make('p',r.reason),r.code?command(f):make('p','응답 원문 없음'))
  }
  function rowFor(card){
    const {row}=card
    const bar=make('span',null,'bar')
    bar.append(make('b',card.start?'최초':step.label,'stage'),make('strong',status(row),'tag'))
    const view=card.view=make('span',null,'view')
    if(meshOK(row?.mesh)&&renderer){
      card.canvas=make('canvas')
      view.append(card.canvas)
    }else{
      const holder=make('span',null,'missing')
      holder.append(make('b',meshOK(row?.mesh)?'WebGL 사용 불가':'형상 없음'),
        make('span',row?(hasData(row)?'표시 메시 없음':'미측정'):'미실행 · 미측정'))
      view.append(holder)
    }
    const foot=make('span',null,'caption')
    const m=row?.metrics?.find(m=>m.ok===false)||row?.metrics?.[0]
    if(m){
      foot.append(make('b',m.label),make('span','기대 '+number(m.target,m.unit)),
        make('strong','실측 '+number(m.actual,m.unit),m.ok===false?'wrong':''))
    }else{
      foot.append(make('span',row?.reason||card.run.reason||card.run.stage||'실측 기록 없음','truncate'))
      foot.title=foot.textContent
    }
    return [bar,view,foot]
  }
  function addCard(col,f,start){
    const run=current.runs[f]
    const id=start?'start':step.id
    const row=run.steps[id]
    const node=make('button',null,'card '+css(row))
    const card={node,start,run,f,row}
    node.dataset.slot=start?'start':'edit'
    node.dataset.step=id
    node.setAttribute('aria-controls','evidence')
    node.append(...rowFor(card))
    node.onclick=()=>inspect(f)
    col.append(node)
    cards.push(card)
    controls(card)
    sceneFor(card)
  }
  function heading(f){
    const t=make('div',null,'format')
    const open=make('button','응답 원문','open')
    open.onclick=()=>showCommand(f)
    t.append(make('b',f),make('h2',names[f]),open)
    return t
  }
  function commandColumn(f){
    const r=current.runs[f]
    const col=make('article')
    col.dataset.format=f
    const btn=make('button','크게 보기')
    btn.onclick=()=>showCommand(f)
    const title=make('div',null,'heading')
    title.append(make('h3',commandLabel(f)),btn)
    const cost=make('p','입력 '+fmt(r.tokens?.[0])+' · 출력 '+fmt(r.tokens?.[1])+' 토큰　'+number(r.seconds,'초'),'cost')
    col.append(title,cost,r.code?command(f):make('p','응답 원문 없음','empty'))
    $('commands').append(col)
  }
  function resultGrid(id,record){
    const slot=make('div',null,'metrics')
    const label=make('h3',id)
    const tag=make('b',status(record),'tag '+css(record))
    label.append(tag)
    slot.append(label)
    if(record?.reason)slot.append(make('p',record.reason))
    if(!hasData(record)){
      slot.append(make('p',record?'미측정':'미실행 · 미측정','empty'))
      return slot
    }
    const wrap=make('div',null,'scroll')
    const table=make('table')
    const tr=table.createTHead().insertRow()
    for(const label of ['검사 항목','기대값','실측값','단위','결과'])tr.append(make('th',label))
    const body=table.createTBody()
    for(const m of [...record.metrics].sort((a,b)=>Number(a.ok)-Number(b.ok))){
      const row=body.insertRow()
      if(m.ok===false)row.className='mismatch'
      const judge=m.ok===true?'충족':m.ok===false?'미달':'미판정'
      for(const value of [m.label,fmt(m.target),fmt(m.actual),m.unit||'—',judge]){
        const td=make('td',value)
        row.append(td)
      }
    }
    wrap.append(table)
    slot.append(wrap)
    return slot
  }
  function inspect(f){
    chosen=f
    active('format',f)
    for(const card of cards)pressed(card.node,card.f===f)
    const r=current.runs[f]
    const box=$('reason')
    const statusLine=make('div',null,r.pass?'pass':'fail')
    statusLine.append(make('strong',full(r)),make('span',r.reason))
    box.replaceChildren(statusLine)
    if(r.invalid){
      const invalid=make('div')
      invalid.append(make('strong','무효 편집 검사'),make('span',r.invalid))
      box.append(invalid)
    }
    $('metrics').replaceChildren(resultGrid('최초',r.steps.start),resultGrid(step.label,r.steps[step.id]))
  }
  function display(){
    sizeWatch.disconnect()
    for(const card of cards)card.scene?.traverse(n=>{
      n.material?.dispose()
      n.geometry?.dispose()
    })
    cards=[]
    const panels=$('panels')
    panels.replaceChildren()
    $('commands').replaceChildren()
    $('group').textContent=current.kind==='copy'?'옮겨 쓰기 진단 · 연산 순서 제공 · 본시험 집계 제외':current.group+' · 한국어 요청'
    $('prompt').textContent=current.request
    for(const f of formats){
      const r=current.runs[f]
      const col=make('article',null,'column')
      col.dataset.format=f
      const outcome=make('div',full(r),'stage-line '+(r.pass===true?'pass':r.pass===false?'fail':'none'))
      outcome.title=content(r.reason)
      col.append(heading(f),outcome)
      addCard(col,f,true)
      addCard(col,f,false)
      panels.append(col)
      commandColumn(f)
    }
    const v=new V()
    bounds.makeEmpty()
    for(const card of cards)if(meshOK(card.row?.mesh)){
      for(const coords of card.row.mesh.v)bounds.expandByPoint(v.fromArray(coords))
    }
    if(bounds.isEmpty()){bounds.min.set(-1,-1,-1);bounds.max.set(1,1,1)}
    bounds.getCenter(center)
    const hasPair=cards.some(c=>c.before)
    $('overlay').disabled=!hasPair
    $('before').hidden=!hasPair||!state.overlay
    pressed($('overlay'),hasPair&&state.overlay)
    inspect(chosen)
    request()
  }
  function pick({c,s,broken}){
    current=c
    step=s
    const group=sections.get(c.id)
    $('case').value=String(tasks.indexOf(group))
    select($('seed'),group.map(item=>[item.seed,item.seed]),current.seed)
    select($('step'),c.steps.filter(st=>st.id!=='start').map(st=>[st.id,st.label]),step.id)
    chosen=broken||formats.find(f=>meshOK(c.runs[f].steps[s.id]?.mesh))||
      formats.find(f=>meshOK(c.runs[f].steps.start?.mesh))||'F1'
    reset()
    display()
  }
  function diag(){
    const root=$('diag')
    root.append(make('h2','설계 작성과 두 가지 진단'),make('p','각 칸의 분모는 해당 형식에 배정한 호출 수입니다. 진단 결과는 설계 작성 성적에 더하지 않습니다.'))
    const wrap=make('div',null,'scroll')
    const table=make('table')
    const h=table.createTHead().insertRow()
    for(const title of ['표현 방식','설계 작성','관계 읽기','수치 계산','옮겨 쓰기'])h.append(make('th',title))
    const body=table.createTBody()
    for(const f of formats){
      const r=body.insertRow()
      r.dataset.format=f
      r.append(make('td',commandLabel(f)))
      for(const [key,n] of [['success',36],['relation',18],['numeric',18],['copy',6]]){
        const value=data.summary[f][key]
        const td=make('td',fmt(value)+' / '+n)
        if(Number.isFinite(value)){
          const meter=make('meter')
          meter.max=n
          meter.value=value
          meter.setAttribute('aria-label',key)
          td.append(meter)
        }
        r.append(td)
      }
    }
    wrap.append(table)
    root.append(wrap)
    for(const [title,msg] of [
      ['설계 작성','기존 설계 7건과 신규 조합 5건을 세 시드에서 독립적으로 작성했습니다. 최초 형상과 유효 편집을 모두 충족하고, 해당하는 무효 편집 검사까지 통과해야 한 건으로 셉니다.'],
      ['읽기','별도의 올바른 설계 6건을 세 시드에서 읽었습니다. 같은 답변에서 관계 해석과 수치 계산을 나눠 평가했습니다.'],
      ['옮겨 쓰기','본시험 중 6개 과제의 계산 관계와 연산 순서를 알려주고 시드 101로 한 번씩 작성하게 했습니다.']
    ]){
      const p=make('p')
      p.append(make('b',title),make('span',msg))
      root.append(p)
    }
    if(data.reading?.length){
      const sel=make('select')
      const detail=make('div')
      sel.setAttribute('aria-label','읽기 응답')
      select(sel,data.reading.map((r,i)=>[i,r.key]),0)
      sel.onchange=()=>{
        const r=data.reading[+sel.value]
        detail.replaceChildren(make('pre',r.question),make('h3','모델 응답'),
          make('pre',r.response),make('h3','독립 기준'),make('pre',JSON.stringify(r.answer)),
          make('p','관계 '+(r.relation?'충족':'미달')+' · 수치 '+(r.numeric?'충족':'미달')))
      }
      root.append(make('h2','읽기 응답 대조'),sel,detail)
      sel.onchange()
    }
    root.append(make('p','세 시드는 같은 과제의 반복입니다. 장면, 제공 정보와 과제 수가 다른 진단을 직접적인 형식 우열의 증거로 쓰지 않습니다.','note'))
  }
  $('help').onclick=()=>popup('비교 화면 사용법',
    make('p','설계, 시드와 편집 단계를 바꿔 세 형식을 비교하세요. 처음엔 맞았지만 편집 후 실측에서 미달한 사례를 먼저 보여줍니다. 해당 사례가 없으면 형상을 확인할 수 있는 예부터 표시합니다.'),
    make('p','세 열은 서로 다른 형식으로 작성한 첫 응답입니다. 한 열 안의 두 형상은 같은 응답을 사용했습니다. 다른 형식이나 단계의 형상으로 빈자리를 채우지 않습니다.'),
    make('p','카드의 실측값은 미달 항목을 먼저 보여줍니다. 형식을 선택하면 독립 실측표에서 나머지 조건도 확인할 수 있습니다. 전체 결과는 현재 보이는 두 단계 밖에서 실패해도 미달이 될 수 있습니다.'),
    make('p','마우스로 드래그하면 모두 함께 회전합니다. Shift를 누르고 끌면 이동하고, 휠로 확대합니다. 카드에서 방향키, +와 −를 쓸 수 있습니다. 배율 버튼이나 0을 누르면 시점을 초기화합니다.'),
    make('p','카드의 응답 원문을 누르면 형식별 모델의 첫 출력을 열어볼 수 있습니다. 읽기와 옮겨 쓰기 진단은 별도의 비교 자료입니다.'))
  $('source').textContent=data.demo?'화면 시험용 예시':'실험 기록 · 오프라인'
  if(data.demo)warn('화면 시험용 예시입니다. 실제 CAD 실측과 모델 성적으로 집계하지 않습니다.')
  const mode=k=>{
    active('mode',k)
    $('study').hidden=k!=='study'
    $('diag').hidden=k!=='diag'
    if(k==='study')request()
  }
  bind('mode',mode)
  bind('pose',pose)
  $('plus').onclick=()=>zoom(1.2)
  $('minus').onclick=()=>zoom(1/1.2)
  $('reset').onclick=reset
  $('overlay').onclick=()=>{
    state.overlay=!state.overlay
    $('before').hidden=!state.overlay
    pressed($('overlay'),state.overlay)
    request()
  }
  for(const f of formats){
    const b=make('button',commandLabel(f))
    b.dataset.key=f
    $('format').append(b)
  }
  bind('format',inspect)
  select($('case'),tasks.map(([c],i)=>[i,c.group+' · '+c.title]),0)
  $('case').onchange=()=>{
    const group=tasks[+$('case').value]
    pick(choices.find(o=>group.includes(o.c)&&o.c.seed===current.seed)||choices.find(o=>group.includes(o.c)))
  }
  $('seed').onchange=()=>{
    const c=tasks[+$('case').value].find(v=>String(v.seed)===$('seed').value)
    pick(choices.find(o=>o.c===c&&o.s.id===step.id)||choices.find(o=>o.c===c))
  }
  $('step').onchange=()=>{
    step=current.steps.find(s=>s.id===$('step').value)
    state.pan=[0,0]
    display()
  }
  $('contrast').disabled=!contrasting.length
  if(!contrasting.length){
    $('contrast').textContent='실측 대조 사례 없음'
    $('contrast').title='최초 실측을 충족한 뒤 편집 실측에서 미달한 기록이 없습니다.'
  }
  $('contrast').onclick=()=>{
    const i=contrasting.findIndex(o=>o.c===current&&o.s===step)
    pick(contrasting[(i+1)%contrasting.length])
  }
  diag()
  mode('study')
  pick(choices[0])
}
