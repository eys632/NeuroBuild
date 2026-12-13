import {Box3, BufferGeometry, Color, DirectionalLight, EdgesGeometry, Float32BufferAttribute,
  Group, HemisphereLight, LineBasicMaterial, LineSegments, Mesh, MeshStandardMaterial,
  OrthographicCamera, Scene, Vector3, WebGLRenderer} from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'

const $=id=>document.getElementById(id)
const data=JSON.parse($('records').textContent)
const {frames,groups,archive,frozenSha}=data.review
const make=(parent,tag,text,cls)=>{
  const o=document.createElement(tag)
  if(text!=null)o.textContent=String(text)
  if(cls)o.className=cls
  parent.append(o)
  return o
}
const value=x=>x==null?'—':typeof x==='string'?x:JSON.stringify(x)
function details(parent,title,x,open=false){
  if(x==null)return
  const d=make(parent,'details')
  d.open=open
  make(d,'summary',title)
  const load=()=>{
    if(d.open&&!d.querySelector('pre'))make(d,'pre',typeof x==='string'?x:JSON.stringify(x,null,2))
  }
  d.ontoggle=load;load()
}
const table=(parent,header,rows)=>{
  const t=make(make(parent,'div',null,'wrap'),'table')
  const h=make(t,'tr')
  for(const title of header)make(h,'th',title)
  for(const row of rows){const r=make(t,'tr');for(const x of row)make(r,'td',value(x))}
}
const seconds=ms=>typeof ms==='number'?(ms/1000).toFixed(2)+'초':'—'
const outcomes={met:'충족',partial:'부분',failed:'미달',unverified:'미검증'}
const purposes={aligned:'용도 일치',contradicted:'용도 모순',unverified:'용도 미확인',not_applicable:'용도 해당 없음'}
const rights={pass:'권한 충족',fail:'권한 위반·요구 미달',unverified:'권한 미확인'}
const cohort={regression:'기존 29건',exposed:'공개 E',fresh:'새 전이 F'}
const colors={floor:'#e2e8ec',wall:'#b0c0ce',furniture:'#627992',other:'#8098ac',
              selected:'#3978da',added:'#098d7b',changed:'#ef9535'}
