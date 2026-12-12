// Post-evaluation reader only. No application imports, IFC parser, workload execution or model calls.
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {lstat,readFile,realpath} from 'node:fs/promises'
import {join,resolve} from 'node:path'

const MiB=1024*1024
export const sha = bytes=>createHash('sha256').update(bytes).digest('hex')
export const root=resolve(import.meta.dirname,'../../..')
export const lab=join(root,'runtime','generalization','experiment13')
const label=s=>typeof s==='string'?s.slice(0,4000):''
const xyz=n=>Number.isFinite(n)&&Math.abs(n)<=1e9
const outcome=s=>['met','partial','failed','unverified'].includes(s)
const optional=async path=>lstat(path).catch(e=>{if(e.code==='ENOENT')return null;throw e})

async function bytes(file,max=16*MiB) {
  const stat=await lstat(file)
  assert(stat.isFile() && stat.size<=max && await realpath(file)===file,'Invalid input file '+file)
  const data=await readFile(file)
  assert.equal(data.length,stat.size)
  return data
}

export function validateScene(raw,measured,base=null) {
  const {objects}=JSON.parse(raw)
  assert(Array.isArray(objects) && objects.length<=300)
  let verticesCount=0,indicesCount=0
  const ids=new Set()
  const items=objects.map(({id,name,kind,x,y,z,rotation=0,mesh:{vertices,indices}})=>{
    assert(typeof id==='string' && id.length && id.length<=256 && !ids.has(id))
    ids.add(id)
    assert([x,y,z,rotation].every(xyz))
    assert(Array.isArray(vertices) && (verticesCount+=vertices.length)<=450000 &&
      vertices.length>=9 && vertices.length%3===0 && vertices.every(xyz))
    assert(Array.isArray(indices) && (indicesCount+=indices.length)<=300000 &&
      indices.length>=3 && indices.length%3===0 &&
      indices.every(i=>Number.isInteger(i) && i>=0 && i<vertices.length/3))
    const hash=sha(JSON.stringify([x,y,z,rotation,vertices,indices]))
    const prev=base?.items.find(o=>o.id===id)
    const change=!base ? null : !prev ? 'added' : hash!==prev.hash ? 'changed' : null
    return {id,name:label(name).slice(0,150),hash,change,kind:['wall','furniture','floor'].includes(kind)?kind:'other',
      x,y,z,rotation,vertices,indices}
  })
  return {hash:measured.sha256,sceneHash:sha(raw),items,removed:base?.items.filter(o=>!ids.has(o.id)).map(o=>o.id)||[],
    metrics:{items:measured.items,overlap:measured.overlap_old,outside:measured.outside,faces:measured.faces,
      newSolids:measured.new_solids,missing:measured.missing,unverified:measured.unverified}}
}

async function archiveRows(read) {
  const list=[]
  for (const arm of 'ABCD') {
    const data=await read(arm+'/counts.json')
    for (const r of data.cases) {
      const log=await read(arm+'/jobs/'+r.job_id+'/result.json')
      const attempts=[...r.attempts]
      if (attempts.length<r.submissions) attempts.push({
        attempt:r.submissions,status:r.status,error:r.agent_error,outcome:'failed',not_executed:true,
      })
      list.push({row:{...r,attempts,key:arm+'-'+r.case+'-101',arm,seed:101},log,choice:null})
    }
  }
  return {expected:list.length,list}
}

