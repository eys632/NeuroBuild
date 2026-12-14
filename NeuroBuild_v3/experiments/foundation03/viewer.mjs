// Package the reopened solids and their independent measurements as an offline, read-only review.
import {readFile, writeFile, mkdir} from 'node:fs/promises'
import {resolve, join, dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {build} from '../../frontend/node_modules/esbuild/lib/main.js'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here,'../..')
const source = resolve(process.argv[2] || join(root,'runtime/foundations/03/view.json'))
const rawRecords = (await readFile(source,'utf8')).replace(/^\uFEFF/,'')
const data = JSON.parse(rawRecords)
const byKey = new Map(data.cases.map(c=>[c.id,c]))
if (!byKey.has('edge') || !byKey.has('mid')) throw Error('Both opening designs are required')
for (const item of data.cases) {
  const seen = new Set()
  for (const step of item.steps) {
    if (seen.has(step.id)) throw Error(item.id+' duplicate step '+step.id)
    seen.add(step.id)
    for (const arm of 'ABCD') {
      const r=step.runs[arm]
      if (!r) throw Error([item.id,step.id,arm].join(' ')+' missing record')
      if (!r.mesh) continue
      const {v,f} = r.mesh
      if (!v.length || !f.length || !v.every(p=>p.length===3 && p.every(Number.isFinite)) ||
          !f.every(tri=>tri.length===3 && tri.every(i=>Number.isInteger(i)&&i>=0&&i<v.length)))
        throw Error([item.id,step.id,arm].join(' ')+' invalid triangles')
    }
  }
  if (!seen.has('start')) throw Error(item.id+' missing initial stage')
}
const output = join(dirname(source),'review')
const styles = await readFile(join(here,'viewer.css'),'utf8')
const license = await readFile(join(root,'frontend/node_modules/three/LICENSE'),'utf8')
const bundle = await build({
  stdin:{contents:"import * as THREE from 'three'; ("+review.toString()+")(THREE)",resolveDir:join(root,'frontend')},
  bundle:true, write:false, minify:true, format:'iife', target:'es2022', legalComments:'inline'
})

const header = `<!doctype html>
<html lang="ko"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>설계 의도 보존 · NeuroBuild 기초 연구 03</title>
<style>${styles}</style></head>
<body>
<header><div class="wrap deck">
 <div class="brand">
   <svg aria-hidden="true" viewBox="0 0 40 40" width="34" height="34" stroke-width="1.5" stroke-linejoin="round">
    <path d="M3 11 20 2 37 11 20 20Z" stroke="#7cf7c5" fill="#7cf7c5"/>
    <path d="M3 16 18 24V38L3 30Z" stroke="#44b99e" fill="#44b99e"/>
    <path d="M37 16 22 24V38L37 30Z" stroke="#cefcec" fill="#cefcec"/>
   </svg>
   NeuroBuild <span>기초 연구 03</span>
 </div>
 <div class="head-tools"><span class="badge" id="mode"></span><button id="help">사용 안내</button></div>
</div></header>
<main class="wrap">
<div id="notice" role="alert" hidden></div>
<div class="heading">
 <div class="intro"><div class="eyebrow">설계 의도 보존 실험</div>
  <h1 id="title"></h1><p id="brief"></p>
 </div>
 <div class="entry"><label for="choice">비교할 장면</label><select id="choice"></select><label for="track">진행 단계</label><select id="track"></select></div>
</div>
<div class="toolbar">
 <div id="arms" class="segments" role="group" aria-label="저장 방식">
   <button data-key="A">A <span>정적 형상</span></button><button data-key="B">B <span>숫자 명령</span></button>
   <button data-key="C">C <span>순차 수식</span></button><button data-key="D">D <span>의존 관계</span></button>
 </div>
 <div class="tools">
  <div id="pose" class="segments" role="group" aria-label="시점">
   <button data-key="iso">입체</button><button data-key="front">정면</button><button data-key="top">평면</button><button data-key="side">측면</button>
  </div>
  <div class="segments"><button id="minus" aria-label="축소">−</button><button title="시점과 배율 초기화" id="reset">100%</button><button id="plus" aria-label="확대">+</button></div>
  <button id="overlay" aria-pressed="false">처음과 겹치기</button>
  <button id="target" aria-pressed="true">표식</button>
 </div>
</div>
<div id="guide"></div>
<section id="panels" aria-label="재개방한 형상"></section>
<div id="legend">
 <span><i class="actual"></i>실측</span><span><i class="ideal"></i>기대 위치</span><span><i class="wrong"></i>불일치</span>
 <span id="before" hidden><i class="ghost"></i>최초 외곽</span>
 <span>길이 mm</span><span class="mouse">드래그로 동시 회전 · 휠로 확대 · 카드 선택으로 상세 비교</span>
</div>
<section id="inspection" aria-live="polite">
 <div class="head"><h2 id="selection"></h2><button id="more">선택한 기록</button></div>
 <div id="reason"></div><div id="metrics"></div>
</section>
<p class="note">입체는 표시용 삼각형으로 변환했습니다. 수치와 판정은 독립 검사 기록을 따릅니다. 구조 안전과 시공성은 검토하지 않았습니다.</p>
</main>
<dialog><div class="head"><h2 id="modalTitle"></h2><form method="dialog"><button>닫기</button></form></div><div id="modal"></div></dialog>
<script id="records" type="application/json">${rawRecords.replaceAll('<','\\u003c')}</script>
<!-- three.js | ${license} -->
<script>${bundle.outputFiles[0].text.replace(/<\/script/gi,'<\\/script')}</script>
</body></html>
`
await mkdir(output,{recursive:true})
await writeFile(join(output,'index.html'),header)
console.log('Offline review',Buffer.byteLength(header),'bytes',join(output,'index.html'))

