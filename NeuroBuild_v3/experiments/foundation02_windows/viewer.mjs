// Builds a static review file. No HTTP, host IFC handling or embedded executable CAD code.
import {readFile, writeFile, mkdir} from 'node:fs/promises'
import {resolve, join, dirname} from 'node:path'
import {fileURLToPath} from 'node:url'
import {build} from '../../frontend/node_modules/esbuild/lib/main.js'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '../..')
const lab = resolve(root, 'runtime/foundations/02')
const source = process.argv[2] ? resolve(process.argv[2]) : join(lab, 'view.json')
const data = JSON.parse((await readFile(source, 'utf8')).replace(/^\uFEFF/, ''))
if (!Array.isArray(data.cases) || !data.cases.length) throw Error('Empty study')
const target = join(dirname(source), 'review')
const license = await readFile(join(root, 'frontend/node_modules/three/LICENSE'), 'utf8')
const styles = await readFile(join(here, 'viewer.css'), 'utf8')
const bundle = await build({
  stdin: {contents: "import * as THREE from 'three'; (" + app.toString() + ")(THREE)", resolveDir: join(root, 'frontend')},
  bundle:true, write:false, minify:true, format:'iife', target:'es2022', legalComments:'inline'
})
const header = `<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>NeuroBuild · 기초 연구 02 | 형상 생성 연산 비교</title>
<style>${styles}</style></head>
<body>
<header>
  <div class="brand">
    <svg aria-hidden="true" viewBox="0 0 34 34" fill="none" stroke-linejoin="round" stroke-width="1.8">
      <path d="M3 10L17 2L31 10L17 18Z" fill="#79efcc" stroke="#79efcc"/>
      <path d="M3 14L15 21V32L3 25Z" fill="#2eb397" stroke="#2eb397"/>
      <path d="M31 14L19 21V32L31 25Z" fill="#c0f6e8" stroke="#c0f6e8"/>
    </svg>
    NeuroBuild <span>기초 연구 02</span>
  </div>
  <div class="headgroup">
    <span>형상 생성 연산 비교</span><span><i class="dot"></i>오프라인</span>
    <button id="help">사용 안내</button>
  </div>
</header>
<main>
  <aside class="left">
    <div class="sticky">
      <div class="entry"><h2>형상 목록</h2><b id="count"></b></div>
      <div id="list"></div>
      <p class="summary"><small>막대는 왼쪽부터 A · B · C · D 순서입니다. 녹색은 통과, 주황은 미통과, 회색은 판정 없음입니다.</small></p>
    </div>
  </aside>
  <section class="stage">
    <div id="notice" role="alert" hidden></div>
    <div class="mobile-case">
      <select id="caseChoice" aria-label="형상 선택"></select>
      <button id="back" aria-label="이전 형상">←</button><button id="next" aria-label="다음 형상">→</button>
    </div>
    <div class="row">
      <div><div id="kicker" class="kicker"></div><h1 id="title"></h1></div>
      <div id="version" class="segment" role="group" aria-label="변경 비교">
        <button data-value="base">최초 생성</button><button data-value="edit">변경 후</button><button data-value="both">겹쳐 보기</button>
      </div>
    </div>
    <p id="brief"></p>
    <div id="mode" class="mode"><span id="change"></span></div>
    <div class="controls">
      <div class="tool-left">
        <div id="pose" class="segment" role="group" aria-label="시점">
          <button data-value="iso">입체</button><button data-value="front">정면</button>
          <button data-value="top">평면</button><button data-value="side">측면</button>
        </div>
        <button class="zoomer" id="minus" aria-label="축소">−</button>
        <button class="zoomer" id="plus" aria-label="확대">+</button>
        <button id="reset" title="입체 시점 및 확대율 초기화">원위치</button>
      </div>
      <div class="tools">
        <button id="clip" aria-pressed="false">단면</button>
        <button id="wire" aria-pressed="false">와이어</button>
        <button id="error" aria-pressed="false">오차 위치</button>
        <button id="solo" aria-pressed="false">단일 보기</button>
      </div>
    </div>
    <div class="section" id="section" hidden>
      <span>절단 축</span>
      <div class="segment" id="axis" role="group" aria-label="절단 축">
        <button data-value="0">X</button><button data-value="1">Y</button><button data-value="2">Z</button>
      </div>
      <div class="range"><input id="position" aria-label="절단 위치" type="range" min="0" max="1000" value="500">
        <output id="offset" for="position"></output></div>
      <button id="flip" aria-pressed="false">반대쪽</button>
    </div>
    <div class="grid" id="grid"></div>
    <div class="legend">
      <span>드래그로 회전 · 휠로 확대</span><span>시점과 축척 동기화</span>
      <span class="cut" hidden><i></i>절단선</span><span class="prev" hidden><i></i>최초 형상</span>
      <span class="err" hidden><i></i>오차 표본</span>
      <span class="zoom" id="zoom"></span>
    </div>
    <div class="notes">길이는 mm 단위입니다. CAD 입체는 표시용 삼각형으로 변환했습니다. 화면의 단면은 표시 메시에서 자른 선입니다. 수치 판정은 독립 검증 기록을 따릅니다.</div>
  </section>
  <aside class="right" id="details">
    <div class="sticky">
      <div class="entry" id="selected"></div>
      <div class="segment" id="pick" role="group" aria-label="검토할 실험군"></div>
      <nav aria-label="검토 항목">
        <button data-value="metrics">결과</button><button data-value="steps">과정</button>
        <button data-value="input">입력</button><button data-value="code">코드</button>
      </nav>
      <div id="detail" aria-live="polite"></div>
    </div>
  </aside>
</main>
<dialog><div class="entry"><h2 id="modalTitle"></h2><form method="dialog"><button>닫기</button></form></div><div id="modalBody"></div></dialog>
<script type="application/json" id="evidence">${JSON.stringify(data).replaceAll('<','\\u003c')}</script>
<!-- three.js | ${license} -->
<script>${bundle.outputFiles[0].text.replace(/<\/script/gi, '<\\/script')}</script>
</body></html>\n`
await mkdir(target, {recursive:true})
await writeFile(join(target, 'index.html'), header)
console.log('Offline review', data.cases.length, 'cases', Buffer.byteLength(header), 'bytes', join(target,'index.html'))

