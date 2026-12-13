// Pure local post-run reader. Bind packed data to sealed inputs, measured scenes and choices.
import assert from 'node:assert/strict'
import {sha,root,validateScene} from '../../minimal13/viewer/records.mjs'
import {lstat,readFile,realpath} from 'node:fs/promises'
import {join} from 'node:path'
export {sha,root}
export const lab=join(root,'runtime','generalization','experiment15')
const label=s=>typeof s==='string'?s.slice(0,4000):''
const MiB=1024*1024

async function bytes(file,max=16*MiB) {
  const st=await lstat(file)
  assert(st.isFile()&&st.size<=max&&await realpath(file)===file,'Invalid input '+file)
  const b=await readFile(file)
  assert.equal(b.length,st.size)
  return b
}

export async function load(archive=false) {
  const folder=archive?join(root,'runtime/generalization/experiment14'):lab
  const summary=archive?join(lab,'viewer-test','tables'):join(lab,'summary')
  const tables={},hashes={}
  for(const k of ['metrics','jobs','attempts','review_chain','calls',...(archive?[]:['intent_comparison'])]) {
    const raw=await bytes(join(summary,k+'.json'),32*MiB)
    hashes[k]=sha(raw)
    tables[k]=JSON.parse(raw)
  }
  const {metrics,jobs}=tables
  assert(metrics.complete && metrics.archive===archive)
  const lock=(await bytes(join(folder,'frozen.sha256'),256)).toString('ascii').trim().split(/\s+/)[0]
  assert.equal(lock,metrics.frozen_sha256)
  const expected=archive?60:61
  assert.equal(expected,jobs.length)
  assert.equal(expected,metrics.tasks)
  const read=async (name,hash,mode='json',limit)=>{
    const raw=await bytes(join(folder,name),limit)
    if (hash!==undefined) assert.equal(sha(raw),hash,'Hash mismatch '+name)
    return mode==='json'?JSON.parse(raw):raw
  }
  const fixed=await read('frozen.json',lock)
  const sealed=await read('sealed.json',metrics.sealed_sha256)
  assert.equal(sealed.freeze,lock)
  assert.equal(fixed.order.length,expected)
  let total=0,joined=0,submissions=0,callCount=0
  const transfer=archive?null:await read('transfer/inputs.json')
  const truth=archive?{}:await read('transfer/truth.json')
  const runs=[],bases={},seen=new Set()
  async function scene(prefix,hash,base=null,measurementHash=undefined) {
    if (base) assert(/^[0-9a-f]{64}$/.test(measurementHash))
    const m=await read(prefix+'/measured.json',measurementHash)
    assert.equal(m.sha256,hash)
    if (base) assert.equal(m.input_sha256,base.hash)
    await read(prefix+'/candidate.ifc',hash,'binary',64*MiB)
    const sceneHash=m.original_scene_sha256||m.scene_sha256
    assert(/^[0-9a-f]{64}$/.test(sceneHash))
    const data=await read(prefix+'/scene.json',sceneHash,'binary',32*MiB)
    if (m.original_scene_sha256 && m.scene_sha256) {
      const independent=await read(prefix+'/measured.scene.json',m.scene_sha256,'json',32*MiB)
      assert.deepEqual(independent,JSON.parse(data))
    }
    total+=data.length
    assert(total<=160*MiB,'Too many meshes in this report')
    return validateScene(data,m,base)
  }
  for (const item of fixed.order) {
    const {arm,seed,key,job_id:jobId,case:task}=item
    assert(/^[A-D]$/.test(arm)&&Number.isInteger(seed)&&/^(?:[1-5]|T[1-5]|N[1-8]|R1)$/.test(task))
    assert.equal(key,[arm,task,seed].join('-'))
    assert(/^[a-f0-9]{32}$/.test(jobId)&&!seen.has(key))
    seen.add(key)
    const main=Number.isInteger(task)
    const spec=main?fixed.inputs:transfer.jobs.find(q=>q.key===task)
    const request=main?spec.jobs[task-1]:spec
    const source=main?'base':task
    const prefix=main?'views/base':'transfer/baseline/'+task
    const base=bases[source]??=await scene(prefix,spec.sha256)
    const job=jobs.find(x=>x.key===key)
    const audit=tables.intent_comparison?.find(x=>x.key===key)
    const chain=tables.review_chain.filter(x=>x.key===key)
    const submitted=tables.attempts.filter(x=>x.key===key)
    const calls=tables.calls.filter(x=>x.key===key)
    const score=await read((main?'':'transfer/')+'evaluation/'+key+'.json',job.independent_score_sha256)
    const bound=async name=>{
      const file='jobs/'+jobId+'/'+name+'.json'
      const hash=sealed.jobs[file]
      assert(hash,'Missing sealed file '+file)
      return read(file,hash)
    }
    const [log,choice]=await Promise.all(['result','selection'].map(bound))
    assert.equal(log.input_sha256,spec.sha256)
    assert.equal(log.revision,spec.revision)
    assert.equal(log.request,request.request)
    assert.deepEqual(log.selected_ids,request.selected_ids)
    assert.equal(log.seed,seed)
    assert.equal(log.model.name,fixed.arms[arm].model)
    assert.equal(log.model.digest,fixed.arms[arm].digest)
    assert.equal(log.job_id,jobId)
    if (!archive && arm!=='A') {
      assert.equal(audit.job_id,jobId)
      assert.equal(audit.interpretation_seal,log.intent?.seal??null)
    }
    assert.equal(job.job_id,jobId)
    assert(!choice.verified_for_approval&&!log.verified_for_approval)
    assert.equal(job.reviews,chain.length)
    assert.equal(job.normal_met,choice.normal && job.selected_verdict==='met')
    assert.equal(job.false_normal,choice.normal && ['failed','partial'].includes(job.selected_verdict))
    assert.equal(job.normal_unverified,choice.normal && job.selected_verdict==='unverified')
    assert.equal(job.normal,choice.normal)
    assert.equal(job.selected,choice.selected)
    assert.equal(job.selection_status,choice.status)
    assert.equal(job.status,log.status)
    assert.equal(log.calls.length,calls.length)
    assert.equal(job.calls,calls.length)
    assert.equal(submitted.length,log.calls.filter(c=>['submit','repair'].includes(c.stage)).length)
    assert(submitted.length<=3)
    for (const [idx,c] of calls.entries()) {
      assert.equal(c.call,idx+1)
      assert.equal(c.stage,log.calls[idx].stage)
      assert.equal(c.request_sha256,sealed.jobs['jobs/'+jobId+'/call-'+c.call+'.json'])
      await bound('call-'+c.call)
      callCount++
    }
    const attempts=[]
    for (const line of submitted) {
      const n=line.attempt
      assert.equal(n,attempts.length+1)
      const t=log.attempts[n-1]
      const record=score.attempts.find(x=>x.attempt===n)
      if (t) {
        assert.equal(t.attempt,n)
        assert.equal(line.code_sha256,t.code_sha256)
        assert.equal(Boolean(line.view),Boolean(t.candidate_sha256))
      }
      let frame=null,checks=null
      if (line.view) {
        assert.equal(line.view,key+'-'+n)
        assert.equal(line.ifc,t.candidate_sha256)
        assert.equal(line.ifc,main?record.ifc:record.candidate_sha256)
        assert.equal(t.runner.verification.status,'passed')
        assert.equal(line.outcome,record.outcome)
        assert.equal(line.measurement_sha256,record.measurement_sha256)
        frame=await scene('views/'+line.view,line.ifc,base,line.measurement_sha256)
        checks=main?record.checks:{external:record}
      } else assert.equal(line.outcome,'failed')
      const events=chain.filter(c=>c.attempt===n)
      const review=[]
      const observations=t?.self_observations||[]
      assert.equal(events.length,observations.length)
      assert.deepEqual(events.map(e=>e.call),line.review_calls)
      for (const [j,x] of observations.entries()) {
        const e=events[j]
        assert.equal(e.job_id,jobId)
        assert.equal(e.ifc,frame.hash)
        assert.equal(e.review,j+1)
        assert.equal(e.outcome,line.outcome)
        assert.equal(e.model_action,x.action)
        assert.equal(e.effective,x.effective??x.action)
        const i=e.call,c=log.calls[i-1]
        assert.equal(c.stage,'observe')
        assert.equal(c.attempt,n)
        assert.equal(c.public_response,e.public_response)
        assert.deepEqual(e.binding,x.binding||{})
        assert.equal(log.calls[i]?.stage??null,e.next_stage)
        assert.equal(e.computed_remaining.calls,log.limits.model_calls-i)
        assert.equal(calls[i-1].request_sha256,e.call_sha256)
        if (x.control) {
          assert.equal(x.control.call??i,i)
          assert.deepEqual(x.control.remaining??null,e.remaining)
          assert.equal(x.control.actual??null,e.control_actual)
        }
        review.push({action:x.action,effective:e.effective,evidence:label(x.evidence),
          coverage:x.coverage,control:x.control,event:e})
        joined++
      }
      submissions++
      const assessment=choice.candidates.find(x=>x.attempt===n)
      if (assessment) {
        assert.equal(assessment.id,frame?.hash)
        assert.equal(assessment.base,base.hash)
      }
      attempts.push({n,score:line.outcome,frame,review,status:line.status,checks,failed:line.violated,
        failure:line.primary_failure,followup:line.follow_valid,reviewAttempted:line.review_attempted,
        noReview:line.unreviewed_reason,elapsed:line.candidate_ms,codeHash:t?.code_sha256,
        error:label(record?.error||t?.error),assessment,comparison:choice.comparisons?.find(x=>x.current===n),
        evidence:t?.measurement?.feedback,conflicts:t?.measurement?.contradictions,unknown:t?.measurement?.unknown})
    }
    const chosen=choice.selected
    if (chosen!==null) {
      assert(Number.isInteger(chosen)&&attempts[chosen-1]?.frame)
      assert.equal(attempts[chosen-1].frame.hash,choice.candidate_id)
      assert.equal(attempts[chosen-1].score,job.selected_verdict)
    }
    assert.equal(attempts.at(-1)?.score??'failed',job.verdict)
    runs.push({key,arm,seed,jobId,task,model:log.model.name,request:log.request,selectedIds:log.selected_ids,
      source,revision:spec.revision,subset:job.subset,scope:log.intent,entry:log.intent_before||log.entry,audit,
      scene:log.scene,truth:truth[task],question:log.question,clarification:job.clarification,
      flow:job.flow,missing:calls.filter(c=>c.missing_judgment),
      normalMet:job.normal_met,falseNormal:job.false_normal,unverifiedExit:job.normal_unverified,
      totals:{calls:job.calls,model:job.model_ms,vm:job.vm_ms,tokens:job.total_tokens,after:job.after_first_met_ms},
      remaining:{calls:log.limits.model_calls-log.calls.length,submissions:log.attempt_limit-attempts.length,
        generated_tokens:log.limits.generated_tokens-job.generated_tokens,
        total_tokens:log.limits.total_tokens-job.total_tokens,time_ms:log.limits.seconds*1000-job.elapsed_ms},
      attempts,status:job.status,error:label(log.error),elapsed:job.elapsed_ms,submission:job.verdict,
      selection:{chosen,score:job.selected_verdict,normal:choice.normal,status:label(choice.status),reason:label(choice.reason)}})
  }
  runs.sort((a,b)=>String(a.task).localeCompare(String(b.task))||a.seed-b.seed||a.arm.localeCompare(b.arm))
  assert.equal(joined,tables.review_chain.length)
  assert.equal(submissions,tables.attempts.length)
  assert.equal(callCount,tables.calls.length)
  return {archive,bases,runs,expected,hashes,joined,lock}
}
