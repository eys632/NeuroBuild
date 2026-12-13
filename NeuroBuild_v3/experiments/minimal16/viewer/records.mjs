// Read a sealed run, validated meshes and post-scoring summaries. Never parse IFC on the host.
import assert from 'node:assert/strict'
import {readFile,realpath,lstat} from 'node:fs/promises'
import {join,resolve,sep} from 'node:path'
import {sha,root,validateScene} from '../../minimal13/viewer/records.mjs'
export {sha,root}
export const lab=join(root,'runtime/generalization/experiment16')

export async function load(test=false) {
  const previous=join(root,'runtime/generalization/experiment15')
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
    hashes[(folder===lab?'16/':'15/')+rel]=id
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
  const preread=test?await read(lab,'forensic/pre.json'):[]
  const count=test?61:58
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
  async function frame(folder,id,base,digest) {
    const m=await read(trial,folder+'/measured.json',digest)
    assert.equal(m.sha256,id)
    if(base) assert.equal(m.input_sha256,base.hash)
    await read(trial,folder+'/candidate.ifc',id,'bytes')
    const hash=m.original_scene_sha256||m.scene_sha256
    assert.match(hash,/^[a-f0-9]{64}$/)
    const raw=await read(trial,folder+'/scene.json',hash,'bytes')
    if(m.original_scene_sha256&&m.scene_sha256)
      assert.deepEqual(await read(trial,folder+'/measured.scene.json',m.scene_sha256),JSON.parse(raw))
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
    const pre=test?preread.find(s=>s.key===key):j.reachability
    if(!test) {
      assert.deepEqual(pre,report.reachability)
      assert(pre&&Array.isArray(pre.reasons),key)
    }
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
        changes:a?.observed,unmet:line.unmet,measure:line.measurement_sha256,error:a?.error,
        checks:post?.checks??post?.required??null,measured:post?.values??post?.secondary??null,reviews})
    }
    const picked=stages.find(x=>x.n===choice.selected)
    if(choice.normal){
      assert.equal(j.status,'candidate_only')
      assert.equal(picked?.reviews.at(-1)?.action,'finish')
      assert.equal(picked?.reviews.at(-1)?.effective,'finish')
    }
    if(choice.selected!=null)assert(picked?.ifc && picked.ifc===choice.candidate_id)
    const reachability=test?{state:pre?.state||'archive',reasons:pre?.reasons??[],blocked:pre?.blocked??null}:pre
    runs.push({key,arm,seed,task,id,request:j.request,selected_ids:j.selected_ids,original:original.ref,
      state:{reachability,entry:j.entry??null,intent:j.intent??null,question:j.question??report.question_text,
        status:j.status,normal:choice.normal,chosen:choice.selected,verdict:report.selected_verdict,
        gates:report.selected_gates,reason:choice.reason,stop:j.stop,stage_error:report.stage_error,sha256:original.hash},
      stages})
  }
  if(!test) {
    assert.equal(runs.filter(r=>r.arm==='B').length,29)
    for(const r of runs) {
      const peer=runs.find(s=>s.arm===(r.arm==='B'?'V':'B')&&s.seed===r.seed&&s.task===r.task)
      assert.equal(peer.request,r.request)
      assert.deepEqual(peer.selected_ids,r.selected_ids)
      assert.equal(peer.original,r.original)
    }
  }
  assert.equal(attempts,lines.length)
  assert.equal(joined,events.length)
  const lock=(await read(lab,'pairs/sealed.json')).files
  async function pairFile(path,mode) {
    assert(lock[path],'Not in pair seal '+path)
    return read(lab,'pairs/'+path,lock[path],mode)
  }
  const paired=await pairFile('inputs.json'), truths=await pairFile('truth.json')
  const results=test?[]:await read(lab,'comparison/view.json')
  // Bind both post-run judgements back to the exact original-only state and
  // independently sealed candidate review, even when evaluation stopped at entry.
  const reviewSeal=test?null:await read(lab,'comparison/sealed.json')
  if(!test)assert.equal(fixed.sources['runtime/generalization/experiment16/comparison/sealed.json'],hashes['16/comparison/sealed.json'])
  const frozenFirst=test?null:await read(lab,'comparison/interpretations.json',reviewSeal.interpretations)
  const rulesSeal=await read(lab,'rules/sealed.json',reviewSeal?.rules)
  const rules=await read(lab,'rules/decisions.json',rulesSeal['decisions.json'])
  async function sourceRecord(q,variant,index,arm,display) {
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
    for(const key of ['entry','intent','reachability']) {
      assert.deepEqual(display[key]??null,before[key]??null,name+' '+key)
    }
    const all=after.attempts?.[0]?.self_observations||[]
    const last=all.at(-1)
    if(last) {
      assert.equal(last.binding.candidate,variant.sha256)
      assert.equal(last.binding.base,q.sha256)
      assert.equal(last.effective,after.status)
    }
    assert.deepEqual(display.checks??[],last?.binding.checks??[],name+' checks')
    assert.equal(Boolean(display.passed),after.status==='finish',name+' passed')
    return {pre_status:before.status,post_status:after.status,model_action:last?.action,
      effective:last?.effective,observed:last?.binding?.rights,violations:last?.binding?.violations,
      warnings:last?.binding?.warnings,error:after.error||before.error,
      source:frozenFirst[jobFile],review:reviewSeal.reviews[reviewFile]}
  }
  const pairs=[]
  if(!test)assert.equal(paired.jobs.length,results.length)
  for(const q of paired.jobs) {
    const key=q.key,expected=truths[key]
    const r=results.find(x=>x.key===key)
    if(!test) {
      assert.equal(r.request,q.request)
      assert.deepEqual(r.selected_ids,q.selected_ids)
    }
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
      if(!test) {
        assert.equal(r[side].sha256,variant.sha256)
        assert.equal(r[side].scene,'pairs/'+variant.scene)
      }
      const scene=(await pack(variant,base)).ref
      const rule=rules[key][index]
      assert.equal(rule.base,q.sha256)
      assert.equal(rule.candidate,variant.sha256)
      let result={rule}
      if(!test) {
        result={...r[side],source:{}}
        assert.equal(result.rule.passed,rule.passed)
        assert.deepEqual(result.rule.checks,rule.checks)
        for(const arm of ['B','V'])
          result.source[arm]=await sourceRecord(q,variant,index,arm,result[arm])
      }
      pair[side]={scene,truth,result}
    }
    pairs.push(pair)
  }
  return {runs,pairs,scenes,test,frozen,hashes,joined,attempts}
}
