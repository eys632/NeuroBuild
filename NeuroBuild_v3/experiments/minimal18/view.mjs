// Post-seal archive renderer. Node only validates scene size, structure, hashes and data bindings.
import assert from 'node:assert/strict'
import {readFile, writeFile, realpath, lstat} from 'node:fs/promises'
import {join, resolve, sep} from 'node:path'
import {build} from '../../frontend/node_modules/esbuild/lib/main.js'
import {validateScene, sha, root} from '../minimal13/viewer/records.mjs'
import {check} from './view_check.mjs'

const [mode,tmp] = process.argv.slice(2)
assert(['archive-test','preview','build','check'].includes(mode))
const archive=mode==='archive-test', preview=archive || mode==='preview'
const lab=join(root,'runtime/generalization/experiment18'), old=join(root,'runtime/generalization/experiment17')
const d=archive?old:lab, out=join(lab,'review'), here=import.meta.dirname
assert.equal(await realpath(out),out)
assert.equal(await realpath(tmp),tmp)
const hashes={}, frames={}
async function get(dir,rel,hash,mode='json'){
  const p=resolve(dir,rel)
  assert(p.startsWith(dir+sep) && await realpath(p)===p,'invalid path '+rel)
  const stat=await lstat(p)
  assert(stat.isFile() && stat.size<64*1024*1024)
  const raw=await readFile(p)
  assert.equal(raw.length,stat.size)
  const h=sha(raw)
  if(hash!=null)assert.equal(h,hash,rel)
  hashes[(dir===old?'17/':dir===here?'src/':'18/')+rel]=h
  return mode==='json'?JSON.parse(raw):mode==='text'?raw.toString():raw
}
function scene(raw,ifc,before){
  const id=sha(JSON.stringify([sha(raw),ifc,before]))
  if(!frames[id])frames[id]=validateScene(raw,{sha256:ifc},frames[before])
  return id
}
const frozenSha=(await get(d,'frozen.sha256',null,'text')).trim().split(/\s+/)[0]
const seal=await get(d,'sealed.json')
assert.equal(seal.freeze,frozenSha)
const frozen=await get(d,'frozen.json',seal.freeze)
const transfer=await get(d,'transfer/inputs.json')
const data=archive?{main:await get(d,'summary/jobs.json'),comparison:(await get(d,'comparison/summary.json')).rows,repair:[]}
                  :await get(d,'summary/data.json')
