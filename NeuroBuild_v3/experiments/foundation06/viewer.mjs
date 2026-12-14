// Create a static review. Raw model text stays in the inert records block and is only
// rendered via textContent. Only the fixed, locally bundled renderer is allowed to run.
import {readFile, writeFile, mkdir} from 'node:fs/promises'
import {resolve, join, dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {build} from '../../frontend/node_modules/esbuild/lib/main.js'

const here=dirname(fileURLToPath(import.meta.url))
const root=resolve(here,'../..')
const source=resolve(process.argv[2]||join(root,'runtime/foundations/06/view.json'))
const raw=(await readFile(source,'utf8')).replace(/^\uFEFF/,'')
const data=JSON.parse(raw)
if(!Object.keys(data.rows).length)throw Error('No scored rows')
for(const [id,{v,f}] of Object.entries(data.meshes)){
  if(!v.length||!f.length||!v.every(p=>p.length===3&&p.every(Number.isFinite))||
    !f.every(t=>t.length===3&&t.every(i=>Number.isInteger(i)&&i>=0&&i<v.length)))
    throw Error('Invalid display triangles '+id)
}
for(const [id,r] of Object.entries(data.results))for(const s of Object.values(r.steps))
  if(s.mesh&&!Object.hasOwn(data.meshes,s.mesh))throw Error('Missing observation mesh '+id)
for(const box of [...Object.values(data.rows),...Object.values(data.prefix).flatMap(r=>[r.original,r.first,r.last])])
  if(box.result!=null && !Object.hasOwn(data.results,box.result))throw Error('Missing score '+box.result)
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
<title>설계 의도와 실제 형상 비교 · NeuroBuild 기초 연구 06</title>
<style>${styles}</style></head>
<body>
<header><div class="wrap deck">
 <div class="brand">
  <svg aria-hidden="true" viewBox="0 0 40 40" width="32" height="32">
   <path d="M2 11 20 2 38 11 20 20Z" fill="#88f1d5"/>
   <path d="M2 15 18 23V38L2 30Z" fill="#45bba4"/>
   <path d="M38 15 22 23V38L38 30Z" fill="#d3f8ea"/>
  </svg>NeuroBuild <span>기초 연구 06</span>
 </div>
 <nav id="mode" aria-label="검토 자료">
  <button data-key="pair">설계 쌍 비교</button>
  <button data-key="stats">성적과 비용</button>
  <button data-key="prior">연구 5 재검산</button>
 </nav>
 <div class="header-tools"><span id="source">오프라인 기록</span><button id="help">사용 안내</button></div>
</div></header>
<main class="wrap">
 <div role="alert" id="notice" hidden></div>
 <section id="study">
  <div id="design">
   <div class="topline">
    <h1>설계 의도와 실제 형상 비교</h1>
    <div class="controls">
     <label>설계 쌍<select id="pair"></select></label>
     <label>모델<select id="model"></select></label>
     <label>시드<select id="seed"></select></label>
    </div>
   </div>
   <div id="arms" role="group" aria-label="비교 조건"></div>
   <div id="context"></div>
  </div>
  <div id="past" hidden>
   <div class="topline">
    <h1>출력을 정의한 뒤 종료했다면</h1>
    <div class="controls">
     <label>연구 5 C군<select id="sample"></select></label>
     <label>시드<select id="oldSeed"></select></label>
    </div>
   </div>
   <div id="priorNote"></div>
  </div>
  <div class="toolbar">
   <label>편집 단계<select id="step"></select></label>
   <div id="pose" class="segments" role="group" aria-label="시점">
    <button data-key="iso">입체</button><button data-key="front">정면</button><button data-key="top">평면</button><button data-key="side">측면</button>
   </div>
   <div class="segments"><button id="minus" aria-label="축소">−</button><button id="reset" title="배율과 시점 초기화">100%</button><button id="plus" aria-label="확대">+</button></div>
   <button id="overlay" aria-pressed="false">처음과 겹치기</button>
   <span class="hint">같은 배율 · 드래그로 회전</span>
  </div>
  <section id="panels" aria-label="최초와 편집 후 형상"></section>
  <div class="tips"><span id="before" hidden>주황색 선은 같은 설계의 최초 형상입니다.</span><span>형상을 누르면 아래 실측표가 바뀝니다. 전체 판정은 화면 밖의 다른 단계도 포함합니다.</span></div>
  <section id="proof" class="paper">
   <div class="heading"><h2>판정 근거</h2><div id="intent" class="segments" role="group" aria-label="상세 검토 대상"></div></div>
   <div id="reason"></div>
   <div id="numbers"></div>
   <div id="details"></div>
  </section>
  <section id="responses" class="paper"></section>
  <section id="cohorts" class="paper" hidden></section>
 </section>
 <section id="stats" class="paper" hidden></section>
 <footer>FreeCAD 재개방 결과의 검토용 삼각형을 표시합니다. 치수는 별도 실측값입니다. 구조 안전·법규·시공 가능성은 검토하지 않았습니다.</footer>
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
  const poses={iso:[.39,.30],front:[0,0],top:[0,Math.PI/2],side:[Math.PI/2,0]}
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
    if(!renderer || !meshOK(card.mesh))return
    const s=card.scene=new T.Scene()
    const sun=new T.DirectionalLight(0xffefd6,2.1)
    sun.position.set(-4,-5,8)
    const rim=new T.DirectionalLight(0xd5eaff,1.25)
    rim.position.set(2,4,4)
    const sky=new T.HemisphereLight(0xf3ffff,0x9aafb9,1.7)
    sky.position.set(0,0,1)
    card.fill=new T.DirectionalLight(0xffffff,.54)
    const geo=geometry(card.mesh)
    const body=new T.Mesh(geo,new T.MeshStandardMaterial({
      color:card.start?0x678ca8:card.editColor,flatShading:true,side:T.DoubleSide,
      roughness:.76,metalness:.1,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1
    }))
    s.add(sun,rim,sky,card.fill,body,wire(geo,0x003142,.64))
    const before=card.beforeMesh
    if(!card.start && meshOK(before)){
      const original=geometry(before)
      card.before=wire(original,0xc65313,.8,true)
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
      if(w>220){
        g.setTransform(ratio,0,0,ratio,29,h-30)
        g.font='600 10px Segoe UI'
        g.textAlign='center'
        g.textBaseline='middle'
        for(const [i,color] of ['#ad472e','#107760','#496abe'].entries()){
          const dx=right.getComponent(i),dy=-up.getComponent(i)
          if(dx*dx+dy*dy<.08)continue
          g.beginPath()
          g.moveTo(0,0)
          g.lineTo(16*dx,16*dy)
          g.strokeStyle=color
          g.lineWidth=1.5
          g.stroke()
          g.fillStyle=color
          g.fillText('XYZ'[i],23*dx,23*dy)
        }
      }
    }
    document.body.dataset.draw=String(1+Number(document.body.dataset.draw||0))
  }

  const label={
    pass:'통과',transport:'모델 호출 실패',truncated:'생성 한도 잘림',budget:'예산 소진',
    syntax:'문법',types:'참조·자료형',output:'필수 출력',order:'앞선 정의 위반',
    range:'수치·자원 제한',guard:'유효 입력 오거부',cad:'입체 생성 실패',
    observer:'실측 실패',infrastructure:'실행 환경',initial:'최초 형상 미달',
    edit:'편집 형상 미달',invalid:'무효 편집',blocked:'이전 저장본 없음',
    rejected:'비교로 거부',wrong_guard:'거부 근거 불충분',accepted:'잘못 수락',
    missing:'출력 미완비',early:'조기 종료',ok:'충족'
  }
  const word=v=>{
    const [phase,stage]=String(v).split('_')
    if(stage&&['D','R','G','compose'].includes(phase))
      return ({D:'직접',R:'R',G:'G',compose:'결합'})[phase]+' · '+(label[stage]||stage)
    return label[v]||v||'미확인'
  }
  const cohorts={ready:'정상 제출',unfinished:'출력 완비 후 미종료',missing:'출력 미완비'}
  const stages={original:'연구 5 원기록',first:'첫 완비 직후',last:'마지막 채택 직후'}
  const groups={
    ref:['기준 설계','Codex가 작성한 기준 관계식과 공통 형상 명령입니다. 모델 응답은 쓰지 않았습니다.'],
    R:['R만 모델','모델의 관계식과 기준 형상 명령을 결합했습니다. 형상 계산에 넣을 치수는 연구자가 정했습니다.'],
    G:['G만 모델','기준 관계식과 모델의 형상 명령을 결합했습니다. 한 쌍은 같은 형상 응답을 공유합니다.'],
    RG:['R + G 모델','연구자가 중간 치수를 정했습니다. 모델이 관계식과 공통 형상 명령을 각각 작성했습니다.'],
    D:['원문 직접','모델이 한국어 원문과 원래 입력으로 작성했습니다. 중간 치수는 사후 실측 비교에만 씁니다.']
  }
  const names={
    lean:['기울어진 각기둥','윗면 변위 고정'],ratio:['기울어진 각기둥','높이에 비례한 변위'],
    flush:['받침과 판','왼쪽 끝 정렬'],center:['받침과 판','폭 중심 정렬'],
    edge:['두 출입구','양쪽 여백 고정'],mid:['두 출입구','중점과 간격 유지'],
    total:['두 부재의 수직 간격','전체 높이 고정'],clear:['두 부재의 수직 간격','하부 높이 비례'],
    radial:['중공 원기둥','반경 비례 두께'],axial:['중공 원기둥','높이 비례 두께'],
    orbit:['방향선 위의 기둥','일정 반경'],plane:['방향선 위의 기둥','기준면 교점']
  }
  const colors=[0x239486,0x7764c5,0x3269a7]
  const btn=(text,fn,css)=>{
    const b=make('button',text,css)
    b.onclick=fn
    return b
  }
  const note=text=>make('p',text,'note')
  const list=o=>Object.entries(o||{}).map(([key,val])=>key+' = '+fmt(val)).join('  ·  ')
  const metric=(v,u)=>v==null?'—':fmt(v)+(u?' '+u:'')
  const delta=(v,t)=>{
    if(!Number.isFinite(v)||!Number.isFinite(t))return '—'
    const d=v-t
    return (d>0?'+':'')+fmt(d)
  }
  const tab=(root,head,id)=>{
    const wrap=make('div',null,'scroll')
    const table=make('table')
    if(id)table.id=id
    const header=table.createTHead().insertRow()
    head.forEach(h=>header.append(make('th',h)))
    const body=table.createTBody()
    wrap.append(table)
    root.append(wrap)
    return (fields,css)=>{
      const tr=body.insertRow()
      if(css)tr.className=css
      for(const value of fields){
        const cell=tr.insertCell()
        if(value instanceof Node)cell.append(value)
        else cell.textContent=fmt(value)
      }
      return tr
    }
  }
  const tag=(value,ok)=>make('b',value,'tag '+(ok===true?'good':ok===false?'bad':'none'))
  const pre=(text,css)=>{
    const p=make('pre',text,css)
    p.tabIndex=0
    return p
  }
  const details=(root,title,open=false)=>{
    const box=make('details')
    box.open=open
    box.append(make('summary',title))
    root.append(box)
    return box
  }
  const result=r=>data.results[r?.result]
  const item=(r,id)=>result(r)?.steps[id]
  const hasMesh=s=>s?.mesh!=null && !!data.meshes[s.mesh]
  const status=(r,s)=>{
    if(r.at===null)return '시점 없음'
    if(!s || s.status==='blocked')return '미실행'
    if(s.metrics?.length)return s.ok?'충족':'미달'
    return hasMesh(s)||['observer','infrastructure'].includes(s.status)?'미측정':'미생성'
  }
  const full=r=>r.at===null?'시점 없음':r.success?'전체 통과':word(r.stage)
  const fits=rows=>rows.length===2 && rows.every(r=>r.success===true)
  const all=Object.entries(data.rows).map(([id,row])=>({...row,id}))
  const unique=values=>[...new Set(values)]
  const old=Object.entries(data.prefix).map(([id,row])=>({...row,id}))
  const order=Object.keys(names)
  const rank=k=>order.includes(k)?order.indexOf(k):Infinity
  const pairs=unique(all.map(r=>r.pair)).map(id=>{
    const rows=all.filter(r=>r.pair===id)
    const cases=unique(rows.map(r=>r.case)).sort((a,b)=>rank(a)-rank(b))
    const scope=rows[0].scope
    return {id,cases,rows,scope,name:(scope==='new'?'신규':'기존')+' · '+(names[cases[0]]?.[0]||id)}
  }).sort((a,b)=>rank(a.cases[0])-rank(b.cases[0]))
  const models=unique(all.map(r=>r.model)).sort((a,b)=>Number(b.includes('30b'))-Number(a.includes('30b')))
  const seeds=unique(all.map(r=>r.seed)).sort((a,b)=>a-b)
  const episode=(p,m,s,arm)=>p.cases.map(c=>p.rows.find(r=>r.model===m && r.seed===s && r.case===c && r.arm===arm))
  const oldCases=unique(old.map(o=>o.case))
  let mode='pair',arm='ref',group,columns,activeIndex=0,params,previous,scope='all'
  const viewPrior=()=>mode==='prior'
  const stepLabel=(s,p)=>{
    const map={start:'최초',x:'첫 변경',xy:'이어서 변경',xy_y0:'한 단계 원복',xy_back:'전체 원복',
      y:'반대 순서',yx:'이어서 변경',yx_x0:'한 단계 원복',yx_back:'전체 원복',
      extra_x:'추가 조합',extra:'추가 조합 후속',near:'유효 경계',narrow:'좁은 폭',
      wide:'추가 유효 경계',thin:'좁은 폭 경계',small:'첫 반경',other:'둘째 반경'}
    return (map[s]||s)+'  ·  '+list(p)
  }
  function describe(row,index){
    if(viewPrior())return Object.values(stages)[index]
    return names[row.case]?.[1]||row.case
  }
  function model(){
    return $('model').value
  }
  function lineFor(r,step){
    return r.series?.[step]
  }
  function caption(r,id,s){
    const cap=make('div',null,'caption')
    const v=lineFor(r,id)
    if(v && Object.keys(v.target||{}).length){
      for(const [k,t] of Object.entries(v.target)){
        const a=v.actual?.[k]
        const line=make('div')
        line.append(make('b',k),make('span','목표 '+fmt(t)),make('strong','실측 '+fmt(a)),
                    make('span','오차 '+delta(a,t),Number.isFinite(a)&&Math.abs(a-t)>.05?'wrong':''))
        cap.append(line)
      }
    }else{
      const m=s?.metrics?.find(x=>!x.ok)||s?.metrics?.[0]
      const text=m ? m.label+'　목표 '+metric(m.target,m.unit)+'　실측 '+metric(m.actual,m.unit):
        s?.reason||r.reason||full(r)
      const p=make('span',text,'ellipsis')
      p.title=text
      cap.append(p)
    }
    return cap
  }
  function panel(col,r,index,id){
    const start=id==='start',s=item(r,id)
    const node=make('button',null,'card')
    node.dataset.step=id
    node.title='판정 근거 보기'
    const bar=make('span',null,'bar')
    const name=status(r,s)
    bar.append(make('b',start?'최초':'편집 후'),make('span',list(params[id])),
               tag(name,s?.metrics?.length?s.ok:null))
    const view=make('span',null,'view')
    const card={node,view,index,start,editColor:colors[index],mesh:data.meshes[s?.mesh],
                beforeMesh:data.meshes[item(r,'start')?.mesh]}
    if(card.mesh && renderer){
      card.canvas=make('canvas')
      view.append(card.canvas)
    }else{
      const msg=make('span',null,'empty')
      const why=hasMesh(s)?'WebGL 사용 불가':name==='시점 없음'?'해당 시점 없음':
        name==='미실행'?'이 단계는 실행되지 않았습니다.':name==='미생성'?'유효한 형상이 생성되지 않았습니다.':
        name==='미측정'?'실측을 확인하지 못했습니다.':'표시용 메시 없음'
      msg.append(make('b','형상 표시 불가'),make('span',why))
      view.append(msg)
    }
    node.append(bar,view,caption(r,id,s))
    node.onclick=()=>inspect(index)
    col.append(node)
    cards.push(card)
    controls(card)
    sceneFor(card)
  }
  function display(){
    const id=$('step').value
    sizeWatch.disconnect()
    cards.forEach(c=>c.scene?.traverse(n=>{ n.geometry?.dispose();n.material?.dispose() }))
    cards=[]
    const root=$('panels')
    root.classList.toggle('triple',viewPrior())
    root.replaceChildren()
    $('intent').replaceChildren()
    columns.forEach((r,i)=>{
      const col=make('article',null,'column')
      const head=make('div',null,'column-title')
      col.dataset.id=r.id
      head.append(make('b',String(i+1).padStart(2,'0'),'number'),make('h2',describe(r,i)))
      if(viewPrior())head.append(make('span',i===0?'원판정':r.at==null?'—':fmt(r.at)+'명령','sub'))
      head.append(tag(full(r),r.at===null?null:r.success))
      col.append(head)
      for(const sid of ['start',id])panel(col,r,i,sid)
      root.append(col)
      const button=btn(describe(r,i),()=>inspect(i))
      button.dataset.key=i
      $('intent').append(button)
    })
    const p=new V()
    bounds.makeEmpty()
    for(const c of cards)for(const v of c.mesh?.v||[])bounds.expandByPoint(p.fromArray(v))
    if(bounds.isEmpty()){bounds.min.set(-1,-1,-1);bounds.max.set(1,1,1)}
    bounds.getCenter(center)
    $('overlay').disabled=!cards.some(c=>c.before)
    $('before').hidden=$('overlay').disabled||!state.overlay
    pressed($('overlay'),!$('before').hidden)
    inspect(activeIndex)
    request()
  }
  function showMode(name){
    mode=name
    active('mode',name)
    $('study').hidden=name==='stats'
    $('stats').hidden=name!=='stats'
    $('past').hidden=$('cohorts').hidden=!viewPrior()
    $('design').hidden=viewPrior()
    if(name==='stats')stats()
    else choose(true)
  }
  function choose(resetView=false){
    if(viewPrior()){
      previous=old.find(r=>r.case===$('sample').value && r.seed===+$('oldSeed').value)
      columns=Object.keys(stages).map(key=>({...previous[key],id:previous.id+'/'+key}))
      params=previous.params
      const tag=cohorts[previous.cohort]
      $('priorNote').textContent=tag+'  ·  채택 '+previous.accepted+'개  ·  '+
        (previous.shared?'첫 완비와 마지막 문서가 같아 실행을 공유했습니다. ':'')+
        '두 재검산은 가정 실험입니다. 원판정은 유지됩니다.'
      if(resetView)activeIndex=previous.first.at==null?2:1
    }else{
      group=pairs.find(g=>g.id===$('pair').value)
      const sample=a=>episode(group,model(),+$('seed').value,a)
      columns=sample(arm)
      params=Object.fromEntries(Object.entries(sample('ref')[0].series).map(([key,v])=>[key,v.p]))
      for(const key of Object.keys(groups)){
        const r=sample(key)
        const b=$('arms').querySelector('[data-key='+key+']')
        const hits=r.filter(v=>v.success).length
        b.replaceChildren(make('span',groups[key][0]),make('b',hits+'/2'))
        b.title='각 설계 전체 통과 '+hits+'건 / 2건'
      }
      active('arms',arm)
      const dims=columns[0].dimensions
      const defs=Object.entries(dims).map(([k,v])=>k+' · '+v).join('　')
      $('context').replaceChildren(make('p',groups[arm][1]),make('b',defs))
      if(resetView)activeIndex=0
    }
    const options=Object.entries(params).filter(([id])=>id!=='start').map(([id,v])=>[id,stepLabel(id,v)])
    const first=options.find(([id])=>{
      if(viewPrior())return id==='x'
      const [a,b]=columns.map(c=>c.series[id]?.target)
      return a&&b&&Object.keys(a).some(k=>Math.abs(a[k]-b[k])>.05)
    })||options[0]
    const id=resetView?first[0]:options.find(([key])=>key===$('step').value)?.[0]||first[0]
    select($('step'),options,id)
    if(resetView)reset()
    display()
  }

  function seriesTable(root,r){
    const box=make('section')
    box.append(make('h3','중간 치수와 실제 형상 · mm'))
    const flags=make('div',null,'flags')
    const direct=r.arm==='D',modelR=['R','RG'].includes(r.arm),modelG=['G','RG'].includes(r.arm)
    const classify=(title,ok)=>tag(title+' '+(ok==null?'미확인':ok?'충족':'미달'),ok)
    if(!direct){
      if(modelR)flags.append(r.r_error?tag('R 계산 전 중단',null):classify('모델 R 수치',r.r_ok))
      if(modelG)flags.append(!r.probe?.items?.length?tag('G 단독 실측 미실행',null):classify('모델 G 단독 변화',r.g_ok))
      box.append(flags)
      if(modelR&&r.r_error)box.append(note('R · '+r.r_error.join(' · ')))
      if(modelG&&r.g_error)box.append(note('G · '+r.g_error.join(' · ')))
    }
    const t=tab(box,['단계','치수','목표',...direct?[]:[(modelR?'모델':'기준')+' R 계산','계산 − 목표'],
        '실측','실측 − 목표'],'series')
    for(const sid of ['start',$('step').value]){
      const s=lineFor(r,sid)
      for(const k of Object.keys(r.dimensions)){
        const target=s?.target?.[k], a=s?.actual?.[k],v=s?.computed?.[k]
        const tr=t([sid==='start'?'최초':'편집 후',k,target,...direct?[]:[v,delta(v,target)],a,delta(a,target)])
        if(!direct&&Number.isFinite(v)&&Number.isFinite(target)&&Math.abs(v-target)>.05)
          tr.cells[4].className='wrong'
        if(Number.isFinite(a)&&Number.isFinite(target)&&Math.abs(a-target)>.05)
          tr.cells[tr.cells.length-1].className='wrong'
      }
    }
    if(modelG&&r.probe?.items?.length){
      const probe=details(box,'G 단독 변화 실측')
      probe.append(note('원래 입력을 고정하고 중간 치수만 바꾼 진단입니다. 위의 설계 적합도와 별도로 채점했습니다.'))
      const row=tab(probe,['시험','치수','목표','실측','실측 − 목표','실측 변화','시험 전체'])
      r.probe.items.forEach((p,i)=>{
        for(const [k,v] of Object.entries(p.target)){
          const a=p.actual?.[k]
          row([i?i:'최초',k,v,a,delta(a,v),p.delta?.[k],p.ok?'충족':a==null?'미측정':'미달'],p.ok?'':'mismatch')
        }
      })
    }
    root.append(box)
  }
  function measurements(root,r,sid){
    const s=item(r,sid)
    const box=make('section')
    const heading=make('h3',sid==='start'?'최초 실측':'편집 후 실측')
    heading.append(tag(status(r,s),s?.metrics?.length?s.ok:null))
    box.append(heading)
    if(s?.metrics?.length){
      const table=tab(box,['검사 항목','목표','실측','실측 − 목표','단위','판정'])
      for(const m of s.metrics.slice().sort((a,b)=>Number(a.ok)-Number(b.ok))) {
        table([m.label,m.target,m.actual,delta(m.actual,m.target),m.unit||'—',m.ok?'충족':'미달'],m.ok?'':'mismatch')
      }
    }else{
      box.append(note(s?.reason||r.reason||'실측 기록이 없습니다.'))
    }
    root.append(box)
  }
  function originalText(row){
    const sheet=$('responses')
    sheet.replaceChildren(make('h2','요청 원문과 작성 결과'))
    const input=viewPrior()?previous:row
    sheet.append(make('p',input.request,'prompt'))
    if(viewPrior()){
      const trail=previous.tail
      const commands=previous.commands
      sheet.append(note('완성되지 않은 응답과 거절된 명령은 채택 내역에 포함하지 않습니다.'))
      const accepted=details(sheet,'채택 순서와 두 재검산 시점')
      const line=tab(accepted,['순서','시점','채택한 명령'])
      commands.forEach((cmd,i)=>{
        const status=[previous.first.at===i+1?'첫 완비':'',previous.last.at===i+1?'마지막':''].filter(Boolean).join(' · ')
        line([i+1,status,make('code',JSON.stringify(cmd))])
      })
      const tail=details(sheet,'첫 완비 이후의 명령 '+trail.length+'개',true)
      if(trail.length){
        tail.append(note('이미 정의한 출력에 영향을 주는지와 해당 출력을 참조해 다른 값을 만드는지를 구분합니다.'))
        const tabulate=tab(tail,['순서','이름','연산','종류','기존 출력 사용','영향받는 출력','연결된 비교식'])
        for(const t of trail)tabulate([t.at,t.id,t.op,({n:'수치',s:'입체',w:'단면',b:'비교'})[t.kind],
            t.consumes_outputs?.join(', ')||'—',t.outputs.join(', ')||'—',t.guards.join(', ')||'—'])
      }else tail.append(note(previous.first.at==null?'첫 완비 시점이 없었습니다.':'첫 완비 이후 채택한 명령이 없습니다.'))
    }else{
      const direct=row.arm==='D'
      const r=['R','RG'].includes(row.arm)?'모델':'기준'
      const g=['G','RG'].includes(row.arm)?'모델':'기준'
      sheet.append(note('원래 입력　'+list(row.inputs)+'　 · 　최종 입체　'+row.outputs.join(', ')))
      if(!direct)sheet.append(make('h3',r+' R · 관계식'),pre(row.relation||'공개 답변 없음','relation'))
      sheet.append(make('h3',direct?'직접 작성 · 모델 F2':g+' G · 공통 형상 명령'),
        pre(row.geometry||'공개 답변 없음','geometry'))
      if(row.arm!=='ref'){
        const c=row.cost
        const fee=['호출 '+fmt(c.calls)+'회','입력 '+fmt(c.prompt)+' 토큰','출력 '+fmt(c.output)+' 토큰',
          '소요 '+fmt(c.seconds)+'초']
        sheet.append(note(fee.join('  ·  ')+(g==='모델'?'　G는 두 설계가 공유합니다. 이 표에는 한 문제 기준으로 G 비용을 전액 포함했습니다.':'')))
      }
    }
  }
  function inspect(index){
    activeIndex=index
    active('intent',String(index))
    for(const c of cards)pressed(c.node,c.index===index)
    const r=columns[index]
    const header=$('reason')
    const first=result(r)?.first
    const reason=(first?'첫 실패 '+(params[first]?stepLabel(first,params[first]):first)+' · ':'')+(r.reason||'')
    header.replaceChildren(tag(full(r),r.at===null?null:r.success),
      make('span',reason||(r.success?'모든 해당 검사 통과':'추가 사유 기록 없음')))
    const invalid=result(r)?.invalid||[]
    $('numbers').replaceChildren()
    if(!viewPrior())seriesTable($('numbers'),r)
    if(invalid.length){
      const box=details($('numbers'),'무효 편집　'+invalid.filter(v=>v.correct).length+' / '+invalid.length+'건 올바르게 거부',invalid.some(v=>!v.correct))
      const table=tab(box,['변경','거부 검사','판정이 뒤집힌 비교식','직전본 보존'])
      for(const b of invalid)table([list(b.edit),word(b.verdict),b.flips?.join(' · ')||'—',b.preserved],b.correct?'':'mismatch')
    }
    const tables=$('details')
    tables.replaceChildren()
    for(const id of ['start',$('step').value])measurements(tables,r,id)
    originalText(r)
  }
  function historySummary(){
    const box=$('cohorts')
    box.append(make('h2','연구 5 C군의 완료 시점별 재검산'),
      note('값은 같은 집단의 모든 시드 배정에 대한 건수입니다. 첫 완비는 필수 출력이 모두 입체로 정의된 첫 시점입니다. 마지막 채택은 완료 응답 직전 또는 중단 전의 마지막 유효 명령까지입니다.'))
    const line=tab(box,['집단','배정','판정 시점','시점 있음','입체 생성','최초 충족','모든 유효 편집','최종 통과','비교식 누락'],'recheck')
    for(const [id,title] of Object.entries(cohorts)){
      const rows=old.filter(r=>r.cohort===id)
      if(!rows.length)continue
      for(const [key,caption] of Object.entries(stages)){
        const count=k=>rows.filter(r=>r[key][k]).length
        const orig=key==='original'
        line([title,rows.length,caption,orig?'—':rows.filter(r=>r[key].at!=null).length,
          ...['cad','initial','valid','success'].map(count),orig?'—':
          rows.filter(r=>r.invalid_required&&r[key].at!=null&&!r[key].guards.length).length])
      }
    }
    box.append(note('비교식 누락은 거부 검사가 필요한 설계 중 해당 시점이 존재하고 비교식이 하나도 없는 건수입니다.'))
  }

  const count=(rows,fn)=>rows.filter(fn).length
  const fraction=(rows,fn)=>rows.length?count(rows,fn)+' / '+rows.length:'계산 불가'
  const total=(rows,k)=>rows.every(r=>Number.isFinite(r.cost?.[k]))?
    rows.reduce((n,r)=>n+r.cost[k],0):null
  function showEpisode(sample,key){
    $('model').value=sample.m
    $('pair').value=sample.p.id
    $('seed').value=String(sample.s)
    arm=key
    showMode('pair')
    window.scrollTo(0,0)
  }
  const exchangeLabels=['R만 교체','G만 교체','어느 한쪽 교체','둘 다 교체','별도 확인']
  function exchange(r){
    const entries=['R','G','RG','ref'].map(k=>r[k])
    if(!r.ref.success||entries.some(a=>a.success==null||a.environment||['observer','infrastructure','transport'].includes(a.stage)))return 4
    return r.G.success?(r.R.success?2:0):(r.R.success?1:3)
  }
  function stats(){
    const container=$('stats')
    container.replaceChildren()
    const head=make('div',null,'heading')
    const scopes=make('div',null,'segments')
    for(const [key,title] of Object.entries({all:'전체',old:'기존',new:'신규'})){
      const b=btn(title,()=>{scope=key;stats()})
      pressed(b,key===scope)
      scopes.append(b)
    }
    head.append(make('h1','같은 시드에서 두 의도 모두 통과했는가'),scopes)
    const pairsInScope=pairs.filter(p=>scope==='all'||p.scope===scope)
    const lookup=(p,m,s)=>Object.fromEntries(Object.keys(groups).map(k=>[k,episode(p,m,s,k)]))
    const exams=models.map(m=>{
      const samples=pairsInScope.flatMap(p=>seeds.map(s=>({m,p,s,...lookup(p,m,s)})))
      const singles=samples.flatMap(e=>e.p.cases.map((c,i)=>Object.fromEntries(Object.keys(groups).map(k=>[k,e[k][i]]))))
      return {m,samples,singles}
    })
    container.append(head,note('서로 다른 설계 '+pairsInScope.length+'쌍을 각각 '+seeds.length+'개 시드로 확인했습니다. 한 쌍의 G는 공유됩니다. 반복 시도는 독립적인 새 설계 수에 더하지 않습니다.'))
    const table=tab(container,['모델','조건','쌍 통과 / 배정','1회 이상 통과한 쌍','전 시드 통과한 쌍','설계별 통과','최초 통과','최초 통과 후 편집 미달'],'score')
    for(const {m,samples} of exams){
      for(const [arm,[label]] of Object.entries(groups)){
        const rows=samples.flatMap(s=>s[arm])
        const hits=pair=>count(samples,e=>e.p===pair&&fits(e[arm]))
        const tr=table([m,label,fraction(samples,e=>fits(e[arm])),fraction(pairsInScope,p=>hits(p)>0),
          fraction(pairsInScope,p=>hits(p)===seeds.length),fraction(rows,r=>r.success),fraction(rows,r=>r.initial),
          fraction(rows.filter(r=>r.initial),r=>!r.valid)])
        tr.dataset.model=m
        tr.dataset.arm=arm
      }
    }
    container.append(note('최초 통과 후 편집 미달은 최초 통과 중 유효 편집·복원 검사에서 통과하지 못한 건수입니다. 기준 설계 점수는 시험 점검용입니다.'))
    container.append(make('h2','R + G를 함께 쓴 설계가 실패했을 때'))
    const repair=tab(container,['모델','실패 / 배정',...exchangeLabels,'오류 상쇄 가능'])
    for(const {m,singles} of exams){
      const fails=singles.filter(r=>r.RG.success!==true)
      repair([m,fraction(singles,r=>!r.RG.success),...exchangeLabels.map((_,i)=>count(fails,r=>exchange(r)===i)),
        count(singles,r=>r.RG.success&&(!r.G.success||!r.R.success)&&exchange(r)!==4)])
    }
    container.append(note('기준식이나 기준 명령으로 교체한 진단입니다. 앞의 네 열은 서로 겹치지 않습니다. 기준 실패·실행 환경·실측 실패는 따로 봅니다. 결합만 성공했을 때는 오류 상쇄를 의심할 수 있지만 원인은 확정할 수 없습니다.'))
    container.append(make('h2','모델 호출 비용'))
    const cost=tab(container,['모델','구분','호출 수','입력 토큰','출력 토큰','누적 초','문제당 초'])
    for(const {m,samples} of exams){
      const R=samples.flatMap(e=>e.R), G=samples.map(e=>e.G[0]), D=samples.flatMap(e=>e.D)
      const fees=(title,rows,denom=rows.length)=>{
        const seconds=total(rows,'seconds')
        cost([m,title,total(rows,'calls'),total(rows,'prompt'),total(rows,'output'),seconds,
          seconds==null||!denom?'—':seconds/denom])
      }
      fees('관계식 R',R)
      fees('공통 명령 G · 쌍당',G)
      fees('원문 직접',D)
      fees('실제 합계',[...R,...G,...D],0)
      fees('R + G · 단독 요청 가정',samples.flatMap(e=>e.RG))
    }
    container.append(note('실제 합계는 각 쌍에서 G를 한 번만 세었습니다. 한 설계를 따로 요청하면 G를 온전히 부담합니다. 연구자 지원과 호출 수가 달라 단독 요청 비용과 성적을 한 요인의 효과로 해석할 수 없습니다.'))
    container.append(make('h2','설계 쌍별 결과 열기'),note('각 칸의 숫자는 그 시드에서 최종 통과한 설계 수입니다. 2 / 2일 때만 쌍이 통과합니다.'))
    const compare=tab(container,['설계','모델','시드',...Object.values(groups).map(x=>x[0])],'matrix')
    for(const {samples} of exams)for(const e of samples){
      const buttons=Object.keys(groups).map(k=>{
        const n=count(e[k],r=>r.success)
        return btn(n+' / 2',()=>showEpisode(e,k),n===2?'pass':n?'partial':'fail')
      })
      compare([e.p.name,e.m,e.s,...buttons])
    }
  }
  $('help').onclick=()=>popup('비교 화면 사용법',
    note('두 설계의 시작 형상과 같은 편집 뒤의 형상을 같은 축척으로 비교합니다. 색은 의도를 구별합니다. 초록과 주황 판정 표지는 각각 충족과 미달을 뜻합니다.'),
    note('조건 버튼의 분모 2는 같은 모델·시드의 두 의도입니다. 기준은 Codex가 작성한 시험 자료입니다. R은 치수 관계식, G는 입력을 형상에 연결하는 명령입니다.'),
    note('모델 답을 기준과 교차한 결과는 진단입니다. 원문 직접 작성에서만 모델이 중간 치수 지정 없이 전체 명령을 만듭니다. 모델의 자율 분해 능력은 별도 검증이 필요합니다.'),
    note('형상을 드래그하면 모두 함께 회전합니다. Shift와 드래그로 이동하고 휠로 확대합니다. 방향키, +, −, 0으로도 시점을 조작할 수 있습니다.'),
    note('미실행은 그 단계까지 도달하지 않은 경우입니다. 미생성은 유효한 입체를 얻지 못한 경우이고 미측정은 측정 기록을 신뢰할 수 없는 경우입니다. 빈칸에는 다른 형상을 넣지 않습니다.'))
  if(data.demo){
    warn('화면 검증용 예시입니다. 실제 실험 결과로 사용하지 않습니다.')
    $('source').textContent='화면 검증용 예시'
  }
  bind('mode',showMode)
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
  for(const k of Object.keys(groups)){
    const b=btn('',()=>{arm=k;choose()})
    b.dataset.key=k
    $('arms').append(b)
  }
  select($('pair'),pairs.map(p=>[p.id,p.name]),pairs[0].id)
  select($('model'),models.map(m=>[m,m]),models[0])
  select($('seed'),seeds.map(s=>[s,s]),seeds[0])
  $('pair').onchange=()=>choose(true)
  $('model').onchange=$('seed').onchange=()=>choose()
  $('step').onchange=()=>{state.pan=[0,0];display()}
  if(old.length){
    const first=old.find(o=>o.cohort==='unfinished'&&o.first.success&&!o.last.success)||
      old.find(o=>o.cohort==='unfinished'&&o.first.cad&&o.first.result!==o.last.result)||
      old.find(o=>o.cohort==='unfinished'&&o.first.cad)||old[0]
    select($('sample'),oldCases.map(c=>[c,old.find(x=>x.case===c).title]),first.case)
    select($('oldSeed'),unique(old.map(o=>o.seed)).sort((a,b)=>a-b).map(s=>[s,s]),first.seed)
    $('sample').onchange=()=>choose(true)
    $('oldSeed').onchange=()=>choose()
    historySummary()
  }else{
    $('mode').querySelector('[data-key=prior]').disabled=true
  }
  showMode('pair')
}
