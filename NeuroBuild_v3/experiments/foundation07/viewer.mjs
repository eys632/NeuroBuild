// Create a static review. Raw model text stays in the inert records block and is only
// rendered via textContent. Only the fixed, locally bundled renderer is allowed to run.
import {readFile, writeFile, mkdir} from 'node:fs/promises'
import {resolve, join, dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {build} from '../../frontend/node_modules/esbuild/lib/main.js'

const here=dirname(fileURLToPath(import.meta.url))
const root=resolve(here,'../..')
const source=resolve(process.argv[2]||join(root,'runtime/foundations/07/view.json'))
const raw=(await readFile(source,'utf8')).replace(/^\uFEFF/,'')
const data=JSON.parse(raw)

if(!Array.isArray(data.rows)||!data.rows.length)throw Error('Missing scored samples')
for(const [id,{v,f}] of Object.entries(data.meshes)){
  if(!v.length||!f.length||!v.every(p=>p.length===3&&p.every(Number.isFinite))||
    !f.every(t=>t.length===3&&t.every(i=>Number.isInteger(i)&&i>=0&&i<v.length)))
    throw Error('Invalid triangles '+id)
}
for(const row of data.rows){
  const synthetic=row.scope==='synthetic'
  if(row.cases.length!==2)throw Error('Missing paired intents')
  for(const k of synthetic?'ACD':'ABCD')for(const mode of synthetic?['G']:['G','RG']){
    const pair=row.arms[k]?.[mode]
    if(pair?.length!==2||pair.some(r=>typeof r.success!=='boolean'))
      throw Error('Incomplete result '+[row.pair,row.seed,k,mode])
    for(const r of pair)for(const s of Object.values(r.steps))
      if(s.mesh!=null&&!Object.hasOwn(data.meshes,s.mesh))throw Error('Missing observation mesh '+s.mesh)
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
<title>피드백별 설계 비교 · NeuroBuild 기초 연구 07</title>
<style>${styles}</style></head>
<body>
<header><div class="wrap deck">
  <div class="brand">
    <svg aria-hidden="true" viewBox="0 0 40 40" width="32" height="32">
      <path d="M2 11 20 2 38 11 20 20Z" fill="#88f1d5"/>
      <path d="M2 15 18 23V38L2 30Z" fill="#45bba4"/>
      <path d="M38 15 22 23V38L38 30Z" fill="#d3f8ea"/>
    </svg>NeuroBuild <span>기초 연구 07</span>
  </div>
  <nav id="mode" aria-label="화면">
    <button data-key="compare">설계 비교</button><button data-key="stats">전체 결과</button>
  </nav>
  <span id="source">27B · 오프라인 기록</span>
</div></header>
<main class="wrap">
  <div id="notice" role="alert" hidden></div>
  <div class="topline">
    <h1>피드백에 따른 설계 변화</h1>
    <div class="switch" id="basis" role="group" aria-label="관계식">
      <button data-key="RG">모델 R · 주 평가</button><button data-key="G">기준 R · 보조 평가</button>
    </div>
  </div>
  <section id="compare">
    <div class="selectors">
      <label>구분<select id="scope"></select></label>
      <label>설계 쌍<select id="pair"></select></label>
      <label>시드<select id="seed"></select></label>
      <div id="quick" aria-label="사례 모아보기"></div>
    </div>
    <article class="paper" id="context">
      <div class="row">
        <div id="intents" class="switch" role="group" aria-label="설계 의도"></div>
        <span id="shared"></span>
      </div>
      <details><summary id="brief"></summary><p id="request"></p><pre id="relation"></pre></details>
    </article>
    <div class="tools">
      <label>편집 단계<select id="step"></select></label>
      <div id="pose" class="switch" role="group" aria-label="시점">
        <button data-key="iso">입체</button><button data-key="front">정면</button>
        <button data-key="top">평면</button><button data-key="side">측면</button>
      </div>
      <div class="switch"><button id="minus" aria-label="축소">−</button><button id="reset" title="시점 초기화">100%</button><button id="plus" aria-label="확대">+</button></div>
      <button id="overlay" aria-pressed="false">편집 전 윤곽</button>
      <span class="hint">드래그로 함께 회전</span>
    </div>
    <div class="comparison">
      <article class="paper arm"><div class="row"><label>왼쪽 조건<select id="left"></select></label><div id="status0"></div></div><div id="card0"></div></article>
      <article class="paper arm"><div class="row"><label>오른쪽 조건<select id="right"></select></label><div id="status1"></div></div><div id="card1"></div></article>
    </div>
    <p class="explain"><span id="legend" hidden>주황색 윤곽은 같은 답의 편집 전 형상입니다. </span>회전과 배율은 양쪽에 함께 적용됩니다. 표시된 단계 외에도 모든 편집과 보존 조건을 확인한 판정입니다.</p>
    <section class="paper detail">
      <div class="row">
        <div id="tabs" class="switch" role="group" aria-label="실험 기록">
          <button data-key="feedback">피드백과 명령</button><button data-key="measured">실측표</button>
          <button data-key="history">편집과 거부</button>
        </div>
        <span id="transition"></span>
      </div>
      <div id="feedback"></div><div id="measured" hidden></div><div id="history" hidden></div>
    </section>
  </section>
  <section id="stats" class="paper" hidden></section>
  <footer>재개방한 FreeCAD 입체의 표시용 메시입니다. 치수는 별도 실측값입니다. 한 쌍은 같은 G를 공유하며 B·C·D는 모두 A에서 한 번씩 출발합니다.</footer>
</main>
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
      color:card.editColor,flatShading:true,side:T.DoubleSide,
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
    if(stage&&['D','R','G','join'].includes(phase))
      return ({D:'직접',R:'R',G:'G',join:'결합'})[phase]+' · '+(label[stage]||stage)
    return label[v]||v||'미확인'
  }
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
  const scopes={new:'신규',old:'기존',synthetic:'합성 대조'}
  const arms={A:'최초 답',B:'단순 재검토',C:'명령 검사',D:'실측 추가'}
  const action={original:'최초',keep:'원답 유지',replace:'전체 재작성',truncated:'생성 한도 잘림',
    transport:'전송 오류',missing:'미응답',identical:'동일 문서 재출력'}
  const steps={start:'최초',x:'첫 변경',xy:'이어서 변경',xy_y0:'한 단계 원복',xy_back:'전체 원복',
    y:'반대 순서',yx:'이어서 변경',yx_x0:'한 단계 원복',yx_back:'전체 원복',
    extra_x:'추가 조합',extra:'추가 조합 후속',near:'유효 경계',narrow:'좁은 폭',
    wide:'추가 유효 경계',thin:'좁은 폭 경계',small:'첫 반경',other:'둘째 반경'}
  const rows=data.rows,keys=Object.keys
  const groups=keys(scopes).filter(s=>rows.some(r=>r.scope===s))
  const results=(r,k)=>r.arms[k][r.scope==='synthetic'?'G':basis]
  const both=(r,k)=>results(r,k).every(s=>s.success)
  const ads=(r,k)=>results(r,k).filter(s=>s.success).length
  const methods=r=>r.scope==='synthetic'?['A','C','D']:['A','B','C','D']
  const title=c=>c.title||c.name
  const pairName=r=>r.pair+' · '+r.cases.map(title).join(' / ')
  const syn=r=>r.scope==='synthetic'
  const armName=k=>k+' · '+arms[k]
  const left=()=>$('left').value,rightArm=()=>$('right').value
  const chosen=()=>[left(),rightArm()]
  const variant=k=>results(row,k)[intent]
  const id=()=>$('step').value
  const changes={recovery:'회복',loss:'손실',miss:'미해결',stable:'통과 유지'}
  const change=(a,b)=>a?(b?'stable':'loss'):(b?'recovery':'miss')
  const color=v=>({stable:true,recovery:true,loss:false,miss:null})[v]
  const stages=()=>{
    const ids=new Map([['start',{}]])
    for(const k of methods(row))for(const [sid,s] of Object.entries(variant(k).steps)){
      if(!ids.has(sid)||!keys(ids.get(sid)).length)ids.set(sid,s.p||{})
    }
    return [...ids].map(([sid,p])=>[sid,(steps[sid]||sid)+(keys(p).length?' · '+list(p):'')])
  }
  const sections=['feedback','measured','history']
  let basis='RG',row,intent=0,tabName='feedback'
  const swap=(k,set)=>{
    if(left()===rightArm())$(k==='left'?'right':'left').value=set
    chooseStep(id())
  }
  const allRows=scope=>rows.filter(r=>r.scope===scope)
  const updateBasis=()=>{
    active('basis',basis)
    $('basis').children[0].disabled=!$('compare').hidden&&syn(row)
    if($('basis').children[0].disabled)active('basis','G')
  }
  const doBasis=k=>{
    basis=k
    updateBasis()
    if($('stats').hidden)loadRow(row,left(),rightArm(),intent,id())
    else scores()
  }
  function example(kind){
    const possible=[]
    for(const r of rows.filter(r=>!syn(r))){
      for(const [i,[a,b]] of [['A','D'],['C','D'],['A','C'],['B','C'],['A','B']].entries()){
        const aa=results(r,a),bb=results(r,b)
        const pairChange=change(both(r,a),both(r,b))
        for(const j of [0,1]){
          if(change(aa[j].success,bb[j].success)!==kind)continue
          const mesh=[aa[j],bb[j]].map(t=>Object.values(t.steps).some(s=>s.mesh))
          const rank=(pairChange===kind?20:0)+(r.scope==='new'?8:0)+
            (r.feedback?2:0)+5*mesh.filter(Boolean).length-i
          possible.push({r,a,b,j,rank})
        }
      }
    }
    return possible.sort((a,b)=>b.rank-a.rank)[0]
  }
  function openExample(item){
    const {r,a,b,j}=item
    loadRow(r,a,b,j)
  }
  function quick(){
    $('quick').replaceChildren()
    for(const kind of ['recovery','loss','miss']){
      const item=example(kind)
      const b=btn(changes[kind]+' 사례',()=>openExample(item))
      b.disabled=!item
      b.title=item?'본시험 · '+item.r.pair+' · '+item.a+' → '+item.b:'현재 평가 방식에서 해당 사례 없음'
      $('quick').append(b)
    }
  }
  function loadRow(next,l='A',r='D',j=0,sid){
    row=next
    intent=j
    $('scope').value=row.scope
    const family=allRows(row.scope)
    const pairIds=[...new Set(family.map(v=>v.pair))]
    select($('pair'),pairIds.map(k=>[k,pairName(family.find(v=>v.pair===k))]),row.pair)
    const same=family.filter(v=>v.pair===row.pair)
    select($('seed'),same.map((v,i)=>[rows.indexOf(v),String(v.seed)+(syn(v)?' · '+(i+1):'')]),rows.indexOf(row))
    const choices=methods(row).map(k=>[k,armName(k)+'   '+ads(row,k)+'/2'])
    select($('left'),choices,methods(row).includes(l)?l:'A')
    select($('right'),choices,methods(row).includes(r)&&r!==left()?r:left()==='D'?'C':'D')
    const choicesNow=chosen()
    $('left').onchange=()=>swap('left',choicesNow[0])
    $('right').onchange=()=>swap('right',choicesNow[1])
    const buttons=row.cases.map((v,i)=>{
      const b=btn((i+1)+'  '+title(v),()=>loadRow(row,left(),rightArm(),i,id()))
      pressed(b,intent===i)
      return b
    })
    $('intents').replaceChildren(...buttons)
    $('request').textContent=row.cases[j].request
    $('relation').textContent=(syn(row)||basis==='G')?'기준 R\n'+(row.cases[j].reference||'기준식 미표시'):
      '모델 R\n'+(row.cases[j].r||'공개 답변 없음')
    $('shared').textContent=syn(row)?'합성 대조 · 기준 R만 검사':
      row.feedback?'D에 별도 실측 전달':'실측 자료 없음 · C와 D 응답 공유'
    $('brief').textContent=Object.entries(row.dims).map(([d,v])=>d+' · '+v).join('　')+'　/　원문과 관계식'
    quick()
    updateBasis()
    reset()
    const entry=[variant(left()),variant(rightArm())]
    const options=stages()
    // Prefer an observable difference, but never substitute an unrelated shape.
    const score=s=>{
      const [a,b]=entry.map(t=>t.steps[s])
      const count=[a,b].filter(v=>v?.mesh).length
      return count*10+(a?.mesh&&b?.mesh&&a.mesh!==b.mesh?4:0)+
        (a&&b&&(a.status==='ok')!==(b.status==='ok')?2:0)+(s==='start'?0:1)
    }
    const fallback=options.map(([s])=>s).sort((x,y)=>score(y)-score(x))[0]
    select($('step'),options,options.some(([s])=>s===sid)?sid:fallback)
    display()
  }
  function chooseStep(sid){
    const l=left(),r=rightArm()
    $('left').onchange=()=>swap('left',l)
    $('right').onchange=()=>swap('right',r)
    $('step').value=sid
    display()
  }

  function getStep(r,sid=id()){return r.steps[sid]}
  function panel(k,index){
    const r=variant(k),s=getStep(r),initial=getStep(r,'start'),box=$('card'+index)
    $('status'+index).replaceChildren(tag(r.success?'설계 통과':word(r.stage),r.success))
    const view=make('div',null,'view')
    const card={node:view,view,start:id()==='start',mesh:data.meshes[s?.mesh],
      editColor:index?0x0c998d:0x57749b,beforeMesh:data.meshes[initial?.mesh]}
    view.tabIndex=0
    view.setAttribute('aria-label',armName(k)+' · 형상 보기 · 방향키 회전')
    if(card.mesh&&renderer){
      card.canvas=make('canvas')
      view.append(card.canvas)
    }else{
      const reason=card.mesh?'WebGL 사용 불가':!s||s.status==='blocked'?'단계 미실행':
        s.metrics?.length?'표시용 메시 없음':['observer','infrastructure'].includes(s.status)?'관측 실패':'입체 미생성'
      const msg=make('div',null,'empty')
      msg.append(make('b',reason),make('span',r.reason||word(s?.status||r.stage)))
      view.append(msg)
    }
    const info=make('div',null,'metadata')
    const status=s?.metrics?.length?(s.status==='ok'?'이 단계 충족':'이 단계 미달'):'실측 없음'
    const a=row.arms[k]
    info.append(make('span',(action[a.action]||a.action||'미확인')+
      (Number.isFinite(a.seconds)?' · '+a.seconds.toFixed(2)+'초':'')),tag(status,s?.metrics?.length?s.status==='ok':null))
    const caption=make('div',null,'caption')
    const records=s?.metrics||[]
    const comparison=variant(chosen()[1-index]).steps[id()]?.metrics||[]
    // If one card failed a check, keep the same quantity on the other side.
    const first=index?comparison:records,second=index?records:comparison
    const label=first.find(v=>!v.ok)?.label||second.find(v=>!v.ok)?.label||
      first.find(v=>v.unit==='mm'&&second.some(w=>w.label===v.label&&w.actual!==v.actual))?.label||
      first.find(v=>v.unit==='mm')?.label
    const m=records.find(v=>v.label===label)||records.find(v=>!v.ok)||records[0]
    if(m){
      caption.append(make('b',m.label),make('span','목표 '+metric(m.target,m.unit)),
        make('strong','실측 '+metric(m.actual,m.unit),m.ok?'':'wrong'))
    }else caption.append(make('span',r.reason||word(s?.status||r.stage)))
    box.replaceChildren(view,caption,info)
    cards.push(card)
    controls(card)
    sceneFor(card)
  }
  function display(){
    sizeWatch.disconnect()
    cards.forEach(c=>c.scene?.traverse(n=>{n.geometry?.dispose();n.material?.dispose()}))
    cards=[]
    chosen().forEach(panel)
    const p=new V()
    bounds.makeEmpty()
    for(const c of cards)for(const v of c.mesh?.v||[])bounds.expandByPoint(p.fromArray(v))
    if(bounds.isEmpty()){bounds.min.set(-1,-1,-1);bounds.max.set(1,1,1)}
    bounds.getCenter(center)
    $('overlay').disabled=!cards.some(c=>c.before)
    overlayLabel()
    const diff=change(variant(left()).success,variant(rightArm()).success)
    $('transition').replaceChildren(tag(left()+' → '+rightArm()+' · '+changes[diff],color(diff)))
    drawSection(tabName)
    request()
  }
  function overlayLabel(){
    $('legend').hidden=$('overlay').disabled||!state.overlay
    pressed($('overlay'),!$('legend').hidden)
  }
  function split(root,fn){
    const blocks=make('div',null,'comparison')
    for(const k of chosen()){
      const col=make('div',null,'analysis')
      col.append(make('h3',armName(k)))
      fn(col,k,variant(k))
      blocks.append(col)
    }
    root.append(blocks)
  }
  function observations(col,text){
    let values
    try{values=text.split('\n').map(v=>JSON.parse(v))}
    catch{col.append(pre(text,'probe'));return}
    if(!values.every(v=>v?.입력&&v.실측&&v.실측변화)){
      col.append(pre(text,'probe'));return
    }
    col.append(make('h4','독립 치수 시험 · mm'))
    const add=tab(col,['입력','실측','첫 행 대비 변화'])
    for(const v of values)add([list(v.입력),v.관측||list(v.실측),list(v.실측변화)])
    const info=make('details')
    info.append(make('summary','전달한 실측 원문과 관측 구간'),pre(text,'probe'))
    col.append(info)
  }
  function feedback(root){
    root.append(note('검토 조건마다 같은 최초 G를 받았습니다. 조건 옆 숫자는 두 설계 중 전체 검사를 통과한 수입니다. 시간은 해당 G 호출의 대기 시간입니다.'))
    const shared=make('details')
    shared.append(make('summary','공통 기하 요구와 최초 G'),make('p',row.common),
      pre(row.initial,'initial'))
    root.append(shared)
    split(root,(col,k,r)=>{
      const a=row.arms[k],raw=make('details')
      const diagnosis=k==='C'||k==='D'?row.diagnosis:''
      const probe=k==='D'?row.feedback:''
      if(!probe&&!diagnosis)col.append(make('h4','추가 피드백'))
      if(probe)observations(col,probe)
      if(diagnosis)col.append(make('h4','실행 전 명령 검사'),pre(diagnosis,'diagnosis'))
      if(!probe&&!diagnosis)col.append(note(k==='A'?'최초 답에는 수정 요청이 없습니다.':'별도 진단 없이 재검토를 요청했습니다.'))
      if(k==='D'&&!probe)col.append(note('추가 실측이 없어 C와 같은 답을 썼습니다.'))
      raw.append(make('summary','수신한 공개 응답'),pre(k==='A'?row.initial:a.reply,'reply'))
      col.append(raw)
    })
    split(root,(col,k,r)=>{
      const a=row.arms[k]
      col.append(make('h4','채택 명령 · '+(action[a.action]||a.action)),
        pre(a.text||'채택된 명령 없음','adopted'),
        note([word(r.stage),r.reason].filter(Boolean).join(' · ')))
    })
  }
  function measured(root){
    root.append(note('두 조건의 같은 단계에서 재개방한 입체를 사용합니다. 선택한 단계의 실측에서 각 답의 최초 실측을 빼 변화량을 구했습니다. 비교할 값이 없으면 —로 표시합니다.'))
    const [a,b]=chosen().map(variant)
    const series=[getStep(a),getStep(b),getStep(a,'start'),getStep(b,'start')]
    const values=series.map(v=>{
      const counts=new Map()
      return Object.fromEntries((v?.metrics||[]).map(m=>{
        const i=(counts.get(m.label)||0)+1
        counts.set(m.label,i)
        return [JSON.stringify([m.label,i]),m]
      }))
    })
    const labels=[...new Set(values.slice(0,2).flatMap(keys))]
    if(!labels.length){root.append(note('이 단계에서 실측한 값이 없습니다.'));return}
    const add=tab(root,['검사 항목','목표','단위',left()+' 실측',left()+' 변화량',rightArm()+' 실측',rightArm()+' 변화량'],'measurements')
    for(const code of labels){
      const [l,r,l0,r0]=values.map(g=>g[code])
      const value=l||r
      const observed=m=>m?tag(fmt(m.actual),m.ok):'—'
      const target=l&&r&&fmt(l.target)!==fmt(r.target)?fmt(l.target)+' / '+fmt(r.target):fmt(value.target)
      add([value.label,target,value.unit||'—',observed(l),delta(l?.actual,l0?.actual),
            observed(r),delta(r?.actual,r0?.actual)])
    }
  }
  function history(root){
    root.append(note('편집 단계를 누르면 두 조건에서 해당 단계의 형상으로 이동합니다.'))
    const add=tab(root,['단계와 입력',...chosen().map(armName)],'sequence')
    for(const [name,detail] of stages()){
      const values=chosen().map(k=>{
        const s=getStep(variant(k),name)
        return s?tag(word(s.status),s.status==='blocked'?null:s.status==='ok'):'미실행'
      })
      add([btn(detail,()=>{chooseStep(name);$('step').focus()}),...values],name===id()?'current':'')
    }
    split(root,(col,k,r)=>{
      col.append(make('h4','무효 입력 검사'))
      if(!r.bad?.length){col.append(note('해당 시험이 없거나 실행에 도달하지 못했습니다.'));return}
      const add=tab(col,['입력','판정'])
      for(const trial of r.bad)add([list(trial.edit),tag(trial.verdict==='blocked'?'미도달':word(trial.verdict),
        trial.verdict==='blocked'?null:trial.verdict==='rejected')])
    })
  }
  function drawSection(name){
    tabName=name
    active('tabs',name)
    for(const t of sections){
      $(t).hidden=t!==name
      $(t).replaceChildren()
    }
    ;({feedback,measured,history})[name]($(name))
  }
  function scores(){
    const main=$('stats')
    main.replaceChildren(note('쌍 통과는 같은 시드에서 두 의도가 모두 통과한 경우입니다. 시드별 반복과 서로 다른 설계 쌍을 구분합니다. 표에서 설계명을 누르면 해당 기록으로 이동합니다.'))
    for(const scope of groups){
      const selection=allRows(scope)
      const synthetic=scope==='synthetic'
      const m=methods(selection[0])
      main.append(make('h2',scopes[scope]+(synthetic?' · 기준 R 전용, 본시험에서 제외':basis==='RG'?' · 모델 R':' · 기준 R')))
      const add=tab(main,['조건','쌍 통과','개별 통과','실측 제공 표본에서 쌍 통과','A에서 회복','A에서 손실'])
      const obs=selection.filter(r=>r.feedback)
      const fraction=(n,d)=>d?n+' / '+d:'계산 불가'
      for(const k of m){
        const hits=arr=>fraction(arr.filter(r=>both(r,k)).length,arr.length)
        const successes=selection.reduce((n,r)=>n+ads(r,k),0)
        const diff=(a,b)=>selection.filter(r=>both(r,'A')===a&&both(r,k)===b).length
        const tr=add([armName(k),hits(selection),fraction(successes,selection.length*2),hits(obs),
          k!=='A'?diff(false,true):'—',k!=='A'?diff(true,false):'—'])
        tr.dataset.scope=scope
        tr.dataset.arm=k
      }
      const listing=tab(main,['설계 쌍','시드','실측 전달',...m.map(armName),'C → D'])
      for(const r of selection){
        const outcome=change(both(r,'C'),both(r,'D'))
        const show=()=>{nav('compare');loadRow(r,'C','D');scrollTo(0,0)}
        listing([btn(pairName(r),show),r.seed,r.feedback?'있음':'없음',
          ...m.map(k=>tag(ads(r,k)+'/2',both(r,k))),tag(changes[outcome],color(outcome))])
      }
    }
  }
  function nav(key){
    active('mode',key)
    $('stats').hidden=key!=='stats'
    $('compare').hidden=key!=='compare'
    updateBasis()
    if(key==='stats')scores()
    else request()
  }
  bind('mode',nav)
  bind('basis',doBasis)
  bind('tabs',drawSection)
  bind('pose',pose)
  $('overlay').onclick=()=>{state.overlay=!state.overlay;overlayLabel();request()}
  $('reset').onclick=reset
  $('plus').onclick=()=>zoom(1.2)
  $('minus').onclick=()=>zoom(1/1.2)
  $('scope').onchange=()=>loadRow(allRows($('scope').value)[0])
  $('pair').onchange=()=>loadRow(allRows(row.scope).find(v=>v.pair===$('pair').value),left(),rightArm())
  $('seed').onchange=()=>loadRow(rows[+$('seed').value],left(),rightArm(),intent)
  $('step').onchange=display
  select($('scope'),groups.map(k=>[k,scopes[k]]),groups[0])
  if(data.demo)warn('화면 검사용 합성 예시입니다. 실제 연구 결과에 포함하지 않습니다.')
  active('pose','iso')
  active('mode','compare')
  const first=example('recovery')||example('loss')||example('stable')||example('miss')
  if(first)openExample(first)
  else loadRow(rows[0])
}