assert.equal(frozen.order.length,archive?70:141)
assert.equal(data.main.length,frozen.order.length)
const groups={main:[],repair:[],comparison:[]}
const authoritySeal=archive?null:await get(lab,'authority/seal.json')
if(authoritySeal)assert.equal(authoritySeal.inputs,hashes['18/sealed.json'])
const groupMap=new Map()
async function primary(row){
  const prefix='jobs/'+row.job_id+'/'
  const job=await get(d,prefix+'result.json',seal.jobs[prefix+'result.json'])
  const selection=await get(d,prefix+'selection.json',seal.jobs[prefix+'selection.json'])
  const src=typeof row.case==='number'?frozen.inputs:transfer.jobs.find(t=>t.key===row.case)
  assert.equal(job.input_sha256,src.sha256)
  const key=row.case+'-'+row.seed
  const spec=typeof row.case==='number'?src.jobs[row.case-1]:src
  assert.equal(job.request,spec.request)
  assert.deepEqual(job.selected_ids,spec.selected_ids)
  if(!groupMap.has(key)){
    const b=typeof row.case==='number'?'views/base/':'transfer/baseline/'+row.case+'/'
    const base=await get(d,b+'measured.json')
    assert.equal(base.sha256,src.sha256)
    await get(d,b+'candidate.ifc',src.sha256,'bytes')
    const original=scene(await get(d,b+'scene.json',base.scene_sha256,'bytes'),src.sha256)
    const group={key,subset:row.subset,request:job.request,selected:job.selected_ids,original,arms:[]}
    groupMap.set(key,group)
    groups.main.push(group)
  }
  const group=groupMap.get(key)
  const summary=data.main.find(t=>t.key===row.key)
  assert(summary,row.key)
  const grades=archive?null:await get(lab,'score/'+row.key+'.json')
  const authority=archive?null:await get(lab,'authority/'+row.key+'.json',authoritySeal.files[row.key+'.json'])
  if(grades){
    assert.equal(summary.job_id,row.job_id)
    assert.equal(summary.source,src.sha256)
    assert.equal(summary.normal,selection.normal)
    assert.equal(summary.selected,selection.selected)
    assert.equal(grades.job_id,row.job_id)
    assert.equal(authority.job_id,row.job_id)
    assert.equal(authority.source,src.sha256)
    assert.equal(grades.selected,selection.selected)
    assert.equal(grades.attempts.length,job.attempts.length)
  }
  const attempts=[]
  const designs=job.calls.filter(t=>t.stage==='submit'||t.stage==='repair')
  for(const t of job.attempts) {
    const base='views/'+row.key+'-'+t.attempt+'/'
    const grade=grades?.attempts.find(s=>s.attempt===t.attempt)
    const rights=authority?.attempts.find(s=>s.attempt===t.attempt)
    if(authority){
      assert(rights)
      assert.equal(rights.candidate_sha256??null,t.candidate_sha256??null)
      const status=summary.attempts[t.attempt-1]
      assert.equal(status.code,t.code_sha256)
      assert.equal(status.sha,t.candidate_sha256??null)
      assert.equal(status.outcome,grade.outcome)
      assert.equal(status.authority.state,rights.state)
    }
    let frame=null
    if(t.candidate_sha256) {
      assert.equal(seal.artifacts[base+'candidate.ifc'],t.candidate_sha256)
      await get(d,base+'candidate.ifc',t.candidate_sha256,'bytes')
      const expected=seal.artifacts[base+'scene.json']
      assert(expected)
      if(grade){
        assert.equal(t.candidate_sha256,grade.candidate_sha256)
        if(grade.original_scene_sha256)assert.equal(expected,grade.original_scene_sha256)
      }
      frame=scene(await get(d,base+'scene.json',expected,'bytes'),t.candidate_sha256,group.original)
    }
    const code=await get(d,prefix+'code-'+t.attempt+'.py',t.code_sha256,'text')
    const {runner,measurement,self_observations,status,attempt,executed_sha256,code_sha256,candidate_ms}=t
    const tools=Object.fromEntries(Object.entries(t).filter(([k])=>/space|tool|trace|event|telemetry/.test(k)))
    attempts.push({frame,attempt,status,code,code_sha256,executed_sha256,grade,rights,runner,candidate_ms,
                   measurement,self_observations,tools,feedback:t.feedback,error:t.error})
  }
  if(!archive && designs.length>attempts.length){
    const s=summary.attempts.at(-1)
    assert.equal(s.attempt,designs.length)
    assert.equal(s.sha,null)
    attempts.push({attempt:s.attempt,frame:null,unexecuted:true,status:s.status,error:s.error,
                   response:designs.at(-1).public_response,tools:{space:s.tool}})
  }
  if(!archive)assert.equal(attempts.length,summary.attempts.length)
  const costs=job.calls.map(({stage,attempt,duration_ms,prompt_tokens,eval_count})=>
    ({stage,attempt,duration_ms,prompt_tokens,eval_count}))
  const {intent,entry,reachability,plan,status,error,duration_ms}=job
  const tools=Object.fromEntries(Object.entries(job).filter(([k])=>/space|tool|trace|event|telemetry|delivery|guest_checks|shared/.test(k)))
  group.arms.push({key:row.key,arm:row.arm,summary,intent,entry,reachability,plan,status,error,
                   duration_ms,costs,selection,attempts,tools,rule:authority?.rule})
}
for(const row of frozen.order)await primary(row)
for(const g of groups.main){
  const expected=archive?'VW':'WGT'
  assert.equal(g.arms.length,expected.length)
  g.arms.sort((a,b)=>expected.indexOf(a.arm)-expected.indexOf(b.arm))
}
async function oldPairs(){
  const lock=await get(old,'pairs/sealed.json')
  const file=(p,m)=>{assert(lock[p],p);return get(old,'pairs/'+p,lock[p],m)}
  const {jobs}=await file('inputs.json'), truth=await file('truth.json')
  async function pack(s,b){
    assert.equal(lock[s.filename],s.sha256)
    await file(s.filename,'bytes')
    return scene(await file(s.scene,'bytes'),s.sha256,b)
  }
  for(const q of jobs){
    const t=truth[q.key], original=await pack(q)
    const group={key:q.key,request:q.request,selected:q.selected_ids,original,truth:t}
    for(const side of ['positive','negative'])group[side]=await pack(q.variants[t[side]],original)
    groups.comparison.push(group)
  }
}
await oldPairs()
if(!archive){
  const r=await get(lab,'repair/summary.json')
  assert.deepEqual(r.rows,data.repair)
  assert.deepEqual((await get(lab,'comparison/summary.json')).rows,data.comparison)
  const repairMap=new Map()
  for(const row of r.rows){
    const add=async(p,id,b)=>{
      const folder='repair/'+p.slice(0,p.lastIndexOf('/')+1)
      const obs=await get(lab,folder+'measured.json')
      assert.equal(obs.sha256,id)
      await get(lab,folder+'candidate.ifc',id,'bytes')
      return scene(await get(lab,'repair/'+p,obs.scene_sha256,'bytes'),id,b)
    }
    if(!repairMap.has(row.key)){
      const original=await add(row.scene_original,row.input_sha256??null)
      const initial=await add(row.scene_before,row.before.sha256,original)
      const g={key:row.key,request:row.request,selected:row.selected_ids,original,initial,arms:[]}
      groups.repair.push(g)
      repairMap.set(row.key,g)
    }
    const g=repairMap.get(row.key)
    assert.equal(g.request,row.request)
    assert.equal(frames[g.initial].hash,row.before.sha256)
    const frame=row.scene_after?await add(row.scene_after,row.after.sha256,g.original):null
    const source=(p,h)=>p&&h?get(lab,'repair/'+p,h,'text'):null
    g.arms.push({arm:row.arm,frame,summary:row,initialCode:await source(row.code_before,row.first_code_sha256),
                 code:await source(row.code_after,row.code_sha256)})
  }
  const extra=await get(lab,'contrast/inputs.json'), proof=await get(lab,'contrast/proof.json')
  for(const q of extra.jobs){
    const truth=proof.pairs.find(t=>t.case===q.case)
    assert(truth)
    const pack=async(side,b)=>{
      await get(lab,'contrast/'+q[side],q.sha256[side],'bytes')
      const stamp=side==='source'?hashes['17/pairs/base.scene.json']:truth[side].scene
      assert(stamp)
      return scene(await get(lab,'contrast/'+q[side].replace(/\.ifc$/,'.scene.json'),stamp,'bytes'),q.sha256[side],b)
    }
    const original=await pack('source')
    groups.comparison.push({key:q.case,request:q.text,selected:q.selection,original,
      positive:await pack('positive',original),negative:await pack('negative',original),
      truth})
  }
}
for(const g of groups.comparison){
  g.reviews=data.comparison.filter(t=>(t.key??t.case)===g.key)
  assert(g.reviews.length,'unbound pair '+g.key)
}
const dictionary={
  main:'본시험 배정 한 건당 한 행. key는 군·과제·시드. 동일 원문 시드와 대조쌍을 구별한다.',
  'main.cohort':'regression 기존 29건, exposed 연구 17 공개 E 6건, fresh 동결 뒤 만든 F 12건. 군별 배정.',
  'normal / normal_met / normal_bad':'정상 전달 여부 / 권한과 IFC 용도까지 충족한 정상 전달 / 미달·필수 미확인 정상 전달. 전체 배정과 실제 전달 분모를 구별한다.',
  'first_met / first_valid_met / ever_met / selected_met':'첫 제출 / 첫 유효 IFC / 한 번 이상 / 선택된 제출의 충족 여부.',
  'selected / withheld / loss':'선택한 제출 번호 또는 null / 적합 보류 / 적합 선택 손실.',
  'blockers / reason / purpose':'남은 장애 목록 / 사유 / 용도 감사 상태.',
  'cost':'ms 총 경과, calls 호출 수, input 입력·generated 출력 토큰, inference_ms 추론, review_ms 검토, retry_ms 재시도, vm_ms 게스트 실행. 항목이 겹칠 수 있다.',
  'main[].attempts':'시도별 상태와 해시 sha, 권한 authority, 실측과 용도를 포함한 적합 met 및 기존 단독 판정 outcome.',
  repair:'같은 첫 실패에서 시작한 단회 수정. 최초 위치 오차와 비위치·보조 표본은 별도다.',
  'repair[].before / after':'원래 실패와 수정 결과의 error_m 축별 오차 및 norm_m 위치 오차 크기. 미측정은 null. lost 기존 충족 항목 손실. recovered 완전 회복 여부.',
  comparison:'같은 해석에서 양성과 단일 위반 음성의 통과 여부를 따로 판정한 행.',
  'comparison[].positive / negative / hit':'양성·음성 통과 여부 / 실제 단일 결함을 지적하고 음성을 보류했는지. G와 T의 같은 온라인 검증 경로는 한 번 평가한다.',
  'review.groups':'각 탭의 원문·선택 순서·시도·근거. main의 arms[].selection은 온라인 최종 판정, attempts[].grade는 봉인 이후 독립 판정이다.',
  'review.frames':'장면 ID별 VM 독립 검증 메시. hash는 IFC, sceneHash는 원 장면 바이트 SHA-256이다. change는 표시용 객체 데이터 해시 변화다.',
  'grade.outcome':'met 충족, partial 부분, failed 미달, unverified 미검증. no_ifc는 유효 IFC 미생성이다.',
  'grade.audited_met':'이전 기준에 용도와 보존을 추가한 결과. 최종 전달 집계는 별도 권한과 선택·종료도 대조한다.',
  'purpose.state':'aligned 용도 근거 있음, contradicted 모순, unverified 근거 부족, not_applicable 해당 없음.',
  'costs':'호출별 단계·제출 번호·소요 ms·입력/출력 토큰. 공통 조사 귀속과 물리 호출 합계를 구분한다.',
  'recount':'recount.py 전체 원문. 추출한 JSON을 recount(data)에 제공해 집계한다. 브라우저는 이 코드를 실행하지 않는다.'
}
const recount=archive?'':await get(here,'recount.py',null,'text')
const {outputFiles}=await build({entryPoints:[join(here,'view_app.js')],bundle:true,write:false,
  nodePaths:[join(root,'frontend/node_modules')],minify:true,format:'iife',legalComments:'inline'})