function app(T) {
  'use strict'
  const id = name => document.getElementById(name)
  const make = (tag, text, cls) => {
    const e = document.createElement(tag)
    if (text != null) e.textContent = text
    if (cls) e.className = cls
    return e
  }
  const notice = msg => { id('notice').textContent = msg; id('notice').hidden = false }
  const {cases} = JSON.parse(id('evidence').textContent)
  id('evidence').remove()
  const arms = ['A','B','C','D']
  const titles = {A:'기본 입체 조합',B:'평면 단면',C:'확장 단면',D:'직접 메시'}
  const views = {iso:[.68,.5],front:[0,0],top:[0,Math.PI/2],side:[Math.PI/2,0]}
  const clamp = (n, lo, hi) => Math.max(lo,Math.min(hi,n))
  const pretty = value => typeof value==='string' ? value : JSON.stringify(value,null,2)
  const fmt = v => {
    if (v==null) return '—'
    if (typeof v==='boolean') return v?'예':'아니요'
    if (typeof v==='number') return v!==0 && Math.abs(v)<.001 ? v.toExponential(2) : v.toLocaleString('ko-KR',{maximumFractionDigits:4})
    if (Array.isArray(v)) return v.map(fmt).join(' · ')
    if (typeof v==='object') return Object.entries(v).map(([k,val])=>k+' '+fmt(val)).join('  /  ')
    return String(v)
  }
  const setPressed = (e,b) => e.setAttribute('aria-pressed',String(!!b))
  const current = (root, val) => root.querySelectorAll('[data-value]').forEach(e => setPressed(e,e.dataset.value===String(val)))
  const bind = (root, f) => root.querySelectorAll('[data-value]').forEach(e => {
    e.onclick = () => f(e.dataset.value)
  })
  function button(text,click,cls) {
    const b = make('button',text,cls)
    b.onclick = click
    return b
  }
  function showDialog(title,body) {
    id('modalTitle').textContent = title
    id('modalBody').replaceChildren(...body)
    document.querySelector('dialog').showModal()
  }
  id('help').onclick = () => showDialog('형상 비교 안내',[
    make('p','형상을 선택하면 네 실험군의 결과가 한 축척으로 표시됩니다. 카드나 A~D 버튼을 선택하면 해당 군의 수치, 작업 과정, 입력과 코드를 볼 수 있습니다. 카드 모서리의 ↗ 버튼이나 더블클릭으로 하나만 크게 볼 수 있습니다.'),
    make('p','마우스로 돌리고 휠로 확대합니다. Shift를 누른 채 끌면 이동합니다. 화면에 키보드 초점이 있을 때 방향키는 회전, +와 −는 확대와 축소, 0은 원위치입니다. 정면은 −Y에서, 측면은 +X에서, 평면은 +Z에서 봅니다.'),
    make('p','단면을 켜고 X, Y, Z 중 자를 축을 선택한 뒤 위치를 옮깁니다. 주황 선은 표시 메시의 절단선입니다. 와이어는 삼각형의 모든 변을 표시합니다.'),
    make('p','오차 위치는 저장된 표면 표본 일부를 분홍색으로 표시합니다. 가려진 점도 표시하므로 시점을 돌려 확인하세요. 표본의 존재 자체는 미통과를 뜻하지 않습니다.'),
    make('p','겹쳐 보기에서 보라색은 최초 형상이고 나머지는 변경 결과입니다. 판정과 수치는 변경 결과 기준입니다. 과정 단계 선택 시 해당 실험군만 중간 기록을 보여줍니다. 과정 탭을 벗어나면 최종 상태로 돌아옵니다.'),
    make('p','실험의 기하학적 판정 범위만 다룹니다. 구조 안전과 시공 가능성은 검토하지 않았습니다. CAD 코드와 기록은 읽기 전용입니다.')
  ])
  const state = {
    index:0, version:'base', arm:'A', tab:'metrics', step:-1, solo:false,
    clip:false, axis:2, flip:false, t:.5, wire:false, error:false,
    pose:'iso', az:views.iso[0], el:views.iso[1], zoom:1, pan:[0,0]
  }
  function active() {return cases[state.index]}
  function run(arm,variant=state.version==='both'?'edit':state.version) {
    return active().runs.find(r=>r.arm===arm && r.variant===variant)
  }
  const ok = r => r?.pass===true
  const failed = r => r?.pass===false
  const status = r => ok(r)?'통과':failed(r)?'미통과':r?'미판정':'기록 없음'
  const tag = r => make('span',status(r),'tag '+(ok(r)?'pass':failed(r)?'fail':''))
  function label(arm) {
    const box = make('div',null,'arm')
    box.append(make('strong',arm),make('span',titles[arm]))
    return box
  }

  // All viewports share the same world bounds, orthographic scale and camera basis.
  const V = T.Vector3
  const bounds = new T.Box3(), center = new V(), up = new V(), right = new V(), eye = new V()
  const clipPlane = new T.Plane(new V(0,0,-1),0)
  let size=1, pending=false
  const panels = []
  const dispose = obj => {
    if (!obj) return
    obj.removeFromParent()
    obj.geometry.dispose()
    obj.material.dispose()
  }
  function request() {
    if (!pending) { pending=true; requestAnimationFrame(draw) }
  }
  function buildPanel(arm) {
    const node = make('article',null,'pane')
    node.dataset.arm=arm
    const title = make('div',null,'pane-title')
    const chips = make('div')
    const expand = button('↗',e=>{e.stopPropagation(); toggleSolo(arm)},'expand')
    title.append(label(arm),chips)
    const orbit = make('div',null,'orbit')
    orbit.tabIndex=0
    orbit.setAttribute('aria-label',arm+'군 '+titles[arm]+' 형상')
    const foot = make('div',null,'pane-foot')
    const hint = make('div',null,'hint')
    const overlay = make('canvas',null,'surface')
    const canvas = make('canvas')
    orbit.append(canvas,overlay,hint)
    node.append(title,orbit,foot)
    id('grid').append(node)
    let renderer
    try {
      renderer = new T.WebGLRenderer({canvas, antialias:true, alpha:true})
      renderer.localClippingEnabled=true
      renderer.setClearColor(0xffffff,0)
    } catch {
      notice('WebGL 2를 사용할 수 없어 3D 표시를 중지했습니다. 측정값과 코드는 계속 볼 수 있습니다.')
    }
    const camera = new T.OrthographicCamera(-1,1,1,-1,.01,10)
    const scene = new T.Scene()
    const key = new T.DirectionalLight(0xfff4df,2.1)
    key.position.set(-4,-5,8)
    const rim = new T.DirectionalLight(0xc4f4ff,1.3)
    rim.position.set(2,4,4)
    const fill = new T.DirectionalLight(0xffffff,.7)
    const ambient = new T.HemisphereLight(0xf4fbff,0x9ab8c4,1.7)
    ambient.position.set(0,0,1)
    scene.add(key,rim,fill,ambient)
    const p = {arm,node,title,expand,chips,orbit,foot,overlay,hint,canvas,renderer,camera,scene,fill}
    panels.push(p)
    node.onclick=()=>choose(arm)
    orbit.ondblclick=()=>toggleSolo(arm)
    let pointer
    orbit.onpointerdown=e=>{
      orbit.setPointerCapture(e.pointerId)
      pointer={x:e.clientX,y:e.clientY,id:e.pointerId}
    }
    orbit.onpointermove=e=>{
      if (!pointer || e.pointerId!==pointer.id) return
      const dx=e.clientX-pointer.x,dy=e.clientY-pointer.y
      if (e.shiftKey || (e.buttons&2)) {
        state.pan[0]-=dx*p.scale
        state.pan[1]+=dy*p.scale
      } else if (dx || dy) rotate(-dx*.009,dy*.009)
      pointer.x=e.clientX
      pointer.y=e.clientY
      request()
    }
    orbit.onlostpointercapture=()=>{pointer=null}
    orbit.oncontextmenu=e=>e.preventDefault()
    orbit.addEventListener('wheel',e=>{
      e.preventDefault(); zoom(Math.exp(clamp(-e.deltaY*.00125,-.4,.4)))
    },{passive:false})
    orbit.onkeydown=e=>{
      const actions = {ArrowLeft:()=>rotate(-.17,0),ArrowRight:()=>rotate(.17,0),
        ArrowUp:()=>rotate(0,.17),ArrowDown:()=>rotate(0,-.17), '+':()=>zoom(1.2),'=':()=>zoom(1.2),
        '-':()=>zoom(1/1.2),'0':()=>setPose('iso',true), Enter:()=>choose(arm)}
      if (Object.hasOwn(actions,e.key)) {e.preventDefault(); actions[e.key]()}
    }
    new ResizeObserver(request).observe(orbit)
  }
  function meshOK(m) {return m?.v?.length>0 && m?.f?.length>0}
  function geometry(mesh) {
    const geometry = new T.BufferGeometry()
    const pos = new Float32Array(mesh.v.length*3)
    mesh.v.forEach((v,i)=>pos.set(v,i*3))
    geometry.setAttribute('position',new T.BufferAttribute(pos,3))
    geometry.setIndex(mesh.f.flat())
    geometry.computeBoundingSphere()
    return geometry
  }
  function put(p,r,step) {
    for (const k of ['body','outline','wire','prev','cross']) {dispose(p[k]);p[k]=null}
    p.mesh=step?step.mesh:r?.mesh
    p.chips.replaceChildren(tag(r),p.expand)
    p.hint.textContent=!p.renderer?'WebGL 사용 불가':!meshOK(p.mesh)?
      (step?'이 단계는 중간 형상 기록이 없습니다.':r?'저장된 표시 형상이 없습니다.':'이 조건의 실행 기록이 없습니다.'):''
    p.foot.replaceChildren()
    if (step) p.foot.append(make('b','단계 '+(state.step+1)+' · '+step.label))
    else if (!meshOK(p.mesh)) {
      const issue=make('span',r?.reason || status(r),'issue')
      issue.title=issue.textContent
      p.foot.append(issue)
    } else {
      const error=r.markers?.filter(m=>Number.isFinite(m.error)).reduce((m,a)=>Math.max(m,Math.abs(a.error)),0)
      p.foot.append(make('span','삼각형 '+fmt(p.mesh.f.length)+'개'))
      if (error!=null && r.markers.length) p.foot.append(make('b','표본 오차 '+fmt(error)+' mm'))
      else if (failed(r)) p.foot.append(make('span','사유 보기 ↗','issue'))
    }
    if (!p.renderer) return
    if (meshOK(p.mesh)) {
      const geo=geometry(p.mesh)
      p.body=new T.Mesh(geo,new T.MeshStandardMaterial({
        flatShading:true,side:T.DoubleSide,color:0x438d93,roughness:.76,metalness:.08,
        polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1
      }))
      p.outline=new T.LineSegments(new T.EdgesGeometry(geo,26),new T.LineBasicMaterial({color:0x173f4b,transparent:true,opacity:.57}))
      p.wire=new T.LineSegments(new T.WireframeGeometry(geo),new T.LineBasicMaterial({color:0x043b4c,transparent:true,opacity:.72}))
      p.scene.add(p.body,p.outline,p.wire)
    }
    if (state.version==='both' && !step) {
      const before=run(p.arm,'base')?.mesh
      if (meshOK(before)) {
        const geo=geometry(before)
        p.prev=new T.LineSegments(new T.WireframeGeometry(geo),new T.LineBasicMaterial({
          color:0x6530c0,transparent:true,opacity:.32,depthWrite:false,depthTest:false
        }))
        geo.dispose()
        p.prev.renderOrder=2
        p.scene.add(p.prev)
      }
    }
    p.sliceKey=null
  }

  // Intersect displayed triangle edges with the active plane. No measurement is inferred from this overlay.
  function sectionLines(p) {
    const key = state.clip ? state.axis+'-'+state.t : 'off'
    if (p.sliceKey===key) return
    p.sliceKey=key
    dispose(p.cross); p.cross=null
    if (!state.clip || !meshOK(p.mesh)) return
    const {v,f} = p.mesh
    const axis=state.axis, offset=sectionOffset()
    const segments=[]
    for (const tri of f) {
      const crossings=[]
      for (let k=0;k<3;k++) {
        const a=v[tri[k]], b=v[tri[(k+1)%3]]
        const av=a[axis]-offset,bv=b[axis]-offset
        if ((av<0)===(bv<0)) continue
        const ratio=av/(av-bv)
        crossings.push(a[0]+(b[0]-a[0])*ratio, a[1]+(b[1]-a[1])*ratio, a[2]+(b[2]-a[2])*ratio)
      }
      if (crossings.length===6) segments.push(...crossings)
    }
    if (!segments.length) return
    const geo=new T.BufferGeometry()
    geo.setAttribute('position',new T.Float32BufferAttribute(segments,3))
    p.cross=new T.LineSegments(geo,new T.LineBasicMaterial({color:0xeb5a00,depthWrite:false,depthTest:false,transparent:true}))
    p.cross.renderOrder=3
    p.scene.add(p.cross)
  }
  function sectionOffset() {
    const lo=bounds.min.getComponent(state.axis)
    return lo+(bounds.max.getComponent(state.axis)-lo)*state.t
  }
  function draw() {
    pending=false
    const {az,el}=state
    eye.set(Math.sin(az)*Math.cos(el),-Math.cos(az)*Math.cos(el),Math.sin(el))
    right.set(Math.cos(az),Math.sin(az),0)
    up.crossVectors(eye,right)
    const origin=center.clone().addScaledVector(right,state.pan[0]).addScaledVector(up,state.pan[1])
    const visible=panels.filter(p=>p.orbit.clientWidth>0 && p.orbit.clientHeight>0)
    const scale=size*1.13/(Math.min(...visible.map(p=>Math.min(p.orbit.clientWidth,p.orbit.clientHeight)))*state.zoom)
    const normal=state.flip?1:-1
    clipPlane.normal.set(0,0,0).setComponent(state.axis,normal)
    clipPlane.constant=-sectionOffset()*normal
    const planes=state.clip?[clipPlane]:[]
    id('offset').textContent=fmt(+sectionOffset().toFixed(2))+' mm'
    id('zoom').textContent='확대율 '+Math.round(state.zoom*100)+'%'
    const ratio=Math.min(window.devicePixelRatio||1,2)
    for (const p of visible) {
      const w=p.orbit.clientWidth, h=p.orbit.clientHeight
      const {renderer,camera,overlay}=p
      p.scale=scale
      if (!renderer) continue
      if (renderer.getPixelRatio()!==ratio) renderer.setPixelRatio(ratio)
      if (p.canvas.width!==Math.floor(w*ratio) || p.canvas.height!==Math.floor(h*ratio)) renderer.setSize(w,h,false)
      Object.assign(camera,{left:-w*scale/2,right:w*scale/2,top:h*scale/2,bottom:-h*scale/2,near:size*.01,far:size*6})
      camera.up.copy(up)
      camera.position.copy(origin).addScaledVector(eye,size*3)
      camera.lookAt(origin)
      camera.updateProjectionMatrix()
      camera.updateMatrixWorld()
      p.fill.position.copy(eye)
      if (p.body) {
        p.outline.visible=!state.wire
        p.wire.visible=state.wire
      }
      for (const obj of [p.body,p.outline,p.wire,p.prev]) {
        if (!obj) continue
        if (obj.material.clippingPlanes?.length!==planes.length) obj.material.needsUpdate=true
        obj.material.clippingPlanes=planes
      }
      sectionLines(p)
      renderer.render(p.scene,camera)
      overlay.width=Math.round(w*ratio); overlay.height=Math.round(h*ratio)
      const g=overlay.getContext('2d')
      g.scale(ratio,ratio)
      function line(x,y,x1,y1,color,weight=1) {
        g.beginPath();g.moveTo(x,y);g.lineTo(x1,y1);g.lineWidth=weight;g.strokeStyle=color;g.stroke()
      }
      const x=35,y=h-31
      g.textAlign='center';g.textBaseline='middle';g.font='bold 10px Segoe UI'
      for (const [i,c] of ['#ae4239','#167852','#285cac'].entries()) {
        const u=right.getComponent(i), v=-up.getComponent(i)
        if (Math.hypot(u,v)<.15) continue
        line(x,y,x+17*u,y+17*v,c,1.8)
        g.fillStyle=c; g.fillText('XYZ'[i],x+24*u,y+24*v)
      }
      const unit=65*scale
      const pow=10**Math.floor(Math.log10(unit))
      const length=pow*([1,2,5].filter(j=>j*pow<=unit).pop() || 1)
      const start=w-15-length/scale, end=w-15, bar=h-13, dark='#22474e'
      line(start,bar,end,bar,dark)
      line(start,bar-4,start,bar+1,dark)
      line(end,bar-4,end,bar+1,dark)
      g.fillStyle=dark;g.font='11px Segoe UI'
      g.fillText(fmt(+length.toPrecision(4))+' mm',Math.min(w-41,(start+end)/2),bar-11)
      if (state.error && !(p.arm===state.arm && state.step>=0)) {
        const markers=run(p.arm)?.markers||[]
        if (!markers.length && p.body) {
          g.fillStyle='#6c3854'; g.fillText('저장된 오차 표본 없음',w/2,17)
        }
        for (const m of markers) {
          if (!m.p) continue
          const pt=new V(...m.p)
          if (state.clip && clipPlane.distanceToPoint(pt)<0) continue
          pt.project(camera)
          const xx=(1+pt.x)*w/2,yy=(1-pt.y)*h/2
          g.beginPath();g.arc(xx,yy,4.3,0,Math.PI*2)
          g.fillStyle='#d51360';g.fill()
          g.strokeStyle='white';g.lineWidth=1.4;g.stroke()
        }
      }
    }
    document.body.dataset.draw=String(1+Number(document.body.dataset.draw||0))
  }

  function metricTable(map) {
    const dl=make('dl',null,'metrics')
    for (const [key,v] of Object.entries(map||{})) {
      const row=make('div')
      row.append(make('dt',key),make('dd',fmt(v)))
      dl.append(row)
    }
    return dl
  }
  function renderDetail() {
    const arm=state.arm,r=run(arm)
    id('selected').replaceChildren(label(arm),tag(r))
    current(id('pick'),arm)
    current(document.querySelector('nav'),state.tab)
    const el=id('detail')
    el.replaceChildren()
    if (!r) {el.append(make('p','해당 조건은 실행 기록이 없습니다.','well'));return}
    if (state.version==='both') el.append(make('small','변경 후 기록을 보고 있습니다.'))
    const codeBlock=(title,value)=>{
      const text=pretty(value)??'기록 없음'
      const row=make('div',null,'step-top')
      row.append(make('b',title),button('크게 보기',()=>showDialog(arm+'군 · '+title,[make('pre',text)])))
      el.append(row,make('pre',text))
    }
    if (state.tab==='metrics') {
      const msg=make('div',null,'message '+(ok(r)?'pass-text':failed(r)?'fail-text':'well'))
      msg.append(make('b',status(r)),make('span',r.reason||'상세 사유가 기록되지 않았습니다.'))
      el.append(msg,make('h3','검증과 비용'),metricTable(r.metrics))
      if (meshOK(r.mesh)) el.append(make('h3','표시 메시'),metricTable({'정점':r.mesh.v.length,'삼각형':r.mesh.f.length}))
      if (r.markers?.length) {
        el.append(make('h3','저장된 오차 표본 · mm'))
        el.append(make('small','표면의 일부 표본입니다. 왼쪽은 X · Y · Z 위치, 오른쪽은 오차입니다.'))
        const markers=make('dl',null,'metrics')
        for (const m of r.markers) {
          const row=make('div')
          row.append(make('dt',m.p?.map(x=>fmt(+x.toFixed(2))).join(' · ')||'—'),make('dd',fmt(m.error)))
          markers.append(row)
        }
        el.append(markers)
      }
    } else if (state.tab==='steps') {
      const steps=r.steps || []
      el.append(make('h3','사용한 연산'),metricTable(r.ops))
      el.append(make('h3','과정 기록 · '+steps.length+'단계'))
      el.append(make('small','단계를 선택하면 선택한 군에 저장된 중간 형상을 표시합니다.'))
      const list=make('div',null,'step-top')
      const final=button('최종 형상',()=>chooseStep(-1))
      setPressed(final,state.step===-1)
      list.append(final,make('small',state.step<0?'최종 상태':(state.step+1)+' / '+steps.length))
      el.append(list)
      for (const [i,s] of steps.entries()) {
        const b=button('',()=>chooseStep(i),'step')
        setPressed(b,state.step===i)
        const t=make('span',s.label)
        t.append(make('small',meshOK(s.mesh)?'단계별 표시 자료':'설명 기록만 있음'))
        b.append(make('i',String(i+1).padStart(2,'0')),t)
        el.append(b)
      }
      if (!steps.length) el.append(make('p','세부 단계는 기록되지 않았습니다.','well'))
    } else if (state.tab==='input') {
      codeBlock('초기 변수',active().params)
      if (active().edit && Object.keys(active().edit).length) codeBlock('변경 기록',active().edit)
      codeBlock('생성 입력',r.input)
    } else {
      codeBlock('실제 생성 코드',r.code)
      el.append(make('small','기록 열람 전용입니다. 이 화면에서 코드를 실행하지 않습니다.'))
    }
  }
  function update() {
    id('grid').classList.toggle('solo',state.solo)
    id('section').hidden=!state.clip
    for (const k of ['clip','wire','error','solo','flip']) setPressed(id(k), state[k])
    document.querySelector('.legend .err').hidden=!state.error
    document.querySelector('.legend .cut').hidden=!state.clip
    document.querySelector('.legend .prev').hidden=state.version!=='both'
    current(id('pose'),state.pose)
    current(id('axis'),state.axis)
    current(id('version'),state.version)
    for (const p of panels) {
      p.node.classList.toggle('chosen',p.arm===state.arm)
      p.expand.textContent=state.solo?'↙':'↗'
      p.expand.title=state.solo?'네 군 비교로 돌아가기':p.arm+'군 크게 보기'
      p.expand.setAttribute('aria-label',p.expand.title)
    }
    request()
  }
  function reload() {
    for (const p of panels) {
      const r=run(p.arm)
      const step=p.arm===state.arm&&state.step>=0?r?.steps?.[state.step]:null
      put(p,r,step)
    }
    renderDetail()
    update()
  }
  function chooseStep(i) {
    state.step=i
    const p=panels.find(p=>p.arm===state.arm)
    const r=run(state.arm)
    put(p,r,i<0?null:r?.steps?.[i])
    renderDetail()
    update()
  }
  function choose(arm) {
    if (state.arm===arm) return
    if (state.step>=0) chooseStep(-1)
    state.arm=arm
    renderDetail()
    update()
  }
  function toggleSolo(arm) {
    choose(arm)
    state.solo=!state.solo
    update()
  }
  function setPose(key,reset) {
    state.pose=key
    ;[state.az,state.el]=views[key]
    state.pan=[0,0]
    if (reset) state.zoom=1
    update()
  }
  function rotate(dx,dy) {
    state.az+=dx
    state.el=clamp(state.el+dy,-Math.PI/2,Math.PI/2)
    state.pose='drag'
    current(id('pose'),state.pose)
    request()
  }
  function zoom(by) { state.zoom=clamp(state.zoom*by,.25,20); request() }
  function changeVersion(version) {
    state.version=version
    state.step=-1
    const lamps=document.querySelectorAll('.lamps')
    cases.forEach((c,i)=>{
      lamps[i].replaceChildren()
      for (const arm of arms) {
        const r=c.runs.find(v=>v.arm===arm && v.variant===(version==='base'?'base':'edit'))
        const lamp=make('i',null,ok(r)?'yes':failed(r)?'no':'')
        lamp.title=arm+'군 '+status(r)
        lamps[i].append(lamp)
      }
    })
    reload()
  }
  function loadCase(i) {
    state.index=clamp(i,0,cases.length-1)
    const c=active()
    id('caseChoice').value=String(state.index)
    id('back').disabled=state.index===0
    id('next').disabled=state.index===cases.length-1
    id('kicker').textContent=c.group+' 실험   /   '+String(state.index+1).padStart(2,'0')+' of '+cases.length
    id('title').textContent=c.title
    id('brief').textContent=c.brief||''
    id('change').textContent=c.edit && Object.keys(c.edit).length?'변경 변수　'+fmt(c.edit):'별도 변경 조건 없음'
    document.querySelectorAll('.case-btn').forEach((b,j)=>b.setAttribute('aria-current',String(j===state.index)))
    const editable=c.runs.some(r=>r.variant==='edit')
    for (const e of id('version').querySelectorAll('button')) e.disabled=e.dataset.value!=='base' && !editable
    bounds.makeEmpty()
    const v=new V()
    for (const r of c.runs) if (meshOK(r.mesh)) {
      for (const coords of r.mesh.v) bounds.expandByPoint(v.fromArray(coords))
    }
    if (bounds.isEmpty()) {bounds.min.set(-1,-1,-1); bounds.max.set(1,1,1)}
    bounds.getCenter(center)
    size=Math.max(1,bounds.getSize(v).length())
    state.zoom=1
    state.pan=[0,0]
    state.t=.5
    id('position').value=500
    changeVersion(editable?state.version:'base')
  }
  function init() {
    const groups=new Map()
    cases.forEach((c,i)=>{
      if (!groups.has(c.group)) {
        const group=make('div')
        group.append(make('div',c.group+' 실험','group'))
        id('list').append(group)
        groups.set(c.group,group)
      }
      const b=button('',()=>loadCase(i),'case-btn')
      b.append(make('span',String(i+1).padStart(2,'0')),make('span',c.title),make('span',null,'lamps'))
      b.title=c.title+' · '+c.id
      groups.get(c.group).append(b)
      const opt=make('option',c.group+' · '+c.title)
      opt.value=String(i)
      id('caseChoice').append(opt)
    })
    id('count').textContent=String(cases.length)
    id('back').onclick=()=>loadCase(state.index-1)
    id('next').onclick=()=>loadCase(state.index+1)
    id('caseChoice').onchange=e=>loadCase(+e.target.value)
    id('plus').onclick=()=>zoom(1.2)
    id('minus').onclick=()=>zoom(1/1.2)
    id('reset').onclick=()=>setPose('iso',true)
    id('solo').onclick=()=>toggleSolo(state.arm)
    id('position').oninput=e=>{state.t=e.target.value/1000; request()}
    for (const k of ['clip','wire','flip','error']) id(k).onclick=()=>{state[k]=!state[k]; update()}
    bind(id('pose'),k=>setPose(k,false))
    bind(id('version'),changeVersion)
    bind(id('axis'),k=>{state.axis=+k; update()})
    bind(document.querySelector('nav'),k=>{
      if (state.step>=0) chooseStep(-1)
      state.tab=k
      renderDetail()
    })
    for (const arm of arms) {
      const b=button(arm,()=>choose(arm))
      b.dataset.value=arm
      b.title=titles[arm]
      id('pick').append(b)
      buildPanel(arm)
    }
    loadCase(0)
  }
  init()
}
