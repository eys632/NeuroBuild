// Create a static review. Raw model text stays in the inert records block and is only
// rendered via textContent. Only the fixed, locally bundled renderer is allowed to run.
import {readFile, writeFile, mkdir} from 'node:fs/promises'
import {resolve, join, dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {build} from '../../frontend/node_modules/esbuild/lib/main.js'

const here=dirname(fileURLToPath(import.meta.url))
const root=resolve(here,'../..')
const source=resolve(process.argv[2]||join(root,'runtime/foundations/08/view.json'))
const raw=(await readFile(source,'utf8')).replace(/^\uFEFF/,'')
const data=JSON.parse(raw)

if(!Array.isArray(data.rows)||!data.rows.length)throw Error('Missing scored samples')
for(const [id,{v,f}] of Object.entries(data.meshes)){
  if(!v.length||!f.length||!v.every(p=>p.length===3&&p.every(Number.isFinite))||
    !f.every(t=>t.length===3&&t.every(i=>Number.isInteger(i)&&i>=0&&i<v.length)))
    throw Error('Invalid triangles '+id)
}
for(const row of data.rows)for(const k of data.methods){
  const pair=row.arms[k]
  if(pair?.length!==2||pair.some(r=>typeof r.success!=='boolean'||r.arm!==k||
     r.key!==row.key||!data.relations[r.rid]||!data.geometry[r.gid]||(r.token&&!data.docs[r.token])))
    throw Error('Incomplete comparison '+[row.key,k])
}
for(const doc of Object.values(data.docs))for(const step of Object.values(doc.steps))
  if(step.mesh&&!Object.hasOwn(data.meshes,step.mesh))throw Error('Missing mesh '+step.mesh)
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
<title>설계 관계와 입체 비교 · NeuroBuild 기초 연구 08</title>
<style>${styles}</style></head>
<body>
<header><div class="wrap deck">
  <div class="brand">
    <svg aria-hidden="true" viewBox="0 0 40 40" width="32" height="32">
      <path d="M2 11 20 2 38 11 20 20Z" fill="#88f1d5"/>
      <path d="M2 15 18 23V38L2 30Z" fill="#45bba4"/>
      <path d="M38 15 22 23V38L38 30Z" fill="#d3f8ea"/>
    </svg>NeuroBuild <span>기초 연구 08</span>
  </div>
  <nav id="mode" aria-label="화면">
    <button data-key="compare">설계 비교</button><button data-key="stats">전체 결과</button>
  </nav>
  <span id="source">qwen3.5:27b　·　읽기 전용</span>
</div></header>
<main class="wrap">
  <div id="notice" role="alert" hidden></div>
  <div class="topline">
    <h1>설계 관계와 편집 결과</h1>
    <span id="headline"></span>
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
      <p id="request"></p>
      <details><summary id="brief"></summary><p id="common"></p></details>
    </article>
    <div class="tools">
      <button id="original">최초</button><label>편집 단계<select id="step"></select></label>
      <div id="pose" class="switch" role="group" aria-label="시점">
        <button data-key="iso">입체</button><button data-key="front">정면</button>
        <button data-key="top">평면</button><button data-key="side">측면</button>
      </div>
      <div class="switch"><button id="minus" aria-label="축소">−</button><button id="reset" title="시점 초기화">100%</button><button id="plus" aria-label="확대">+</button></div>
      <button id="overlay" aria-pressed="false">최초 윤곽</button>
      <span class="hint">드래그로 함께 회전</span>
    </div>
    <div class="comparison">
      <article class="paper arm"><div class="row"><label>왼쪽 조건<select id="left"></select></label><div id="status0"></div></div><div id="card0"></div></article>
      <article class="paper arm"><div class="row"><label>오른쪽 조건<select id="right"></select></label><div id="status1"></div></div><div id="card1"></div></article>
    </div>
    <p class="explain"><span id="legend" hidden>주황색 윤곽은 같은 답의 최초 형상입니다. </span>두 입체는 시점과 배율을 공유합니다. 위 판정은 설계 전체를, 아래 판정은 선택한 한 단계를 나타냅니다.</p>
    <section class="paper detail">
      <div class="row">
        <div id="tabs" class="switch" role="group" aria-label="실험 기록">
          <button data-key="flow">식과 명령</button><button data-key="measured">실측표</button>
          <button data-key="history">편집과 거부</button>
        </div>
        <span id="transition"></span>
      </div>
      <div id="flow"></div><div id="measured" hidden></div><div id="history" hidden></div>
    </section>
  </section>
  <section id="stats" class="paper" hidden></section>
  <footer>재개방한 FreeCAD 입체의 표시용 메시입니다. 치수는 별도 실측값입니다. 한 쌍의 두 의도는 같은 G를 공유합니다. 별표(*)는 연구자가 작성한 기준입니다.<br><span id="fingerprint"></span></footer>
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
      if(!w||!h||!card.mesh)continue
      if(!card.scene)sceneFor(card)
      if(!card.scene)continue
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
    expansion:'명령 확장 한도',range:'수치·자원 제한',guard:'유효 입력 오거부',cad:'입체 생성 실패',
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
  const scopes={'8':'신규 · 연구 8','7':'기존 · 연구 7','6':'기존 · 연구 6'}
  const labels={'R0':'직접식','R1':'등식','R*':'기준식','G0':'기존 F2','G1':'산식','G2':'산식·중첩','G*':'기준 형상'}
  const steps={start:'최초',x:'첫 변경',xy:'이어서 변경',xy_y0:'한 단계 원복',xy_back:'전체 원복',
    y:'반대 순서',yx:'이어서 변경',yx_x0:'한 단계 원복',yx_back:'전체 원복',
    extra_x:'추가 조합',extra:'추가 조합 후속',near:'유효 경계',narrow:'좁은 폭',
    wide:'추가 유효 경계',thin:'좁은 폭 경계',small:'첫 반경',other:'둘째 반경'}
  const rows=data.rows,keys=Object.keys
  const groups=keys(scopes).reverse().filter(s=>rows.some(r=>r.scope===s))
  const methods=data.methods
  const A='R0G0',B=data.retro?'R0G2':'R1G2'
  const results=(r,k)=>r.arms[k]
  const docs=v=>data.docs[v.token]
  const stagesOf=v=>docs(v)?.steps||{}
  const rel=v=>data.relations[v.rid]
  const geo=v=>data.geometry[v.gid]
  const both=(r,k)=>results(r,k).every(s=>s.success)
  const ads=(r,k)=>results(r,k).filter(s=>s.success).length
  const title=c=>c.title||c.name
  const pairName=r=>r.pair+' · '+r.cases.map(title).join(' / ')
  const armName=k=>k+'　'+labels[k.slice(0,2)]+' × '+labels[k.slice(2)]
  const left=()=>$('left').value,rightArm=()=>$('right').value
  const chosen=()=>[left(),rightArm()]
  const variant=k=>results(row,k)[intent]
  const id=()=>$('step').value
  const changes={recovery:'회복',loss:'손실',miss:'미해결',stable:'통과 유지'}
  const change=(a,b)=>a?(b?'stable':'loss'):(b?'recovery':'miss')
  const color=v=>({stable:true,recovery:true,loss:false,miss:null})[v]
  const stages=()=>Object.entries(rel(variant(A)).states).map(([name,v])=>[
    name,(v.valid?steps[name]||name:'무효 '+(Number(name.slice(3))+1))+' · '+list(v.p)])
  const sections=['flow','measured','history']
  let row,intent=0,tabName='flow'
  const allRows=scope=>rows.filter(r=>r.scope===scope)
  function example(kind){
    const possible=[]
    const diffs=data.retro?[[A,B]]:[[A,B],[A,'R0G1'],['R0G1','R0G2'],['R0G2',B],
      [A,'R1G0'],['R1G0','R1G1'],['R1G1',B],['R0G1','R1G1']]
    for(const r of rows)for(const [i,[a,b]] of diffs.entries()){
      const pairChange=change(both(r,a),both(r,b))
      for(const j of [0,1]){
        const aa=results(r,a)[j],bb=results(r,b)[j]
        if(change(aa.success,bb.success)!==kind)continue
        const mesh=[aa,bb].map(t=>stagesOf(t).start?.mesh)
        const rank=(r.scope==='8'?500:0)+(i===0?95:0)+(pairChange===kind?40:0)+
          35*mesh.filter(Boolean).length+(mesh[0]&&mesh[1]&&mesh[0]!==mesh[1]?12:0)-i
        possible.push({r,a,b,j,rank})
      }
    }
    return possible.sort((a,b)=>b.rank-a.rank)[0]
  }
  function openExample(item){
    const {r,a,b,j}=item
    loadRow(r,a,b,j)
  }
  function quick(){
    for(const kind of ['recovery','loss','miss']){
      const item=example(kind)
      const b=btn(changes[kind]+' 사례',()=>openExample(item))
      b.disabled=!item
      b.title=item?scopes[item.r.scope]+' · '+item.r.key+' · '+item.a+' → '+item.b:'이 비교에서 해당 사례 없음'
      $('quick').append(b)
    }
  }
  function loadRow(next,l=A,r=B,j=0,sid){
    row=next
    intent=j
    $('scope').value=row.scope
    const family=allRows(row.scope)
    const pairIds=[...new Set(family.map(v=>v.pair))]
    select($('pair'),pairIds.map(k=>[k,pairName(family.find(v=>v.pair===k))]),row.pair)
    const same=family.filter(v=>v.pair===row.pair)
    select($('seed'),same.map(v=>[rows.indexOf(v),String(v.seed)]),rows.indexOf(row))
    const choices=methods.map(k=>[k,armName(k)+'　'+ads(row,k)+'/2'])
    select($('left'),choices,l)
    select($('right'),choices,r)
    const buttons=row.cases.map((v,i)=>{
      const b=btn((i+1)+'  '+title(v),()=>loadRow(row,left(),rightArm(),i,id()))
      pressed(b,intent===i)
      return b
    })
    $('intents').replaceChildren(...buttons)
    $('request').textContent=row.cases[j].request.split('\n')[0]
    $('common').textContent='사용자 요청 전체\n'+row.cases[j].request+'\n\n공통 형상 요청\n'+row.common+
      '\n\n최초 입력　'+list(rel(variant(A)).states.start.p)
    $('brief').textContent=list(row.dims)+'　/　원문 전체와 공통 요구'
    reset()
    const entry=[variant(l),variant(r)]
    const options=stages()
    const score=s=>{
      const [a,b]=entry.map(t=>getStep(t,s))
      const count=[a,b].filter(v=>v?.mesh).length
      return count*10+(a?.mesh&&b?.mesh&&a.mesh!==b.mesh?4:0)+
        (a&&b&&(a.status==='ok')!==(b.status==='ok')?2:0)+(s==='start'?0:1)
    }
    const fallback=options.map(([s])=>s).filter(s=>!s.startsWith('bad')).sort((x,y)=>score(y)-score(x))[0]
    select($('step'),options,options.some(([s])=>s===sid)?sid:fallback)
    display()
  }
  function chooseStep(sid){
    $('step').value=sid
    display()
  }
  const getStep=(r,sid=id())=>stagesOf(r)[sid]
  const trial=s=>s?.verdict
  const statusTag=s=>{
    if(!s||s.status==='blocked')return tag('미도달',null)
    if(trial(s))return tag(word(s.verdict),s.correct)
    return tag(s.status==='ok'?'단계 충족':word(s.status),s.status==='ok')
  }
  function panel(k,index){
    const r=variant(k),s=getStep(r),initial=getStep(r,'start'),box=$('card'+index)
    $('status'+index).replaceChildren(tag(r.success?'설계 통과':word(r.stage),r.success))
    const view=make('div',null,'view')
    const card={node:view,view,start:id()==='start',mesh:data.meshes[s?.mesh],
      editColor:index?0x0c998d:0x57749b,beforeMesh:data.meshes[initial?.mesh]}
    view.tabIndex=0
    view.setAttribute('aria-label',armName(k)+' · 형상 보기 · 방향키 회전')
    if(card.mesh&&renderer){
      view.dataset.mesh=s.mesh
      card.canvas=make('canvas')
      view.append(card.canvas)
    }else{
      const reason=card.mesh?'WebGL 사용 불가':!s?'결합 전 차단':s.status==='blocked'?'단계 미실행':trial(s)?word(s.verdict):
        s.metrics?.length?'표시용 메시 없음':['observer','infrastructure'].includes(s.status)?'관측 실패':'입체 미생성'
      const msg=make('div',null,'empty')
      msg.append(make('b',reason),make('span',s?.reason||r.reason||word(s?.status||r.stage)))
      view.append(msg)
    }
    const info=make('div',null,'metadata')
    const expr=rel(r).states[id()]
    const msg=expr.actual?'계산　'+list(expr.actual):'계산값 없음'
    info.append(make('span',msg),statusTag(s))
    const caption=make('div',null,'caption')
    const records=s?.metrics||[]
    const comparison=getStep(variant(chosen()[1-index]))?.metrics||[]
    // If one card failed a check, keep the same quantity on the other side.
    const first=index?comparison:records,second=index?records:comparison
    const available=first.length?first:second
    const prior=getStep(variant(chosen()[first.length?0:1]),'start')?.metrics||[]
    const real=v=>v.unit==='mm'&&!v.label.includes('오차')&&Number.isFinite(v.actual)
    const differs=(m,arr)=>arr.some(v=>v.label===m.label&&Math.abs(v.actual-m.actual)>.0001)
    const label=first.find(v=>!v.ok)?.label||second.find(v=>!v.ok)?.label||
      first.find(v=>real(v)&&differs(v,second))?.label||
      available.find(v=>real(v)&&differs(v,prior))?.label||available.find(real)?.label||
      available.find(v=>v.unit==='mm')?.label
    const m=records.find(v=>v.label===label)||records.find(v=>!v.ok)||records[0]
    if(m){
      const before=initial?.metrics.find(v=>v.label===m.label)
      caption.append(make('b',m.label),make('span','목표 '+metric(m.target,m.unit)))
      if(before&&!card.start)caption.append(make('span','최초 '+metric(before.actual,before.unit)))
      caption.append(make('strong','실측 '+metric(m.actual,m.unit),m.ok?'':'wrong'))
    }else caption.append(make('span',s?.reason||r.reason||word(s?.status||r.stage)))
    box.replaceChildren(view,caption,info)
    cards.push(card)
    controls(card)
  }
  function display(){
    sizeWatch.disconnect()
    cards.forEach(c=>c.scene?.traverse(n=>{n.geometry?.dispose();n.material?.dispose()}))
    cards=[]
    chosen().forEach(panel)
    const p=new V()
    bounds.makeEmpty()
    for(const c of cards)if(c.mesh)for(const m of [c.mesh,c.beforeMesh])for(const v of m?.v||[])bounds.expandByPoint(p.fromArray(v))
    if(bounds.isEmpty()){bounds.min.set(-1,-1,-1);bounds.max.set(1,1,1)}
    bounds.getCenter(center)
    $('overlay').disabled=!cards.some(c=>c.mesh&&c.beforeMesh&&!c.start)
    $('original').disabled=id()==='start'
    $('shared').textContent='두 의도 중 통과 수　'+chosen().map(k=>k+' '+ads(row,k)+'/2').join('　→　')
    overlayLabel()
    const diff=change(variant(left()).success,variant(rightArm()).success)
    $('transition').replaceChildren(tag(left()+' → '+rightArm()+' · 개별 '+changes[diff],color(diff)))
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
  function fold(root,title,text,css){
    const group=make('details')
    group.append(make('summary',title),pre(text,css))
    root.append(group)
  }
  const pretty=v=>JSON.stringify(v,null,2)
  const cost=id=>{
    const q=data.calls[id]
    if(id.includes('*'))return '기준 데이터'
    return q.prompt+' / '+q.output+' 토큰 · '+q.seconds.toFixed(2)+'초'+(data.retro?' · 당시 호출':'')
  }
  function flow(root){
    root.append(note('R은 의도별 관계, G는 두 의도가 함께 쓰는 형상입니다. 별표(*)는 연구자 기준입니다. 각 호출의 입력 / 생성 토큰과 대기 시간을 표시합니다.'))
    split(root,(col,k,v)=>{
      const x=rel(v), y=geo(v), a=x.states[id()], g=y.trace
      const eq=data.calls[v.rid], cmd=data.calls[v.gid]
      const relationMode={direct:'직접 정리',coupled:'연립 관계',implicit:'이항 필요'}
      col.append(make('div',null,'line'))
      const status=col.lastElementChild
      status.append(tag(v.initial?'최초 충족':'최초 미충족',v.initial),
        tag(v.valid?'유효 편집 충족':'유효 편집 미충족',v.valid),tag(word(v.stage),v.success))
      if(!v.success)col.append(make('p',v.reason||word(v.stage),'failure'))
      col.append(make('h4','R · '+cost(v.rid)),pre(v.rid.includes('*')?pretty(x.trees):eq.text||'응답 없음','rtext'))
      if(x.trace.kind)col.append(note(relationMode[x.trace.kind]+' · 양변 미지수 '+fmt(x.trace.both_sides)))
      if(x.stage!=='ok')col.append(make('p',word(x.stage)+' · '+x.reason,'failure'))
      const measure=tab(col,['중간 치수','목표','계산','오차'])
      for(const d of keys(row.dims)){
        const actual=a.actual?.[d],target=a.target?.[d]
        measure([d,target,tag(fmt(actual),a.valid?actual!=null&&Math.abs(actual-target)<=.05:null),delta(actual,target)])
      }
      if(!a.valid)col.append(note('무효 입력은 거부 여부를 평가합니다.'))
      if(a.error)col.append(note(a.error))
      fold(col,'계산식과 등식 대입 검사',pretty({trees:x.trees,check:a.check,trace:x.trace}),'diagnosis')
      col.append(make('h4','G · '+cost(v.gid)))
      if(y.stage!=='ok')col.append(make('p',word(y.stage)+' · '+y.reason,'failure'))
      col.append(note((g.source_commands??'—')+'개 명령 · 산식 '+g.inline+' · 중첩 '+g.nested+' · 변환 후 '+
        (g.expanded?g.commands+'개':'중단')))
      fold(col,v.gid.includes('*')?'기준 G 명령':'모델 G 원문',v.gid.includes('*')?pretty(y.rows):cmd.text||'응답 없음','gtext')
      fold(col,'인수 위치와 임시 이름 추적',pretty(g),'diagnosis')
      if(y.probe){
        const trials=data.sensors[y.probe]
        const probe=make('details')
        probe.append(make('summary','G 독립 치수 시험　'+trials.filter(v=>v.ok).length+' / '+trials.length))
        const add=tab(probe,['입력','실측','반응'])
        for(const x of trials)add([list(x.target),list(x.actual)||'—',tag(x.ok?'충족':x.status==='ok'?'미달':word(x.status),x.ok)])
        col.append(probe)
      }
      if(v.token){
        fold(col,'결합한 F2 · '+v.join.commands+'개 명령 · '+v.join.bytes+' B',docs(v).f2,'f2')
      }else col.append(note('결합 문서 없음 · '+Object.entries(v.errors).map(([k,t])=>k+' '+t.join(' ')).join(' / ')))
      fold(col,'자료 식별자와 치수 연결',pretty({R:x.body,G:y.body,document:v.token,mesh:getStep(v)?.mesh,join:v.join}),'diagnosis')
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
    root.append(note('단계 이름을 눌러 해당 입력으로 이동합니다. 무효 입력의 입체는 잘못 수락한 기록입니다.'))
    const add=tab(root,['단계와 입력',...chosen().map(armName)],'sequence')
    for(const [name,detail] of stages()){
      add([btn(detail,()=>{chooseStep(name);$('step').focus()}),...chosen().map(k=>statusTag(getStep(variant(k),name)))],name===id()?'current':'')
    }
    split(root,(col,k,v)=>{
      const state=getStep(v)
      col.append(make('h4','선택한 단계 · 직전 파일 보존 '+fmt(state?.preserved)))
      if(!state){col.append(note('이 단계에 도달하지 못했습니다.'));return}
      col.append(note(state.reason||word(state.status)))
      if(keys(state.flags||{}).length){
        const add=tab(col,['비교','왼쪽','연산','오른쪽','결과'])
        for(const [key,f] of Object.entries(state.flags))add([key,f.left,f.op,f.right,tag(fmt(f.ok),f.ok)])
      }else col.append(note('실행한 명시적 비교가 없습니다.'))
      if(state.flips)col.append(note('유효 경계에서 뒤집힌 비교　'+(state.flips.join(' · ')||'없음')))
      if(state.objects)fold(col,'재개방한 입체와 보호 객체',pretty(state.objects),'diagnosis')
    })
  }
  function drawSection(name){
    tabName=name
    active('tabs',name)
    for(const t of sections){
      $(t).hidden=t!==name
      $(t).replaceChildren()
    }
    ;({flow,measured,history})[name]($(name))
  }
  const fraction=(n,d)=>d?n+' / '+d:'계산 불가'
  const hits=(s,k)=>fraction(s.filter(r=>both(r,k)).length,s.length)
  function scores(){
    const main=$('stats')
    main.replaceChildren(note('같은 시드의 두 의도 모두 끝까지 충족해야 한 쌍을 통과합니다. 회복과 손실은 '+A+' 기준의 쌍 수입니다. 별표(*)는 기준 결합을 통한 보조 검사입니다.'))
    const show=(r,k)=>{nav('compare');loadRow(r,A,k);scrollTo(0,0)}
    for(const scope of groups){
      const selection=allRows(scope)
      main.append(make('h2',scopes[scope]+' · 서로 다른 6쌍 × 3시드'))
      const add=tab(main,['조건','쌍 통과','개별 통과','성공한 문제 종류','세 시드 모두','회복','손실'])
      for(const k of methods){
        const counts=[...new Set(selection.map(r=>r.pair))].map(p=>selection.filter(r=>r.pair===p&&both(r,k)).length)
        const singles=selection.reduce((n,r)=>n+ads(r,k),0)
        const diff=(a,b)=>selection.filter(r=>both(r,A)===a&&both(r,k)===b).length
        const tr=add([armName(k),hits(selection,k),fraction(singles,selection.length*2),
          counts.filter(Boolean).length,counts.filter(n=>n===3).length,
          k!==A?diff(false,true):'—',k!==A?diff(true,false):'—'],k===A||k===B?'current':'')
        tr.dataset.scope=scope
        tr.dataset.arm=k
      }
      main.append(note('아래 숫자는 개별 통과 수입니다. 숫자를 누르면 해당 조건을 직접 확인할 수 있습니다.'))
      const listing=tab(main,['설계 쌍','시드',...methods,A+' → '+B])
      for(const r of selection){
        const outcome=change(both(r,A),both(r,B))
        listing([btn(r.pair,()=>show(r,B)),r.seed,...methods.map(k=>btn(ads(r,k)+'/2',()=>show(r,k),'count '+(both(r,k)?'good':'none'))),
          tag(changes[outcome],color(outcome))])
      }
    }
  }
  function nav(key){
    active('mode',key)
    $('stats').hidden=key!=='stats'
    $('compare').hidden=key!=='compare'
    if(key==='stats')scores()
    else request()
  }
  bind('mode',nav)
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
  $('left').onchange=$('right').onchange=display
  $('original').onclick=()=>chooseStep('start')
  if(data.retro)$('source').textContent='연구 7 최초 응답 · 재해석'
  $('fingerprint').textContent='판정 SHA-256　'+data.summary
  const cohort=allRows(groups[0])
  $('headline').textContent=scopes[groups[0]]+' 동시 통과　'+A+'　'+hits(cohort,A)+'　→　'+B+'　'+hits(cohort,B)
  active('pose','iso')
  active('mode','compare')
  quick()
  const best=['recovery','loss','stable','miss'].map(example).filter(Boolean)
  const first=best.find(v=>v.r.scope===groups[0]&&v.a===A&&v.b===B&&[v.a,v.b].some(k=>results(v.r,k)[v.j].cad))
  if(first)openExample(first)
  else{
    const initial=cohort.find(r=>[A,B].some(k=>results(r,k).some(v=>v.cad)))||cohort[0]
    loadRow(initial,A,B,Number(![A,B].some(k=>results(initial,k)[0].cad)))
  }
}
