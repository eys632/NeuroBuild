// Read a sealed run, validated meshes and post-scoring summaries. Never parse IFC on the host.
import assert from 'node:assert/strict'
import {readFile,realpath,lstat} from 'node:fs/promises'
import {existsSync} from 'node:fs'
import {join,resolve,sep} from 'node:path'
import {sha,root,validateScene} from '../../minimal13/viewer/records.mjs'
export {sha,root}
export const lab=join(root,'runtime/generalization/experiment17')

export async function load(test=false,preview=false) {
  const previous=join(root,'runtime/generalization/experiment16')
  const trial=test?previous:lab
  const hashes={}
  let total=0
  async function read(folder,rel,hash,mode='json') {
    const path=resolve(folder,rel)
    assert(path.startsWith(folder+sep) && await realpath(path)===path,'Unsafe file '+rel)
    const st=await lstat(path)
    assert(st.isFile() && st.size<64*1024*1024)
    const raw=await readFile(path)
    assert.equal(raw.length,st.size)
    const id=sha(raw)
    if(hash!==undefined) assert.equal(id,hash,rel)
    hashes[(folder===lab?'17/':folder===root?'repo/':'16/')+rel]=id
    return mode==='json'?JSON.parse(raw):raw
  }
  const fixed=await read(trial,'frozen.json')
  const frozen=sha(await read(trial,'frozen.json',undefined,'bytes'))
  assert.equal((await read(trial,'frozen.sha256',undefined,'bytes')).toString().trim().split(/\s+/)[0],frozen)
  const seal=await read(trial,'sealed.json')
  assert.equal(seal.freeze,frozen)
  const jobs=await read(trial,'summary/jobs.json')
  const lines=await read(trial,'summary/attempts.json')
  const events=await read(trial,'summary/review_chain.json')
  const transfer=await read(trial,'transfer/inputs.json')
  const count=test?58:70
  assert.equal(jobs.length,count)
  assert.equal(fixed.order.length,count)
  const scenes={}
  function addScene(raw,m,base) {
    const frame=validateScene(raw,m,base)
    frame.ref=sha(JSON.stringify([frame.hash,frame.sceneHash,base?.hash]))
    assert(frame.items.length>0,'No geometry')
    if(!scenes[frame.ref]){
      total+=raw.length
      assert(total<=200*1024*1024)
      scenes[frame.ref]=frame
    } else assert.equal(scenes[frame.ref].hash,frame.hash)
    return frame
  }
  async function frame(folder,id,base,digest,owner=trial,source=base?.hash) {
    const m=await read(owner,folder+'/measured.json',digest)
    assert.equal(m.sha256,id)
    if(source) assert.equal(m.input_sha256,source)
    await read(owner,folder+'/candidate.ifc',id,'bytes')
    const hash=m.original_scene_sha256||m.scene_sha256
    assert.match(hash,/^[a-f0-9]{64}$/)
    const raw=await read(owner,folder+'/scene.json',hash,'bytes')
    if(m.original_scene_sha256&&m.scene_sha256)
      assert.deepEqual(await read(owner,folder+'/measured.scene.json',m.scene_sha256),JSON.parse(raw))
    return addScene(raw,m,base)
  }
  const runs=[],bases=new Map()
  let joined=0,attempts=0
  for(const item of fixed.order) {
    const {key,arm,seed,case:task,job_id:id}=item
    assert.equal(key,[arm,task,seed].join('-'))
    assert.match(id,/^[0-9a-f]{32}$/)
    assert(!runs.some(r=>r.key===key))
    const report=jobs.find(j=>j.key===key)
    assert.equal(report.job_id,id)
    const bound=async name=>{
      const rel='jobs/'+id+'/'+name+'.json'
      assert(seal.jobs[rel],rel)
      return read(trial,rel,seal.jobs[rel])
    }
    const j=await bound('result'),choice=await bound('selection')
    const main=item.subset==='main'
    const spec=main?fixed.inputs:transfer.jobs.find(r=>r.key===task)
    const q=main?spec.jobs[task-1]:spec
    assert.equal(j.job_id,id)
    assert.equal(j.input_sha256,spec.sha256)
    assert.equal(j.request,q.request)
    assert.equal(j.revision,spec.revision)
    assert.equal(j.seed,seed)
    assert.equal(j.model.digest,fixed.arms[arm].digest)
    assert.deepEqual(j.selected_ids,q.selected_ids)
    assert(!choice.verified_for_approval&&!j.verified_for_approval)
    assert.equal(choice.normal,report.normal)
    assert.equal(choice.selected,report.selected)
    assert.equal(j.status,report.status)
    const path=main?'views/base':'transfer/baseline/'+task
    if(!bases.has(path)) bases.set(path,await frame(path,spec.sha256))
    const original=bases.get(path)
    const scoreFile=report.independent_file||((main?'':'transfer/')+'evaluation/'+key+'.json')
    const evaluated=await read(trial,scoreFile,report.independent_score_sha256)
    const pre=j.reachability
    assert.deepEqual(pre,report.reachability)
    assert(pre&&Array.isArray(pre.reasons),key)
    const stages=[]
    for(const line of lines.filter(x=>x.key===key)){
      const n=line.attempt
      assert.equal(n,stages.length+1)
      const a=j.attempts[n-1]
      const post=evaluated.attempts.find(s=>s.attempt===n)
      assert.equal(Boolean(line.view),Boolean(a?.candidate_sha256),key+' candidate')
      let scene=null
      if(line.view) {
        assert.equal(line.view,key+'-'+n)
        assert.equal(line.ifc,a.candidate_sha256)
        assert.equal(line.ifc,main?post.ifc:post.candidate_sha256)
        assert.equal(post.outcome,line.outcome)
        assert.equal(post.measurement_sha256,line.measurement_sha256)
        assert.equal(a.runner.verification.status,'passed')
        scene=(await frame('views/'+line.view,line.ifc,original,line.measurement_sha256)).ref
      }
      const chain=events.filter(e=>e.key===key&&e.attempt===n)
      const observations=a?.self_observations||[]
      assert.equal(chain.length,observations.length)
      const reviews=observations.map((obs,i)=>{
        const e=chain[i]
        assert.equal(e.model_action,obs.action)
        assert.equal(e.effective,obs.effective??obs.action)
        assert.deepEqual(e.binding,obs.binding||{})
        assert.equal(e.ifc,line.ifc)
        joined++
        return {action:obs.action,effective:e.effective,call:e.call,reason:e.reason,actual:e.actual,
          evidence:obs.evidence,binding:obs.binding||{},control:obs.control}
      })
      attempts++
      stages.push({n,status:line.status,scene,ifc:line.ifc??null,score:line.outcome,code:line.code_sha256,
        delta:line.measured_delta,changes:a?.observed,unmet:line.unmet,measure:line.measurement_sha256,error:a?.error,
        checks:post?.checks??post?.required??null,measured:post?.values??post?.secondary??null,reviews})
    }
    const picked=stages.find(x=>x.n===choice.selected)
    if(choice.normal){
      assert.equal(j.status,'candidate_only')
      assert.equal(picked?.reviews.at(-1)?.action,'finish')
      assert.equal(picked?.reviews.at(-1)?.effective,'finish')
    }
    if(choice.selected!=null)assert(picked?.ifc && picked.ifc===choice.candidate_id)
    const reachability=pre
    runs.push({key,arm,seed,task,id,request:j.request,selected_ids:j.selected_ids,original:original.ref,
      subset:item.subset,cost:{calls:report.calls,elapsed_ms:report.elapsed_ms,model_ms:report.model_ms,
        vm_ms:report.vm_ms,prompt_tokens:report.prompt_tokens,generated_tokens:report.generated_tokens},
      state:{reachability,entry:j.entry??null,intent:j.intent??null,question:j.question??report.question_text,
        status:j.status,normal:choice.normal,chosen:choice.selected,verdict:report.selected_verdict,
        gates:report.selected_gates,reason:choice.reason,stop:j.stop,stage_error:report.stage_error,sha256:original.hash},
      stages})
  }
  if(!test) {
    assert.equal(runs.filter(r=>r.arm==='W').length,35)
    for(const r of runs) {
      const peer=runs.find(s=>s.arm===(r.arm==='W'?'V':'W')&&s.seed===r.seed&&s.task===r.task)
      assert.equal(peer.request,r.request)
      assert.deepEqual(peer.selected_ids,r.selected_ids)
      assert.equal(peer.original,r.original)
    }
  }
  assert.equal(attempts,lines.length)
  assert.equal(joined,events.length)
  const lock=await read(lab,'pairs/sealed.json')
  async function pairFile(path,mode) {
    assert(lock[path],'Not in pair seal '+path)
    return read(lab,'pairs/'+path,lock[path],mode)
  }
  const paired=await pairFile('inputs.json'), truths=await pairFile('truth.json')
  const reviewed=!test||existsSync(join(lab,'comparison/summary.json'))
  const results=reviewed?(await read(lab,'comparison/summary.json')).rows:[]
  const reviewSeal=reviewed?await read(lab,'comparison/sealed.json'):null
  if(!test)assert.equal(fixed.sources['runtime/generalization/experiment17/comparison/sealed.json'],hashes['17/comparison/sealed.json'])
  const frozenFirst=reviewed?await read(lab,'comparison/interpretations.json',reviewSeal.interpretations):null
  async function sourceRecord(q,variant,index,arm,passed) {
    const name=arm+'-'+q.key
    const jobFile='jobs/'+name+'/result.json'
    const reviewFile='reviews/'+name+'-'+index+'/result.json'
    assert(frozenFirst[jobFile] && reviewSeal.reviews[reviewFile])
    const before=await read(lab,'comparison/'+jobFile,frozenFirst[jobFile])
    const after=await read(lab,'comparison/'+reviewFile,reviewSeal.reviews[reviewFile])
    assert.equal(after.prior,frozenFirst[jobFile])
    assert.equal(after.candidate_sha256,variant.sha256)
    for(const data of [before,after]) {
      assert.equal(data.request,q.request)
      assert.deepEqual(data.selected_ids,q.selected_ids)
      assert.equal(data.input_sha256,q.sha256)
    }
    const all=after.attempts?.[0]?.self_observations||[]
    const last=all.at(-1)
    if(last) {
      assert.equal(last.binding.candidate,variant.sha256)
      assert.equal(last.binding.base,q.sha256)
      assert.equal(last.effective,after.status)
    }
    assert.equal(Boolean(passed),after.status==='finish',name+' passed')
    return {pre_status:before.status,post_status:after.status,model_action:last?.action,
      passed,checks:last?.binding?.checks??[],binding:last?.binding,entry:before.entry,
      intent:before.intent,reachability:before.reachability,
      effective:last?.effective,observed:last?.binding?.rights,violations:last?.binding?.violations,
      warnings:last?.binding?.warnings,error:after.error||before.error,
      source:frozenFirst[jobFile],review:reviewSeal.reviews[reviewFile]}
  }
  const pairs=[]
  if(reviewed)assert.equal(paired.jobs.length*2,results.length)
  for(const q of paired.jobs) {
    const key=q.key,expected=truths[key]
    async function pack(row,base) {
      assert.equal(lock[row.filename],row.sha256)
      await pairFile(row.filename,'bytes')
      const probe=await pairFile(row.filename.replace(/[^/]+$/,'observation.json'))
      assert.equal(probe.sha256,row.sha256)
      assert.equal(probe.scene_sha256,lock[row.scene])
      return addScene(await pairFile(row.scene,'bytes'),{sha256:row.sha256},base)
    }
    const base=await pack(q)
    const pair={key,request:q.request,selected_ids:q.selected_ids,original:base.ref,defect:expected.defect}
    for(const side of ['positive','negative']) {
      const index=expected[side]
      const variant=q.variants[index]
      const truth=expected.observations[index]
      assert.equal(truth.sha256,variant.sha256)
      assert.equal(truth.passed,side==='positive')
      const scene=(await pack(variant,base)).ref
      const result={source:{}}
      if(reviewed) for(const arm of ['V','W']){
        const row=results.find(t=>t.key===key&&t.arm===arm)
        assert(row,key+arm)
        assert.equal(row.positive_index,expected.positive)
        assert.equal(row.defect,expected.defect)
        const data=await sourceRecord(q,variant,index,arm,row[side])
        result.source[arm]=data
        result[arm]={passed:data.passed,checks:data.checks,reachability:data.reachability,
          reasons:[...(data.warnings||[]),...(data.violations||[])],
          hit:row.hit,defect:row.defect,reason:row.reason[index]}
      }
      pair[side]={scene,truth,result}
    }
    pairs.push(pair)
  }
  const summary=await read(trial,'summary/metrics.json')
  assert.equal(summary.frozen_sha256,frozen)
  assert.equal(summary.sealed_sha256,hashes[(test?'16/':'17/')+'sealed.json'])
  const differences=await read(trial,'summary/pairs.json')
  assert.equal(differences.length*2,runs.length)
  for(const r of runs) {
    const d=differences.find(x=>x.before===r.key||x.after===r.key)
    assert.equal(d.case,r.task)
    assert.equal(d.seed,r.seed)
    assert.equal(d.input_sha256,r.state.sha256)
    r.difference=d
  }
  const main=test?[]:await read(lab,'summary/comparison.json')
  const replay=await read(lab,'replay/rows.json')
  const pre=await read(lab,'replay/prior-policy.json',(await read(lab,'replay/commitment.json')).hash)
  const physical=await read(lab,'forensic/reconstruction.json')
  assert.equal(replay.filter(r=>!r.key.startsWith('V-P')).length,36)
  assert.equal(replay.length,56)
  assert.deepEqual(replay.map(({met,...r})=>r),pre)
  for(const row of replay) {
    const prior=physical.find(x=>x.key===row.key)
    assert.equal(row.met,prior.met)
    assert.equal(row.candidate,prior.candidate)
    assert.equal(row.base,prior.base)
  }
  const grades=await read(lab,'repair/grades.sha256.json')
  const fixes=await read(lab,'repair/summary.json',grades['summary.json'])
  const repairSeal=await read(lab,'repair/sealed.json',grades['sealed.json'])
  const inputs=await read(lab,'repair/frozen.json',repairSeal.files['frozen.json'])
  assert.equal(fixes.rows.length,18)
  for(const r of fixes.rows){
    const input='inputs/'+r.key+'.json'
    const q=await read(lab,'repair/'+input,inputs.files[input])
    assert.equal(q.candidate_sha256,r.before.candidate)
    const before='views/'+q.origin+'-1'
    assert(inputs.prior[before+'/measured.json'])
    const prior=await frame(before,r.before.candidate,null,inputs.prior[before+'/measured.json'],previous,q.input_sha256)
    r.from=prior.ref
    if(r.after) {
      const path='views/'+r.job_id+'-1'
      assert.equal(repairSeal.files[path+'/candidate.ifc'],r.after.candidate)
      r.to=(await frame('repair/'+path,r.after.candidate,prior,grades[path+'/measured.json'],lab,q.input_sha256)).ref
    }
    r.request=q.payload.request
    r.selected_ids=q.payload.selected_guids
    r.auxiliary=q.auxiliary
    r.feedback=r.arm==='residual'?q.increment:null
  }
  const hasTalk=!test||existsSync(join(lab,'dialogue/summary.json'))
  const talk=hasTalk?await read(lab,'dialogue/summary.json'):{rows:[]}
  if(hasTalk){
    const seal=await read(lab,'dialogue/sealed.json',talk.seal)
    assert.equal(talk.rows.length,50)
    for(const r of talk.rows.filter(x=>x.resumed)){
      const path='resume/'+r.id+'/timeline.json'
      assert(seal.resumes[path])
      assert.deepEqual(r.timeline,await read(lab,'dialogue/'+path,seal.resumes[path]))
    }
  }
  const deliveries=test?[]:await read(lab,'summary/deliveries.json')
  if(!test){
    assert.equal(deliveries.length,runs.filter(x=>x.state.normal).length)
    for(const d of deliveries){
      const r=runs.find(x=>x.key===d.key)
      assert(r.state.normal)
      assert.equal(d.request,r.request)
      assert.equal(d.ifc,r.stages.find(x=>x.n===r.state.chosen)?.ifc)
    }
  }
  const path='docs/autonomous/generalization/'+(preview?'16_delivery_reachability':'17_object_evidence_and_repair')+'.md'
  const report=(await read(root,path,undefined,'bytes')).toString('utf8')
  return {runs,pairs,scenes,test,frozen,hashes,joined,attempts,main,report,preview,
      replay,repair:fixes.rows,dialogue:talk.rows,deliveries}

}
