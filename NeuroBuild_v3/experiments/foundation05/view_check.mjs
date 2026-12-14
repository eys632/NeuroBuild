// Review the generated HTML in a fresh local Chrome profile. Network requests are intercepted.
import {isDeepStrictEqual} from 'node:util'
import {mkdir, readFile, writeFile} from 'node:fs/promises'
import {resolve, dirname, join} from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
import {startBrowser, until} from '../../scripts/sandbox/loopback_browser.mjs'

const here=dirname(fileURLToPath(import.meta.url))
const source=resolve(process.argv[2]||join(here,'../../runtime/foundations/05/view.json'))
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
const cols=['A','B','C']
const widths=[1366,1120,880,760,390,320]
const ids=[...new Set(['신규','기존'].flatMap(g=>data.cases.filter(c=>c.group===g).map(c=>c.id)))]
const gaps={'미실행':0,'미생성':0,'미측정':0}
let calls=0
let steps=0,shapes=0,checked=0,metrics=0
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
    return r.start?.pass===true&&!!r.start.mesh&&!!r.start?.metrics?.length&&r[step]?.pass===false&&!!r[step].mesh&&!!r[step].metrics?.length
  })
  const hasBreak=data.cases.some(c=>c.steps.some(s=>firstBreak(c,s.id)))
  assert.equal(await evaluate(q('#contrast')+'.disabled'),!hasBreak)
  const primary=data.cases.some(c=>c.group==='신규')?'신규':'기존'
  assert.equal(selected.group,primary)
  const preferred=data.cases.filter(c=>c.group===primary)
  const success=c=>cols.some(f=>c.runs[f].pass===true)
  if(preferred.some(c=>c.steps.some(s=>firstBreak(c,s.id))))assert.ok(firstBreak(selected,first[2]))
  else if(preferred.some(success))assert.ok(success(selected))
  const historySelector=cols.find(f=>selected.runs[f].history.length>1)||cols.find(f=>selected.runs[f].history.length)
  if(historySelector){
    await click('.column[data-format='+historySelector+'] .open')
    const h=selected.runs[historySelector].history
    if(h.length>1){
      await click('.call-select button:last-child')
      assert.equal(await evaluate(q('#call')+'.value'),'1')
    }
    await grab('history')
    await click('dialog form button')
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
  for(const g of ['신규','기존'])for(const f of cols){
    const runs=data.cases.filter(c=>g===c.group).map(c=>c.runs[f])
    if(!runs.length)continue
    const sel='#summary tr[data-group="'+g+'"][data-format='+f+'] td'
    const n=runs.filter(r=>r.pass===true).length
    const actual=await evaluate('[...document.querySelectorAll('+JSON.stringify(sel)+')].map(t=>t.textContent)')
    assert.equal(actual[3],runs.some(r=>r.pass!=null)?n+' / '+runs.length:'미판정')
    assert.equal(actual[6],runs.reduce((v,r)=>v+r.history.length,0).toLocaleString('ko-KR'))
  }
  assert.equal(await evaluate('document.querySelectorAll("#matrix tbody button").length'),data.cases.length*3)
  if(data.reading?.length){
    const actual=await evaluate('[...document.querySelectorAll("#reading tbody tr")].map(r=>[...r.cells].map(c=>c.textContent))')
    assert.deepEqual(actual,data.reading.map(r=>[r.label,r.total>0&&r.pass!=null?r.pass+' / '+r.total:'계산 불가',r.note??'']))
  }
  await grab('diagnostics')
  await click('#matrix tbody button')
  assert.equal(await evaluate(q('#study')+'.hidden'),false)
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
  // Use only the fixed UI handler for navigation. Model text never enters the evaluated expression.
  const inspectHistory=()=>{
    const columns=[]
    const q=s=>document.querySelector(s)
    for(const col of document.querySelectorAll('.column')){
      col.querySelector('.open').click()
      const picker=q('#call')
      let code=''
      const rows=[]
      for(const option of picker?.options||[]){
        picker.value=option.value
        picker.dispatchEvent(new Event('change'))
        const raw=q('#modal pre')?.textContent||''
        if(picker.value==='-1'){code=raw;continue}
        const refs=Object.fromEntries([...document.querySelectorAll('#modal .refs span')].map(e=>[e.children[0].textContent,e.children[1].textContent]))
        rows.push({raw,refs,missing:q('#modal .pending span').textContent,outcome:q('#modal .outcome').textContent,
          cost:q('#modal .call-info .cost').textContent})
      }
      q('dialog form button').click()
      columns.push({rows,code})
    }
    return columns
  }
  for(const [i,c] of data.cases.entries()){
    await change('#case',ids.indexOf(c.id))
    await change('#seed',c.seed)
    const options=await evaluate('[...document.querySelectorAll("#step option")].map(o=>[o.value,o.textContent])')
    assert.deepEqual(options,c.steps.filter(s=>s.id!=='start').map(s=>[s.id,s.label]))
    assert.ok(await txt('#prompt')===c.request,'prompt mismatch in case '+i)
    const history=await evaluate('('+inspectHistory.toString()+')()')
    for(const [n,f] of cols.entries()){
      const run=c.runs[f]
      assert.ok(history[n].code===run.code,'document mismatch in case '+i+' '+f)
      assert.equal(history[n].rows.length,run.history.length)
      for(const [j,h] of run.history.entries()){
        const view=history[n].rows[j]
        assert.ok(view.raw===(h.raw||''),'response mismatch in case '+i+' '+f+' call '+j)
        assert.ok(isDeepStrictEqual(view.refs,h.refs||{}),'reference mismatch in case '+i+' '+f+' call '+j)
        assert.equal(view.missing,h.missing==null?'별도 목록 미제공':h.missing.length?h.missing.join(' · '):'없음')
        assert.ok(view.outcome===(h.outcome||'결과 기록 없음'))
        assert.ok(view.cost.includes('토큰'))
        calls++
      }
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
      const status=!obs?'미실행':Object.hasOwn(gaps,obs.status)?obs.status:!count?
        (obs.mesh?'미측정':'미생성'):obs.pass===true?'충족':obs.pass===false?'미달':'미판정'
      assert.equal(row.status,status,key)
      assert.equal(row.count,count,key)
      assert.equal(row.mesh,!!obs?.mesh?.f?.length,key)
      if(!row.mesh)assert.ok(row.missing.includes('형상 없음'))
      if(Object.hasOwn(gaps,status))gaps[status]++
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
    if(width<=390&&historySelector){
      const selectedGroup=cols.slice().sort((a,b)=>(selected.runs[b].history[0]?.raw?.length||0)-(selected.runs[a].history[0]?.raw?.length||0))[0]
      const longest=selected.runs[selectedGroup].history.length?selectedGroup:historySelector
      await click('.column[data-format='+longest+'] .open')
      assert.equal(await evaluate('document.querySelector("dialog").scrollWidth<=document.querySelector("dialog").clientWidth'),true,'dialog horizontal overflow '+width)
      assert.equal(await evaluate('!!document.body.dataset.pwned || !!document.querySelector("#modal img, #modal svg")'),false)
      if(width===390)await grab('mobile-history')
      await click('dialog form button')
    }
  }
  assert.deepEqual(browser.exceptions,[])
  assert.deepEqual(browser.blocked,[])
  const summary={demo:!!data.demo,embeddedMatches:true,reading:data.reading?.length,tasks:ids.length,requests:data.cases.length,responses:checked,
    first:{id:selected.id,seed:selected.seed,step:first[2],initialMatchThenMismatch:firstBreak(selected,first[2]),group:selected.group},
    stepIds:[...new Set(data.cases.flatMap(c=>c.steps.map(s=>s.id)))],
    calls,steps,gaps,shapes,metrics,widths,exceptions:browser.exceptions,externalRequests:browser.blocked}
  await writeFile(join(out,'result.json'),JSON.stringify(summary,null,2))
  console.log(summary)
}finally{browser.close()}
