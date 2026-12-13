// Post-evaluation reader only. No application imports, IFC parser, workload execution or model calls.
import assert from 'node:assert/strict'
import {sha,root,validateScene} from '../../minimal13/viewer/records.mjs'
export {sha,root}
import {lstat,readFile,realpath} from 'node:fs/promises'
import {join} from 'node:path'

const MiB=1024*1024
export const lab=join(root,'runtime','generalization','experiment14')
const label=s=>typeof s==='string'?s.slice(0,4000):''
const outcome=s=>['met','partial','failed','unverified'].includes(s)

async function bytes(file,max=16*MiB) {
  const stat=await lstat(file)
  assert(stat.isFile() && stat.size<=max && await realpath(file)===file,'Invalid input file '+file)
  const data=await readFile(file)
  assert.equal(data.length,stat.size)
  return data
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
  return {expected:fixed.order.length,list,lock,fixed}
}

export async function load(archive=false) {
  const folder=archive?join(root,'runtime/generalization/experiment13'):lab
  let total=0
  async function raw(rel,target,requireSha=false,limit=16*MiB) {
    const data=await bytes(join(folder,rel),limit)
    if (requireSha||target) assert.equal(sha(data),target,'Mismatched digest '+rel)
    return data
  }
  const read=async (...args)=>JSON.parse(await raw(...args))
  const {list,expected,lock,fixed}=await currentRows(folder,read)
  const spec=fixed.inputs
  const arms=archive?'ABCDE':'ABCD'
  assert.equal(expected,arms.length*15)
  const summary=archive?join(lab,'viewer-test','tables'):join(folder,'summary',arms+'-'+expected)
  const tables={}, hashes={}
  for (const name of ['jobs','metrics','attempts','review_chain']) {
    const rawTable=await bytes(join(summary,name+'.json'))
    tables[name]=JSON.parse(rawTable)
    hashes[name]=sha(rawTable)
  }
  assert.equal(tables.metrics.arms,arms)
  assert.equal(tables.metrics.frozen_sha256,lock)
  assert.equal(tables.metrics.complete,true)
  assert.equal(tables.jobs.length,expected)
  let joined=0, submissions=0
  assert(list.length,'No completed evaluations. Run the independent evaluator first.')
  async function scene(view,hash,base=null,measurementHash=null) {
    const path='views/'+view+'/'
    const record=await read(path+'measured.json',measurementHash,Boolean(base))
    assert.equal(record.sha256,hash)
    if (base) assert.equal(record.input_sha256,base.hash)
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
    const job=tables.jobs.find(r=>r.key===key)
    const chain=tables.review_chain.filter(r=>r.key===key)
    const submitted=tables.attempts.filter(r=>r.key===key)
    assert.equal(job.job_id,jobId)
    assert.equal(job.reviews,chain.length)
    assert.equal(submitted.length,row.attempts.length)
    assert.equal(job.normal_met,choice.normal && row.selected_verdict==='met')
    assert.equal(job.false_normal,choice.normal && ['failed','partial'].includes(row.selected_verdict))
    assert.equal(job.normal_unverified,choice.normal && row.selected_verdict==='unverified')
    for (const name of ['selected','selected_verdict','selection_status','normal','status'])
      assert.equal(row[name],job[name])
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
        assert.equal(record.view,key+'-'+n)
        assert.equal(record.ifc,t.candidate_sha256)
        assert.equal(t.runner.verification.status,'passed')
        assert.equal(record.outcome,record.checks?.verdict??'unverified')
        frame=await scene(record.view,record.ifc,base,record.measurement_sha256)
      } else assert.equal(record.outcome,'failed')
      const {checks,outcome:score,status}=record
      const line=submitted[n-1]
      assert.equal(line.job_id,jobId)
      assert.equal(line.attempt,n)
      assert.equal(line.outcome,score)
      assert.equal(line.ifc??null,frame?.hash??null)
      const events=chain.filter(c=>c.attempt===n)
      const review=[]
      assert.equal(events.length,record.self_review.length)
      assert.deepEqual(events.map(e=>e.call),line.review_calls)
      for (const [j,x] of record.self_review.entries()) {
        const event=events[j]
        assert.equal(event.job_id,jobId)
        assert.equal(event.ifc,frame.hash)
        assert.equal(event.review,j+1)
        assert.equal(event.outcome,score)
        assert.equal(event.model_action,x.action)
        assert.equal(event.effective,x.effective??x.action)
        const i=event.call
        assert(Number.isInteger(i)&&i>0&&i<=log.calls.length)
        assert.equal(log.calls[i-1].stage,'observe')
        assert.equal(log.calls[i-1].attempt,n)
        assert.equal(log.calls[i]?.stage??null,event.next_stage)
        assert.equal(event.computed_remaining.calls,log.limits.model_calls-i)
        await raw('jobs/'+jobId+'/call-'+i+'.json', event.call_sha256, true)
        if(x.control){
          assert.equal(x.control.call??i,i)
          assert.deepEqual(x.control.remaining??null,event.remaining)
          assert.equal(x.control.actual??null,event.control_actual)
        }
        for(const clause of x.coverage??[]) {
          if(Object.hasOwn(clause,'candidate')) assert.equal(clause.candidate,frame.hash)
          if(Object.hasOwn(clause,'source')) assert.equal(clause.source,base.hash)
        }
        review.push({action:x.action,effective:event.effective,evidence:label(x.evidence),
          coverage:x.coverage,control:x.control,event})
        joined++
      }
      submissions++
      const assessment=choice?.candidates?.find(x=>x.attempt===n)
      if (assessment) {
        assert.equal(assessment.id,frame?.hash)
        assert.equal(assessment.base,base.hash)
      }
      attempts.push({n,score,frame,review,status,checks,failure:line.failure_type,followup:line.follow_valid,
        reviewAttempted:line.review_attempted,noReview:line.unreviewed_reason,elapsed:record.candidate_ms,codeHash:t?.code_sha256,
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
      normalMet:job.normal_met,falseNormal:job.false_normal,unverifiedExit:job.normal_unverified,
      totals:{calls:job.calls,model:job.model_ms,vm:job.vm_ms,tokens:job.total_tokens,after:job.after_first_met_ms},
      remaining:{calls:log.limits.model_calls-log.calls.length,submissions:log.attempt_limit-attempts.length,
        generated_tokens:log.limits.generated_tokens-job.generated_tokens,
        total_tokens:log.limits.total_tokens-job.total_tokens,time_ms:log.limits.seconds*1000-row.elapsed_ms},
      attempts,status:row.status,error:label(row.agent_error),elapsed:row.elapsed_ms,submission:row.verdict,
      selection:choice&&{chosen,score:row.selected_verdict,normal:choice.normal,
        status:label(choice.status),reason:label(choice.reason)}})
  }
  runs.sort((a,b)=>a.task-b.task||a.seed-b.seed||a.arm.localeCompare(b.arm))
  assert.equal(joined,tables.review_chain.length)
  assert.equal(submissions,tables.attempts.length)
  return {archive,base,revision:spec.revision,runs,expected,hashes,joined,lock}
}