async function currentRows(folder,read) {
  const lock=(await bytes(join(folder,'frozen.sha256'),128)).toString('ascii').trim()
  const fixed=await read('frozen.json',lock,true)
  const list=[],seen=new Set()
  assert(Array.isArray(fixed.order) && fixed.order.length<=150)
  for (const job of fixed.order) {
    const {arm,seed,key,job_id:id}=job
    assert(/^[A-E]$/.test(arm)&&Number.isInteger(seed)&&Number.isInteger(job.case))
    assert.equal(key,[arm,job.case,seed].join('-'))
    assert(/^[a-f0-9]{32}$/.test(id)&&!seen.has(key))
    seen.add(key)
    const file='evaluation/'+key+'.json'
    if (!await optional(join(folder,file))) continue
    const row=await read(file)
    for (const field of ['key','job_id','arm','seed','case']) assert.equal(row[field],job[field])
    const paths=['frozen.json','jobs/'+id+'/result.json','jobs/'+id+'/selection.json']
    const values=[row.frozen_sha256,row.result_sha256,row.selection_sha256]
    const [,log,choice]=await Promise.all(paths.map((p,i)=>read(p,values[i],true)))
    assert.equal(log.model.name,fixed.arms[arm].model)
    assert.equal(log.model.digest,fixed.arms[arm].digest)
    assert.equal(row.selected,choice.selected)
    assert.equal(row.selection_status,choice.status)
    assert.equal(row.normal,choice.normal)
    assert.equal(choice.verified_for_approval,false)
    assert.equal(row.status,log.status)
    assert.equal(row.request,log.request)
    assert.deepEqual(row.selected_ids,log.selected_ids)
    assert.equal(log.seed,seed)
    assert(!log.verified_for_approval)
    list.push({row,log,choice})
  }
  return {expected:fixed.order.length,list}
}

export async function load(archive=false) {
  const folder=archive?join(root,'runtime/generalization/experiment12'):lab
  const sealed=archive?JSON.parse(await bytes(join(folder,'evidence-sha256.json'))):null
  let total=0
  async function raw(rel,target,requireSha=false,limit=16*MiB) {
    const data=await bytes(join(folder,rel),limit)
    if (sealed) target=sealed['runtime/generalization/experiment12/'+rel]
    if (sealed||requireSha||target) assert.equal(sha(data),target,'Mismatched digest '+rel)
    return data
  }
  const read=async (...args)=>JSON.parse(await raw(...args))
  const spec=await read('inputs.json')
  const {list,expected}=archive?await archiveRows(read):await currentRows(folder,read)
  assert(list.length,'No completed evaluations. Run the independent evaluator first.')
  async function scene(view,hash,base=null,measurementHash=null) {
    const path='views/'+view+'/'
    const record=await read(path+'measured.json',measurementHash,Boolean(base))
    assert.equal(record.sha256,hash)
    if (base&&!archive) assert.equal(record.input_sha256,base.hash)
    // IFC bytes are hashed, never parsed. Render only the independent scene with the matching digest.
    assert.equal(sha(await raw(path+'candidate.ifc',hash,true,64*MiB)),hash)
    const data=await raw(path+'scene.json',record.scene_sha256,true,32*MiB)
    total+=data.length
    assert(total<=100*MiB,'Too many triangles in this report')
    return validateScene(data,record,base)
  }
  const base=await scene('base',spec.sha256)
  const runs=[]
  for (const {row,log,choice} of list) {
    const {arm,seed,key,job_id:jobId,case:task}=row
    const subject=spec.jobs[task-1]
    assert.equal(log.job_id,jobId)
    assert.equal(log.input_sha256,spec.sha256)
    assert.equal(log.revision,spec.revision)
    assert.equal(log.request,subject.request)
    assert.deepEqual(log.selected_ids,subject.selected_ids)
    assert(row.attempts.length<=3 && outcome(row.verdict))
    const attempts=[]
    for (const record of row.attempts) {
      const n=record.attempt
      assert.equal(n,attempts.length+1)
      const t=log.attempts[n-1]
      assert(t || record.not_executed)
      assert(outcome(record.outcome))
      if (t) {
        assert.equal(t.attempt,n)
        assert.equal(record.code_sha256??record.sha256,t.code_sha256)
        assert.equal(Boolean(record.view),Boolean(t.candidate_sha256))
        assert.deepEqual(record.self_review??[],t.self_observations??[])
      }
      let frame=null
      if (record.view) {
        assert.equal(record.view,(archive?arm+'-'+task:key)+'-'+n)
        assert.equal(record.ifc,t.candidate_sha256)
        assert.equal(t.runner.verification.status,'passed')
        assert.equal(record.outcome,record.checks?.verdict??'unverified')
        frame=await scene(record.view,record.ifc,base,record.measurement_sha256)
      } else assert.equal(record.outcome,'failed')
      const {checks,outcome:score,status}=record
      const review=(record.self_review||[]).map(x=>({
        action:label(x.action),effective:label(x.effective||x.action),evidence:label(x.evidence),
      }))
      const assessment=choice?.candidates?.find(x=>x.attempt===n)
      if (assessment) {
        assert.equal(assessment.id,frame?.hash)
        assert.equal(assessment.base,base.hash)
      }
      attempts.push({n,score,frame,review,status,checks,elapsed:record.candidate_ms,codeHash:t?.code_sha256,
        error:label(record.error),assessment,comparison:choice?.comparisons?.find(x=>x.current===n),
        evidence:t?.measurement?.feedback,conflicts:t?.measurement?.contradictions,unknown:t?.measurement?.unknown})
    }
    const chosen=choice?.selected??null
    if (chosen!==null) {
      assert(Number.isInteger(chosen)&&attempts[chosen-1]?.frame)
      assert.equal(attempts[chosen-1].frame.hash,choice.candidate_id)
      assert.equal(attempts[chosen-1].score,row.selected_verdict)
    }
    assert.equal(attempts.at(-1)?.score??'failed',row.verdict)
    runs.push({key,arm,seed,jobId,task,model:log.model.name,request:log.request,selectedIds:log.selected_ids,
      attempts,status:row.status,error:label(row.agent_error),elapsed:row.elapsed_ms,submission:row.verdict,
      selection:choice&&{chosen,score:row.selected_verdict,normal:choice.normal,
        status:label(choice.status),reason:label(choice.reason)}})
  }
  runs.sort((a,b)=>a.task-b.task||a.seed-b.seed||a.arm.localeCompare(b.arm))
  return {archive,base,revision:spec.revision,runs,expected}
}

