// Review the generated HTML in a fresh local Chrome profile. Network requests are intercepted.
import {mkdir, readFile, writeFile} from 'node:fs/promises'
import {resolve, dirname, join} from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
import {startBrowser, until} from '../../scripts/sandbox/loopback_browser.mjs'

const here=dirname(fileURLToPath(import.meta.url))
const source=resolve(process.argv[2]||join(here,'../../runtime/foundations/03/view.json'))
const html=join(dirname(source),'review/index.html')
const out=join(dirname(source),'viewer-check-'+Date.now())
await mkdir(out,{recursive:true})
console.log(out)
const data=JSON.parse((await readFile(source,'utf8')).replace(/^\uFEFF/,''))
const embedded=(await readFile(html,'utf8')).match(/<script id="records" type="application\/json">([\s\S]+?)<\/script>/)
assert.ok(embedded,'embedded data missing')
assert.deepEqual(JSON.parse(embedded[1]),data,'embedded records differ from view.json')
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
const expected=new Map()
for(const c of data.cases)for(const s of c.steps)for(const a of 'ABCD'){
  const r=s.runs[a]
  expected.set([c.id,s.id,a].join('/'),{label:s.label,status:r.pass===true?'통과':r.pass===false?'미통과':'미판정',
    mesh:!!r.mesh?.f?.length,count:r.metrics?.length||0})
}
const checked=new Set()
const widths=[1366,1081,865,760,390,320]
try{
  await send('Page.navigate',{url:pathToFileURL(html).href})
  await until(async()=>{
    assert.deepEqual(browser.exceptions,[])
    return evaluate('!!document.body?.dataset.draw')
  },'first render',90000)
  assert.equal(await evaluate(q('#notice')+'.hidden'),!data.demo)
  assert.equal(await evaluate('document.querySelectorAll(".card").length'),6)
  assert.equal(await evaluate(q('#arms [aria-pressed=true]')+'.dataset.key'),'C')
  assert.equal(await evaluate('[...document.querySelectorAll(".view canvas")].every(el=>{const {width:w,height:h}=el; const d=el.getContext("2d").getImageData(0,0,w,h).data; return d.some((v,i)=>i%4===3&&v>128)})'),true)
  await grab('overview')
  await click('#arms [data-key=B]')
  await click('.card[data-case=mid][data-step=x]')
  await click('#pose [data-key=front]')
  await grab('edited')
  await click('#more')
  assert.equal(JSON.parse(await txt('#modal pre')).arm,'B')
  assert.equal(JSON.parse(await txt('#modal pre')).case,'mid')
  await click('dialog button')
  await click('#help')
  await click('dialog button')
  await click('#plus')
  assert.equal(await txt('#reset'),'120%')
  await click('#minus')
  await click('#overlay')
  assert.equal(await evaluate(q('#before')+'.hidden'),false)
  await click('#target')
  for(const k of ['side','top','iso'])await click('#pose [data-key='+k+']')
  await click('#target')
  await click('#overlay')
  await click('#reset')
  const scenes=await evaluate(q('#choice')+'.options.length')
  let mismatch=false
  for(let i=0;i<scenes;i++){
    await change('#choice',i)
    const seq=await evaluate('[...document.querySelectorAll("#track option")].map(o=>o.value)')
    for(const stage of seq){
      await change('#track',stage)
      for(const a of 'ABCD'){
        await click('#arms [data-key='+a+']')
        const rows=await evaluate('[...document.querySelectorAll(".card")].map(n=>{n.click();return {key:n.dataset.case+"/"+n.dataset.step, label:n.querySelector(".stage").textContent,status:n.querySelector(".verdict").textContent,mesh:!!n.querySelector("canvas"),count:document.querySelectorAll("#metrics tbody tr").length}})')
        for(const {key,...record} of rows){
          const k=key+'/'+a
          assert.deepEqual(record,expected.get(k),k)
          checked.add(k)
          if(record.status==='미통과')mismatch=true
        }
      }
    }
    assert.deepEqual(browser.exceptions,[])
  }
  assert.equal(checked.size,expected.size)
  await change('#choice',0)
  await click('#arms [data-key=C]')
  for(const width of widths.slice(1)){
    await send('Emulation.setDeviceMetricsOverride',{width,height:915,deviceScaleFactor:1,mobile:false})
    await frame()
    assert.equal(await evaluate('document.documentElement.scrollWidth<=innerWidth'),true,'horizontal overflow '+width)
    if(width===390)await grab('mobile')
  }
  assert.deepEqual(browser.exceptions,[])
  assert.deepEqual(browser.blocked,[])
  const summary={demo:!!data.demo,embeddedMatches:true,cases:data.cases.length,records:checked.size,mismatch,widths,
    exceptions:browser.exceptions,externalRequests:browser.blocked}
  await writeFile(join(out,'result.json'),JSON.stringify(summary,null,2))
  console.log(summary)
}finally{browser.close()}