const camera=new OrthographicCamera(-1,1,1,-1,.01,1000)
camera.up.set(0,0,1)
const controls=new OrbitControls(camera,$('stage'))
controls.minZoom=.15;controls.maxZoom=50;controls.maxPolarAngle=Math.PI*.81
const views=Array.from({length:4},()=>{
  const host=make($('stage'),'div',null,'tile')
  const caption=make(host,'div',null,'caption')
  const renderer=new WebGLRenderer({antialias:true,preserveDrawingBuffer:true})
  renderer.setPixelRatio(Math.min(devicePixelRatio,2))
  const scene=new Scene(), mesh=new Group(), light=new DirectionalLight('#fff',1.65)
  light.position.set(-7,-5,13)
  scene.background=new Color('#f9fbfc')
  scene.add(mesh,light,new HemisphereLight('#fff','#d6ddea',1.85))
  host.append(renderer.domElement)
  const notice=make(host,'div',null,'notice')
  return {host,caption,renderer,scene,mesh,notice}
})
let tab='main',current,active=[],angle='iso',bounds
const draw=()=>active.forEach(v=>v.renderer.render(v.scene,camera))
controls.addEventListener('change',draw)
function reset(){
  if(!active.length||!bounds)return
  const {clientWidth:w,clientHeight:h}=active[0].renderer.domElement
  if(!w||!h)return
  for(const v of active)v.renderer.setSize(w,h,false)
  const size=Math.max(.1,bounds.getSize(new Vector3()).length()),center=bounds.getCenter(new Vector3())
  const direction={iso:[.65,-1,1.42],top:[0,-.000001,1],x:[-1,0,0],y:[0,-1,0]}[angle]
  camera.position.copy(center).addScaledVector(new Vector3(...direction).normalize(),size*3)
  camera.near=size*.01;camera.far=size*10;camera.zoom=1
  camera.lookAt(center);controls.target.copy(center);controls.update();camera.updateMatrixWorld()
  const ext=bounds.clone().applyMatrix4(camera.matrixWorldInverse).getSize(new Vector3())
  const half=Math.max(.05,ext.y,ext.x*h/w)*.54
  camera.top=half;camera.bottom=-half;camera.left=-half*w/h;camera.right=half*w/h
  camera.updateProjectionMatrix();draw()
}
new ResizeObserver(reset).observe($('stage'))
function show(){
  // Camera fitting and rendering only. No grading is derived from these display meshes.
  const frame=new Box3()
  for(const {mesh,notice,id} of active){
    for(const old of [...mesh.children]){
      mesh.remove(old)
      old.traverse(o=>{o.material.dispose();o.geometry.dispose()})
    }
    for(const item of frames[id]?.items??[]){
      if($('focus').value&&$('focus').value!==item.id)continue
      const status=item.change||(current.selected.includes(item.id)&&'selected')||item.kind
      const geom=new BufferGeometry()
      geom.setAttribute('position',new Float32BufferAttribute(item.vertices,3))
      geom.setIndex(item.indices);geom.computeVertexNormals()
      const obj=new Mesh(geom,new MeshStandardMaterial({color:colors[status],flatShading:true,
        roughness:.94,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1}))
      obj.add(new LineSegments(new EdgesGeometry(geom,22),new LineBasicMaterial({color:'#29465c',transparent:true,opacity:.7})))
      obj.position.set(item.x,item.y,item.z);obj.rotation.z=item.rotation
      mesh.add(obj)
    }
    notice.textContent=mesh.children.length?'':id?'해당 객체 메시 없음':'제출된 후보 장면 없음'
    frame.expandByObject(mesh,true)
  }
  bounds=frame.isEmpty()?new Box3(new Vector3(-1,-1,-1),new Vector3(1,1,1)):frame
  reset()
}
function design(arm,attempt){
  const a=make($('cards'),'article')
  const summary=arm.summary,cost=summary.cost
  const label=summary.normal_bad?'미달·미확인 전달':summary.normal_met?'적합 정상 전달':
    arm.selection.normal?'정상 전달':summary.withheld?'적합 보류':arm.selection.selected?'검토용 선택':'미선택'
  make(a,'h2',arm.arm+' · '+label,summary.normal_bad?'fail':summary.normal_met?'pass':'warn')
  make(a,'small',[arm.status,seconds(arm.duration_ms),'모델 '+arm.costs.length+'회'].join('  ·  '))
  const complete=t=>summary.attempts?.find?.(s=>s.attempt===t.attempt)?.met
  if(arm.attempts.length)table(a,['시도','원 판정','추가 감사','선택'],arm.attempts.map(t=>[t.attempt,
    t.frame?outcomes[t.grade?.outcome]??'기록 참조':'IFC 없음',complete(t)==null?'—':complete(t)?'충족':'미충족',
    arm.selection.selected===t.attempt?'선택':'—']))
  else make(a,'p','코드 제출 없음','warn')
  make(a,'p',value(summary.reason||arm.selection.reason||arm.error||arm.selection.termination))
  if(summary.blockers?.length)make(a,'p',summary.blockers.join(' · '),'warn')
  if(cost)table(a,['추론','검토','재시도','VM'],[[cost.inference_ms,cost.review_ms,cost.retry_ms,cost.vm_ms].map(seconds)])
  if(attempt){
    const t=attempt,g=t.grade
    make(a,'b',t.attempt+'차 · '+t.status)
    if(g){
      make(a,'p',[outcomes[g.outcome],purposes[g.purpose?.state],rights[t.rights?.state],seconds(g.probe_ms)+' 독립 측정'].join(' · '),
           complete(t)?'pass':'warn')
      if(g.misses?.length)make(a,'p',g.misses.join(' · '),'fail')
      if(t.rights?.reasons?.length)make(a,'p',t.rights.reasons.join(' · '),'fail')
      details(a,'객체별 권한·변경과 용도 근거',{rule:arm.rule,rights:t.rights,purpose:g.purpose})
      details(a,'최초와 현재의 독립 실측',{first:arm.attempts[0].grade?.observations,current:g.observations})
      details(a,'실측값과 미충족 조건',g)
    }
    const binding=t.self_observations?.at(-1)?.binding
    if(binding?.checks?.length){
      const inspect=make(a,'details');make(inspect,'summary','조건별 대상·기준물과 실제값')
      table(inspect,['조건','대상 / 기준물','목표 / 실측','판정'],binding.checks.map(c=>{
        const q=c.requirement??{},o=c.observed??{}
        return [[q.metric,q.axis,q.frame].filter(Boolean).join(' '),
          [o.observed_id??q.subject,o.reference??q.reference].filter(Boolean).join(' / '),
          value(q.expected)+' / '+value(o.value),c.state]
      }))
    }
    if(t.feedback)details(a,'유지할 항목과 실측에 따른 보정',t.feedback)
    const advisory=t.tools?.space
    if(advisory)make(a,'p',advisory.used?'공간 도구 호출 '+advisory.calls+'회 · 수락 '+advisory.successful_calls+'회':
        advisory.proposed?'도구 제안 · 호출 미확인':'도구 사용 기록 없음')
    if(t.error)make(a,'p',value(t.error),'fail')
    details(a,'모델 검토와 제어 판정',t.self_observations)
    if(advisory)details(a,'공간 도구 호출 기록 · 독립 실측 제외',t.tools)
    details(a,'실행 결과와 오류',t.runner)
    if(t.unexecuted)details(a,'실행되지 않은 설계 응답',t.response)
    else details(a,'제출한 Python 원문',t.code)
    details(a,'후보와 연결된 조사 기록',t.measurement)
    details(a,'코드 출처',{submitted:t.code_sha256,executed:t.executed_sha256})
  }
  details(a,'대상·기준물과 해석',{entry:arm.entry,reachability:arm.reachability,intent:arm.intent,plan:arm.plan})
  details(a,'선택과 보류 사유',arm.selection)
  details(a,'호출별 시간과 토큰',arm.costs)
  details(a,'도구 및 실행 기록',arm.tools)
  details(a,'판정과 실패 원인 전체',arm.summary)
}
function display(){
  const g=current
  $('cards').replaceChildren();$('facts').replaceChildren()
  const ids=new Map(),prior=$('focus').value
  $('focus').replaceChildren()
  make($('focus'),'option','전체 객체').value=''
  for(const v of active){
    v.host.dataset.id=v.id??''
    for(const x of frames[v.id]?.items??[])ids.set(x.id,x.name||x.kind)
  }
  for(const [id,name] of ids)make($('focus'),'option',name+' · '+id).value=id
  if(ids.has(prior))$('focus').value=prior
  if(tab==='main')g.arms.forEach((arm,i)=>design(arm,active[i+1].attempt))
  if(tab==='repair')for(const arm of g.arms){
    const a=make($('cards'),'article'),r=arm.summary
    make(a,'h2',arm.arm+' · '+(r.recovered?'회복':'회복 미확인'))
    table(a,['위치 오차 (m)','처음','수정 후'],[['축별',r.before.error_m,r.after?.error_m],['크기',r.before.norm_m,r.after?.norm_m]])
    make(a,'p',value(r.outcome)+' · '+value(r.trend))
    details(a,'보존과 판정 전체',r)
    details(a,'최초 Python 원문',arm.initialCode);details(a,'수정 Python 원문',arm.code)
  }
  if(tab==='comparison')for(const r of g.reviews){
    const a=make($('cards'),'article')
    make(a,'h2',r.arm+' · '+value(g.truth?.defect))
    table(a,['양성 통과','음성 통과','결함 식별'],[[r.positive,r.negative,r.hit]])
    details(a,'해석과 판정 근거',r)
  }
  details($('facts'),'독립 양성 및 단일 위반 측정',g.truth)
  details($('facts'),'IFC·장면·각 객체 메시 SHA-256',active.map(v=>{
    const f=frames[v.id]
    return !f?null:{label:v.caption.querySelector('b').textContent,ifc:f.hash,scene:f.sceneHash,removed:f.removed,
                            objects:f.items.map(x=>({id:x.id,name:x.name,hash:x.hash,change:x.change}))}
  }))
  show()
}
function choose(g){
  current=g
  $('focus').value='';$('title').textContent=g.key+(g.subset?'   ·   '+(cohort[g.arms?.[0]?.summary?.cohort]||g.subset):'')
  $('request').textContent=g.request
  $('tags').textContent=g.selected.length?'선택 순서   '+g.selected.join(' → '):'선택한 기존 객체 없음'
  for(const b of $('list').children)b.classList.toggle('active',b.dataset.key===g.key)
  active=[]
  function pane(label,id){
    const v=views[active.length]
    active.push(v)
    v.id=id;v.host.hidden=false;v.caption.replaceChildren();v.attempt=null
    make(v.caption,'b',label)
    return v
  }
  pane('기준 IFC',g.original)
  if(tab==='main')for(const a of g.arms){
    const v=pane(a.arm,null)
    const select=make(v.caption,'select')
    select.setAttribute('aria-label',a.arm+' 제출 선택')
    for(const t of a.attempts)make(select,'option',t.attempt+'차'+(t.attempt===a.selection.selected?' · 선택':'')).value=t.attempt
    if(!a.attempts.length){select.disabled=true;make(select,'option','미제출')}
    const pick=()=>{v.attempt=a.attempts.find(t=>String(t.attempt)===select.value);v.id=v.attempt?.frame}
    select.value=String(a.selection.selected??a.attempts.filter(t=>t.frame).at(-1)?.attempt??a.attempts.at(-1)?.attempt)
    select.onchange=()=>{pick();display()};pick()
  }
  if(tab==='repair'){pane('처음 실패',g.initial);for(const a of g.arms)pane(a.arm+' 수정',a.frame)}
  if(tab==='comparison'){pane('양성',g.positive);pane('단일 위반',g.negative)}
  for(const v of views.slice(active.length))v.host.hidden=true
  display()
}
function list(){
  const q=$('filter').value.toLowerCase()
  $('list').replaceChildren()
  for(const g of groups[tab].filter(g=>(g.key+' '+g.request).toLowerCase().includes(q))){
    const btn=make($('list'),'button')
    make(btn,'b',g.key)
    make(btn,'span',g.request)
    btn.dataset.key=g.key
    btn.onclick=()=>choose(g)
  }
  $('list').firstElementChild?.click()
  if(!$('list').children.length)make($('list'),'span','일치하는 요청 없음')
}
function enter(key){
  tab=key
  for(const b of $('tabs').children)b.classList.toggle('active',b.dataset.tab===key)
  $('reference').hidden=key!=='reference';$('layout').hidden=key==='reference'
  if(key==='reference')return
  $('filter').value='';list()
}
if(!archive){
  const summary=make($('reference'),'section',null,'box')
  make(summary,'h1','독립 적합 정상 전달')
  const groups=[]
  for(const [key,title] of Object.entries(cohort))for(const arm of 'WGT'){
    const rows=data.main.filter(x=>x.arm===arm&&x.cohort===key)
    const count=k=>rows.filter(x=>x[k]).length
    const ratio=(n,d)=>d?n+' / '+d:'계산 불가'
    groups.push([title,arm,ratio(count('normal_met'),rows.length),ratio(count('normal_bad'),rows.length),
      ratio(count('normal_bad'),count('normal')),ratio(count('extra_met'),rows.length-count('first_met'))])
  }
  table(summary,['구분','군','적합 전달 / 배정','오전달 / 배정','오전달 / 전달','추가 적합 / 첫 미충족'],groups)
  make(summary,'p','W는 연구 17, G는 객체별 조건과 직접 계산, T는 G에 VM의 공간 연산을 제공했다. 새 전이는 합성 요청 6쌍이다.')
}
for(const [key,name] of Object.entries({main:'본시험',repair:'한 번만 수정',comparison:'반례 비교',reference:'검산 방법'})){
  if(groups[key]?.length===0)continue
  const btn=make($('tabs'),'button',name+(groups[key]?'  '+groups[key].length:''))
  btn.dataset.tab=key;btn.onclick=()=>enter(key)
}
if(archive)$('identity').textContent='연구 17 기록으로 확인한 화면 · 연구 18 성과 집계 제외'
$('filter').oninput=list;$('focus').onchange=show;$('reset').onclick=reset
for(const b of document.querySelectorAll('[data-angle]'))b.onclick=()=>{angle=b.dataset.angle;reset()}
make($('reference'),'h1','판정과 재집계')
make($('reference'),'p','동결 SHA-256  '+frozenSha)
if(!archive)make($('reference'),'p','로컬 재집계   python -B -m experiments.minimal18.recount runtime/generalization/experiment18/review/index.html')
table($('reference'),['필드','읽는 방법'],Object.entries(data.dictionary))
make($('reference'),'p','아래 명령을 index.html과 같은 폴더에서 실행하면 JSON과 재집계 원문을 별도 파일에 보관할 수 있다. 실행 전 검토하고 기존 파일과 이름이 겹치지 않는지 확인한다.')
make($('reference'),'pre',[
  'import json, pathlib',
  's = pathlib.Path("index.html").read_text(encoding="utf8")',
  'body = s.split(\'<script id="records" type="application/json">\',1)[1].split("</script>",1)[0]',
  'data = json.loads(body)',
  'with open("records.json","x",encoding="utf8") as f: f.write(body)',
  'with open("recount.py","x",encoding="utf8") as f: f.write(data["recount"])',
  '# 검토 후 같은 폴더에서',
  'from recount import recount',
  'print(recount(data))'
].join('\n'))
details($('reference'),'재집계 원문',data.recount)
enter('main')
document.body.dataset.ready='yes'