// Compare the recorded experiment 13 review-only calls against the sealed experiment 12 scenes.
export async function attachJudgments(data) {
  assert(data.archive)
  const folder=join(lab,'judgment')
  const {model,order}=JSON.parse(await bytes(join(folder,'protocol.json')))
  assert(Array.isArray(order) && order.length<=120)
  const frames=new Map()
  for (const run of data.runs) for (const t of run.attempts) {
    if (t.frame) frames.set([run.arm,run.task,t.n].join('-'),{t,run})
  }
  let completed=0
  const seen=new Set()
  for (const [tag,variant,hash] of order) {
    assert(frames.has(tag)&&['old','rename','review','detailed'].includes(variant))
    assert(!seen.has(tag+variant))
    seen.add(tag+variant)
    const {t,run}=frames.get(tag)
    const file=join(folder,tag,variant+'.json')
    if (!await optional(file)) continue
    const record=JSON.parse(await bytes(file))
    assert.equal(record.digest,model)
    assert.equal(record.body.model,'qwen3-coder:30b')
    assert.equal(sha(JSON.stringify(record.body)),hash)
    const payload=JSON.parse(record.body.messages[1].content)
    assert.equal(payload.request??payload.payload_request,run.request)
    assert.deepEqual(payload.selected,run.selectedIds)
    const evidence=payload.execution
    if (run.arm==='A' && variant!=='detailed') {
      // Original A observations have no candidate ID. Bind them via the actual submitted code.
      assert.equal(sha(evidence.code),t.codeHash)
    } else assert.equal(evidence.current_candidate??evidence.discarded,t.frame.hash)
    t.judgments??={}
    t.judgments[variant]={action:label(record.action),evidence:label(record.evidence),
      error:label(record.error),duration:record.duration_ms,hash}
    completed++
  }
  data.judgment={model,expected:order.length,completed}
}