function review(T) {
  'use strict'
  const $ = id => document.getElementById(id)
  const make = (name, label, css) => {
    const el = document.createElement(name)
    if (label!=null) el.textContent = label
    if (css) el.className = css
    return el
  }
  const warn = msg => { $('notice').hidden=false; $('notice').textContent=msg }
  const fmt = value => {
    if (value==null) return '—'
    if (typeof value==='boolean') return value?'예':'아니요'
    if (typeof value==='number') return value!==0&&Math.abs(value)<.0001?value.toExponential(3):value.toLocaleString('ko-KR',{maximumFractionDigits:5})
    if (Array.isArray(value)) return value.map(fmt).join(' · ')
    if (typeof value==='object') return JSON.stringify(value)
    return String(value)
  }
  const data=JSON.parse($('records').textContent)
  const pressed = (el,value) => el.setAttribute('aria-pressed',String(value))
  const active = (id,value) => $(id).querySelectorAll('[data-key]').forEach(el=>pressed(el,el.dataset.key===value))
  const bind = (id,handler) => $(id).querySelectorAll('[data-key]').forEach(el=>el.onclick=()=>handler(el.dataset.key))
  const clamp = (n,min,max) => Math.min(max,Math.max(min,n))
  const popup = (title,...children) => {
    $('modalTitle').textContent=title
    $('modal').replaceChildren(...children)
    document.querySelector('dialog').showModal()
  }
  const V = T.Vector3
  const poses = {iso:[.39,.29],front:[0,0],top:[0,Math.PI/2],side:[Math.PI/2,0]}
  const state={arm:'C',case:0,pose:'iso',az:poses.iso[0],el:poses.iso[1],zoom:1,pan:[0,0],target:true,overlay:false}
  const groups=[
    ['edge','mid'].map(id=>data.cases.find(c=>c.id===id)),
    ...data.cases.filter(c=>!['edge','mid'].includes(c.id)).map(c=>[c])
  ]
  const names={A:'정적 형상과 치수 표지',B:'숫자로 확정된 명령',C:'계산식이 있는 순차 명령',D:'고정 ID와 의존 순서를 가진 명령'}
  const seqs=[
    {id:'xy',ids:['start','x','xy'],name:'정순 편집'},
    {id:'yx',ids:['start','y','yx'],name:'역순 편집'},
    {id:'xy_back',ids:['xy','xy_y0','xy_back'],name:'정순 편집 후 복원'},
    {id:'yx_back',ids:['yx','yx_x0','yx_back'],name:'역순 편집 후 복원'}
  ]
  const meshOK = m=>!!(m?.v?.length && m?.f?.length)
  const verdict = r => r?.pass===true?'통과':r?.pass===false?'미통과':'미판정'
  const style = r => r?.pass===true?'pass':r?.pass===false?'fail':'none'
  const group = ()=>groups[state.case]
  const wall = c=>['edge','mid'].includes(c.id)
  const groupName = i=>i===0?'두 출입구의 위치':groups[i][0].title
  const tracks=()=> {
    const keys=new Set(group().flatMap(c=>c.steps.map(s=>s.id)))
    const result=seqs.filter(t=>t.ids.slice(1).some(id=>keys.has(id))).map(t=>({...t,ids:t.ids.filter(id=>keys.has(id))}))
    const extra=[...keys].filter(id=>id!=='start'&&!result.some(r=>r.ids.includes(id)))
    for(let i=0;i<extra.length;i+=2) result.push({id:extra[i],ids:['start',...extra.slice(i,i+2)],name:'추가 단계 '+(i/2+1)})
    return result.length?result:[{id:'start',ids:['start'],name:'최초'}]
  }
  const select = (el,options,value) => {
    el.replaceChildren(...options.map(({id,name})=>{const opt=make('option',name);opt.value=id;return opt}))
    el.value=value
  }
  let focus=0, cards=[], pending=false, renderer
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
      color:card.c.id==='mid'?0x547abd:0x2d8a86,flatShading:true,side:T.DoubleSide,
      roughness:.76,metalness:.1,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1
    }))
    s.add(sun,rim,sky,card.fill,body,wire(geo,card.c.id==='mid'?0x27396e:0x003142,.64))
    if (!wall(card.c) && card.row.pass===false){
      const alternative=Object.entries(card.step.runs).find(([,r])=>r.pass===true && meshOK(r.mesh))
      if(alternative){
        const geo=geometry(alternative[1].mesh)
        card.reference=wire(geo,0xbc2d16,.97,true)
        card.label=make('span','통과한 '+alternative[0]+'군의 실측 윤곽','ref')
        card.view.append(card.label)
        geo.dispose()
        s.add(card.reference)
      }
    }
    const before=card.c.steps.find(k=>k.id==='start')?.runs[state.arm]?.mesh
    if(card.step.id!=='start' && meshOK(before)){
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
  // Coordinates for the guide marks come from the measurements or the independent targets.
  // X runs along the measured wall, Y=0 is the front plane. The 3D body itself is never rebuilt here.
  function marks(g,card,w,h){
    const {row:r}=card
    if (!state.target || !wall(card.c) || !r.targets)return
    const at=(x,z)=>{
      const p=new V(x,0,z).project(camera)
      return [(p.x+1)*w/2,(1-p.y)*h/2]
    }
    for(let j=0;j<2;j++){
      const expected=r.targets[j], measured=r.centers?.[j]
      const width=r.goalWidths?.[j]
      const invalid=passageWrong(r,j)
      if (Number.isFinite(expected) && invalid && Number.isFinite(width)){
        g.fillStyle='#1179ec24';g.strokeStyle='#0750bc';g.lineWidth=2
        g.setLineDash([4,3])
        g.beginPath()
        g.moveTo(...at(expected-width/2,0))
        g.lineTo(...at(expected-width/2,2100))
        g.lineTo(...at(expected+width/2,2100))
        g.lineTo(...at(expected+width/2,0))
        g.closePath();g.fill()
        g.lineWidth=3.8;g.strokeStyle='#ffffffc0';g.stroke()
        g.lineWidth=2;g.strokeStyle='#0750bc';g.stroke()
        g.setLineDash([])
      }
      if(!Number.isFinite(measured))continue
      const pt=at(measured,1020)
      const color=passageWrong(r,j,'중심')?'#c23829':'#086f63'
      g.strokeStyle=color;g.lineWidth=1.6
      g.setLineDash([3,4])
      g.beginPath();g.moveTo(...at(measured,0));g.lineTo(...at(measured,2100));g.stroke()
      g.setLineDash([])
      g.beginPath();g.arc(pt[0],pt[1],4,0,2*Math.PI)
      g.fillStyle=color;g.fill();g.strokeStyle='white';g.stroke()
    }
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
      if(card.reference){
        card.reference.visible=state.target
        card.label.hidden=!state.target
      }
      card.fill.position.copy(eye)
      if(renderer.domElement.width!==W || renderer.domElement.height!==H)renderer.setSize(W,H,false)
      renderer.render(card.scene,camera)
      const out=card.canvas
      if(out.width!==W||out.height!==H){out.width=W;out.height=H}
      const g=out.getContext('2d')
      g.setTransform(1,0,0,1,0,0)
      g.clearRect(0,0,W,H)
      g.drawImage(renderer.domElement,0,0)
      g.scale(ratio,ratio)
      marks(g,card,w,h)
    }
    document.body.dataset.draw=String(1+Number(document.body.dataset.draw||0))
  }
  function passageWrong(row,index,field){
    const prefix=index===0?'왼쪽':'오른쪽'
    return (row.metrics||[]).some(m=>(field?m.label===prefix+' '+field:m.label===prefix+' 중심'||m.label===prefix+' 폭')&&m.ok===false)
  }
  function caption(card){
    const r=card.row
    const el=make('span',null,'caption')
    if(!r){el.textContent='실행 기록 없음';return el}
    if(wall(card.c)&&Array.isArray(r.targets)){
      const line=(label,xs,targets)=>{
        const strip=make('span',null,'measurement')
        const mismatch=[0,1].some(j=>passageWrong(r,j,label))
        strip.append(make('span',mismatch?label+' · 실측 / 기대':'실측 '+label))
        for(const j of [0,1]){
          const wrong=passageWrong(r,j,label)
          const entry=make('span',null,'numeric')
          entry.append(make('b',fmt(xs?.[j]),wrong?'bad':''))
          if(wrong)entry.append(make('span',' / '+fmt(targets?.[j]),'goal'))
          strip.append(entry)
        }
        el.append(strip)
      }
      line('중심',r.centers,r.targets)
      line('폭',r.widths,r.goalWidths)
    }else{
      const metric=r.metrics?.find(m=>m.ok===false)||r.metrics?.[0]
      if(!metric)el.append(make('span',r.reason||'실측 항목 없음','reason'))
      else {
        el.append(make('span',metric.label+(metric.unit?' ('+metric.unit+')':''),'short'))
        const summary=make('span',null,'compare')
        summary.append(make('span','기대 '+fmt(metric.target),'goal'),make('b','실측 '+fmt(metric.actual),metric.ok===false?'bad':''))
        el.append(summary)
      }
    }
    return el
  }
  function inspect(index){
    focus=index
    cards.forEach((c,i)=>pressed(c.node,i===index))
    const card=cards[index]
    const {row,step,c}=card
    $('selection').textContent=c.title+' · '+step.label+' · '+state.arm+'군'
    $('more').disabled=!row
    const box=$('reason')
    const items=row?.metrics||[]
    box.className=style(row)
    const count=items.filter(m=>m.ok===false).length
    box.replaceChildren(make('strong',verdict(row)),make('span',row?.reason||(!row?'실행 기록 없음':!count?'':'미달 항목 '+count+'개')))
    const el=$('metrics')
    el.replaceChildren()
    if(!items.length){
      el.append(make('p','저장된 실측값이 없습니다.'))
      return
    }
    const table=make('table')
    const heading=table.createTHead().insertRow()
    for(const h of ['검사 항목','기대값','실측값','차이','단위','판정'])heading.append(make('th',h))
    const body=table.createTBody()
    for(const m of [...items].sort((a,b)=>Number(a.ok)-Number(b.ok))){
      const tr=body.insertRow()
      const diff = Number.isFinite(m.actual)&&Number.isFinite(m.target)?m.actual-m.target:null
      const result=m.ok===true?'충족':m.ok===false?'미달':'미판정'
      tr.className=m.ok===false?'mismatch':''
      for(const field of [m.label,fmt(m.target),fmt(m.actual),(diff>0?'+':'')+fmt(diff),m.unit||'—',result]){
        tr.append(make('td',field))
      }
    }
    el.append(table)
  }
  function addCard(root,c,step,i){
    const row=step.runs[state.arm]
    const node=make('button',null,'card '+style(row))
    const bar=make('span',null,'bar')
    const view=make('span',null,'view')
    const canvas=make('canvas')
    const card={c,step,row,node,bar,view,canvas}
    const num=cards.length
    node.dataset.case=c.id
    node.dataset.step=step.id
    node.onclick=()=>inspect(num)
    node.setAttribute('aria-controls','inspection')
    bar.append(make('small',String(i+1).padStart(2,'0')),make('span',step.label,'stage'),make('strong',verdict(row),'verdict'))
    if(meshOK(row?.mesh)&&renderer)view.append(canvas)
    else view.append(make('span',!renderer?'WebGL 사용 불가':'표시할 형상 없음','missing'))
    node.append(bar,view,caption(card))
    cards.push(card)
    root.append(node)
    controls(card)
    sceneFor(card)
  }
  function display(){
    sizeWatch.disconnect()
    for(const card of cards)card.scene?.traverse(n=>{
      n.material?.dispose()
      n.geometry?.dispose()
    })
    cards=[]
    const panel=$('panels')
    panel.replaceChildren()
    panel.classList.toggle('long',group().length===1)
    const seq=tracks().find(t=>t.id===$('track').value)
    const corners=new V()
    bounds.makeEmpty()
    for(const c of group()){
      const steps=seq.ids.map(id=>c.steps.find(s=>s.id===id)).filter(Boolean)
      if(!steps.length)continue
      const row=make('section',null,c.id==='mid'?'row second':'row')
      const heading=make('div',null,'row-title')
      heading.append(make('h2',c.title),make('span',c.intent))
      const grid=make('div',null,'grid')
      grid.style.setProperty('--cols',String(steps.length))
      row.append(heading,grid)
      panel.append(row)
      steps.forEach((s,i)=>addCard(grid,c,s,i))
      // One coordinate frame for every viewport, arm and stage of this design.
      for(const s of c.steps)for(const r of Object.values(s.runs)){
        if(meshOK(r?.mesh))for(const v of r.mesh.v)bounds.expandByPoint(corners.fromArray(v))
      }
    }
    if(bounds.isEmpty()){bounds.min.set(-1,-1,-1);bounds.max.set(1,1,1)}
    bounds.getCenter(center)
    active('arms',state.arm)
    const guides={A:'치수 표지의 값과 기존 실체가 함께 달라졌는지 확인하세요.',
      B:'직접 연결한 수치만 바꿨을 때, 주변 형상도 관계를 유지했는지 확인하세요.',
      C:'입력과 수식을 저장하고, 앞에서 만든 결과를 이름으로 참조해 순서대로 재실행했습니다.',
      D:'C와 같은 입력과 수식을 저장하고, 각 참조의 의존 순서를 구해 재실행했습니다.'}
    $('guide').textContent=state.arm+' · '+names[state.arm]+'　'+guides[state.arm]
    inspect(Math.min(focus,cards.length-1))
    request()
  }
  function pick(i){
    state.case=i
    const wallPair=i===0
    $('choice').value=String(i)
    $('title').textContent=wallPair?'같은 두 출입구, 서로 다른 규칙':group()[0].title
    $('brief').textContent=wallPair?'벽 길이와 왼쪽 폭을 바꿨을 때 두 중심이 어떻게 달라지는지 비교하세요.':'저장 방식을 바꿔 같은 편집의 결과를 비교하고, 카드를 선택해 보존 조건까지 확인하세요.'
    const list=tracks().map(t=>{
      const steps=t.ids.slice(1).map(id=>group()[0].steps.find(s=>s.id===id)?.label).filter(Boolean)
      return {...t,name:t.name+(steps.length?' · '+steps.join(' → '):'')}
    })
    select($('track'),list,list[0].id)
    $('target').textContent=wallPair?'표식':'통과 형상과 대조'
    $('legend').classList.toggle('no-marks',!wallPair||!state.target)
    focus=list[0].ids.length-1
    reset()
    display()
  }
  $('more').onclick=()=>{
    const {row,c,step}=cards[focus]
    const {mesh,...record}=row
    const info={case:c.id,step:step.id,arm:state.arm,vertices:mesh?.v.length,triangles:mesh?.f.length,...record}
    popup('선택한 기록',make('p','표시 메시 배열은 제외했습니다. 차이의 부호는 실측값에서 기대값을 뺀 방향입니다.'),make('pre',JSON.stringify(info,null,2)))
  }
  $('help').onclick=()=>popup('화면 사용법',
    make('p','저장 방식 A~D와 진행 단계를 선택합니다. 정순과 역순의 마지막 편집, 되돌리기를 각각 비교할 수 있습니다. 세로가 좁은 화면에서는 아래로 스크롤하세요.'),
    make('p','카드를 누르면 아래에 독립 측정표가 표시됩니다. 불일치한 조건이 먼저 나옵니다. 차이는 실측값에서 기대값을 뺀 값입니다. 원자료의 숫자가 길면 선택한 기록에서 원래 정밀도로 확인하세요.'),
    make('p','벽의 점과 중심선은 측정된 출입구 위치입니다. 중심 또는 폭이 다르면 실측은 빨강, 원래 요구한 개구 범위는 파란 점선으로 표시합니다. 표식은 형상 뒤에서도 보입니다. 작은 상자는 변경하지 않아야 하는 보호 대상입니다.'),
    make('p','마우스로 드래그하면 모든 형상이 함께 회전합니다. Shift를 누르고 끌면 시점이 이동합니다. 휠이나 +, −로 확대·축소합니다. 키보드에서는 카드에 초점을 두고 방향키, +, −, 0을 사용하세요. 배율 버튼이나 0을 누르면 초기 시점으로 돌아옵니다.'),
    make('p','두 출입구 이외의 장면에서는 미달한 결과 위에 같은 단계에서 통과한 다른 방식의 실측 윤곽을 빨간색으로 표시합니다. 비교를 위한 참고선이며 기대값과 판정은 독립 검사 기준입니다. 대조할 형상이 없으면 표시하지 않습니다.'),
    make('p','이 화면은 저장된 기록의 읽기 전용 비교 화면입니다. 새 설계나 실행 명령을 만들지 않습니다.'))
  $('mode').textContent=data.demo?'화면 시험용 예시':'재개방 실측 · 오프라인'
  if(data.demo)warn('화면 시험용 예시 데이터입니다. CAD 실험 성적으로 집계하지 않습니다.')
  bind('pose',pose)
  bind('arms',arm=>{state.arm=arm;display()})
  $('plus').onclick=()=>zoom(1.2)
  $('minus').onclick=()=>zoom(1/1.2)
  $('reset').onclick=reset
  $('overlay').onclick=()=>{
    state.overlay=!state.overlay
    $('before').hidden=!state.overlay
    pressed($('overlay'),state.overlay)
    request()
  }
  $('target').onclick=()=>{
    state.target=!state.target
    $('legend').classList.toggle('no-marks',!state.target)
    pressed($('target'),state.target)
    request()
  }
  select($('choice'),groups.map((g,i)=>({id:i,name:groupName(i)})),0)
  $('choice').onchange=()=>pick(+$('choice').value)
  $('track').onchange=()=>{
    focus=tracks().find(t=>t.id===$('track').value).ids.length-1
    display()
  }
  pick(0)
}