Object.assign(data,{review:{archive,groups,frames,hashes,frozenSha},dictionary,recount})
const doc=(await readFile(join(here,'view.html'),'utf8')).replace('<!-- records -->',
  ()=>JSON.stringify(data).replaceAll('<','\\u003c')).replace('<!-- bundle -->',
  ()=>outputFiles[0].text.replace(/<\/script/gi,'<\\/script'))
const dest=preview?tmp:out
async function save(file,raw){
  const p=join(dest,file)
  try{await writeFile(p,raw,{flag:'wx'})}
  catch(e){if(e.code!=='EEXIST')throw e;assert.equal(sha(await readFile(p)),sha(raw),file+' changed')}
}
const manifest={sha256:sha(doc),bytes:Buffer.byteLength(doc),archive,main:data.main.length,frames:Object.keys(frames).length,
                requests:groups.main.length,repairs:groups.repair.length,pairs:groups.comparison.length}
const entry=join(dest,'index.html')
if(mode==='check')assert.equal(sha(await readFile(entry)),manifest.sha256)
else await save('index.html',doc)
if(!preview)await save('manifest.json',JSON.stringify({...manifest,hashes},null,2))
if(mode!=='build'){
  const browser=await check(data,entry,tmp,save)
  if(!preview)await save('check.json',JSON.stringify({manifest,browser},null,2))
  console.log(browser)
}
console.log(manifest)
