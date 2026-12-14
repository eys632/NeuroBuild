// Review the generated HTML in a fresh local Chrome profile. Network requests are intercepted.
import {isDeepStrictEqual} from 'node:util'
import {mkdir, readFile, writeFile} from 'node:fs/promises'
import {resolve, dirname, join} from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
import {startBrowser, until} from '../../scripts/sandbox/loopback_browser.mjs'

const here=dirname(fileURLToPath(import.meta.url))
const source=resolve(process.argv[2]||join(here,'../../runtime/foundations/04/view.json'))
const html=join(dirname(source),'review/index.html')
const out=join(dirname(source),'viewer-check-'+Date.now())
await mkdir(out,{recursive:true})
console.log(out)
const data=JSON.parse((await readFile(source,'utf8')).replace(/^\uFEFF/,''))
const embedded=(await readFile(html,'utf8')).match(/<script id="records" type="application\/json">([\s\S]+?)<\/script>/)
assert.ok(embedded,'embedded data missing')
assert.ok(isDeepStrictEqual(JSON.parse(embedded[1]),data),'embedded records differ from view.json')
const browser=await startBrowser(out,'http://127.0.0.1:1')
const {send,evaluate}=browser
const grab=async name=>{
  const {data}=await send('Page.captureScreenshot',{format:'png'})
  await writeFile(join(out,name+'.png'),Buffer.from(data,'base64'))
}
const q=selector=>'document.querySelector('+JSON.stringify(selector)+')'
const frame=()=>evaluate('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(document.body.dataset.draw))))')
const change=async (sel,value)=>{
  await evaluate('(()=>{const el='+q(sel)+'; el.value='+JSON.stringify(value)+'; el.dispatchEvent(new Event("change"))})()')
  await frame()
}
const click=async sel=>{await evaluate(q(sel)+'.click()');await frame()}
const txt=sel=>evaluate(q(sel)+'.textContent')
const cols=['F1','F2','F3']
const widths=[1366,1120,880,760,390,320]
const ids=[...new Set(data.cases.map(c=>c.id))]
let steps=0,missing=0,unmeasured=0,shapes=0,checked=0,metrics=0
try{
  await send('Page.navigate',{url:pathToFileURL(html).href})
  await until(async()=>{
    assert.deepEqual(browser.exceptions,[])
    return evaluate('!!document.body?.dataset.draw')
  },'first render',90000)
  assert.equal(await evaluate(q('#notice')+'.hidden'),!data.demo)
  assert.equal(await evaluate('document.querySelectorAll(".card").length'),6)
  assert.equal(await evaluate('document.scripts.length'),2)
  assert.equal(await evaluate('!!document.body.dataset.pwned || !!document.querySelector("#commands img, #prompt img, #commands svg")'),false)
  assert.equal(await evaluate('[...document.querySelectorAll(".view canvas")].every(el=>{const {width:w,height:h}=el; const d=el.getContext("2d").getImageData(0,0,w,h).data; return d.some((v,i)=>i%4===3&&v>128)})'),true)
  await grab('overview')
  const first=await evaluate('['+q('#case')+'.value,'+q('#seed')+'.value,'+q('#step')+'.value]')
  const selected=data.cases.find(c=>ids[+first[0]]===c.id&&String(c.seed)===first[1])
  const firstBreak=(c,step)=>cols.some(f=>{
    const r=c.runs[f].steps
    return r.start?.pass===true&&!!r.start.mesh&&r[step]?.pass===false&&!!r[step].mesh&&!!r[step].metrics?.length
  })
  const hasBreak=data.cases.some(c=>c.steps.some(s=>firstBreak(c,s.id)))
  assert.equal(await evaluate(q('#contrast')+'.disabled'),!hasBreak)
  if(hasBreak)assert.ok(firstBreak(selected,first[2]))
  else{
    const intact=(c,step)=>cols.some(f=>{
      const r=c.runs[f].steps
      return step!=='start'&&r.start?.pass===true&&!!r.start.mesh&&r[step]?.pass===true&&
        !!r[step].mesh&&!!r[step].metrics?.length
    })
    if(data.cases.some(c=>c.steps.some(s=>intact(c,s.id))))assert.ok(intact(selected,first[2]))
  }
  for(const f of cols){
    await click('.column[data-format='+f+'] .open')
    const raw=selected.runs[f].code
    assert.ok(!raw||await txt('#modal pre')===raw,f+' dialog text mismatch')
    await click('dialog button')
  }
  await click('#help')
  await click('dialog button')
  await click('#plus')
  assert.equal(await txt('#reset'),'120%')
  await click('#minus')
  if(!await evaluate(q('#overlay')+'.disabled')){
    await click('#overlay')
    assert.equal(await evaluate(q('#before')+'.hidden'),false)
    await click('#overlay')
  }
  for(const k of ['front','side','top','iso'])await click('#pose [data-key='+k+']')
  await click('#reset')
  await click('#mode [data-key=diag]')
  for(const f of cols){
    const row=data.summary[f]
    const actual=await evaluate('[...document.querySelectorAll("#diag tr[data-format='+f+'] td")].slice(1).map(t=>t.textContent)')
    assert.deepEqual(actual,[row.success+' / 36',row.relation+' / 18',row.numeric+' / 18',row.copy+' / 6'])
  }
  if(data.reading?.length){
    const actual=await evaluate('(()=>{const s=document.querySelector("#diag select");return [...s.options].map(o=>{s.value=o.value;s.onchange();return [...document.querySelectorAll("#diag pre")].map(p=>p.textContent)})})()')
    assert.deepEqual(actual,data.reading.map(r=>[r.question,r.response,JSON.stringify(r.answer)]))
  }
  await grab('diagnostics')
  await click('#mode [data-key=study]')
  if(!await evaluate(q('#contrast')+'.disabled'))await click('#contrast')
  const visible=()=>{
    const own=(el,selector)=>el.querySelector(selector)
    const listing=[]
    for(const col of document.querySelectorAll('.column')){
      for(const node of col.querySelectorAll('.card')){
        node.click()
        const counts=[...document.querySelectorAll('#metrics .metrics')].map(c=>c.querySelectorAll('tbody tr').length)
        listing.push({format:col.dataset.format, step:node.dataset.step, status:own(node,'.tag').textContent,
          mesh:!!own(node,'canvas'), missing:own(node,'.missing')?.textContent, count:counts[node.dataset.slot==='start'?0:1]})
      }
    }
    return listing
  }
  for(const [i,c] of data.cases.entries()){
    await change('#case',ids.indexOf(c.id))
    await change('#seed',c.seed)
    const options=await evaluate('[...document.querySelectorAll("#step option")].map(o=>[o.value,o.textContent])')
    assert.deepEqual(options,c.steps.filter(s=>s.id!=='start').map(s=>[s.id,s.label]))
    assert.ok(await txt('#prompt')===c.request,'prompt mismatch in case '+i)
    for(const f of cols){
      const raw=await evaluate(q('#commands [data-format='+f+'] pre')+'?.textContent || ""')
      assert.ok(raw===c.runs[f].code,'raw response mismatch in case '+i+' '+f)
      const stage=await txt('.column[data-format='+f+'] .stage-line')
      assert.ok(c.runs[f].pass?stage==='전체 충족':stage.includes(c.runs[f].stage))
      checked++
    }
    // Reuse the actual controls. Exercise all step and format combinations without
    // waiting for the GPU after every click. A complete frame is drawn for each case.
    const rows=await evaluate('(()=>{const list=[];const s='+q('#step')+
      ';for(const opt of s.options){s.value=opt.value;s.dispatchEvent(new Event("change"));list.push(...('+visible.toString()+')())}return list})()')
    await frame()
    const found=new Set()
    for(const row of rows){
      const key=row.format+'/'+row.step
      if(found.has(key))continue
      found.add(key)
      const obs=c.runs[row.format].steps[row.step]
      const count=obs?.metrics?.length||0
      const status=!obs?'미실행':!count?'미측정':obs.pass===true?'충족':obs.pass===false?'미달':'미판정'
      assert.equal(row.status,status,key)
      assert.equal(row.count,count,key)
      assert.equal(row.mesh,!!obs?.mesh?.f?.length,key)
      if(!row.mesh)assert.ok(row.missing.includes('형상 없음'))
      if(!obs)missing++
      if(!count)unmeasured++
      if(row.mesh)shapes++
      steps++
      metrics+=count
    }
    assert.equal(found.size,3*c.steps.length)
    assert.deepEqual(browser.exceptions,[])
  }
  await change('#case',first[0])
  await change('#seed',first[1])
  await change('#step',first[2])
  for(const width of widths.slice(1)){
    await send('Emulation.setDeviceMetricsOverride',{width,height:915,deviceScaleFactor:1,mobile:false})
    await frame()
    assert.equal(await evaluate('document.documentElement.scrollWidth<=innerWidth'),true,'horizontal overflow '+width)
    if(width===390)await grab('mobile')
  }
  assert.deepEqual(browser.exceptions,[])
  assert.deepEqual(browser.blocked,[])
  const summary={demo:!!data.demo,embeddedMatches:true,reading:data.reading?.length,tasks:ids.length,requests:data.cases.length,responses:checked,
    first:{id:selected.id,seed:selected.seed,step:first[2],initialMatchThenMismatch:hasBreak},
    stepIds:[...new Set(data.cases.flatMap(c=>c.steps.map(s=>s.id)))],
    steps,missing,unmeasured,shapes,metrics,widths,exceptions:browser.exceptions,externalRequests:browser.blocked}
  await writeFile(join(out,'result.json'),JSON.stringify(summary,null,2))
  console.log(summary)
}finally{browser.close()}
